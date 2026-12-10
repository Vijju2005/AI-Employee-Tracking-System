"""Professional A4 Offer Letter PDF Generator using ReportLab Platypus."""

import io
import os
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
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

    def _draw_page_chrome(canvas, doc):
        """Draw dark blue and royal blue geometric corner header & angular footer."""
        canvas.saveState()
        w, h = A4

        # Top-left diagonal dark blue & royal blue shapes
        p_tl_royal = canvas.beginPath()
        p_tl_royal.moveTo(0, h)
        p_tl_royal.lineTo(52 * mm, h)
        p_tl_royal.lineTo(0, h - 18 * mm)
        p_tl_royal.close()
        canvas.setFillColor(ROYAL)
        canvas.drawPath(p_tl_royal, stroke=0, fill=1)

        p_tl_navy = canvas.beginPath()
        p_tl_navy.moveTo(0, h)
        p_tl_navy.lineTo(34 * mm, h)
        p_tl_navy.lineTo(0, h - 11 * mm)
        p_tl_navy.close()
        canvas.setFillColor(NAVY)
        canvas.drawPath(p_tl_navy, stroke=0, fill=1)

        # Top-right diagonal royal blue & dark blue accent
        p_tr_royal = canvas.beginPath()
        p_tr_royal.moveTo(w, h)
        p_tr_royal.lineTo(w - 28 * mm, h)
        p_tr_royal.lineTo(w, h - 10 * mm)
        p_tr_royal.close()
        canvas.setFillColor(ROYAL)
        canvas.drawPath(p_tr_royal, stroke=0, fill=1)

        # Bottom angular geometric footer (dark blue + royal blue)
        p_bot_royal = canvas.beginPath()
        p_bot_royal.moveTo(0, 0)
        p_bot_royal.lineTo(w, 0)
        p_bot_royal.lineTo(w, 22 * mm)
        p_bot_royal.lineTo(w * 0.42, 7 * mm)
        p_bot_royal.lineTo(0, 14 * mm)
        p_bot_royal.close()
        canvas.setFillColor(ROYAL)
        canvas.drawPath(p_bot_royal, stroke=0, fill=1)

        p_bot_navy = canvas.beginPath()
        p_bot_navy.moveTo(0, 0)
        p_bot_navy.lineTo(w * 0.68, 0)
        p_bot_navy.lineTo(w * 0.56, 6 * mm)
        p_bot_navy.lineTo(0, 16 * mm)
        p_bot_navy.close()
        canvas.setFillColor(NAVY)
        canvas.drawPath(p_bot_navy, stroke=0, fill=1)

        # Subtle white page number on multi-page or all pages
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.white)
        canvas.drawRightString(w - 14 * mm, 5 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=22 * mm,
        rightMargin=22 * mm,
        topMargin=26 * mm,
        bottomMargin=28 * mm,
        title=details.get("title", "OFFER LETTER"),
        author=company_name,
    )

    styles = getSampleStyleSheet()
    s_title = ParagraphStyle(
        "OfferTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=24,
        textColor=colors.black,
        leading=28,
        spaceAfter=16,
    )
    s_meta_left = ParagraphStyle(
        "MetaLeft",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.5,
        textColor=NAVY,
        leading=13.5,
    )
    s_meta_right = ParagraphStyle(
        "MetaRight",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.5,
        textColor=NAVY,
        alignment=TA_RIGHT,
        leading=13.5,
    )
    s_subject = ParagraphStyle(
        "Subject",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        textColor=colors.black,
        leading=14,
        spaceBefore=12,
        spaceAfter=12,
    )
    s_body = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        textColor=NAVY,
        alignment=TA_JUSTIFY,
        leading=15,
        spaceAfter=9,
    )
    s_terms_heading = ParagraphStyle(
        "TermsHeading",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        textColor=colors.black,
        leading=14,
        spaceBefore=6,
        spaceAfter=6,
    )
    s_term = ParagraphStyle(
        "TermItem",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        textColor=NAVY,
        alignment=TA_JUSTIFY,
        leading=14.5,
        leftIndent=14,
        firstLineIndent=-14,
        spaceAfter=6,
    )
    s_sig = ParagraphStyle(
        "Sig",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        textColor=NAVY,
        leading=14,
    )

    story = []

    # 1. Large Bold Black "OFFER LETTER" Heading
    story.append(Paragraph("OFFER LETTER", s_title))

    # 2. Two-Column Information: Date & Employee Details (left) | HR/Company Details (right)
    offer_date = _esc(details.get("offer_date") or "")
    ref_no = _esc(details.get("reference_no") or "")
    emp_name = _esc(details.get("employee_name") or "Candidate")
    emp_id = _esc(details.get("employee_code") or "")
    position = _esc(details.get("position") or "Employee")
    dept = _esc(details.get("department_name") or "")

    left_lines = []
    if offer_date:
        left_lines.append(offer_date)
    if ref_no:
        left_lines.append(f"Ref: {ref_no}")
    left_lines.append("")
    left_lines.append(f"<b>{emp_name}</b>")
    if emp_id:
        left_lines.append(f"Employee ID: {emp_id}")
    if position:
        left_lines.append(position)
    if dept:
        left_lines.append(f"{dept} Department")

    signatory = _esc(details.get("authorized_signatory") or "HR Manager")
    company_addr = _esc(details.get("company_address") or "")
    company_contact = _esc(" | ".join(filter(None, [details.get("company_email"), details.get("company_phone")])))

    right_lines = [
        f"<b>{signatory}</b>",
        "HR Department",
        f"<b>{_esc(company_name)}</b>",
    ]
    if company_addr:
        right_lines.append(company_addr)
    if company_contact:
        right_lines.append(company_contact)

    info_tbl = Table(
        [[
            Paragraph("<br/>".join(left_lines), s_meta_left),
            Paragraph("<br/>".join(right_lines), s_meta_right),
        ]],
        colWidths=[83 * mm, 83 * mm],
    )
    info_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(info_tbl)

    # 3. Subject Line
    story.append(Paragraph("Subject: Offer of Employment", s_subject))

    # 4. Letter Body - Paragraph Format
    joining_date = _esc(details.get("joining_date") or "a mutually agreed date")
    work_location = _esc(details.get("work_location") or "the company office")
    emp_type = _esc(details.get("employment_type") or "Full-Time")
    work_schedule = _esc(details.get("work_schedule") or "standard business hours")
    reporting_mgr = _esc(details.get("reporting_manager") or "your Reporting Manager")
    annual_ctc = _esc(details.get("ctc_amount_formatted") or "as per company policy")
    monthly_salary = _esc(details.get("monthly_salary") or details.get("stipend") or "as per compensation schedule")
    pay_freq = _esc(details.get("payment_frequency") or "Monthly")
    benefits = _esc(details.get("benefits") or "")
    valid_until = _esc(details.get("valid_until") or "")

    story.append(Paragraph(f"Dear {emp_name},", s_body))

    dept_phrase = f" in the {dept} department" if dept else ""
    story.append(Paragraph(
        f"We are pleased to offer you the position of <b>{position}</b>{dept_phrase} at <b>{_esc(company_name)}</b>. "
        f"We are impressed with your skills and qualifications and believe that your contribution will be valuable "
        f"to our organization. Your employment will commence on <b>{joining_date}</b>, and your work location will be "
        f"<b>{work_location}</b>.",
        s_body,
    ))

    p2_text = (
        f"Your employment will be on a <b>{emp_type}</b> basis, with a work schedule of <b>{work_schedule}</b>. "
        f"You will report to <b>{reporting_mgr}</b>. Your annual Cost to Company (CTC) will be <b>{annual_ctc}</b>, "
        f"with a monthly salary of <b>{monthly_salary}</b>, payable on a <b>{pay_freq}</b> basis. "
        f"You will also be eligible for applicable benefits and allowances as specified in the company's compensation policy."
    )
    if benefits:
        p2_text += f" Additional benefits include: {benefits}."
    story.append(Paragraph(p2_text, s_body))

    story.append(Paragraph("Terms and Conditions", s_terms_heading))
    standard_terms = [
        ("1. Acceptance of Offer:", "Please sign and return a copy of this offer letter to confirm your acceptance of employment."),
        ("2. Employment Commencement:", f"Your employment will commence on <b>{joining_date}</b>, subject to completion of onboarding formalities."),
        ("3. Salary and Benefits:", f"Your annual Cost to Company (CTC) will be <b>{annual_ctc}</b>, payable on a <b>{pay_freq}</b> basis, along with applicable company benefits."),
        ("4. Confidentiality:", "You are expected to maintain strict confidentiality regarding all proprietary, client, and organizational information."),
        ("5. Company Policies:", "Your employment will be governed by the company's probation policy, working hours, attendance requirements, leave policy, and code of conduct."),
        ("6. Termination of Employment:", "Either party may terminate employment in accordance with the notice period and terms specified in company policy."),
    ]
    for title_part, desc_part in standard_terms:
        story.append(Paragraph(f"<b>{title_part}</b> {desc_part}", s_term))

    custom_terms = (details.get("terms_and_conditions") or "").strip()
    if custom_terms:
        for para in custom_terms.split("\n"):
            clean_p = para.strip()
            if clean_p:
                story.append(Paragraph(_esc(clean_p), s_body))

    valid_phrase = f" on or before <b>{valid_until}</b>" if valid_until else ""
    story.append(Paragraph(
        f"Please confirm your acceptance of this offer by signing this letter{valid_phrase}. "
        f"We look forward to welcoming you to <b>{_esc(company_name)}</b> and wish you success in your new role.",
        s_body,
    ))

    story.append(Spacer(1, 10))

    # 5. Signature Section (kept together across page breaks)
    sig_block = [
        Paragraph("Sincerely,", s_sig),
        Spacer(1, 22),
        Paragraph("___________________________", s_sig),
        Paragraph(f"<b>{signatory}</b>", s_sig),
        Paragraph("HR Department", s_sig),
        Paragraph(f"{_esc(company_name)}", s_sig),
    ]
    story.append(KeepTogether(sig_block))

    doc.build(story, onFirstPage=_draw_page_chrome, onLaterPages=_draw_page_chrome)
    pdf_bytes = buf.getvalue()
    buf.close()

    if output_path:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "wb") as f:
            f.write(pdf_bytes)

    return pdf_bytes
