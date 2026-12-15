import asyncio
import logging
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

from smeshariki_ai.agent import (
    Agent,
    AgentConfig,
    LLMResponse,
    LLMTextDelta,
    ToolRegistry,
    UserRequest,
)
from smeshariki_ai.agent.models import Skill
from smeshariki_ai.agent.prompts import load_system_prompt
from smeshariki_ai.agent.router import SkillRouter
from smeshariki_ai.application import (
    AgentService,
    DialogEventType,
    InMemoryDialogEventBroker,
)
from smeshariki_ai.application.story_generation import StoryGeneration
from smeshariki_ai.dialogs import InMemoryHistoryStore
from smeshariki_ai.stories.models import (
    ClarificationDraft,
    StoryVersion,
    VersionRef,
)
from smeshariki_ai.stories.store import StoryStore


class Script:
    def __init__(self, *answers):
        self.calls = []
        self.answers = iter(answers)

    async def stream(self, messages, tools, max_tokens=None):
        self.calls.append(messages)
        chunks = next(self.answers)
        for chunk in chunks:
            yield LLMTextDelta(content=chunk)
        yield LLMResponse(content="".join(chunks))


async def test_private_route_error_is_not_streamed_or_saved(caplog):
    caplog.set_level(logging.INFO)
    provider = Script(("writer", " private"))
    history = InMemoryHistoryStore()
    agent = Agent(provider, ToolRegistry(()), AgentConfig(system_prompt="test"))
    service = AgentService(
        agent, history, InMemoryDialogEventBroker(), router=SkillRouter(provider)
    )
    owner = uuid4()
    dialog = await service.start_dialog(owner)
    sub = await service.subscribe(owner, dialog)
    try:
        async with asyncio.timeout(2):
            await service.submit(owner, dialog, UserRequest(content="private request"))
            assert (await sub.receive()).type is DialogEventType.MESSAGE_START
            assert (await sub.receive()).type is DialogEventType.MESSAGE_ERROR
        assert await history.get(owner, dialog) == ()
        assert len(provider.calls) == 1
        assert "private" not in caplog.text
    finally:
        await service.shutdown()


async def test_edit_resolves_title_version_and_ambiguity_within_dialog():
    store = AsyncMock(spec=StoryStore)
    generation = StoryGeneration(AsyncMock(), store)
    owner, dialog = uuid4(), uuid4()
    first = VersionRef(uuid4(), uuid4(), 1, "Лунный Ёжик")
    second = VersionRef(first.story_id, uuid4(), 2, first.title)
    other = VersionRef(uuid4(), uuid4(), 1, "Кот")
    store.dialog_versions.return_value = (second, other, first)

    async def resolve(content, reply=None):
        return await generation.context(
            owner,
            dialog,
            UserRequest(content=content, skill=Skill.EDITOR, reply_to_version_id=reply),
        )

    assert await resolve("Сделай покороче") == ClarificationDraft(
        "Какую сказку переделать?", (second, other)
    )
    store.dialog_version.assert_not_awaited()
    await resolve("Исправь «Лунный ежик», версию № 1")
    store.dialog_version.assert_awaited_once_with(owner, dialog, first.version_id)
    await resolve("Исправь «Лунный Ёжик»")
    store.dialog_version.assert_awaited_with(owner, dialog, second.version_id)
    await resolve("Исправь «Кот»", first.version_id)
    store.dialog_version.assert_awaited_with(owner, dialog, first.version_id)

    store.dialog_versions.return_value = (second, first)
    await resolve("Сделай короче")
    store.dialog_version.assert_awaited_with(owner, dialog, second.version_id)
    store.dialog_version.reset_mock()
    assert isinstance(await resolve("Исправь версию 99"), str)
    assert isinstance(await resolve("Переделай сказку «Другая»"), str)
    store.dialog_versions.return_value = ()
    assert isinstance(await resolve("Переделай"), str)
    store.dialog_version.assert_not_awaited()


async def test_attached_version_goes_to_assistant_after_routing_without_editing():
    history = InMemoryHistoryStore()
    store = AsyncMock(spec=StoryStore)
    story = StoryVersion(
        uuid4(),
        uuid4(),
        1,
        "{{ 9*9 }}",
        "Он вернулся за {{ skill }}.",
        None,
        datetime.now(UTC),
        "markdown",
    )
    store.dialog_version.return_value = story
    provider = Script(("assis", "tant"), ("Он забыл подарок.",))
    agent = Agent(
        provider, ToolRegistry(()), AgentConfig(system_prompt=load_system_prompt())
    )
    service = AgentService(
        agent, history, InMemoryDialogEventBroker(), store, router=SkillRouter(provider)
    )
    owner = uuid4()
    dialog = await service.start_dialog(owner)
    sub = await service.subscribe(owner, dialog)
    try:
        async with asyncio.timeout(2):
            await service.submit(
                owner,
                dialog,
                UserRequest(
                    content="Почему он вернулся?", reply_to_version_id=story.version_id
                ),
            )
            assert (await sub.receive()).type is DialogEventType.MESSAGE_START
            assert (await sub.receive()).delta == "Он забыл подарок."
            assert (await sub.receive()).type is DialogEventType.MESSAGE_END
        route, chat = provider.calls
        assert len(route) == 2
        assert all(story.text not in m.content for m in route)
        assert story.text in chat[-2].content
        assert story.title in chat[-2].content
        assert str(story.version_id) not in chat[-2].content
        store.save_turn.assert_not_awaited()
        store.dialog_versions.assert_not_awaited()
    finally:
        await service.shutdown()
