import asyncio
import logging
from datetime import timedelta
from typing import Protocol

from smeshariki_ai.observability import log_event
from smeshariki_ai.speech.errors import (
    SpeechObjectStoreError,
    SpeechStoreUnavailableError,
)
from smeshariki_ai.speech.objects import AudioObjectStore

logger = logging.getLogger(__name__)

_BATCH_SIZE = 32
_POLL_SECONDS = 5
_RETRY_DELAY = timedelta(seconds=30)


class AudioCleanupQueue(Protocol):
    async def enqueue(self, key: str) -> None: ...

    async def due(self, limit: int) -> tuple[str, ...]: ...

    async def defer(self, key: str, delay: timedelta) -> None: ...

    async def acknowledge(self, key: str) -> None: ...


class AudioObjectCleanup:
    def __init__(self, objects: AudioObjectStore, queue: AudioCleanupQueue) -> None:
        self._objects = objects
        self._queue = queue

    async def enqueue(self, key: str) -> None:
        await self._queue.enqueue(key)

    async def run(self) -> None:
        while True:
            try:
                await self.process_pending()
            except SpeechStoreUnavailableError:
                log_event(
                    logger,
                    logging.WARNING,
                    "speech.objects.cleanup_queue_failed",
                    outcome="failed",
                )
            await asyncio.sleep(_POLL_SECONDS)

    async def process_pending(self) -> None:
        for key in await self._queue.due(_BATCH_SIZE):
            try:
                await self._objects.delete(key)
            except SpeechObjectStoreError:
                log_event(
                    logger,
                    logging.WARNING,
                    "speech.objects.delete_failed",
                    outcome="failed",
                )
                await self._queue.defer(key, _RETRY_DELAY)
            else:
                await self._queue.acknowledge(key)
