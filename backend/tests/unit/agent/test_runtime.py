import asyncio
import logging
from collections.abc import AsyncIterator, Sequence
from typing import ClassVar

import pytest
from pydantic import BaseModel, ConfigDict

from smeshariki_ai.agent.errors import (
    AgentIterationLimitError,
    InvalidLLMResponseError,
)
from smeshariki_ai.agent.models import (
    AgentConfig,
    AgentResponse,
    AgentTextDelta,
    LLMResponse,
    LLMResultType,
    LLMTextDelta,
    Message,
    MessageRole,
    StoryIntent,
    ToolCall,
    ToolDefinition,
    UserRequest,
)
from smeshariki_ai.agent.providers import LLMProvider, LLMStreamEvent
from smeshariki_ai.agent.runtime import Agent, AgentStreamEvent
from smeshariki_ai.agent.tools import Tool, ToolRegistry


class ScriptedLLMProvider(LLMProvider):
    def __init__(
        self,
        responses: Sequence[LLMResponse | Sequence[LLMStreamEvent]],
    ) -> None:
        self._responses = tuple(
            (
                (
                    *(
                        (LLMTextDelta(content=response.content),)
                        if response.content
                        else ()
                    ),
                    response,
                )
                if isinstance(response, LLMResponse)
                else tuple(response)
            )
            for response in responses
        )
        self.calls: list[tuple[tuple[Message, ...], tuple[ToolDefinition, ...]]] = []
        self.max_tokens_calls: list[int | None] = []

    async def stream(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolDefinition],
        max_tokens: int | None = None,
    ) -> AsyncIterator[LLMStreamEvent]:
        self.calls.append((tuple(messages), tuple(tools)))
        self.max_tokens_calls.append(max_tokens)
        for event in self._responses[len(self.calls) - 1]:
            yield event


class EchoArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str


class RecordingTool(Tool):
    name: ClassVar[str] = "echo"
    description: ClassVar[str] = "Return the supplied text."
    arguments_model: ClassVar[type[BaseModel]] = EchoArguments

    def __init__(self) -> None:
        self.calls: list[EchoArguments] = []

    async def execute(self, arguments: BaseModel) -> object:
        assert isinstance(arguments, EchoArguments)
        self.calls.append(arguments)
        return {"echo": arguments.text}


class CancellingTool(Tool):
    name: ClassVar[str] = "cancelling"
    description: ClassVar[str] = "Cancels the running task."
    arguments_model: ClassVar[type[BaseModel]] = EchoArguments

    async def execute(self, arguments: BaseModel) -> object:
        raise asyncio.CancelledError


class FailingTool(Tool):
    name: ClassVar[str] = "failing"
    description: ClassVar[str] = "Always fails."
    arguments_model: ClassVar[type[BaseModel]] = EchoArguments

    async def execute(self, arguments: BaseModel) -> object:
        raise RuntimeError("private failure detail")


def make_agent(
    provider: LLMProvider,
    tools: Sequence[Tool] = (),
    *,
    max_iterations: int = 4,
    max_tool_calls_per_response: int = 4,
) -> Agent:
    return Agent(
        llm_provider=provider,
        tool_registry=ToolRegistry(tools),
        config=AgentConfig(
            system_prompt="You are a Smeshariki expert.",
            max_iterations=max_iterations,
            max_tool_calls_per_response=max_tool_calls_per_response,
        ),
    )


async def collect_agent_events(
    agent: Agent,
    history: Sequence[Message],
    request: UserRequest,
) -> list[AgentStreamEvent]:
    return [event async for event in agent.run(history, request)]


@pytest.mark.parametrize(
    ("response", "expected_type"),
    [
        (LLMResponse(content=""), LLMResultType.FINAL),
        (
            LLMResponse(tool_calls=(ToolCall(id="call-1", name="echo", arguments={}),)),
            LLMResultType.TOOL_CALL,
        ),
        (
            LLMResponse(
                tool_calls=(
                    ToolCall(id="call-1", name="echo", arguments={}),
                    ToolCall(id="call-2", name="echo", arguments={}),
                )
            ),
            LLMResultType.TOOL_CALL,
        ),
        (LLMResponse(), LLMResultType.INVALID),
    ],
)
def test_llm_response_classification_uses_explicit_status(
    response: LLMResponse,
    expected_type: LLMResultType,
) -> None:
    assert Agent._result_type(response) is expected_type


@pytest.mark.asyncio
async def test_direct_empty_response_preserves_history_and_builds_context() -> None:
    provider = ScriptedLLMProvider([LLMResponse(content="")])
    history = (
        Message(role=MessageRole.USER, content="Earlier question"),
        Message(role=MessageRole.ASSISTANT, content="Earlier answer"),
    )
    original_history = tuple(history)
    tool = RecordingTool()

    events = await collect_agent_events(
        make_agent(provider, [tool]),
        history,
        UserRequest(content="Current question"),
    )

    assert events == [AgentResponse(content="")]
    assert history == original_history
    messages, definitions = provider.calls[0]
    assert [(message.role, message.content) for message in messages] == [
        (MessageRole.SYSTEM, "You are a Smeshariki expert."),
        (MessageRole.USER, "Earlier question"),
        (MessageRole.ASSISTANT, "Earlier answer"),
        (MessageRole.USER, "Current question"),
    ]
    assert [definition.name for definition in definitions] == ["echo"]


@pytest.mark.asyncio
async def test_run_yields_final_text_incrementally() -> None:
    script = [
        LLMTextDelta(content="Привет"),
        LLMTextDelta(content=", Крош!"),
        LLMResponse(content="Привет, Крош!"),
    ]
    streaming_provider = ScriptedLLMProvider([script])

    events = [
        event
        async for event in make_agent(streaming_provider).run(
            (), UserRequest(content="question")
        )
    ]

    assert events == [
        AgentTextDelta(content="Привет"),
        AgentTextDelta(content=", Крош!"),
        AgentResponse(content="Привет, Крош!"),
    ]


@pytest.mark.asyncio
async def test_run_hides_tool_iteration_and_yields_only_final_text() -> None:
    tool_call = ToolCall(id="call-1", name="echo", arguments={"text": "hello"})
    provider = ScriptedLLMProvider(
        [
            [LLMResponse(tool_calls=(tool_call,))],
            [
                LLMTextDelta(content="do"),
                LLMTextDelta(content="ne"),
                LLMResponse(content="done"),
            ],
        ]
    )

    events = [
        event
        async for event in make_agent(provider, [RecordingTool()]).run(
            (), UserRequest(content="Use a tool")
        )
    ]

    assert events == [
        AgentTextDelta(content="do"),
        AgentTextDelta(content="ne"),
        AgentResponse(content="done"),
    ]


@pytest.mark.asyncio
async def test_run_rejects_terminal_text_that_differs_from_deltas() -> None:
    provider = ScriptedLLMProvider(
        [[LLMTextDelta(content="partial"), LLMResponse(content="different")]]
    )

    stream = make_agent(provider).run((), UserRequest(content="question"))
    assert await anext(stream) == AgentTextDelta(content="partial")
    with pytest.raises(InvalidLLMResponseError):
        await anext(stream)


@pytest.mark.asyncio
async def test_tool_call_is_added_with_structured_result_before_final_response() -> (
    None
):
    tool_call = ToolCall(id="call-1", name="echo", arguments={"text": "hello"})
    provider = ScriptedLLMProvider(
        [
            LLMResponse(tool_calls=(tool_call,)),
            LLMResponse(content="done"),
        ]
    )
    tool = RecordingTool()

    events = await collect_agent_events(
        make_agent(provider, [tool]), (), UserRequest(content="Use a tool")
    )

    assert events[-1] == AgentResponse(content="done")
    assert tool.calls == [EchoArguments(text="hello")]
    second_context, _ = provider.calls[1]
    assert second_context[-2].role is MessageRole.ASSISTANT
    assert second_context[-2].tool_calls == (tool_call,)
    assert second_context[-1].role is MessageRole.TOOL
    assert second_context[-1].tool_result is not None
    assert second_context[-1].tool_result.output == {"echo": "hello"}


@pytest.mark.asyncio
async def test_several_tool_calls_run_in_order_before_final_response() -> None:
    calls = (
        ToolCall(id="call-1", name="echo", arguments={"text": "Крош"}),
        ToolCall(id="call-2", name="echo", arguments={"text": "Ёжик"}),
    )
    provider = ScriptedLLMProvider(
        [LLMResponse(tool_calls=calls), LLMResponse(content="story")]
    )
    tool = RecordingTool()

    events = await collect_agent_events(
        make_agent(provider, [tool]), (), UserRequest(content="Tell a story")
    )

    assert events[-1] == AgentResponse(content="story")
    assert tool.calls == [EchoArguments(text="Крош"), EchoArguments(text="Ёжик")]
    assert len(provider.calls) == 2
    second_context, _ = provider.calls[1]
    assistant, *results = second_context[-3:]
    assert assistant.role is MessageRole.ASSISTANT
    assert assistant.tool_calls == calls
    assert [result.role for result in results] == [MessageRole.TOOL] * 2
    assert [result.tool_call_id for result in results] == ["call-1", "call-2"]
    assert [result.tool_result.output for result in results if result.tool_result] == [
        {"echo": "Крош"},
        {"echo": "Ёжик"},
    ]


@pytest.mark.asyncio
async def test_tool_calls_beyond_the_limit_get_an_error_without_running() -> None:
    calls = tuple(
        ToolCall(id=f"call-{number}", name="echo", arguments={"text": str(number)})
        for number in (1, 2, 3)
    )
    provider = ScriptedLLMProvider(
        [LLMResponse(tool_calls=calls), LLMResponse(content="done")]
    )
    tool = RecordingTool()

    await collect_agent_events(
        make_agent(provider, [tool], max_tool_calls_per_response=2),
        (),
        UserRequest(content="question"),
    )

    assert tool.calls == [EchoArguments(text="1"), EchoArguments(text="2")]
    second_context, _ = provider.calls[1]
    results = [message.tool_result for message in second_context[-3:]]
    assert [result.call_id for result in results if result] == [
        "call-1",
        "call-2",
        "call-3",
    ]
    assert results[0] is not None and not results[0].is_error
    assert results[2] is not None and results[2].error is not None
    assert results[2].error.code == "tool_call_limit_exceeded"


@pytest.mark.parametrize("limit", [0, -1])
def test_tool_call_limit_must_be_positive(limit: int) -> None:
    with pytest.raises(ValueError):
        AgentConfig(system_prompt="prompt", max_tool_calls_per_response=limit)


def test_tool_call_limit_defaults_to_four() -> None:
    assert AgentConfig(system_prompt="prompt").max_tool_calls_per_response == 4


@pytest.mark.asyncio
async def test_cancellation_during_second_tool_call_propagates() -> None:
    calls = (
        ToolCall(id="call-1", name="echo", arguments={"text": "first"}),
        ToolCall(id="call-2", name="cancelling", arguments={"text": "second"}),
    )
    provider = ScriptedLLMProvider([LLMResponse(tool_calls=calls)])
    tool = RecordingTool()

    with pytest.raises(asyncio.CancelledError):
        await collect_agent_events(
            make_agent(provider, [tool, CancellingTool()]),
            (),
            UserRequest(content="question"),
        )

    assert tool.calls == [EchoArguments(text="first")]


@pytest.mark.asyncio
async def test_runtime_logs_each_of_several_tool_calls_without_payload(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="smeshariki_ai.agent.runtime")
    calls = tuple(
        ToolCall(id=f"call-{number}", name="echo", arguments={"text": "private arg"})
        for number in (1, 2, 3)
    )
    provider = ScriptedLLMProvider(
        [LLMResponse(tool_calls=calls), LLMResponse(content="private output")]
    )

    await collect_agent_events(
        make_agent(provider, [RecordingTool()], max_tool_calls_per_response=2),
        (),
        UserRequest(content="private request"),
    )

    llm_completed = [
        r for r in caplog.records if r.getMessage().startswith("agent.llm.completed")
    ]
    assert llm_completed[0].tool_call_count == 3
    assert llm_completed[1].tool_call_count == 0
    completed = [
        r for r in caplog.records if r.getMessage().startswith("agent.tool.completed")
    ]
    assert [r.tool_call_id for r in completed] == ["call-1", "call-2", "call-3"]
    assert [r.tool_status for r in completed] == ["success", "success", "error"]
    assert all(
        private not in caplog.text
        for private in ("private arg", "private output", "private request")
    )


@pytest.mark.asyncio
async def test_reasoning_is_returned_with_tool_calls_and_not_to_the_user() -> None:
    tool_call = ToolCall(id="call-1", name="echo", arguments={"text": "hello"})
    provider = ScriptedLLMProvider(
        [
            LLMResponse(tool_calls=(tool_call,), reasoning_content="private plan"),
            LLMResponse(content="done"),
        ]
    )

    events = await collect_agent_events(
        make_agent(provider, [RecordingTool()]), (), UserRequest(content="Use a tool")
    )

    assert events == [AgentTextDelta(content="done"), AgentResponse(content="done")]
    second_context, _ = provider.calls[1]
    assert second_context[-2].tool_calls == (tool_call,)
    assert second_context[-2].reasoning_content == "private plan"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        LLMResponse(
            content="ambiguous",
            tool_calls=(ToolCall(id="call-1", name="echo", arguments={}),),
        ),
        LLMResponse(),
    ],
    ids=["text-and-tool", "empty-shape"],
)
async def test_invalid_llm_response_is_rejected(response: LLMResponse) -> None:
    provider = ScriptedLLMProvider([response])

    with pytest.raises(InvalidLLMResponseError):
        await collect_agent_events(
            make_agent(provider), (), UserRequest(content="question")
        )

    assert len(provider.calls) == 1


@pytest.mark.asyncio
async def test_iteration_limit_stops_before_fifth_llm_call() -> None:
    responses = [
        LLMResponse(
            tool_calls=(ToolCall(id=f"call-{iteration}", name="missing", arguments={}),)
        )
        for iteration in range(4)
    ]
    provider = ScriptedLLMProvider(responses)

    with pytest.raises(AgentIterationLimitError):
        await collect_agent_events(
            make_agent(provider), (), UserRequest(content="question")
        )

    assert len(provider.calls) == 4


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool_call", "tools", "expected_code"),
    [
        (
            ToolCall(id="call-1", name="missing", arguments={}),
            (),
            "tool_not_found",
        ),
        (
            ToolCall(id="call-1", name="echo", arguments={"wrong": "value"}),
            (RecordingTool(),),
            "invalid_arguments",
        ),
        (
            ToolCall(id="call-1", name="failing", arguments={"text": "value"}),
            (FailingTool(),),
            "tool_execution_failed",
        ),
    ],
)
async def test_tool_error_is_returned_to_llm_and_loop_continues(
    tool_call: ToolCall,
    tools: Sequence[Tool],
    expected_code: str,
) -> None:
    provider = ScriptedLLMProvider(
        [LLMResponse(tool_calls=(tool_call,)), LLMResponse(content="recovered")]
    )

    events = await collect_agent_events(
        make_agent(provider, tools), (), UserRequest(content="question")
    )

    assert events[-1] == AgentResponse(content="recovered")
    tool_message = provider.calls[1][0][-1]
    assert tool_message.tool_result is not None
    assert tool_message.tool_result.error is not None
    assert tool_message.tool_result.error.code == expected_code


@pytest.mark.asyncio
async def test_runtime_logs_events_without_context_or_tool_payload(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="smeshariki_ai.agent.runtime")
    tool_call = ToolCall(
        id="call-1",
        name="echo",
        arguments={"text": "private tool argument"},
    )
    provider = ScriptedLLMProvider(
        [LLMResponse(tool_calls=(tool_call,)), LLMResponse(content="private output")]
    )

    await collect_agent_events(
        make_agent(provider, [RecordingTool()]),
        (Message(role=MessageRole.USER, content="private history"),),
        UserRequest(content="private request"),
    )

    events = [record.getMessage().split()[0] for record in caplog.records]
    assert events == [
        "agent.run.started",
        "agent.iteration.started",
        "agent.llm.completed",
        "agent.tool.started",
        "agent.tool.completed",
        "agent.iteration.started",
        "agent.llm.completed",
        "agent.run.completed",
    ]
    assert "iteration=1 result_type=tool_call" in caplog.records[2].getMessage()
    assert "tool_name=echo tool_status=success" in caplog.records[4].getMessage()
    assert caplog.records[4].tool_call_id == "call-1"
    assert caplog.records[4].duration_ms >= 0
    assert caplog.records[4].outcome == "completed"
    assert all(
        private_value not in caplog.text
        for private_value in (
            "private history",
            "private request",
            "private tool argument",
            "private output",
        )
    )


@pytest.mark.asyncio
async def test_controlled_failure_is_logged_without_request(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="smeshariki_ai.agent.runtime")
    provider = ScriptedLLMProvider([LLMResponse()])

    with pytest.raises(InvalidLLMResponseError):
        await collect_agent_events(
            make_agent(provider), (), UserRequest(content="private request")
        )

    assert caplog.records[-1].getMessage().startswith("agent.run.failed ")
    assert "error_type=InvalidLLMResponseError" in caplog.records[-1].getMessage()
    assert "private request" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(("minutes", "words"), [(2, 300), (5, 750), (10, 1500)])
async def test_reading_time_adds_a_length_system_message(
    minutes: int, words: int
) -> None:
    provider = ScriptedLLMProvider([LLMResponse(content="История")])
    history = (Message(role=MessageRole.USER, content="earlier"),)

    await collect_agent_events(
        make_agent(provider),
        history,
        UserRequest(content="Крош строит ракету", reading_minutes=minutes),
    )

    messages, _ = provider.calls[0]
    assert messages[0] == Message(
        role=MessageRole.SYSTEM, content="You are a Smeshariki expert."
    )
    assert messages[1] == Message(
        role=MessageRole.SYSTEM,
        content=(
            f"Объём ответа: история примерно на {minutes} минут чтения — "
            f"около {words} слов."
        ),
    )
    assert messages[2:] == (
        *history,
        Message(role=MessageRole.USER, content="Крош строит ракету"),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("minutes", "expected"),
    [(2, 1200), (5, 3000), (10, 6000), (None, None)],
)
async def test_reading_time_sets_max_tokens(
    minutes: int | None, expected: int | None
) -> None:
    provider = ScriptedLLMProvider([LLMResponse(content="История")])

    await collect_agent_events(
        make_agent(provider),
        (),
        UserRequest(content="Крош строит ракету", reading_minutes=minutes),
    )

    assert provider.max_tokens_calls == [expected]


@pytest.mark.asyncio
async def test_max_tokens_is_passed_to_each_llm_iteration() -> None:
    provider = ScriptedLLMProvider(
        [
            LLMResponse(tool_calls=(ToolCall(id="call-1", name="echo", arguments={}),)),
            LLMResponse(content="История"),
        ]
    )

    await collect_agent_events(
        make_agent(provider, [RecordingTool()]),
        (),
        UserRequest(content="Крош строит ракету", reading_minutes=2),
    )

    assert provider.max_tokens_calls == [1200, 1200]


@pytest.mark.asyncio
async def test_no_reading_time_adds_no_length_message() -> None:
    provider = ScriptedLLMProvider([LLMResponse(content="История")])

    await collect_agent_events(
        make_agent(provider), (), UserRequest(content="Крош строит ракету")
    )

    messages, _ = provider.calls[0]
    assert [message.role for message in messages] == [
        MessageRole.SYSTEM,
        MessageRole.USER,
    ]


@pytest.mark.parametrize("minutes", [0, 3, 7, 15])
def test_reading_time_accepts_only_supported_values(minutes: int) -> None:
    with pytest.raises(ValueError):
        UserRequest(content="Крош", reading_minutes=minutes)


async def test_story_action_routes_a_document_without_streaming_it_as_chat() -> None:
    provider = ScriptedLLMProvider(
        [
            LLMResponse(
                tool_calls=(
                    ToolCall(
                        id="new-story",
                        name="story_action",
                        arguments={"action": "create", "title": "Звезда"},
                    ),
                )
            ),
            LLMResponse(content="Однажды на поляну упала звезда."),
            LLMResponse(content="Герои решили ей помочь."),
        ]
    )
    agent = make_agent(provider)

    request = UserRequest(content="Придумай сказку", story_options=())
    intent = await collect_agent_events(agent, (), request)
    assert intent == [StoryIntent(action="create", title="Звезда")]
    assert "story_action" in {tool.name for tool in provider.calls[0][1]}

    generated = await collect_agent_events(
        agent, (), request.model_copy(update={"generate_story": True})
    )
    assert generated[-1] == AgentResponse(content="Однажды на поляну упала звезда.")
    assert "story_action" not in {tool.name for tool in provider.calls[1][1]}
    assert "Markdown" in provider.calls[1][0][0].content

    conversation = await collect_agent_events(
        agent, (), UserRequest(content="Почему?", story_options=())
    )
    assert conversation == [
        AgentTextDelta(content="Герои решили ей помочь."),
        AgentResponse(content="Герои решили ей помочь."),
    ]
