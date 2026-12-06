import asyncio
import os
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from redis.asyncio import Redis

from smeshariki_ai.application import DialogEvent, DialogEventType
from smeshariki_ai.cache import RedisConfig, create_redis
from smeshariki_ai.cache.dialog_streams import KEY_PREFIX, RedisDialogEventBroker

REDIS_URL = os.environ.get("TEST_REDIS_URL")
pytestmark = pytest.mark.skipif(not REDIS_URL, reason="TEST_REDIS_URL is not set")


@pytest.fixture
async def redis() -> AsyncIterator[Redis]:
    client = create_redis(RedisConfig(url=REDIS_URL or "redis://unused"))
    try:
        yield client
    finally:
        await client.aclose()


async def test_redis_replays_a_burst_without_a_per_subscriber_queue(
    redis: Redis,
) -> None:
    first_worker = RedisDialogEventBroker(redis)
    second_worker = RedisDialogEventBroker(redis)
    dialog_id, run_id = uuid4(), uuid4()
    first = await first_worker.subscribe(dialog_id)
    second = await second_worker.subscribe(dialog_id)
    try:
        async with asyncio.timeout(5):
            for index in range(1, 102):
                await first_worker.publish(
                    dialog_id,
                    DialogEvent(
                        type=DialogEventType.MESSAGE_DELTA,
                        run_id=run_id,
                        delta_index=index,
                        delta="word",
                    ),
                )
            initial = await first.receive()
            assert (
                initial is not None and initial.delta_index == 1 and initial.stream_id
            )
            await first_worker.unsubscribe(first)
            resumed = await second_worker.subscribe(
                dialog_id, last_event_id=initial.stream_id
            )
            events = [await resumed.receive() for _ in range(100)]
            assert [event.delta_index for event in events if event is not None] == list(
                range(2, 102)
            )
            assert (
                len({event.stream_id for event in events if event is not None}) == 100
            )
            other = await second.receive()
            assert other == initial
    finally:
        await first_worker.shutdown()
        await second_worker.shutdown()
        await redis.delete(KEY_PREFIX + str(dialog_id))


async def test_redis_signals_lost_cursor_and_keeps_retention_bounded(
    redis: Redis,
) -> None:
    broker = RedisDialogEventBroker(redis, max_events=2, ttl_seconds=30)
    dialog_id = uuid4()
    key = KEY_PREFIX + str(dialog_id)
    first = await broker.subscribe(dialog_id)
    try:
        async with asyncio.timeout(3):
            await broker.publish(
                dialog_id, DialogEvent(type=DialogEventType.MESSAGE_START)
            )
            cursor = await first.receive()
            assert cursor is not None and cursor.stream_id
            for text in ("next", "latest"):
                await broker.publish(
                    dialog_id,
                    DialogEvent(type=DialogEventType.MESSAGE_DELTA, delta=text),
                )
            assert await redis.xlen(key) == 2
            assert 0 < await redis.ttl(key) <= 30
            trimmed = await broker.subscribe(dialog_id, last_event_id=cursor.stream_id)
            assert await trimmed.receive() == DialogEvent(type=DialogEventType.RESYNC)

            await redis.delete(key)
            lost = await broker.subscribe(dialog_id, last_event_id=cursor.stream_id)
            assert await lost.receive() == DialogEvent(type=DialogEventType.RESYNC)
            await broker.publish(
                dialog_id, DialogEvent(type=DialogEventType.MESSAGE_END, message_id=1)
            )
            terminal = await lost.receive()
            assert terminal is not None and terminal.type is DialogEventType.MESSAGE_END
    finally:
        await broker.shutdown()
        await redis.delete(key)
