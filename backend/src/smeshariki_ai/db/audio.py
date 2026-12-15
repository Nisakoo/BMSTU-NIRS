from collections.abc import Collection, Iterator
from contextlib import contextmanager
from datetime import timedelta
from uuid import UUID

from asyncpg import PostgresError
from sqlalchemy import Column, Row, Table, case, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from smeshariki_ai.db.tables import (
    audio_object_deletions,
    message_audio,
    story_version_audio,
)
from smeshariki_ai.speech.errors import SpeechStoreUnavailableError
from smeshariki_ai.speech.models import (
    AudioArtifact,
    AudioRecord,
    AudioSourceId,
    SpeechStatus,
)
from smeshariki_ai.speech.store import AudioStore


@contextmanager
def _unavailable_on_failure() -> Iterator[None]:
    try:
        yield
    except (SQLAlchemyError, PostgresError, OSError, TimeoutError) as error:
        raise SpeechStoreUnavailableError from error


def _source(source_id: AudioSourceId) -> tuple[Table, Column]:
    if isinstance(source_id, UUID):
        return story_version_audio, story_version_audio.c.version_id
    return message_audio, message_audio.c.message_id


class PostgresAudioStore(AudioStore):
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def get(self, source_id: AudioSourceId, voice_id: str) -> AudioRecord | None:
        table, key = _source(source_id)
        with _unavailable_on_failure():
            async with self._engine.connect() as connection:
                row = (
                    await connection.execute(
                        select(table).where(
                            key == source_id,
                            table.c.voice_id == voice_id,
                        )
                    )
                ).first()
        return None if row is None else _record(row)

    async def ready_voices(
        self, source_ids: Collection[AudioSourceId]
    ) -> dict[AudioSourceId, frozenset[str]]:
        result: dict[AudioSourceId, set[str]] = {}
        if not source_ids:
            return {}
        with _unavailable_on_failure():
            async with self._engine.connect() as connection:
                for kind in (int, UUID):
                    ids = [key for key in source_ids if isinstance(key, kind)]
                    if not ids:
                        continue
                    table, key = _source(ids[0])
                    statement = select(key, table.c.voice_id).where(
                        key.in_(ids), table.c.object_key.is_not(None)
                    )
                    for source_id, voice in await connection.execute(statement):
                        result.setdefault(source_id, set()).add(voice)
        return {key: frozenset(voices) for key, voices in result.items()}

    async def start(
        self,
        source_id: AudioSourceId,
        voice_id: str,
        *,
        text_hash: str,
        voice_version: str,
    ) -> AudioRecord:
        table, key = _source(source_id)
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                await connection.execute(
                    pg_insert(table)
                    .values(
                        **{key.name: source_id},
                        voice_id=voice_id,
                        status=SpeechStatus.PENDING.value,
                        text_hash=text_hash,
                        voice_version=voice_version,
                    )
                    .on_conflict_do_nothing(
                        index_elements=[
                            key,
                            table.c.voice_id,
                        ]
                    )
                )
                row = (
                    await connection.execute(
                        select(table)
                        .where(
                            key == source_id,
                            table.c.voice_id == voice_id,
                        )
                        .with_for_update()
                    )
                ).first()
                if row is None:
                    raise SpeechStoreUnavailableError
                current = _record(row)
                if (
                    current.status is SpeechStatus.PENDING
                    and current.text_hash == text_hash
                    and current.voice_version == voice_version
                ):
                    return current
                updated = (
                    await connection.execute(
                        update(table)
                        .where(
                            key == source_id,
                            table.c.voice_id == voice_id,
                        )
                        .values(
                            status=SpeechStatus.PENDING.value,
                            text_hash=text_hash,
                            voice_version=voice_version,
                            error_code=None,
                            updated_at=func.now(),
                        )
                        .returning(table)
                    )
                ).first()
                assert updated is not None
        return _record(updated)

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
    ) -> AudioRecord | None:
        table, key = _source(source_id)
        statement = (
            update(table)
            .where(
                *_matching_pending(
                    table, key, source_id, voice_id, text_hash, voice_version
                )
            )
            .values(
                status=SpeechStatus.READY.value,
                object_key=object_key,
                size_bytes=size_bytes,
                etag=etag,
                mime_type=artifact.mime_type,
                duration_ms=artifact.duration_ms,
                **({"audio_data": None} if table is message_audio else {}),
                error_code=None,
                updated_at=func.now(),
            )
            .returning(table)
        )
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                row = (await connection.execute(statement)).first()
        return None if row is None else _record(row)

    async def fail(
        self,
        source_id: AudioSourceId,
        voice_id: str,
        *,
        text_hash: str,
        voice_version: str,
        error_code: str,
    ) -> AudioRecord | None:
        table, key = _source(source_id)
        statement = (
            update(table)
            .where(
                *_matching_pending(
                    table, key, source_id, voice_id, text_hash, voice_version
                )
            )
            .values(
                status=case(
                    (table.c.object_key.is_not(None), SpeechStatus.READY.value),
                    else_=SpeechStatus.FAILED.value,
                ),
                error_code=error_code,
                updated_at=func.now(),
            )
            .returning(table)
        )
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                row = (await connection.execute(statement)).first()
        return None if row is None else _record(row)

    async def reset_pending(self) -> int:
        count = 0
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                for table in (message_audio, story_version_audio):
                    statement = (
                        update(table)
                        .where(table.c.status == SpeechStatus.PENDING.value)
                        .values(
                            status=case(
                                (
                                    table.c.object_key.is_not(None),
                                    SpeechStatus.READY.value,
                                ),
                                else_=SpeechStatus.FAILED.value,
                            ),
                            error_code=case(
                                (table.c.object_key.is_not(None), None),
                                else_="interrupted",
                            ),
                            updated_at=func.now(),
                        )
                    )
                    result = await connection.execute(statement)
                    count += result.rowcount
        return count

    async def legacy_records(self) -> tuple[AudioRecord, ...]:
        statement = select(message_audio).where(
            message_audio.c.audio_data.is_not(None),
            message_audio.c.object_key.is_(None),
        )
        with _unavailable_on_failure():
            async with self._engine.connect() as connection:
                rows = (await connection.execute(statement)).all()
        return tuple(_record(row) for row in rows)

    async def clear_legacy_audio(
        self,
        source_id: AudioSourceId,
        voice_id: str,
        *,
        object_key: str,
        size_bytes: int,
        etag: str,
    ) -> bool:
        statement = (
            update(message_audio)
            .where(
                message_audio.c.message_id == source_id,
                message_audio.c.voice_id == voice_id,
                message_audio.c.audio_data.is_not(None),
                message_audio.c.object_key.is_(None),
            )
            .values(
                object_key=object_key,
                size_bytes=size_bytes,
                etag=etag,
                audio_data=None,
                updated_at=func.now(),
            )
        )
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                result = await connection.execute(statement)
        return result.rowcount != 0


PostgresMessageAudioStore = PostgresAudioStore


class PostgresAudioCleanupQueue:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def enqueue(self, key: str) -> None:
        statement = (
            pg_insert(audio_object_deletions)
            .values(object_key=key)
            .on_conflict_do_nothing(
                index_elements=[audio_object_deletions.c.object_key]
            )
        )
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                await connection.execute(statement)

    async def due(self, limit: int) -> tuple[str, ...]:
        statement = (
            select(audio_object_deletions.c.object_key)
            .where(audio_object_deletions.c.retry_after <= func.now())
            .order_by(
                audio_object_deletions.c.retry_after,
                audio_object_deletions.c.object_key,
            )
            .limit(limit)
        )
        with _unavailable_on_failure():
            async with self._engine.connect() as connection:
                return tuple((await connection.scalars(statement)).all())

    async def defer(self, key: str, delay: timedelta) -> None:
        statement = (
            update(audio_object_deletions)
            .where(audio_object_deletions.c.object_key == key)
            .values(retry_after=func.now() + delay)
        )
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                await connection.execute(statement)

    async def acknowledge(self, key: str) -> None:
        statement = delete(audio_object_deletions).where(
            audio_object_deletions.c.object_key == key
        )
        with _unavailable_on_failure():
            async with self._engine.begin() as connection:
                await connection.execute(statement)


def _matching_pending(
    table: Table,
    key: Column,
    source_id: AudioSourceId,
    voice_id: str,
    text_hash: str,
    voice_version: str,
) -> tuple[object, ...]:
    return (
        key == source_id,
        table.c.voice_id == voice_id,
        table.c.status == SpeechStatus.PENDING.value,
        table.c.text_hash == text_hash,
        table.c.voice_version == voice_version,
    )


def _record(row: Row) -> AudioRecord:  # type: ignore[type-arg]
    data = row._mapping.get("audio_data")
    return AudioRecord(
        source_id=row._mapping.get("version_id", row._mapping.get("message_id")),
        voice_id=row.voice_id,
        status=SpeechStatus(row.status),
        text_hash=row.text_hash,
        voice_version=row.voice_version,
        object_key=row.object_key,
        size_bytes=row.size_bytes,
        etag=row.etag,
        mime_type=row.mime_type,
        duration_ms=row.duration_ms,
        audio_data=bytes(data) if data is not None else None,
        error_code=row.error_code,
    )
