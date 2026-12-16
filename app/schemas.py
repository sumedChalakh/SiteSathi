"""Pydantic schemas for Daily Progress Reports, sessions, and agent responses."""

from datetime import date, datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

FieldStatus = Literal["not_asked", "reported", "none", "not_available"]
ConversationState = Literal["gathering", "clarifying", "confirming", "saved"]
AgentSuggestedState = Literal["gathering", "clarifying", "confirming"]
SpeechProvider = Literal["browser", "sarvam"]

VERIFICATION_NOTE = "Supervisor-reported. Not independently verified."


class WorkItem(BaseModel):
    """One construction work activity completed or progressed on site."""

    activity: str
    location: str | None = None
    quantity: float | None = None
    unit: str | None = None


class ManpowerItem(BaseModel):
    """One trade count on site (e.g., mason, helper)."""

    trade: str
    count: int | None = None


class MaterialItem(BaseModel):
    """Material consumed or received on site."""

    name: str
    quantity: float | None = None
    unit: str | None = None
    movement: Literal["consumed", "received"] | None = None


class ExtractedReport(BaseModel):
    """Partial report extracted by the LLM for a single turn."""

    report_date: date | None = None
    site_name: str | None = None
    work_done: list[WorkItem] = Field(default_factory=list)
    manpower: list[ManpowerItem] = Field(default_factory=list)
    manpower_status: FieldStatus = "not_asked"
    materials: list[MaterialItem] = Field(default_factory=list)
    materials_status: FieldStatus = "not_asked"
    blockers: list[str] = Field(default_factory=list)


class DailyReport(BaseModel):
    """Canonical session Daily Progress Report stored by the backend."""

    report_date: date = Field(default_factory=date.today)
    site_name: str | None = None
    work_done: list[WorkItem] = Field(default_factory=list)
    manpower: list[ManpowerItem] = Field(default_factory=list)
    manpower_status: FieldStatus = "not_asked"
    materials: list[MaterialItem] = Field(default_factory=list)
    materials_status: FieldStatus = "not_asked"
    blockers: list[str] = Field(default_factory=list)
    # Only the backend sets this to True inside confirm_session().
    supervisor_confirmed: bool = False


class AgentResponse(BaseModel):
    """Structured JSON output returned by Gemini on each turn."""

    reply: str
    state: AgentSuggestedState
    report: ExtractedReport = Field(default_factory=ExtractedReport)
    missing: list[str] = Field(default_factory=list)
    is_correction: bool = False
    clarification_needed: bool = False
    is_unintelligible: bool = False


class Turn(BaseModel):
    """One conversation turn recorded in a session."""

    role: Literal["user", "assistant"]
    text: str
    state: ConversationState
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Session(BaseModel):
    """In-memory/persisted conversation session."""

    session_id: str = Field(default_factory=lambda: str(uuid4()))
    state: ConversationState = "gathering"
    report: DailyReport = Field(default_factory=DailyReport)
    turns: list[Turn] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SessionCreateResponse(BaseModel):
    """Response returned by POST /api/session."""

    session_id: str
    state: ConversationState
    report: DailyReport
    greeting: str


class ChatRequest(BaseModel):
    """Request body for POST /api/chat."""

    session_id: str
    message: str
    client_turn_id: str | None = None


class ChatResponse(BaseModel):
    """Response returned by POST /api/chat."""

    session_id: str
    reply: str
    state: ConversationState
    report: DailyReport
    missing: list[str] = Field(default_factory=list)


class ConfirmRequest(BaseModel):
    """Request body for POST /api/confirm."""

    session_id: str


class ReportRecord(BaseModel):
    """Persisted Daily Progress Report returned by report read endpoints."""

    id: int
    session_id: str
    report_date: date
    site_name: str | None = None
    report: DailyReport
    created_at: datetime
    verification_note: str = VERIFICATION_NOTE


class ConfirmResponse(BaseModel):
    """Response returned by POST /api/confirm."""

    report_id: int
    session_id: str
    state: ConversationState
    already_saved: bool
    report: DailyReport
    created_at: datetime
    verification_note: str = VERIFICATION_NOTE


class SpeechConfigResponse(BaseModel):
    """Public speech configuration exposed to the frontend (never exposes keys)."""

    speech_provider: SpeechProvider
    sarvam_available: bool
    max_audio_seconds: int


class STTResponse(BaseModel):
    """Response returned by POST /api/stt."""

    transcript: str | None = None
    language_code: str | None = None
    provider: SpeechProvider
    fallback_to_browser: bool = False
    reason: str | None = None


class TTSRequest(BaseModel):
    """Request body for POST /api/tts."""

    text: str = Field(min_length=1, max_length=2500)
    language_code: str = "hi-IN"
