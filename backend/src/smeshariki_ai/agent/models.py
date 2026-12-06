from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from smeshariki_ai.stories.models import StoryVersion, VersionRef

NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
NonEmptyFragment = Annotated[str, StringConstraints(min_length=1)]


class AgentModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MessageRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class LLMResultType(StrEnum):
    FINAL = "final"
    TOOL_CALL = "tool_call"
    INVALID = "invalid"


class ToolCall(AgentModel):
    id: NonEmptyString
    name: NonEmptyString
    arguments: dict[str, Any] = Field(default_factory=dict)


ReadingMinutes = Literal[2, 5, 10]


class UserRequest(AgentModel):
    content: NonEmptyString
    # Desired story length in minutes of reading; None leaves it to the model.
    reading_minutes: ReadingMinutes | None = None
    reply_to_version_id: UUID | None = None
    story_options: tuple[VersionRef, ...] | None = None
    story_context: StoryVersion | None = None
    generate_story: bool = False


class AgentConfig(AgentModel):
    system_prompt: str
    max_iterations: int = Field(default=4, gt=0)
    max_tool_calls_per_response: int = Field(default=4, gt=0)


class ToolDefinition(AgentModel):
    name: NonEmptyString
    description: NonEmptyString
    parameters: dict[str, Any]


class ToolError(AgentModel):
    code: NonEmptyString
    message: NonEmptyString


class ToolResult(AgentModel):
    call_id: NonEmptyString
    name: NonEmptyString
    output: Any = None
    error: ToolError | None = None

    @property
    def is_error(self) -> bool:
        return self.error is not None


class Message(AgentModel):
    role: MessageRole
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    # Model reasoning of a tool-call turn; sent back to the model only.
    reasoning_content: str | None = None
    tool_result: ToolResult | None = None
    tool_call_id: str | None = None
    tool_name: str | None = None


class LLMResponse(AgentModel):
    content: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    reasoning_content: str | None = None


class LLMTextDelta(AgentModel):
    content: NonEmptyFragment


class AgentTextDelta(AgentModel):
    content: NonEmptyFragment


class AgentResponse(AgentModel):
    content: str


class StoryIntent(AgentModel):
    action: Literal["create", "revise", "clarify"]
    title: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
        ]
        | None
    ) = None
    version_id: UUID | None = None
