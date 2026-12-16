"""Application configuration loaded from environment variables."""

from dataclasses import dataclass
import logging
import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SYSTEM_PROMPT_PATH = PROJECT_ROOT / "docs" / "prompts" / "system_prompt.md"
DEFAULT_DB_PATH = PROJECT_ROOT / "sitesaathi.db"
DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"
DEFAULT_GEMINI_TIMEOUT_SECONDS = 25.0
DEFAULT_SARVAM_STT_MODEL = "saaras:v4"
DEFAULT_SARVAM_TTS_MODEL = "bulbul:v4-flash"
DEFAULT_SARVAM_TIMEOUT_SECONDS = 15.0
DEFAULT_SARVAM_MAX_AUDIO_SECONDS = 28
DEFAULT_MAX_SESSION_TURNS = 20
DEFAULT_SESSION_EXPIRY_HOURS = 24.0

SpeechProvider = Literal["browser", "sarvam"]


@dataclass(frozen=True)
class Settings:
    """Runtime settings for SiteSaathi. Never log or expose secret values."""

    gemini_api_key: str | None
    gemini_model: str
    gemini_timeout_seconds: float
    system_prompt_path: Path
    db_path: Path
    sarvam_api_key: str | None
    speech_provider: SpeechProvider
    sarvam_stt_model: str
    sarvam_tts_model: str
    sarvam_timeout_seconds: float
    sarvam_max_audio_seconds: int
    pdf_font_path: str | None = None
    max_session_turns: int = DEFAULT_MAX_SESSION_TURNS
    session_expiry_hours: float = DEFAULT_SESSION_EXPIRY_HOURS
    seed_demo_on_empty: bool = False


def _parse_float(raw: str | None, default: float) -> float:
    try:
        return float(raw) if raw is not None else default
    except ValueError:
        return default


def _parse_int(raw: str | None, default: int) -> int:
    try:
        return int(raw) if raw is not None else default
    except ValueError:
        return default


def get_settings(db_path_override: Path | str | None = None) -> Settings:
    """Load .env if present and return current environment settings."""
    load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

    api_key = (os.getenv("GEMINI_API_KEY") or "").strip() or None
    model = (os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    timeout = _parse_float(os.getenv("GEMINI_TIMEOUT_SECONDS"), DEFAULT_GEMINI_TIMEOUT_SECONDS)

    if db_path_override is not None:
        resolved_db_path = Path(db_path_override)
    else:
        raw_db_path = (os.getenv("DB_PATH") or "").strip()
        resolved_db_path = Path(raw_db_path) if raw_db_path else DEFAULT_DB_PATH

    sarvam_key = (os.getenv("SARVAM_API_KEY") or "").strip() or None
    raw_provider = (os.getenv("SPEECH_PROVIDER") or "browser").strip().lower()
    if raw_provider not in ("browser", "sarvam", ""):
        logger.warning("Invalid SPEECH_PROVIDER=%r; defaulting to 'browser'.", raw_provider)
    speech_provider: SpeechProvider = "sarvam" if raw_provider == "sarvam" else "browser"
    if speech_provider == "sarvam" and sarvam_key is None:
        logger.warning("SPEECH_PROVIDER=sarvam but SARVAM_API_KEY is missing; browser speech fallback will be used.")

    sarvam_stt_model = (os.getenv("SARVAM_STT_MODEL") or DEFAULT_SARVAM_STT_MODEL).strip() or DEFAULT_SARVAM_STT_MODEL
    sarvam_tts_model = (os.getenv("SARVAM_TTS_MODEL") or DEFAULT_SARVAM_TTS_MODEL).strip() or DEFAULT_SARVAM_TTS_MODEL
    sarvam_timeout = _parse_float(os.getenv("SARVAM_TIMEOUT_SECONDS"), DEFAULT_SARVAM_TIMEOUT_SECONDS)
    sarvam_max_audio = _parse_int(os.getenv("SARVAM_MAX_AUDIO_SECONDS"), DEFAULT_SARVAM_MAX_AUDIO_SECONDS)
    pdf_font_path = (os.getenv("PDF_FONT_PATH") or "").strip() or None
    max_session_turns = max(1, _parse_int(os.getenv("MAX_SESSION_TURNS"), DEFAULT_MAX_SESSION_TURNS))
    session_expiry_hours = max(0.01, _parse_float(os.getenv("SESSION_EXPIRY_HOURS"), DEFAULT_SESSION_EXPIRY_HOURS))
    seed_demo_on_empty = (os.getenv("SEED_DEMO_ON_EMPTY") or "false").strip().lower() in ("1", "true", "yes")

    return Settings(
        gemini_api_key=api_key,
        gemini_model=model,
        gemini_timeout_seconds=timeout,
        system_prompt_path=DEFAULT_SYSTEM_PROMPT_PATH,
        db_path=resolved_db_path,
        sarvam_api_key=sarvam_key,
        speech_provider=speech_provider,
        sarvam_stt_model=sarvam_stt_model,
        sarvam_tts_model=sarvam_tts_model,
        sarvam_timeout_seconds=sarvam_timeout,
        sarvam_max_audio_seconds=sarvam_max_audio,
        pdf_font_path=pdf_font_path,
        max_session_turns=max_session_turns,
        session_expiry_hours=session_expiry_hours,
        seed_demo_on_empty=seed_demo_on_empty,
    )


def has_gemini_api_key() -> bool:
    """Return True if a non-empty GEMINI_API_KEY is configured."""
    return get_settings().gemini_api_key is not None


def has_sarvam_api_key() -> bool:
    """Return True if a non-empty SARVAM_API_KEY is configured."""
    return get_settings().sarvam_api_key is not None
