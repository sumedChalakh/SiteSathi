"""Sarvam AI STT (saaras:v4) and TTS (bulbul:v4-flash) integration with retry and fallback."""

import asyncio
import base64
import binascii
import json
import logging

import httpx

from app.config import Settings
from app.schemas import STTResponse

logger = logging.getLogger(__name__)

SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text"
SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"
MAX_AUDIO_BYTES = 5 * 1024 * 1024  # 5 MB hard cap for <=28s push-to-talk audio
MAX_TTS_CHARS = 2500
RETRY_DELAY_SECONDS = 0.4

SUPPORTED_AUDIO_EXTENSIONS = {
    ".wav",
    ".mp3",
    ".aac",
    ".aiff",
    ".ogg",
    ".opus",
    ".flac",
    ".mp4",
    ".m4a",
    ".amr",
    ".wma",
    ".webm",
}
SUPPORTED_AUDIO_CONTENT_TYPES = {
    "audio/wav",
    "audio/x-wav",
    "audio/wave",
    "audio/mpeg",
    "audio/mp3",
    "audio/aac",
    "audio/aiff",
    "audio/ogg",
    "application/ogg",
    "audio/opus",
    "audio/flac",
    "audio/mp4",
    "audio/m4a",
    "audio/amr",
    "audio/x-ms-wma",
    "audio/webm",
    "video/webm",
}

TTS_SPEAKER_BY_LANG = {
    "hi-IN": "kavya_hi_conversational",
    "en-IN": "simran_en_customer",
}

CONSTRUCTION_KEYTERMS = [
    "slab",
    "casting",
    "shuttering",
    "cement",
    "bags",
    "mason",
    "helper",
    "steel",
    "sand",
    "aggregate",
    "concrete",
    "plastering",
    "curing",
    "brickwork",
    "PCC",
    "RCC",
    "footing",
    "column",
    "beam",
    "kg",
    "cubic meter",
    "brass",
]


class AudioValidationError(Exception):
    """Raised on empty, oversized, or over-duration uploads or invalid TTS text."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class SarvamFallbackError(Exception):
    """Raised when Sarvam TTS is disabled, unconfigured, or fails and browser TTS should run."""


def normalize_language_code(language_code: str | None) -> str:
    """Restrict speech language codes to supported hi-IN and en-IN options."""
    if language_code == "en-IN":
        return "en-IN"
    return "hi-IN"


def _is_retryable_status(status_code: int) -> bool:
    """Retry only on rate limit (429) or server errors (5xx), never 400/401/402/403."""
    return status_code == 429 or 500 <= status_code < 600


def validate_audio_upload(
    audio_bytes: bytes,
    duration_seconds: float | None,
    max_seconds: int,
    filename: str | None = None,
    content_type: str | None = None,
) -> None:
    """Reject empty, unsupported, oversized, or over-limit recordings before calling Sarvam."""
    if len(audio_bytes) == 0:
        raise AudioValidationError(400, "Uploaded audio is empty.")
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise AudioValidationError(413, "Uploaded audio exceeds maximum size limit.")
    if duration_seconds is not None and duration_seconds > max_seconds:
        raise AudioValidationError(
            400,
            f"Recording exceeds the {max_seconds}-second limit.",
        )

    ext = ""
    if filename and "." in filename:
        ext = "." + filename.rsplit(".", 1)[-1].lower()
    mime = (content_type or "").split(";")[0].strip().lower()

    # Reject explicitly unsupported formats while allowing browser MediaRecorder variants and generic streams with valid audio extensions.
    if mime and mime != "application/octet-stream":
        if mime not in SUPPORTED_AUDIO_CONTENT_TYPES and not mime.startswith("audio/"):
            raise AudioValidationError(415, f"Unsupported audio content type: {mime}")
    if ext and ext not in SUPPORTED_AUDIO_EXTENSIONS:
        raise AudioValidationError(415, f"Unsupported audio file extension: {ext}")


async def transcribe_with_sarvam(
    audio_bytes: bytes,
    filename: str,
    content_type: str,
    language_code: str,
    settings: Settings,
    client: httpx.AsyncClient | None = None,
) -> STTResponse:
    """Call Sarvam saaras:v4 in codemix mode with 1 bounded retry on transient errors."""
    lang = normalize_language_code(language_code)

    if settings.speech_provider != "sarvam" or not settings.sarvam_api_key:
        return STTResponse(
            transcript=None,
            language_code=lang,
            provider="browser",
            fallback_to_browser=True,
            reason="Sarvam STT is not active or API key is missing.",
        )

    headers = {"api-subscription-key": settings.sarvam_api_key}
    form_data = {
        "model": settings.sarvam_stt_model,
        "mode": "codemix",
        "language_code": lang,
        "keyterms": json.dumps(CONSTRUCTION_KEYTERMS),
    }

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=settings.sarvam_timeout_seconds)
    last_reason = "Sarvam STT request failed."

    try:
        for attempt in range(2):
            try:
                files = {
                    "file": (
                        filename or "recording.webm",
                        audio_bytes,
                        content_type or "audio/webm",
                    )
                }
                resp = await http.post(
                    SARVAM_STT_URL,
                    headers=headers,
                    data=form_data,
                    files=files,
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_reason = f"Sarvam STT transient error ({type(exc).__name__})."
                logger.warning("Sarvam STT attempt %d failed: %s", attempt + 1, type(exc).__name__)
                if attempt == 0:
                    await asyncio.sleep(RETRY_DELAY_SECONDS)
                    continue
                break

            if resp.status_code == 200:
                try:
                    data = resp.json()
                except ValueError:
                    last_reason = "Sarvam STT returned invalid JSON."
                    logger.warning("Sarvam STT returned non-JSON response")
                    break
                transcript = (data.get("transcript") or "").strip()
                detected_lang = data.get("language_code") or lang
                if not transcript:
                    return STTResponse(
                        transcript="",
                        language_code=detected_lang,
                        provider="sarvam",
                        fallback_to_browser=False,
                        reason="Empty transcript returned by Sarvam STT.",
                    )
                return STTResponse(
                    transcript=transcript,
                    language_code=detected_lang,
                    provider="sarvam",
                    fallback_to_browser=False,
                )

            last_reason = f"Sarvam STT error (HTTP {resp.status_code})."
            logger.warning("Sarvam STT attempt %d HTTP %d", attempt + 1, resp.status_code)
            if _is_retryable_status(resp.status_code) and attempt == 0:
                await asyncio.sleep(RETRY_DELAY_SECONDS)
                continue
            # Never retry 401/402/403/400 or other non-retryable client errors.
            break
    finally:
        if owns_client:
            await http.aclose()

    return STTResponse(
        transcript=None,
        language_code=lang,
        provider="browser",
        fallback_to_browser=True,
        reason=last_reason,
    )


async def synthesize_with_sarvam(
    text: str,
    language_code: str,
    settings: Settings,
    client: httpx.AsyncClient | None = None,
) -> bytes:
    """Call Sarvam bulbul:v4-flash TTS, decode base64 MP3, or raise SarvamFallbackError."""
    cleaned = text.strip()
    if not cleaned:
        raise AudioValidationError(400, "TTS text must not be empty.")
    if len(cleaned) > MAX_TTS_CHARS:
        raise AudioValidationError(400, f"TTS text exceeds {MAX_TTS_CHARS} characters.")

    if settings.speech_provider != "sarvam" or not settings.sarvam_api_key:
        raise SarvamFallbackError("Sarvam TTS is not active or API key is missing.")

    lang = normalize_language_code(language_code)
    speaker = TTS_SPEAKER_BY_LANG[lang]
    headers = {
        "api-subscription-key": settings.sarvam_api_key,
        "Content-Type": "application/json",
    }
    payload = {
        "text": cleaned,
        "language_code": lang,
        "model": settings.sarvam_tts_model,
        "speaker": speaker,
        "output_audio_codec": "mp3",
    }

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=settings.sarvam_timeout_seconds)
    last_reason = "Sarvam TTS request failed."

    try:
        for attempt in range(2):
            try:
                resp = await http.post(SARVAM_TTS_URL, headers=headers, json=payload)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_reason = f"Sarvam TTS transient error ({type(exc).__name__})."
                logger.warning("Sarvam TTS attempt %d failed: %s", attempt + 1, type(exc).__name__)
                if attempt == 0:
                    await asyncio.sleep(RETRY_DELAY_SECONDS)
                    continue
                break

            if resp.status_code == 200:
                try:
                    data = resp.json()
                    audios = data.get("audios") or []
                    if not audios or not isinstance(audios[0], str):
                        raise SarvamFallbackError("Sarvam TTS returned no audio data.")
                    return base64.b64decode(audios[0], validate=True)
                except (ValueError, binascii.Error) as exc:
                    logger.warning("Sarvam TTS returned invalid audio payload: %s", type(exc).__name__)
                    raise SarvamFallbackError("Sarvam TTS returned invalid audio payload.") from exc

            last_reason = f"Sarvam TTS error (HTTP {resp.status_code})."
            logger.warning("Sarvam TTS attempt %d HTTP %d", attempt + 1, resp.status_code)
            if _is_retryable_status(resp.status_code) and attempt == 0:
                await asyncio.sleep(RETRY_DELAY_SECONDS)
                continue
            break
    finally:
        if owns_client:
            await http.aclose()

    raise SarvamFallbackError(last_reason)
