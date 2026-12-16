"""Application configuration loaded from environment variables."""

from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SYSTEM_PROMPT_PATH = PROJECT_ROOT / "docs" / "prompts" / "system_prompt.md"
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
DEFAULT_GEMINI_TIMEOUT_SECONDS = 15.0


@dataclass(frozen=True)
class Settings:
    """Runtime settings for SiteSaathi. Never log or expose secret values."""

    gemini_api_key: str | None
    gemini_model: str
    gemini_timeout_seconds: float
    system_prompt_path: Path


def get_settings() -> Settings:
    """Load .env if present and return current environment settings."""
    load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

    api_key = (os.getenv("GEMINI_API_KEY") or "").strip() or None
    model = (os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL

    raw_timeout = os.getenv("GEMINI_TIMEOUT_SECONDS", str(DEFAULT_GEMINI_TIMEOUT_SECONDS))
    try:
        timeout = float(raw_timeout)
    except ValueError:
        timeout = DEFAULT_GEMINI_TIMEOUT_SECONDS

    return Settings(
        gemini_api_key=api_key,
        gemini_model=model,
        gemini_timeout_seconds=timeout,
        system_prompt_path=DEFAULT_SYSTEM_PROMPT_PATH,
    )


def has_gemini_api_key() -> bool:
    """Return True if a non-empty GEMINI_API_KEY is configured."""
    return get_settings().gemini_api_key is not None
