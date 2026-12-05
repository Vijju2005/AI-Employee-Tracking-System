"""Professional A4 Offer Letter PDF Generator using ReportLab Platypus."""

import io
import os
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

NAVY = colors.HexColor("#0F172A")
ROYAL = colors.HexColor("#1D4ED8")
ACCENT_BG = colors.HexColor("#EFF6FF")
SLATE = colors.HexColor("#475569")
LIGHT_BG = colors.HexColor("#F8FAFC")
BORDER = colors.HexColor("#CBD5E1")


def _esc(val) -> str:
    """Safely escape user-supplied strings for ReportLab Paragraph XML."""
    if val is None:
        return ""
    return escape(str(val))


def generate_offer_letter_pdf(details: dict, output_path: str | None = None) -> bytes:
    """Generate a corporate A4 Offer Letter PDF from `details` dict.

    If `output_path` is provided, writes the PDF bytes to disk as well.
    Returns the raw PDF bytes.
    """
    buf = io.BytesIO()
    company_name = details.get("company_name") or "HRMS360 Organization"

    def _draw_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(SLATE)
        canvas.setStrokeColor(BORDER)
        canvas.setLineWidth(0.5)
        canvas.line(18 * mm, 14 * mm, A4[0] - 18 * mm, 14 * mm)
        canvas.drawString(18 * mm, 10 * mm, f"Confidential Employment Offer | {company_name}")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=20 * mm,
        title=details.get("title", "Employment Offer Letter"),
        author=company_name,
    )

    styles = getSampleStyleSheet()
    s_company = ParagraphStyle("Company", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=15, textColor=NAVY, leading=19)
    s_title = ParagraphStyle("Title", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=13, textColor=ROYAL, alignment=TA_CENTER, spaceBefore=4, spaceAfter=6)
    s_ref = ParagraphStyle("Ref", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, textColor=SLATE, alignment=TA_RIGHT, leading=12)
    s_h2 = ParagraphStyle("H2", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=10, textColor=NAVY, spaceBefore=10, spaceAfter=4)
    s_body = ParagraphStyle("Body", parent=styles["Normal"], fontName="Helvetica", fontSize=9.5, textColor=NAVY, leading=14, spaceAfter=6)
    s_small = ParagraphStyle("Small", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, textColor=SLATE, leading=12)
    s_accept = ParagraphStyle("Accept", parent=styles["Normal"], fontName="Helvetica-Oblique", fontSize=8.8, textColor=NAVY, leading=13, spaceAfter=8)

    story = []

    # 1. Header: Logo (if exists) + Company Name & Contact
    company_addr = details.get("company_address") or ""
    company_contact = " | ".join(filter(None, [details.get("company_email"), details.get("company_phone")]))
    header_text = f"<b>{_esc(company_name)}</b>"
    if company_addr:
        header_text += f"<br/><font size='8.5' color='#475569'>{_esc(company_addr)}</font>"
    if company_contact:
        header_text += f"<br/><font size='8.5' color='#475569'>{_esc(company_contact)}</font>"

    logo_path = details.get("company_logo_path")
    if logo_path and os.path.isfile(logo_path):
        try:
            img = Image(logo_path, width=26 * mm, height=13 * mm, kind="proportional")
            hdr_tbl = Table([[img, Paragraph(header_text, s_company)]], colWidths=[30 * mm, 144 * mm])
        except Exception:
            hdr_tbl = Table([[Paragraph(header_text, s_company)]], colWidths=[174 * mm])
    else:
        hdr_tbl = Table([[Paragraph(header_text, s_company)]], colWidths=[174 * mm])

    hdr_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LINEBELOW", (0, 0), (-1, -1), 1.5, ROYAL),
    ]))
    story.append(hdr_tbl)
    story.append(Spacer(1, 6))

    # 2. Reference & Date Row
    ref_no = _esc(details.get("reference_no") or "HRMS360-OL")
    offer_date = _esc(details.get("offer_date") or "")
    valid_until = _esc(details.get("valid_until") or "")
    meta_left = f"<b>Ref:</b> {ref_no}"
    meta_right = f"<b>Offer Date:</b> {offer_date}" if offer_date else ""
    if valid_until:
        meta_right += f" &nbsp;|&nbsp; <b>Valid Until:</b> {valid_until}"
    meta_tbl = Table([[Paragraph(meta_left, s_small), Paragraph(meta_right, s_ref)]], colWidths=[80 * mm, 94 * mm])
    story.append(meta_tbl)
    story.append(Spacer(1, 6))

    # 3. Heading
    story.append(Paragraph(_esc(details.get("title") or "EMPLOYMENT OFFER LETTER"), s_title))
    story.append(HRFlowable(width="100%", thickness=0.6, color=BORDER, spaceAfter=8))

    # 4. Salutation & Personalized Introduction
    emp_name = _esc(details.get("employee_name") or "Candidate")
    emp_id = _esc(details.get("employee_code") or "")
    position = _esc(details.get("position") or "Employee")
    dept = _esc(details.get("department_name") or "")

    story.append(Paragraph(f"Dear <b>{emp_name}</b>" + (f" ({emp_id})" if emp_id else "") + ",", s_body))
    story.append(Paragraph(
        f"We are pleased to extend this formal offer of employment for the position of <b>{position}</b>"
        + (f" in the <b>{dept}</b> department" if dept else "")
        + f" at <b>{_esc(company_name)}</b>. Your skills and experience will be a valuable addition to our team.",
        s_body,
    ))

    # 5. Employment Details Table (only non-empty fields)
    emp_rows = []
    for label, val in [
        ("Candidate Name", details.get("employee_name")),
        ("Employee ID", details.get("employee_code")),
        ("Designation / Job Title", details.get("position")),
        ("Department", details.get("department_name")),
        ("Employment Type", details.get("employment_type")),
        ("Work Schedule", details.get("work_schedule")),
        ("Work Location", details.get("work_location")),
        ("Joining Date", details.get("joining_date")),
        ("Probation Period", details.get("probation_period")),
        ("Reporting Manager", details.get("reporting_manager")),
    ]:
        if val:
            emp_rows.append([Paragraph(f"<b>{_esc(label)}</b>", s_small), Paragraph(_esc(val), s_small)])

    if emp_rows:
        story.append(Paragraph("1. Employment Details", s_h2))
        t_emp = Table(emp_rows, colWidths=[58 * mm, 116 * mm], repeatRows=0)
        t_emp.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
            ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
            ("PADDING", (0, 0), (-1, -1), 6),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        story.append(t_emp)

    # 6. Compensation Details Table (only non-empty fields)
    comp_rows = []
    for label, val in [
        ("Annual CTC", details.get("ctc_amount_formatted")),
        ("Monthly Salary", details.get("monthly_salary")),
        ("Monthly Stipend (Intern)", details.get("stipend")),
        ("Payment Frequency", details.get("payment_frequency")),
        ("Other Benefits / Allowances", details.get("benefits")),
    ]:
        if val:
            comp_rows.append([Paragraph(f"<b>{_esc(label)}</b>", s_small), Paragraph(_esc(val), s_small)])

    if comp_rows:
        story.append(Paragraph("2. Compensation &amp; Benefits", s_h2))
        t_comp = Table(comp_rows, colWidths=[58 * mm, 116 * mm], repeatRows=0)
        t_comp.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
            ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
            ("PADDING", (0, 0), (-1, -1), 6),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        story.append(t_comp)

    # 7. Complete Terms & Conditions (preserved without shortening, auto-paginated)
    terms = details.get("terms_and_conditions") or (
        "This offer is contingent upon satisfactory completion of onboarding documentation and adherence to company policies."
    )
    story.append(Paragraph("3. Terms &amp; Conditions", s_h2))
    for para in str(terms).split("\n"):
        clean_p = para.strip()
        if clean_p:
            story.append(Paragraph(_esc(clean_p), s_body))

    story.append(Spacer(1, 10))

    # 8. Acceptance Statement & Signatory Block (kept together)
    signatory = _esc(details.get("authorized_signatory") or "Authorized Signatory")
    acceptance_para = Paragraph(
        f"<b>Candidate Acceptance:</b> I, <b>{emp_name}</b>, accept this offer of employment and agree to the terms and conditions stated above.",
        s_accept,
    )
    sig_tbl = Table(
        [
            [Paragraph(f"<b>For {_esc(company_name)}</b>", s_small), Paragraph("<b>Employee Signature</b>", s_small)],
            [Paragraph("<br/><br/>___________________________<br/><i>(Authorized Signatory &amp; Company Seal)</i>", s_small),
             Paragraph("<br/><br/>___________________________<br/><i>(Candidate Signature)</i>", s_small)],
            [Paragraph(f"{signatory}", s_small), Paragraph(f"{emp_name}<br/>Date: _______________", s_small)],
        ],
        colWidths=[87 * mm, 87 * mm],
    )
    sig_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
        ("BACKGROUND", (0, 0), (-1, 0), ACCENT_BG),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(KeepTogether([acceptance_para, sig_tbl]))

    doc.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
    pdf_bytes = buf.getvalue()
    buf.close()

    if output_path:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "wb") as f:
            f.write(pdf_bytes)

    return pdf_bytes
