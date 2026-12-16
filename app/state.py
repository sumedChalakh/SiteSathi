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


def _fmt_qty(value: float | None) -> str:
    if value is None:
        return "not stated"
    if float(value).is_integer():
        return str(int(value))
    return str(value)


def build_confirmation_readback(report: DailyReport) -> str:
    """Generate a deterministic confirmation summary strictly from validated report data."""
    parts: list[str] = []

    if report.site_name:
        parts.append(f"Site: {report.site_name}")

    work_items = []
    for w in report.work_done:
        details = []
        if w.location:
            details.append(w.location)
        if w.quantity is not None:
            qty_str = _fmt_qty(w.quantity)
            details.append(f"{qty_str} {w.unit}" if w.unit else qty_str)
        work_items.append(f"{w.activity} ({', '.join(details)})" if details else w.activity)
    parts.append(f"Work: {', '.join(work_items)}")

    if report.manpower_status == "none":
        parts.append("Manpower: none reported")
    elif report.manpower_status == "not_available":
        parts.append("Manpower: not stated")
    else:
        mp_items = [
            f"{m.count} {m.trade}" if m.count is not None else f"{m.trade} (count not stated)"
            for m in report.manpower
        ]
        parts.append(f"Manpower: {', '.join(mp_items)}")

    if report.materials_status == "none":
        parts.append("Materials: none reported")
    elif report.materials_status == "not_available":
        parts.append("Materials: not stated")
    else:
        mat_items = []
        for mat in report.materials:
            if mat.quantity is not None:
                qty_part = f"{_fmt_qty(mat.quantity)} {mat.unit}" if mat.unit else _fmt_qty(mat.quantity)
                mat_items.append(f"{qty_part} {mat.name}")
            else:
                mat_items.append(f"{mat.name} (quantity not stated)")
        parts.append(f"Materials: {', '.join(mat_items)}")

    if report.blockers:
        parts.append(f"Blockers: {', '.join(report.blockers)}")

    summary = "; ".join(parts)
    return (
        f"Summary (supervisor-reported): {summary}. "
        "Please tap Confirm & Save if this is right, or tell me what to correct."
    )


def enforce_single_question(
    reply: str,
    missing_required: list[str],
    clarification_needed: bool,
) -> str:
    """Ensure clarifying replies ask only one question at a time."""
    if not missing_required:
        return reply

    question_count = reply.count("?")
    # Inspect only the question clause(s) so an acknowledgement ("cement note kiya.")
    # before a single question ("kitne mistri the?") does not trigger a false multi-topic hit.
    if "?" in reply:
        question_part = reply.rsplit(".", 1)[-1].lower()
    else:
        question_part = reply.lower()

    mentions_work = any(k in question_part for k in ("kaam", "work", "activity"))
    mentions_manpower = any(
        k in question_part for k in ("manpower", "mason", "mistri", "helper", "worker", "log", "labour")
    )
    mentions_materials = any(
        k in question_part for k in ("material", "cement", "steel", "sand", "brick", "samaan")
    )

    missing_topic_hits = sum(
        [
            "work_done" in missing_required and mentions_work,
            "manpower" in missing_required and mentions_manpower,
            "materials" in missing_required and mentions_materials,
        ]
    )

    if not clarification_needed and (missing_topic_hits > 1 or question_count > 1):
        first_missing = missing_required[0]
        if first_missing == "work_done":
            return "Aaj site par kya kaam hua?"
        if first_missing == "manpower":
            return "Aaj site par kitne mistri aur helper kaam kar rahe the?"
        if first_missing == "materials":
            return "Aaj kaunse materials aur kitni quantity use hue?"

    if question_count > 1:
        first_q = reply.split("?", 1)[0].strip()
        if first_q:
            return f"{first_q}?"

    return reply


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

    required_missing = missing_required_fields(merged_report)
    if next_state == "confirming":
        effective_missing: list[str] = []
        reply_text = (
            response.reply
            if response.is_unintelligible
            else build_confirmation_readback(merged_report)
        )
    else:
        effective_missing = list(dict.fromkeys(required_missing + list(response.missing)))
        reply_text = (
            response.reply
            if response.is_unintelligible
            else enforce_single_question(
                response.reply,
                required_missing,
                response.clarification_needed,
            )
        )

    updated_response = AgentResponse(
        reply=reply_text,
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
