from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import HTTPException, Response, status
from fastapi.responses import JSONResponse

from smeshariki_ai.speech.errors import (
    SpeechTextTooLongError,
    SpeechUnavailableError,
    SpeechVoiceError,
)
from smeshariki_ai.speech.models import AudioPayload, AudioSourceId, SpeechStatus
from smeshariki_ai.speech.service import NarratorSpeechService


def require_speech(service: NarratorSpeechService | None) -> NarratorSpeechService:
    if service is None:
        raise HTTPException(503, "Voiceover is unavailable.")
    return service


@contextmanager
def speech_errors() -> Iterator[None]:
    try:
        yield
    except SpeechTextTooLongError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Answer is too long for voiceover.",
        ) from error
    except SpeechVoiceError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Unknown narrator voice.",
        ) from error
    except SpeechUnavailableError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Voiceover is unavailable.",
        ) from error


def audio_response(
    payload: AudioPayload | None, source_id: AudioSourceId, download: bool
) -> Response:
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Message not found."
            if isinstance(source_id, int)
            else "Audio not found.",
        )
    record = payload.record
    if record.status is SpeechStatus.PENDING and not payload.data:
        return JSONResponse({"status": "pending"}, status_code=status.HTTP_202_ACCEPTED)
    if record.object_key is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Voiceover failed.",
        )
    disposition = "attachment" if download else "inline"
    return Response(
        content=payload.data,
        media_type=record.mime_type,
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": (
                f'{disposition}; filename="smeshariki-{source_id}-'
                f'{record.voice_id}.mp3"'
            ),
            "ETag": f'"{record.etag or record.text_hash[:16]}"',
        },
    )
