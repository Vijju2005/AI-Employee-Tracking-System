"""
HRMS360 – Offer Letter Management Routes
Admin/HR: Create, upload, issue, and track offer letters.
Employee: View, download, and accept own offer letters only.
"""

import os
import uuid
from datetime import datetime
from werkzeug.utils import secure_filename
from flask import (
    Blueprint, render_template, redirect, url_for, flash, request,
    abort, current_app, send_from_directory
)
from flask_login import login_required, current_user

from app.extensions import db
from app.models import OfferLetter, Employee, UserRole
from app.notifications.service import create_notification, notify_roles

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
        position = request.form.get("position", "").strip()
        dept_name = request.form.get("department_name", "").strip()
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

        if emp.user_id:
            create_notification(
                user_id=emp.user_id,
                title=f"New Offer Letter: {ol.title}",
                message=f"Your offer letter for {ol.position} has been issued.",
                category="system",
                link_url=url_for("offer_letters.view", ol_id=ol.id),
                dedup_key=f"ol_issued_{ol.id}",
            )

        flash(f"Offer Letter '{ol.title}' issued to {emp.full_name}.", "success")
        return redirect(url_for("offer_letters.index"))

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
