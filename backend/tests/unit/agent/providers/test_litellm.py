import asyncio
import json
import logging
from collections.abc import AsyncIterator, Iterable
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from litellm.types.utils import ModelResponse, ModelResponseStream

import smeshariki_ai.agent.providers.litellm as provider_module
from smeshariki_ai.agent.models import (
    LLMResponse,
    LLMTextDelta,
    Message,
    MessageRole,
    ToolCall,
    ToolDefinition,
    ToolError,
    ToolResult,
)
from smeshariki_ai.agent.providers import (
    LiteLLMProvider,
    LiteLLMProviderConfig,
    LLMProviderError,
)


class AsyncChunkStream:
    def __init__(self, chunks: Iterable[object]) -> None:
        self._chunks = tuple(chunks)

    async def __aiter__(self) -> AsyncIterator[object]:
        for chunk in self._chunks:
            await asyncio.sleep(0)
            yield chunk


def make_chunk(
    content: str | None = "answer",
    *,
    tool_calls: list[dict[str, object]] | None = None,
) -> ModelResponseStream:
    return ModelResponseStream(
        choices=[
            {
                "delta": {
                    "content": content,
                    "tool_calls": tool_calls,
                }
            }
        ]
    )


def make_response(
    content: str | None = "answer",
    *,
    tool_calls: list[dict[str, object]] | None = None,
) -> AsyncChunkStream:
    return AsyncChunkStream([make_chunk(content, tool_calls=tool_calls)])


async def collect_events(
    provider: LiteLLMProvider,
    messages: tuple[Message, ...] = (),
    tools: tuple[ToolDefinition, ...] = (),
    max_tokens: int | None = None,
) -> list[LLMTextDelta | LLMResponse]:
    return [
        event async for event in provider.stream(messages, tools, max_tokens=max_tokens)
    ]


@pytest.mark.asyncio
async def test_stream_rejects_answer_cut_off_by_token_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stream = AsyncChunkStream(
        [
            make_chunk("Однажды Крош решил"),
            ModelResponseStream(choices=[{"delta": {}, "finish_reason": "length"}]),
        ]
    )
    monkeypatch.setattr(
        provider_module.litellm_sdk, "acompletion", AsyncMock(return_value=stream)
    )
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    events = provider.stream((), ())
    assert await anext(events) == LLMTextDelta(content="Однажды Крош решил")
    with pytest.raises(LLMProviderError):
        await anext(events)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "content", [None, "", " \n"], ids=["missing", "empty", "spaces"]
)
async def test_stream_rejects_answer_without_visible_text(
    monkeypatch: pytest.MonkeyPatch,
    content: str | None,
) -> None:
    monkeypatch.setattr(
        provider_module.litellm_sdk,
        "acompletion",
        AsyncMock(return_value=make_response(content)),
    )
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    with pytest.raises(LLMProviderError):
        await collect_events(provider)


@pytest.mark.asyncio
async def test_stream_awaits_acompletion_with_provider_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    completion = AsyncMock(return_value=make_response())
    monkeypatch.setattr(provider_module.litellm_sdk, "acompletion", completion)
    provider = LiteLLMProvider(
        LiteLLMProviderConfig(
            model="openai/test-model",
            api_key="private-api-key",
            base_url="https://llm.example.test/v1",
            timeout_seconds=12.5,
            num_retries=2,
        )
    )

    await collect_events(
        provider,
        (Message(role=MessageRole.USER, content="question"),),
        (),
    )

    completion.assert_awaited_once_with(
        model="openai/test-model",
        messages=[{"role": "user", "content": "question"}],
        stream=True,
        stream_options={"include_usage": True},
        timeout=12.5,
        num_retries=2,
        temperature=0.8,
        api_key="private-api-key",
        base_url="https://llm.example.test/v1",
    )


@pytest.mark.asyncio
async def test_stream_logs_usage_from_empty_choices_chunk(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger="smeshariki_ai.agent.providers.litellm")
    usage_chunk = SimpleNamespace(
        choices=[],
        usage=SimpleNamespace(prompt_tokens=12, completion_tokens=4, total_tokens=16),
    )
    completion = AsyncMock(
        return_value=AsyncChunkStream([make_chunk("answer"), usage_chunk])
    )
    monkeypatch.setattr(provider_module.litellm_sdk, "acompletion", completion)
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    events = await collect_events(provider)

    assert events == [LLMTextDelta(content="answer"), LLMResponse(content="answer")]
    completed = next(
        record
        for record in caplog.records
        if record.getMessage().startswith("llm.request.completed")
    )
    assert completed.usage_available is True
    assert completed.input_tokens == 12
    assert completed.output_tokens == 4
    assert completed.total_tokens == 16
    assert completed.duration_ms >= 0
    assert completed.call_id
    assert any(record.event == "llm.response.first_token" for record in caplog.records)


@pytest.mark.asyncio
async def test_stream_does_not_invent_invalid_or_missing_usage(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="smeshariki_ai.agent.providers.litellm")
    invalid = SimpleNamespace(
        choices=[],
        usage=SimpleNamespace(prompt_tokens=-1, completion_tokens=2, total_tokens=1),
    )
    completion = AsyncMock(return_value=AsyncChunkStream([make_chunk("ok"), invalid]))
    monkeypatch.setattr(provider_module.litellm_sdk, "acompletion", completion)
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    await collect_events(provider)
    invalid_record = caplog.records[-1]
    assert invalid_record.usage_available is False
    assert invalid_record.input_tokens is None

    caplog.clear()
    completion.return_value = make_response("ok")
    await collect_events(provider)
    missing_record = caplog.records[-1]
    assert missing_record.usage_available is False
    assert missing_record.output_tokens is None


@pytest.mark.asyncio
async def test_stream_maps_text_messages_and_function_definitions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    completion = AsyncMock(return_value=make_response())
    monkeypatch.setattr(provider_module.litellm_sdk, "acompletion", completion)
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))
    messages = (
        Message(role=MessageRole.SYSTEM, content="system"),
        Message(role=MessageRole.USER, content="question"),
        Message(role=MessageRole.ASSISTANT, content="previous answer"),
    )
    tools = (
        ToolDefinition(
            name="search_knowledge",
            description="Search the knowledge base.",
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        ),
    )

    await collect_events(provider, messages, tools)

    kwargs = completion.await_args.kwargs
    assert kwargs["messages"] == [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "question"},
        {"role": "assistant", "content": "previous answer"},
    ]
    assert kwargs["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "search_knowledge",
                "description": "Search the knowledge base.",
                "parameters": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
            },
        }
    ]
    assert messages[0].content == "system"
    assert tools[0].parameters["required"] == ["query"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool_result",
    [
        ToolResult(
            call_id="call-1",
            name="search_knowledge",
            output={"matches": ["result"]},
        ),
        ToolResult(
            call_id="call-1",
            name="search_knowledge",
            error=ToolError(code="tool_failed", message="Tool failed safely."),
        ),
    ],
    ids=["success", "safe-error"],
)
async def test_stream_maps_tool_call_and_linked_result(
    monkeypatch: pytest.MonkeyPatch,
    tool_result: ToolResult,
) -> None:
    completion = AsyncMock(return_value=make_response())
    monkeypatch.setattr(provider_module.litellm_sdk, "acompletion", completion)
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))
    tool_call = ToolCall(
        id="call-1",
        name="search_knowledge",
        arguments={"query": "Крош"},
    )

    await collect_events(
        provider,
        (
            Message(role=MessageRole.ASSISTANT, tool_calls=(tool_call,)),
            Message(
                role=MessageRole.TOOL,
                tool_call_id="call-1",
                tool_name="search_knowledge",
                tool_result=tool_result,
            ),
        ),
        (),
    )

    sent_messages = completion.await_args.kwargs["messages"]
    assert sent_messages[0] == {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call-1",
                "type": "function",
                "function": {
                    "name": "search_knowledge",
                    "arguments": '{"query":"Крош"}',
                },
            }
        ],
    }
    assert sent_messages[1]["role"] == "tool"
    assert sent_messages[1]["tool_call_id"] == "call-1"
    assert sent_messages[1]["name"] == "search_knowledge"
    assert json.loads(sent_messages[1]["content"]) == tool_result.model_dump(
        mode="json"
    )


@pytest.mark.asyncio
async def test_stream_maps_several_tool_calls_into_one_assistant_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    completion = AsyncMock(return_value=make_response())
    monkeypatch.setattr(provider_module.litellm_sdk, "acompletion", completion)
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))
    calls = (
        ToolCall(id="call-1", name="lookup_knowledge", arguments={"name": "Крош"}),
        ToolCall(id="call-2", name="lookup_knowledge", arguments={"name": "Ёжик"}),
    )

    await collect_events(
        provider,
        (
            Message(role=MessageRole.ASSISTANT, tool_calls=calls),
            *(
                Message(
                    role=MessageRole.TOOL,
                    tool_call_id=call.id,
                    tool_name=call.name,
                    tool_result=ToolResult(call_id=call.id, name=call.name),
                )
                for call in calls
            ),
        ),
        (),
    )

    sent_messages = completion.await_args.kwargs["messages"]
    assert sent_messages[0] == {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": call.id,
                "type": "function",
                "function": {
                    "name": "lookup_knowledge",
                    "arguments": json.dumps(
                        call.arguments, ensure_ascii=False, separators=(",", ":")
                    ),
                },
            }
            for call in calls
        ],
    }
    assert [message["tool_call_id"] for message in sent_messages[1:]] == [
        "call-1",
        "call-2",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("content", ["answer", " answer \n"])
async def test_stream_preserves_response_content(
    monkeypatch: pytest.MonkeyPatch,
    content: str,
) -> None:
    monkeypatch.setattr(
        provider_module.litellm_sdk,
        "acompletion",
        AsyncMock(return_value=make_response(content)),
    )
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    events = await collect_events(provider)

    assert events == [LLMTextDelta(content=content), LLMResponse(content=content)]


@pytest.mark.asyncio
async def test_stream_rejects_mixed_content_and_tool_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    external_tool_calls = [
        {
            "id": "call-1",
            "type": "function",
            "function": {"name": "first", "arguments": '{"value":1}'},
        },
        {
            "id": "call-2",
            "type": "function",
            "function": {"name": "second", "arguments": '{"value":2}'},
        },
    ]
    monkeypatch.setattr(
        provider_module.litellm_sdk,
        "acompletion",
        AsyncMock(
            return_value=make_response("mixed content", tool_calls=external_tool_calls)
        ),
    )
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    with pytest.raises(LLMProviderError, match="invalid response"):
        await collect_events(provider)


@pytest.mark.asyncio
async def test_stream_yields_text_chunks_before_terminal_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stream = AsyncChunkStream([make_chunk("first"), make_chunk(" second")])
    monkeypatch.setattr(
        provider_module.litellm_sdk,
        "acompletion",
        AsyncMock(return_value=stream),
    )
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    events = provider.stream((), ())

    assert await anext(events) == LLMTextDelta(content="first")
    assert await anext(events) == LLMTextDelta(content=" second")
    assert await anext(events) == LLMResponse(content="first second")
    with pytest.raises(StopAsyncIteration):
        await anext(events)


@pytest.mark.asyncio
async def test_stream_assembles_fragmented_tool_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stream = AsyncChunkStream(
        [
            make_chunk(
                None,
                tool_calls=[
                    {
                        "index": 0,
                        "id": "call-",
                        "function": {"name": "search_", "arguments": '{"q"'},
                    }
                ],
            ),
            make_chunk(
                None,
                tool_calls=[
                    {
                        "index": 0,
                        "id": "1",
                        "function": {"name": "knowledge", "arguments": ':"Крош"}'},
                    }
                ],
            ),
        ]
    )
    monkeypatch.setattr(
        provider_module.litellm_sdk,
        "acompletion",
        AsyncMock(return_value=stream),
    )
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    events = [event async for event in provider.stream((), ())]

    assert events == [
        LLMResponse(
            tool_calls=(
                ToolCall(
                    id="call-1",
                    name="search_knowledge",
                    arguments={"q": "Крош"},
                ),
            )
        )
    ]


def tool_fragment(
    index: int,
    *,
    call_id: str | None = None,
    name: str | None = None,
    arguments: str = "",
) -> dict[str, object]:
    fragment: dict[str, object] = {
        "index": index,
        "function": {"name": name, "arguments": arguments},
    }
    if call_id is not None:
        fragment["id"] = call_id
    return fragment


@pytest.mark.asyncio
async def test_stream_assembles_several_interleaved_tool_calls_in_index_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stream = AsyncChunkStream(
        [
            make_chunk(
                None,
                tool_calls=[
                    tool_fragment(1, call_id="call-b", name="lookup_knowledge"),
                ],
            ),
            make_chunk(
                None,
                tool_calls=[
                    tool_fragment(
                        0, call_id="call-a", name="lookup_knowledge", arguments='{"na'
                    ),
                    tool_fragment(1, arguments='{"name":"Ёжик"}'),
                ],
            ),
            make_chunk(
                None,
                tool_calls=[
                    tool_fragment(0, arguments='me":"Крош"}'),
                    tool_fragment(2, call_id="call-c", name="third_tool"),
                ],
            ),
            make_chunk(None, tool_calls=[tool_fragment(2, arguments="{}")]),
        ]
    )
    monkeypatch.setattr(
        provider_module.litellm_sdk, "acompletion", AsyncMock(return_value=stream)
    )
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    events = await collect_events(provider)

    assert events == [
        LLMResponse(
            tool_calls=(
                ToolCall(
                    id="call-a", name="lookup_knowledge", arguments={"name": "Крош"}
                ),
                ToolCall(
                    id="call-b", name="lookup_knowledge", arguments={"name": "Ёжик"}
                ),
                ToolCall(id="call-c", name="third_tool", arguments={}),
            )
        )
    ]


def make_reasoning_chunk(reasoning: object) -> SimpleNamespace:
    delta = SimpleNamespace(content=None, tool_calls=None, reasoning_content=reasoning)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta)], usage=None)


@pytest.mark.asyncio
async def test_stream_keeps_reasoning_of_tool_call_response_out_of_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stream = AsyncChunkStream(
        [
            make_reasoning_chunk("Нужно найти "),
            make_reasoning_chunk("Кроша."),
            make_chunk(
                None,
                tool_calls=[
                    tool_fragment(
                        0,
                        call_id="call-1",
                        name="lookup_knowledge",
                        arguments='{"name":"Крош"}',
                    )
                ],
            ),
        ]
    )
    monkeypatch.setattr(
        provider_module.litellm_sdk, "acompletion", AsyncMock(return_value=stream)
    )
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    events = await collect_events(provider)

    assert events == [
        LLMResponse(
            tool_calls=(
                ToolCall(
                    id="call-1", name="lookup_knowledge", arguments={"name": "Крош"}
                ),
            ),
            reasoning_content="Нужно найти Кроша.",
        )
    ]


@pytest.mark.asyncio
async def test_stream_drops_reasoning_of_final_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stream = AsyncChunkStream([make_reasoning_chunk("Думаю."), make_chunk("Ответ")])
    monkeypatch.setattr(
        provider_module.litellm_sdk, "acompletion", AsyncMock(return_value=stream)
    )
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    events = await collect_events(provider)

    assert events == [LLMTextDelta(content="Ответ"), LLMResponse(content="Ответ")]


@pytest.mark.asyncio
async def test_stream_rejects_non_text_reasoning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        provider_module.litellm_sdk,
        "acompletion",
        AsyncMock(return_value=AsyncChunkStream([make_reasoning_chunk(42)])),
    )
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    with pytest.raises(LLMProviderError, match="invalid response"):
        await collect_events(provider)


@pytest.mark.asyncio
async def test_stream_passes_reasoning_back_with_tool_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    completion = AsyncMock(return_value=make_response())
    monkeypatch.setattr(provider_module.litellm_sdk, "acompletion", completion)
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))
    call = ToolCall(id="call-1", name="lookup_knowledge", arguments={})

    await collect_events(
        provider,
        (
            Message(
                role=MessageRole.ASSISTANT,
                tool_calls=(call,),
                reasoning_content="Нужно найти Кроша.",
            ),
            Message(
                role=MessageRole.TOOL,
                tool_call_id=call.id,
                tool_name=call.name,
                tool_result=ToolResult(call_id=call.id, name=call.name),
            ),
        ),
    )

    sent = completion.await_args.kwargs["messages"][0]
    assert sent["reasoning_content"] == "Нужно найти Кроша."


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fragments",
    [
        [
            tool_fragment(0, call_id="call-1", name="first", arguments="{}"),
            tool_fragment(1, call_id="call-1", name="second", arguments="{}"),
        ],
        [
            tool_fragment(0, call_id="call-1", name="first", arguments="{}"),
            tool_fragment(1, call_id="call-2", arguments="{}"),
        ],
        [
            tool_fragment(0, call_id="call-1", name="first", arguments="{}"),
            tool_fragment(1, name="second", arguments="{}"),
        ],
        [tool_fragment(-1, call_id="call-1", name="first", arguments="{}")],
    ],
    ids=["duplicate-id", "missing-name", "missing-id", "negative-index"],
)
async def test_stream_rejects_invalid_set_of_tool_calls(
    monkeypatch: pytest.MonkeyPatch,
    fragments: list[dict[str, object]],
) -> None:
    monkeypatch.setattr(
        provider_module.litellm_sdk,
        "acompletion",
        AsyncMock(return_value=make_response(None, tool_calls=fragments)),
    )
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    with pytest.raises(LLMProviderError, match="invalid response"):
        await collect_events(provider)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "external_response",
    [
        ModelResponse(choices=[]),
        make_response(
            None,
            tool_calls=[
                {
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "tool", "arguments": "not-json"},
                }
            ],
        ),
        make_response(
            None,
            tool_calls=[
                {
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "tool", "arguments": "[]"},
                }
            ],
        ),
        object(),
    ],
    ids=["missing-choice", "invalid-json", "arguments-not-object", "wrong-type"],
)
async def test_stream_wraps_malformed_responses(
    monkeypatch: pytest.MonkeyPatch,
    external_response: object,
) -> None:
    monkeypatch.setattr(
        provider_module.litellm_sdk,
        "acompletion",
        AsyncMock(return_value=external_response),
    )
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    with pytest.raises(LLMProviderError, match="invalid response") as captured:
        await collect_events(provider)

    assert "not-json" not in str(captured.value)


@pytest.mark.asyncio
async def test_stream_wraps_unserializable_tool_result_without_calling_litellm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    completion = AsyncMock(return_value=make_response())
    monkeypatch.setattr(provider_module.litellm_sdk, "acompletion", completion)
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))
    private_output = object()
    message = Message(
        role=MessageRole.TOOL,
        tool_call_id="call-1",
        tool_name="tool",
        tool_result=ToolResult(
            call_id="call-1",
            name="tool",
            output=private_output,
        ),
    )

    with pytest.raises(LLMProviderError, match="invalid message") as captured:
        await collect_events(provider, (message,))

    completion.assert_not_awaited()
    assert repr(private_output) not in str(captured.value)


@pytest.mark.asyncio
async def test_stream_wraps_provider_error_and_logs_only_safe_metadata(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="smeshariki_ai.agent.providers.litellm")
    completion = AsyncMock(side_effect=RuntimeError("private upstream body"))
    monkeypatch.setattr(provider_module.litellm_sdk, "acompletion", completion)
    provider = LiteLLMProvider(
        LiteLLMProviderConfig(
            model="test/model",
            api_key="private-api-key",
            base_url="https://private.example.test/v1",
        )
    )

    with pytest.raises(LLMProviderError, match="request failed") as captured:
        await collect_events(
            provider,
            (Message(role=MessageRole.USER, content="private prompt"),),
            (
                ToolDefinition(
                    name="private_tool",
                    description="private description",
                    parameters={"private": "schema"},
                ),
            ),
        )

    assert isinstance(captured.value.__cause__, RuntimeError)
    events = [record.getMessage().split()[0] for record in caplog.records]
    assert events == ["llm.request.started", "llm.request.failed"]
    assert caplog.records[0].model == "test/model"
    assert caplog.records[0].message_count == 1
    assert caplog.records[0].tool_count == 1
    assert caplog.records[1].error_type == "RuntimeError"
    assert all(
        private_value not in caplog.text
        for private_value in (
            "private-api-key",
            "private.example.test",
            "private prompt",
            "private_tool",
            "private description",
            "private upstream body",
        )
    )


@pytest.mark.asyncio
async def test_stream_propagates_cancellation(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="smeshariki_ai.agent.providers.litellm")
    monkeypatch.setattr(
        provider_module.litellm_sdk,
        "acompletion",
        AsyncMock(side_effect=asyncio.CancelledError),
    )
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    with pytest.raises(asyncio.CancelledError):
        await collect_events(provider)
    terminal = caplog.records[-1]
    assert terminal.event == "llm.request.cancelled"
    assert terminal.outcome == "cancelled"
    assert terminal.duration_ms >= 0


@pytest.mark.asyncio
async def test_one_provider_allows_independent_calls_to_progress_concurrently(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first_started = asyncio.Event()
    release_first = asyncio.Event()
    calls: list[str] = []

    async def controlled_completion(**kwargs: object) -> ModelResponse:
        content = kwargs["messages"][0]["content"]  # type: ignore[index]
        assert isinstance(content, str)
        calls.append(content)
        if content == "first":
            first_started.set()
            await release_first.wait()
        return make_response(f"answer:{content}")

    monkeypatch.setattr(
        provider_module.litellm_sdk,
        "acompletion",
        controlled_completion,
    )
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))

    first_task = asyncio.create_task(
        collect_events(
            provider,
            (Message(role=MessageRole.USER, content="first"),),
        )
    )
    await asyncio.wait_for(first_started.wait(), timeout=0.1)
    second_events = await asyncio.wait_for(
        collect_events(
            provider,
            (Message(role=MessageRole.USER, content="second"),),
        ),
        timeout=0.1,
    )

    assert second_events[-1] == LLMResponse(content="answer:second")
    assert not first_task.done()
    assert calls == ["first", "second"]

    release_first.set()
    first_events = await asyncio.wait_for(first_task, timeout=0.1)
    assert first_events[-1] == LLMResponse(content="answer:first")


@pytest.mark.asyncio
async def test_stream_passes_temperature_and_max_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    completion = AsyncMock(return_value=make_response())
    monkeypatch.setattr(provider_module.litellm_sdk, "acompletion", completion)
    provider = LiteLLMProvider(
        LiteLLMProviderConfig(model="openai/test-model", temperature=0.6)
    )

    await collect_events(provider, max_tokens=1200)

    sent = completion.await_args.kwargs
    assert sent["temperature"] == 0.6
    assert sent["max_tokens"] == 1200
    assert "thinking" not in sent


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("thinking", "expected"),
    [(False, "disabled"), (True, "enabled")],
)
async def test_stream_passes_deepseek_thinking_mode(
    monkeypatch: pytest.MonkeyPatch,
    thinking: bool,
    expected: str,
) -> None:
    completion = AsyncMock(return_value=make_response())
    monkeypatch.setattr(provider_module.litellm_sdk, "acompletion", completion)
    provider = LiteLLMProvider(
        LiteLLMProviderConfig(
            model="deepseek/deepseek-flash",
            thinking=thinking,
        )
    )

    await collect_events(provider)

    assert completion.await_args.kwargs["thinking"] == {"type": expected}


@pytest.mark.asyncio
async def test_stream_adds_thinking_reserve_to_explicit_max_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    completion = AsyncMock(return_value=make_response())
    monkeypatch.setattr(provider_module.litellm_sdk, "acompletion", completion)
    provider = LiteLLMProvider(
        LiteLLMProviderConfig(
            model="deepseek/deepseek-flash",
            thinking=True,
        )
    )

    await collect_events(provider, max_tokens=1200)

    assert completion.await_args.kwargs["max_tokens"] == (
        1200 + provider_module.THINKING_MAX_TOKENS_RESERVE
    )


@pytest.mark.asyncio
async def test_stream_omits_max_tokens_when_not_requested(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    completion = AsyncMock(return_value=make_response())
    monkeypatch.setattr(provider_module.litellm_sdk, "acompletion", completion)
    provider = LiteLLMProvider(
        LiteLLMProviderConfig(
            model="deepseek/deepseek-flash",
            thinking=True,
        )
    )

    await collect_events(provider)

    assert "max_tokens" not in completion.await_args.kwargs
