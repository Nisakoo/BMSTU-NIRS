from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response

from smeshariki_ai.api.audio import audio_response, require_speech, speech_errors
from smeshariki_ai.api.auth import current_user
from smeshariki_ai.api.schemas import AudioRequest
from smeshariki_ai.auth import User
from smeshariki_ai.dialogs import DialogStoreUnavailableError
from smeshariki_ai.speech.service import NarratorSpeechService
from smeshariki_ai.stories.models import (
    StoryNotFoundError,
    StorySummary,
    VersionRef,
)
from smeshariki_ai.stories.models import (
    StoryVersion as StoredStoryVersion,
)
from smeshariki_ai.stories.store import StoryStore

CurrentUser = Annotated[User, Depends(current_user)]


@dataclass(frozen=True, slots=True)
class StoryVersion(StoredStoryVersion):
    audio_voices: tuple[str, ...] = ()


@contextmanager
def story_errors() -> Iterator[None]:
    try:
        yield
    except StoryNotFoundError as error:
        raise HTTPException(404, "Story resource not found.") from error
    except DialogStoreUnavailableError as error:
        raise HTTPException(503, "Story service is unavailable.") from error


def story_routes(
    store: StoryStore, speech: NarratorSpeechService | None = None
) -> APIRouter:
    router = APIRouter(prefix="/stories", dependencies=[Depends(current_user)])

    @router.get("")
    async def library(
        user: CurrentUser, pinned: bool = False
    ) -> tuple[StorySummary, ...]:
        with story_errors():
            return await store.library(user.id, pinned=pinned)

    @router.get("/{story_id}/versions")
    async def versions(user: CurrentUser, story_id: UUID) -> tuple[VersionRef, ...]:
        with story_errors():
            return await store.versions(user.id, story_id)

    @router.get("/{story_id}/versions/{version_id}")
    async def read_version(
        user: CurrentUser, story_id: UUID, version_id: UUID
    ) -> StoryVersion:
        with story_errors():
            version = await store.version(user.id, story_id, version_id)
        voices = await speech.available_voices([version_id]) if speech else {}
        return StoryVersion(
            **asdict(version), audio_voices=tuple(sorted(voices.get(version_id, ())))
        )

    @router.post("/{story_id}/versions/{version_id}/audio", status_code=202)
    async def start_audio(
        user: CurrentUser,
        story_id: UUID,
        version_id: UUID,
        body: AudioRequest | None = None,
    ) -> dict[str, str]:
        with story_errors(), speech_errors():
            version = await store.version(user.id, story_id, version_id)
            await require_speech(speech).request_story(
                version, body.voice if body else None
            )
        return {"status": "pending"}

    @router.get("/{story_id}/versions/{version_id}/audio")
    async def get_audio(
        user: CurrentUser,
        story_id: UUID,
        version_id: UUID,
        voice: str | None = None,
        download: bool = False,
        poll: bool = False,
    ) -> Response:
        with story_errors(), speech_errors():
            version = await store.version(user.id, story_id, version_id)
            payload = await require_speech(speech).get_story(version, voice, poll=poll)
        return audio_response(payload, version_id, download)

    @router.delete("/{story_id}", status_code=204)
    async def delete_story(user: CurrentUser, story_id: UUID) -> Response:
        with story_errors():
            await store.delete(user.id, story_id)
        return Response(status_code=204)

    @router.put("/{story_id}/versions/{version_id}/pin", status_code=204)
    async def pin(user: CurrentUser, story_id: UUID, version_id: UUID) -> Response:
        with story_errors():
            await store.pin(user.id, story_id, version_id)
        return Response(status_code=204)

    @router.delete("/{story_id}/pin", status_code=204)
    async def unpin(user: CurrentUser, story_id: UUID) -> Response:
        with story_errors():
            await store.pin(user.id, story_id, None)
        return Response(status_code=204)

    return router
