from abc import ABC, abstractmethod
from collections.abc import Collection

from smeshariki_ai.speech.models import AudioArtifact, AudioRecord, AudioSourceId


class AudioStore(ABC):
    """Voiceover metadata keyed by source and narrator voice."""

    @abstractmethod
    async def get(
        self, source_id: AudioSourceId, voice_id: str
    ) -> AudioRecord | None: ...

    @abstractmethod
    async def ready_voices(
        self, source_ids: Collection[AudioSourceId]
    ) -> dict[AudioSourceId, frozenset[str]]:
        """Return voices with an existing Ceph object for each source."""

    @abstractmethod
    async def start(
        self,
        source_id: AudioSourceId,
        voice_id: str,
        *,
        text_hash: str,
        voice_version: str,
    ) -> AudioRecord:
        """Mark a new generation pending without forgetting the previous object."""

    @abstractmethod
    async def complete(
        self,
        source_id: AudioSourceId,
        voice_id: str,
        *,
        text_hash: str,
        voice_version: str,
        artifact: AudioArtifact,
        object_key: str,
        size_bytes: int,
        etag: str,
    ) -> AudioRecord | None: ...

    @abstractmethod
    async def fail(
        self,
        source_id: AudioSourceId,
        voice_id: str,
        *,
        text_hash: str,
        voice_version: str,
        error_code: str,
    ) -> AudioRecord | None: ...

    @abstractmethod
    async def reset_pending(self) -> int: ...

    @abstractmethod
    async def legacy_records(self) -> tuple[AudioRecord, ...]:
        """Rows whose bytes still live in PostgreSQL and need a Ceph upload."""

    @abstractmethod
    async def clear_legacy_audio(
        self,
        source_id: AudioSourceId,
        voice_id: str,
        *,
        object_key: str,
        size_bytes: int,
        etag: str,
    ) -> bool:
        """Return whether the legacy row was updated to point to the Ceph object."""


MessageAudioStore = AudioStore
