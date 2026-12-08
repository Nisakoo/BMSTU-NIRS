from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import RowMapping
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from smeshariki_ai.agent import Message, MessageRole
from smeshariki_ai.db.history import _unavailable_on_failure, append_dialog_messages
from smeshariki_ai.stories.models import (
    Clarification,
    ClarificationDraft,
    PendingClarification,
    StoryDraft,
    StoryNotFoundError,
    StorySummary,
    StoryVersion,
    TurnDetails,
    VersionRef,
)

_DIALOG_SCOPE = """
    FROM story_versions v
    JOIN story_message_versions link ON link.version_id = v.id
    JOIN messages m ON m.id = link.message_id
    JOIN dialogs d ON d.id = m.dialog_id
    JOIN stories s ON s.id = v.story_id
    WHERE d.id = :dialog AND d.user_id = :owner AND s.owner_id = :owner
"""

_DIALOG_REFS = (
    "SELECT DISTINCT v.id, v.story_id, v.number, v.title, v.created_at " + _DIALOG_SCOPE
)

_CLARIFICATIONS = """
    SELECT c.*, m.content AS question FROM story_clarifications c
    JOIN messages m ON m.id = c.message_id
    JOIN dialogs d ON d.id = m.dialog_id
    WHERE d.id = :dialog AND d.user_id = :owner
"""


async def _execute(connection: AsyncConnection, query: str, **params: Any):
    return await connection.execute(text(query), params)


def _ref(row: RowMapping) -> VersionRef:
    return VersionRef(row.story_id, row.id, row.number, row.title)


def _version(row: RowMapping) -> StoryVersion:
    return StoryVersion(
        row.story_id,
        row.id,
        row.number,
        row.title,
        row.text,
        row.base_version_id,
        row.created_at,
        row.format,
        pinned_version_id=row.get("pinned_version_id"),
    )


class PostgresStoryStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def library(
        self, owner_id: UUID, *, pinned: bool
    ) -> tuple[StorySummary, ...]:
        order_by = (
            "p.pinned_at DESC, s.id" if pinned else "latest.created_at DESC, s.id"
        )
        with _unavailable_on_failure():
            async with self._engine.connect() as conn:
                rows = (
                    await _execute(
                        conn,
                        f"""
                    SELECT latest.id, latest.story_id, latest.number, latest.title,
                           latest.created_at, p.version_id AS pinned_version_id,
                           p.pinned_at AS pinned_at,
                           pv.id AS pv_id, pv.story_id AS pv_story_id,
                           pv.number AS pv_number, pv.title AS pv_title
                    FROM stories s
                    LEFT JOIN story_pins p ON p.story_id = s.id
                    LEFT JOIN story_versions pv
                        ON pv.story_id = p.story_id AND pv.id = p.version_id
                    JOIN LATERAL (
                        SELECT id, story_id, number, title, created_at FROM story_versions
                        WHERE story_id = s.id ORDER BY number DESC LIMIT 1
                    ) latest ON true
                    WHERE s.owner_id = :owner AND (NOT :pinned OR p.version_id IS NOT NULL)
                    ORDER BY {order_by}
                """,
                        owner=owner_id,
                        pinned=pinned,
                    )
                ).mappings()
                return tuple(
                    StorySummary(
                        _ref(row),
                        row.created_at,
                        row.pinned_version_id,
                        VersionRef(
                            row.pv_story_id, row.pv_id, row.pv_number, row.pv_title
                        )
                        if row.pv_id is not None
                        else None,
                        row.pinned_at,
                    )
                    for row in rows
                )

    async def versions(self, owner_id: UUID, story_id: UUID) -> tuple[VersionRef, ...]:
        with _unavailable_on_failure():
            async with self._engine.connect() as conn:
                rows = (
                    (
                        await _execute(
                            conn,
                            """
                    SELECT v.id, v.story_id, v.number, v.title
                    FROM story_versions v JOIN stories s ON s.id = v.story_id
                    WHERE s.id = :story AND s.owner_id = :owner ORDER BY v.number DESC
                """,
                            owner=owner_id,
                            story=story_id,
                        )
                    )
                    .mappings()
                    .all()
                )
        if not rows:
            raise StoryNotFoundError
        return tuple(_ref(row) for row in rows)

    async def version(
        self, owner_id: UUID, story_id: UUID, version_id: UUID
    ) -> StoryVersion:
        with _unavailable_on_failure():
            async with self._engine.connect() as conn:
                row = (
                    (
                        await _execute(
                            conn,
                            """
                    SELECT v.*, p.version_id AS pinned_version_id
                    FROM story_versions v
                    JOIN stories s ON s.id = v.story_id
                    LEFT JOIN story_pins p ON p.story_id = s.id
                    WHERE s.id = :story AND s.owner_id = :owner AND v.id = :version
                """,
                            owner=owner_id,
                            story=story_id,
                            version=version_id,
                        )
                    )
                    .mappings()
                    .first()
                )
        if row is None:
            raise StoryNotFoundError
        return _version(row)

    async def delete(self, owner_id: UUID, story_id: UUID) -> None:
        with _unavailable_on_failure():
            async with self._engine.begin() as conn:
                deleted = (
                    await _execute(
                        conn,
                        """
                    DELETE FROM stories WHERE id = :story AND owner_id = :owner RETURNING id
                """,
                        owner=owner_id,
                        story=story_id,
                    )
                ).scalar_one_or_none()
                if deleted is None:
                    raise StoryNotFoundError

    async def pin(
        self, owner_id: UUID, story_id: UUID, version_id: UUID | None
    ) -> None:
        with _unavailable_on_failure():
            async with self._engine.begin() as conn:
                await self._lock_story(conn, owner_id, story_id)
                if version_id is None:
                    await _execute(
                        conn,
                        "DELETE FROM story_pins WHERE story_id = :story",
                        story=story_id,
                    )
                    return
                pinned = (
                    await _execute(
                        conn,
                        """
                    INSERT INTO story_pins (story_id, version_id, pinned_at)
                    SELECT story_id, id, clock_timestamp()
                    FROM story_versions WHERE story_id = :story AND id = :version
                    ON CONFLICT (story_id) DO UPDATE
                        SET version_id = excluded.version_id,
                            pinned_at = clock_timestamp()
                    RETURNING version_id
                """,
                        story=story_id,
                        version=version_id,
                    )
                ).scalar_one_or_none()
                if pinned is None:
                    raise StoryNotFoundError

    async def dialog_versions(
        self, owner_id: UUID, dialog_id: UUID
    ) -> tuple[VersionRef, ...]:
        with _unavailable_on_failure():
            async with self._engine.connect() as conn:
                rows = (
                    await _execute(
                        conn,
                        _DIALOG_REFS + " ORDER BY v.created_at DESC, v.id",
                        owner=owner_id,
                        dialog=dialog_id,
                    )
                ).mappings()
                return tuple(_ref(row) for row in rows)

    async def dialog_version(
        self, owner_id: UUID, dialog_id: UUID, version_id: UUID
    ) -> StoryVersion:
        with _unavailable_on_failure():
            async with self._engine.connect() as conn:
                return await self._dialog_version(conn, owner_id, dialog_id, version_id)

    async def details(self, owner_id: UUID, dialog_id: UUID) -> dict[int, TurnDetails]:
        with _unavailable_on_failure():
            async with self._engine.connect() as conn:
                versions = (
                    await _execute(conn, _DIALOG_REFS, owner=owner_id, dialog=dialog_id)
                ).mappings()
                refs = {row.id: _ref(row) for row in versions}
                links = (
                    await _execute(
                        conn,
                        """
                    SELECT link.version_id, m.id FROM story_message_versions link
                    JOIN messages m ON m.id = link.message_id
                    JOIN dialogs d ON d.id = m.dialog_id
                    WHERE d.id = :dialog AND d.user_id = :owner
                """,
                        owner=owner_id,
                        dialog=dialog_id,
                    )
                ).mappings()
                details = {
                    row.id: TurnDetails(artifact=refs[row.version_id])
                    for row in links
                    if row.version_id in refs
                }
                options = (
                    await _execute(
                        conn, _CLARIFICATIONS, owner=owner_id, dialog=dialog_id
                    )
                ).mappings()
                details.update(
                    {
                        row.message_id: TurnDetails(
                            clarification=Clarification(
                                row.message_id,
                                row.question,
                                tuple(
                                    refs[item]
                                    for item in row.option_ids
                                    if item in refs
                                ),
                                row.resolved,
                            )
                        )
                        for row in options
                    }
                )
                return details

    async def pending(
        self, owner_id: UUID, dialog_id: UUID, clarification_id: int, version_id: UUID
    ) -> PendingClarification | None:
        with _unavailable_on_failure():
            async with self._engine.connect() as conn:
                row = (
                    (
                        await _execute(
                            conn,
                            _CLARIFICATIONS + " AND c.message_id = :id",
                            dialog=dialog_id,
                            owner=owner_id,
                            id=clarification_id,
                        )
                    )
                    .mappings()
                    .first()
                )
                if row is None or version_id not in row.option_ids:
                    raise StoryNotFoundError
                if row.resolved:
                    return None
                await self._dialog_version(conn, owner_id, dialog_id, version_id)
                return PendingClarification(row.request, row.reading_minutes)

    async def save_turn(
        self,
        owner_id: UUID,
        dialog_id: UUID,
        request: str,
        reply: str,
        *,
        reading_minutes: int | None = None,
        draft: StoryDraft | None = None,
        clarification: ClarificationDraft | None = None,
        resolves: int | None = None,
        run_id: UUID | None = None,
    ) -> tuple[int, TurnDetails] | None:
        with _unavailable_on_failure():
            async with self._engine.begin() as conn:
                owned = (
                    await _execute(
                        conn,
                        """
                    SELECT id FROM dialogs WHERE id = :dialog AND user_id = :owner FOR UPDATE
                """,
                        dialog=dialog_id,
                        owner=owner_id,
                    )
                ).scalar_one_or_none()
                if owned is None:
                    raise StoryNotFoundError
                if resolves is not None:
                    updated = (
                        await _execute(
                            conn,
                            """
                        UPDATE story_clarifications c SET resolved = true FROM messages m
                        WHERE c.message_id = m.id AND m.dialog_id = :dialog
                          AND c.message_id = :id AND NOT c.resolved RETURNING c.message_id
                    """,
                            id=resolves,
                            dialog=dialog_id,
                        )
                    ).scalar_one_or_none()
                    if updated is None:
                        return None
                messages_to_add = [Message(role=MessageRole.ASSISTANT, content=reply)]
                if resolves is None:
                    messages_to_add.insert(
                        0, Message(role=MessageRole.USER, content=request)
                    )
                message_ids = await append_dialog_messages(
                    conn, dialog_id, messages_to_add, run_id=run_id
                )
                message_id = message_ids[-1]
                if draft is not None:
                    version = await self._save_version(conn, owner_id, dialog_id, draft)
                    await _execute(
                        conn,
                        """
                        INSERT INTO story_message_versions VALUES (:message, :version)
                    """,
                        message=message_id,
                        version=version.version_id,
                    )
                    return message_id, TurnDetails(artifact=version)
                if clarification is not None:
                    await _execute(
                        conn,
                        """
                        INSERT INTO story_clarifications
                            (message_id, request, reading_minutes, option_ids)
                        VALUES (:message, :request, :minutes, :options)
                    """,
                        message=message_id,
                        request=request,
                        minutes=reading_minutes,
                        options=[option.version_id for option in clarification.options],
                    )
                    return message_id, TurnDetails(
                        clarification=Clarification(
                            message_id,
                            clarification.question,
                            clarification.options,
                            False,
                        )
                    )
                return message_id, TurnDetails()

    @staticmethod
    async def _dialog_version(
        conn: AsyncConnection, owner_id: UUID, dialog_id: UUID, version_id: UUID
    ) -> StoryVersion:
        row = (
            (
                await _execute(
                    conn,
                    "SELECT DISTINCT v.* " + _DIALOG_SCOPE + " AND v.id = :version",
                    owner=owner_id,
                    dialog=dialog_id,
                    version=version_id,
                )
            )
            .mappings()
            .first()
        )
        if row is None:
            raise StoryNotFoundError
        return _version(row)

    @staticmethod
    async def _lock_story(
        conn: AsyncConnection, owner_id: UUID, story_id: UUID
    ) -> None:
        row = (
            await _execute(
                conn,
                """
            SELECT id FROM stories WHERE id = :story AND owner_id = :owner FOR UPDATE
        """,
                story=story_id,
                owner=owner_id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise StoryNotFoundError

    async def _save_version(
        self, conn: AsyncConnection, owner_id: UUID, dialog_id: UUID, draft: StoryDraft
    ) -> VersionRef:
        if draft.base_version_id is None:
            story_id = uuid4()
            await _execute(
                conn,
                "INSERT INTO stories VALUES (:id, :owner)",
                id=story_id,
                owner=owner_id,
            )
        else:
            base = await self._dialog_version(
                conn, owner_id, dialog_id, draft.base_version_id
            )
            story_id = base.story_id
            await self._lock_story(conn, owner_id, story_id)
        row = (
            (
                await _execute(
                    conn,
                    """
            INSERT INTO story_versions (id, story_id, number, title, text, base_version_id, format)
            SELECT :id, :story, coalesce(max(number), 0) + 1, :title, :body, :base, :format
            FROM story_versions WHERE story_id = :story RETURNING id, story_id, number, title
        """,
                    id=uuid4(),
                    story=story_id,
                    title=draft.title,
                    body=draft.text,
                    base=draft.base_version_id,
                    format=draft.format,
                )
            )
            .mappings()
            .one()
        )
        return _ref(row)
