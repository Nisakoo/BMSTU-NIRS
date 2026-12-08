from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

import httpx

from smeshariki_ai.agent import AgentResponse, AgentStreamEvent, Message, UserRequest
from smeshariki_ai.api import create_app
from smeshariki_ai.application import AgentService, InMemoryDialogEventBroker
from smeshariki_ai.auth import AuthService, Role, UnauthorizedError, User
from smeshariki_ai.dialogs import DialogStoreUnavailableError, InMemoryHistoryStore
from smeshariki_ai.stories.models import (
    StoryNotFoundError,
    StorySummary,
    StoryVersion,
    VersionRef,
)
from smeshariki_ai.stories.store import StoryStore

OWNER = User(id=UUID(int=1), login="krosh", role=Role.USER)
STRANGER = User(id=UUID(int=2), login="losyash", role=Role.ADMIN)


class SilentAgent:
    async def run(
        self, history: Sequence[Message], request: UserRequest
    ) -> AsyncIterator[AgentStreamEvent]:
        yield AgentResponse(content="")


class FakeAuthService:
    async def authenticate(self, access_token: str) -> User:
        if access_token == "owner-token":
            return OWNER
        if access_token == "stranger-token":
            return STRANGER
        raise UnauthorizedError

    async def verify_session(self, access_token: str) -> User:
        return await self.authenticate(access_token)


@dataclass
class StoredStory:
    owner_id: UUID
    versions: list[StoryVersion]
    pinned_version_id: UUID | None = None
    pinned_at: datetime | None = None


class FakeStoryStore:
    def __init__(self) -> None:
        self.stories: dict[UUID, StoredStory] = {}
        self.unavailable = False
        self._tick = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)

    def _next_time(self) -> datetime:
        self._tick += timedelta(seconds=10)
        return self._tick

    def add_version(
        self,
        owner_id: UUID,
        title: str,
        text: str,
        *,
        story_id: UUID | None = None,
        base_version_id: UUID | None = None,
    ) -> StoryVersion:
        sid = story_id or uuid4()
        entry = self.stories.setdefault(
            sid, StoredStory(owner_id=owner_id, versions=[])
        )
        version = StoryVersion(
            story_id=sid,
            version_id=uuid4(),
            number=len(entry.versions) + 1,
            title=title,
            text=text,
            base_version_id=base_version_id,
            created_at=self._next_time(),
            format="markdown",
        )
        entry.versions.append(version)
        return version

    def _owned(self, owner_id: UUID, story_id: UUID) -> StoredStory:
        entry = self.stories.get(story_id)
        if entry is None or entry.owner_id != owner_id:
            raise StoryNotFoundError
        return entry

    def _check_available(self) -> None:
        if self.unavailable:
            raise DialogStoreUnavailableError

    async def library(
        self, owner_id: UUID, *, pinned: bool
    ) -> tuple[StorySummary, ...]:
        self._check_available()
        items: list[tuple[datetime, UUID, StorySummary]] = []
        for story_id, entry in self.stories.items():
            if entry.owner_id != owner_id or not entry.versions:
                continue
            if pinned and entry.pinned_version_id is None:
                continue
            latest = entry.versions[-1]
            pinned_ver = next(
                (v for v in entry.versions if v.version_id == entry.pinned_version_id),
                None,
            )
            summary = StorySummary(
                latest=VersionRef(
                    latest.story_id, latest.version_id, latest.number, latest.title
                ),
                updated_at=latest.created_at,
                pinned_version_id=entry.pinned_version_id,
                pinned=(
                    VersionRef(
                        pinned_ver.story_id,
                        pinned_ver.version_id,
                        pinned_ver.number,
                        pinned_ver.title,
                    )
                    if pinned_ver is not None
                    else None
                ),
                pinned_at=entry.pinned_at,
            )
            sort_key = (
                entry.pinned_at or latest.created_at if pinned else latest.created_at
            )
            items.append((sort_key, story_id, summary))
        items.sort(key=lambda item: (item[0], str(item[1])), reverse=True)
        return tuple(item[2] for item in items)

    async def versions(self, owner_id: UUID, story_id: UUID) -> tuple[VersionRef, ...]:
        self._check_available()
        entry = self._owned(owner_id, story_id)
        return tuple(
            VersionRef(v.story_id, v.version_id, v.number, v.title)
            for v in reversed(entry.versions)
        )

    async def version(
        self, owner_id: UUID, story_id: UUID, version_id: UUID
    ) -> StoryVersion:
        self._check_available()
        entry = self._owned(owner_id, story_id)
        match = next((v for v in entry.versions if v.version_id == version_id), None)
        if match is None:
            raise StoryNotFoundError
        return StoryVersion(
            match.story_id,
            match.version_id,
            match.number,
            match.title,
            match.text,
            match.base_version_id,
            match.created_at,
            match.format,
            pinned_version_id=entry.pinned_version_id,
        )

    async def delete(self, owner_id: UUID, story_id: UUID) -> None:
        self._check_available()
        self._owned(owner_id, story_id)
        del self.stories[story_id]

    async def pin(
        self, owner_id: UUID, story_id: UUID, version_id: UUID | None
    ) -> None:
        self._check_available()
        entry = self._owned(owner_id, story_id)
        if version_id is None:
            entry.pinned_version_id = None
            entry.pinned_at = None
            return
        if not any(v.version_id == version_id for v in entry.versions):
            raise StoryNotFoundError
        entry.pinned_version_id = version_id
        entry.pinned_at = self._next_time()


def _client(
    store: FakeStoryStore, *, token: str | None = "owner-token"
) -> httpx.AsyncClient:
    service = AgentService(
        SilentAgent(), InMemoryHistoryStore(), InMemoryDialogEventBroker()
    )
    app = create_app(
        service,
        auth_service=cast(AuthService, FakeAuthService()),
        stories=cast(StoryStore, store),
    )
    cookies = {"access_token": token} if token else None
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        cookies=cookies,
    )


async def test_stories_api_library_shelf_versions_and_ownership() -> None:
    store = FakeStoryStore()
    s1_v1 = store.add_version(OWNER.id, "Звезда (черновик)", "Текст 1")
    s1_v2 = store.add_version(
        OWNER.id,
        "Звезда (финал)",
        "Текст 2",
        story_id=s1_v1.story_id,
        base_version_id=s1_v1.version_id,
    )
    s2_v1 = store.add_version(OWNER.id, "Компот", "Текст компота")

    async with _client(store, token=None) as anon:
        assert (await anon.get("/api/v1/stories")).status_code == 401

    async with _client(store) as client:
        # Pin s2 first, then s1_v1: shelf should order s1 before s2 by pinned_at DESC.
        assert (
            await client.put(
                f"/api/v1/stories/{s2_v1.story_id}/versions/{s2_v1.version_id}/pin"
            )
        ).status_code == 204
        assert (
            await client.put(
                f"/api/v1/stories/{s1_v1.story_id}/versions/{s1_v1.version_id}/pin"
            )
        ).status_code == 204

        library = (await client.get("/api/v1/stories")).json()
        assert [item["latest"]["story_id"] for item in library] == [
            str(s2_v1.story_id),
            str(s1_v1.story_id),
        ]
        s1_summary = library[1]
        assert s1_summary["latest"]["version_id"] == str(s1_v2.version_id)
        assert s1_summary["latest"]["title"] == "Звезда (финал)"
        assert s1_summary["pinned"]["version_id"] == str(s1_v1.version_id)
        assert s1_summary["pinned"]["title"] == "Звезда (черновик)"
        assert s1_summary["pinned"]["number"] == 1
        assert s1_summary["pinned_version_id"] == str(s1_v1.version_id)
        assert s1_summary["pinned_at"] is not None

        shelf = (await client.get("/api/v1/stories?pinned=true")).json()
        assert [item["latest"]["story_id"] for item in shelf] == [
            str(s1_v1.story_id),
            str(s2_v1.story_id),
        ]

        versions = (
            await client.get(f"/api/v1/stories/{s1_v1.story_id}/versions")
        ).json()
        assert [item["number"] for item in versions] == [2, 1]

        version = (
            await client.get(
                f"/api/v1/stories/{s1_v1.story_id}/versions/{s1_v2.version_id}"
            )
        ).json()
        assert version["pinned_version_id"] == str(s1_v1.version_id)

        # Unpinning is idempotent and clears pinned metadata.
        assert (
            await client.delete(f"/api/v1/stories/{s1_v1.story_id}/pin")
        ).status_code == 204
        assert (
            await client.delete(f"/api/v1/stories/{s1_v1.story_id}/pin")
        ).status_code == 204
        version_after = (
            await client.get(
                f"/api/v1/stories/{s1_v1.story_id}/versions/{s1_v2.version_id}"
            )
        ).json()
        assert version_after["pinned_version_id"] is None

        # OpenAPI schema exposes the new summary and version fields.
        schema = (await client.get("/openapi.json")).json()["components"]["schemas"]
        assert {"pinned", "pinned_at"} <= set(schema["StorySummary"]["properties"])
        assert "pinned_version_id" in schema["StoryVersion"]["properties"]

        # Deleting removes from both library and shelf.
        assert (
            await client.delete(f"/api/v1/stories/{s2_v1.story_id}")
        ).status_code == 204
        assert (await client.get("/api/v1/stories?pinned=true")).json() == []

    async with _client(store, token="stranger-token") as stranger:
        assert (
            await stranger.get(f"/api/v1/stories/{s1_v1.story_id}/versions")
        ).status_code == 404
        assert (
            await stranger.put(
                f"/api/v1/stories/{s1_v1.story_id}/versions/{s1_v1.version_id}/pin"
            )
        ).status_code == 404
        assert (
            await stranger.delete(f"/api/v1/stories/{s1_v1.story_id}/pin")
        ).status_code == 404
        assert (
            await stranger.delete(f"/api/v1/stories/{s1_v1.story_id}")
        ).status_code == 404

    store.unavailable = True
    async with _client(store) as client:
        assert (await client.get("/api/v1/stories")).status_code == 503
