"""Unit tests for Stage 5 ReportLab PDF generation, Unicode/Devanagari, pagination, and WhatsApp text."""

from datetime import date, datetime, timezone
import io

from pypdf import PdfReader

from app.pdf import format_whatsapp_text, render_report_pdf
from app.schemas import (
    DailyReport,
    ManpowerItem,
    MaterialItem,
    ReportRecord,
    VERIFICATION_NOTE,
    WorkItem,
)


def _sample_record(
    *,
    report_id: int = 1,
    site_name: str | None = "Plot 4",
    work_done: list[WorkItem] | None = None,
    manpower: list[ManpowerItem] | None = None,
    manpower_status: str = "reported",
    materials: list[MaterialItem] | None = None,
    materials_status: str = "reported",
    blockers: list[str] | None = None,
) -> ReportRecord:
    report = DailyReport(
        report_date=date(2026, 12, 17),
        site_name=site_name,
        work_done=work_done
        if work_done is not None
        else [WorkItem(activity="slab casting", location="Block A", quantity=None, unit=None)],
        manpower=manpower if manpower is not None else [ManpowerItem(trade="mason", count=4)],
        manpower_status=manpower_status,
        materials=materials
        if materials is not None
        else [MaterialItem(name="cement", quantity=80.0, unit="bags", movement="consumed")],
        materials_status=materials_status,
        blockers=blockers if blockers is not None else [],
        supervisor_confirmed=True,
    )
    return ReportRecord(
        id=report_id,
        session_id="sess-123",
        report_date=report.report_date,
        site_name=report.site_name,
        report=report,
        created_at=datetime(2026, 12, 17, 10, 30, tzinfo=timezone.utc),
        verification_note=VERIFICATION_NOTE,
    )


def test_whatsapp_text_nulls_explicit_none_numbers_and_footer() -> None:
    record = _sample_record(
        site_name=None,
        work_done=[WorkItem(activity="slab casting", location=None, quantity=None, unit=None)],
        manpower=[],
        manpower_status="none",
        materials=[
            MaterialItem(name="cement", quantity=80.0, unit="bags", movement="consumed"),
            MaterialItem(name="sand", quantity=0.0, unit="brass", movement=None),
        ],
        materials_status="reported",
        blockers=[],
    )

    text = format_whatsapp_text(record)
    assert "Site: Not stated" in text
    assert "Location: Not stated, Quantity: Not stated" in text
    assert "Manpower:\n- None reported" in text
    assert "cement: 80 bags (consumed)" in text
    assert "sand: 0 brass (Not stated)" in text
    # Empty blockers array must NOT silently become "None reported".
    assert "Blockers:\n- Not stated" in text
    assert VERIFICATION_NOTE in text
    assert "<" not in text
    assert "|---" not in text


def test_pdf_generation_content_and_unicode_devanagari() -> None:
    record = _sample_record(
        site_name="साइट A",
        work_done=[WorkItem(activity="आज ब्लॉक A में slab casting हुआ", location="Block A")],
        materials=[MaterialItem(name="सीमेंट", quantity=80.0, unit="bags", movement="consumed")],
        blockers=[],
    )

    pdf_bytes = render_report_pdf(record)
    assert pdf_bytes.startswith(b"%PDF-")

    reader = PdfReader(io.BytesIO(pdf_bytes))
    extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "SiteSaathi" in extracted
    assert "साइट A" in extracted
    assert "slab casting" in extracted
    assert "सीमेंट" in extracted
    assert "Not stated" in extracted
    assert VERIFICATION_NOTE in extracted


def test_pdf_escapes_xml_characters_safely() -> None:
    record = _sample_record(
        site_name="Site <A & B>",
        work_done=[WorkItem(activity="Casting <script>alert(1)</script> & curing")],
        blockers=["Delay > 2 hrs & rain"],
    )

    pdf_bytes = render_report_pdf(record)
    assert pdf_bytes.startswith(b"%PDF-")
    reader = PdfReader(io.BytesIO(pdf_bytes))
    extracted = reader.pages[0].extract_text() or ""
    assert "Site <A & B>" in extracted
    assert "Delay > 2 hrs & rain" in extracted


def test_pdf_paginates_long_reports_with_footer_on_every_page() -> None:
    many_works = [
        WorkItem(activity=f"Beam shuttering bay {i}", location=f"Floor {i % 5}", quantity=float(i), unit="sqm")
        for i in range(1, 55)
    ]
    record = _sample_record(work_done=many_works)

    pdf_bytes = render_report_pdf(record)
    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) >= 2
    for idx, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        assert VERIFICATION_NOTE in text
        assert f"Page {idx}" in text
