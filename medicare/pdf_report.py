"""Build the MediCare AI PDF report using ReportLab Platypus."""

import io
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from medicare.analyzer import (
    clinical_stage,
    missing_information,
    next_steps,
    possible_conditions,
    treatment_information,
)

BRAND = colors.HexColor("#0E7C86")
LIGHT = colors.HexColor("#E8F4F5")

STATUS_COLORS = {
    "Within range": colors.HexColor("#1B7F3B"),
    "Below range": colors.HexColor("#B26A00"),
    "Above range": colors.HexColor("#B3261E"),
}


def _esc(text):
    """Escape text for ReportLab Paragraph markup."""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _md_bold_to_markup(text):
    """Convert **bold** segments to ReportLab <b> tags after escaping."""
    parts = _esc(text).split("**")
    return "".join(f"<b>{p}</b>" if i % 2 else p for i, p in enumerate(parts))


def build_report(patient, report_summary, analysed, disclaimer):
    """Return the PDF as bytes.

    patient: dict with name, age, weight, gender, email
    report_summary: short text describing the uploaded report
    analysed: output of analyzer.analyze()
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title="MediCare AI Thyroid Report",
        author="MediCare AI",
    )
    base = getSampleStyleSheet()
    title = ParagraphStyle("T", parent=base["Title"], textColor=BRAND, fontSize=20, spaceAfter=4)
    h2 = ParagraphStyle("H2", parent=base["Heading2"], textColor=BRAND, spaceBefore=12, spaceAfter=6)
    body = ParagraphStyle("B", parent=base["BodyText"], fontSize=10, leading=14)
    small = ParagraphStyle("S", parent=body, fontSize=8, leading=11, textColor=colors.grey)

    story = []
    story.append(Paragraph("MediCare AI", title))
    story.append(Paragraph("Thyroid Medical Summary Report", base["Heading3"]))
    story.append(Paragraph(f"Generated on {datetime.now():%d %B %Y, %H:%M}", small))
    story.append(Spacer(1, 8))

    # 1. Patient information
    story.append(Paragraph("1. Patient Information", h2))
    info_rows = [
        ["Name", patient.get("name", "-"), "Age", str(patient.get("age", "-"))],
        ["Weight", f"{patient.get('weight', '-')} kg", "Gender", patient.get("gender") or "Not provided"],
        ["Email", patient.get("email", "-"), "", ""],
    ]
    t = Table(info_rows, colWidths=[28 * mm, 60 * mm, 28 * mm, 60 * mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), LIGHT),
        ("BACKGROUND", (2, 0), (2, -1), LIGHT),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.lightgrey),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(t)

    # 2. Uploaded report summary
    story.append(Paragraph("2. Uploaded Report Summary", h2))
    story.append(Paragraph(_md_bold_to_markup(report_summary), body))

    # 3 & 4. Values and reference comparison
    story.append(Paragraph("3. Extracted Thyroid Test Values", h2))
    story.append(Paragraph("4. Reference Range Comparison", h2))
    header = ["Test", "Result", "Unit", "Reference Range", "Status"]
    rows = [header]
    style_cmds = []
    for i, a in enumerate(analysed, start=1):
        if a["ref_low"] is not None:
            ref = f"{a['ref_low']} - {a['ref_high']}"
        else:
            ref = "Not available"
        rows.append([a["name"], f"{a['value']}", a["unit"], ref, a["status"]])
        color = STATUS_COLORS.get(a["status"], colors.black)
        style_cmds.append(("TEXTCOLOR", (4, i), (4, i), color))
    if len(rows) == 1:
        rows.append(["No thyroid values could be extracted", "", "", "", ""])
    t = Table(rows, colWidths=[38 * mm, 25 * mm, 22 * mm, 40 * mm, 35 * mm], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BRAND),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.lightgrey),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        *style_cmds,
    ]))
    story.append(t)
    if any(a["range_source"] != "Report" for a in analysed):
        story.append(Spacer(1, 4))
        story.append(Paragraph(
            "Where the report did not state a reference range, a typical adult range is shown. "
            "Your laboratory's own ranges should be used for interpretation.", small))

    # 5. AI explanation
    story.append(Paragraph("5. AI Explanation of Results", h2))
    for a in analysed:
        line = f"<b>{_esc(a['name'])}</b> ({_esc(a['value'])} {_esc(a['unit'])}): {_esc(a['status'])}. {_esc(a['explanation'])}"
        story.append(Paragraph(line, body))
        story.append(Spacer(1, 3))
    if not analysed:
        story.append(Paragraph("No values were available to explain.", body))

    # 6. Possible conditions
    story.append(Paragraph("6. Possible Thyroid Conditions", h2))
    for c in possible_conditions(analysed):
        story.append(Paragraph("• " + _md_bold_to_markup(c), body))
        story.append(Spacer(1, 2))

    # 7. Clinical stage
    story.append(Paragraph("7. Clinical Stage", h2))
    story.append(Paragraph(_esc(clinical_stage(analysed)), body))

    # 8. Treatment information
    story.append(Paragraph("8. Possible Treatment Options and Standard Management Information", h2))
    for tline in treatment_information(analysed):
        story.append(Paragraph("• " + _md_bold_to_markup(tline), body))
        story.append(Spacer(1, 2))

    # 9. Next steps
    story.append(Paragraph("9. Recommended Next Steps", h2))
    for step in next_steps(analysed):
        story.append(Paragraph("• " + _esc(step), body))
        story.append(Spacer(1, 2))
    story.append(Paragraph("<b>Information that may be missing:</b>", body))
    for m in missing_information(analysed, patient):
        story.append(Paragraph("• " + _esc(m), body))

    # 10. Disclaimer
    story.append(Paragraph("10. Medical Disclaimer", h2))
    story.append(Paragraph(_esc(disclaimer), small))

    doc.build(story)
    return buffer.getvalue()
