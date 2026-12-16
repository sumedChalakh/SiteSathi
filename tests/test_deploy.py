"""Tests for Stage 7 demo seeding, dual-font PDF lookup, and smoke_test.py logic."""

from pathlib import Path

from fastapi.testclient import TestClient
import httpx

from app.db import list_reports
from app.main import create_app
from app.schemas import (
    AgentResponse,
    ExtractedReport,
    ManpowerItem,
    MaterialItem,
    Session,
    WorkItem,
)
from app.seed import seed_demo_report
from app.state import apply_agent_turn
from smoke_test import FALLBACK_MARKER, run_smoke_test


def test_seed_demo_report_is_idempotent_and_clearly_labeled(tmp_path: Path) -> None:
    db_file = tmp_path / "seed.db"

    assert seed_demo_report(db_file) is True
    assert seed_demo_report(db_file) is False

    reports = list_reports(db_file)
    assert len(reports) == 1
    assert "DEMO" in (reports[0].site_name or "")
    assert "DEMO" in reports[0].report.work_done[0].activity
    assert "DEMO" in reports[0].report.blockers[0]


def test_lifespan_seeds_demo_only_when_enabled(monkeypatch, tmp_path: Path) -> None:
    db_file = tmp_path / "lifespan_seed.db"
    monkeypatch.setenv("SEED_DEMO_ON_EMPTY", "true")
    app = create_app(db_path=db_file)
    with TestClient(app) as client:
        reports = client.get("/api/reports").json()
        assert len(reports) == 1
        assert "DEMO" in reports[0]["site_name"]


def test_smoke_test_passes_with_real_extraction_and_rejects_fallback(tmp_path: Path) -> None:
    # 1) Extraction succeeds -> smoke test passes
    def ok_agent(session: Session, user_text: str) -> tuple[Session, AgentResponse]:
        return apply_agent_turn(
            session,
            user_text,
            AgentResponse(
                reply="Summary ready.",
                state="confirming",
                report=ExtractedReport(
                    work_done=[WorkItem(activity="slab casting", location="Block A")],
                    manpower=[ManpowerItem(trade="mason", count=4)],
                    manpower_status="reported",
                    materials=[MaterialItem(name="cement", quantity=80, unit="bags", movement="consumed")],
                    materials_status="reported",
                ),
            ),
        )

    app_ok = create_app(db_path=tmp_path / "smoke_ok.db", agent_turn_fn=ok_agent)
    with TestClient(app_ok) as tc_ok:
        def ok_handler(req: httpx.Request) -> httpx.Response:
            r = tc_ok.request(req.method, req.url.path, content=req.content, headers=dict(req.headers))
            return httpx.Response(r.status_code, content=r.content, headers={"content-type": "application/json"})

        assert run_smoke_test("http://testserver", transport=httpx.MockTransport(ok_handler)) is True

    # 2) Gemini falls back -> smoke test MUST FAIL
    def fallback_agent(session: Session, user_text: str) -> tuple[Session, AgentResponse]:
        return apply_agent_turn(
            session,
            user_text,
            AgentResponse(
                reply=f"{FALLBACK_MARKER}. Kya aap dobara bol sakte hain?",
                state="gathering",
                report=ExtractedReport(),
                is_unintelligible=True,
            ),
        )

    app_fb = create_app(db_path=tmp_path / "smoke_fb.db", agent_turn_fn=fallback_agent)
    with TestClient(app_fb) as tc_fb:
        def fb_handler(req: httpx.Request) -> httpx.Response:
            r = tc_fb.request(req.method, req.url.path, content=req.content, headers=dict(req.headers))
            return httpx.Response(r.status_code, content=r.content, headers={"content-type": "application/json"})

        assert run_smoke_test("http://testserver", transport=httpx.MockTransport(fb_handler)) is False
