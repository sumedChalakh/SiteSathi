"""Conversation state machine, null-preserving report merge, and confirm guard."""

from app.schemas import (
    AgentResponse,
    ConversationState,
    DailyReport,
    ExtractedReport,
    FieldStatus,
    ManpowerItem,
    MaterialItem,
    Session,
    Turn,
    WorkItem,
)


class ConfirmConflictError(Exception):
    """Raised when confirmation is attempted before the report is ready."""


def _norm_key(text: str) -> str:
    return " ".join(text.strip().lower().split())


def _norm_singular(text: str) -> str:
    key = _norm_key(text)
    if len(key) > 3 and key.endswith("s") and not key.endswith("ss"):
        return key[:-1]
    return key


def _pick_value(existing_val, incoming_val, is_correction: bool):
    """Preserve non-null existing values unless this turn is an explicit correction."""
    if incoming_val is None:
        return existing_val
    if existing_val is None:
        return incoming_val
    if is_correction:
        return incoming_val
    return existing_val


def _merge_work_items(
    existing: list[WorkItem],
    incoming: list[WorkItem],
    is_correction: bool,
) -> list[WorkItem]:
    if not incoming:
        return [item.model_copy() for item in existing]

    merged = [item.model_copy() for item in existing]
    index_by_activity = {_norm_key(item.activity): idx for idx, item in enumerate(merged)}

    for item in incoming:
        key = _norm_key(item.activity)
        if not key:
            continue
        if key in index_by_activity:
            idx = index_by_activity[key]
            cur = merged[idx]
            merged[idx] = WorkItem(
                activity=cur.activity,
                location=_pick_value(cur.location, item.location, is_correction),
                quantity=_pick_value(cur.quantity, item.quantity, is_correction),
                unit=_pick_value(cur.unit, item.unit, is_correction),
            )
        else:
            index_by_activity[key] = len(merged)
            merged.append(item.model_copy())
    return merged


def _merge_manpower_items(
    existing: list[ManpowerItem],
    incoming: list[ManpowerItem],
    is_correction: bool,
) -> list[ManpowerItem]:
    if not incoming:
        return [item.model_copy() for item in existing]

    merged = [item.model_copy() for item in existing]
    index_by_trade = {_norm_singular(item.trade): idx for idx, item in enumerate(merged)}

    for item in incoming:
        key = _norm_singular(item.trade)
        if not key:
            continue
        if key in index_by_trade:
            idx = index_by_trade[key]
            cur = merged[idx]
            merged[idx] = ManpowerItem(
                trade=cur.trade,
                count=_pick_value(cur.count, item.count, is_correction),
            )
        else:
            index_by_trade[key] = len(merged)
            merged.append(item.model_copy())
    return merged


def _merge_material_items(
    existing: list[MaterialItem],
    incoming: list[MaterialItem],
    is_correction: bool,
) -> list[MaterialItem]:
    if not incoming:
        return [item.model_copy() for item in existing]

    merged = [item.model_copy() for item in existing]
    index_by_name = {_norm_singular(item.name): idx for idx, item in enumerate(merged)}

    for item in incoming:
        key = _norm_singular(item.name)
        if not key:
            continue
        if key in index_by_name:
            idx = index_by_name[key]
            cur = merged[idx]
            merged[idx] = MaterialItem(
                name=cur.name,
                quantity=_pick_value(cur.quantity, item.quantity, is_correction),
                unit=_pick_value(cur.unit, item.unit, is_correction),
                movement=_pick_value(cur.movement, item.movement, is_correction),
            )
        else:
            index_by_name[key] = len(merged)
            merged.append(item.model_copy())
    return merged


def _merge_status(
    existing_status: FieldStatus,
    incoming_status: FieldStatus,
    merged_items_count: int,
    incoming_items_count: int,
    is_correction: bool,
) -> FieldStatus:
    """Resolve FieldStatus without letting a turn silently erase reported items."""
    if is_correction and incoming_status in ("none", "not_available") and incoming_items_count == 0:
        return incoming_status
    if merged_items_count > 0:
        return "reported"
    if existing_status == "reported":
        return "reported"
    if incoming_status != "not_asked":
        return incoming_status
    return existing_status


def _merge_blockers(existing: list[str], incoming: list[str]) -> list[str]:
    merged = list(existing)
    seen = {_norm_key(b) for b in existing}
    for blocker in incoming:
        cleaned = blocker.strip()
        key = _norm_key(cleaned)
        if key and key not in seen:
            seen.add(key)
            merged.append(cleaned)
    return merged


def merge_report(
    existing: DailyReport,
    incoming: ExtractedReport,
    is_correction: bool = False,
) -> DailyReport:
    """Merge extracted turn data into the canonical report without null overwrites."""
    merged_work = _merge_work_items(existing.work_done, incoming.work_done, is_correction)

    if is_correction and incoming.manpower_status in ("none", "not_available") and not incoming.manpower:
        merged_manpower: list[ManpowerItem] = []
    else:
        merged_manpower = _merge_manpower_items(existing.manpower, incoming.manpower, is_correction)

    manpower_status = _merge_status(
        existing.manpower_status,
        incoming.manpower_status,
        len(merged_manpower),
        len(incoming.manpower),
        is_correction,
    )

    if is_correction and incoming.materials_status in ("none", "not_available") and not incoming.materials:
        merged_materials: list[MaterialItem] = []
    else:
        merged_materials = _merge_material_items(existing.materials, incoming.materials, is_correction)

    materials_status = _merge_status(
        existing.materials_status,
        incoming.materials_status,
        len(merged_materials),
        len(incoming.materials),
        is_correction,
    )

    incoming_site = incoming.site_name.strip() if incoming.site_name else None
    merged_site = _pick_value(existing.site_name, incoming_site or None, is_correction)

    merged_date = existing.report_date
    if incoming.report_date is not None and is_correction:
        merged_date = incoming.report_date

    return DailyReport(
        report_date=merged_date,
        site_name=merged_site,
        work_done=merged_work,
        manpower=merged_manpower,
        manpower_status=manpower_status,
        materials=merged_materials,
        materials_status=materials_status,
        blockers=_merge_blockers(existing.blockers, incoming.blockers),
        # Never trust LLM output to confirm or save a report.
        supervisor_confirmed=existing.supervisor_confirmed,
    )


def missing_required_fields(report: DailyReport) -> list[str]:
    """Return required field groups that are still unresolved."""
    missing: list[str] = []
    if not report.work_done:
        missing.append("work_done")
    if not (
        (report.manpower_status == "reported" and len(report.manpower) > 0)
        or report.manpower_status in ("none", "not_available")
    ):
        missing.append("manpower")
    if not (
        (report.materials_status == "reported" and len(report.materials) > 0)
        or report.materials_status in ("none", "not_available")
    ):
        missing.append("materials")
    return missing


def is_report_complete(report: DailyReport) -> bool:
    """Return True when all required DPR sections are resolved."""
    return len(missing_required_fields(report)) == 0


def compute_next_state(
    current_state: ConversationState,
    merged_report: DailyReport,
    response: AgentResponse,
) -> ConversationState:
    """Enforce valid backend state transitions; never allows agent to reach 'saved'."""
    if current_state == "saved":
        return "saved"

    if response.is_unintelligible:
        return current_state

    if response.clarification_needed:
        return "clarifying"

    if is_report_complete(merged_report):
        return "confirming"

    has_any_data = (
        bool(merged_report.work_done)
        or bool(merged_report.manpower)
        or bool(merged_report.materials)
        or merged_report.manpower_status != "not_asked"
        or merged_report.materials_status != "not_asked"
    )
    if has_any_data or response.state == "clarifying" or response.missing:
        return "clarifying"

    return "gathering"


def apply_agent_turn(
    session: Session,
    user_text: str,
    response: AgentResponse,
) -> tuple[Session, AgentResponse]:
    """Apply a validated AgentResponse to a session and record both turns."""
    if session.state == "saved":
        return session, response

    merged_report = merge_report(
        session.report,
        response.report,
        is_correction=response.is_correction,
    )
    next_state = compute_next_state(session.state, merged_report, response)

    if next_state == "confirming":
        effective_missing: list[str] = []
    else:
        combined = list(dict.fromkeys(missing_required_fields(merged_report) + list(response.missing)))
        effective_missing = combined

    updated_response = AgentResponse(
        reply=response.reply,
        state=next_state if next_state != "saved" else "confirming",
        report=ExtractedReport(
            report_date=merged_report.report_date,
            site_name=merged_report.site_name,
            work_done=merged_report.work_done,
            manpower=merged_report.manpower,
            manpower_status=merged_report.manpower_status,
            materials=merged_report.materials,
            materials_status=merged_report.materials_status,
            blockers=merged_report.blockers,
        ),
        missing=effective_missing,
        is_correction=response.is_correction,
        clarification_needed=response.clarification_needed,
        is_unintelligible=response.is_unintelligible,
    )

    session.report = merged_report
    session.state = next_state
    session.turns.append(Turn(role="user", text=user_text, state=next_state))
    session.turns.append(Turn(role="assistant", text=updated_response.reply, state=next_state))
    return session, updated_response


def validate_can_confirm(session: Session) -> None:
    """Validate that a session is in 'confirming' state with all required fields."""
    if session.state != "confirming" or not is_report_complete(session.report):
        raise ConfirmConflictError(
            f"Cannot confirm report in state '{session.state}' with missing fields: "
            f"{missing_required_fields(session.report)}"
        )


def build_saved_report(report: DailyReport) -> DailyReport:
    """Return a copy of the report marked as supervisor-confirmed."""
    return report.model_copy(update={"supervisor_confirmed": True})


def confirm_session(session: Session) -> tuple[Session, bool]:
    """In-memory confirmation helper for Stage 1/CLI. Returns (session, already_saved)."""
    if session.state == "saved" and session.report.supervisor_confirmed:
        return session, True

    validate_can_confirm(session)
    session.report = build_saved_report(session.report)
    session.state = "saved"
    return session, False
