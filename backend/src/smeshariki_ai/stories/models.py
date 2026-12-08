from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

StoryFormat = Literal["plain_text", "markdown"]


class StoryNotFoundError(Exception):
    """The story, version or clarification is unavailable to the caller."""


class StoryDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    text: Annotated[str, StringConstraints(min_length=1, max_length=60000)]
    base_version_id: UUID | None = None
    format: StoryFormat = "plain_text"

    @field_validator("text")
    @classmethod
    def require_nonblank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Story text must contain non-whitespace characters.")
        return value


@dataclass(frozen=True, slots=True)
class VersionRef:
    story_id: UUID
    version_id: UUID
    number: int
    title: str


@dataclass(frozen=True, slots=True)
class StoryVersion(VersionRef):
    text: str
    base_version_id: UUID | None
    created_at: datetime
    format: StoryFormat
    pinned_version_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class StorySummary:
    latest: VersionRef
    updated_at: datetime
    pinned_version_id: UUID | None
    pinned: VersionRef | None = None
    pinned_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Clarification:
    clarification_id: int
    question: str
    options: tuple[VersionRef, ...]
    resolved: bool


@dataclass(frozen=True, slots=True)
class ClarificationDraft:
    question: str
    options: tuple[VersionRef, ...]


@dataclass(frozen=True, slots=True)
class PendingClarification:
    request: str
    reading_minutes: int | None


@dataclass(frozen=True, slots=True)
class TurnDetails:
    artifact: VersionRef | None = None
    clarification: Clarification | None = None
