"""Application configuration loaded from environment variables."""

from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SYSTEM_PROMPT_PATH = PROJECT_ROOT / "docs" / "prompts" / "system_prompt.md"
DEFAULT_DB_PATH = PROJECT_ROOT / "sitesaathi.db"
DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"
DEFAULT_GEMINI_TIMEOUT_SECONDS = 25.0


@dataclass(frozen=True)
class Settings:
    """Runtime settings for SiteSaathi. Never log or expose secret values."""

    gemini_api_key: str | None
    gemini_model: str
    gemini_timeout_seconds: float
    system_prompt_path: Path
    db_path: Path


def get_settings(db_path_override: Path | str | None = None) -> Settings:
    """Load .env if present and return current environment settings."""
    load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

    api_key = (os.getenv("GEMINI_API_KEY") or "").strip() or None
    model = (os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL

    raw_timeout = os.getenv("GEMINI_TIMEOUT_SECONDS", str(DEFAULT_GEMINI_TIMEOUT_SECONDS))
    try:
        timeout = float(raw_timeout)
    except ValueError:
        timeout = DEFAULT_GEMINI_TIMEOUT_SECONDS

    if db_path_override is not None:
        resolved_db_path = Path(db_path_override)
    else:
        raw_db_path = (os.getenv("DB_PATH") or "").strip()
        resolved_db_path = Path(raw_db_path) if raw_db_path else DEFAULT_DB_PATH

    return Settings(
        gemini_api_key=api_key,
        gemini_model=model,
        gemini_timeout_seconds=timeout,
        system_prompt_path=DEFAULT_SYSTEM_PROMPT_PATH,
        db_path=resolved_db_path,
    )


def has_gemini_api_key() -> bool:
    """Return True if a non-empty GEMINI_API_KEY is configured."""
    return get_settings().gemini_api_key is not None
