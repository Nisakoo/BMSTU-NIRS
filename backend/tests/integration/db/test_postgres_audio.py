import asyncio
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from smeshariki_ai.agent import Message, MessageRole
from smeshariki_ai.auth import Role
from smeshariki_ai.db import (
    DatabaseConfig,
    PostgresHistoryStore,
    PostgresMessageAudioStore,
    PostgresUserStore,
    create_engine,
)
from smeshariki_ai.db.audio import PostgresAudioCleanupQueue
from smeshariki_ai.db.migrate import upgrade
from smeshariki_ai.db.stories import PostgresStoryStore
from smeshariki_ai.speech import AudioArtifact, SpeechStatus
from smeshariki_ai.speech.cleanup import AudioObjectCleanup
from smeshariki_ai.speech.config import SpeechConfig
from smeshariki_ai.speech.errors import SpeechObjectStoreError
from smeshariki_ai.speech.fake import FakeAudioEncoder, FakeSpeechProvider
from smeshariki_ai.speech.memory_objects import InMemoryAudioObjectStore
from smeshariki_ai.speech.objects import ObjectInfo
from smeshariki_ai.speech.service import NarratorSpeechService
from smeshariki_ai.stories.models import StoryDraft

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)

pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not set")
CONFIG = DatabaseConfig(url=DATABASE_URL or "postgresql+asyncpg://unused")


async def migrate_fresh() -> None:
    migration_engine = create_engine(CONFIG)
    async with migration_engine.begin() as connection:
        await connection.execute(text("DROP SCHEMA public CASCADE"))
        await connection.execute(text("CREATE SCHEMA public"))
    await migration_engine.dispose()
    await asyncio.to_thread(upgrade, create_engine(CONFIG), "head")


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    await migrate_fresh()
    value = create_engine(CONFIG)
    try:
        yield value
    finally:
        await value.dispose()


async def add_user(engine: AsyncEngine, login: str) -> UUID:
    user = await PostgresUserStore(engine).create(
        uuid4(), login, "$argon2id$hash", Role.USER, NOW
    )
    return user.id


async def answer(engine: AsyncEngine, owner: UUID | None = None) -> tuple[UUID, int]:
    if owner is None:
        owner = await add_user(engine, "krosh")
    history = PostgresHistoryStore(engine)
    dialog_id = await history.create(owner)
    _, answer_id = await history.append(
        dialog_id,
        (
            Message(role=MessageRole.USER, content="q"),
            Message(role=MessageRole.ASSISTANT, content="Однажды…"),
        ),
    )
    return dialog_id, answer_id


async def test_audio_metadata_is_stored_per_voice_and_deleted_with_dialog(
    engine: AsyncEngine,
) -> None:
    dialog_id, answer_id = await answer(engine)
    store = PostgresMessageAudioStore(engine)

    pending = await store.start(
        answer_id, "aidar", text_hash="hash", voice_version="v1"
    )
    assert pending.status is SpeechStatus.PENDING

    ready = await store.complete(
        answer_id,
        "aidar",
        text_hash="hash",
        voice_version="v1",
        artifact=AudioArtifact(data=b"mp3", duration_ms=1500),
        object_key="aidar.mp3",
        size_bytes=3,
        etag="etag",
    )
    assert ready is not None and ready.has_audio
    assert await store.get(answer_id, "aidar") == ready
    assert await store.get(answer_id, "baya") is None
    assert await store.ready_voices([answer_id]) == {answer_id: frozenset({"aidar"})}

    regenerating = await store.start(
        answer_id, "aidar", text_hash="hash", voice_version="v1"
    )
    assert regenerating.status is SpeechStatus.PENDING
    assert regenerating.object_key == "aidar.mp3"

    await store.start(answer_id, "baya", text_hash="hash", voice_version="v1")
    await store.complete(
        answer_id,
        "baya",
        text_hash="hash",
        voice_version="v1",
        artifact=AudioArtifact(data=b"mp3", duration_ms=1000),
        object_key="baya.mp3",
        size_bytes=3,
        etag="etag2",
    )
    assert await store.ready_voices([answer_id]) == {
        answer_id: frozenset({"aidar", "baya"})
    }

    queue = PostgresAudioCleanupQueue(engine)
    statement = text("DELETE FROM dialogs WHERE id = :id")
    async with engine.connect() as connection:
        await connection.execute(statement, {"id": dialog_id})
        assert await queue.due(10) == ()
        await connection.rollback()

    assert await queue.due(10) == ()
    assert await store.get(answer_id, "aidar") == regenerating
    async with engine.begin() as connection:
        await connection.execute(statement, {"id": dialog_id})

    assert await store.get(answer_id, "aidar") is None
    assert await store.get(answer_id, "baya") is None
    assert await queue.due(10) == ("aidar.mp3", "baya.mp3")


async def test_cleanup_retries_ceph_after_worker_restart(
    engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    queue = PostgresAudioCleanupQueue(engine)
    objects = InMemoryAudioObjectStore()
    await objects.put("removed.mp3", b"audio", content_type="audio/mpeg")
    await queue.enqueue("removed.mp3")
    await queue.enqueue("removed.mp3")
    assert await queue.due(10) == ("removed.mp3",)

    async def unavailable(key: str) -> None:
        raise SpeechObjectStoreError

    with monkeypatch.context() as failing:
        failing.setattr(objects, "delete", unavailable)
        await AudioObjectCleanup(objects, queue).process_pending()

    assert await queue.due(10) == ()
    assert "removed.mp3" in objects.objects
    async with engine.begin() as connection:
        await connection.execute(
            text("UPDATE audio_object_deletions SET retry_after = now()")
        )

    await AudioObjectCleanup(
        objects, PostgresAudioCleanupQueue(engine)
    ).process_pending()

    assert objects.objects == {}
    assert objects.deleted == ["removed.mp3"]
    assert await queue.due(10) == ()


async def test_generation_completed_after_dialog_delete_queues_the_unpublished_object(
    engine: AsyncEngine,
) -> None:
    owner = await add_user(engine, "krosh")
    dialog_id, answer_id = await answer(engine, owner)
    history = PostgresHistoryStore(engine)
    objects_written = asyncio.Event()
    release_upload = asyncio.Event()

    class PausedObjectStore(InMemoryAudioObjectStore):
        async def put(self, key: str, data: bytes, *, content_type: str) -> ObjectInfo:
            info = await super().put(key, data, content_type=content_type)
            objects_written.set()
            await release_upload.wait()
            return info

    objects = PausedObjectStore()
    queue = PostgresAudioCleanupQueue(engine)
    audio = PostgresMessageAudioStore(engine)
    speech = NarratorSpeechService(
        history_store=history,
        audio_store=audio,
        object_store=objects,
        provider=FakeSpeechProvider(),
        encoder=FakeAudioEncoder(),
        config=SpeechConfig(),
        cleanup_queue=queue,
    )

    try:
        async with asyncio.timeout(2):
            await speech.request(owner, dialog_id, answer_id, "aidar")
            task = speech._tasks[(answer_id, "aidar")]
            await objects_written.wait()
            key = next(iter(objects.objects))
            await history.delete(owner, dialog_id)
            release_upload.set()
            await task

        assert await audio.get(answer_id, "aidar") is None
        assert await queue.due(10) == (key,)
        await AudioObjectCleanup(objects, queue).process_pending()
        assert key not in objects.objects
    finally:
        await speech.shutdown()


async def test_fail_and_reset_pending_keep_old_objects(engine: AsyncEngine) -> None:
    _, answer_id = await answer(engine)
    store = PostgresMessageAudioStore(engine)
    await store.start(answer_id, "aidar", text_hash="t", voice_version="v")
    await store.complete(
        answer_id,
        "aidar",
        text_hash="t",
        voice_version="v",
        artifact=AudioArtifact(data=b"mp3", duration_ms=10),
        object_key="old.mp3",
        size_bytes=3,
        etag="etag",
    )
    await store.start(answer_id, "aidar", text_hash="t", voice_version="v")
    failed = await store.fail(
        answer_id,
        "aidar",
        text_hash="t",
        voice_version="v",
        error_code="synthesis_failed",
    )
    assert failed is not None
    assert failed.status is SpeechStatus.READY
    assert failed.object_key == "old.mp3"

    await store.start(answer_id, "eugene", text_hash="t", voice_version="v")
    assert await store.reset_pending() == 1
    eugene = await store.get(answer_id, "eugene")
    assert eugene is not None
    assert eugene.status is SpeechStatus.FAILED
    assert eugene.error_code == "interrupted"


async def test_legacy_audio_bytes_can_be_backfilled(engine: AsyncEngine) -> None:
    _, answer_id = await answer(engine)
    store = PostgresMessageAudioStore(engine)
    await store.start(answer_id, "eugene", text_hash="t", voice_version="v")
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "UPDATE message_audio SET status='ready', audio_data=:data, "
                "mime_type='audio/mpeg', duration_ms=10 "
                "WHERE message_id=:message_id AND voice_id='eugene'"
            ),
            {"data": b"legacy", "message_id": answer_id},
        )

    legacy = await store.legacy_records()
    assert len(legacy) == 1
    await store.clear_legacy_audio(
        answer_id,
        "eugene",
        object_key="legacy.mp3",
        size_bytes=6,
        etag="etag",
    )
    assert await store.legacy_records() == ()
    record = await store.get(answer_id, "eugene")
    assert record is not None
    assert record.object_key == "legacy.mp3"
    assert record.audio_data is None


async def test_version_audio_survives_dialog_but_is_deleted_with_story(
    engine: AsyncEngine,
) -> None:
    owner = await add_user(engine, "reader")
    history = PostgresHistoryStore(engine)
    dialog = await history.create(owner)
    stories = PostgresStoryStore(engine)
    audio = PostgresMessageAudioStore(engine)
    queue = PostgresAudioCleanupQueue(engine)
    base = None
    ids = []
    for voice in ("aidar", "xenia"):
        saved = await stories.save_turn(
            owner,
            dialog,
            "Запрос",
            "Сказка готова.",
            draft=StoryDraft(
                title="Звезда",
                text="Однажды…",
                base_version_id=base,
            ),
        )
        assert saved and saved[1].artifact
        ref = saved[1].artifact
        base = ref.version_id
        ids.append(base)
        await audio.start(base, voice, text_hash="hash", voice_version="v1")
        await audio.complete(
            base,
            voice,
            text_hash="hash",
            voice_version="v1",
            artifact=AudioArtifact(data=b"mp3", duration_ms=10),
            object_key=f"{voice}.mp3",
            size_bytes=3,
            etag="etag",
        )
    await history.delete(owner, dialog)
    async with engine.connect() as connection:
        await connection.execute(
            text("DELETE FROM stories WHERE id = :id"), {"id": ref.story_id}
        )
        await connection.rollback()
    assert await queue.due(10) == ()
    assert await audio.ready_voices(ids) == {ids[0]: {"aidar"}, ids[1]: {"xenia"}}
    await audio.start(base, "aidar", text_hash="h", voice_version="v1")
    await stories.delete(owner, ref.story_id)
    assert await audio.ready_voices(ids) == {}
    assert set(await queue.due(10)) == {"aidar.mp3", "xenia.mp3"}
    assert (
        await audio.complete(
            base,
            "aidar",
            text_hash="h",
            voice_version="v1",
            artifact=AudioArtifact(data=b"mp3", duration_ms=10),
            object_key="late.mp3",
            size_bytes=3,
            etag="etag",
        )
        is None
    )
