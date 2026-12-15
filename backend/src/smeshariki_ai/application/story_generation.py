import re
from collections.abc import AsyncIterator, Sequence
from typing import Protocol
from uuid import UUID

from smeshariki_ai.agent import AgentResponse, AgentStreamEvent, Message, UserRequest
from smeshariki_ai.agent.models import Skill
from smeshariki_ai.stories.models import (
    ClarificationDraft,
    StoryDraft,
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
    ) -> UserRequest | ClarificationDraft | str:
        target = request.reply_to_version_id
        if request.skill is Skill.WRITER:
            return request
        if request.skill is Skill.EDITOR and target is None:
            options = _edit_options(
                request.content, await self._store.dialog_versions(owner_id, dialog_id)
            )
            if not options:
                return "Какую сказку вы хотите переделать?"
            if len(options) > 1:
                return ClarificationDraft("Какую сказку переделать?", options)
            target = options[0].version_id
        if target is None:
            return request
        story = await self._store.dialog_version(owner_id, dialog_id, target)
        return request.model_copy(update={"story_context": story})

    async def generate(
        self, history: Sequence[Message], request: UserRequest
    ) -> StoryDraft:
        async for event in self._agent.run(history, request):
            if isinstance(event, AgentResponse):
                if request.skill is Skill.EDITOR:
                    base = request.story_context
                    if base is None:
                        raise RuntimeError("Missing revision target.")
                    return StoryDraft(
                        title=base.title,
                        text=event.content,
                        format="markdown",
                        base_version_id=base.version_id,
                    )
                title, _, body = event.content.partition("\n")
                return StoryDraft(
                    title=title,
                    text=body.lstrip("\r\n"),
                    format="markdown",
                )
        raise RuntimeError("Story generation did not return a final response.")


def _normalize(text: str) -> str:
    return text.casefold().replace("ё", "е")


def _edit_options(
    content: str, versions: Sequence[VersionRef]
) -> tuple[VersionRef, ...]:
    """Narrow the dialog's versions, retaining the newest match per story."""
    query = _normalize(content)
    number = re.search(r"\bверси[юия]\s*№?\s*(\d+)\b", query)
    titles = {_normalize(item.title) for item in versions}
    explicit = re.search(
        r'\b(?:сказк[ауеи]|истори[яию]|названием|переделай|исправь|перепиши)\s+[«"]([^»"]+)[»"]',
        query,
    )
    if explicit and explicit[1] not in titles:
        return ()
    quoted = re.findall(r'[«"]([^»"]+)[»"]', query)
    named = titles.intersection(quoted)
    if not named:
        named = {
            title
            for title in titles
            if re.search(r"(?<!\w)" + re.escape(title) + r"(?!\w)", query)
        }

    latest: dict[UUID, VersionRef] = {}
    for item in versions:
        if named and _normalize(item.title) not in named:
            continue
        if number and str(item.number) != number[1]:
            continue
        if item.story_id not in latest or item.number > latest[item.story_id].number:
            latest[item.story_id] = item
    return tuple(latest.values())
