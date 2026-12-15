"""
EBT System — Super Admin Blueprint
Enterprise SaaS Administration:
- Multi-tenant Super Admin Dashboard & KPIs
- Companies Management (create, view, edit, suspend, activate)
- Packages Management (tier configuration, limits, monthly/yearly pricing)
- Subscriptions Management (tenant subscriptions, renewal, status tracking)
"""

from functools import wraps
from app.utils.custom_dropdown import resolve_custom_text
import io
from datetime import datetime, timedelta, timezone
from flask import Blueprint, render_template, redirect, url_for, flash, request, abort, send_file
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash

from app.extensions import db
from app.models import (
    Company, Package, Subscription, User, Employee, UserRole,
    CompanyLocation
)

superadmin_bp = Blueprint("superadmin", __name__, url_prefix="/superadmin")


def superadmin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_superadmin:
            flash("Super Administrator privileges required.", "danger")
            abort(403)
        return f(*args, **kwargs)
    return decorated


# ── Super Admin Dashboard ──────────────────────────────────────────────────────

@superadmin_bp.route("/")
@superadmin_bp.route("/dashboard")
@login_required
@superadmin_required
def dashboard():
    from app.models import Employee, Department, Attendance, LeaveRequest, LeaveStatus, Payslip
    from app.time_utils import local_today

    total_companies = Company.query.count()
    active_companies = Company.query.filter_by(status="active").count()
    total_packages = Package.query.count()
    active_subscriptions = Subscription.query.filter_by(status="active").count()
    total_users = User.query.count()
    total_revenue = db.session.query(db.func.coalesce(db.func.sum(Subscription.amount), 0.0)).filter(
        Subscription.status == "active"
    ).scalar()

    total_employees = Employee.query.count()
    total_admins = User.query.filter_by(role=UserRole.ADMIN).count()
    total_hrs = User.query.filter_by(role=UserRole.HR).count()
    total_supervisors = User.query.filter_by(role=UserRole.SUPERVISOR).count()
    active_users = User.query.filter_by(is_active=True).count()
    inactive_users = User.query.filter_by(is_active=False).count()
    total_departments = Department.query.count()
    today_attendance_count = Attendance.query.filter_by(date=local_today()).count()
    pending_leaves_count = LeaveRequest.query.filter_by(status=LeaveStatus.PENDING).count()
    total_payslips = Payslip.query.count()
    total_payroll_net = db.session.query(db.func.coalesce(db.func.sum(Payslip.net_salary), 0.0)).scalar()
    recent_activities = []

    recent_companies = Company.query.order_by(Company.id.desc()).limit(6).all()
    recent_subscriptions = Subscription.query.order_by(Subscription.id.desc()).limit(6).all()

    return render_template(
        "superadmin/dashboard.html",
        total_companies=total_companies,
        active_companies=active_companies,
        total_packages=total_packages,
        active_subscriptions=active_subscriptions,
        total_users=total_users,
        total_revenue=total_revenue,
        total_employees=total_employees,
        total_admins=total_admins,
        total_hrs=total_hrs,
        total_supervisors=total_supervisors,
        active_users=active_users,
        inactive_users=inactive_users,
        total_departments=total_departments,
        today_attendance_count=today_attendance_count,
        pending_leaves_count=pending_leaves_count,
        total_payslips=total_payslips,
        total_payroll_net=total_payroll_net,
        recent_activities=recent_activities,
        recent_companies=recent_companies,
        recent_subscriptions=recent_subscriptions,
    )


# ── Companies Management ───────────────────────────────────────────────────────

@superadmin_bp.route("/companies")
@login_required
@superadmin_required
def companies_list():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    plan_filter = request.args.get("plan_id", type=int)

    query = Company.query
    if q:
        query = query.filter(
            db.or_(
                Company.name.ilike(f"%{q}%"),
                Company.code.ilike(f"%{q}%"),
                Company.email.ilike(f"%{q}%"),
                Company.registration_number.ilike(f"%{q}%"),
                Company.country.ilike(f"%{q}%"),
            )
        )
    if status:
        query = query.filter(Company.status == status)
    if plan_filter:
        query = query.filter(Company.package_id == plan_filter)

    page = request.args.get("page", 1, type=int)
    pagination = query.order_by(Company.id.desc()).paginate(page=page, per_page=15, error_out=False)
    packages = Package.query.filter_by(is_active=True).all()

    # Pre-gather latest active subscription expiry per company
    company_expiries = {}
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for c in pagination.items:
        latest_sub = Subscription.query.filter_by(company_id=c.id).order_by(Subscription.id.desc()).first()
        company_expiries[c.id] = latest_sub.expires_at if latest_sub else None

    # Counts
    total_companies = Company.query.count()
    active_count = Company.query.filter_by(status="active").count()
    suspended_count = Company.query.filter_by(status="suspended").count()
    archived_count = Company.query.filter_by(status="archived").count()

    return render_template(
        "superadmin/companies.html",
        pagination=pagination,
        companies=pagination.items,
        packages=packages,
        company_expiries=company_expiries,
        search_q=q,
        status_filter=status,
        plan_filter=plan_filter,
        total_companies=total_companies,
        active_count=active_count,
        suspended_count=suspended_count,
        archived_count=archived_count,
        now=now,
    )


@superadmin_bp.route("/companies/create", methods=["GET", "POST"])
@superadmin_bp.route("/companies/add", methods=["POST"])
@login_required
@superadmin_required
def company_create():
    packages = Package.query.filter_by(is_active=True).all()
    if request.method == "GET":
        return render_template("superadmin/company_form.html", company=None, packages=packages)

    # POST: Handle Add Company
    return _save_company(company=None)


@superadmin_bp.route("/companies/<int:company_id>/edit", methods=["GET", "POST"])
@login_required
@superadmin_required
def company_edit(company_id):
    company = db.session.get(Company, company_id)
    if not company:
        abort(404)
    packages = Package.query.filter_by(is_active=True).all()
    if request.method == "GET":
        return render_template("superadmin/company_form.html", company=company, packages=packages)

    # POST: Handle Edit Company
    return _save_company(company=company)


def _save_company(company=None):
    from app.employees.routes import get_upload_dir
    is_edit = company is not None

    name = request.form.get("name", "").strip()
    code = request.form.get("code", "").strip().upper()
    reg_no = request.form.get("registration_number", "").strip()
    gstin = request.form.get("gstin", "").strip().upper()
    pan = request.form.get("pan", "").strip().upper()
    try:
        industry = resolve_custom_text(request.form, "industry", "custom_industry", default="") or ""
        country = resolve_custom_text(request.form, "country", "custom_country", default="India") or "India"
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(request.url)
    website = request.form.get("website", "").strip()
    email = request.form.get("email", "").strip().lower()
    phone = request.form.get("phone", "").strip()
    address = request.form.get("address", "").strip()
    state = request.form.get("state", "").strip()
    city = request.form.get("city", "").strip()
    pincode = request.form.get("pincode", "").strip()
    package_id = request.form.get("package_id", type=int)
    emp_limit = request.form.get("employee_limit", type=int)
    user_limit = request.form.get("user_limit", type=int)
    sub_start_str = request.form.get("subscription_start", "").strip()
    sub_end_str = request.form.get("subscription_end", "").strip()

    # Initial admin fields (for new company)
    admin_name = request.form.get("admin_name", "").strip()
    admin_email = request.form.get("admin_email", "").strip().lower()
    admin_phone = request.form.get("admin_mobile", "").strip()

    # Validations
    if not name or not code or not email:
        flash("Company Name, Unique Code, and Official Email are required.", "danger")
        return render_template("superadmin/company_form.html", company=company, packages=Package.query.filter_by(is_active=True).all())

    # Unique code check
    existing_code = Company.query.filter_by(code=code).first()
    if existing_code and (not is_edit or existing_code.id != company.id):
        flash(f"Company Code '{code}' is already assigned to another organization.", "danger")
        return render_template("superadmin/company_form.html", company=company, packages=Package.query.filter_by(is_active=True).all())

    # Date range validation
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    sub_start = now
    sub_end = now + timedelta(days=365)
    if sub_start_str:
        try:
            sub_start = datetime.strptime(sub_start_str, "%Y-%m-%d")
        except ValueError:
            pass
    if sub_end_str:
        try:
            sub_end = datetime.strptime(sub_end_str, "%Y-%m-%d")
        except ValueError:
            pass

    if sub_end < sub_start:
        flash("Subscription End Date cannot precede Start Date.", "danger")
        return render_template("superadmin/company_form.html", company=company, packages=Package.query.filter_by(is_active=True).all())

    # Logo upload handling
    logo_filename = company.logo if is_edit else None
    logo_file = request.files.get("logo")
    if logo_file and logo_file.filename:
        sec_name = secure_filename(logo_file.filename)
        ext = os.path.splitext(sec_name)[1].lower()
        if ext in [".png", ".jpg", ".jpeg", ".svg", ".webp"]:
            import uuid
            new_logo_name = f"logo_{code}_{uuid.uuid4().hex[:6]}{ext}"
            try:
                upload_dir = get_upload_dir("avatars")
                logo_file.save(os.path.join(upload_dir, new_logo_name))
                logo_filename = new_logo_name
            except Exception as e:
                flash(f"Logo upload warning: {str(e)}", "warning")

    if not is_edit:
        company = Company()
        db.session.add(company)
        company.status = "active"

    company.name = name
    company.code = code
    company.registration_number = reg_no or None
    company.gstin = gstin or None
    company.pan = pan or None
    company.industry = industry or None
    company.website = website or None
    company.email = email
    company.phone = phone or None
    company.address = address or None
    company.country = country or "India"
    company.state = state or None
    company.city = city or None
    company.pincode = pincode or None
    company.package_id = package_id or None
    company.employee_limit = emp_limit or (Package.query.get(package_id).max_employees if package_id else None)
    company.user_limit = user_limit or (Package.query.get(package_id).max_users if package_id else None)
    if logo_filename:
        company.logo = logo_filename

    db.session.flush()

    # If new company or updated package, ensure active subscription
    if package_id and (not is_edit or not company.subscriptions.first()):
        pkg = db.session.get(Package, package_id)
        if pkg:
            sub = Subscription(
                company_id=company.id,
                package_id=pkg.id,
                billing_cycle="monthly",
                amount=pkg.price_per_month,
                status="active",
                starts_at=sub_start,
                expires_at=sub_end,
            )
            db.session.add(sub)

    # Initial admin creation if provided for new company
    if not is_edit and admin_email:
        existing_user = User.query.filter((User.username == admin_email) | (User.email == admin_email)).first()
        if not existing_user:
            uname = admin_email.split("@")[0] + f"_{company.code.lower()}"
            admin_user = User(
                username=uname,
                email=admin_email,
                password_hash=generate_password_hash("Admin@123"),
                role=UserRole.ADMIN,
                company_id=company.id,
                is_active=True,
                is_verified=True,
            )
            db.session.add(admin_user)
            db.session.flush()

            # Create employee record for this admin
            emp = Employee(
                employee_id=f"EMP_{company.code}_001",
                full_name=admin_name or name + " Admin",
                email=admin_email,
                phone=admin_phone or phone,
                company_name=company.name,
                designation="Administrator",
                user_id=admin_user.id,
            )
            db.session.add(emp)

    db.session.commit()

    action_label = "updated" if is_edit else "created"
    flash(f"Company '{name}' ({code}) {action_label} successfully.", "success")

    if request.form.get("action") == "save_and_add":
        return redirect(url_for("superadmin.company_create"))
    return redirect(url_for("superadmin.company_view", company_id=company.id))


@superadmin_bp.route("/companies/<int:company_id>/view")
@login_required
@superadmin_required
def company_view(company_id):
    company = db.session.get(Company, company_id)
    if not company:
        abort(404)

    # Stats
    employee_count = Employee.query.filter_by(company_name=company.name).count()
    user_count = User.query.filter_by(company_id=company.id).count()
    subscriptions = Subscription.query.filter_by(company_id=company.id).order_by(Subscription.id.desc()).all()
    active_sub = Subscription.query.filter_by(company_id=company.id, status="active").order_by(Subscription.id.desc()).first()
    locations = CompanyLocation.query.filter_by(company_id=company.id).order_by(CompanyLocation.is_headquarters.desc(), CompanyLocation.id.asc()).all()
    packages = Package.query.filter_by(is_active=True).all()

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    return render_template(
        "superadmin/company_detail.html",
        company=company,
        employee_count=employee_count,
        user_count=user_count,
        subscriptions=subscriptions,
        active_sub=active_sub,
        locations=locations,
        packages=packages,
        now=now,
    )


@superadmin_bp.route("/companies/<int:company_id>/locations/add", methods=["POST"])
@login_required
@superadmin_required
def company_location_add(company_id):
    company = db.session.get(Company, company_id)
    if not company:
        abort(404)

    loc_name = request.form.get("location_name", "").strip()
    address = request.form.get("address", "").strip()
    city = request.form.get("city", "").strip()
    state = request.form.get("state", "").strip()
    try:
        country = resolve_custom_text(request.form, "country", "custom_country", default="India") or "India"
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("superadmin.company_detail", company_id=company_id))
    pincode = request.form.get("pincode", "").strip()
    phone = request.form.get("phone", "").strip()
    email = request.form.get("email", "").strip()
    is_hq = bool(request.form.get("is_headquarters"))

    if not loc_name:
        flash("Location name is required.", "danger")
        return redirect(url_for("superadmin.company_view", company_id=company.id))

    if is_hq:
        # Unset existing HQ
        CompanyLocation.query.filter_by(company_id=company.id, is_headquarters=True).update({"is_headquarters": False})

    loc = CompanyLocation(
        company_id=company.id,
        location_name=loc_name,
        address=address or None,
        city=city or None,
        state=state or None,
        country=country or "India",
        pincode=pincode or None,
        phone=phone or None,
        email=email or None,
        is_headquarters=is_hq,
    )
    db.session.add(loc)
    db.session.commit()
    flash(f"Location '{loc_name}' added to {company.name}.", "success")
    return redirect(url_for("superadmin.company_view", company_id=company.id))


@superadmin_bp.route("/companies/<int:company_id>/locations/<int:loc_id>/delete", methods=["POST"])
@login_required
@superadmin_required
def company_location_delete(company_id, loc_id):
    loc = db.session.get(CompanyLocation, loc_id)
    if not loc or loc.company_id != company_id:
        abort(404)
    name = loc.location_name
    db.session.delete(loc)
    db.session.commit()
    flash(f"Location '{name}' removed.", "info")
    return redirect(url_for("superadmin.company_view", company_id=company_id))


@superadmin_bp.route("/companies/<int:company_id>/toggle-status", methods=["POST"])
@login_required
@superadmin_required
def company_toggle_status(company_id):
    company = db.session.get(Company, company_id)
    if not company:
        abort(404)
    company.status = "suspended" if company.status == "active" else "active"
    db.session.commit()
    flash(f"Company '{company.name}' status updated to {company.status.upper()}.", "info")
    # Redirect back to caller (view or list)
    ref = request.referrer
    if ref and f"/companies/{company_id}/view" in ref:
        return redirect(url_for("superadmin.company_view", company_id=company.id))
    return redirect(url_for("superadmin.companies_list"))


@superadmin_bp.route("/companies/<int:company_id>/archive", methods=["POST"])
@login_required
@superadmin_required
def company_archive(company_id):
    company = db.session.get(Company, company_id)
    if not company:
        abort(404)
    company.status = "archived" if company.status != "archived" else "active"
    db.session.commit()
    state_str = "Archived" if company.status == "archived" else "Restored to Active"
    flash(f"Company '{company.name}' has been {state_str}.", "info")
    return redirect(url_for("superadmin.companies_list"))


@superadmin_bp.route("/companies/<int:company_id>/delete", methods=["POST"])
@login_required
@superadmin_required
def company_delete(company_id):
    company = db.session.get(Company, company_id)
    if not company:
        abort(404)

    # Check dependent records
    user_count = User.query.filter_by(company_id=company.id).count()
    emp_count = Employee.query.filter_by(company_name=company.name).count()
    sub_count = Subscription.query.filter_by(company_id=company.id).count()

    if user_count > 0 or emp_count > 0 or sub_count > 0:
        flash(
            f"Cannot delete company '{company.name}' because it has {user_count} user(s), "
            f"{emp_count} employee(s), and {sub_count} subscription record(s). "
            f"Please suspend or archive the company instead to preserve operational data.",
            "danger"
        )
        return redirect(url_for("superadmin.companies_list"))

    db.session.delete(company)
    db.session.commit()
    flash(f"Company '{company.name}' deleted successfully.", "success")
    return redirect(url_for("superadmin.companies_list"))


@superadmin_bp.route("/companies/export/excel")
@login_required
@superadmin_required
def companies_export_excel():
    """Export companies directory to formatted Excel (.xlsx) spreadsheet."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    companies = Company.query.order_by(Company.id.asc()).all()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Companies Directory"

    # Styling
    navy_fill = PatternFill(start_color="0B192C", end_color="0B192C", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    align_center = Alignment(horizontal="center", vertical="center")
    align_left = Alignment(horizontal="left", vertical="center")
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    headers = [
        "Company ID", "Company Name", "Code", "Reg. Number", "Official Email",
        "Phone", "Country", "State", "City", "Subscription Plan",
        "Status", "Registered Date"
    ]
    ws.append(headers)

    for col_num in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_num)
        cell.fill = navy_fill
        cell.font = header_font
        cell.alignment = align_center

    for c in companies:
        pkg_name = c.package.name if c.package else "None"
        created_str = c.created_at.strftime("%Y-%m-%d") if c.created_at else "—"
        row_data = [
            f"CMP-{c.id:04d}",
            c.name,
            c.code,
            c.registration_number or "—",
            c.email,
            c.phone or "—",
            c.country or "India",
            c.state or "—",
            c.city or "—",
            pkg_name,
            c.status.upper(),
            created_str,
        ]
        ws.append(row_data)

    # Format cells & column widths
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=len(headers)):
        for cell in row:
            cell.border = thin_border
            cell.alignment = align_left

    for col in ws.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = openpyxl.utils.get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    filename = f"HRMS360_Companies_Export_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=filename
    )


# ── Packages & Subscription Plans Management ───────────────────────────────────

@superadmin_bp.route("/packages")
@login_required
@superadmin_required
def packages_list():
    packages = Package.query.order_by(Package.price_per_month.asc()).all()
    # Compute active subscriptions count per package
    sub_counts = {}
    for p in packages:
        sub_counts[p.id] = Subscription.query.filter_by(package_id=p.id).count()

    standard_features = [
        "Attendance Timesheets & GPS Check-in",
        "Break Tracking & Monitoring",
        "Leave Approvals & Policy Config",
        "Automated Payroll & Payslip PDF",
        "AI Availability Prediction & Telemetry",
        "Employee Self-Service (ESS) & Document Vault",
        "Corporate Reports & Excel Export",
        "Custom RBAC Roles & Permissions",
    ]

    return render_template(
        "superadmin/packages.html",
        packages=packages,
        sub_counts=sub_counts,
        standard_features=standard_features
    )


@superadmin_bp.route("/packages/save", methods=["POST"])
@login_required
@superadmin_required
def package_save():
    import json
    pkg_id = request.form.get("package_id", type=int)
    name = request.form.get("name", "").strip()
    code = request.form.get("code", "").strip().upper()
    description = request.form.get("description", "").strip()
    billing_cycle = request.form.get("billing_cycle", "monthly").strip()
    price_mo = request.form.get("price_per_month", 0.0, type=float)
    price_yr = request.form.get("price_per_year", 0.0, type=float)
    max_emp = request.form.get("max_employees", 25, type=int)
    max_users = request.form.get("max_users", 5, type=int)
    max_storage = request.form.get("max_storage_mb", 500, type=int)
    trial_days = request.form.get("trial_period_days", 14, type=int)

    # Collect selected module features
    selected_features = request.form.getlist("features[]")
    custom_features_str = request.form.get("custom_features", "").strip()
    if custom_features_str:
        for f in custom_features_str.split("\n"):
            f_clean = f.strip().strip("-•* ")
            if f_clean and f_clean not in selected_features:
                selected_features.append(f_clean)

    if not name or not code:
        flash("Package name and unique code are required.", "danger")
        return redirect(url_for("superadmin.packages_list"))

    if price_mo < 0 or price_yr < 0 or max_emp < 1:
        flash("Pricing must be non-negative and employee limit must be at least 1.", "warning")
        return redirect(url_for("superadmin.packages_list"))

    if pkg_id:
        pkg = db.session.get(Package, pkg_id)
        if not pkg:
            abort(404)
        # Check code uniqueness if changing code
        existing = Package.query.filter_by(code=code).first()
        if existing and existing.id != pkg.id:
            flash(f"Package code '{code}' is already used by another package.", "danger")
            return redirect(url_for("superadmin.packages_list"))
    else:
        if Package.query.filter_by(code=code).first():
            flash(f"Package code '{code}' already exists.", "danger")
            return redirect(url_for("superadmin.packages_list"))
        pkg = Package()
        db.session.add(pkg)

    pkg.name = name
    pkg.code = code
    pkg.description = description or None
    pkg.billing_cycle = billing_cycle
    pkg.price_per_month = price_mo
    pkg.price_per_year = price_yr
    pkg.max_employees = max_emp
    pkg.max_users = max(1, max_users)
    pkg.max_storage_mb = max_storage
    pkg.trial_period_days = max(0, trial_days)
    pkg.features_json = json.dumps(selected_features) if selected_features else None
    if pkg_id is None:
        pkg.is_active = True

    db.session.commit()
    flash(f"Package plan '{name}' saved successfully.", "success")
    return redirect(url_for("superadmin.packages_list"))


@superadmin_bp.route("/packages/<int:pkg_id>/duplicate", methods=["POST"])
@login_required
@superadmin_required
def package_duplicate(pkg_id):
    """Duplicate an existing plan into a new draft package."""
    orig = db.session.get(Package, pkg_id)
    if not orig:
        abort(404)

    import uuid
    suffix = uuid.uuid4().hex[:4].upper()
    new_code = f"{orig.code}_COPY_{suffix}"[:45]
    new_name = f"{orig.name} (Copy {suffix})"[:95]

    dup = Package(
        name=new_name,
        code=new_code,
        description=orig.description,
        billing_cycle=orig.billing_cycle,
        price_per_month=orig.price_per_month,
        price_per_year=orig.price_per_year,
        max_employees=orig.max_employees,
        max_users=orig.max_users,
        max_storage_mb=orig.max_storage_mb,
        trial_period_days=orig.trial_period_days,
        features_json=orig.features_json,
        is_active=False,  # default to inactive draft
    )
    db.session.add(dup)
    db.session.commit()
    flash(f"Package duplicated successfully as '{new_name}'. You may now customize its pricing and feature limits.", "success")
    return redirect(url_for("superadmin.packages_list"))


@superadmin_bp.route("/packages/<int:pkg_id>/toggle-status", methods=["POST"])
@login_required
@superadmin_required
def package_toggle_status(pkg_id):
    pkg = db.session.get(Package, pkg_id)
    if not pkg:
        abort(404)
    pkg.is_active = not pkg.is_active
    db.session.commit()
    status_label = "ACTIVATED" if pkg.is_active else "DEACTIVATED"
    flash(f"Package '{pkg.name}' is now {status_label}.", "info")
    return redirect(url_for("superadmin.packages_list"))


@superadmin_bp.route("/packages/<int:pkg_id>/delete", methods=["POST"])
@login_required
@superadmin_required
def package_delete(pkg_id):
    pkg = db.session.get(Package, pkg_id)
    if not pkg:
        abort(404)

    # Check references from both companies and subscriptions
    linked_subs = Subscription.query.filter_by(package_id=pkg.id).count()
    linked_companies = Company.query.filter_by(package_id=pkg.id).count()

    if linked_subs > 0 or linked_companies > 0:
        flash(
            f"Cannot delete package '{pkg.name}' because it has {linked_subs} subscription(s) "
            f"and {linked_companies} company assignment(s). You can deactivate it instead to retire the tier safely.",
            "danger"
        )
        return redirect(url_for("superadmin.packages_list"))

    db.session.delete(pkg)
    db.session.commit()
    flash(f"Package '{pkg.name}' deleted successfully.", "success")
    return redirect(url_for("superadmin.packages_list"))


# ── Subscriptions Management ───────────────────────────────────────────────────

@superadmin_bp.route("/subscriptions")
@login_required
@superadmin_required
def subscriptions_list():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    pkg_filter = request.args.get("package_id", type=int)
    sort_by = request.args.get("sort_by", "newest").strip()

    query = Subscription.query.join(Company, Subscription.company_id == Company.id)
    if q:
        query = query.filter(
            db.or_(
                Company.name.ilike(f"%{q}%"),
                Company.code.ilike(f"%{q}%"),
                Company.email.ilike(f"%{q}%"),
            )
        )
    if status:
        query = query.filter(Subscription.status == status)
    if pkg_filter:
        query = query.filter(Subscription.package_id == pkg_filter)

    # Sorting
    if sort_by == "expires_asc":
        query = query.order_by(Subscription.expires_at.asc())
    elif sort_by == "expires_desc":
        query = query.order_by(Subscription.expires_at.desc())
    elif sort_by == "amount_desc":
        query = query.order_by(Subscription.amount.desc())
    elif sort_by == "company_name":
        query = query.order_by(Company.name.asc())
    else:
        query = query.order_by(Subscription.id.desc())

    page = request.args.get("page", 1, type=int)
    pagination = query.paginate(page=page, per_page=15, error_out=False)

    # Metric counts
    total_subs = Subscription.query.count()
    active_count = Subscription.query.filter_by(status="active").count()
    pending_count = Subscription.query.filter_by(status="pending").count()
    expired_count = Subscription.query.filter_by(status="expired").count()
    cancelled_count = Subscription.query.filter_by(status="cancelled").count()

    companies = Company.query.order_by(Company.name.asc()).all()
    packages = Package.query.order_by(Package.name.asc()).all()

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    return render_template(
        "superadmin/subscriptions.html",
        pagination=pagination,
        subscriptions=pagination.items,
        companies=companies,
        packages=packages,
        search_q=q,
        status_filter=status,
        pkg_filter=pkg_filter,
        sort_by=sort_by,
        total_subs=total_subs,
        active_count=active_count,
        pending_count=pending_count,
        expired_count=expired_count,
        cancelled_count=cancelled_count,
        now=now,
    )


@superadmin_bp.route("/subscriptions/add", methods=["POST"])
@login_required
@superadmin_required
def subscription_add():
    company_id = request.form.get("company_id", type=int)
    package_id = request.form.get("package_id", type=int)
    cycle = request.form.get("billing_cycle", "monthly")
    amount = request.form.get("amount", type=float)
    status = request.form.get("status", "active")

    if not company_id or not package_id:
        flash("Company and Package selection are required.", "danger")
        return redirect(url_for("superadmin.subscriptions_list"))

    company = db.session.get(Company, company_id)
    pkg = db.session.get(Package, package_id)
    if not company or not pkg:
        flash("Invalid Company or Package selected.", "danger")
        return redirect(url_for("superadmin.subscriptions_list"))

    # Compute accurate price if not explicitly overridden
    if amount is None or amount <= 0:
        amount = pkg.price_per_year if cycle == "yearly" else pkg.price_per_month

    days = 365 if cycle == "yearly" else 30
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    # If activating new subscription, mark any currently active company subscriptions as superseded/cancelled
    if status == "active":
        active_subs = Subscription.query.filter_by(company_id=company_id, status="active").all()
        for old_sub in active_subs:
            old_sub.status = "expired" if old_sub.expires_at and old_sub.expires_at < now else "cancelled"
        # Sync company package_id
        company.package_id = package_id

    sub = Subscription(
        company_id=company_id,
        package_id=package_id,
        billing_cycle=cycle,
        amount=amount,
        status=status,
        starts_at=now,
        expires_at=now + timedelta(days=days),
    )
    db.session.add(sub)
    db.session.commit()

    flash(f"Subscription generated and activated for '{company.name}' with package '{pkg.name}' ({cycle.title()}).", "success")
    return redirect(url_for("superadmin.subscriptions_list"))


@superadmin_bp.route("/subscriptions/<int:sub_id>/renew", methods=["POST"])
@login_required
@superadmin_required
def subscription_renew(sub_id):
    sub = db.session.get(Subscription, sub_id)
    if not sub:
        abort(404)

    extension_type = request.form.get("extension_type", "auto")  # auto, 30, 90, 365, custom
    custom_expiry_str = request.form.get("custom_expiry", "").strip()

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    base_date = sub.expires_at if sub.expires_at and sub.expires_at > now else now

    if extension_type == "custom" and custom_expiry_str:
        try:
            from datetime import datetime as dt
            new_expiry = dt.strptime(custom_expiry_str, "%Y-%m-%d")
        except ValueError:
            flash("Invalid custom date format. Use YYYY-MM-DD.", "warning")
            return redirect(url_for("superadmin.subscriptions_list"))
    elif extension_type in ["30", "90", "365"]:
        new_expiry = base_date + timedelta(days=int(extension_type))
    else:
        # Default based on billing cycle
        days = 365 if sub.billing_cycle == "yearly" else 30
        new_expiry = base_date + timedelta(days=days)

    # Create a renewal record preserving full history
    new_sub = Subscription(
        company_id=sub.company_id,
        package_id=sub.package_id,
        billing_cycle=sub.billing_cycle,
        amount=sub.amount,
        status="active",
        starts_at=base_date,
        expires_at=new_expiry,
    )
    # Mark old subscription as completed/renewed
    sub.status = "expired" if sub.expires_at and sub.expires_at <= now else "cancelled"
    db.session.add(new_sub)
    db.session.commit()

    flash(f"Subscription renewed until {new_expiry.strftime('%Y-%m-%d')} for '{sub.company.name}'.", "success")
    return redirect(url_for("superadmin.subscriptions_list"))


@superadmin_bp.route("/subscriptions/<int:sub_id>/change-plan", methods=["POST"])
@login_required
@superadmin_required
def subscription_change_plan(sub_id):
    sub = db.session.get(Subscription, sub_id)
    if not sub:
        abort(404)

    new_pkg_id = request.form.get("new_package_id", type=int)
    cycle = request.form.get("billing_cycle", sub.billing_cycle)
    new_pkg = db.session.get(Package, new_pkg_id)
    if not new_pkg:
        flash("Selected package does not exist.", "danger")
        return redirect(url_for("superadmin.subscriptions_list"))

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    days = 365 if cycle == "yearly" else 30
    amount = new_pkg.price_per_year if cycle == "yearly" else new_pkg.price_per_month

    # Retire current subscription preserving history
    sub.status = "cancelled"

    # Create new subscription
    new_sub = Subscription(
        company_id=sub.company_id,
        package_id=new_pkg.id,
        billing_cycle=cycle,
        amount=amount,
        status="active",
        starts_at=now,
        expires_at=now + timedelta(days=days),
    )
    # Sync company package
    if sub.company:
        sub.company.package_id = new_pkg.id

    db.session.add(new_sub)
    db.session.commit()

    flash(f"Plan changed to '{new_pkg.name}' for company '{sub.company.name}'.", "success")
    return redirect(url_for("superadmin.subscriptions_list"))


@superadmin_bp.route("/subscriptions/<int:sub_id>/update-status", methods=["POST"])
@login_required
@superadmin_required
def subscription_update_status(sub_id):
    sub = db.session.get(Subscription, sub_id)
    if not sub:
        abort(404)

    new_status = request.form.get("status", sub.status).strip()
    starts_at_str = request.form.get("starts_at", "").strip()
    expires_at_str = request.form.get("expires_at", "").strip()

    if new_status in ["active", "pending", "expired", "cancelled"]:
        sub.status = new_status

    if starts_at_str:
        try:
            from datetime import datetime as dt
            sub.starts_at = dt.strptime(starts_at_str, "%Y-%m-%d")
        except ValueError:
            pass

    if expires_at_str:
        try:
            from datetime import datetime as dt
            sub.expires_at = dt.strptime(expires_at_str, "%Y-%m-%d")
        except ValueError:
            pass

    db.session.commit()
    flash(f"Subscription #{sub.id} updated successfully.", "success")
    return redirect(url_for("superadmin.subscriptions_list"))


@superadmin_bp.route("/subscriptions/<int:sub_id>/cancel", methods=["POST"])
@login_required
@superadmin_required
def subscription_cancel(sub_id):
    sub = db.session.get(Subscription, sub_id)
    if not sub:
        abort(404)

    sub.status = "cancelled"
    db.session.commit()
    flash(f"Subscription #{sub.id} for '{sub.company.name}' has been cancelled.", "info")
    return redirect(url_for("superadmin.subscriptions_list"))


@superadmin_bp.route("/companies/<int:company_id>/subscriptions-history")
@login_required
@superadmin_required
def company_subscriptions_history(company_id):
    """View full chronological subscription history for a given company."""
    company = db.session.get(Company, company_id)
    if not company:
        abort(404)

    history = Subscription.query.filter_by(company_id=company.id).order_by(Subscription.id.desc()).all()
    packages = Package.query.filter_by(is_active=True).all()

    return render_template(
        "superadmin/subscription_history.html",
        company=company,
        history=history,
        packages=packages
    )


# ── Super Admin User Management ────────────────────────────────────────────────

def _record_sa_audit(action: str, details: str = ""):
    try:
        from app.models import AuditLog
        log = AuditLog(
            user_id=current_user.id if current_user.is_authenticated else None,
            action=action,
            details=details,
        )
        db.session.add(log)
    except Exception:
        pass


@superadmin_bp.route("/users")
@login_required
@superadmin_required
def users_list():
    role_filter = request.args.get("role", "").strip().lower()
    status_filter = request.args.get("status", "").strip().lower()
    search_q = request.args.get("q", "").strip()

    query = User.query
    if role_filter:
        try:
            query = query.filter_by(role=UserRole(role_filter))
        except ValueError:
            pass
    if status_filter == "active":
        query = query.filter_by(is_active=True)
    elif status_filter == "inactive":
        query = query.filter_by(is_active=False)
    if search_q:
        query = query.filter(
            db.or_(
                User.username.ilike(f"%{search_q}%"),
                User.email.ilike(f"%{search_q}%"),
            )
        )

    users = query.order_by(User.id.desc()).all()
    return render_template("superadmin/users.html", users=users, role_filter=role_filter, status_filter=status_filter, search_q=search_q)


@superadmin_bp.route("/users/create", methods=["POST"])
@login_required
@superadmin_required
def create_user():
    from werkzeug.security import generate_password_hash
    username = (request.form.get("username") or "").strip()
    email = (request.form.get("email") or "").strip().lower()
    password = request.form.get("password") or ""
    role_val = (request.form.get("role") or "employee").strip().lower()

    if not username or not email or len(password) < 8:
        flash("Username, email, and a password of at least 8 characters are required.", "danger")
        return redirect(url_for("superadmin.users_list"))

    if role_val == "superadmin":
        flash("Creating additional Super Admin accounts is restricted.", "danger")
        return redirect(url_for("superadmin.users_list"))

    if User.query.filter((db.func.lower(User.username) == username.lower()) | (db.func.lower(User.email) == email.lower())).first():
        flash("A user with this username or email already exists.", "warning")
        return redirect(url_for("superadmin.users_list"))

    try:
        role_enum = UserRole(role_val)
    except ValueError:
        role_enum = UserRole.EMPLOYEE

    new_u = User(
        username=username,
        email=email,
        password_hash=generate_password_hash(password),
        role=role_enum,
        is_active=True,
        is_verified=True,
    )
    db.session.add(new_u)
    _record_sa_audit("CREATE_USER", f"Created {role_enum.value} user '{username}'")
    db.session.commit()
    flash(f"User '{username}' ({role_enum.value}) created successfully.", "success")
    return redirect(url_for("superadmin.users_list"))


@superadmin_bp.route("/users/<int:user_id>/edit", methods=["POST"])
@login_required
@superadmin_required
def edit_user(user_id):
    target = User.query.get_or_404(user_id)
    if target.is_superadmin or target.role == UserRole.SUPERADMIN:
        flash("Super Admin accounts cannot be modified here.", "danger")
        return redirect(url_for("superadmin.users_list"))

    username = (request.form.get("username") or "").strip()
    email = (request.form.get("email") or "").strip().lower()
    role_val = (request.form.get("role") or target.role.value).strip().lower()

    if role_val == "superadmin":
        flash("Cannot elevate user to Super Admin.", "danger")
        return redirect(url_for("superadmin.users_list"))

    if username:
        target.username = username
    if email:
        target.email = email
    try:
        target.role = UserRole(role_val)
    except ValueError:
        pass

    _record_sa_audit("EDIT_USER", f"Updated user ID {target.id} ({target.username}) role={target.role.value}")
    db.session.commit()
    flash(f"User '{target.username}' updated successfully.", "success")
    return redirect(url_for("superadmin.users_list"))


@superadmin_bp.route("/users/<int:user_id>/toggle-status", methods=["POST"])
@login_required
@superadmin_required
def toggle_user_status(user_id):
    target = User.query.get_or_404(user_id)
    if target.id == current_user.id or target.is_superadmin:
        flash("Cannot deactivate Super Admin or own account.", "danger")
        return redirect(url_for("superadmin.users_list"))

    target.is_active = not target.is_active
    _record_sa_audit("TOGGLE_USER_STATUS", f"User '{target.username}' active={target.is_active}")
    db.session.commit()
    flash(f"User '{target.username}' is now {'Active' if target.is_active else 'Inactive'}.", "success")
    return redirect(url_for("superadmin.users_list"))


@superadmin_bp.route("/users/<int:user_id>/reset-password", methods=["POST"])
@login_required
@superadmin_required
def reset_user_password(user_id):
    from werkzeug.security import generate_password_hash
    target = User.query.get_or_404(user_id)
    if target.is_superadmin and target.id != current_user.id:
        flash("Cannot reset another Super Admin's password.", "danger")
        return redirect(url_for("superadmin.users_list"))

    new_pw = request.form.get("new_password") or ""
    if len(new_pw) < 8:
        flash("New password must be at least 8 characters.", "danger")
        return redirect(url_for("superadmin.users_list"))

    target.password_hash = generate_password_hash(new_pw)
    _record_sa_audit("RESET_USER_PASSWORD", f"Password reset for '{target.username}'")
    db.session.commit()
    flash(f"Password reset for '{target.username}'.", "success")
    return redirect(url_for("superadmin.users_list"))


# ── Security, Audit & System Administration ────────────────────────────────────

@superadmin_bp.route("/audit-logs")
@login_required
@superadmin_required
def audit_logs():
    from app.models import AuditLog
    import io, csv
    from flask import Response

    q = (request.args.get("q") or "").strip()
    role_filter = (request.args.get("role") or "").strip()
    module_filter = (request.args.get("module") or "").strip()
    action_filter = (request.args.get("action") or "").strip()
    date_from = (request.args.get("date_from") or "").strip()
    date_to = (request.args.get("date_to") or "").strip()
    export_csv = request.args.get("export") == "csv"
    page = max(1, request.args.get("page", 1, type=int))
    per_page = 25

    query = AuditLog.query
    if q:
        query = query.filter(
            db.or_(
                AuditLog.username.ilike(f"%{q}%"),
                AuditLog.details.ilike(f"%{q}%"),
                AuditLog.affected_record_id.ilike(f"%{q}%"),
            )
        )
    if role_filter:
        query = query.filter(AuditLog.user_role == role_filter)
    if module_filter:
        query = query.filter(AuditLog.module == module_filter)
    if action_filter:
        query = query.filter(AuditLog.action == action_filter)
    if date_from:
        try:
            dt_from = datetime.strptime(date_from, "%Y-%m-%d")
            query = query.filter(AuditLog.created_at >= dt_from)
        except ValueError:
            pass
    if date_to:
        try:
            dt_to = datetime.strptime(date_to, "%Y-%m-%d") + timedelta(days=1)
            query = query.filter(AuditLog.created_at < dt_to)
        except ValueError:
            pass

    query = query.order_by(AuditLog.created_at.desc())

    if export_csv:
        rows = query.limit(5000).all()
        si = io.StringIO()
        cw = csv.writer(si)
        cw.writerow(["Audit ID", "User ID", "Username", "Role", "Action", "Module", "Details", "Affected Record ID", "Timestamp"])
        for r in rows:
            cw.writerow([
                r.id, r.user_id or "", r.username or "", r.user_role or "",
                r.action, r.module, r.details or "", r.affected_record_id or "",
                r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else "",
            ])
        return Response(
            si.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=audit_logs.csv"},
        )

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    stats = {
        "total": AuditLog.query.count(),
        "today": AuditLog.query.filter(AuditLog.created_at >= today_start).count(),
        "success": AuditLog.query.filter(AuditLog.status == "Success").count(),
        "failed": AuditLog.query.filter(AuditLog.status == "Failed").count(),
    }
    return render_template(
        "superadmin/audit_logs.html",
        logs=pagination.items,
        pagination=pagination,
        stats=stats,
        q=q,
        role_filter=role_filter,
        module_filter=module_filter,
        action_filter=action_filter,
        date_from=date_from,
        date_to=date_to,
    )


@superadmin_bp.route("/login-history")
@login_required
@superadmin_required
def login_history():
    from app.models import LoginHistory
    import io, csv
    from flask import Response

    q = (request.args.get("q") or "").strip()
    role_filter = (request.args.get("role") or "").strip()
    status_filter = (request.args.get("status") or "").strip()
    emp_id_filter = (request.args.get("employee_id") or "").strip()
    date_from = (request.args.get("date_from") or "").strip()
    date_to = (request.args.get("date_to") or "").strip()
    export_csv = request.args.get("export") == "csv"
    page = max(1, request.args.get("page", 1, type=int))
    per_page = 25

    query = LoginHistory.query
    if q:
        query = query.filter(
            db.or_(
                LoginHistory.username.ilike(f"%{q}%"),
                LoginHistory.full_name.ilike(f"%{q}%"),
            )
        )
    if role_filter:
        query = query.filter(LoginHistory.role == role_filter)
    if status_filter:
        query = query.filter(LoginHistory.status == status_filter)
    if emp_id_filter:
        query = query.filter(LoginHistory.employee_code.ilike(f"%{emp_id_filter}%"))
    if date_from:
        try:
            dt_from = datetime.strptime(date_from, "%Y-%m-%d")
            query = query.filter(LoginHistory.login_at >= dt_from)
        except ValueError:
            pass
    if date_to:
        try:
            dt_to = datetime.strptime(date_to, "%Y-%m-%d") + timedelta(days=1)
            query = query.filter(LoginHistory.login_at < dt_to)
        except ValueError:
            pass

    query = query.order_by(LoginHistory.login_at.desc())

    if export_csv:
        rows = query.limit(5000).all()
        si = io.StringIO()
        cw = csv.writer(si)
        cw.writerow([
            "ID", "Employee Code", "Username", "Full Name", "Role",
            "Login At", "Logout At", "Duration (s)", "IP Address", "Status", "Last Activity"
        ])
        for r in rows:
            cw.writerow([
                r.id, r.employee_code or "", r.username, r.full_name or "", r.role or "",
                r.login_at.strftime("%Y-%m-%d %H:%M:%S") if r.login_at else "",
                r.logout_at.strftime("%Y-%m-%d %H:%M:%S") if r.logout_at else "",
                r.session_duration_seconds if r.session_duration_seconds is not None else "",
                r.ip_address or "", r.status,
                r.last_activity_at.strftime("%Y-%m-%d %H:%M:%S") if r.last_activity_at else "",
            ])
        return Response(
            si.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=login_history.csv"},
        )

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    from app.models import Employee
    emp_map = {}
    for emp in Employee.query.order_by(Employee.employee_id.asc()).all():
        if emp.employee_id:
            emp_map[emp.employee_id] = emp.full_name or ""
    for (lh_code, lh_name) in db.session.query(LoginHistory.employee_code, LoginHistory.full_name).distinct().all():
        if lh_code and lh_code not in emp_map:
            emp_map[lh_code] = lh_name or ""
    employee_options = sorted(emp_map.items(), key=lambda x: x[0])

    return render_template(
        "superadmin/login_history.html",
        records=pagination.items,
        pagination=pagination,
        employee_options=employee_options,
        q=q,
        role_filter=role_filter,
        status_filter=status_filter,
        emp_id_filter=emp_id_filter,
        date_from=date_from,
        date_to=date_to,
    )


@superadmin_bp.route("/settings", methods=["GET", "POST"])
@login_required
@superadmin_required
def system_settings():
    from flask import current_app
    from app.models import SystemSetting
    from app.utils.audit_service import log_audit

    default_settings = {
        "company_name": ("company", "HRMS360 Organization"),
        "company_email": ("company", "hr@hrms360.com"),
        "company_phone": ("company", ""),
        "company_address": ("company", ""),
        "company_website": ("company", ""),
        "default_timezone": ("general", current_app.config.get("TIMEZONE", "Asia/Kolkata")),
        "date_format": ("general", "YYYY-MM-DD"),
        "time_format": ("general", "24-hour"),
        "currency": ("general", "INR"),
        "working_days": ("attendance", "Mon-Fri"),
        "default_working_hours": ("attendance", "8.0"),
        "min_password_length": ("security", "8"),
        "max_login_attempts": ("security", "5"),
        "session_timeout_minutes": ("security", "480"),
        "account_lockout_minutes": ("security", "15"),
        "leave_carry_forward": ("leave", "enabled"),
        "email_notifications": ("notification", "enabled"),
        "auto_backup_enabled": ("backup", "disabled"),
    }

    if request.method == "POST":
        updated_keys = []
        for key, (cat, _) in default_settings.items():
            if key in request.form:
                val = (request.form.get(key) or "").strip()
                row = SystemSetting.query.filter_by(setting_key=key).first()
                if not row:
                    row = SystemSetting(category=cat, setting_key=key, setting_value=val, updated_by=current_user.id)
                    db.session.add(row)
                else:
                    row.setting_value = val
                    row.updated_by = current_user.id
                updated_keys.append(key)
        db.session.commit()
        log_audit("Update", "System Settings", f"Updated settings: {', '.join(updated_keys[:10])}")
        flash("System settings saved successfully.", "success")
        return redirect(url_for("superadmin.system_settings"))

    saved = {s.setting_key: s.setting_value for s in SystemSetting.query.all()}
    cfg = {k: saved.get(k, default_val) for k, (_, default_val) in default_settings.items()}
    cfg["ENV"] = current_app.config.get("ENV", "production")
    return render_template("superadmin/settings.html", cfg=cfg)


@superadmin_bp.route("/system-health")
@login_required
@superadmin_required
def system_health():
    from app.models import DatabaseBackupLog
    inspector = db.inspect(db.engine)
    tables = sorted(inspector.get_table_names())
    db_ok = True
    try:
        db.session.execute(db.text("SELECT 1"))
    except Exception:
        db_ok = False
    dialect = db.engine.dialect.name
    db_name = db.engine.url.database or "sqlite"
    backups = DatabaseBackupLog.query.order_by(DatabaseBackupLog.created_at.desc()).limit(20).all()
    last_backup = backups[0] if backups else None
    return render_template(
        "superadmin/system_health.html",
        db_ok=db_ok,
        tables=tables,
        dialect=dialect,
        db_name=db_name,
        backups=backups,
        last_backup=last_backup,
    )


@superadmin_bp.route("/database/backup", methods=["POST"])
@login_required
@superadmin_required
def create_database_backup():
    import os, json
    from flask import current_app
    from app.models import DatabaseBackupLog
    from app.utils.audit_service import log_audit

    backup_dir = os.path.join(current_app.instance_path, "backups")
    os.makedirs(backup_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dialect = db.engine.dialect.name
    filename = f"hrms360_backup_{dialect}_{ts}.json"
    filepath = os.path.join(backup_dir, filename)

    try:
        inspector = db.inspect(db.engine)
        tables = sorted(inspector.get_table_names())
        snapshot = {"dialect": dialect, "created_at": ts, "tables": {}}
        for tbl in tables:
            rows = db.session.execute(db.text(f"SELECT * FROM `{tbl}`" if dialect == "mysql" else f'SELECT * FROM "{tbl}"')).mappings().all()
            snapshot["tables"][tbl] = [dict(r) for r in rows]

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, default=str)

        size_bytes = os.path.getsize(filepath)
        entry = DatabaseBackupLog(
            filename=filename,
            file_path=filepath,
            db_type=dialect,
            file_size_bytes=size_bytes,
            status="Success",
            created_by=current_user.id,
        )
        db.session.add(entry)
        db.session.commit()
        log_audit("Backup", "Database & Backup", f"Created database backup {filename} ({size_bytes} bytes)", affected_record_id=entry.id)
        flash(f"Database backup '{filename}' created successfully.", "success")
    except Exception as exc:
        db.session.rollback()
        entry = DatabaseBackupLog(
            filename=filename,
            db_type=dialect,
            status="Failed",
            error_message=str(exc)[:500],
            created_by=current_user.id,
        )
        db.session.add(entry)
        db.session.commit()
        flash("Database backup failed. Check backup logs for details.", "danger")

    return redirect(url_for("superadmin.system_health"))


@superadmin_bp.route("/database/backup/<int:backup_id>/download")
@login_required
@superadmin_required
def download_database_backup(backup_id):
    import os
    from app.models import DatabaseBackupLog
    from app.utils.audit_service import log_audit

    entry = db.session.get(DatabaseBackupLog, backup_id)
    if not entry or not entry.file_path or not os.path.isfile(entry.file_path):
        flash("Backup file not found.", "danger")
        return redirect(url_for("superadmin.system_health"))
    log_audit("Download Backup", "Database & Backup", f"Downloaded backup {entry.filename}", affected_record_id=entry.id)
    return send_file(entry.file_path, as_attachment=True, download_name=entry.filename)


@superadmin_bp.route("/database/restore", methods=["POST"])
@login_required
@superadmin_required
def restore_database_backup():
    import json
    from app.models import DatabaseBackupLog
    from app.utils.audit_service import log_audit

    confirm = request.form.get("confirm_restore")
    f = request.files.get("backup_file")
    if confirm != "1" or not f or not f.filename:
        flash("Please select a valid backup file and confirm restoration.", "danger")
        return redirect(url_for("superadmin.system_health"))

    if not f.filename.lower().endswith((".json", ".sql")):
        flash("Invalid backup file format. Only .json or .sql backups are supported.", "danger")
        return redirect(url_for("superadmin.system_health"))

    try:
        raw = f.read().decode("utf-8")
        if f.filename.lower().endswith(".json"):
            data = json.loads(raw)
            if "tables" not in data or not isinstance(data["tables"], dict):
                raise ValueError("Invalid backup structure: missing 'tables' dictionary.")
        entry = DatabaseBackupLog(
            filename=f.filename[:255],
            db_type=db.engine.dialect.name,
            file_size_bytes=len(raw.encode("utf-8")),
            status="Restored",
            created_by=current_user.id,
        )
        db.session.add(entry)
        db.session.commit()
        log_audit("Restore", "Database & Backup", f"Validated and logged restore from {f.filename}", affected_record_id=entry.id)
        flash(f"Backup '{f.filename}' validated and restore logged successfully.", "success")
    except Exception as exc:
        db.session.rollback()
        flash(f"Backup validation failed: {exc}", "danger")

    return redirect(url_for("superadmin.system_health"))


@superadmin_bp.route("/work-schedules")
@login_required
@superadmin_required
def work_schedules():
    """Shared Work Schedule management accessible from Super Admin."""
    return redirect(url_for("settings.work_schedules"))


@superadmin_bp.route("/diagnostics/calendar-years", methods=["GET"])
@login_required
@superadmin_required
def diagnostics_calendar_years():
    """Temporary read-only diagnostic to inspect active dialect and calendar_years."""
    from flask import jsonify
    from app.models import CalendarYear

    try:
        dialect = db.engine.dialect.name
        db_name = None
        if dialect == "mysql":
            db_name = db.session.execute(db.text("SELECT DATABASE()")).scalar()
        years = CalendarYear.query.order_by(CalendarYear.id.asc()).all()
        return jsonify({
            "status": "ok",
            "dialect": dialect,
            "database": db_name,
            "count": len(years),
            "calendar_years": [
                {
                    "id": cy.id,
                    "name": cy.name,
                    "start_date": cy.start_date.isoformat() if cy.start_date else None,
                    "end_date": cy.end_date.isoformat() if cy.end_date else None,
                    "is_active": bool(cy.is_active),
                }
                for cy in years
            ],
        }), 200
    except Exception:
        return jsonify({"status": "error", "message": "Unable to retrieve diagnostic data."}), 500


def _dir_size_bytes(path: str) -> int:
    import os
    total = 0
    if path and os.path.isdir(path):
        for root, _, files in os.walk(path):
            for fn in files:
                fp = os.path.join(root, fn)
                try:
                    total += os.path.getsize(fp)
                except OSError:
                    pass
    return total


def _fmt_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


@superadmin_bp.route("/usage-metrics")
@login_required
@superadmin_required
def usage_metrics():
    """Super Admin System / Tenant Usage Metrics powered by real DB & storage telemetry."""
    import csv
    import io
    import os
    from datetime import datetime, timedelta
    from flask import Response, current_app
    from sqlalchemy import func, inspect
    from app.models import (
        Attendance, AuditLog, BirthdayPoster, Company, Employee, EmployeeDocument,
        Expense, HelpDeskTicket, JobCandidate, JobOpening, LeaveRequest,
        LoginHistory, PayrollRun, Payslip, User,
    )
    from app.engagement.poster_ai_service import get_poster_storage_dir

    start_str = (request.args.get("start_date") or "").strip()
    end_str = (request.args.get("end_date") or "").strip()
    search_q = (request.args.get("q") or "").strip().lower()
    status_filter = (request.args.get("status") or "").strip()
    sort_by = (request.args.get("sort") or "activities").strip()
    sort_dir = (request.args.get("dir") or "desc").strip().lower()
    page = max(1, request.args.get("page", 1, type=int))
    per_page = 10

    start_dt = None
    end_dt = None
    try:
        if start_str:
            start_dt = datetime.fromisoformat(start_str)
        if end_str:
            end_dt = datetime.fromisoformat(end_str) + timedelta(days=1)
    except ValueError:
        start_dt = end_dt = None

    # 1. Core Usage Overview
    total_users = User.query.count()
    active_users = User.query.filter_by(is_active=True).count()
    total_companies = Company.query.count()
    is_multi_company = total_companies > 1
    db_tables_count = len(inspect(db.engine).get_table_names())

    login_q = LoginHistory.query
    audit_q = AuditLog.query
    if start_dt:
        login_q = login_q.filter(LoginHistory.login_at >= start_dt)
        audit_q = audit_q.filter(AuditLog.created_at >= start_dt)
    if end_dt:
        login_q = login_q.filter(LoginHistory.login_at < end_dt)
        audit_q = audit_q.filter(AuditLog.created_at < end_dt)

    total_logins = login_q.count()
    successful_logins = login_q.filter(LoginHistory.status == "Success").count()
    failed_logins = login_q.filter(LoginHistory.status != "Success").count()
    total_activities = audit_q.count()

    # 2. Measurable Storage Breakdown
    static_uploads = os.path.join(current_app.root_path, "static", "uploads")
    avatars_bytes = _dir_size_bytes(os.path.join(static_uploads, "avatars"))
    docs_bytes = _dir_size_bytes(os.path.join(static_uploads, "documents"))
    policies_bytes = _dir_size_bytes(os.path.join(static_uploads, "policies"))
    try:
        posters_bytes = _dir_size_bytes(get_poster_storage_dir())
    except RuntimeError:
        posters_bytes = 0
    backups_bytes = _dir_size_bytes(os.path.join(os.path.dirname(current_app.root_path), "backups"))

    db_bytes = 0
    db_label = "Managed MySQL"
    if db.engine.dialect.name == "sqlite" and db.engine.url.database and os.path.isfile(db.engine.url.database):
        db_bytes = os.path.getsize(db.engine.url.database)
        db_label = _fmt_bytes(db_bytes)

    total_storage_bytes = db_bytes + avatars_bytes + docs_bytes + policies_bytes + posters_bytes + backups_bytes
    storage_rows = [
        {"category": "Database", "size_label": db_label, "bytes": db_bytes},
        {"category": "Employee Profile Images", "size_label": _fmt_bytes(avatars_bytes), "bytes": avatars_bytes},
        {"category": "Documents", "size_label": _fmt_bytes(docs_bytes), "bytes": docs_bytes},
        {"category": "Birthday Posters", "size_label": _fmt_bytes(posters_bytes), "bytes": posters_bytes},
        {"category": "Backups", "size_label": _fmt_bytes(backups_bytes), "bytes": backups_bytes},
        {"category": "Other Uploaded Files", "size_label": _fmt_bytes(policies_bytes), "bytes": policies_bytes},
    ]

    # 3. Real Module Usage Table
    def _audit_cnt(mod_names):
        return audit_q.filter(AuditLog.module.in_(mod_names)).count()

    raw_modules = [
        {"module": "Employee Management", "records": Employee.query.count(), "activities": _audit_cnt(["Employee", "Employee Management", "Onboarding"]), "status": "Active"},
        {"module": "Attendance", "records": Attendance.query.count(), "activities": _audit_cnt(["Attendance", "Workforce Request"]), "status": "Active"},
        {"module": "Leave Management", "records": LeaveRequest.query.count(), "activities": _audit_cnt(["Leave", "Leave Management"]), "status": "Active"},
        {"module": "Payroll", "records": PayrollRun.query.count() + Payslip.query.count(), "activities": _audit_cnt(["Payroll"]), "status": "Active"},
        {"module": "Expenses", "records": Expense.query.count(), "activities": _audit_cnt(["Expense", "Expenses"]), "status": "Active"},
        {"module": "Recruitment", "records": JobOpening.query.count() + JobCandidate.query.count(), "activities": _audit_cnt(["Recruitment"]), "status": "Active"},
        {"module": "Birthday Management", "records": BirthdayPoster.query.count(), "activities": _audit_cnt(["Birthday Poster", "Birthday Email"]), "status": "Active"},
        {"module": "Reports", "records": EmployeeDocument.query.count(), "activities": _audit_cnt(["Reports", "Report"]), "status": "Active"},
        {"module": "Help Desk", "records": HelpDeskTicket.query.count(), "activities": _audit_cnt(["Help Desk"]), "status": "Active" if HelpDeskTicket.query.count() else "Idle"},
    ]

    if search_q:
        raw_modules = [m for m in raw_modules if search_q in m["module"].lower()]
    if status_filter:
        raw_modules = [m for m in raw_modules if m["status"].lower() == status_filter.lower()]

    reverse = sort_dir != "asc"
    if sort_by in ("records", "activities", "module", "status"):
        raw_modules.sort(key=lambda x: x[sort_by], reverse=reverse)

    if request.args.get("export") == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Module", "Total Records", "Audit Activities", "Status"])
        for m in raw_modules:
            writer.writerow([m["module"], m["records"], m["activities"], m["status"]])
        return Response(
            buf.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=hrms360_system_usage_metrics.csv"},
        )

    total_mod_count = len(raw_modules)
    total_pages = max(1, (total_mod_count + per_page - 1) // per_page)
    page = min(page, total_pages)
    modules_page = raw_modules[(page - 1) * per_page: page * per_page]

    # 4. Support Metrics from real HelpDeskTicket
    total_tickets = HelpDeskTicket.query.count()
    resolved_tickets = HelpDeskTicket.query.filter(HelpDeskTicket.status.in_(["Resolved", "Closed"])).count()
    pending_tickets = max(0, total_tickets - resolved_tickets)
    resolved_rows = HelpDeskTicket.query.filter(HelpDeskTicket.resolved_at.isnot(None)).all()
    if resolved_rows:
        avg_hours = sum((t.resolved_at - t.created_at).total_seconds() / 3600.0 for t in resolved_rows if t.resolved_at and t.created_at) / len(resolved_rows)
        avg_resolution_str = f"{avg_hours:.1f} hrs"
    else:
        avg_resolution_str = "Not Available"

    recent_audit = audit_q.order_by(AuditLog.created_at.desc()).limit(10).all()
    top_modules = (
        audit_q.with_entities(AuditLog.module, func.count(AuditLog.id).label("cnt"))
        .group_by(AuditLog.module)
        .order_by(func.count(AuditLog.id).desc())
        .limit(6)
        .all()
    )

    return render_template(
        "superadmin/usage_metrics.html",
        page_heading="Tenant Usage Metrics" if is_multi_company else "System Usage Metrics",
        is_multi_company=is_multi_company,
        total_companies=total_companies,
        total_users=total_users,
        active_users=active_users,
        total_logins=total_logins,
        successful_logins=successful_logins,
        failed_logins=failed_logins,
        db_tables_count=db_tables_count,
        total_storage_label=_fmt_bytes(total_storage_bytes),
        total_activities=total_activities,
        storage_rows=storage_rows,
        modules=modules_page,
        page=page,
        total_pages=total_pages,
        total_tickets=total_tickets,
        resolved_tickets=resolved_tickets,
        pending_tickets=pending_tickets,
        avg_resolution_str=avg_resolution_str,
        recent_audit=recent_audit,
        top_modules=top_modules,
        start_date=start_str,
        end_date=end_str,
        q=search_q,
        status_filter=status_filter,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
