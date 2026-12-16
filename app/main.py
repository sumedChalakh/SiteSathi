"""FastAPI application factory and Stage 2 API endpoints."""

from collections import OrderedDict
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
import logging
from pathlib import Path
import threading

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.agent import agent_turn
from app.config import PROJECT_ROOT, Settings, get_settings
from app.db import (
    MalformedRecordError,
    SessionExpiredError,
    SessionNotFoundError,
    confirm_and_save_report,
    create_session,
    get_report,
    get_session,
    init_db,
    is_session_expired,
    list_reports,
    save_chat_turn,
)
from app.pdf import PDFGenerationError, render_report_pdf
from app.seed import seed_demo_report
from app.schemas import (
    AgentResponse,
    ChatRequest,
    ChatResponse,
    ConfirmRequest,
    ConfirmResponse,
    ReportRecord,
    STTResponse,
    Session,
    SessionCreateResponse,
    SpeechConfigResponse,
    TTSRequest,
    VERIFICATION_NOTE,
)
from app.speech import (
    AudioValidationError,
    SarvamFallbackError,
    synthesize_with_sarvam,
    transcribe_with_sarvam,
    validate_audio_upload,
)
from app.state import ConfirmConflictError

logger = logging.getLogger(__name__)

AgentTurnFn = Callable[[Session, str], tuple[Session, AgentResponse]]
STTFn = Callable[[bytes, str, str, str, Settings], Awaitable[STTResponse]]
TTSFn = Callable[[str, str, Settings], Awaitable[bytes]]

MAX_CACHED_CHAT_RESPONSES = 200


def create_app(
    db_path: Path | str | None = None,
    agent_turn_fn: AgentTurnFn | None = None,
    stt_fn: STTFn | None = None,
    tts_fn: TTSFn | None = None,
) -> FastAPI:
    """Create a FastAPI app bound to an isolated or configured SQLite database."""
    resolved_db_path = get_settings(db_path_override=db_path).db_path
    turn_handler = agent_turn_fn or agent_turn
    stt_handler = stt_fn or transcribe_with_sarvam
    tts_handler = tts_fn or synthesize_with_sarvam

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):
        init_db(fastapi_app.state.db_path)
        if get_settings(db_path_override=fastapi_app.state.db_path).seed_demo_on_empty:
            seed_demo_report(fastapi_app.state.db_path)
        yield

    fastapi_app = FastAPI(title="SiteSaathi", lifespan=lifespan)
    fastapi_app.state.db_path = resolved_db_path
    fastapi_app.state.agent_turn_fn = turn_handler
    fastapi_app.state.stt_fn = stt_handler
    fastapi_app.state.tts_fn = tts_handler
    fastapi_app.state.session_locks = {}
    fastapi_app.state.session_locks_guard = threading.Lock()
    fastapi_app.state.recent_chat_responses = OrderedDict()

    def _get_session_lock(session_id: str) -> threading.Lock:
        with fastapi_app.state.session_locks_guard:
            lock = fastapi_app.state.session_locks.get(session_id)
            if lock is None:
                lock = threading.Lock()
                fastapi_app.state.session_locks[session_id] = lock
            return lock

    @fastapi_app.exception_handler(MalformedRecordError)
    async def malformed_record_handler(_request: Request, exc: MalformedRecordError) -> JSONResponse:
        logger.error("Malformed stored record: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": str(exc)})

    @fastapi_app.exception_handler(PDFGenerationError)
    async def pdf_error_handler(_request: Request, exc: PDFGenerationError) -> JSONResponse:
        return JSONResponse(status_code=500, content={"detail": str(exc)})

    @fastapi_app.exception_handler(Exception)
    async def unexpected_error_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled server exception: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "Internal server error."})
    # Initialize immediately when an explicit db_path is passed (e.g., pytest tmp_path);
    # default module-level app initializes on server startup in lifespan so imports stay side-effect free.
    if db_path is not None:
        init_db(resolved_db_path)

    static_dir = PROJECT_ROOT / "static"
    fastapi_app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @fastapi_app.get("/")
    def index() -> FileResponse:
        """Serve the single-page voice assistant frontend."""
        return FileResponse(static_dir / "index.html")

    @fastapi_app.get("/reports")
    def reports_page() -> FileResponse:
        """Serve the saved DPR list page."""
        return FileResponse(static_dir / "reports.html")

    @fastapi_app.get("/reports/{report_id}")
    def report_detail_page(report_id: int) -> FileResponse:
        """Serve the saved DPR detail page."""
        return FileResponse(static_dir / "reports.html")

    @fastapi_app.get("/health")
    def health() -> dict[str, str]:
        """Basic health check endpoint."""
        return {"status": "ok"}

    @fastapi_app.get("/api/speech/config", response_model=SpeechConfigResponse)
    def speech_config() -> SpeechConfigResponse:
        """Return active speech provider and recording cap without exposing secrets."""
        settings = get_settings(db_path_override=fastapi_app.state.db_path)
        return SpeechConfigResponse(
            speech_provider=settings.speech_provider,
            sarvam_available=bool(
                settings.speech_provider == "sarvam" and settings.sarvam_api_key
            ),
            max_audio_seconds=settings.sarvam_max_audio_seconds,
        )

    @fastapi_app.post("/api/stt", response_model=STTResponse)
    async def speech_to_text(
        file: UploadFile = File(...),
        language_code: str = Form("hi-IN"),
        duration_seconds: float | None = Form(None),
    ) -> STTResponse:
        """Transcribe uploaded push-to-talk audio via Sarvam STT with fallback signal."""
        settings = get_settings(db_path_override=fastapi_app.state.db_path)
        audio_bytes = await file.read()
        try:
            validate_audio_upload(
                audio_bytes,
                duration_seconds=duration_seconds,
                max_seconds=settings.sarvam_max_audio_seconds,
                filename=file.filename,
                content_type=file.content_type,
            )
        except AudioValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

        return await fastapi_app.state.stt_fn(
            audio_bytes,
            file.filename or "recording.webm",
            file.content_type or "audio/webm",
            language_code,
            settings,
        )

    @fastapi_app.post("/api/tts")
    async def text_to_speech(req: TTSRequest) -> Response:
        """Synthesize reply text via Sarvam TTS (MP3) or return 503 fallback signal."""
        settings = get_settings(db_path_override=fastapi_app.state.db_path)
        try:
            audio_bytes = await fastapi_app.state.tts_fn(
                req.text,
                req.language_code,
                settings,
            )
        except AudioValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except SarvamFallbackError as exc:
            return JSONResponse(
                status_code=503,
                content={"detail": str(exc), "fallback_to_browser": True},
            )
        return Response(content=audio_bytes, media_type="audio/mpeg")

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
        settings = get_settings(db_path_override=fastapi_app.state.db_path)
        lock = _get_session_lock(req.session_id)

        with lock:
            cache_key = (req.session_id, req.client_turn_id) if req.client_turn_id else None
            if cache_key and cache_key in fastapi_app.state.recent_chat_responses:
                return fastapi_app.state.recent_chat_responses[cache_key]

            try:
                session = get_session(fastapi_app.state.db_path, req.session_id)
            except SessionNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc

            if is_session_expired(session.created_at, settings.session_expiry_hours):
                raise HTTPException(
                    status_code=410,
                    detail="Session has expired. Please start a new session.",
                )

            if session.state == "saved":
                raise HTTPException(
                    status_code=409,
                    detail="Session is already saved and cannot be modified.",
                )

            user_turns = sum(1 for t in session.turns if t.role == "user")
            if user_turns >= settings.max_session_turns:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Maximum {settings.max_session_turns} conversation turns reached for this session. "
                        "Confirm the report or start a new session."
                    ),
                )

            prev_turn_count = len(session.turns)
            updated_session, agent_resp = fastapi_app.state.agent_turn_fn(session, req.message)
            new_turns = updated_session.turns[prev_turn_count:]

            save_chat_turn(fastapi_app.state.db_path, updated_session, new_turns)
            response = ChatResponse(
                session_id=updated_session.session_id,
                reply=agent_resp.reply,
                state=updated_session.state,
                report=updated_session.report,
                missing=agent_resp.missing,
            )

            if cache_key:
                cache = fastapi_app.state.recent_chat_responses
                cache[cache_key] = response
                while len(cache) > MAX_CACHED_CHAT_RESPONSES:
                    cache.popitem(last=False)

            return response

    @fastapi_app.post("/api/confirm", response_model=ConfirmResponse)
    def confirm_report(req: ConfirmRequest) -> ConfirmResponse:
        """Explicitly confirm and atomically persist a Daily Progress Report."""
        settings = get_settings(db_path_override=fastapi_app.state.db_path)
        try:
            record, already_saved = confirm_and_save_report(
                fastapi_app.state.db_path,
                req.session_id,
                expiry_hours=settings.session_expiry_hours,
            )
        except SessionNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except SessionExpiredError as exc:
            raise HTTPException(status_code=410, detail=str(exc)) from exc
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
    def read_report_pdf(report_id: int) -> Response:
        """Render and download a saved DPR as a printable PDF."""
        record = get_report(fastapi_app.state.db_path, report_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"Report {report_id} not found.")
        settings = get_settings(db_path_override=fastapi_app.state.db_path)
        pdf_bytes = render_report_pdf(record, font_path=settings.pdf_font_path)
        filename = f"sitesaathi_dpr_{report_id}_{record.report_date.isoformat()}.pdf"
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    return fastapi_app


app = create_app()
