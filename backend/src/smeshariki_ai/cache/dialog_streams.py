import asyncio
import re
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from pydantic import ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError

from smeshariki_ai.application import (
    DialogEvent,
    DialogEventBroker,
    DialogEventStoreUnavailableError,
    DialogEventType,
    DialogSubscription,
)

KEY_PREFIX = "dialog:events:"
_FIRST_ID = "0-0"
_BATCH_SIZE = 64
_STREAM_ID = re.compile(r"[0-9]{1,20}-[0-9]{1,20}")
_MAX_ID_PART = (1 << 64) - 1


@contextmanager
def _translate_redis_errors() -> Iterator[None]:
    try:
        yield
    except (RedisError, OSError, TimeoutError) as error:
        raise DialogEventStoreUnavailableError from error


def _valid_cursor(cursor: str) -> bool:
    return bool(_STREAM_ID.fullmatch(cursor)) and all(
        int(number) <= _MAX_ID_PART for number in cursor.split("-")
    )


class _RedisDialogSubscription:
    def __init__(
        self,
        redis: Redis,
        dialog_id: UUID,
        cursor: str,
        *,
        resync: bool,
        block_ms: int | None,
    ) -> None:
        self.dialog_id = dialog_id
        self.closed = False
        self._redis = redis
        self._key = KEY_PREFIX + str(dialog_id)
        self._cursor = cursor
        self._block_ms = block_ms
        self._pending: deque[DialogEvent] = deque()
        if resync:
            self._pending.append(DialogEvent(type=DialogEventType.RESYNC))

    async def receive(self) -> DialogEvent | None:
        while not self.closed:
            if self._pending:
                return self._pending.popleft()

            with _translate_redis_errors():
                streams = await self._redis.xread(
                    {self._key: self._cursor}, count=_BATCH_SIZE, block=self._block_ms
                )
            if self.closed:
                return None
            if not streams:
                if self._block_ms is None:
                    await asyncio.sleep(0.1)
                continue

            for entry_id, fields in streams[0][1]:
                self._cursor = entry_id.decode("ascii")
                try:
                    event = DialogEvent.model_validate_json(fields[b"event"])
                except (KeyError, ValidationError):
                    event = DialogEvent(type=DialogEventType.RESYNC)
                self._pending.append(
                    event.model_copy(update={"stream_id": self._cursor})
                )
        return None


class RedisDialogEventBroker(DialogEventBroker):
    def __init__(
        self,
        redis: Redis,
        *,
        socket_timeout_seconds: float = 2,
        max_events: int = 4096,
        ttl_seconds: int = 900,
    ) -> None:
        self._redis = redis
        self._max_events = max_events
        self._ttl_seconds = ttl_seconds
        if max_events <= 0 or ttl_seconds <= 0:
            raise ValueError("Redis stream retention must be positive.")
        self._block_ms = min(1000, int(socket_timeout_seconds * 500)) or None
        self._subscriptions: dict[UUID, set[_RedisDialogSubscription]] = {}
        self._closed = False

    async def subscribe(
        self, dialog_id: UUID, *, last_event_id: str | None = None
    ) -> DialogSubscription:
        if self._closed:
            raise DialogEventStoreUnavailableError
        key = KEY_PREFIX + str(dialog_id)
        with _translate_redis_errors():
            if (
                last_event_id is not None
                and _valid_cursor(last_event_id)
                and (
                    last_event_id == _FIRST_ID
                    or await self._redis.xrange(
                        key, last_event_id, last_event_id, count=1
                    )
                )
            ):
                cursor = last_event_id
                resync = False
            else:
                tail = await self._redis.xrevrange(key, count=1)
                cursor = tail[0][0].decode("ascii") if tail else _FIRST_ID
                resync = last_event_id is not None
        if self._closed:
            raise DialogEventStoreUnavailableError
        subscription = _RedisDialogSubscription(
            self._redis, dialog_id, cursor, resync=resync, block_ms=self._block_ms
        )
        self._subscriptions.setdefault(dialog_id, set()).add(subscription)
        return subscription

    async def unsubscribe(self, subscription: DialogSubscription) -> None:
        if not isinstance(subscription, _RedisDialogSubscription):
            return
        subscription.closed = True
        subscriptions = self._subscriptions.get(subscription.dialog_id)
        if subscriptions is not None:
            subscriptions.discard(subscription)
            if not subscriptions:
                self._subscriptions.pop(subscription.dialog_id, None)

    async def publish(self, dialog_id: UUID, event: DialogEvent) -> None:
        if self._closed:
            return
        key = KEY_PREFIX + str(dialog_id)
        with _translate_redis_errors():
            async with self._redis.pipeline(transaction=True) as pipeline:
                pipeline.xadd(
                    key,
                    {"event": event.model_dump_json(exclude={"stream_id"})},
                    maxlen=self._max_events,
                    approximate=False,
                )
                pipeline.expire(key, self._ttl_seconds)
                await pipeline.execute()

    async def close_dialog(self, dialog_id: UUID) -> None:
        for subscription in self._subscriptions.pop(dialog_id, ()):
            subscription.closed = True

    async def shutdown(self) -> None:
        self._closed = True
        for dialog_id in tuple(self._subscriptions):
            await self.close_dialog(dialog_id)
