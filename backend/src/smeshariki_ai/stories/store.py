from typing import Protocol
from uuid import UUID

from smeshariki_ai.stories.models import (
    ClarificationDraft,
    PendingClarification,
    StoryDraft,
    StorySummary,
    StoryVersion,
    TurnDetails,
    VersionRef,
)


class StoryStore(Protocol):
    async def library(
        self, owner_id: UUID, *, pinned: bool
    ) -> tuple[StorySummary, ...]: ...

    async def versions(
        self, owner_id: UUID, story_id: UUID
    ) -> tuple[VersionRef, ...]: ...

    async def version(
        self, owner_id: UUID, story_id: UUID, version_id: UUID
    ) -> StoryVersion: ...

    async def delete(self, owner_id: UUID, story_id: UUID) -> None: ...

    async def pin(
        self, owner_id: UUID, story_id: UUID, version_id: UUID | None
    ) -> None: ...

    async def dialog_versions(
        self, owner_id: UUID, dialog_id: UUID
    ) -> tuple[VersionRef, ...]: ...

    async def dialog_version(
        self, owner_id: UUID, dialog_id: UUID, version_id: UUID
    ) -> StoryVersion: ...

    async def details(
        self, owner_id: UUID, dialog_id: UUID
    ) -> dict[int, TurnDetails]: ...

    async def pending(
        self, owner_id: UUID, dialog_id: UUID, clarification_id: int, version_id: UUID
    ) -> PendingClarification | None: ...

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
    ) -> tuple[int, TurnDetails] | None: ...
