"""SQLite persistence for SiteSaathi sessions, turns, and confirmed reports."""

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from app.schemas import DailyReport, ReportRecord, Session, Turn, VERIFICATION_NOTE
from app.state import build_saved_report, validate_can_confirm


class SessionNotFoundError(Exception):
    """Raised when a session ID does not exist in SQLite."""


class SessionExpiredError(Exception):
    """Raised when a session is older than the configured expiry window."""


class MalformedRecordError(Exception):
    """Raised when stored SQLite JSON/date fields cannot be parsed safely."""


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(db_path),
        timeout=10.0,
        isolation_level=None,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def _write_tx(db_path: Path):
    """Explicit BEGIN IMMEDIATE transaction with guaranteed rollback on error."""
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def init_db(db_path: Path) -> None:
    """Create sessions, turns, and reports tables if they do not exist."""
    with _write_tx(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                state TEXT NOT NULL,
                report_json TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS turns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                state TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL UNIQUE,
                report_date TEXT NOT NULL,
                site_name TEXT,
                report_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(id)
            )
            """
        )


def _parse_utc_datetime(raw_iso: str) -> datetime:
    dt = datetime.fromisoformat(raw_iso)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def is_session_expired(created_at: datetime, expiry_hours: float, now: datetime | None = None) -> bool:
    """Return True if session age exceeds expiry_hours."""
    current = now or datetime.now(timezone.utc)
    age_seconds = (current - created_at).total_seconds()
    return age_seconds > expiry_hours * 3600.0


def create_session(db_path: Path) -> Session:
    """Create and persist a new gathering session."""
    session = Session()
    now_iso = session.created_at.isoformat()
    with _write_tx(db_path) as conn:
        conn.execute(
            "INSERT INTO sessions (id, created_at, state, report_json) VALUES (?, ?, ?, ?)",
            (session.session_id, now_iso, session.state, session.report.model_dump_json()),
        )
    return session


def get_session(db_path: Path, session_id: str) -> Session:
    """Load a session and its recorded turns from SQLite."""
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT id, created_at, state, report_json FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if row is None:
            raise SessionNotFoundError(f"Session '{session_id}' not found.")

        turn_rows = conn.execute(
            "SELECT role, text, state, created_at FROM turns WHERE session_id = ? ORDER BY id ASC",
            (session_id,),
        ).fetchall()
    finally:
        conn.close()

    try:
        turns = [
            Turn(
                role=t["role"],
                text=t["text"],
                state=t["state"],
                created_at=_parse_utc_datetime(t["created_at"]),
            )
            for t in turn_rows
        ]
        return Session(
            session_id=row["id"],
            state=row["state"],
            report=DailyReport.model_validate_json(row["report_json"]),
            turns=turns,
            created_at=_parse_utc_datetime(row["created_at"]),
        )
    except Exception as exc:
        raise MalformedRecordError("Stored session data is malformed.") from exc


def save_chat_turn(db_path: Path, session: Session, new_turns: list[Turn]) -> None:
    """Persist updated session state/report and append new user/assistant turns atomically."""
    with _write_tx(db_path) as conn:
        cur = conn.execute(
            "UPDATE sessions SET state = ?, report_json = ? WHERE id = ?",
            (session.state, session.report.model_dump_json(), session.session_id),
        )
        if cur.rowcount == 0:
            raise SessionNotFoundError(f"Session '{session.session_id}' not found.")

        for turn in new_turns:
            conn.execute(
                "INSERT INTO turns (session_id, role, text, state, created_at) VALUES (?, ?, ?, ?, ?)",
                (
                    session.session_id,
                    turn.role,
                    turn.text,
                    turn.state,
                    turn.created_at.isoformat(),
                ),
            )


def _row_to_report_record(row: sqlite3.Row) -> ReportRecord:
    try:
        report = DailyReport.model_validate_json(row["report_json"])
        report_date = (
            datetime.fromisoformat(row["report_date"]).date()
            if "T" in row["report_date"]
            else datetime.strptime(row["report_date"], "%Y-%m-%d").date()
        )
        created_at = _parse_utc_datetime(row["created_at"])
    except Exception as exc:
        raise MalformedRecordError(f"Stored report {row['id']} is malformed.") from exc

    return ReportRecord(
        id=row["id"],
        session_id=row["session_id"],
        report_date=report_date,
        site_name=row["site_name"],
        report=report,
        created_at=created_at,
        verification_note=VERIFICATION_NOTE,
    )


def confirm_and_save_report(
    db_path: Path,
    session_id: str,
    expiry_hours: float = 24.0,
) -> tuple[ReportRecord, bool]:
    """Atomically validate, save report, and mark session saved. Returns (record, already_saved)."""
    with _write_tx(db_path) as conn:
        session_row = conn.execute(
            "SELECT id, created_at, state, report_json FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if session_row is None:
            raise SessionNotFoundError(f"Session '{session_id}' not found.")

        existing_report = conn.execute(
            "SELECT id, session_id, report_date, site_name, report_json, created_at FROM reports WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        if existing_report is not None:
            return _row_to_report_record(existing_report), True

        try:
            created_at = _parse_utc_datetime(session_row["created_at"])
            parsed_report = DailyReport.model_validate_json(session_row["report_json"])
        except Exception as exc:
            raise MalformedRecordError("Stored session data is malformed.") from exc

        if is_session_expired(created_at, expiry_hours):
            raise SessionExpiredError("Session has expired. Please start a new session.")

        session = Session(
            session_id=session_row["id"],
            state=session_row["state"],
            report=parsed_report,
            created_at=created_at,
        )
        validate_can_confirm(session)

        saved_report = build_saved_report(session.report)
        now_iso = datetime.now(timezone.utc).isoformat()

        cursor = conn.execute(
            """
            INSERT INTO reports (session_id, report_date, site_name, report_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                session_id,
                saved_report.report_date.isoformat(),
                saved_report.site_name,
                saved_report.model_dump_json(),
                now_iso,
            ),
        )
        conn.execute(
            "UPDATE sessions SET state = ?, report_json = ? WHERE id = ?",
            ("saved", saved_report.model_dump_json(), session_id),
        )

        record = ReportRecord(
            id=int(cursor.lastrowid),
            session_id=session_id,
            report_date=saved_report.report_date,
            site_name=saved_report.site_name,
            report=saved_report,
            created_at=datetime.fromisoformat(now_iso),
            verification_note=VERIFICATION_NOTE,
        )
        return record, False


def list_reports(db_path: Path) -> list[ReportRecord]:
    """Return all saved reports newest first."""
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT id, session_id, report_date, site_name, report_json, created_at FROM reports ORDER BY id DESC"
        ).fetchall()
    finally:
        conn.close()
    return [_row_to_report_record(row) for row in rows]


def get_report(db_path: Path, report_id: int) -> ReportRecord | None:
    """Return one saved report by ID, or None if not found."""
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT id, session_id, report_date, site_name, report_json, created_at FROM reports WHERE id = ?",
            (report_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return _row_to_report_record(row)
