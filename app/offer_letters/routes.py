"""
HRMS360 – Offer Letter Management Routes
Admin/HR: Create, upload, issue, and track offer letters.
Employee: View, download, and accept own offer letters only.
"""

import json
import os
import uuid
from datetime import datetime, date
from werkzeug.utils import secure_filename
from flask import (
    Blueprint, render_template, redirect, url_for, flash, request,
    abort, current_app, send_from_directory
)
from flask_login import login_required, current_user

from app.extensions import db
from app.models import OfferLetter, Employee, UserRole
from app.notifications.service import create_notification, notify_roles
from app.utils.custom_dropdown import resolve_custom_text

offer_letters_bp = Blueprint("offer_letters", __name__, url_prefix="/offer-letters")

ALLOWED_OFFER_EXTS = {".pdf", ".docx", ".doc", ".png", ".jpg", ".jpeg"}
MAX_OFFER_BYTES = 5 * 1024 * 1024


def _get_offer_dir():
    base_dir = os.environ.get("PERSISTENT_UPLOAD_DIR")
    if base_dir and os.path.exists(base_dir):
        target = os.path.join(base_dir, "offer_letters")
    else:
        target = os.path.join(current_app.instance_path, "uploads", "offer_letters")
    os.makedirs(target, exist_ok=True)
    return target


def _can_access_offer(ol: OfferLetter) -> bool:
    if current_user.is_hr_or_admin:
        return True
    return bool(current_user.employee and ol.employee_id == current_user.employee.id)


@offer_letters_bp.route("/")
@login_required
def index():
    """List Offer Letters (all for Admin/HR, own only for Employees)."""
    if current_user.is_hr_or_admin:
        letters = OfferLetter.query.order_by(OfferLetter.created_at.desc()).all()
    elif current_user.employee:
        letters = OfferLetter.query.filter_by(employee_id=current_user.employee.id).order_by(OfferLetter.created_at.desc()).all()
    else:
        letters = []
    return render_template("offer_letters/index.html", letters=letters)


@offer_letters_bp.route("/create", methods=["GET", "POST"])
@login_required
def create():
    """Admin/HR: Create and issue an Offer Letter with optional document upload."""
    if not current_user.is_hr_or_admin:
        abort(403)

    employees = Employee.query.order_by(Employee.full_name.asc()).all()

    if request.method == "POST":
        emp_id = request.form.get("employee_id", type=int)
        title = request.form.get("title", "").strip()
        position = resolve_custom_text(request.form, "position", "custom_position", default="") or ""
        dept_name = resolve_custom_text(request.form, "department_name", "custom_department_name", default="") or ""
        joining_str = request.form.get("joining_date", "").strip()
        ctc_raw = request.form.get("ctc_amount", "").strip()

        emp = db.session.get(Employee, emp_id) if emp_id else None
        if not emp or not title or not position:
            flash("Employee, Offer Title, and Position are required.", "danger")
            return redirect(url_for("offer_letters.create"))

        joining_dt = None
        if joining_str:
            try:
                joining_dt = datetime.strptime(joining_str, "%Y-%m-%d").date()
            except ValueError:
                flash("Invalid joining date format.", "danger")
                return redirect(url_for("offer_letters.create"))

        ctc_val = None
        if ctc_raw:
            try:
                ctc_val = float(ctc_raw)
                if ctc_val < 0:
                    raise ValueError()
            except ValueError:
                flash("CTC amount must be a valid non-negative number.", "danger")
                return redirect(url_for("offer_letters.create"))

        file_path = None
        file_name = None
        up_file = request.files.get("document")
        if up_file and up_file.filename:
            orig = secure_filename(up_file.filename)
            _, ext = os.path.splitext(orig.lower())
            if ext not in ALLOWED_OFFER_EXTS:
                flash("Offer document must be PDF, DOC, DOCX, PNG, or JPG.", "danger")
                return redirect(url_for("offer_letters.create"))
            up_file.seek(0, os.SEEK_END)
            sz = up_file.tell()
            up_file.seek(0)
            if sz > MAX_OFFER_BYTES:
                flash("Offer document exceeds the 5 MB limit.", "danger")
                return redirect(url_for("offer_letters.create"))
            stored = f"offer_{uuid.uuid4().hex[:12]}{ext}"
            up_file.save(os.path.join(_get_offer_dir(), stored))
            file_path = stored
            file_name = orig

        ol = OfferLetter(
            employee_id=emp.id,
            title=title,
            position=position,
            department_name=dept_name or (emp.department.name if emp.department else None),
            joining_date=joining_dt,
            ctc_amount=ctc_val,
            file_path=file_path,
            file_name=file_name,
            status="issued",
            issued_by_id=current_user.id,
        )
        db.session.add(ol)
        db.session.commit()

        details = {
            "reference_no": f"HRMS360-OL-{ol.id}",
            "title": title,
            "employee_name": request.form.get("employee_name", "").strip() or emp.full_name,
            "employee_code": request.form.get("employee_code", "").strip() or emp.employee_id,
            "position": position,
            "department_name": ol.department_name or "",
            "company_name": request.form.get("company_name", "").strip() or emp.company_name or "HRMS360 Organization",
            "work_location": resolve_custom_text(request.form, "work_location", "custom_work_location", default="") or emp.location or "",
            "employment_type": resolve_custom_text(request.form, "employment_type", "custom_employment_type", default="Full-Time"),
            "work_schedule": resolve_custom_text(request.form, "work_schedule", "custom_work_schedule", default="") or "",
            "joining_date": joining_str,
            "reporting_manager": request.form.get("reporting_manager", "").strip(),
            "ctc_amount_formatted": f"INR {ctc_val:,.2f} / year" if ctc_val is not None else "",
            "monthly_salary": request.form.get("monthly_salary", "").strip(),
            "stipend": request.form.get("stipend", "").strip(),
            "payment_frequency": resolve_custom_text(request.form, "payment_frequency", "custom_payment_frequency", default="Monthly"),
            "benefits": request.form.get("benefits", "").strip(),
            "offer_date": request.form.get("offer_date", "").strip() or date.today().strftime("%Y-%m-%d"),
            "valid_until": request.form.get("valid_until", "").strip(),
            "terms_and_conditions": request.form.get("terms_and_conditions", "").strip(),
            "authorized_signatory": request.form.get("authorized_signatory", "").strip() or "HR / Authorized Signatory",
        }
        os.makedirs(_get_offer_dir(), exist_ok=True)
        with open(os.path.join(_get_offer_dir(), f"offer_{ol.id}_details.json"), "w", encoding="utf-8") as f:
            json.dump(details, f, indent=2)

        if not file_path:
            from app.offer_letters.pdf_generator import generate_offer_letter_pdf
            pdf_name = f"offer_{ol.id}_{uuid.uuid4().hex[:8]}.pdf"
            pdf_full = os.path.join(_get_offer_dir(), pdf_name)
            generate_offer_letter_pdf(details, output_path=pdf_full)
            ol.file_path = pdf_name
            ol.file_name = f"Offer_Letter_{emp.employee_id}.pdf"
            db.session.commit()

        if emp.user_id:
            create_notification(
                user_id=emp.user_id,
                title=f"New Offer Letter: {ol.title}",
                message=f"Your offer letter for {ol.position} has been issued.",
                category="system",
                link_url=url_for("offer_letters.view", ol_id=ol.id),
                dedup_key=f"ol_issued_{ol.id}",
            )

        flash(f"Offer Letter '{ol.title}' generated for {emp.full_name}.", "success")
        return redirect(url_for("offer_letters.view", ol_id=ol.id))

    return render_template("offer_letters/create.html", employees=employees)


@offer_letters_bp.route("/<int:ol_id>")
@login_required
def view(ol_id):
    ol = db.session.get(OfferLetter, ol_id)
    if not ol:
        abort(404)
    if not _can_access_offer(ol):
        abort(403)

    if current_user.employee and ol.employee_id == current_user.employee.id and ol.status == "issued":
        ol.status = "viewed"
        db.session.commit()

    return render_template("offer_letters/view.html", ol=ol)


@offer_letters_bp.route("/<int:ol_id>/download")
@login_required
def download(ol_id):
    ol = db.session.get(OfferLetter, ol_id)
    if not ol:
        abort(404)
    if not _can_access_offer(ol):
        abort(403)
    if not ol.file_path:
        flash("No document file attached to this offer letter.", "warning")
        return redirect(url_for("offer_letters.view", ol_id=ol.id))

    safe_name = os.path.basename(ol.file_path)
    return send_from_directory(
        _get_offer_dir(),
        safe_name,
        as_attachment=True,
        download_name=ol.file_name or safe_name,
    )


@offer_letters_bp.route("/<int:ol_id>/accept", methods=["POST"])
@login_required
def accept(ol_id):
    ol = db.session.get(OfferLetter, ol_id)
    if not ol:
        abort(404)
    if not current_user.employee or ol.employee_id != current_user.employee.id:
        abort(403)

    if ol.status != "accepted":
        ol.status = "accepted"
        db.session.commit()
        notify_roles(
            [UserRole.ADMIN, UserRole.HR],
            title=f"Offer Accepted: {ol.employee.full_name}",
            message=f"{ol.employee.full_name} accepted the offer letter '{ol.title}'.",
            category="system",
            link_url=url_for("offer_letters.view", ol_id=ol.id),
            dedup_prefix=f"ol_acc_{ol.id}",
            exclude_user_id=current_user.id,
        )
        flash("Offer letter accepted successfully!", "success")
    return redirect(url_for("offer_letters.view", ol_id=ol.id))


@offer_letters_bp.route("/<int:ol_id>/preview")
@login_required
def preview(ol_id):
    """Stream offer letter PDF inline for browser preview."""
    ol = db.session.get(OfferLetter, ol_id)
    if not ol:
        abort(404)
    if not _can_access_offer(ol):
        abort(403)
    if not ol.file_path:
        abort(404)
    full_path = os.path.join(_get_offer_dir(), ol.file_path)
    if not os.path.isfile(full_path):
        abort(404)
    from flask import send_file
    return send_file(full_path, as_attachment=False, download_name=ol.file_name or "offer_letter.pdf")


@offer_letters_bp.route("/<int:ol_id>/edit", methods=["GET", "POST"])
@login_required
def edit(ol_id):
    """Admin/HR: Edit offer letter details and regenerate professional A4 PDF."""
    if not current_user.is_hr_or_admin:
        abort(403)
    ol = db.session.get(OfferLetter, ol_id)
    if not ol:
        abort(404)

    details_path = os.path.join(_get_offer_dir(), f"offer_{ol.id}_details.json")
    details = {}
    if os.path.isfile(details_path):
        with open(details_path, "r", encoding="utf-8") as f:
            details = json.load(f)

    if request.method == "POST":
        ol.title = request.form.get("title", "").strip() or ol.title
        ol.position = resolve_custom_text(request.form, "position", "custom_position", default="") or ol.position
        ol.department_name = resolve_custom_text(request.form, "department_name", "custom_department_name", default="") or ol.department_name
        joining_str = request.form.get("joining_date", "").strip()
        if joining_str:
            try:
                ol.joining_date = datetime.strptime(joining_str, "%Y-%m-%d").date()
            except ValueError:
                flash("Invalid joining date format.", "danger")
                return redirect(url_for("offer_letters.edit", ol_id=ol.id))
        ctc_raw = request.form.get("ctc_amount", "").strip()
        ctc_val = ol.ctc_amount
        if ctc_raw:
            try:
                ctc_val = float(ctc_raw)
                ol.ctc_amount = ctc_val
            except ValueError:
                flash("CTC amount must be a valid number.", "danger")
                return redirect(url_for("offer_letters.edit", ol_id=ol.id))

        details.update({
            "reference_no": f"HRMS360-OL-{ol.id}",
            "title": ol.title,
            "employee_name": request.form.get("employee_name", "").strip() or ol.employee.full_name,
            "employee_code": request.form.get("employee_code", "").strip() or ol.employee.employee_id,
            "position": ol.position,
            "department_name": ol.department_name or "",
            "company_name": request.form.get("company_name", "").strip() or details.get("company_name", "HRMS360 Organization"),
            "work_location": resolve_custom_text(request.form, "work_location", "custom_work_location", default="") or "",
            "employment_type": resolve_custom_text(request.form, "employment_type", "custom_employment_type", default="Full-Time"),
            "work_schedule": resolve_custom_text(request.form, "work_schedule", "custom_work_schedule", default="") or "",
            "joining_date": joining_str or (ol.joining_date.strftime("%Y-%m-%d") if ol.joining_date else ""),
            "reporting_manager": request.form.get("reporting_manager", "").strip(),
            "ctc_amount_formatted": f"INR {ctc_val:,.2f} / year" if ctc_val is not None else "",
            "monthly_salary": request.form.get("monthly_salary", "").strip(),
            "stipend": request.form.get("stipend", "").strip(),
            "payment_frequency": resolve_custom_text(request.form, "payment_frequency", "custom_payment_frequency", default="Monthly"),
            "benefits": request.form.get("benefits", "").strip(),
            "offer_date": request.form.get("offer_date", "").strip() or date.today().strftime("%Y-%m-%d"),
            "valid_until": request.form.get("valid_until", "").strip(),
            "terms_and_conditions": request.form.get("terms_and_conditions", "").strip(),
            "authorized_signatory": request.form.get("authorized_signatory", "").strip() or "HR / Authorized Signatory",
        })
        os.makedirs(_get_offer_dir(), exist_ok=True)
        with open(details_path, "w", encoding="utf-8") as f:
            json.dump(details, f, indent=2)

        from app.offer_letters.pdf_generator import generate_offer_letter_pdf
        pdf_name = f"offer_{ol.id}_{uuid.uuid4().hex[:8]}.pdf"
        pdf_full = os.path.join(_get_offer_dir(), pdf_name)
        generate_offer_letter_pdf(details, output_path=pdf_full)
        ol.file_path = pdf_name
        ol.file_name = f"Offer_Letter_{ol.employee.employee_id}.pdf"
        db.session.commit()

        flash("Offer letter updated and PDF regenerated.", "success")
        return redirect(url_for("offer_letters.view", ol_id=ol.id))

    return render_template("offer_letters/edit.html", ol=ol, details=details)
