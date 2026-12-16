"""Optional, idempotent demo report seeder for ephemeral cloud cold starts."""

from datetime import date, datetime, timezone
from pathlib import Path

from app.config import get_settings
from app.db import _write_tx, init_db
from app.schemas import DailyReport, ManpowerItem, MaterialItem, WorkItem

DEMO_SESSION_ID = "demo-seed-session"


def build_demo_report() -> DailyReport:
    """Return an explicitly labeled illustrative DEMO report (never real site data)."""
    return DailyReport(
        report_date=date.today(),
        site_name="[DEMO - Illustrative Sample] Plot 7 Residential Tower",
        work_done=[
            WorkItem(
                activity="[DEMO] Slab casting & curing",
                location="Block A (Sample)",
                quantity=12.0,
                unit="cum",
            ),
        ],
        manpower=[
            ManpowerItem(trade="mason", count=4),
            ManpowerItem(trade="helper", count=6),
        ],
        manpower_status="reported",
        materials=[
            MaterialItem(name="cement", quantity=80.0, unit="bags", movement="consumed"),
        ],
        materials_status="reported",
        blockers=["[DEMO] Illustrative sample seeded on cold start; not real site data."],
        supervisor_confirmed=True,
    )


def seed_demo_report(db_path: Path) -> bool:
    """Insert one clearly labeled DEMO report if reports table is empty. Returns True if seeded."""
    init_db(db_path)
    demo_report = build_demo_report()
    now_iso = datetime.now(timezone.utc).isoformat()
    report_json = demo_report.model_dump_json()

    with _write_tx(db_path) as conn:
        existing_count = conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
        if existing_count > 0:
            return False

        conn.execute(
            "INSERT OR IGNORE INTO sessions (id, created_at, state, report_json) VALUES (?, ?, ?, ?)",
            (DEMO_SESSION_ID, now_iso, "saved", report_json),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO reports (session_id, report_date, site_name, report_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                DEMO_SESSION_ID,
                demo_report.report_date.isoformat(),
                demo_report.site_name,
                report_json,
                now_iso,
            ),
        )
    return True


if __name__ == "__main__":
    settings = get_settings()
    seeded = seed_demo_report(settings.db_path)
    print("Demo report seeded." if seeded else "Reports table already non-empty; skipped demo seed.")
