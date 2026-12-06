from enum import StrEnum
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from smeshariki_ai.stories.models import TurnDetails


class DialogEventType(StrEnum):
    MESSAGE_START = "message_start"
    MESSAGE_DELTA = "message_delta"
    MESSAGE_END = "message_end"
    MESSAGE_ERROR = "message_error"
    RESYNC = "resync"


class DialogEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: DialogEventType
    run_id: UUID | None = None
    stream_id: str | None = None
    delta_index: int | None = None
    delta: str | None = None
    code: str | None = None
    message: str | None = None
    # Id of the saved assistant answer, sent with message_end.
    message_id: int | None = None
    turn: TurnDetails | None = None


class DialogSubscription(Protocol):
    @property
    def dialog_id(self) -> UUID: ...

    @property
    def closed(self) -> bool: ...

    async def receive(self) -> DialogEvent | None: ...
