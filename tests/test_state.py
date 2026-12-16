"""Unit tests for state machine, null-preserving merge, and confirm_session (T7, T8)."""

from datetime import date

import pytest

from app.schemas import (
    AgentResponse,
    DailyReport,
    ExtractedReport,
    ManpowerItem,
    MaterialItem,
    Session,
    WorkItem,
)
from app.state import (
    ConfirmConflictError,
    apply_agent_turn,
    confirm_session,
    is_report_complete,
    merge_report,
)


def test_null_never_overwrites_known_values() -> None:
    existing = DailyReport(
        report_date=date(2026, 12, 17),
        site_name="Plot 4",
        work_done=[WorkItem(activity="slab casting", location="Block A", quantity=12.0, unit="cum")],
        manpower=[ManpowerItem(trade="mason", count=4)],
        manpower_status="reported",
        materials=[MaterialItem(name="cement", quantity=80.0, unit="bags", movement="consumed")],
        materials_status="reported",
    )
    incoming = ExtractedReport(
        report_date=None,
        site_name=None,
        work_done=[WorkItem(activity="slab casting", location=None, quantity=None, unit=None)],
        manpower=[ManpowerItem(trade="mason", count=None)],
        manpower_status="not_asked",
        materials=[MaterialItem(name="cement", quantity=None, unit=None, movement=None)],
        materials_status="not_asked",
    )

    merged = merge_report(existing, incoming, is_correction=False)

    assert merged.site_name == "Plot 4"
    assert merged.work_done[0].location == "Block A"
    assert merged.work_done[0].quantity == 12.0
    assert merged.manpower[0].count == 4
    assert merged.manpower_status == "reported"
    assert merged.materials[0].quantity == 80.0
    assert merged.materials[0].unit == "bags"
    assert merged.materials[0].movement == "consumed"
    assert merged.materials_status == "reported"


def test_non_correction_does_not_overwrite_known_value() -> None:
    existing = DailyReport(
        materials=[MaterialItem(name="cement", quantity=80.0, unit="bags", movement="consumed")],
        materials_status="reported",
    )
    incoming = ExtractedReport(
        materials=[MaterialItem(name="cement", quantity=50.0, unit="bags", movement="consumed")],
        materials_status="reported",
    )

    merged = merge_report(existing, incoming, is_correction=False)
    assert merged.materials[0].quantity == 80.0


def test_explicit_correction_updates_only_corrected_value() -> None:
    existing = DailyReport(
        work_done=[WorkItem(activity="slab casting", location="Block A")],
        manpower=[ManpowerItem(trade="mason", count=4)],
        manpower_status="reported",
        materials=[MaterialItem(name="cement", quantity=80.0, unit="bags", movement="consumed")],
        materials_status="reported",
    )
    incoming = ExtractedReport(
        materials=[MaterialItem(name="cement", quantity=60.0, unit="bags", movement=None)],
        materials_status="reported",
    )

    merged = merge_report(existing, incoming, is_correction=True)
    assert merged.materials[0].quantity == 60.0
    assert merged.materials[0].movement == "consumed"
    assert merged.manpower[0].count == 4
    assert merged.work_done[0].location == "Block A"


def test_ambiguous_correction_triggers_clarifying_and_preserves_value() -> None:
    session = Session(
        state="confirming",
        report=DailyReport(
            work_done=[WorkItem(activity="slab casting", location="Block A")],
            manpower=[ManpowerItem(trade="mason", count=4)],
            manpower_status="reported",
            materials=[MaterialItem(name="cement", quantity=80.0, unit="bags", movement="consumed")],
            materials_status="reported",
        ),
    )
    response = AgentResponse(
        reply="Kitne bags cement laga tha? Exact number bataiye.",
        state="clarifying",
        report=ExtractedReport(
            materials=[MaterialItem(name="cement", quantity=None, unit="bags")],
            materials_status="reported",
        ),
        missing=["materials.cement.quantity"],
        is_correction=True,
        clarification_needed=True,
    )

    session, updated = apply_agent_turn(session, "Nahi, cement kam tha", response)
    assert session.state == "clarifying"
    assert updated.state == "clarifying"
    assert session.report.materials[0].quantity == 80.0


def test_required_fields_with_explicit_none_and_not_available() -> None:
    report = DailyReport(
        work_done=[WorkItem(activity="plastering", location="1st floor")],
        manpower_status="not_available",
        materials_status="none",
    )
    assert is_report_complete(report) is True


def test_t7_confirm_rejected_when_not_confirming() -> None:
    session = Session(state="gathering")
    with pytest.raises(ConfirmConflictError):
        confirm_session(session)
    assert session.state == "gathering"
    assert session.report.supervisor_confirmed is False


def test_t8_confirm_is_idempotent_in_confirming_state() -> None:
    session = Session(
        state="confirming",
        report=DailyReport(
            work_done=[WorkItem(activity="slab casting", location="Block A")],
            manpower=[ManpowerItem(trade="mason", count=4)],
            manpower_status="reported",
            materials=[MaterialItem(name="cement", quantity=80.0, unit="bags")],
            materials_status="reported",
        ),
    )

    session, already_saved_1 = confirm_session(session)
    assert already_saved_1 is False
    assert session.state == "saved"
    assert session.report.supervisor_confirmed is True

    session, already_saved_2 = confirm_session(session)
    assert already_saved_2 is True
    assert session.state == "saved"
    assert session.report.supervisor_confirmed is True


def test_f9_one_question_suppression_and_deterministic_readback() -> None:
    session = Session()

    # Turn 1: LLM tries asking two topics at once ("manpower aur materials").
    resp1 = AgentResponse(
        reply="Slab casting ke liye kitne manpower aur kaunse materials use hue?",
        state="clarifying",
        report=ExtractedReport(work_done=[WorkItem(activity="slab casting")]),
        missing=["manpower", "materials"],
    )
    session, out1 = apply_agent_turn(session, "Aaj slab casting hui.", resp1)
    assert out1.state == "clarifying"
    assert out1.reply.count("?") == 1
    assert "materials" not in out1.reply.lower()

    # Turn 2: LLM acknowledges materials + asks one manpower question -> preserved.
    resp2 = AgentResponse(
        reply="Theek hai, 80 bags cement note kiya. Aaj site par kitne log kaam kar rahe the?",
        state="clarifying",
        report=ExtractedReport(
            materials=[MaterialItem(name="cement", quantity=80, unit="bags", movement="consumed")],
            materials_status="reported",
        ),
        missing=["manpower"],
    )
    session, out2 = apply_agent_turn(session, "80 bags cement use hua.", resp2)
    assert out2.state == "clarifying"
    assert "80 bags cement note kiya" in out2.reply
    assert session.report.work_done[0].activity == "slab casting"

    # Turn 3: All required fields complete; LLM asks optional blocker question -> suppressed and replaced by deterministic readback.
    resp3 = AgentResponse(
        reply="Kya koi kaam mein rukawat (blocker) aayi?",
        state="clarifying",
        report=ExtractedReport(
            manpower=[ManpowerItem(trade="mason", count=4), ManpowerItem(trade="helper", count=6)],
            manpower_status="reported",
        ),
        missing=["blockers"],
    )
    session, out3 = apply_agent_turn(session, "4 mason aur 6 helpers the.", resp3)
    assert session.state == "confirming"
    assert out3.state == "confirming"
    assert out3.missing == []
    assert "blocker" not in out3.reply.lower()
    assert out3.reply.startswith("Summary (supervisor-reported):")
    assert "slab casting" in out3.reply
    assert "4 mason" in out3.reply
    assert "6 helper" in out3.reply
    assert "80 bags cement" in out3.reply

    # Turn 4: Correction updates cement and updates deterministic summary while preserving other fields.
    resp4 = AgentResponse(
        reply="Updated",
        state="confirming",
        report=ExtractedReport(
            materials=[MaterialItem(name="cement", quantity=60, unit="bags", movement=None)],
            materials_status="reported",
        ),
        missing=[],
        is_correction=True,
    )
    session, out4 = apply_agent_turn(session, "Nahi, 60 bag cement tha.", resp4)
    assert session.state == "confirming"
    assert "60 bags cement" in out4.reply
    assert "80 bags cement" not in out4.reply
    assert session.report.materials[0].movement == "consumed"
    assert session.report.work_done[0].activity == "slab casting"
    assert session.report.manpower[0].count == 4
