"""Pydantic schemas for Daily Progress Reports, sessions, and agent responses."""

from datetime import date, datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

FieldStatus = Literal["not_asked", "reported", "none", "not_available"]
ConversationState = Literal["gathering", "clarifying", "confirming", "saved"]
AgentSuggestedState = Literal["gathering", "clarifying", "confirming"]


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
    """In-memory conversation session for Stage 1 (persisted in SQLite in Stage 2)."""

    session_id: str = Field(default_factory=lambda: str(uuid4()))
    state: ConversationState = "gathering"
    report: DailyReport = Field(default_factory=DailyReport)
    turns: list[Turn] = Field(default_factory=list)
