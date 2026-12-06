from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response

from smeshariki_ai.api.auth import current_user
from smeshariki_ai.auth import User
from smeshariki_ai.dialogs import DialogStoreUnavailableError
from smeshariki_ai.stories.models import (
    StoryNotFoundError,
    StorySummary,
    StoryVersion,
    VersionRef,
)
from smeshariki_ai.stories.store import StoryStore

CurrentUser = Annotated[User, Depends(current_user)]


@contextmanager
def story_errors() -> Iterator[None]:
    try:
        yield
    except StoryNotFoundError as error:
        raise HTTPException(404, "Story resource not found.") from error
    except DialogStoreUnavailableError as error:
        raise HTTPException(503, "Story service is unavailable.") from error


def story_routes(store: StoryStore) -> APIRouter:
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
            return await store.version(user.id, story_id, version_id)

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
