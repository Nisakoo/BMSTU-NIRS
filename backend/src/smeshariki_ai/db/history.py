from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager
from typing import Any
from uuid import UUID, uuid4

from asyncpg import PostgresError
from sqlalchemy import (
    Row,
    Text,
    Uuid,
    delete,
    exists,
    func,
    insert,
    literal,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from smeshariki_ai.agent import Message, MessageRole
from smeshariki_ai.db.tables import (
    dialog_runs,
    dialogs,
    message_feedback,
    message_reports,
    messages,
)
from smeshariki_ai.dialogs import (
    DialogNotFoundError,
    DialogRun,
    DialogStoreUnavailableError,
    DialogSummary,
    DialogTranscript,
    HistoryStore,
    MessageNotFoundError,
    ReportExistsError,
    ReportNews,
    ReportReason,
    ReportState,
    RunStatus,
    StoredMessage,
    dialog_title,
)
from smeshariki_ai.dialogs.models import ACTIVE_RUN_STATUSES


@contextmanager
def _unavailable_on_failure() -> Iterator[None]:
    try:
        yield
    except (SQLAlchemyError, PostgresError, OSError, TimeoutError) as error:
        raise DialogStoreUnavailableError from error


class PostgresHistoryStore(HistoryStore):
    """Dialogs and their user/assistant messages in PostgreSQL."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def create(self, owner_id: UUID) -> UUID:
        dialog_id = uuid4()
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                await connection.execute(
                    insert(dialogs).values(id=dialog_id, user_id=owner_id)
                )
        return dialog_id

    async def get(self, owner_id: UUID, dialog_id: UUID) -> tuple[Message, ...]:
        with _unavailable_on_failure():
            async with self._engine.connect() as connection:
                await self._owned_title(connection, owner_id, dialog_id)
                rows = await self._messages(connection, dialog_id)
        return tuple(
            Message(role=MessageRole(row.role), content=row.content) for row in rows
        )

    async def get_message(
        self,
        owner_id: UUID,
        dialog_id: UUID,
        message_id: int,
    ) -> StoredMessage:
        statement = (
            select(
                messages.c.id,
                messages.c.role,
                messages.c.content,
                messages.c.created_at,
                message_feedback.c.score.label("feedback"),
                select(message_reports.c.status)
                .where(message_reports.c.message_id == messages.c.id)
                .scalar_subquery()
                .label("report_status"),
            )
            .outerjoin(message_feedback, message_feedback.c.message_id == messages.c.id)
            .where(
                messages.c.id == message_id,
                messages.c.dialog_id == dialog_id,
                messages.c.role == MessageRole.ASSISTANT.value,
            )
        )
        with _unavailable_on_failure():
            async with self._engine.connect() as connection:
                await self._owned_title(connection, owner_id, dialog_id)
                row = (await connection.execute(statement)).first()
        if row is None:
            raise MessageNotFoundError(dialog_id, message_id)
        return StoredMessage(
            id=row.id,
            role=MessageRole(row.role),
            content=row.content,
            created_at=row.created_at,
            feedback=row.feedback,
            report=_report_state(row.report_status),
        )

    async def append(
        self,
        dialog_id: UUID,
        messages_to_add: Sequence[Message],
        *,
        run_id: UUID | None = None,
    ) -> tuple[int, ...]:
        if run_id is not None and (
            not messages_to_add or messages_to_add[-1].role is not MessageRole.ASSISTANT
        ):
            raise ValueError("A completed run requires an assistant answer.")
        title = next(
            (
                dialog_title(item.content)
                for item in messages_to_add
                if item.role is MessageRole.USER
            ),
            None,
        )
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                # The row lock serialises appends, so positions never collide.
                locked = await connection.execute(
                    select(dialogs.c.id)
                    .where(dialogs.c.id == dialog_id)
                    .with_for_update()
                )
                if locked.first() is None:
                    raise DialogNotFoundError(dialog_id)
                last_position = await connection.scalar(
                    select(func.coalesce(func.max(messages.c.position), -1)).where(
                        messages.c.dialog_id == dialog_id
                    )
                )
                ids: tuple[int, ...] = ()
                if messages_to_add:
                    inserted = await connection.execute(
                        insert(messages).returning(
                            messages.c.id, sort_by_parameter_order=True
                        ),
                        [
                            {
                                "dialog_id": dialog_id,
                                "position": last_position + offset,
                                "role": item.role.value,
                                "content": item.content,
                            }
                            for offset, item in enumerate(messages_to_add, start=1)
                        ],
                    )
                    ids = tuple(inserted.scalars().all())
                await connection.execute(
                    update(dialogs)
                    .where(dialogs.c.id == dialog_id)
                    .values(
                        updated_at=func.now(),
                        title=func.coalesce(dialogs.c.title, title),
                    )
                )
                if run_id is not None:
                    completed = await connection.execute(
                        update(dialog_runs)
                        .where(
                            dialog_runs.c.dialog_id == dialog_id,
                            dialog_runs.c.run_id == run_id,
                            dialog_runs.c.status == RunStatus.RUNNING,
                        )
                        .values(status=RunStatus.COMPLETED, message_id=ids[-1])
                    )
                    if completed.rowcount == 0:
                        raise DialogNotFoundError(dialog_id)
        return ids

    async def create_run(self, owner_id: UUID, dialog_id: UUID, run_id: UUID) -> bool:
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                owner_dialog = await connection.scalar(
                    select(dialogs.c.id)
                    .where(dialogs.c.id == dialog_id, dialogs.c.user_id == owner_id)
                    .with_for_update(read=True, key_share=True)
                )
                if owner_dialog is None:
                    raise DialogNotFoundError(dialog_id)
                inserted = await connection.execute(
                    pg_insert(dialog_runs)
                    .values(dialog_id=dialog_id, run_id=run_id, status=RunStatus.QUEUED)
                    .on_conflict_do_nothing(
                        index_elements=[dialog_runs.c.dialog_id, dialog_runs.c.run_id]
                    )
                )
        return inserted.rowcount != 0

    async def get_run(self, owner_id: UUID, dialog_id: UUID, run_id: UUID) -> DialogRun:
        statement = (
            select(dialog_runs.c.status, dialog_runs.c.message_id)
            .join(dialogs, dialogs.c.id == dialog_runs.c.dialog_id)
            .where(
                dialogs.c.user_id == owner_id,
                dialogs.c.id == dialog_id,
                dialog_runs.c.run_id == run_id,
            )
        )
        with _unavailable_on_failure():
            async with self._engine.connect() as connection:
                row = (await connection.execute(statement)).first()
        if row is None:
            raise DialogNotFoundError(dialog_id)
        return DialogRun(run_id, RunStatus(row.status), row.message_id)

    async def update_run(
        self, dialog_id: UUID, run_id: UUID, status: RunStatus
    ) -> bool:
        statement = (
            update(dialog_runs)
            .where(
                dialog_runs.c.dialog_id == dialog_id,
                dialog_runs.c.run_id == run_id,
                dialog_runs.c.status.in_(ACTIVE_RUN_STATUSES),
            )
            .values(status=status)
        )
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                result = await connection.execute(statement)
        return result.rowcount != 0

    async def interrupt_runs(self) -> None:
        statement = (
            update(dialog_runs)
            .where(dialog_runs.c.status.in_(ACTIVE_RUN_STATUSES))
            .values(status=RunStatus.INTERRUPTED)
        )
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                await connection.execute(statement)

    async def list_dialogs(
        self, owner_id: UUID, *, limit: int
    ) -> tuple[DialogSummary, ...]:
        statement = (
            select(
                dialogs.c.id,
                dialogs.c.title,
                dialogs.c.created_at,
                dialogs.c.updated_at,
            )
            .where(
                dialogs.c.user_id == owner_id,
                exists().where(messages.c.dialog_id == dialogs.c.id),
            )
            .order_by(dialogs.c.updated_at.desc(), dialogs.c.id)
            .limit(limit)
        )
        with _unavailable_on_failure():
            async with self._engine.connect() as connection:
                rows = (await connection.execute(statement)).all()
        return tuple(
            DialogSummary(
                dialog_id=row.id,
                title=row.title,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
            for row in rows
        )

    async def transcript(self, owner_id: UUID, dialog_id: UUID) -> DialogTranscript:
        with _unavailable_on_failure():
            async with self._engine.connect() as connection:
                title = await self._owned_title(connection, owner_id, dialog_id)
                rows = await self._messages(connection, dialog_id)
        return DialogTranscript(
            dialog_id=dialog_id,
            title=title,
            messages=tuple(
                StoredMessage(
                    id=row.id,
                    role=MessageRole(row.role),
                    content=row.content,
                    created_at=row.created_at,
                    feedback=row.feedback,
                    report=_report_state(row.report_status),
                )
                for row in rows
            ),
        )

    async def delete(self, owner_id: UUID, dialog_id: UUID) -> None:
        # Messages and their ratings go with the dialog through ON DELETE CASCADE.
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                result = await connection.execute(
                    delete(dialogs).where(
                        dialogs.c.id == dialog_id, dialogs.c.user_id == owner_id
                    )
                )
        if result.rowcount == 0:
            raise DialogNotFoundError(dialog_id)

    async def set_feedback(
        self,
        owner_id: UUID,
        dialog_id: UUID,
        message_id: int,
        score: int,
    ) -> None:
        statement = pg_insert(message_feedback).values(
            message_id=message_id, score=score
        )
        statement = statement.on_conflict_do_update(
            index_elements=[message_feedback.c.message_id],
            set_={"score": statement.excluded.score, "updated_at": func.now()},
        )
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                await self._own_answer(connection, owner_id, dialog_id, message_id)
                await connection.execute(statement)

    async def clear_feedback(
        self, owner_id: UUID, dialog_id: UUID, message_id: int
    ) -> None:
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                await self._own_answer(connection, owner_id, dialog_id, message_id)
                await connection.execute(
                    delete(message_feedback).where(
                        message_feedback.c.message_id == message_id
                    )
                )

    async def report(
        self,
        owner_id: UUID,
        dialog_id: UUID,
        message_id: int,
        reason: ReportReason,
        comment: str | None,
    ) -> int:
        answer = messages.alias("answer")
        request = (
            select(messages.c.content)
            .where(
                messages.c.dialog_id == answer.c.dialog_id,
                messages.c.position < answer.c.position,
                messages.c.role == MessageRole.USER.value,
            )
            .order_by(messages.c.position.desc())
            .limit(1)
            .scalar_subquery()
        )
        statement = (
            pg_insert(message_reports)
            .from_select(
                [
                    "message_id",
                    "user_id",
                    "reason",
                    "comment",
                    "request_text",
                    "answer_text",
                ],
                select(
                    answer.c.id,
                    literal(owner_id, Uuid),
                    literal(reason.value),
                    literal(comment, Text),
                    request,
                    answer.c.content,
                ).where(answer.c.id == message_id),
            )
            .on_conflict_do_nothing(index_elements=[message_reports.c.message_id])
            .returning(message_reports.c.id)
        )
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                await self._own_answer(connection, owner_id, dialog_id, message_id)
                report_id = await connection.scalar(statement)
        # UNIQUE(message_id) turns a second report, even a concurrent one, into no row.
        if report_id is None:
            raise ReportExistsError(dialog_id, message_id)
        return report_id

    async def report_news(
        self, owner_id: UUID, *, limit: int
    ) -> tuple[ReportNews, ...]:
        statement = (
            select(
                message_reports.c.id, dialogs.c.id.label("dialog_id"), dialogs.c.title
            )
            .select_from(
                message_reports.outerjoin(
                    messages, messages.c.id == message_reports.c.message_id
                ).outerjoin(dialogs, dialogs.c.id == messages.c.dialog_id)
            )
            .where(*_unseen_news(owner_id))
            .order_by(message_reports.c.resolved_at.desc(), message_reports.c.id.desc())
            .limit(limit)
        )
        with _unavailable_on_failure():
            async with self._engine.connect() as connection:
                rows = (await connection.execute(statement)).all()
        return tuple(ReportNews(row.id, row.dialog_id, row.title) for row in rows)

    async def mark_report_news_seen(
        self, owner_id: UUID, report_ids: Collection[int]
    ) -> int:
        statement = (
            update(message_reports)
            .where(message_reports.c.id.in_(list(report_ids)), *_unseen_news(owner_id))
            .values(seen_at=func.now())
        )
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                result = await connection.execute(statement)
        return result.rowcount

    @staticmethod
    async def _own_answer(
        connection: AsyncConnection,
        owner_id: UUID,
        dialog_id: UUID,
        message_id: int,
    ) -> None:
        found = await connection.scalar(
            select(messages.c.id)
            .join(dialogs, dialogs.c.id == messages.c.dialog_id)
            .where(
                messages.c.id == message_id,
                messages.c.dialog_id == dialog_id,
                messages.c.role == MessageRole.ASSISTANT.value,
                dialogs.c.user_id == owner_id,
            )
        )
        if found is None:
            raise MessageNotFoundError(dialog_id, message_id)

    @staticmethod
    async def _owned_title(
        connection: AsyncConnection, owner_id: UUID, dialog_id: UUID
    ) -> str | None:
        row = (
            await connection.execute(
                select(dialogs.c.title).where(
                    dialogs.c.id == dialog_id, dialogs.c.user_id == owner_id
                )
            )
        ).first()
        if row is None:
            raise DialogNotFoundError(dialog_id)
        return row.title

    @staticmethod
    async def _messages(
        connection: AsyncConnection, dialog_id: UUID
    ) -> Sequence[Row[Any]]:
        result = await connection.execute(
            select(
                messages.c.id,
                messages.c.role,
                messages.c.content,
                messages.c.created_at,
                message_feedback.c.score.label("feedback"),
                select(message_reports.c.status)
                .where(message_reports.c.message_id == messages.c.id)
                .scalar_subquery()
                .label("report_status"),
            )
            .outerjoin(message_feedback, message_feedback.c.message_id == messages.c.id)
            .where(messages.c.dialog_id == dialog_id)
            .order_by(messages.c.position)
        )
        return result.all()


def _unseen_news(owner_id: UUID) -> tuple[Any, ...]:
    return (
        message_reports.c.user_id == owner_id,
        message_reports.c.status != "new",
        message_reports.c.seen_at.is_(None),
    )


def _report_state(status: str | None) -> ReportState | None:
    if status is None:
        return None
    return ReportState.SENT if status == "new" else ReportState.REVIEWED
