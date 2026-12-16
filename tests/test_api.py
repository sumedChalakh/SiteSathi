"""API endpoint tests using FastAPI TestClient and isolated tmp_path SQLite DBs."""

from pathlib import Path
import io
import sqlite3

from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.agent import agent_turn
from app.main import create_app
from app.schemas import (
    AgentResponse,
    ExtractedReport,
    ManpowerItem,
    MaterialItem,
    Session,
    VERIFICATION_NOTE,
    WorkItem,
)
from app.state import apply_agent_turn


def _mock_agent_factory(scripted_responses: list[AgentResponse]):
    idx = {"i": 0}

    def _mock_agent_turn(session: Session, user_text: str) -> tuple[Session, AgentResponse]:
        pos = min(idx["i"], len(scripted_responses) - 1)
        idx["i"] += 1
        return apply_agent_turn(session, user_text, scripted_responses[pos])

    return _mock_agent_turn


def _complete_turn_response() -> AgentResponse:
    return AgentResponse(
        reply="Slab casting Block A, 80 bag cement, 4 mason. Kya save karne ke liye confirm karun?",
        state="confirming",
        report=ExtractedReport(
            site_name="Site Alpha",
            work_done=[WorkItem(activity="slab casting", location="Block A")],
            manpower=[ManpowerItem(trade="mason", count=4)],
            manpower_status="reported",
            materials=[MaterialItem(name="cement", quantity=80, unit="bags", movement="consumed")],
            materials_status="reported",
        ),
        missing=[],
    )


def _clarifying_turn_response() -> AgentResponse:
    return AgentResponse(
        reply="Slab casting note kiya. Aaj kitne mistri aur kya material laga?",
        state="clarifying",
        report=ExtractedReport(
            work_done=[WorkItem(activity="slab casting", location="Block A")],
        ),
        missing=["manpower", "materials"],
    )


def _fallback_turn_agent(session: Session, user_text: str) -> tuple[Session, AgentResponse]:
    return agent_turn(
        session,
        user_text,
        llm_call=lambda _p, _u: (_ for _ in ()).throw(TimeoutError("simulated timeout")),
    )


def _count_rows(db_path: Path, table: str) -> int:
    conn = sqlite3.connect(str(db_path))
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


def test_health(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "health.db")
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_session_chat_turns_and_fallback(tmp_path: Path) -> None:
    db_file = tmp_path / "chat.db"
    mock_fn = _mock_agent_factory([_clarifying_turn_response()])
    app = create_app(db_path=db_file, agent_turn_fn=mock_fn)
    client = TestClient(app)

    sess_resp = client.post("/api/session")
    assert sess_resp.status_code == 200
    session_id = sess_resp.json()["session_id"]
    assert sess_resp.json()["state"] == "gathering"

    chat_resp = client.post(
        "/api/chat",
        json={"session_id": session_id, "message": "Block A mein slab casting hua"},
    )
    assert chat_resp.status_code == 200
    body = chat_resp.json()
    assert body["state"] == "clarifying"
    assert body["report"]["work_done"][0]["activity"] == "slab casting"
    assert _count_rows(db_file, "turns") == 2

    # Verify fallback path via a second app bound to the same DB.
    fallback_app = create_app(db_path=db_file, agent_turn_fn=_fallback_turn_agent)
    fallback_client = TestClient(fallback_app)
    fb_resp = fallback_client.post(
        "/api/chat",
        json={"session_id": session_id, "message": "some unclear audio"},
    )
    assert fb_resp.status_code == 200
    assert fb_resp.json()["state"] == "clarifying"
    assert _count_rows(db_file, "turns") == 4


def test_unknown_session_returns_404(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "missing.db")
    client = TestClient(app)

    chat_resp = client.post("/api/chat", json={"session_id": "does-not-exist", "message": "hello"})
    assert chat_resp.status_code == 404

    confirm_resp = client.post("/api/confirm", json={"session_id": "does-not-exist"})
    assert confirm_resp.status_code == 404


def test_t7_confirm_while_gathering_returns_409(tmp_path: Path) -> None:
    db_file = tmp_path / "t7.db"
    app = create_app(db_path=db_file)
    client = TestClient(app)

    session_id = client.post("/api/session").json()["session_id"]
    confirm_resp = client.post("/api/confirm", json={"session_id": session_id})
    assert confirm_resp.status_code == 409
    assert _count_rows(db_file, "reports") == 0


def test_t8_confirm_is_idempotent_and_blocks_later_chat(tmp_path: Path) -> None:
    db_file = tmp_path / "t8.db"
    app = create_app(db_path=db_file, agent_turn_fn=_mock_agent_factory([_complete_turn_response()]))
    client = TestClient(app)

    session_id = client.post("/api/session").json()["session_id"]
    chat_resp = client.post(
        "/api/chat",
        json={"session_id": session_id, "message": "Slab casting Block A, 80 bags cement, 4 masons"},
    )
    assert chat_resp.status_code == 200
    assert chat_resp.json()["state"] == "confirming"

    first_confirm = client.post("/api/confirm", json={"session_id": session_id})
    assert first_confirm.status_code == 200
    first_data = first_confirm.json()
    assert first_data["already_saved"] is False
    assert first_data["state"] == "saved"
    assert first_data["report"]["supervisor_confirmed"] is True
    assert first_data["verification_note"] == VERIFICATION_NOTE

    second_confirm = client.post("/api/confirm", json={"session_id": session_id})
    assert second_confirm.status_code == 200
    second_data = second_confirm.json()
    assert second_data["already_saved"] is True
    assert second_data["report_id"] == first_data["report_id"]
    assert second_data["verification_note"] == VERIFICATION_NOTE
    assert _count_rows(db_file, "reports") == 1

    late_chat = client.post(
        "/api/chat",
        json={"session_id": session_id, "message": "ek aur baat"},
    )
    assert late_chat.status_code == 409


def test_reports_list_detail_pdf_and_restart_persistence(tmp_path: Path) -> None:
    db_file = tmp_path / "persist.db"
    app1 = create_app(db_path=db_file, agent_turn_fn=_mock_agent_factory([_complete_turn_response()]))
    client1 = TestClient(app1)

    session_id = client1.post("/api/session").json()["session_id"]
    client1.post("/api/chat", json={"session_id": session_id, "message": "complete day"})
    report_id = client1.post("/api/confirm", json={"session_id": session_id}).json()["report_id"]

    # Simulate a server restart with a brand-new FastAPI app pointing at the same SQLite DB.
    app2 = create_app(db_path=db_file)
    client2 = TestClient(app2)

    list_resp = client2.get("/api/reports")
    assert list_resp.status_code == 200
    reports = list_resp.json()
    assert len(reports) == 1
    assert reports[0]["id"] == report_id
    assert reports[0]["verification_note"] == VERIFICATION_NOTE
    assert reports[0]["site_name"] == "Site Alpha"

    detail_resp = client2.get(f"/api/reports/{report_id}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["id"] == report_id
    assert detail_resp.json()["verification_note"] == VERIFICATION_NOTE

    missing_detail = client2.get("/api/reports/9999")
    assert missing_detail.status_code == 404

    missing_pdf = client2.get("/api/reports/9999/pdf")
    assert missing_pdf.status_code == 404

    pdf_resp = client2.get(f"/api/reports/{report_id}/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert "attachment;" in pdf_resp.headers["content-disposition"]
    assert pdf_resp.content.startswith(b"%PDF-")

    extracted = "\n".join(
        page.extract_text() or ""
        for page in PdfReader(io.BytesIO(pdf_resp.content)).pages
    )
    assert "Site Alpha" in extracted
    assert VERIFICATION_NOTE in extracted


def test_frontend_static_routes_and_session_read(tmp_path: Path) -> None:
    db_file = tmp_path / "ui.db"
    app = create_app(db_path=db_file, agent_turn_fn=_mock_agent_factory([_clarifying_turn_response()]))
    client = TestClient(app)

    index_resp = client.get("/")
    assert index_resp.status_code == 200
    assert "SiteSaathi" in index_resp.text
    assert "/static/app.js" in index_resp.text

    js_resp = client.get("/static/app.js")
    assert js_resp.status_code == 200
    assert "SpeechRecognition" in js_resp.text

    css_resp = client.get("/static/style.css")
    assert css_resp.status_code == 200
    assert ".btn-ptt" in css_resp.text

    session_id = client.post("/api/session").json()["session_id"]
    client.post("/api/chat", json={"session_id": session_id, "message": "Slab casting Block A"})

    sess_read = client.get(f"/api/session/{session_id}")
    assert sess_read.status_code == 200
    assert len(sess_read.json()["turns"]) == 2
    assert sess_read.json()["state"] == "clarifying"

    missing_sess = client.get("/api/session/does-not-exist")
    assert missing_sess.status_code == 404


def test_supervisor_receives_summary_before_confirm_enabled(tmp_path: Path) -> None:
    db_file = tmp_path / "summary_gate.db"
    # Mock LLM returns optional blocker prose, verifying API returns backend readback before confirm.
    llm_like_response = AgentResponse(
        reply="Kya koi blocker tha?",
        state="clarifying",
        report=ExtractedReport(
            work_done=[WorkItem(activity="slab casting")],
            manpower=[ManpowerItem(trade="mason", count=4), ManpowerItem(trade="helper", count=6)],
            manpower_status="reported",
            materials=[MaterialItem(name="cement", quantity=80, unit="bags", movement="consumed")],
            materials_status="reported",
        ),
        missing=["blockers"],
    )
    app = create_app(db_path=db_file, agent_turn_fn=_mock_agent_factory([llm_like_response]))
    client = TestClient(app)

    sid = client.post("/api/session").json()["session_id"]
    chat_data = client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Slab casting, 80 bags cement, 4 mason, 6 helper"},
    ).json()

    assert chat_data["state"] == "confirming"
    assert chat_data["reply"].startswith("Summary (supervisor-reported):")
    assert "slab casting" in chat_data["reply"]
    assert "80 bags cement" in chat_data["reply"]
    assert "4 mason" in chat_data["reply"]
    assert "blocker" not in chat_data["reply"].lower()
    assert chat_data["report"]["supervisor_confirmed"] is False

    # Confirm succeeds only after supervisor received confirming state + deterministic summary.
    confirm_data = client.post("/api/confirm", json={"session_id": sid}).json()
    assert confirm_data["state"] == "saved"
    assert confirm_data["report"]["supervisor_confirmed"] is True

    # Verify frontend script gates Confirm & Correct solely on state === "confirming" after rendering reply/report.
    js_text = client.get("/static/app.js").text
    assert 'const isConfirming = appState.state === "confirming";' in js_text
    assert "els.confirmActions.hidden = !isConfirming;" in js_text


def test_reports_pages_newest_first_and_no_raw_html_injection(tmp_path: Path) -> None:
    db_file = tmp_path / "reports_ui.db"
    app = create_app(
        db_path=db_file,
        agent_turn_fn=_mock_agent_factory([_complete_turn_response(), _complete_turn_response()]),
    )
    client = TestClient(app)

    # Create and confirm two reports to verify newest-first sorting.
    ids = []
    for _ in range(2):
        sid = client.post("/api/session").json()["session_id"]
        client.post("/api/chat", json={"session_id": sid, "message": "Slab casting Block A, 80 bags cement, 4 masons"})
        ids.append(client.post("/api/confirm", json={"session_id": sid}).json()["report_id"])

    listed = client.get("/api/reports").json()
    assert [r["id"] for r in listed] == [ids[1], ids[0]]

    list_page = client.get("/reports")
    assert list_page.status_code == 200
    assert "SiteSaathi Reports" in list_page.text
    assert "/static/reports.js" in list_page.text

    detail_page = client.get(f"/reports/{ids[0]}")
    assert detail_page.status_code == 200
    assert "/static/reports.js" in detail_page.text

    reports_js = client.get("/static/reports.js").text
    assert "innerHTML" not in reports_js
    assert "Copy as WhatsApp text" in reports_js
    assert "Download PDF" in reports_js


def test_max_20_turns_cap_and_duplicate_client_turn_protection(tmp_path: Path) -> None:
    db_file = tmp_path / "hardening_turns.db"
    calls = {"count": 0}

    def counting_agent(session: Session, user_text: str) -> tuple[Session, AgentResponse]:
        calls["count"] += 1
        return apply_agent_turn(session, user_text, _clarifying_turn_response())

    app = create_app(db_path=db_file, agent_turn_fn=counting_agent)
    client = TestClient(app)
    sid = client.post("/api/session").json()["session_id"]

    # Duplicate client_turn_id must execute the agent only once and insert only 2 turn rows.
    r1 = client.post("/api/chat", json={"session_id": sid, "message": "Slab casting", "client_turn_id": "dup-1"})
    r2 = client.post("/api/chat", json={"session_id": sid, "message": "Slab casting", "client_turn_id": "dup-1"})
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json() == r2.json()
    assert calls["count"] == 1
    assert _count_rows(db_file, "turns") == 2

    # Send 19 more distinct turns to reach the 20-turn cap.
    for i in range(2, 21):
        resp = client.post("/api/chat", json={"session_id": sid, "message": f"turn {i}", "client_turn_id": f"dup-{i}"})
        assert resp.status_code == 200

    # Turn 21 must be rejected with 409.
    capped = client.post("/api/chat", json={"session_id": sid, "message": "turn 21", "client_turn_id": "dup-21"})
    assert capped.status_code == 409
    assert "Maximum 20 conversation turns" in capped.json()["detail"]


def test_session_expiry_returns_410_while_saved_reports_stay_accessible(tmp_path: Path) -> None:
    db_file = tmp_path / "expiry.db"
    app = create_app(db_path=db_file, agent_turn_fn=_mock_agent_factory([_complete_turn_response()]))
    client = TestClient(app)

    sid_expired = client.post("/api/session").json()["session_id"]
    # Backdate session creation by 48 hours (> 24h default expiry).
    conn = sqlite3.connect(str(db_file))
    conn.execute("UPDATE sessions SET created_at = '2020-01-01T00:00:00+00:00' WHERE id = ?", (sid_expired,))
    conn.commit()
    conn.close()

    expired_chat = client.post("/api/chat", json={"session_id": sid_expired, "message": "hello"})
    assert expired_chat.status_code == 410
    expired_confirm = client.post("/api/confirm", json={"session_id": sid_expired})
    assert expired_confirm.status_code == 410

    # Saved report remains readable and idempotent even after session timestamp ages out.
    sid_saved = client.post("/api/session").json()["session_id"]
    client.post("/api/chat", json={"session_id": sid_saved, "message": "complete"})
    rid = client.post("/api/confirm", json={"session_id": sid_saved}).json()["report_id"]

    conn = sqlite3.connect(str(db_file))
    conn.execute("UPDATE sessions SET created_at = '2020-01-01T00:00:00+00:00' WHERE id = ?", (sid_saved,))
    conn.commit()
    conn.close()

    assert client.post("/api/confirm", json={"session_id": sid_saved}).status_code == 200
    assert client.get(f"/api/reports/{rid}").status_code == 200


def test_malformed_report_and_pdf_error_return_clean_500_json(monkeypatch, tmp_path: Path) -> None:
    db_file = tmp_path / "malformed.db"
    app = create_app(db_path=db_file, agent_turn_fn=_mock_agent_factory([_complete_turn_response()]))
    client = TestClient(app)

    sid = client.post("/api/session").json()["session_id"]
    client.post("/api/chat", json={"session_id": sid, "message": "complete"})
    rid = client.post("/api/confirm", json={"session_id": sid}).json()["report_id"]

    # Simulate PDF builder failure cleanly without leaking tracebacks.
    import app.main as main_mod
    from app.pdf import PDFGenerationError

    monkeypatch.setattr(
        main_mod,
        "render_report_pdf",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(PDFGenerationError("Failed to generate PDF for this report.")),
    )
    pdf_err = client.get(f"/api/reports/{rid}/pdf")
    assert pdf_err.status_code == 500
    assert pdf_err.json() == {"detail": "Failed to generate PDF for this report."}

    # Corrupt stored report JSON and verify clean 500 JSON error.
    conn = sqlite3.connect(str(db_file))
    conn.execute("UPDATE reports SET report_json = '{bad json' WHERE id = ?", (rid,))
    conn.commit()
    conn.close()

    bad_read = client.get(f"/api/reports/{rid}")
    assert bad_read.status_code == 500
    assert "malformed" in bad_read.json()["detail"].lower()
