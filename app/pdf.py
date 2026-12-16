"""Shared DPR display formatting, WhatsApp plain-text export, and ReportLab Platypus PDF export."""

import io
import logging
from pathlib import Path
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.config import PROJECT_ROOT
from app.schemas import DailyReport, ReportRecord, VERIFICATION_NOTE

logger = logging.getLogger(__name__)

CANDIDATE_UNICODE_FONTS = [
    # Downloaded OFL Noto Sans during Render build
    PROJECT_ROOT / ".fonts" / "NotoSans-Regular.ttf",
    # Windows Devanagari + Latin font
    Path(r"C:\Windows\Fonts\Nirmala.ttc"),
    Path(r"C:\Windows\Fonts\mangal.ttf"),
    # Linux / Render system fonts
    Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
    Path("/usr/share/fonts/truetype/freefont/FreeSans.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
]

CANDIDATE_DEVANAGARI_FONTS = [
    PROJECT_ROOT / ".fonts" / "NotoSansDevanagari-Regular.ttf",
    Path("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"),
    Path(r"C:\Windows\Fonts\Nirmala.ttc"),
    Path(r"C:\Windows\Fonts\mangal.ttf"),
]

_DEVANAGARI_RUN_RE = re.compile(r"([\u0900-\u097F]+)")

_REGISTERED_FONT_CACHE: dict[str, str] = {}


class PDFGenerationError(Exception):
    """Raised when ReportLab fails to build a PDF document."""


def format_number(value: float | int | None) -> str:
    """Format known numbers cleanly; return 'Not stated' for null."""
    if value is None:
        return "Not stated"
    if isinstance(value, bool):
        return str(value)
    if float(value).is_integer():
        return str(int(value))
    return str(value)


def format_text(value: str | None) -> str:
    """Return stripped text or 'Not stated' when null or blank."""
    if value is None or not value.strip():
        return "Not stated"
    return value.strip()


def format_work_lines(report: DailyReport) -> list[str]:
    """Format work_done entries according to strict SiteSaathi null rules."""
    if not report.work_done:
        return ["Not stated"]

    lines: list[str] = []
    for item in report.work_done:
        loc = format_text(item.location)
        qty = (
            "Not stated"
            if item.quantity is None
            else f"{format_number(item.quantity)} {format_text(item.unit)}"
        )
        lines.append(f"{format_text(item.activity)} — Location: {loc}, Quantity: {qty}")
    return lines


def format_manpower_lines(report: DailyReport) -> list[str]:
    """Format manpower respecting explicit 'none' vs missing/not_available."""
    if report.manpower_status == "none":
        return ["None reported"]
    if report.manpower_status in ("not_asked", "not_available") or not report.manpower:
        return ["Not stated"]
    return [f"{format_text(m.trade)}: {format_number(m.count)}" for m in report.manpower]


def format_material_lines(report: DailyReport) -> list[str]:
    """Format materials respecting explicit 'none' vs missing/not_available."""
    if report.materials_status == "none":
        return ["None reported"]
    if report.materials_status in ("not_asked", "not_available") or not report.materials:
        return ["Not stated"]
    return [
        f"{format_text(m.name)}: {format_number(m.quantity)} {format_text(m.unit)} ({format_text(m.movement)})"
        for m in report.materials
    ]


def format_blocker_lines(report: DailyReport) -> list[str]:
    """Format blockers; empty list stays 'Not stated' (never assumed 'None reported')."""
    cleaned = [b.strip() for b in report.blockers if b and b.strip()]
    if not cleaned:
        return ["Not stated"]
    return cleaned


def format_whatsapp_text(record: ReportRecord) -> str:
    """Format a confirmed DPR as clean plain text ready for WhatsApp."""
    report = record.report
    lines = [
        f"SiteSaathi Daily Progress Report (Report #{record.id})",
        f"Date: {record.report_date.isoformat()}",
        f"Site: {format_text(record.site_name or report.site_name)}",
        "",
        "Work Done:",
        *[f"- {line}" for line in format_work_lines(report)],
        "",
        "Manpower:",
        *[f"- {line}" for line in format_manpower_lines(report)],
        "",
        "Materials:",
        *[f"- {line}" for line in format_material_lines(report)],
        "",
        "Blockers:",
        *[f"- {line}" for line in format_blocker_lines(report)],
        "",
        f"Supervisor Confirmed: {'Yes' if report.supervisor_confirmed else 'No'}",
        record.verification_note or VERIFICATION_NOTE,
    ]
    return "\n".join(lines)


def _register_font_file(candidate: Path) -> str | None:
    if not candidate.is_file():
        return None
    cache_key = str(candidate.resolve())
    if cache_key in _REGISTERED_FONT_CACHE:
        return _REGISTERED_FONT_CACHE[cache_key]

    font_name = f"SiteSaathiFont_{len(_REGISTERED_FONT_CACHE)}"
    try:
        if candidate.suffix.lower() == ".ttc":
            pdfmetrics.registerFont(TTFont(font_name, str(candidate), subfontIndex=0))
        else:
            pdfmetrics.registerFont(TTFont(font_name, str(candidate)))
        _REGISTERED_FONT_CACHE[cache_key] = font_name
        return font_name
    except Exception as exc:
        logger.warning("Could not load font %s: %s", candidate, type(exc).__name__)
        return None


def _resolve_pdf_fonts(font_path: Path | str | None = None) -> tuple[str, str | None]:
    """Return (base_font_name, devanagari_font_name) for Latin + Hindi PDF rendering."""
    base_candidates: list[Path] = []
    if font_path:
        base_candidates.append(Path(font_path))
    base_candidates.extend(CANDIDATE_UNICODE_FONTS)

    base_font = "Helvetica"
    base_file: Path | None = None
    for candidate in base_candidates:
        registered = _register_font_file(candidate)
        if registered:
            base_font = registered
            base_file = candidate
            break

    if base_font == "Helvetica":
        logger.warning("No Unicode TTF/TTC font found; falling back to Helvetica.")

    # If the base font is already a combined Devanagari+Latin font, reuse it directly.
    if base_file and any(k in base_file.name.lower() for k in ("nirmala", "mangal", "freesans", "devanagari")):
        return base_font, base_font

    for dev_candidate in CANDIDATE_DEVANAGARI_FONTS:
        registered_dev = _register_font_file(dev_candidate)
        if registered_dev:
            return base_font, registered_dev

    return base_font, None


def _p(text: str, style: ParagraphStyle, devanagari_font: str | None = None) -> Paragraph:
    """Safely XML-escape user-supplied text and route Devanagari runs to a Unicode Hindi font."""
    escaped = escape(text).replace("\n", "<br/>")
    if devanagari_font and devanagari_font != style.fontName:
        escaped = _DEVANAGARI_RUN_RE.sub(
            lambda m: f'<font name="{devanagari_font}">{m.group(1)}</font>',
            escaped,
        )
    return Paragraph(escaped, style)


def render_report_pdf(
    record: ReportRecord,
    font_path: Path | str | None = None,
) -> bytes:
    """Generate a printable, paginated A4 PDF using ReportLab Platypus."""
    font_name, devanagari_font = _resolve_pdf_fonts(font_path)
    report = record.report
    buffer = io.BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=24 * mm,
        title=f"SiteSaathi DPR #{record.id}",
    )

    title_style = ParagraphStyle(
        "SiteSaathiTitle",
        fontName=font_name,
        fontSize=16,
        leading=20,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "SiteSaathiSubtitle",
        fontName=font_name,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#475569"),
        spaceAfter=10,
    )
    section_style = ParagraphStyle(
        "SiteSaathiSection",
        fontName=font_name,
        fontSize=12,
        leading=16,
        textColor=colors.HexColor("#0F172A"),
        spaceBefore=10,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "SiteSaathiBody",
        fontName=font_name,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#111827"),
    )
    label_style = ParagraphStyle(
        "SiteSaathiLabel",
        fontName=font_name,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#1E293B"),
    )

    story = [
        _p(f"SiteSaathi — Daily Progress Report #{record.id}", title_style, devanagari_font),
        _p(
            f"Created: {record.created_at.strftime('%Y-%m-%d %H:%M UTC')} | "
            f"Confirmed by supervisor: {'Yes' if report.supervisor_confirmed else 'No'}",
            subtitle_style,
            devanagari_font,
        ),
    ]

    meta_table = Table(
        [
            [_p("Report Date", label_style, devanagari_font), _p(record.report_date.isoformat(), body_style, devanagari_font)],
            [_p("Site Name", label_style, devanagari_font), _p(format_text(record.site_name or report.site_name), body_style, devanagari_font)],
            [_p("Session ID", label_style, devanagari_font), _p(record.session_id, body_style, devanagari_font)],
        ],
        colWidths=[42 * mm, 132 * mm],
    )
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 6))

    sections = [
        ("Work Done", format_work_lines(report)),
        ("Manpower", format_manpower_lines(report)),
        ("Materials", format_material_lines(report)),
        ("Blockers", format_blocker_lines(report)),
    ]
    for heading, lines in sections:
        story.append(_p(heading, section_style, devanagari_font))
        for line in lines:
            story.append(_p(f"• {line}", body_style, devanagari_font))

    footer_text = record.verification_note or VERIFICATION_NOTE

    def _draw_footer(canvas, current_doc) -> None:
        canvas.saveState()
        canvas.setFont(font_name, 8.5)
        canvas.setStrokeColor(colors.HexColor("#CBD5E1"))
        canvas.line(
            current_doc.leftMargin,
            16 * mm,
            A4[0] - current_doc.rightMargin,
            16 * mm,
        )
        canvas.setFillColor(colors.HexColor("#475569"))
        canvas.drawString(current_doc.leftMargin, 11 * mm, footer_text)
        canvas.drawRightString(
            A4[0] - current_doc.rightMargin,
            11 * mm,
            f"Page {canvas.getPageNumber()}",
        )
        canvas.restoreState()

    try:
        doc.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
        return buffer.getvalue()
    except Exception as exc:
        logger.error("PDF generation failed for report %s: %s", record.id, type(exc).__name__)
        raise PDFGenerationError("Failed to generate PDF for this report.") from exc
