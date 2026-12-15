import asyncio
import importlib
import sys
from typing import Any
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from litellm.types.utils import ModelResponseStream

import smeshariki_ai.agent.providers.litellm as provider_module
import smeshariki_ai.bootstrap as bootstrap_module
import smeshariki_ai.config as config_module
from smeshariki_ai.agent import (
    AgentConfig,
    FakeLLMProvider,
    LiteLLMProviderConfig,
    ToolCall,
    UserRequest,
)
from smeshariki_ai.application import AgentService
from smeshariki_ai.auth import (
    AuthConfig,
    AuthService,
    InMemoryRefreshSessionStore,
    InMemoryTokenBlacklist,
    InMemoryUserStore,
)
from smeshariki_ai.bootstrap import (
    build_agent_service,
    create_application,
)
from smeshariki_ai.cache import RedisAttemptLimiter, RedisConfig
from smeshariki_ai.config import Config
from smeshariki_ai.db import DatabaseConfig, PostgresHistoryStore
from smeshariki_ai.dialogs import InMemoryHistoryStore
from smeshariki_ai.rag.lore.analyzer import MorphAnalyzer, SimpleAnalyzer
from smeshariki_ai.rag.lore.index import InMemoryBm25Index
from smeshariki_ai.rag.lore.postgres import PostgresBm25Index
from smeshariki_ai.rag.memory import InMemoryKnowledgeStore
from smeshariki_ai.rag.postgres import PostgresKnowledgeStore
from smeshariki_ai.speech import SpeechConfig
from smeshariki_ai.speech.fake import FakeAudioEncoder, FakeSpeechProvider
from smeshariki_ai.speech.service import NarratorSpeechService


def make_config(*, speech_enabled: bool = False) -> Config:
    return Config(
        agent=AgentConfig(system_prompt="Test prompt", max_iterations=2),
        llm=LiteLLMProviderConfig(model="test/model"),
        auth=AuthConfig(jwt_secret="test-secret-with-at-least-32-bytes!!"),
        database=DatabaseConfig(url="postgresql+asyncpg://app:app@127.0.0.1:1/app"),
        redis=RedisConfig(url="redis://127.0.0.1:1/0"),
        speech=SpeechConfig(enabled=speech_enabled),
    )


def knowledge_reader(service: AgentService) -> object:
    return service._agent._tool_registry.get("lookup_knowledge")._lookup._reader


def lore_components(service: AgentService) -> tuple[object, object]:
    tool = service._agent._tool_registry.get("search_lore")
    return tool._search._index, tool._search._analyzer


def story_canon_reader(service: AgentService) -> object:
    return service._agent._tool_registry.get("get_story_canon")._lookup._reader


async def test_service_without_knowledge_store_reports_knowledge_unavailable() -> None:
    service = build_agent_service(make_config(), llm_provider=FakeLLMProvider())

    result = await service._agent._tool_registry.execute(
        ToolCall(id="call-1", name="lookup_knowledge", arguments={"name": "Крош"})
    )

    assert isinstance(knowledge_reader(service), InMemoryKnowledgeStore)
    assert result.output["status"] == "unavailable"


def test_production_application_keeps_history_in_postgres() -> None:
    config = make_config()
    provider = FakeLLMProvider()

    production = create_application(config, llm_provider=provider)
    with_auth = create_application(
        config,
        llm_provider=provider,
        auth_service=AuthService(
            users=InMemoryUserStore(),
            sessions=InMemoryRefreshSessionStore(),
            blacklist=InMemoryTokenBlacklist(),
            config=config.auth,
        ),
    )

    assert isinstance(
        production.state.agent_service._history_store, PostgresHistoryStore
    )
    assert isinstance(
        with_auth.state.agent_service._history_store, InMemoryHistoryStore
    )
    production_lore, production_analyzer = lore_components(
        production.state.agent_service
    )
    test_lore, test_analyzer = lore_components(with_auth.state.agent_service)
    assert isinstance(production_lore, PostgresBm25Index)
    assert isinstance(production_analyzer, MorphAnalyzer)
    assert isinstance(test_lore, InMemoryBm25Index)
    assert isinstance(test_analyzer, SimpleAnalyzer)
    assert isinstance(
        story_canon_reader(production.state.agent_service), PostgresKnowledgeStore
    )
    assert isinstance(
        story_canon_reader(with_auth.state.agent_service), InMemoryKnowledgeStore
    )


def test_bootstrap_passes_exact_component_configs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = make_config()
    provider = FakeLLMProvider()
    received_configs: list[LiteLLMProviderConfig] = []
    received_agent_arguments: list[dict[str, Any]] = []

    def build_provider(value: LiteLLMProviderConfig) -> FakeLLMProvider:
        received_configs.append(value)
        return provider

    def build_agent(**kwargs: Any) -> object:
        received_agent_arguments.append(kwargs)
        return object()

    monkeypatch.setattr(bootstrap_module, "LiteLLMProvider", build_provider)
    monkeypatch.setattr(bootstrap_module, "Agent", build_agent)

    service = build_agent_service(config)

    assert isinstance(service, AgentService)
    assert received_configs == [
        config.llm,
        config.llm.model_copy(update={"temperature": 0, "thinking": False}),
    ]
    assert received_configs[0] is config.llm
    assert received_agent_arguments[0]["config"] is config.agent
    assert received_agent_arguments[0]["llm_provider"] is provider


def test_explicit_provider_does_not_construct_litellm_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = make_config()
    provider = FakeLLMProvider()
    received_agent_arguments: list[dict[str, Any]] = []

    def reject_provider_construction(value: LiteLLMProviderConfig) -> None:
        pytest.fail(f"Unexpected LiteLLMProvider construction for {value.model}")

    def build_agent(**kwargs: Any) -> object:
        received_agent_arguments.append(kwargs)
        return object()

    monkeypatch.setattr(
        bootstrap_module,
        "LiteLLMProvider",
        reject_provider_construction,
    )
    monkeypatch.setattr(bootstrap_module, "Agent", build_agent)

    service = build_agent_service(config, llm_provider=provider)

    assert isinstance(service, AgentService)
    assert received_agent_arguments[0]["config"] is config.agent
    assert received_agent_arguments[0]["llm_provider"] is provider


def test_create_application_builds_speech_service_with_explicit_dependencies() -> None:
    config = make_config(speech_enabled=True)
    auth_service = AuthService(
        users=InMemoryUserStore(),
        sessions=InMemoryRefreshSessionStore(),
        blacklist=InMemoryTokenBlacklist(),
        config=config.auth,
    )

    app = create_application(
        config,
        llm_provider=FakeLLMProvider(),
        auth_service=auth_service,
        speech_provider=FakeSpeechProvider(),
        speech_encoder=FakeAudioEncoder(),
    )

    assert isinstance(app.state.speech_service, NarratorSpeechService)


def test_create_application_skips_speech_when_disabled() -> None:
    app = create_application(make_config(), llm_provider=FakeLLMProvider())

    assert app.state.speech_service is None


def test_create_application_does_not_load_silero_for_explicit_speech_deps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = make_config(speech_enabled=True)
    auth_service = AuthService(
        users=InMemoryUserStore(),
        sessions=InMemoryRefreshSessionStore(),
        blacklist=InMemoryTokenBlacklist(),
        config=config.auth,
    )

    def reject(value: object) -> None:
        pytest.fail("Silero must not be loaded when explicit dependencies are given")

    monkeypatch.setattr(bootstrap_module.SileroSpeechProvider, "from_path", reject)

    app = create_application(
        config,
        llm_provider=FakeLLMProvider(),
        auth_service=auth_service,
        speech_provider=FakeSpeechProvider(),
        speech_encoder=FakeAudioEncoder(),
    )

    assert app.state.speech_service is not None


def test_main_loads_config_once_and_passes_it_to_application(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = make_config()
    expected_app = FastAPI()
    load_calls = 0
    received_configs: list[Config] = []

    def load_config() -> Config:
        nonlocal load_calls
        load_calls += 1
        return config

    def create_application(value: Config) -> FastAPI:
        received_configs.append(value)
        return expected_app

    monkeypatch.setattr(config_module, "load_config", load_config)
    monkeypatch.setattr(bootstrap_module, "create_application", create_application)
    monkeypatch.delitem(sys.modules, "smeshariki_ai.main", raising=False)

    try:
        main_module = importlib.import_module("smeshariki_ai.main")
    finally:
        sys.modules.pop("smeshariki_ai.main", None)

    assert main_module.app is expected_app
    assert load_calls == 1
    assert received_configs == [config]
    assert received_configs[0] is config


async def test_create_application_wires_auth_and_closes_infrastructure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = make_config()
    closed: list[str] = []
    received: dict[str, object] = {}
    recovered: list[PostgresHistoryStore] = []

    class FakeEngine:
        async def dispose(self) -> None:
            closed.append("engine")

    class FakeRedis:
        async def aclose(self) -> None:
            closed.append("redis")

    def fake_engine(value: DatabaseConfig) -> FakeEngine:
        received["database"] = value
        return FakeEngine()

    def fake_redis(value: RedisConfig) -> FakeRedis:
        received["redis"] = value
        return FakeRedis()

    async def interrupt_runs(store: PostgresHistoryStore) -> None:
        recovered.append(store)

    monkeypatch.setattr(bootstrap_module, "create_engine", fake_engine)
    monkeypatch.setattr(bootstrap_module, "create_redis", fake_redis)
    monkeypatch.setattr(PostgresHistoryStore, "interrupt_runs", interrupt_runs)

    app = create_application(config, llm_provider=FakeLLMProvider())

    assert received == {"database": config.database, "redis": config.redis}
    history_store = app.state.agent_service._history_store
    assert isinstance(history_store, PostgresHistoryStore)
    assert history_store._engine is app.state.auth_service._users._engine
    reader = knowledge_reader(app.state.agent_service)
    assert isinstance(reader, PostgresKnowledgeStore)
    assert reader._engine is history_store._engine
    assert isinstance(app.state.auth_service, AuthService)
    assert isinstance(app.state.auth_service._limiter, RedisAttemptLimiter)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await client.get("/api/v1/users/me")
    assert response.json() == {"error": "unauthorized"}
    async with app.router.lifespan_context(app):
        assert closed == []
        assert recovered == [history_store]
    assert closed == ["engine", "redis"]


def test_create_application_accepts_explicit_auth_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = make_config()
    auth_service = AuthService(
        users=InMemoryUserStore(),
        sessions=InMemoryRefreshSessionStore(),
        blacklist=InMemoryTokenBlacklist(),
        config=config.auth,
    )

    def reject(value: object) -> None:
        pytest.fail("Infrastructure must not be created for an explicit service")

    monkeypatch.setattr(bootstrap_module, "create_engine", reject)
    monkeypatch.setattr(bootstrap_module, "create_redis", reject)

    app = create_application(
        config, llm_provider=FakeLLMProvider(), auth_service=auth_service
    )

    assert app.state.auth_service is auth_service
    assert isinstance(app.state.agent_service._history_store, InMemoryHistoryStore)
    assert isinstance(knowledge_reader(app.state.agent_service), InMemoryKnowledgeStore)
    lore_index, lore_analyzer = lore_components(app.state.agent_service)
    assert isinstance(lore_index, InMemoryBm25Index)
    assert isinstance(lore_analyzer, SimpleAnalyzer)
    assert isinstance(
        story_canon_reader(app.state.agent_service), InMemoryKnowledgeStore
    )


async def test_concurrent_dialogs_route_once_before_knowledge_lookup(
    monkeypatch,
):
    calls = []
    ready = asyncio.Event()

    async def completion(**kwargs):
        calls.append(kwargs)
        if len(calls) == 2:
            ready.set()
        await ready.wait()

        async def chunks():
            if not kwargs.get("tools"):
                delta = {"content": "assistant"}
            elif kwargs["messages"][-1]["role"] == "tool":
                delta = {"content": "Короткий ответ"}
            else:
                delta = {
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "call-1",
                            "type": "function",
                            "function": {
                                "name": "lookup_knowledge",
                                "arguments": '{"name":"Тест"}',
                            },
                        }
                    ]
                }
            yield ModelResponseStream(choices=[{"delta": delta}])

        return chunks()

    monkeypatch.setattr(provider_module.litellm_sdk, "acompletion", completion)
    config = make_config()
    history = InMemoryHistoryStore()
    service = build_agent_service(config, history_store=history)
    owner = uuid4()
    dialogs = [await service.start_dialog(owner) for _ in range(2)]
    try:
        async with asyncio.timeout(4):
            for i, dialog in enumerate(dialogs):
                await service.submit(
                    owner,
                    dialog,
                    UserRequest(content=f"Вопрос {i}", reading_minutes=10),
                )
            for dialog in dialogs:
                while not (messages := await history.get(owner, dialog)):
                    await asyncio.sleep(0.01)
                assert messages[-1].content == "Короткий ответ"
    finally:
        await service.shutdown()

    assert [call["temperature"] for call in calls] == [0, 0] + [
        config.llm.temperature
    ] * 4
    assert all("tools" not in call for call in calls[:2])
    assert all(
        "story_action" not in {tool["function"]["name"] for tool in call["tools"]}
        for call in calls[2:]
    )
    assert all(call["model"] == config.llm.model for call in calls)
    assert all(len(call["messages"]) == 2 for call in calls[:2])
    assert {call["messages"][-1]["content"] for call in calls[:2]} == {
        "Вопрос 0",
        "Вопрос 1",
    }
    assert all("max_tokens" not in call for call in calls[2:])
