"""FastAPI application factory and Stage 2 API endpoints."""

from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.agent import agent_turn
from app.config import PROJECT_ROOT, get_settings
from app.db import (
    SessionNotFoundError,
    confirm_and_save_report,
    create_session,
    get_report,
    get_session,
    init_db,
    list_reports,
    save_chat_turn,
)
from app.schemas import (
    AgentResponse,
    ChatRequest,
    ChatResponse,
    ConfirmRequest,
    ConfirmResponse,
    ReportRecord,
    Session,
    SessionCreateResponse,
    VERIFICATION_NOTE,
)
from app.state import ConfirmConflictError

AgentTurnFn = Callable[[Session, str], tuple[Session, AgentResponse]]


def create_app(
    db_path: Path | str | None = None,
    agent_turn_fn: AgentTurnFn | None = None,
) -> FastAPI:
    """Create a FastAPI app bound to an isolated or configured SQLite database."""
    resolved_db_path = get_settings(db_path_override=db_path).db_path
    turn_handler = agent_turn_fn or agent_turn

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):
        init_db(fastapi_app.state.db_path)
        yield

    fastapi_app = FastAPI(title="SiteSaathi", lifespan=lifespan)
    fastapi_app.state.db_path = resolved_db_path
    fastapi_app.state.agent_turn_fn = turn_handler
    # Initialize immediately when an explicit db_path is passed (e.g., pytest tmp_path);
    # default module-level app initializes on server startup in lifespan so imports stay side-effect free.
    if db_path is not None:
        init_db(resolved_db_path)

    static_dir = PROJECT_ROOT / "static"
    fastapi_app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @fastapi_app.get("/")
    def index() -> FileResponse:
        """Serve the single-page frontend."""
        return FileResponse(static_dir / "index.html")

    @fastapi_app.get("/health")
    def health() -> dict[str, str]:
        """Basic health check endpoint."""
        return {"status": "ok"}

    @fastapi_app.post("/api/session", response_model=SessionCreateResponse)
    def start_session() -> SessionCreateResponse:
        """Create and persist a new DPR conversation session."""
        session = create_session(fastapi_app.state.db_path)
        return SessionCreateResponse(
            session_id=session.session_id,
            state=session.state,
            report=session.report,
            greeting="Namaste! Aaj site par kya kaam hua?",
        )

    @fastapi_app.get("/api/session/{session_id}", response_model=Session)
    def read_session(session_id: str) -> Session:
        """Read current session state, report, and persisted turns for safe UI reconciliation."""
        try:
            return get_session(fastapi_app.state.db_path, session_id)
        except SessionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @fastapi_app.post("/api/chat", response_model=ChatResponse)
    def chat_turn(req: ChatRequest) -> ChatResponse:
        """Run one text turn for an active session and persist updated state + turns."""
        try:
            session = get_session(fastapi_app.state.db_path, req.session_id)
        except SessionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        if session.state == "saved":
            raise HTTPException(
                status_code=409,
                detail="Session is already saved and cannot be modified.",
            )

        prev_turn_count = len(session.turns)
        updated_session, agent_resp = fastapi_app.state.agent_turn_fn(session, req.message)
        new_turns = updated_session.turns[prev_turn_count:]

        save_chat_turn(fastapi_app.state.db_path, updated_session, new_turns)
        return ChatResponse(
            session_id=updated_session.session_id,
            reply=agent_resp.reply,
            state=updated_session.state,
            report=updated_session.report,
            missing=agent_resp.missing,
        )

    @fastapi_app.post("/api/confirm", response_model=ConfirmResponse)
    def confirm_report(req: ConfirmRequest) -> ConfirmResponse:
        """Explicitly confirm and atomically persist a Daily Progress Report."""
        try:
            record, already_saved = confirm_and_save_report(
                fastapi_app.state.db_path,
                req.session_id,
            )
        except SessionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ConfirmConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        return ConfirmResponse(
            report_id=record.id,
            session_id=record.session_id,
            state="saved",
            already_saved=already_saved,
            report=record.report,
            created_at=record.created_at,
            verification_note=VERIFICATION_NOTE,
        )

    @fastapi_app.get("/api/reports", response_model=list[ReportRecord])
    def read_reports() -> list[ReportRecord]:
        """List all saved Daily Progress Reports."""
        return list_reports(fastapi_app.state.db_path)

    @fastapi_app.get("/api/reports/{report_id}", response_model=ReportRecord)
    def read_report(report_id: int) -> ReportRecord:
        """Return a single saved Daily Progress Report."""
        record = get_report(fastapi_app.state.db_path, report_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"Report {report_id} not found.")
        return record

    @fastapi_app.get("/api/reports/{report_id}/pdf")
    def read_report_pdf(report_id: int) -> None:
        """PDF export stub for Stage 2 (implemented with reportlab in Stage 5)."""
        record = get_report(fastapi_app.state.db_path, report_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"Report {report_id} not found.")
        raise HTTPException(status_code=501, detail="PDF export is implemented in Stage 5")

    return fastapi_app


app = create_app()
