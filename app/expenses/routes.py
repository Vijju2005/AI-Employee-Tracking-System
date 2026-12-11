"""
EBT System – Enterprise Expense Management, Types, Approvals & Dashboard Routes
"""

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
from app.utils.custom_dropdown import resolve_or_create_lookup
from app.models import (
    Expense, ExpenseType, ExpenseApprovalLog, ExpenseStatus, ExpenseCategory,
    CalendarYear, Employee, UserRole
)
from app.time_utils import utc_now
from app.notifications.service import create_notification, notify_roles

expenses_bp = Blueprint("expenses", __name__, url_prefix="/expenses")

ALLOWED_RECEIPT_EXTS = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_RECEIPT_BYTES = 5 * 1024 * 1024


def _get_receipt_dir():
    """Return safe upload directory for expense receipts."""
    base_dir = os.environ.get("PERSISTENT_UPLOAD_DIR")
    if base_dir and os.path.exists(base_dir):
        target = os.path.join(base_dir, "receipts")
    else:
        target = os.path.join(current_app.instance_path, "uploads", "receipts")
    os.makedirs(target, exist_ok=True)
    return target


def _scoped_employee_ids():
    """Return None if user sees all employees (HR/Admin/SuperAdmin), or list of IDs."""
    if current_user.is_hr_or_admin:
        return None
    emp = current_user.employee
    if not emp:
        return []
    if current_user.role == UserRole.SUPERVISOR:
        direct_ids = [e.id for e in Employee.query.filter_by(manager_id=emp.id).all()]
        if not direct_ids and emp.department_id:
            direct_ids = [
                e.id for e in Employee.query.filter(
                    Employee.department_id == emp.department_id
                ).all()
            ]
        return sorted(set(direct_ids + [emp.id]))
    return [emp.id]


def _can_view_expense(exp):
    scoped_ids = _scoped_employee_ids()
    if scoped_ids is None:
        return True
    return exp.employee_id in scoped_ids


def _can_review_expense(exp):
    if not current_user.is_supervisor_or_above:
        return False
    # Prevent self-approval by non-Admin
    if exp.employee and exp.employee.user_id == current_user.id and not current_user.is_admin:
        return False
    if current_user.is_hr_or_admin:
        return True
    scoped_ids = _scoped_employee_ids() or []
    return exp.employee_id in scoped_ids


def _next_expense_number(year_val):
    prefix = f"EXP-{year_val}-"
    count = Expense.query.filter(Expense.expense_number.like(f"{prefix}%")).count() + 1
    candidate = f"{prefix}{count:04d}"
    while Expense.query.filter_by(expense_number=candidate).first() is not None:
        count += 1
        candidate = f"{prefix}{count:04d}"
    return candidate


def _map_category(slug):
    for member in ExpenseCategory:
        if member.value == slug:
            return member
    return ExpenseCategory.OTHER


# ── Expense Listing ──────────────────────────────────────────────────────────

@expenses_bp.route("/")
@login_required
def index():
    """List Expenses scoped by current user's role with 8 enterprise columns and filters."""
    scoped_ids = _scoped_employee_ids()

    cy_filter = request.args.get("calendar_year", "").strip()
    type_filter = request.args.get("expense_type_id", "").strip()
    status_filter = request.args.get("status", "").strip()
    emp_filter = request.args.get("employee_id", "").strip()
    from_date = request.args.get("from_date", "").strip()
    to_date = request.args.get("to_date", "").strip()
    q = request.args.get("q", "").strip()

    query = Expense.query.join(Employee, Expense.employee_id == Employee.id)
    if scoped_ids is not None:
        query = query.filter(Expense.employee_id.in_(scoped_ids)) if scoped_ids else query.filter(db.literal(False))

    if cy_filter:
        try:
            query = query.filter(Expense.calendar_year_id == int(cy_filter))
        except (ValueError, TypeError):
            pass
    if type_filter:
        try:
            query = query.filter(Expense.expense_type_id == int(type_filter))
        except (ValueError, TypeError):
            pass
    if status_filter:
        for st in ExpenseStatus:
            if st.value == status_filter:
                query = query.filter(Expense.status == st)
                break
    if emp_filter and (scoped_ids is None or int(emp_filter) in scoped_ids):
        try:
            query = query.filter(Expense.employee_id == int(emp_filter))
        except (ValueError, TypeError):
            pass
    if from_date:
        try:
            fd = datetime.strptime(from_date, "%Y-%m-%d").date()
            query = query.filter(Expense.expense_date >= fd)
        except ValueError:
            pass
    if to_date:
        try:
            td = datetime.strptime(to_date, "%Y-%m-%d").date()
            query = query.filter(Expense.expense_date <= td)
        except ValueError:
            pass
    if q:
        query = query.filter(
            db.or_(
                Expense.expense_number.ilike(f"%{q}%"),
                Expense.expense_name.ilike(f"%{q}%"),
                Expense.merchant.ilike(f"%{q}%"),
                Expense.description.ilike(f"%{q}%"),
                Employee.full_name.ilike(f"%{q}%"),
                Employee.employee_id.ilike(f"%{q}%"),
            )
        )

    expenses = query.order_by(Expense.expense_date.desc(), Expense.created_at.desc()).all()
    import calendar
    today = date.today()
    m = today.month - 2
    y = today.year
    if m <= 0:
        m += 12
        y -= 1
    max_day = calendar.monthrange(y, m)[1]
    min_exp_date = date(y, m, min(today.day, max_day))
    calendar_years = CalendarYear.query.order_by(CalendarYear.start_date.desc()).all()
    expense_types = ExpenseType.query.order_by(ExpenseType.name.asc()).all()
    employees = (
        Employee.query.order_by(Employee.full_name).all()
        if scoped_ids is None
        else Employee.query.filter(Employee.id.in_(scoped_ids)).order_by(Employee.full_name).all()
    )

    return render_template(
        "expenses/index.html",
        expenses=expenses,
        calendar_years=calendar_years,
        expense_types=expense_types,
        employees=employees,
    )


# ── Expense Dashboard ────────────────────────────────────────────────────────

@expenses_bp.route("/dashboard")
@login_required
def dashboard():
    """Role-scoped Expense KPIs, status distribution, and recent requests."""
    scoped_ids = _scoped_employee_ids()
    query = Expense.query
    if scoped_ids is not None:
        query = query.filter(Expense.employee_id.in_(scoped_ids)) if scoped_ids else query.filter(db.literal(False))

    all_exps = query.order_by(Expense.created_at.desc()).all()
    total_count = len(all_exps)
    pending_count = sum(1 for e in all_exps if e.status == ExpenseStatus.PENDING)
    approved_count = sum(1 for e in all_exps if e.status in (ExpenseStatus.APPROVED, ExpenseStatus.REIMBURSED))
    rejected_count = sum(1 for e in all_exps if e.status == ExpenseStatus.REJECTED)
    total_requested = sum(e.amount or 0.0 for e in all_exps)
    total_approved = sum(
        (e.approved_amount if e.approved_amount is not None else (e.amount if e.status in (ExpenseStatus.APPROVED, ExpenseStatus.REIMBURSED) else 0.0))
        for e in all_exps
        if e.status in (ExpenseStatus.APPROVED, ExpenseStatus.REIMBURSED)
    )

    by_type = {}
    for e in all_exps:
        tname = e.display_type
        entry = by_type.setdefault(tname, {"name": tname, "count": 0, "requested": 0.0, "approved": 0.0})
        entry["count"] += 1
        entry["requested"] += e.amount or 0.0
        if e.status in (ExpenseStatus.APPROVED, ExpenseStatus.REIMBURSED):
            entry["approved"] += e.approved_amount if e.approved_amount is not None else (e.amount or 0.0)

    return render_template(
        "expenses/dashboard.html",
        total_count=total_count,
        pending_count=pending_count,
        approved_count=approved_count,
        rejected_count=rejected_count,
        total_requested=total_requested,
        total_approved=total_approved,
        type_breakdown=sorted(by_type.values(), key=lambda x: x["requested"], reverse=True),
        recent_expenses=all_exps[:8],
    )


# ── Submit Expense ───────────────────────────────────────────────────────────

@expenses_bp.route("/submit", methods=["GET", "POST"])
@login_required
def submit_expense():
    """Submit a new Employee Expense claim with receipt upload validation."""
    if ExpenseType.query.count() == 0:
        from app.expenses.seeder import seed_default_expense_types
        seed_default_expense_types()
    import calendar
    today = date.today()
    m = today.month - 2
    y = today.year
    if m <= 0:
        m += 12
        y -= 1
    max_day = calendar.monthrange(y, m)[1]
    min_exp_date = date(y, m, min(today.day, max_day))
    calendar_years = CalendarYear.query.order_by(CalendarYear.start_date.desc()).all()
    default_cy = (
        CalendarYear.get_calendar_year_for_date(today)
        or CalendarYear.query.filter_by(is_active=True).order_by(CalendarYear.start_date.desc()).first()
    )
    expense_types = ExpenseType.query.filter_by(is_active=True).order_by(ExpenseType.name.asc()).all()
    employees = Employee.query.order_by(Employee.full_name.asc()).all() if current_user.is_hr_or_admin else []

    if request.method == "POST":
        target_emp = current_user.employee
        if current_user.is_hr_or_admin and request.form.get("employee_id"):
            try:
                target_emp = db.session.get(Employee, int(request.form.get("employee_id")))
            except (ValueError, TypeError):
                target_emp = None

        if not target_emp:
            flash("An employee profile is required to submit an expense claim.", "danger")
            return redirect(url_for("expenses.submit_expense"))

        expense_name = request.form.get("expense_name", "").strip()
        try:
            resolved_exp_type_id = resolve_or_create_lookup(
                request.form,
                "expense_type_id",
                "custom_expense_type",
                ExpenseType,
                extra_defaults={"category_slug": "other"},
            )
        except ValueError as ve:
            flash(str(ve), "danger")
            return redirect(url_for("expenses.submit_expense"))
        exp_type_id = str(resolved_exp_type_id) if resolved_exp_type_id else ""
        cy_id = request.form.get("calendar_year_id", "").strip()
        amount_raw = request.form.get("amount", "").strip()
        date_raw = request.form.get("expense_date", "").strip()
        merchant = request.form.get("merchant", "").strip()
        description = request.form.get("description", "").strip()

        if not expense_name or not exp_type_id or not amount_raw or not date_raw:
            flash("Expense Name, Expense Type, Amount, and Date are required.", "danger")
            return redirect(url_for("expenses.submit_expense"))

        try:
            exp_type = db.session.get(ExpenseType, int(exp_type_id))
        except (ValueError, TypeError):
            exp_type = None
        if not exp_type or not exp_type.is_active:
            flash("Please select a valid active Expense Type.", "danger")
            return redirect(url_for("expenses.submit_expense"))

        try:
            amount_val = float(amount_raw)
        except ValueError:
            amount_val = -1
        if amount_val <= 0:
            flash("Expense amount must be greater than zero.", "danger")
            return redirect(url_for("expenses.submit_expense"))

        try:
            exp_date = datetime.strptime(date_raw, "%Y-%m-%d").date()
        except ValueError:
            flash("Invalid Expense Date format.", "danger")
            return redirect(url_for("expenses.submit_expense"))

        cy_obj = None
        if cy_id:
            try:
                cy_obj = db.session.get(CalendarYear, int(cy_id))
            except (ValueError, TypeError):
                cy_obj = None
        if not cy_obj:
            cy_obj = CalendarYear.query.filter(
                CalendarYear.start_date <= exp_date,
                CalendarYear.end_date >= exp_date,
            ).first() or default_cy

        # Handle receipt file validation & storage
        receipt_path = None
        receipt_filename = None
        receipt_file = request.files.get("receipt")
        if receipt_file and receipt_file.filename:
            orig_name = secure_filename(receipt_file.filename)
            _, ext = os.path.splitext(orig_name.lower())
            if ext not in ALLOWED_RECEIPT_EXTS:
                flash("Receipt must be a PDF, JPG, JPEG, or PNG file.", "danger")
                return redirect(url_for("expenses.submit_expense"))

            receipt_file.seek(0, os.SEEK_END)
            size_bytes = receipt_file.tell()
            receipt_file.seek(0)
            if size_bytes > MAX_RECEIPT_BYTES:
                flash("Receipt file exceeds the 5 MB limit.", "danger")
                return redirect(url_for("expenses.submit_expense"))

            stored_name = f"exp_{uuid.uuid4().hex[:12]}{ext}"
            save_dir = _get_receipt_dir()
            receipt_file.save(os.path.join(save_dir, stored_name))
            receipt_path = stored_name
            receipt_filename = orig_name

        if exp_date < min_exp_date or exp_date > today:
            flash(
                f"Expense Date must be between {min_exp_date.strftime('%Y-%m-%d')} and {today.strftime('%Y-%m-%d')} (within the previous two calendar months and not in the future).",
                "danger",
            )
            return redirect(url_for("expenses.submit_expense"))

        if cy_id and cy_obj and not (cy_obj.start_date <= exp_date <= cy_obj.end_date):
            flash("Selected Calendar Year does not match the Expense Date.", "danger")
            return redirect(url_for("expenses.submit_expense"))
        if not cy_obj:
            flash("No configured Calendar Year covers the selected Expense Date.", "danger")
            return redirect(url_for("expenses.submit_expense"))

        exp_num = _next_expense_number(exp_date.year)
        exp = Expense(
            expense_number=exp_num,
            employee_id=target_emp.id,
            expense_name=expense_name,
            calendar_year_id=cy_obj.id if cy_obj else None,
            expense_type_id=exp_type.id,
            category=_map_category(exp_type.category_slug),
            amount=round(amount_val, 2),
            approved_amount=None,
            expense_date=exp_date,
            merchant=merchant or None,
            description=description or None,
            receipt_path=receipt_path,
            receipt_filename=receipt_filename,
            status=ExpenseStatus.PENDING,
            submitted_at=utc_now(),
        )
        db.session.add(exp)
        db.session.flush()

        log = ExpenseApprovalLog(
            expense_id=exp.id,
            actor_user_id=current_user.id,
            action="submitted",
            previous_status=None,
            new_status=ExpenseStatus.PENDING.value,
            requested_amount=exp.amount,
            remarks=f"Submitted by {current_user.username}",
        )
        db.session.add(log)
        db.session.commit()

        # Notify reviewers (Manager + HR + Admin) without failing the submission if notification hits warning
        try:
            detail_link = url_for("expenses.approvals_queue")
            if target_emp.manager and target_emp.manager.user_id:
                create_notification(
                    user_id=target_emp.manager.user_id,
                    title=f"New Expense Claim: {exp.expense_number}",
                    message=f"{target_emp.full_name} submitted '{exp.display_name}' for INR {exp.amount:,.2f}.",
                    category="expense",
                    link_url=detail_link,
                    dedup_key=f"exp_sub_{exp.id}_mgr",
                )
            notify_roles(
                [UserRole.ADMIN, UserRole.HR],
                title=f"Expense Pending Approval: {exp.expense_number}",
                message=f"{target_emp.full_name} submitted '{exp.display_name}' ({exp.display_type}) — INR {exp.amount:,.2f}.",
                category="expense",
                link_url=detail_link,
                dedup_prefix=f"exp_sub_{exp.id}",
                exclude_user_id=current_user.id,
            )
        except Exception:
            pass

        flash(f"Expense '{exp.expense_number}' submitted successfully for approval.", "success")
        return redirect(url_for("expenses.index"))

    return render_template(
        "expenses/submit.html",
        calendar_years=calendar_years,
        default_cy=default_cy,
        expense_types=expense_types,
        employees=employees,
        today_str=today.isoformat(),
        min_date_str=min_exp_date.isoformat(),
        max_date_str=today.isoformat(),
    )


# ── Detail & Receipt Download ────────────────────────────────────────────────

@expenses_bp.route("/<int:exp_id>")
@login_required
def detail(exp_id):
    exp = db.session.get(Expense, exp_id)
    if not exp:
        abort(404)
    if not _can_view_expense(exp):
        abort(403)
    logs = exp.approval_logs.order_by(ExpenseApprovalLog.created_at.desc()).all()
    return render_template(
        "expenses/detail.html",
        exp=exp,
        logs=logs,
        can_review=_can_review_expense(exp),
    )


@expenses_bp.route("/<int:exp_id>/receipt")
@login_required
def download_receipt(exp_id):
    exp = db.session.get(Expense, exp_id)
    if not exp:
        abort(404)
    if not _can_view_expense(exp):
        abort(403)
    if not exp.receipt_path:
        flash("No receipt attached to this expense.", "warning")
        return redirect(url_for("expenses.detail", exp_id=exp.id))
    safe_dir = _get_receipt_dir()
    safe_name = os.path.basename(exp.receipt_path)
    return send_from_directory(
        safe_dir,
        safe_name,
        as_attachment=True,
        download_name=exp.receipt_filename or safe_name,
    )


# ── Expense Approval Queue & Actions ─────────────────────────────────────────

@expenses_bp.route("/approvals")
@login_required
def approvals_queue():
    """Supervisor / HR / Admin Expense Approval Management Page."""
    if not current_user.is_supervisor_or_above:
        abort(403)

    tab = request.args.get("tab", "pending").strip().lower()
    scoped_ids = _scoped_employee_ids()

    query = Expense.query.join(Employee, Expense.employee_id == Employee.id)
    if scoped_ids is not None:
        query = query.filter(Expense.employee_id.in_(scoped_ids)) if scoped_ids else query.filter(db.literal(False))

    if tab in ("pending", "approved", "rejected", "reimbursed"):
        for st in ExpenseStatus:
            if st.value == tab:
                query = query.filter(Expense.status == st)
                break

    items = query.order_by(Expense.created_at.desc()).all()

    base_count_q = Expense.query
    if scoped_ids is not None:
        base_count_q = base_count_q.filter(Expense.employee_id.in_(scoped_ids)) if scoped_ids else base_count_q.filter(db.literal(False))

    counts = {
        "pending": base_count_q.filter_by(status=ExpenseStatus.PENDING).count(),
        "approved": base_count_q.filter_by(status=ExpenseStatus.APPROVED).count(),
        "rejected": base_count_q.filter_by(status=ExpenseStatus.REJECTED).count(),
        "all": base_count_q.count(),
    }

    return render_template("expenses/approvals.html", expenses=items, tab=tab, counts=counts)


@expenses_bp.route("/<int:exp_id>/approve", methods=["POST"])
@login_required
def approve_expense(exp_id):
    exp = db.session.get(Expense, exp_id)
    if not exp:
        abort(404)
    if not _can_review_expense(exp):
        abort(403)

    if exp.status != ExpenseStatus.PENDING:
        flash(f"Expense {exp.expense_number} has already been processed ({exp.status.value}).", "warning")
        return redirect(request.form.get("next") or url_for("expenses.approvals_queue"))

    approved_raw = request.form.get("approved_amount", "").strip()
    notes = request.form.get("approval_notes", "").strip()

    if approved_raw:
        try:
            approved_val = float(approved_raw)
        except ValueError:
            approved_val = -1
        if approved_val <= 0:
            flash("Approved amount must be greater than zero.", "danger")
            return redirect(request.form.get("next") or url_for("expenses.approvals_queue"))
    else:
        approved_val = exp.amount

    prev_status = exp.status.value
    exp.status = ExpenseStatus.APPROVED
    exp.approved_amount = round(approved_val, 2)
    exp.approved_by_id = current_user.id
    exp.approved_at = utc_now()
    exp.approval_notes = notes or None

    db.session.add(
        ExpenseApprovalLog(
            expense_id=exp.id,
            actor_user_id=current_user.id,
            action="approved",
            previous_status=prev_status,
            new_status=ExpenseStatus.APPROVED.value,
            requested_amount=exp.amount,
            approved_amount=exp.approved_amount,
            remarks=notes or "Approved",
        )
    )
    db.session.commit()

    if exp.employee and exp.employee.user_id:
        create_notification(
            user_id=exp.employee.user_id,
            title=f"Expense Approved: {exp.expense_number}",
            message=f"Your expense '{exp.display_name}' was approved for INR {exp.approved_amount:,.2f}.",
            category="expense",
            link_url=url_for("expenses.detail", exp_id=exp.id),
            dedup_key=f"exp_dec_{exp.id}_approved",
        )

    flash(f"Expense {exp.expense_number} approved for INR {exp.approved_amount:,.2f}.", "success")
    return redirect(request.form.get("next") or url_for("expenses.approvals_queue"))


@expenses_bp.route("/<int:exp_id>/reject", methods=["POST"])
@login_required
def reject_expense(exp_id):
    exp = db.session.get(Expense, exp_id)
    if not exp:
        abort(404)
    if not _can_review_expense(exp):
        abort(403)

    if exp.status != ExpenseStatus.PENDING:
        flash(f"Expense {exp.expense_number} has already been processed ({exp.status.value}).", "warning")
        return redirect(request.form.get("next") or url_for("expenses.approvals_queue"))

    reason = request.form.get("rejection_reason", "").strip()
    if not reason:
        flash("A rejection reason is required when rejecting an expense claim.", "danger")
        return redirect(request.form.get("next") or url_for("expenses.approvals_queue"))

    prev_status = exp.status.value
    exp.status = ExpenseStatus.REJECTED
    exp.approved_amount = 0.0
    exp.approved_by_id = current_user.id
    exp.approved_at = utc_now()
    exp.rejection_reason = reason

    db.session.add(
        ExpenseApprovalLog(
            expense_id=exp.id,
            actor_user_id=current_user.id,
            action="rejected",
            previous_status=prev_status,
            new_status=ExpenseStatus.REJECTED.value,
            requested_amount=exp.amount,
            approved_amount=0.0,
            remarks=reason,
        )
    )
    db.session.commit()

    if exp.employee and exp.employee.user_id:
        create_notification(
            user_id=exp.employee.user_id,
            title=f"Expense Rejected: {exp.expense_number}",
            message=f"Your expense '{exp.display_name}' was rejected. Reason: {reason}",
            category="expense",
            link_url=url_for("expenses.detail", exp_id=exp.id),
            dedup_key=f"exp_dec_{exp.id}_rejected",
        )

    flash(f"Expense {exp.expense_number} rejected.", "info")
    return redirect(request.form.get("next") or url_for("expenses.approvals_queue"))


# ── Expense Types Management (Settings Sub-module) ───────────────────────────

@expenses_bp.route("/types")
@login_required
def expense_types_list():
    """Manage Expense Types under Settings (HR / Admin / Super Admin only)."""
    if not current_user.is_hr_or_admin:
        abort(403)
    if ExpenseType.query.count() == 0:
        from app.expenses.seeder import seed_default_expense_types
        seed_default_expense_types()
    types = ExpenseType.query.order_by(ExpenseType.name.asc()).all()
    categories = [(c.value, c.value.replace("_", " ").title()) for c in ExpenseCategory]
    return render_template("expenses/types.html", expense_types=types, categories=categories)


@expenses_bp.route("/types/save", methods=["POST"])
@login_required
def save_expense_type():
    if not current_user.is_hr_or_admin:
        abort(403)

    type_id = request.form.get("type_id", "").strip()
    name = request.form.get("name", "").strip()
    code = request.form.get("code", "").strip().upper() or None
    description = request.form.get("description", "").strip()
    category_slug = request.form.get("category_slug", "other").strip()
    max_limit_raw = request.form.get("max_limit", "").strip()
    requires_receipt = request.form.get("requires_receipt") == "on"

    if not name:
        flash("Expense Type name is required.", "danger")
        return redirect(url_for("expenses.expense_types_list"))

    max_limit = None
    if max_limit_raw:
        try:
            max_limit = float(max_limit_raw)
        except ValueError:
            flash("Max limit must be a valid number.", "danger")
            return redirect(url_for("expenses.expense_types_list"))

    existing_same = ExpenseType.query.filter(db.func.lower(ExpenseType.name) == name.lower()).first()

    if type_id:
        et = db.session.get(ExpenseType, int(type_id))
        if not et:
            flash("Expense Type not found.", "danger")
            return redirect(url_for("expenses.expense_types_list"))
        if existing_same and existing_same.id != et.id:
            flash(f"Expense Type '{name}' already exists.", "danger")
            return redirect(url_for("expenses.expense_types_list"))
        et.name = name
        et.code = code
        et.description = description
        et.category_slug = category_slug
        et.max_limit = max_limit
        et.requires_receipt = requires_receipt
        db.session.commit()
        flash(f"Expense Type '{et.name}' updated.", "success")
    else:
        if existing_same:
            flash(f"Expense Type '{name}' already exists.", "danger")
            return redirect(url_for("expenses.expense_types_list"))
        et = ExpenseType(
            name=name,
            code=code,
            description=description,
            category_slug=category_slug,
            max_limit=max_limit,
            requires_receipt=requires_receipt,
            is_active=True,
        )
        db.session.add(et)
        db.session.commit()
        flash(f"Expense Type '{et.name}' created.", "success")

    return redirect(url_for("expenses.expense_types_list"))


@expenses_bp.route("/types/<int:type_id>/toggle", methods=["POST"])
@login_required
def toggle_expense_type(type_id):
    if not current_user.is_hr_or_admin:
        abort(403)
    et = db.session.get(ExpenseType, type_id)
    if not et:
        flash("Expense Type not found.", "danger")
        return redirect(url_for("expenses.expense_types_list"))
    et.is_active = not et.is_active
    db.session.commit()
    flash(f"Expense Type '{et.name}' is now {'Active' if et.is_active else 'Inactive'}.", "success")
    return redirect(url_for("expenses.expense_types_list"))
