"""Professional A4 Offer Letter PDF Generator using ReportLab."""

import io
import os
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

NAVY = colors.HexColor("#071B3D")
ROYAL = colors.HexColor("#0646C8")
CYAN = colors.HexColor("#00C5D9")
SLATE = colors.HexColor("#475569")
LIGHT_BG = colors.HexColor("#F8FAFC")
BORDER = colors.HexColor("#CBD5E1")


def generate_offer_letter_pdf(details: dict, output_path: str | None = None) -> bytes:
    """Generate a corporate A4 Offer Letter PDF from `details` dict.

    If `output_path` is provided, writes the PDF bytes to disk as well.
    Returns the raw PDF bytes.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=details.get("title", "Offer Letter"),
        author=details.get("company_name", "HRMS360"),
    )

    styles = getSampleStyleSheet()
    s_company = ParagraphStyle("Company", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=16, textColor=NAVY, leading=20)
    s_company_sub = ParagraphStyle("CompanySub", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, textColor=SLATE, leading=12)
    s_title = ParagraphStyle("Title", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=14, textColor=ROYAL, alignment=TA_CENTER, spaceBefore=6, spaceAfter=4)
    s_ref = ParagraphStyle("Ref", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, textColor=SLATE, alignment=TA_RIGHT)
    s_h2 = ParagraphStyle("H2", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=10.5, textColor=NAVY, spaceBefore=10, spaceAfter=4)
    s_body = ParagraphStyle("Body", parent=styles["Normal"], fontName="Helvetica", fontSize=9.5, textColor=colors.HexColor("#0F172A"), leading=14, spaceAfter=6)
    s_small = ParagraphStyle("Small", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, textColor=SLATE, leading=12)

    story = []

    # Header: Logo (if exists) + Company Name & Contact
    company_name = details.get("company_name") or "HRMS360 Organization"
    company_addr = details.get("company_address") or ""
    company_contact = " | ".join(filter(None, [details.get("company_email"), details.get("company_phone")]))
    header_text = f"<b>{company_name}</b>"
    if company_addr:
        header_text += f"<br/><font size='8.5' color='#475569'>{company_addr}</font>"
    if company_contact:
        header_text += f"<br/><font size='8.5' color='#475569'>{company_contact}</font>"

    logo_path = details.get("company_logo_path")
    if logo_path and os.path.isfile(logo_path):
        try:
            img = Image(logo_path, width=28 * mm, height=14 * mm, kind="proportional")
            hdr_tbl = Table([[img, Paragraph(header_text, s_company)]], colWidths=[32 * mm, 142 * mm])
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

    # Reference & Date row
    ref_no = details.get("reference_no") or "HRMS360-OL"
    offer_date = details.get("offer_date") or ""
    valid_until = details.get("valid_until") or ""
    meta_left = f"<b>Ref:</b> {ref_no}"
    meta_right = f"<b>Date:</b> {offer_date}" + (f" &nbsp;|&nbsp; <b>Valid Until:</b> {valid_until}" if valid_until else "")
    meta_tbl = Table([[Paragraph(meta_left, s_small), Paragraph(meta_right, s_ref)]], colWidths=[87 * mm, 87 * mm])
    story.append(meta_tbl)
    story.append(Spacer(1, 6))

    # Offer Title
    story.append(Paragraph(details.get("title") or "OFFER OF EMPLOYMENT", s_title))
    story.append(Spacer(1, 6))

    # Salutation & Intro
    emp_name = details.get("employee_name") or "Candidate"
    emp_id = details.get("employee_code") or ""
    position = details.get("position") or "Employee"
    dept = details.get("department_name") or ""
    story.append(Paragraph(f"Dear <b>{emp_name}</b>" + (f" ({emp_id})" if emp_id else "") + ",", s_body))
    story.append(Paragraph(
        f"We are pleased to offer you the position of <b>{position}</b>"
        + (f" in the <b>{dept}</b> department" if dept else "")
        + f" at <b>{company_name}</b>. Below are the key terms of your engagement:",
        s_body,
    ))

    # Employment Details Table
    emp_rows = []
    for label, val in [
        ("Designation / Job Title", position),
        ("Department", dept),
        ("Employment Type", details.get("employment_type")),
        ("Work Schedule", details.get("work_schedule")),
        ("Work Location", details.get("work_location")),
        ("Joining Date", details.get("joining_date")),
        ("Reporting Manager", details.get("reporting_manager")),
    ]:
        if val:
            emp_rows.append([Paragraph(f"<b>{label}</b>", s_small), Paragraph(str(val), s_small)])

    if emp_rows:
        story.append(Paragraph("1. Employment Details", s_h2))
        t_emp = Table(emp_rows, colWidths=[58 * mm, 116 * mm])
        t_emp.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
            ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
            ("PADDING", (0, 0), (-1, -1), 6),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        story.append(t_emp)

    # Compensation Details Table
    comp_rows = []
    for label, val in [
        ("Annual CTC", details.get("ctc_amount_formatted")),
        ("Monthly Salary", details.get("monthly_salary")),
        ("Stipend (Intern)", details.get("stipend")),
        ("Payment Frequency", details.get("payment_frequency")),
        ("Other Benefits / Allowances", details.get("benefits")),
    ]:
        if val:
            comp_rows.append([Paragraph(f"<b>{label}</b>", s_small), Paragraph(str(val), s_small)])

    if comp_rows:
        story.append(Paragraph("2. Compensation &amp; Benefits", s_h2))
        t_comp = Table(comp_rows, colWidths=[58 * mm, 116 * mm])
        t_comp.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
            ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
            ("PADDING", (0, 0), (-1, -1), 6),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        story.append(t_comp)

    # Terms & Conditions
    terms = details.get("terms_and_conditions") or (
        "This offer is contingent upon satisfactory completion of onboarding documentation and adherence to company policies."
    )
    story.append(Paragraph("3. Terms &amp; Conditions", s_h2))
    story.append(Paragraph(terms.replace("\n", "<br/>"), s_body))

    story.append(Spacer(1, 14))

    # Signatory Block
    signatory = details.get("authorized_signatory") or "Authorized Signatory"
    sig_tbl = Table(
        [
            [Paragraph(f"<b>For {company_name}</b>", s_small), Paragraph("<b>Candidate Acceptance</b>", s_small)],
            [Paragraph("<br/><br/>___________________________", s_small), Paragraph("<br/><br/>___________________________", s_small)],
            [Paragraph(f"{signatory}", s_small), Paragraph(f"{emp_name}<br/>Date: _______________", s_small)],
        ],
        colWidths=[87 * mm, 87 * mm],
    )
    sig_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 4)]))
    story.append(sig_tbl)

    doc.build(story)
    pdf_bytes = buf.getvalue()
    buf.close()

    if output_path:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "wb") as f:
            f.write(pdf_bytes)

    return pdf_bytes
