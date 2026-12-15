import logging

import pytest

from smeshariki_ai.agent import (
    InvalidLLMResponseError,
    LLMResponse,
    LLMTextDelta,
    Message,
    MessageRole,
    ToolCall,
)
from smeshariki_ai.agent.models import Skill
from smeshariki_ai.agent.router import SkillRouter


class Provider:
    def __init__(self, *events):
        self.events = events
        self.calls = []

    async def stream(self, messages, tools, max_tokens=None):
        self.calls.append((messages, tools))
        for event in self.events:
            yield event


@pytest.mark.parametrize("skill", ["assistant", "writer", "editor"])
async def test_router_uses_only_last_reply_and_new_request(skill):
    provider = Provider(
        LLMTextDelta(content=" " + skill[:2]),
        LLMTextDelta(content=skill[2:] + "\n"),
        LLMResponse(content=" " + skill + "\n"),
    )
    router = SkillRouter(provider)
    history = (
        Message(role="assistant", content="old answer"),
        Message(role="user", content="old question"),
        Message(role="assistant", content="Сказка готова."),
    )
    assert await router.select(history, "новый запрос") is Skill(skill)
    ((messages, tools),) = provider.calls
    assert not tools
    assert messages[0].role is MessageRole.SYSTEM
    assert all(item.value in messages[0].content for item in Skill)
    assert [(m.role, m.content) for m in messages[1:]] == [
        (MessageRole.ASSISTANT, "Сказка готова."),
        (MessageRole.USER, "новый запрос"),
    ]
    await router.select((), "первый запрос")
    assert [m.role for m in provider.calls[1][0]] == [
        MessageRole.SYSTEM,
        MessageRole.USER,
    ]


@pytest.mark.parametrize(
    "events",
    [
        (),
        (LLMResponse(content=""),),
        (LLMResponse(content="Writer"),),
        (LLMResponse(content="writer because private"),),
        (LLMResponse(content="critic"),),
        (LLMResponse(tool_calls=(ToolCall(id="1", name="private", arguments={}),)),),
        (LLMTextDelta(content="private"), LLMResponse(content="editor")),
        (LLMResponse(content="writer"), LLMResponse(content="editor")),
    ],
)
async def test_invalid_route_has_no_fallback_or_output(events, caplog):
    caplog.set_level(logging.DEBUG)
    with pytest.raises(InvalidLLMResponseError) as error:
        await SkillRouter(Provider(*events)).select((), "private")
    assert "private" not in str(error.value) + caplog.text
