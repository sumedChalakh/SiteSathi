"""Gemini agent turn logic with runtime prompt loading, JSON validation, retry, and fallback."""

from collections.abc import Callable
from datetime import date
import json
import logging
from pathlib import Path

from google import genai
from google.genai import types
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.schemas import AgentResponse, ExtractedReport, Session
from app.state import apply_agent_turn

logger = logging.getLogger(__name__)

LLMCaller = Callable[[str, str], str]


def load_system_prompt(path: Path | None = None) -> str:
    """Load the system prompt from disk at runtime (never hard-coded)."""
    prompt_path = path or get_settings().system_prompt_path
    return prompt_path.read_text(encoding="utf-8").strip()


def strip_markdown_fences(raw_text: str) -> str:
    """Remove optional ```json ... ``` wrappers if a model emits them."""
    text = raw_text.strip()
    if not text.startswith("```"):
        return text
    lines = text.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def build_turn_payload(
    session: Session,
    user_text: str,
    retry_hint: str | None = None,
) -> str:
    """Build structured context sent to the model for one supervisor turn."""
    recent_turns = [
        {"role": t.role, "text": t.text, "state": t.state}
        for t in session.turns[-8:]
    ]
    payload = {
        "today": date.today().isoformat(),
        "current_state": session.state,
        "current_report": session.report.model_dump(mode="json"),
        "recent_turns": recent_turns,
        "supervisor_input": user_text,
    }
    if retry_hint:
        payload["retry_instruction"] = retry_hint
    return json.dumps(payload, ensure_ascii=False)


def call_gemini(system_prompt: str, user_payload: str, settings: Settings) -> str:
    """Call Gemini in JSON mode with configured model and timeout."""
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")

    timeout_ms = max(1000, int(settings.gemini_timeout_seconds * 1000))
    client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(timeout=timeout_ms),
    )
    response = client.models.generate_content(
        model=settings.gemini_model,
        contents=user_payload,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            response_mime_type="application/json",
            response_schema=AgentResponse,
            temperature=0.1,
        ),
    )
    return response.text or ""


def fallback_response(session: Session) -> AgentResponse:
    """Safe spoken fallback when the model fails twice or input is blank."""
    safe_state = session.state if session.state != "saved" else "confirming"
    return AgentResponse(
        reply="Maaf kijiye, network ya aawaz clear nahi thi. Kya aap dobara bol sakte hain?",
        state=safe_state,
        report=ExtractedReport(),
        missing=[],
        is_unintelligible=True,
    )


def _is_non_retryable_error(exc: Exception) -> bool:
    """Do not waste a retry on missing credentials or permanent 4xx client errors (except 429)."""
    if isinstance(exc, RuntimeError) and "GEMINI_API_KEY" in str(exc):
        return True
    code = getattr(exc, "code", None)
    return isinstance(code, int) and 400 <= code < 500 and code != 429


def agent_turn(
    session: Session,
    user_text: str,
    llm_call: LLMCaller | None = None,
) -> tuple[Session, AgentResponse]:
    """Run one text turn: call LLM in JSON mode, validate, retry once, then fallback."""
    if session.state == "saved":
        already_saved_reply = AgentResponse(
            reply="Yeh report pehle hi save ho chuki hai.",
            state="confirming",
            report=ExtractedReport(),
            missing=[],
        )
        return session, already_saved_reply

    if not user_text.strip():
        return apply_agent_turn(session, user_text, fallback_response(session))

    settings = get_settings()
    system_prompt = load_system_prompt(settings.system_prompt_path)
    caller = llm_call or (lambda prompt, payload: call_gemini(prompt, payload, settings))

    parsed: AgentResponse | None = None
    retry_hint: str | None = None

    # Try at most twice: initial attempt + one retry on invalid JSON or transient failure.
    for attempt in range(2):
        try:
            payload = build_turn_payload(session, user_text, retry_hint=retry_hint)
            raw = caller(system_prompt, payload)
            cleaned = strip_markdown_fences(raw)
            parsed = AgentResponse.model_validate_json(cleaned)
            break
        except (ValidationError, ValueError) as exc:
            logger.warning(
                "Agent JSON validation failed on attempt %d (model=%s): %s",
                attempt + 1,
                settings.gemini_model,
                type(exc).__name__,
            )
            retry_hint = "Previous response was invalid JSON. Return ONLY valid JSON matching the schema."
        except Exception as exc:
            code = getattr(exc, "code", None)
            status = getattr(exc, "status", None)
            logger.warning(
                "Agent call failed on attempt %d (model=%s, code=%s, status=%s): %s",
                attempt + 1,
                settings.gemini_model,
                code,
                status,
                type(exc).__name__,
            )
            if _is_non_retryable_error(exc):
                break
            retry_hint = None

    if parsed is None:
        parsed = fallback_response(session)

    return apply_agent_turn(session, user_text, parsed)
