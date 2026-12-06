import asyncio
import logging
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock
from uuid import UUID

import httpx
import pytest
from api_auth_support import AUTH_COOKIES, TEST_USER, static_auth_service
from litellm.types.utils import ModelResponseStream

import smeshariki_ai.agent.providers.litellm as provider_module
from smeshariki_ai.agent import (
    Agent,
    AgentConfig,
    LiteLLMProvider,
    LiteLLMProviderConfig,
    ToolRegistry,
)
from smeshariki_ai.api import create_app
from smeshariki_ai.application import AgentService, InMemoryDialogEventBroker
from smeshariki_ai.application.events import (
    DialogEvent,
    DialogEventType,
    DialogSubscription,
)
from smeshariki_ai.dialogs import InMemoryHistoryStore


@pytest.mark.asyncio
async def test_reasoning_without_story_returns_sse_error_and_keeps_history(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="smeshariki_ai")
    ready = asyncio.Event()

    class TestBroker(InMemoryDialogEventBroker):
        async def subscribe(
            self, dialog_id: UUID, *, last_event_id: str | None = None
        ) -> DialogSubscription:
            subscription = await super().subscribe(
                dialog_id, last_event_id=last_event_id
            )
            ready.set()
            return subscription

        async def publish(self, dialog_id: UUID, event: DialogEvent) -> None:
            await super().publish(dialog_id, event)
            if event.type in {
                DialogEventType.MESSAGE_END,
                DialogEventType.MESSAGE_ERROR,
            }:
                await self.close_dialog(dialog_id)

    async def reasoning_only() -> AsyncIterator[ModelResponseStream]:
        yield ModelResponseStream(
            choices=[{"delta": {"reasoning_content": "private reasoning"}}]
        )
        yield ModelResponseStream(choices=[{"delta": {}, "finish_reason": "stop"}])

    monkeypatch.setattr(
        provider_module.litellm_sdk,
        "acompletion",
        AsyncMock(return_value=reasoning_only()),
    )
    provider = LiteLLMProvider(LiteLLMProviderConfig(model="test/model"))
    agent = Agent(
        llm_provider=provider,
        tool_registry=ToolRegistry(()),
        config=AgentConfig(system_prompt="test"),
    )
    store = InMemoryHistoryStore()
    service = AgentService(agent, store, TestBroker())
    dialog_id = await service.start_dialog(TEST_USER.id)
    url = f"/api/v1/dialogs/{dialog_id}"

    try:
        async with (
            asyncio.timeout(2),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(
                    app=create_app(service, auth_service=static_auth_service())
                ),
                base_url="http://test",
                cookies=AUTH_COOKIES,
            ) as client,
        ):
            stream = asyncio.create_task(client.get(f"{url}/events"))
            await ready.wait()
            assert (
                await client.post(f"{url}/messages", json={"request": "test"})
            ).status_code == 202
            response = await stream
    finally:
        await service.shutdown()

    assert "event: message_error" in response.text
    assert "event: message_end" not in response.text
    assert "private reasoning" not in response.text
    assert "private reasoning" not in caplog.text
    assert await store.get(TEST_USER.id, dialog_id) == ()


@pytest.mark.asyncio
async def test_background_litellm_failure_keeps_accepted_history_unchanged(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="smeshariki_ai")
    request_started = asyncio.Event()
    release_request = asyncio.Event()

    async def failing_completion(**kwargs: object) -> None:
        request_started.set()
        await release_request.wait()
        raise RuntimeError("private upstream response")

    monkeypatch.setattr(
        provider_module.litellm_sdk,
        "acompletion",
        failing_completion,
    )
    provider = LiteLLMProvider(
        LiteLLMProviderConfig(
            model="test/model",
            api_key="private-api-key",
        )
    )
    agent = Agent(
        llm_provider=provider,
        tool_registry=ToolRegistry(()),
        config=AgentConfig(system_prompt="private system prompt"),
    )
    store = InMemoryHistoryStore()
    service = AgentService(agent, store, InMemoryDialogEventBroker())
    app = create_app(service, auth_service=static_auth_service())
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
        cookies=AUTH_COOKIES,
    ) as client:
        create_response = await client.post("/api/v1/dialogs")
        dialog_id = UUID(create_response.json()["dialog_id"])
        message_response = await asyncio.wait_for(
            client.post(
                f"/api/v1/dialogs/{dialog_id}/messages",
                json={"request": "private user request"},
            ),
            timeout=0.1,
        )
        await asyncio.wait_for(request_started.wait(), timeout=0.1)

        assert message_response.status_code == 202
        assert message_response.content == b""
        assert await store.get(TEST_USER.id, dialog_id) == ()

        release_request.set()

        async def wait_for_failure() -> None:
            while not any(
                record.getMessage().startswith("dialog.run.failed ")
                for record in caplog.records
            ):
                await asyncio.sleep(0)

        await asyncio.wait_for(wait_for_failure(), timeout=1)

    assert await store.get(TEST_USER.id, dialog_id) == ()
    assert any(
        record.getMessage().startswith("llm.request.failed ")
        and record.error_type == "RuntimeError"
        for record in caplog.records
    )
    assert any(
        record.getMessage().startswith("dialog.run.failed ")
        and record.error_type == "LLMProviderError"
        for record in caplog.records
    )
    assert all(
        private_value not in caplog.text
        for private_value in (
            "private-api-key",
            "private system prompt",
            "private user request",
            "private upstream response",
        )
    )
    await service.shutdown()
