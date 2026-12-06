from collections.abc import AsyncIterator, Sequence
from typing import Protocol
from uuid import UUID

from smeshariki_ai.agent import AgentResponse, AgentStreamEvent, Message, UserRequest
from smeshariki_ai.agent.models import StoryIntent
from smeshariki_ai.stories.models import (
    ClarificationDraft,
    StoryDraft,
    StoryVersion,
    VersionRef,
)
from smeshariki_ai.stories.store import StoryStore


class AgentRunner(Protocol):
    def run(
        self, history: Sequence[Message], request: UserRequest
    ) -> AsyncIterator[AgentStreamEvent]: ...


class StoryGeneration:
    def __init__(self, agent: AgentRunner, store: StoryStore) -> None:
        self._agent = agent
        self._store = store

    async def context(
        self, owner_id: UUID, dialog_id: UUID, request: UserRequest
    ) -> UserRequest:
        base = None
        if request.reply_to_version_id is not None:
            base = await self._store.dialog_version(
                owner_id, dialog_id, request.reply_to_version_id
            )
        return request.model_copy(
            update={
                "story_context": base,
                "story_options": await self._store.dialog_versions(owner_id, dialog_id),
            }
        )

    async def generate(
        self,
        history: Sequence[Message],
        request: UserRequest,
        *,
        base: StoryVersion | None,
        title: str,
    ) -> StoryDraft:
        generation = request.model_copy(
            update={"story_context": base, "generate_story": True}
        )
        async for event in self._agent.run(history, generation):
            if isinstance(event, AgentResponse):
                return StoryDraft(
                    title=title,
                    text=event.content,
                    format="markdown",
                    base_version_id=base.version_id if base is not None else None,
                )
        raise RuntimeError("Story generation did not return a final response.")

    async def interpret(
        self,
        owner_id: UUID,
        dialog_id: UUID,
        history: Sequence[Message],
        request: UserRequest,
        intent: StoryIntent,
    ) -> StoryDraft | ClarificationDraft | str:
        if intent.action == "create":
            return await self.generate(
                history, request, base=None, title=intent.title or "Новая сказка"
            )

        versions = request.story_options or ()
        target = request.reply_to_version_id or intent.version_id
        if request.story_context is not None:
            return await self.generate(
                history,
                request,
                base=request.story_context,
                title=request.story_context.title,
            )
        if intent.action == "revise" and any(
            item.version_id == target for item in versions
        ):
            assert target is not None
            base = await self._store.dialog_version(owner_id, dialog_id, target)
            return await self.generate(history, request, base=base, title=base.title)

        latest: dict[UUID, VersionRef] = {}
        for item in versions:
            latest.setdefault(item.story_id, item)
        if len(latest) > 1:
            return ClarificationDraft(
                "Какую сказку переделать?", tuple(latest.values())
            )
        if latest:
            option = next(iter(latest.values()))
            base = await self._store.dialog_version(
                owner_id, dialog_id, option.version_id
            )
            return await self.generate(history, request, base=base, title=base.title)
        return "Какую сказку вы хотите переделать?"
