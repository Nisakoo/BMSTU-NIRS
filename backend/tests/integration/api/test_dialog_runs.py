import asyncio
from collections.abc import AsyncIterator, Sequence
from uuid import uuid4

import httpx
from api_auth_support import AUTH_COOKIES, OTHER_COOKIES, static_auth_service

from smeshariki_ai.agent import AgentResponse, AgentStreamEvent, Message, UserRequest
from smeshariki_ai.api import create_app
from smeshariki_ai.application import AgentService, InMemoryDialogEventBroker
from smeshariki_ai.dialogs import InMemoryHistoryStore


async def test_run_status_survives_a_duplicate_post_and_points_to_saved_answer() -> (
    None
):
    running = asyncio.Event()
    finish = asyncio.Event()
    calls = 0

    class ControlledAgent:
        async def run(
            self, history: Sequence[Message], request: UserRequest
        ) -> AsyncIterator[AgentStreamEvent]:
            nonlocal calls
            calls += 1
            running.set()
            await finish.wait()
            yield AgentResponse(content="Готовая сказка")

    service = AgentService(
        ControlledAgent(), InMemoryHistoryStore(), InMemoryDialogEventBroker()
    )
    transport = httpx.ASGITransport(
        app=create_app(service, auth_service=static_auth_service())
    )
    headers = {"X-Run-ID": str(uuid4())}
    async with (
        httpx.AsyncClient(
            transport=transport, base_url="http://test", cookies=AUTH_COOKIES
        ) as client,
        httpx.AsyncClient(
            transport=transport, base_url="http://test", cookies=OTHER_COOKIES
        ) as other,
    ):
        try:
            dialog = (await client.post("/api/v1/dialogs")).json()["dialog_id"]
            url = f"/api/v1/dialogs/{dialog}"
            for _ in range(2):
                accepted = await client.post(
                    f"{url}/messages", headers=headers, json={"request": "Тест"}
                )
                assert (accepted.status_code, accepted.content) == (202, b"")
                assert accepted.headers.get("X-Run-ID") == headers["X-Run-ID"]
            await asyncio.wait_for(running.wait(), timeout=1)
            status_url = f"{url}/runs/{headers['X-Run-ID']}"
            assert (await client.get(status_url)).json()["status"] == "running"
            foreign = await other.get(status_url)
            missing = await client.get(f"{url}/runs/{uuid4()}")
            assert (foreign.status_code, foreign.json()) == (
                missing.status_code,
                missing.json(),
            )
            assert missing.status_code == 404

            finish.set()
            async with asyncio.timeout(1):
                while (state := (await client.get(status_url)).json())[
                    "status"
                ] != "completed":
                    await asyncio.sleep(0)
            history = (await client.get(f"{url}/messages")).json()["messages"]
            assert len(history) == 2
            assert state["message_id"] == history[-1]["id"]
            assert calls == 1
        finally:
            await service.shutdown()
