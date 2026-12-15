import asyncio
import json
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine
from test_postgres_history import CONFIG, DATABASE_URL, add_user, migrate_fresh
from test_postgres_history import engine as engine

from smeshariki_ai.agent import (
    Agent,
    AgentConfig,
    LLMResponse,
    LLMTextDelta,
    Message,
    ToolRegistry,
)
from smeshariki_ai.agent.prompts import load_system_prompt
from smeshariki_ai.agent.router import SkillRouter
from smeshariki_ai.api import create_app
from smeshariki_ai.api.auth import current_user
from smeshariki_ai.application import AgentService, InMemoryDialogEventBroker
from smeshariki_ai.auth import Role, User
from smeshariki_ai.db import create_engine
from smeshariki_ai.db.history import PostgresHistoryStore
from smeshariki_ai.db.migrate import upgrade
from smeshariki_ai.db.stories import PostgresStoryStore
from smeshariki_ai.stories.models import StoryDraft, StoryNotFoundError, VersionRef

pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not set")


class StoryProvider:
    def __init__(self, *answers: str):
        self.answers = list(answers)
        self.calls = []

    async def stream(self, messages, tools, max_tokens=None):
        self.calls.append(messages)
        answer = self.answers.pop(0)
        yield LLMTextDelta(content=answer)
        yield LLMResponse(content=answer)


def story_service(history, stories, routing, writing):
    agent = Agent(
        writing, ToolRegistry(()), AgentConfig(system_prompt=load_system_prompt())
    )
    return AgentService(
        agent,
        history,
        InMemoryDialogEventBroker(),
        stories,
        router=SkillRouter(routing),
    )


async def test_story_flow_preserves_version_choice_across_connections(
    engine: AsyncEngine,
) -> None:
    owner = await add_user(engine, "story-owner")
    stranger = await add_user(engine, "story-admin")
    history = PostgresHistoryStore(engine)
    stories = PostgresStoryStore(engine)
    routing = StoryProvider("writer", "writer", "editor")
    writing = StoryProvider("Звезда\nСказка: Звезда", "Солнце\nСказка: Солнце")
    service = story_service(history, stories, routing, writing)
    app = create_app(service, stories=stories)
    user = User(id=owner, login="story-owner", role=Role.USER)
    app.dependency_overrides[current_user] = lambda: user
    dialog = await service.start_dialog(owner)
    path = f"/api/v1/dialogs/{dialog}"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:

        async def drive():
            async with asyncio.timeout(5):
                await asyncio.sleep(0)
                for request in ("Звезда", "Солнце", "Переделай концовку"):
                    assert (
                        await client.post(f"{path}/messages", json={"request": request})
                    ).status_code == 202
                while len((await service.transcript(owner, dialog)).messages) < 6:
                    await asyncio.sleep(0.01)
                await service.shutdown()

        async with asyncio.TaskGroup() as group:
            group.create_task(drive())
            stream = await client.get(f"{path}/events")
        ended = [
            json.loads(block.split("\ndata: ", 1)[1])
            for block in stream.text.split("\n\n")
            if block.startswith("event: message_end\n")
        ]
        first, second, question = ended
        artifact = first["artifact"]
        assert second["artifact"]["story_id"] != artifact["story_id"]
        assert first["message"] == "Сказка готова."
        assert "Сказка: Звезда" not in stream.text
        assert question["clarification"]["resolved"] is False
        assert len(question["clarification"]["options"]) == 2

    assert len(routing.calls) == 3
    assert len(writing.calls) == 2
    assert routing.calls[1][1].content == "Сказка готова."
    assert "writer" not in stream.text
    assert artifact["title"] == "Звезда"
    routing = StoryProvider("editor")
    writing = StoryProvider("Первое исправление", "Сказка: Сказка: Звезда")
    service = story_service(history, stories, routing, writing)
    app = create_app(service, stories=stories)
    app.dependency_overrides[current_user] = lambda: user
    selection = f"{path}/clarifications/{question['message_id']}"
    story = f"/api/v1/stories/{artifact['story_id']}"
    base_id = artifact["version_id"]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        transcript = (await client.get(f"{path}/messages")).json()["messages"]
        assert transcript[-1]["clarification"] == question["clarification"]
        assert (
            await client.post(selection, json={"version_id": str(uuid4())})
        ).status_code == 404
        user = User(id=stranger, login="story-admin", role=Role.ADMIN)
        assert (
            await client.post(selection, json={"version_id": base_id})
        ).status_code == 404
        assert (await client.get(f"{story}/versions/{base_id}")).status_code == 404
        assert (
            await client.post(
                f"{path}/messages",
                json={"request": "Переделай концовку", "reply_to_version_id": base_id},
            )
        ).status_code == 404
        user = User(id=owner, login="story-owner", role=Role.USER)
        assert (await client.put(f"{story}/versions/{base_id}/pin")).status_code == 204
        for _ in range(2):
            assert (
                await client.post(selection, json={"version_id": base_id})
            ).status_code == 202
        async with asyncio.timeout(5):
            while len((await client.get(f"{story}/versions")).json()) < 2:
                await asyncio.sleep(0.01)
        assert (
            await client.post(selection, json={"version_id": base_id})
        ).status_code == 202
        assert (
            await client.post(
                f"{path}/messages",
                json={"request": "Переделай концовку", "reply_to_version_id": base_id},
            )
        ).status_code == 202
        async with asyncio.timeout(5):
            while len((await client.get(f"{story}/versions")).json()) < 3:
                await asyncio.sleep(0.01)
        assert (await client.delete(path)).status_code == 204
        versions = (await client.get(f"{story}/versions")).json()
        assert [version["number"] for version in versions] == [3, 2, 1]
        new_version = (
            await client.get(f"{story}/versions/{versions[0]['version_id']}")
        ).json()
        assert len(routing.calls) == 1
        assert len(writing.calls) == 2
        assert all(
            call[-2].content.endswith("Сказка: Звезда") for call in writing.calls
        )
        assert new_version["title"] == "Звезда"
        assert new_version["format"] == "markdown"
        assert new_version["base_version_id"] == base_id
        assert new_version["text"] == "Сказка: Сказка: Звезда"
        assert (await client.get("/api/v1/stories?pinned=true")).json()[0][
            "pinned_version_id"
        ] == base_id
        assert (await client.delete(story)).status_code == 204
        assert (await client.get(f"{story}/versions/{base_id}")).status_code == 404
        assert (await client.get("/api/v1/stories?pinned=true")).json() == []
    await service.shutdown()


async def test_concurrent_revisions_and_atomic_rollback(engine: AsyncEngine) -> None:
    owner = await add_user(engine, "story-writer")
    history = PostgresHistoryStore(engine)
    stories = PostgresStoryStore(engine)
    dialog = await history.create(owner)
    before = await history.get(owner, dialog)
    with pytest.raises(StoryNotFoundError):
        await stories.save_turn(
            owner,
            dialog,
            "правка",
            "готово",
            draft=StoryDraft(title="Сказка", text="Версия", base_version_id=uuid4()),
        )
    assert await history.get(owner, dialog) == before

    saved = await stories.save_turn(
        owner,
        dialog,
        "сказка",
        "готово",
        draft=StoryDraft(title="Сказка", text="Первая"),
    )
    assert saved is not None
    base = saved[1].artifact
    assert base is not None
    await asyncio.gather(
        *(
            stories.save_turn(
                owner,
                dialog,
                "правка",
                "готово",
                draft=StoryDraft(
                    title="Сказка", text=text, base_version_id=base.version_id
                ),
            )
            for text in ("Вторая", "Третья")
        )
    )
    versions = await stories.versions(owner, base.story_id)
    assert [version.number for version in versions] == [3, 2, 1]
    revisions = await asyncio.gather(
        *(
            stories.version(owner, base.story_id, version.version_id)
            for version in versions[:2]
        )
    )
    assert {version.base_version_id for version in revisions} == {base.version_id}
    assert {version.text for version in revisions} == {"Вторая", "Третья"}


async def test_migration_preserves_existing_version_and_markdown_source() -> None:
    await migrate_fresh("0020")
    engine = create_engine(CONFIG)
    try:
        owner = await add_user(engine, "markdown-migration")
        history = PostgresHistoryStore(engine)
        stories = PostgresStoryStore(engine)
        dialog = await history.create(owner)
        story_id, version_id = uuid4(), uuid4()
        await history.append(
            dialog,
            (
                Message(role="user", content="Сказка"),
                Message(role="assistant", content="Готово"),
            ),
        )
        async with engine.begin() as conn:
            await conn.execute(
                text("INSERT INTO stories (id, owner_id) VALUES (:id, :owner)"),
                {"id": story_id, "owner": owner},
            )
            await conn.execute(
                text(
                    "INSERT INTO story_versions (id, story_id, number, title, text) VALUES (:id, :story, 1, :title, :body)"
                ),
                {
                    "id": version_id,
                    "story": story_id,
                    "title": "Сказка",
                    "body": "*Старый текст*",
                },
            )
            message_id = await conn.scalar(
                text("SELECT max(id) FROM messages WHERE dialog_id = :dialog"),
                {"dialog": dialog},
            )
            await conn.execute(
                text(
                    "INSERT INTO story_message_versions (message_id, version_id) VALUES (:message, :version)"
                ),
                {"message": message_id, "version": version_id},
            )
        base = VersionRef(story_id, version_id, 1, "Сказка")
        await asyncio.to_thread(upgrade, create_engine(CONFIG), "head")

        old = await stories.version(owner, base.story_id, base.version_id)
        assert old.text == "*Старый текст*"
        assert old.format == "plain_text"

        source = "# Сказка\n\n**Крош** <img src=x onerror=alert(1)> [ссылка](javascript:alert(1))"
        created = await stories.save_turn(
            owner,
            dialog,
            "Измени",
            "Готово",
            draft=StoryDraft(
                title="Сказка",
                text=source,
                format="markdown",
                base_version_id=base.version_id,
            ),
        )
        assert created is not None and created[1].artifact is not None
        revision = created[1].artifact
        app = create_app(
            story_service(history, stories, StoryProvider(), StoryProvider()),
            stories=stories,
        )
        app.dependency_overrides[current_user] = lambda: User(
            id=owner, login="markdown-migration", role=Role.USER
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get(
                f"/api/v1/stories/{base.story_id}/versions/{revision.version_id}"
            )
            assert response.status_code == 200
            assert response.json()["format"] == "markdown"
            assert response.json()["text"] == source
            schema = (await client.get("/openapi.json")).json()
            assert (
                "format"
                in schema["components"]["schemas"]["StoryVersion"]["properties"]
            )
        async with engine.begin() as conn:
            with pytest.raises(IntegrityError):
                async with conn.begin_nested():
                    await conn.execute(
                        text(
                            "UPDATE story_versions SET format = 'html' WHERE id = :id"
                        ),
                        {"id": revision.version_id},
                    )
    finally:
        await engine.dispose()


async def test_shelf_migration_and_pinned_version_metadata() -> None:
    await migrate_fresh("0021")
    engine = create_engine(CONFIG)
    try:
        owner = await add_user(engine, "shelf-migration")
        history = PostgresHistoryStore(engine)
        stories = PostgresStoryStore(engine)
        dialog = await history.create(owner)
        first = await stories.save_turn(
            owner,
            dialog,
            "первая",
            "готово",
            draft=StoryDraft(title="Черновик луны", text="Текст 1", format="markdown"),
        )
        assert first is not None and first[1].artifact is not None
        s1_v1 = first[1].artifact
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO story_pins (story_id, version_id) VALUES (:story, :version)"
                ),
                {"story": s1_v1.story_id, "version": s1_v1.version_id},
            )
        await asyncio.to_thread(upgrade, create_engine(CONFIG), "head")

        s1_v2_saved = await stories.save_turn(
            owner,
            dialog,
            "вторая",
            "готово",
            draft=StoryDraft(
                title="Новая луна",
                text="Текст 2",
                format="markdown",
                base_version_id=s1_v1.version_id,
            ),
        )
        assert s1_v2_saved is not None and s1_v2_saved[1].artifact is not None
        s1_v2 = s1_v2_saved[1].artifact

        second = await stories.save_turn(
            owner,
            dialog,
            "другая",
            "готово",
            draft=StoryDraft(title="Вторая сказка", text="Текст Б", format="markdown"),
        )
        assert second is not None and second[1].artifact is not None
        s2_v1 = second[1].artifact
        await stories.pin(owner, s2_v1.story_id, s2_v1.version_id)

        shelf = await stories.library(owner, pinned=True)
        assert [item.latest.story_id for item in shelf] == [
            s2_v1.story_id,
            s1_v1.story_id,
        ]
        s1_item = shelf[1]
        assert s1_item.latest.title == "Новая луна"
        assert s1_item.latest.number == 2
        assert s1_item.pinned is not None
        assert s1_item.pinned.version_id == s1_v1.version_id
        assert s1_item.pinned.title == "Черновик луны"
        assert s1_item.pinned.number == 1
        assert s1_item.pinned_at is not None

        # Re-pinning moves the first story to the top of the shelf and updates version response.
        await stories.pin(owner, s1_v1.story_id, s1_v2.version_id)
        reordered = await stories.library(owner, pinned=True)
        assert [item.latest.story_id for item in reordered] == [
            s1_v1.story_id,
            s2_v1.story_id,
        ]
        opened = await stories.version(owner, s1_v1.story_id, s1_v1.version_id)
        assert opened.pinned_version_id == s1_v2.version_id
        await stories.pin(owner, s1_v1.story_id, None)
        unpinned = await stories.version(owner, s1_v1.story_id, s1_v1.version_id)
        assert unpinned.pinned_version_id is None
    finally:
        await engine.dispose()
