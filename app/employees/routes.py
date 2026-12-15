"""
EBT System – Employee Routes (Admin only)
"""

import os
import re
import uuid
from datetime import datetime, date, time
from functools import wraps
from werkzeug.utils import secure_filename
from flask import Blueprint, render_template, redirect, url_for, flash, request, abort, current_app, send_from_directory, session
from flask_login import login_required, current_user
from werkzeug.security import generate_password_hash

from app.extensions import db
from app.models import (
    Employee, Department, WorkSchedule, User, UserRole, AccountStatus,
    Designation, EmployeeSalary, Attendance, LeaveRequest,
    EmployeeDocument, CompanyPolicy, EmployeeProfile, CalendarYear, Company,
    normalize_user_role
)
from app.utils.crypto import mask_aadhaar, mask_pan, mask_bank_account
from app.utils.custom_dropdown import resolve_custom_text, resolve_or_create_lookup
import io
import csv

employees_bp = Blueprint("employees", __name__, url_prefix="/employees")


def get_upload_dir(subfolder="documents"):
    """
    Get safe storage directory.
    If PERSISTENT_UPLOAD_DIR is configured, verify the mount path exists and is accessible.
    If PERSISTENT_UPLOAD_DIR is specified but does not exist on disk, raise an explicit
    RuntimeError so that uploads are NEVER silently saved to ephemeral container storage.
    """
    base_dir = os.environ.get("PERSISTENT_UPLOAD_DIR")
    if base_dir:
        if not os.path.exists(base_dir):
            raise RuntimeError(
                f"PERSISTENT STORAGE ERROR: Configured persistent disk path '{base_dir}' is not mounted. "
                "Upload aborted to prevent silent data loss on ephemeral storage."
            )
        target = os.path.join(base_dir, subfolder)
    else:
        # If running in production on Render without PERSISTENT_UPLOAD_DIR, prevent silent ephemeral storage
        is_prod = (
            os.environ.get("FLASK_ENV") == "production"
            or os.environ.get("RENDER") == "true"
            or os.environ.get("ENVIRONMENT") == "production"
        )
        if is_prod:
            raise RuntimeError(
                "PERSISTENT STORAGE ERROR: PERSISTENT_UPLOAD_DIR is not configured in production. "
                "Uploads must be backed by persistent storage."
            )
        target = os.path.join(current_app.root_path, "static", "uploads", subfolder)

    os.makedirs(target, exist_ok=True)
    return target


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_hr_or_admin:
            abort(403)
        return f(*args, **kwargs)
    return decorated


def _get_company_display_name() -> str:
    if current_user.is_authenticated and getattr(current_user, "company", None):
        return current_user.company.name
    comp = Company.query.filter_by(status="active").order_by(Company.id.asc()).first()
    if comp:
        return comp.name
    return current_app.config.get("APP_NAME", "HRMS360")


@employees_bp.route("/")
@login_required
@admin_required
def list_employees():
    q = request.args.get("q", "").strip()
    dept_filter = request.args.get("dept", "")
    status_filter = request.args.get("status", "")
    calendar_year_filter = request.args.get("calendar_year", "")
    location_filter = request.args.get("location", "").strip()
    sort_by = request.args.get("sort_by", "full_name").strip()
    sort_dir = request.args.get("sort_dir", "asc").strip().lower()
    view_mode = request.args.get("view", "list")  # list or grid
    page = request.args.get("page", 1, type=int)

    query = Employee.query.outerjoin(Department, Employee.department_id == Department.id).outerjoin(
        EmployeeProfile, Employee.id == EmployeeProfile.employee_id
    )
    if q:
        query = query.filter(
            db.or_(
                Employee.full_name.ilike(f"%{q}%"),
                Employee.employee_id.ilike(f"%{q}%"),
                Employee.email.ilike(f"%{q}%"),
                Employee.designation.ilike(f"%{q}%"),
                Employee.location.ilike(f"%{q}%"),
                Department.name.ilike(f"%{q}%"),
                EmployeeProfile.work_location.ilike(f"%{q}%"),
            )
        )
    if dept_filter and str(dept_filter).isdigit():
        query = query.filter(Employee.department_id == int(dept_filter))
    from app.models import LeaveStatus
    from app.time_utils import local_today
    today_date = local_today()
    on_leave_emp_ids = {
        row[0]
        for row in db.session.query(LeaveRequest.employee_id).filter(
            LeaveRequest.status == LeaveStatus.APPROVED,
            LeaveRequest.start_date <= today_date,
            LeaveRequest.end_date >= today_date,
        ).all()
    }

    if status_filter:
        if status_filter == "on_leave":
            if on_leave_emp_ids:
                query = query.filter(Employee.id.in_(on_leave_emp_ids))
            else:
                query = query.filter(db.false())
        else:
            status_val = AccountStatus.ACTIVE if status_filter == "active" else AccountStatus.INACTIVE
            query = query.filter(Employee.status == status_val)
    if location_filter:
        query = query.filter(
            db.or_(
                Employee.location.ilike(f"%{location_filter}%"),
                EmployeeProfile.work_location.ilike(f"%{location_filter}%"),
            )
        )
    if calendar_year_filter:
        try:
            cy_obj = db.session.get(CalendarYear, int(calendar_year_filter))
            if cy_obj:
                start_dt = datetime.combine(cy_obj.start_date, datetime.min.time())
                end_dt = datetime.combine(cy_obj.end_date, datetime.max.time())
                query = query.filter(Employee.date_joined >= start_dt, Employee.date_joined <= end_dt)
        except (ValueError, TypeError):
            pass

    sort_col_map = {
        "full_name": Employee.full_name,
        "employee_id": Employee.employee_id,
        "department": Department.name,
        "location": Employee.location,
        "date_joined": Employee.date_joined,
        "status": Employee.status,
    }
    sort_col = sort_col_map.get(sort_by, Employee.full_name)
    order_expr = sort_col.desc() if sort_dir == "desc" else sort_col.asc()

    default_per_page = 12 if view_mode == "grid" else 15
    req_per_page = request.args.get("per_page", type=int)
    per_page = req_per_page if req_per_page in (10, 12, 15, 25, 50) else default_per_page
    employees = query.order_by(order_expr).paginate(page=page, per_page=per_page, error_out=False)
    departments = Department.query.order_by(Department.name).all()
    calendar_years = CalendarYear.query.order_by(CalendarYear.start_date.desc()).all()

    # Collect unique locations for dropdown filter
    raw_locs = set()
    for e_loc, p_loc in db.session.query(Employee.location, EmployeeProfile.work_location).outerjoin(
        EmployeeProfile, Employee.id == EmployeeProfile.employee_id
    ).all():
        val = (e_loc or p_loc or "").strip()
        if val:
            raw_locs.add(val)
    locations = sorted(raw_locs)

    # Dynamic metrics calculation for Summary Cards
    total_employees_count = Employee.query.count()
    active_employees_count = Employee.query.filter_by(status=AccountStatus.ACTIVE).count()
    active_pct = round((active_employees_count / total_employees_count * 100)) if total_employees_count > 0 else 0
    now_year = datetime.now().year
    ytd_start = datetime(now_year, 1, 1)
    new_joinees_count = Employee.query.filter(Employee.date_joined >= ytd_start).count()
    departments_count = len(departments)

    import_report = session.pop("last_import_report", None)

    return render_template(
        "employees/list.html",
        employees=employees,
        departments=departments,
        calendar_years=calendar_years,
        locations=locations,
        view_mode=view_mode,
        sort_by=sort_by,
        sort_dir=sort_dir,
        location_filter=location_filter,
        total_employees_count=total_employees_count,
        active_employees_count=active_employees_count,
        active_pct=active_pct,
        new_joinees_count=new_joinees_count,
        departments_count=departments_count,
        on_leave_emp_ids=on_leave_emp_ids,
        per_page=per_page,
        import_report=import_report,
    )


def get_next_employee_id() -> str:
    """
    Generate next sequential employee ID (e.g. EMP001, EMP002, ...).
    Inspects all existing IDs in the format EMP<number> and picks max + 1.
    """
    import re
    all_emp_ids = [e.employee_id for e in Employee.query.with_entities(Employee.employee_id).all()]
    max_num = 0
    for emp_id in all_emp_ids:
        match = re.match(r"^EMP(\d+)$", (emp_id or "").strip(), re.IGNORECASE)
        if match:
            try:
                num = int(match.group(1))
                if num > max_num:
                    max_num = num
            except ValueError:
                pass
    next_num = max_num + 1 if max_num > 0 else 1
    candidate = f"EMP{next_num:03d}"
    while Employee.query.filter_by(employee_id=candidate).first():
        next_num += 1
        candidate = f"EMP{next_num:03d}"
    return candidate


@employees_bp.route("/add", methods=["GET", "POST"])
@login_required
@admin_required
def add_employee():
    departments = Department.query.order_by(Department.name).all()
    schedules = WorkSchedule.query.order_by(WorkSchedule.name).all()
    companies = Company.query.filter_by(status="active").order_by(Company.name).all()
    company_display_name = _get_company_display_name()
    error = None

    if request.method == "POST":
        id_mode = request.form.get("id_mode", "").strip().lower()
        raw_emp_id = request.form.get("employee_id", "").strip()
        if id_mode == "auto":
            emp_id = raw_emp_id if raw_emp_id and not Employee.query.filter(db.func.lower(Employee.employee_id) == raw_emp_id.lower()).first() else get_next_employee_id()
        elif id_mode == "manual":
            emp_id = raw_emp_id
        else:
            # Default backward compatibility: honor submitted employee_id or auto-generate if omitted
            emp_id = raw_emp_id or get_next_employee_id()

        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        try:
            dept_id = resolve_or_create_lookup(request.form, "department_id", "custom_department", Department)
            designation = resolve_custom_text(request.form, "designation", "custom_designation")
            if not designation:
                desig_choice = request.form.get("designation_choice", "").strip()
                custom_desig = request.form.get("custom_designation", "").strip()
                if desig_choice == "Other" and custom_desig:
                    designation = custom_desig
                elif desig_choice and desig_choice != "Other":
                    designation = desig_choice
        except ValueError as ve:
            error = str(ve)
            auto_emp_id = get_next_employee_id()
            return render_template("employees/form.html", departments=departments, schedules=schedules, auto_emp_id=auto_emp_id, error=error)
        location = request.form.get("location", "").strip() or "Bengaluru"

        company_name = request.form.get("company_name", "").strip() or company_display_name or "HRMS360"
        role_choice = request.form.get("role", "Employee").strip().lower()
        # Accept work_schedule_id or work_schedule
        if request.form.get("work_schedule_id") == "__other__":
            try:
                schedule_id = resolve_or_create_lookup(
                    request.form,
                    "work_schedule_id",
                    "custom_work_schedule",
                    WorkSchedule,
                    extra_defaults={"start_time": time(9, 0), "end_time": time(17, 0), "total_hours": 8.0},
                )
            except ValueError as ve:
                error = str(ve)
                auto_emp_id = get_next_employee_id()
                return render_template("employees/form.html", departments=departments, schedules=schedules, auto_emp_id=auto_emp_id, error=error)
        else:
            schedule_id = request.form.get("work_schedule_id") or request.form.get("work_schedule") or None
            if schedule_id and not str(schedule_id).isdigit():
                sched_match = WorkSchedule.query.filter(WorkSchedule.name.ilike(f"%{schedule_id}%")).first()
                schedule_id = sched_match.id if sched_match else None
        status = request.form.get("status", "active")
        date_joined_str = request.form.get("date_joined", "").strip() or request.form.get("date_of_joining", "").strip()

        # Username and password handling with intelligent fallbacks
        username = request.form.get("username", "").strip()
        if not username and email and "@" in email:
            base_user = re.sub(r"[^a-zA-Z0-9._]", "", email.split("@")[0].lower())
            candidate_user = base_user
            c_idx = 1
            while User.query.filter(db.func.lower(User.username) == candidate_user.lower()).first():
                candidate_user = f"{base_user}{c_idx}"
                c_idx += 1
            username = candidate_user

        password = request.form.get("password", "").strip()
        if not password:
            password = "Welcome@123"

        email_pattern = r"^[\w\.-]+@[\w\.-]+\.\w+$"

        if not emp_id:
            error = "Employee ID is required when using Manual Employee ID mode."
        elif not full_name:
            error = "Full Name is required."
        elif not email:
            error = "Corporate Email is required."
        elif not re.match(email_pattern, email):
            error = "Please enter a valid email address (e.g. employee@company.com)."
        elif not username:
            error = "Username is required for the employee portal account."
        elif not password:
            error = "Password is required."
        elif len(password) < 8:
            error = "Password must be at least 8 characters long."
        elif Employee.query.filter(db.func.lower(Employee.employee_id) == emp_id.lower()).first():
            error = f"Employee ID '{emp_id}' is already registered in the system."
        elif Employee.query.filter(db.func.lower(Employee.email) == email.lower()).first() or User.query.filter(db.func.lower(User.email) == email.lower()).first():
            error = f"An account or employee record with email '{email}' already exists."
        elif User.query.filter(db.func.lower(User.username) == username.lower()).first():
            error = f"Username '{username}' is already taken. Please choose another username."
        else:
            joined_dt = None
            if date_joined_str:
                try:
                    joined_dt = datetime.strptime(date_joined_str, "%Y-%m-%d")
                except ValueError:
                    joined_dt = None

            account_role = normalize_user_role(role_choice)
            # Prevent non-superadmin from creating Super Admin accounts
            if account_role == UserRole.SUPERADMIN and not current_user.is_superadmin:
                account_role = UserRole.ADMIN

            try:
                user = User(
                    username=username,
                    email=email,
                    password_hash=generate_password_hash(password),
                    role=account_role,
                    is_active=(status == "active"),
                    is_verified=True,
                )
                db.session.add(user)
                db.session.flush()

                status_val = AccountStatus.ACTIVE if status == "active" else AccountStatus.INACTIVE
                emp_kwargs = {
                    "employee_id": emp_id,
                    "full_name": full_name,
                    "email": email,
                    "phone": phone or None,
                    "department_id": int(dept_id) if dept_id and str(dept_id).isdigit() else None,
                    "designation": designation or None,
                    "company_name": company_name,
                    "location": location,
                    "work_schedule_id": int(schedule_id) if schedule_id and str(schedule_id).isdigit() else None,
                    "status": status_val,
                    "user_id": user.id,
                }
                if joined_dt:
                    emp_kwargs["date_joined"] = joined_dt

                emp = Employee(**emp_kwargs)
                db.session.add(emp)
                db.session.flush()

                # Initialize EmployeeProfile with location synced
                profile_obj = EmployeeProfile(employee_id=emp.id, work_location=location)
                profile_obj.calculate_completion()
                db.session.add(profile_obj)

                db.session.commit()
                try:
                    from app.notifications.service import create_notification
                    create_notification(
                        user_id=user.id,
                        title="Welcome & Onboarding Started",
                        message=f"Your profile ({emp_id}) has been created. Please complete your 10-section onboarding.",
                        category="onboarding",
                        link_url=url_for("employees.profile"),
                        dedup_key=f"onb_start_{emp.id}",
                    )
                except Exception:
                    pass
                flash(f"Employee '{full_name}' ({account_role.value}) added successfully with ID {emp_id}. Complete their onboarding profile below.", "success")
                return redirect(url_for("employees.onboarding", emp_id=emp.id))
            except Exception as e:
                db.session.rollback()
                current_app.logger.error(f"Error creating employee '{full_name}': {e}")
                error = f"Database error creating employee profile: {str(e)}"

    auto_emp_id = get_next_employee_id()
    return render_template(
        "employees/form.html",
        departments=departments,
        schedules=schedules,
        companies=companies,
        company_display_name=company_display_name,
        auto_emp_id=auto_emp_id,
        error=error,
    )


@employees_bp.route("/<int:emp_id>/onboarding")
@login_required
@admin_required
def onboarding(emp_id):
    """Dedicated 10-section Employee Onboarding & Profile Completion page."""
    employee = Employee.query.get_or_404(emp_id)
    profile = employee.profile
    if not profile:
        profile = EmployeeProfile(employee_id=employee.id, work_location=employee.location or "Bengaluru")
        db.session.add(profile)
        db.session.commit()

    completion_info = profile.calculate_completion()
    db.session.commit()

    documents = EmployeeDocument.query.filter_by(employee_id=employee.id).order_by(EmployeeDocument.created_at.desc()).all()
    salary = EmployeeSalary.query.filter_by(employee_id=employee.id).first()
    managers = Employee.query.filter(Employee.id != employee.id, Employee.status == AccountStatus.ACTIVE).order_by(Employee.full_name).all()
    active_tab = request.args.get("tab", "personal")

    return render_template(
        "employees/onboarding.html",
        employee=employee,
        profile=profile,
        salary=salary,
        documents=documents,
        managers=managers,
        completion_info=completion_info,
        active_tab=active_tab,
    )


@employees_bp.route("/<int:emp_id>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def edit_employee(emp_id):
    employee = Employee.query.get_or_404(emp_id)
    departments = Department.query.order_by(Department.name).all()
    schedules = WorkSchedule.query.order_by(WorkSchedule.name).all()
    departments = Department.query.order_by(Department.name).all()
    schedules = WorkSchedule.query.order_by(WorkSchedule.name).all()
    companies = Company.query.filter_by(status="active").order_by(Company.name).all()
    company_display_name = employee.company_name or _get_company_display_name()
    error = None

    if request.method == "POST":
        new_emp_id = request.form.get("employee_id", "").strip()
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        try:
            dept_id = resolve_or_create_lookup(request.form, "department_id", "custom_department", Department)
            designation = resolve_custom_text(request.form, "designation", "custom_designation")
            if not designation:
                desig_choice = request.form.get("designation_choice", "").strip()
                custom_desig = request.form.get("custom_designation", "").strip()
                if desig_choice == "Other" and custom_desig:
                    designation = custom_desig
                elif desig_choice and desig_choice != "Other":
                    designation = desig_choice
            schedule_id = resolve_or_create_lookup(
                request.form,
                "work_schedule_id",
                "custom_work_schedule",
                WorkSchedule,
                extra_defaults={"start_time": time(9, 0), "end_time": time(17, 0), "total_hours": 8.0},
            )
        except ValueError as ve:
            error = str(ve)
            return render_template("employees/form.html", employee=employee, departments=departments, schedules=schedules, error=error)
        location = request.form.get("location", "").strip() or employee.location or "Bengaluru"

        company_name = request.form.get("company_name", "").strip() or "HRMS360"
        role_choice = request.form.get("role", "").strip().lower()
        status = request.form.get("status", "active")
        date_joined_str = request.form.get("date_joined", "").strip()

        if not new_emp_id or not full_name or not email:
            error = "Employee ID, name, and email are required."
        elif Employee.query.filter(db.func.lower(Employee.employee_id) == new_emp_id.lower(), Employee.id != emp_id).first():
            error = f"Employee ID '{new_emp_id}' is already assigned to another employee."
        elif Employee.query.filter(db.func.lower(Employee.email) == email.lower(), Employee.id != emp_id).first():
            error = "Another employee already has this email."
        elif employee.user and User.query.filter(db.func.lower(User.email) == email.lower(), User.id != employee.user_id).first():
            error = "Another user account already has this email."
        else:
            if date_joined_str:
                try:
                    employee.date_joined = datetime.strptime(date_joined_str, "%Y-%m-%d")
                except ValueError:
                    pass

            employee.employee_id = new_emp_id
            employee.full_name = full_name
            employee.email = email
            employee.phone = phone or None
            employee.department_id = int(dept_id) if dept_id and str(dept_id).isdigit() else None
            employee.designation = designation or None
            employee.company_name = company_name
            employee.location = location
            employee.work_schedule_id = int(schedule_id) if schedule_id and str(schedule_id).isdigit() else None
            employee.status = AccountStatus.ACTIVE if status == "active" else AccountStatus.INACTIVE

            if employee.profile:
                employee.profile.work_location = location

            # Sync user email, role, and active status if linked
            if employee.user:
                employee.user.email = email
                employee.user.is_active = (status == "active")
                if role_choice:
                    new_role = normalize_user_role(role_choice)
                    if new_role == UserRole.SUPERADMIN and not current_user.is_superadmin:
                        pass
                    elif employee.user.id == current_user.id and new_role != employee.user.role:
                        pass
                    else:
                        employee.user.role = new_role

            db.session.commit()
            from app.utils.audit_service import log_audit
            log_audit("Update", "Employee Onboarding", f"Updated employee onboarding details for {employee.employee_id}", affected_record_id=employee.employee_id)
            flash(f"Employee '{full_name}' updated successfully.", "success")
            return redirect(url_for("employees.list_employees"))

    return render_template(
        "employees/form.html",
        employee=employee,
        departments=departments,
        schedules=schedules,
        companies=companies,
        company_display_name=company_display_name,
        error=error,
    )


@employees_bp.route("/profile")
@login_required
def profile():
    """Employee & Supervisor personal profile view with 10-section self-service capabilities."""
    employee = current_user.employee
    profile_obj = None
    docs = []
    salary = None
    completion_info = None
    subordinates = []

    if employee:
        profile_obj = employee.profile
        if not profile_obj:
            profile_obj = EmployeeProfile(employee_id=employee.id, work_location=employee.location or "Bengaluru")
            db.session.add(profile_obj)
            db.session.commit()
        completion_info = profile_obj.calculate_completion()
        db.session.commit()
        docs = EmployeeDocument.query.filter_by(employee_id=employee.id).order_by(EmployeeDocument.created_at.desc()).all()
        salary = EmployeeSalary.query.filter_by(employee_id=employee.id).first()
        if current_user.is_supervisor:
            subordinates = Employee.query.filter_by(manager_id=employee.id).order_by(Employee.full_name).all()
            if not subordinates and employee.department_id:
                subordinates = Employee.query.filter(
                    Employee.department_id == employee.department_id,
                    Employee.id != employee.id
                ).order_by(Employee.full_name).all()

    active_tab = request.args.get("tab", "personal")
    return render_template(
        "employees/profile.html",
        employee=employee,
        user=current_user,
        profile=profile_obj,
        salary=salary,
        recent_docs=docs,
        completion_info=completion_info,
        subordinates=subordinates,
        active_tab=active_tab,
    )


@employees_bp.route("/profile/update", methods=["POST"])
@login_required
def update_profile():
    """
    Allow authenticated employees to update permitted personal details only:
    - phone
    - bio / personal notes (if provided)
    - profile photo upload (PNG, JPG, WEBP, max 2MB)
    Strictly forbids modifying employee_id, role, salary, department, designation, or status.
    """
    employee = current_user.employee
    phone = request.form.get("phone", "").strip()

    # Update permitted phone on employee and user records
    if employee:
        employee.phone = phone or None
    current_user.phone = phone or None

    # Handle profile avatar image upload if provided
    file = request.files.get("avatar")
    if file and file.filename:
        filename = secure_filename(file.filename)
        ext = os.path.splitext(filename)[1].lower()
        if ext not in [".jpg", ".jpeg", ".png", ".webp"]:
            flash("Invalid photo format. Please upload a PNG, JPG, or WEBP image.", "danger")
            return redirect(url_for("employees.profile"))

        # Check file length/size (max 2MB)
        file.seek(0, os.SEEK_END)
        size = file.tell()
        file.seek(0)
        if size > 2 * 1024 * 1024:
            flash("Image file too large. Maximum allowed size is 2MB.", "danger")
            return redirect(url_for("employees.profile"))

        unique_name = f"avatar_{current_user.id}_{uuid.uuid4().hex[:8]}{ext}"
        upload_folder = get_upload_dir("avatars")
        save_path = os.path.join(upload_folder, unique_name)
        file.save(save_path)

        # Store web path in persistent avatar registry (serves from persistent dir when configured)
        web_path = f"/employees/avatars/{unique_name}" if os.environ.get("PERSISTENT_UPLOAD_DIR") else f"/static/uploads/avatars/{unique_name}"
        from app.utils.avatar_service import set_employee_uploaded_photo
        set_employee_uploaded_photo(employee.id if employee else None, current_user.id, web_path)

    db.session.commit()
    from app.utils.audit_service import log_audit
    emp_obj = getattr(current_user, "employee", None)
    emp_code = emp_obj.employee_id if emp_obj else current_user.username
    action_name = "Photo Upload" if (file and file.filename) else "Profile Update"
    log_audit(
        action_name,
        "Employee Profile",
        f"Updated profile{' and avatar photo' if (file and file.filename) else ''} for {emp_code}",
        affected_record_id=emp_code,
    )
    flash("Personal contact profile updated successfully.", "success")
    return redirect(url_for("employees.profile"))


@employees_bp.route("/profile/photo/remove", methods=["POST"])
@login_required
def remove_profile_photo():
    """Remove the current user's uploaded profile photo and revert to default avatar."""
    from app.utils.avatar_service import remove_employee_uploaded_photo
    from app.utils.audit_service import log_audit

    emp = current_user.employee
    removed = remove_employee_uploaded_photo(emp.id if emp else None, current_user.id)
    emp_code = emp.employee_id if emp else current_user.username
    if removed:
        log_audit("Photo Delete", "Employee Profile", f"Removed profile photo for {emp_code}", affected_record_id=emp_code)
        flash("Uploaded profile photo removed. Default avatar restored.", "info")
    else:
        flash("No uploaded profile photo to remove.", "warning")
    return redirect(url_for("employees.profile"))


@employees_bp.route("/<int:emp_id>/photo", methods=["POST"])
@login_required
@admin_required
def manage_employee_photo(emp_id):
    """Allow authorized Admin/HR users to upload, replace, or remove an employee's photo."""
    from app.utils.avatar_service import remove_employee_uploaded_photo, set_employee_uploaded_photo
    from app.utils.audit_service import log_audit

    employee = Employee.query.get_or_404(emp_id)
    action = (request.form.get("action") or "upload").strip().lower()
    if action == "remove":
        removed = remove_employee_uploaded_photo(employee.id, employee.user_id)
        if removed:
            log_audit(
                "Photo Delete",
                "Employee Profile",
                f"Admin removed profile photo for {employee.employee_id}",
                affected_record_id=employee.employee_id,
            )
            flash(f"Profile photo removed for {employee.full_name}.", "info")
        else:
            flash("No uploaded profile photo to remove.", "warning")
        return redirect(url_for("employees.view_employee", emp_id=employee.id))

    file = request.files.get("avatar")
    if not file or not file.filename:
        flash("Please select a PNG, JPG, or WEBP image file.", "warning")
        return redirect(url_for("employees.view_employee", emp_id=employee.id))

    filename = secure_filename(file.filename)
    ext = os.path.splitext(filename)[1].lower()
    if ext not in [".jpg", ".jpeg", ".png", ".webp"]:
        flash("Invalid photo format. Please upload a PNG, JPG, or WEBP image.", "danger")
        return redirect(url_for("employees.view_employee", emp_id=employee.id))

    file.seek(0, os.SEEK_END)
    size = file.tell()
    file.seek(0)
    if size > 2 * 1024 * 1024:
        flash("Image file too large. Maximum allowed size is 2MB.", "danger")
        return redirect(url_for("employees.view_employee", emp_id=employee.id))

    unique_name = f"emp_avatar_{employee.id}_{uuid.uuid4().hex[:8]}{ext}"
    upload_folder = get_upload_dir("avatars")
    save_path = os.path.join(upload_folder, unique_name)
    file.save(save_path)

    web_path = f"/employees/avatars/{unique_name}" if os.environ.get("PERSISTENT_UPLOAD_DIR") else f"/static/uploads/avatars/{unique_name}"
    set_employee_uploaded_photo(employee.id, employee.user_id, web_path)
    log_audit(
        "Photo Upload",
        "Employee Profile",
        f"Admin updated profile photo for {employee.employee_id}",
        affected_record_id=employee.employee_id,
    )
    flash(f"Profile photo updated for {employee.full_name}.", "success")
    return redirect(url_for("employees.view_employee", emp_id=employee.id))


@employees_bp.route("/avatars/<path:filename>")
@login_required
def serve_avatar_file(filename):
    """Serve uploaded employee avatars safely from persistent or static upload directory without locking files."""
    import io
    import mimetypes
    from flask import send_file
    from werkzeug.utils import secure_filename

    safe_name = secure_filename(os.path.basename(filename))
    if not safe_name:
        abort(404)
    upload_folder = get_upload_dir("avatars")
    static_avatars = os.path.join(current_app.root_path, "static", "uploads", "avatars")
    for folder in (upload_folder, static_avatars):
        cand = os.path.join(folder, safe_name)
        if os.path.isfile(cand):
            with open(cand, "rb") as fh:
                raw = fh.read()
            mime, _ = mimetypes.guess_type(safe_name)
            return send_file(io.BytesIO(raw), mimetype=mime or "application/octet-stream")
    abort(404)


# ── Employee Self-Service: My Documents ─────────────────────
ALLOWED_DOC_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".docx"}
MAX_DOC_SIZE = 5 * 1024 * 1024  # 5MB


@employees_bp.route("/documents")
@login_required
def documents_list():
    """
    Self-Service My Documents portal:
    - Employees can view and download their own corporate & personal records.
    - Admins can filter by employee or view full document repository.
    """
    selected_emp_id = request.args.get("emp_id", type=int)
    doc_type = request.args.get("type", "").strip()

    if current_user.is_admin:
        query = EmployeeDocument.query
        if selected_emp_id:
            query = query.filter_by(employee_id=selected_emp_id)
        if doc_type:
            query = query.filter_by(document_type=doc_type)
        documents = query.order_by(EmployeeDocument.created_at.desc()).all()
        employees = Employee.query.order_by(Employee.full_name).all()
        target_employee = Employee.query.get(selected_emp_id) if selected_emp_id else None
    else:
        # Standard employee: strictly limited to own documents
        if not current_user.employee:
            flash("No employee record linked to your account.", "warning")
            return redirect(url_for("dashboard.employee_dashboard"))
        query = EmployeeDocument.query.filter_by(employee_id=current_user.employee.id)
        if doc_type:
            query = query.filter_by(document_type=doc_type)
        documents = query.order_by(EmployeeDocument.created_at.desc()).all()
        employees = []
        target_employee = current_user.employee

    return render_template(
        "employees/documents.html",
        documents=documents,
        employees=employees,
        target_employee=target_employee,
        doc_type=doc_type
    )


@employees_bp.route("/documents/upload", methods=["POST"])
@login_required
def upload_document():
    """
    Upload a secure employee document.
    - Standard employees can upload documents for themselves.
    - Admins can upload official letters/documents for any designated employee.
    """
    # Determine target employee
    if current_user.is_admin:
        emp_id = request.form.get("employee_id", type=int)
        if not emp_id and current_user.employee:
            emp_id = current_user.employee.id
    else:
        if not current_user.employee:
            abort(403)
        emp_id = current_user.employee.id

    employee = Employee.query.get_or_404(emp_id)

    file = request.files.get("document_file")
    doc_name = request.form.get("document_name", "").strip()
    doc_type = resolve_custom_text(request.form, "document_type", "custom_document_type", default="Other", max_len=80)
    notes = request.form.get("notes", "").strip()

    if not file or not file.filename:
        flash("Please select a document file to upload.", "danger")
        return redirect(url_for("employees.documents_list"))

    orig_filename = secure_filename(file.filename)
    ext = os.path.splitext(orig_filename)[1].lower()
    if ext not in ALLOWED_DOC_EXTENSIONS:
        flash(f"Invalid document format '{ext}'. Allowed types: PDF, JPG, PNG, DOCX.", "danger")
        return redirect(url_for("employees.documents_list"))

    # File size check
    file.seek(0, os.SEEK_END)
    size = file.tell()
    file.seek(0)
    if size > MAX_DOC_SIZE:
        flash("Document file too large. Maximum allowed size is 5MB.", "danger")
        return redirect(url_for("employees.documents_list"))

    safe_title = doc_name or os.path.splitext(orig_filename)[0]
    unique_filename = f"doc_emp{employee.id}_{uuid.uuid4().hex[:10]}{ext}"
    try:
        upload_dir = get_upload_dir("documents")
        abs_path = os.path.join(upload_dir, unique_filename)
        file.save(abs_path)
    except RuntimeError as re:
        flash(f"Upload failed: {str(re)}", "danger")
        return redirect(url_for("employees.documents_list"))

    # Determine status: auto-approve for admins, pending/approved for employees
    status = "Approved" if current_user.is_admin else "Submitted"

    doc = EmployeeDocument(
        employee_id=employee.id,
        document_name=safe_title,
        document_type=doc_type,
        file_path=unique_filename,
        file_size=size,
        mime_type=file.content_type or "application/octet-stream",
        status=status,
        notes=notes or None,
        uploaded_by_id=current_user.id
    )
    db.session.add(doc)
    db.session.commit()

    flash(f"Document '{safe_title}' uploaded successfully.", "success")
    return redirect(url_for("employees.documents_list"))


@employees_bp.route("/documents/<int:doc_id>/download")
@login_required
def download_document(doc_id):
    """
    Secure document download with authorization checks:
    - Standard employees can only download their own documents.
    - Admins can download all company employee documents.
    """
    doc = EmployeeDocument.query.get_or_404(doc_id)

    # Privacy verification
    if not current_user.is_admin:
        if not current_user.employee or current_user.employee.id != doc.employee_id:
            abort(403)

    upload_dir = get_upload_dir("documents")
    # Clean filename without path traversal
    filename = os.path.basename(doc.file_path)
    file_on_disk = os.path.join(upload_dir, filename)

    if not os.path.isfile(file_on_disk):
        flash("The requested document file could not be found on the server storage.", "warning")
        return redirect(url_for("employees.documents_list"))

    # Determine friendly download filename
    ext = os.path.splitext(filename)[1]
    download_name = f"{secure_filename(doc.document_name)}{ext}"

    return send_from_directory(
        upload_dir,
        filename,
        as_attachment=True,
        download_name=download_name
    )


@employees_bp.route("/documents/<int:doc_id>/delete", methods=["POST"])
@login_required
def delete_document(doc_id):
    """Delete document (admin or document owner)."""
    doc = EmployeeDocument.query.get_or_404(doc_id)
    if not current_user.is_admin and (not current_user.employee or current_user.employee.id != doc.employee_id):
        abort(403)

    # Remove physical file if present
    upload_dir = get_upload_dir("documents")
    file_path = os.path.join(upload_dir, os.path.basename(doc.file_path))
    if os.path.exists(file_path):
        try:
            os.remove(file_path)
        except OSError:
            pass

    name = doc.document_name
    db.session.delete(doc)
    db.session.commit()
    flash(f"Document '{name}' deleted.", "success")
    return redirect(url_for("employees.documents_list"))


# ── Employee Self-Service: Company Policies ─────────────────
@employees_bp.route("/policies")
@login_required
def policies_list():
    """
    Company Policies and HR Guidelines:
    - All employees can view and download guidelines.
    - Admins can add, edit, or delete policy guidelines.
    """
    cat_filter = request.args.get("category", "").strip()
    q = request.args.get("q", "").strip()

    query = CompanyPolicy.query
    if cat_filter:
        query = query.filter_by(category=cat_filter)
    if q:
        query = query.filter(
            db.or_(
                CompanyPolicy.title.ilike(f"%{q}%"),
                CompanyPolicy.description.ilike(f"%{q}%")
            )
        )

    policies = query.order_by(CompanyPolicy.category.asc(), CompanyPolicy.title.asc()).all()
    categories = [
        "General HR",
        "Leave & Attendance",
        "Code of Conduct",
        "POSH & Workplace Safety",
        "IT & Data Security",
        "Compensation & Benefits",
        "Travel & Expense"
    ]
    return render_template(
        "employees/policies.html",
        policies=policies,
        categories=categories,
        cat_filter=cat_filter,
        q=q
    )


@employees_bp.route("/policies/add", methods=["POST"])
@login_required
@admin_required
def add_policy():
    """Add a new company policy (Admin only)."""
    title = request.form.get("title", "").strip()
    category = resolve_custom_text(request.form, "category", "custom_category", default="General HR", max_len=80)
    description = request.form.get("description", "").strip()
    version = request.form.get("version", "1.0").strip()
    eff_date_str = request.form.get("effective_date", "").strip()

    if not title:
        flash("Policy title is required.", "danger")
        return redirect(url_for("employees.policies_list"))

    eff_date = None
    if eff_date_str:
        from datetime import datetime
        try:
            eff_date = datetime.strptime(eff_date_str, "%Y-%m-%d").date()
        except ValueError:
            eff_date = None

    file_name = None
    file = request.files.get("policy_file")
    if file and file.filename:
        orig = secure_filename(file.filename)
        ext = os.path.splitext(orig)[1].lower()
        if ext not in [".pdf", ".docx", ".txt"]:
            flash("Policy document must be a PDF or DOCX file.", "danger")
            return redirect(url_for("employees.policies_list"))
        file_name = f"policy_{uuid.uuid4().hex[:8]}{ext}"
        try:
            save_dir = get_upload_dir("policies")
            file.save(os.path.join(save_dir, file_name))
        except RuntimeError as re:
            flash(f"Policy upload failed: {str(re)}", "danger")
            return redirect(url_for("employees.policies_list"))

    policy = CompanyPolicy(
        title=title,
        category=category,
        description=description or None,
        file_path=file_name,
        version=version or "1.0",
        effective_date=eff_date,
        created_by_id=current_user.id
    )
    db.session.add(policy)
    db.session.commit()
    flash(f"Company policy '{title}' published successfully.", "success")
    return redirect(url_for("employees.policies_list"))


@employees_bp.route("/policies/<int:policy_id>/download")
@login_required
def download_policy(policy_id):
    """Download attached policy file."""
    policy = CompanyPolicy.query.get_or_404(policy_id)
    if not policy.file_path:
        flash("No downloadable document attached to this policy.", "warning")
        return redirect(url_for("employees.policies_list"))

    save_dir = get_upload_dir("policies")
    ext = os.path.splitext(policy.file_path)[1]
    filename = os.path.basename(policy.file_path)
    file_on_disk = os.path.join(save_dir, filename)

    if not os.path.isfile(file_on_disk):
        flash("The requested policy file could not be found on the server storage.", "warning")
        return redirect(url_for("employees.policies_list"))

    download_name = f"{secure_filename(policy.title)}_v{policy.version}{ext}"

    return send_from_directory(
        save_dir,
        filename,
        as_attachment=True,
        download_name=download_name
    )


@employees_bp.route("/policies/<int:policy_id>/delete", methods=["POST"])
@login_required
@admin_required
def delete_policy(policy_id):
    """Delete policy (Admin only)."""
    policy = CompanyPolicy.query.get_or_404(policy_id)
    if policy.file_path:
        save_dir = get_upload_dir("policies")
        target_path = os.path.join(save_dir, os.path.basename(policy.file_path))
        if os.path.exists(target_path):
            try:
                os.remove(target_path)
            except OSError:
                pass

    title = policy.title
    db.session.delete(policy)
    db.session.commit()
    flash(f"Policy '{title}' deleted successfully.", "success")
    return redirect(url_for("employees.policies_list"))


@employees_bp.route("/<int:emp_id>/view")
@login_required
def view_employee(emp_id):
    """Complete employee profile view showing 10 profile sections, job, salary, attendance, and documents."""
    employee = Employee.query.get_or_404(emp_id)

    # Permission check: Admin/HR can view all; Supervisor can view subordinates; Employee can view self
    if not current_user.is_hr_or_admin:
        is_self = current_user.employee and current_user.employee.id == employee.id
        is_team_member = (
            current_user.is_supervisor
            and current_user.employee
            and (employee.manager_id == current_user.employee.id or employee.department_id == current_user.employee.department_id)
        )
        if not (is_self or is_team_member):
            abort(403)

    # Sensitive salary details (Admin & HR only)
    salary = None
    if current_user.is_hr_or_admin:
        salary = EmployeeSalary.query.filter_by(employee_id=employee.id).first()

    profile = employee.profile
    if not profile:
        profile = EmployeeProfile(employee_id=employee.id, work_location=employee.location or "Bengaluru")
        db.session.add(profile)
        db.session.commit()

    completion_info = profile.calculate_completion()
    db.session.commit()

    # Documents
    documents = EmployeeDocument.query.filter_by(employee_id=employee.id).order_by(EmployeeDocument.created_at.desc()).all()

    # Managers list for admin/HR assignment
    managers = []
    if current_user.is_hr_or_admin:
        managers = Employee.query.filter(Employee.id != employee.id, Employee.status == AccountStatus.ACTIVE).order_by(Employee.full_name).all()

    recent_attendance = (
        Attendance.query.filter_by(employee_id=employee.id)
        .order_by(Attendance.date.desc())
        .limit(10)
        .all()
    )
    recent_leaves = (
        LeaveRequest.query.filter_by(employee_id=employee.id)
        .order_by(LeaveRequest.created_at.desc())
        .limit(5)
        .all()
    )

    return render_template(
        "employees/view.html",
        employee=employee,
        profile=profile,
        salary=salary,
        documents=documents,
        managers=managers,
        recent_attendance=recent_attendance,
        recent_leaves=recent_leaves,
        completion_info=completion_info,
        active_tab=request.args.get("tab", "personal"),
    )


@employees_bp.route("/<int:emp_id>/profile/update", methods=["POST"])
@login_required
def update_employee_profile_sections(emp_id):
    """
    Update detailed sections of an employee profile (10 comprehensive sections + legacy aliases).
    - Admins & HR can update all sections.
    - Employees & Supervisors can update permitted personal/self-service sections on their own profile.
    """
    employee = Employee.query.get_or_404(emp_id)

    if not current_user.is_hr_or_admin and (not current_user.employee or current_user.employee.id != employee.id):
        abort(403)

    section = request.form.get("section", "personal").strip()
    next_target = request.form.get("next_target", "").strip().lower()
    profile = EmployeeProfile.query.filter_by(employee_id=employee.id).first()
    if not profile:
        profile = EmployeeProfile(employee_id=employee.id, work_location=employee.location or "Bengaluru")
        db.session.add(profile)
        db.session.flush()

    def _redirect_after(tab_name):
        if next_target == "onboarding" and current_user.is_hr_or_admin:
            return redirect(url_for("employees.onboarding", emp_id=employee.id, tab=tab_name))
        if next_target == "view" or (current_user.is_hr_or_admin and (not current_user.employee or current_user.employee.id != employee.id)):
            return redirect(url_for("employees.view_employee", emp_id=employee.id, tab=tab_name))
        return redirect(url_for("employees.profile", tab=tab_name))

    if section == "personal":
        # 1. Personal Information
        dob_str = request.form.get("date_of_birth", "").strip()
        if dob_str:
            try:
                dob_val = datetime.strptime(dob_str, "%Y-%m-%d").date()
                if dob_val >= date.today():
                    flash("Date of birth must be in the past.", "danger")
                    return _redirect_after(section)
                profile.date_of_birth = dob_val
            except ValueError:
                flash("Invalid date of birth format.", "danger")
                return _redirect_after(section)
        profile.gender = request.form.get("gender", profile.gender) or None
        profile.marital_status = request.form.get("marital_status", profile.marital_status) or None
        profile.blood_group = request.form.get("blood_group", "").strip() or None
        profile.nationality = request.form.get("nationality", "Indian").strip() or "Indian"

        # Allow combined personal+contact+address submission if fields present (backward compatibility)
        if "personal_email" in request.form:
            pe = request.form.get("personal_email", "").strip()
            if pe and not re.match(r"^[\w\.-]+@[\w\.-]+\.\w+$", pe):
                flash("Please enter a valid personal email address.", "danger")
                return _redirect_after(section)
            profile.personal_email = pe or None
        if "personal_phone" in request.form:
            profile.personal_phone = request.form.get("personal_phone", "").strip() or None
        if "current_address" in request.form:
            profile.current_address = request.form.get("current_address", "").strip() or None
        if "permanent_address" in request.form:
            profile.permanent_address = request.form.get("permanent_address", "").strip() or None
        if "phone" in request.form:
            phone = request.form.get("phone", "").strip()
            if phone:
                employee.phone = phone

    elif section == "contact":
        # 2. Contact Information
        pe = request.form.get("personal_email", "").strip()
        if pe and not re.match(r"^[\w\.-]+@[\w\.-]+\.\w+$", pe):
            flash("Please enter a valid personal email address.", "danger")
            return _redirect_after(section)
        profile.personal_email = pe or None
        profile.personal_phone = request.form.get("personal_phone", "").strip() or None
        phone = request.form.get("phone", "").strip()
        if phone:
            employee.phone = phone

    elif section == "address":
        # 3. Address & Location
        profile.current_address = request.form.get("current_address", "").strip() or None
        profile.permanent_address = request.form.get("permanent_address", "").strip() or None
        profile.city = request.form.get("city", "").strip() or None
        profile.state = request.form.get("state", "").strip() or None
        profile.pincode = request.form.get("pincode", "").strip() or None
        profile.country = request.form.get("country", "India").strip() or "India"
        work_loc = request.form.get("work_location", "").strip()
        if work_loc:
            profile.work_location = work_loc
            employee.location = work_loc

    elif section == "education":
        # 4. Education Details (and backward compat for experience fields if included)
        profile.highest_qualification = request.form.get("highest_qualification", "").strip() or None
        profile.institution_university = request.form.get("institution_university", "").strip() or None
        grad_year_raw = request.form.get("graduation_year", "").strip()
        if grad_year_raw:
            try:
                gy = int(grad_year_raw)
                if gy < 1950 or gy > 2035:
                    flash("Graduation year must be between 1950 and 2035.", "danger")
                    return _redirect_after(section)
                profile.graduation_year = gy
            except ValueError:
                flash("Graduation year must be a valid 4-digit year.", "danger")
                return _redirect_after(section)
        else:
            profile.graduation_year = None
        if "education_details" in request.form:
            profile.education_details = request.form.get("education_details", "").strip() or None
        if "previous_company" in request.form:
            profile.previous_company = request.form.get("previous_company", "").strip() or None
        if "previous_designation" in request.form:
            profile.previous_designation = request.form.get("previous_designation", "").strip() or None
        if "total_experience_years" in request.form:
            tot_exp = request.form.get("total_experience_years", type=float)
            if tot_exp is not None and tot_exp < 0:
                flash("Experience years cannot be negative.", "danger")
                return _redirect_after(section)
            profile.total_experience_years = tot_exp if tot_exp is not None else profile.total_experience_years

    elif section == "skills":
        # 5. Skills
        profile.skills = request.form.get("skills", "").strip() or None

    elif section == "certifications":
        # 6. Certifications
        profile.certifications = request.form.get("certifications", "").strip() or None

    elif section == "experience":
        # 7. Work Experience
        profile.previous_company = request.form.get("previous_company", "").strip() or None
        profile.previous_designation = request.form.get("previous_designation", "").strip() or None
        tot_exp_raw = request.form.get("total_experience_years", "").strip()
        if tot_exp_raw:
            try:
                tot_exp = float(tot_exp_raw)
                if tot_exp < 0 or tot_exp > 70:
                    flash("Total experience years must be between 0 and 70.", "danger")
                    return _redirect_after(section)
                profile.total_experience_years = tot_exp
            except ValueError:
                flash("Total experience must be a valid number.", "danger")
                return _redirect_after(section)
        profile.work_experience_details = request.form.get("work_experience_details", "").strip() or None

    elif section in ("emergency", "family"):
        # 8. Emergency Contact & Family
        profile.father_name = request.form.get("father_name", "").strip() or None
        profile.mother_name = request.form.get("mother_name", "").strip() or None
        profile.spouse_name = request.form.get("spouse_name", "").strip() or None
        profile.dependents_info = request.form.get("dependents_info", "").strip() or None
        profile.emergency_contact_name = request.form.get("emergency_contact_name", "").strip() or None
        profile.emergency_contact_relation = request.form.get("emergency_contact_relation", "").strip() or None
        profile.emergency_contact_phone = request.form.get("emergency_contact_phone", "").strip() or None
        profile.emergency_contact_address = request.form.get("emergency_contact_address", "").strip() or None

    elif section == "identity":
        # Restricted to Admin / HR
        if not current_user.is_hr_or_admin:
            abort(403)
        aadhaar = request.form.get("aadhaar_number", "").strip()
        pan = request.form.get("pan_number", "").strip().upper()
        if aadhaar:
            profile.aadhaar_number = aadhaar
        if pan:
            profile.pan_number = pan
        profile.passport_number = request.form.get("passport_number", "").strip() or None
        passport_exp = request.form.get("passport_expiry", "").strip()
        if passport_exp:
            try:
                profile.passport_expiry = datetime.strptime(passport_exp, "%Y-%m-%d").date()
            except ValueError:
                pass
        profile.driving_licence = request.form.get("driving_licence", "").strip() or None
        profile.uan_number = request.form.get("uan_number", "").strip() or None
        profile.pf_account_number = request.form.get("pf_account_number", "").strip() or None
        profile.esic_number = request.form.get("esic_number", "").strip() or None

    elif section == "employment":
        # Restricted to Admin / HR
        if not current_user.is_hr_or_admin:
            abort(403)
        profile.employment_type = resolve_custom_text(request.form, "employment_type", "custom_employment_type", default="Full-Time", max_len=50)
        work_loc = request.form.get("work_location", "").strip() or "Bengaluru"
        profile.work_location = work_loc
        employee.location = work_loc
        manager_id = request.form.get("manager_id", type=int)
        if manager_id and manager_id == employee.id:
            flash("An employee cannot be designated as their own reporting manager.", "warning")
            return _redirect_after(section)
        employee.manager_id = manager_id if manager_id else None

        prob_date = request.form.get("probation_end_date", "").strip()
        if prob_date:
            try:
                profile.probation_end_date = datetime.strptime(prob_date, "%Y-%m-%d").date()
            except ValueError:
                pass
        conf_date = request.form.get("confirmation_date", "").strip()
        if conf_date:
            try:
                profile.confirmation_date = datetime.strptime(conf_date, "%Y-%m-%d").date()
            except ValueError:
                pass

    elif section == "banking":
        # 9. Bank & Other Relevant Details (Restricted to Admin / HR)
        if not current_user.is_hr_or_admin:
            abort(403)
        profile.account_holder_name = request.form.get("account_holder_name", "").strip() or None
        profile.bank_branch = request.form.get("bank_branch", "").strip() or None
        bank_name = request.form.get("bank_name", "").strip() or None
        account_number = request.form.get("account_number", "").strip() or None
        ifsc_code = request.form.get("ifsc_code", "").strip().upper() or None

        if account_number:
            profile.bank_account_number = account_number
        elif request.form.get("clear_bank_account") == "true":
            profile.bank_account_number = ""

        if "aadhaar_number" in request.form and request.form.get("aadhaar_number", "").strip():
            profile.aadhaar_number = request.form.get("aadhaar_number").strip()
        if "pan_number" in request.form and request.form.get("pan_number", "").strip():
            profile.pan_number = request.form.get("pan_number").strip().upper()
        if "uan_number" in request.form:
            profile.uan_number = request.form.get("uan_number", "").strip() or None
        if "pf_account_number" in request.form:
            profile.pf_account_number = request.form.get("pf_account_number", "").strip() or None
        if "esic_number" in request.form:
            profile.esic_number = request.form.get("esic_number", "").strip() or None
        if "other_details" in request.form:
            profile.other_details = request.form.get("other_details", "").strip() or None
        if "employment_type" in request.form:
            profile.employment_type = resolve_custom_text(request.form, "employment_type", "custom_employment_type", default="Full-Time", max_len=50)
        if "manager_id" in request.form:
            mgr_id = request.form.get("manager_id", type=int)
            if mgr_id and mgr_id != employee.id:
                employee.manager_id = mgr_id
            elif not mgr_id:
                employee.manager_id = None

        salary = EmployeeSalary.query.filter_by(employee_id=employee.id).first()
        if not salary and (bank_name or account_number):
            salary = EmployeeSalary(employee_id=employee.id)
            db.session.add(salary)
        if salary:
            if bank_name:
                salary.bank_name = bank_name
            if account_number:
                salary.account_number = account_number
            if ifsc_code:
                salary.ifsc_code = ifsc_code

    comp = profile.calculate_completion()
    db.session.commit()
    try:
        from app.notifications.service import create_notification
        if comp["percentage"] >= 60 and employee.user_id:
            create_notification(
                user_id=employee.user_id,
                title="Onboarding Milestone Reached",
                message=f"Your employee profile is {comp['percentage']}% complete ({comp['completed_count']}/{comp['total_sections']} sections).",
                category="onboarding",
                link_url=url_for("employees.onboarding", emp_id=employee.id),
                dedup_key=f"onb_pct_{employee.id}_{comp['percentage']}",
            )
    except Exception:
        pass
    flash(f"Profile section '{section.capitalize()}' updated successfully.", "success")
    return _redirect_after(section)


# ── Department Management ───────────────────────────────────────────────────

@employees_bp.route("/departments")
@login_required
@admin_required
def departments_list():
    """List, search, and manage organizational departments."""
    q = request.args.get("q", "").strip()
    query = Department.query
    if q:
        query = query.filter(
            db.or_(
                Department.name.ilike(f"%{q}%"),
                Department.description.ilike(f"%{q}%")
            )
        )
    departments = query.order_by(Department.name.asc()).all()
    return render_template("employees/departments.html", departments=departments, q=q)


@employees_bp.route("/departments/add", methods=["POST"])
@login_required
@admin_required
def add_department():
    """Create a new department."""
    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()

    if not name:
        flash("Department name is required.", "danger")
        return redirect(url_for("employees.departments_list"))

    if Department.query.filter_by(name=name).first():
        flash(f"Department '{name}' already exists.", "warning")
        return redirect(url_for("employees.departments_list"))

    dept = Department(name=name, description=description)
    db.session.add(dept)
    db.session.commit()
    flash(f"Department '{name}' created successfully.", "success")
    return redirect(url_for("employees.departments_list"))


@employees_bp.route("/departments/<int:dept_id>/edit", methods=["POST"])
@login_required
@admin_required
def edit_department(dept_id):
    """Edit department details."""
    dept = Department.query.get_or_404(dept_id)
    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()

    if not name:
        flash("Department name is required.", "danger")
        return redirect(url_for("employees.departments_list"))

    existing = Department.query.filter_by(name=name).first()
    if existing and existing.id != dept_id:
        flash(f"Another department with name '{name}' already exists.", "warning")
        return redirect(url_for("employees.departments_list"))

    dept.name = name
    dept.description = description
    db.session.commit()
    flash(f"Department '{name}' updated successfully.", "success")
    return redirect(url_for("employees.departments_list"))


@employees_bp.route("/departments/<int:dept_id>/delete", methods=["POST"])
@login_required
@admin_required
def delete_department(dept_id):
    """Safely delete department if no employees are currently assigned."""
    dept = Department.query.get_or_404(dept_id)
    assigned_count = Employee.query.filter_by(department_id=dept.id).count()
    if assigned_count > 0:
        flash(f"Cannot delete department '{dept.name}' because {assigned_count} employee(s) are assigned to it.", "danger")
        return redirect(url_for("employees.departments_list"))

    db.session.delete(dept)
    db.session.commit()
    flash(f"Department '{dept.name}' deleted successfully.", "info")
    return redirect(url_for("employees.departments_list"))


# ── Designation Management ───────────────────────────────────────────────────

@employees_bp.route("/designations")
@login_required
@admin_required
def designations_list():
    """List and manage designations associated with departments."""
    q = request.args.get("q", "").strip()
    dept_id = request.args.get("dept", type=int)

    query = Designation.query
    if q:
        query = query.filter(Designation.name.ilike(f"%{q}%"))
    if dept_id:
        query = query.filter_by(department_id=dept_id)

    designations = query.order_by(Designation.name.asc()).all()
    departments = Department.query.order_by(Department.name.asc()).all()
    return render_template(
        "employees/designations.html",
        designations=designations,
        departments=departments,
        selected_dept=dept_id,
        q=q
    )


@employees_bp.route("/designations/add", methods=["POST"])
@login_required
@admin_required
def add_designation():
    """Add new designation."""
    name = request.form.get("name", "").strip()
    dept_id = request.form.get("department_id", type=int)
    description = request.form.get("description", "").strip()

    if not name:
        flash("Designation title is required.", "danger")
        return redirect(url_for("employees.designations_list"))

    if Designation.query.filter_by(name=name).first():
        flash(f"Designation '{name}' already exists.", "warning")
        return redirect(url_for("employees.designations_list"))

    desig = Designation(name=name, department_id=dept_id or None, description=description)
    db.session.add(desig)
    db.session.commit()
    flash(f"Designation '{name}' created successfully.", "success")
    return redirect(url_for("employees.designations_list"))


@employees_bp.route("/designations/<int:desig_id>/edit", methods=["POST"])
@login_required
@admin_required
def edit_designation(desig_id):
    """Edit designation details."""
    desig = Designation.query.get_or_404(desig_id)
    name = request.form.get("name", "").strip()
    dept_id = request.form.get("department_id", type=int)
    description = request.form.get("description", "").strip()

    if not name:
        flash("Designation title is required.", "danger")
        return redirect(url_for("employees.designations_list"))

    existing = Designation.query.filter_by(name=name).first()
    if existing and existing.id != desig_id:
        flash(f"Another designation with name '{name}' already exists.", "warning")
        return redirect(url_for("employees.designations_list"))

    desig.name = name
    desig.department_id = dept_id or None
    desig.description = description
    db.session.commit()
    flash(f"Designation '{name}' updated successfully.", "success")
    return redirect(url_for("employees.designations_list"))


@employees_bp.route("/<int:emp_id>/toggle", methods=["POST"])
@login_required
@admin_required
def toggle_status(emp_id):
    employee = Employee.query.get_or_404(emp_id)
    if employee.status == AccountStatus.ACTIVE:
        employee.status = AccountStatus.INACTIVE
        if employee.user:
            employee.user.is_active = False
        msg = f"{employee.full_name} deactivated."
    else:
        employee.status = AccountStatus.ACTIVE
        if employee.user:
            employee.user.is_active = True
        msg = f"{employee.full_name} activated."
    db.session.commit()
    flash(msg, "success")
    return redirect(url_for("employees.list_employees"))


# ── Bulk Import & Export Routes ───────────────────────────────────────────────

@employees_bp.route("/export")
@login_required
@admin_required
def export_employees():
    """
    Export current filtered or full employee roster to Excel (.xlsx) or CSV.
    """
    from flask import Response, make_response
    q = request.args.get("q", "").strip()
    dept_filter = request.args.get("dept", "")
    status_filter = request.args.get("status", "")
    calendar_year_filter = request.args.get("calendar_year", "")
    fmt = request.args.get("format", "excel").lower()

    query = Employee.query
    if q:
        query = query.filter(
            db.or_(
                Employee.full_name.ilike(f"%{q}%"),
                Employee.employee_id.ilike(f"%{q}%"),
                Employee.email.ilike(f"%{q}%"),
                Employee.designation.ilike(f"%{q}%"),
            )
        )
    if dept_filter:
        query = query.filter_by(department_id=int(dept_filter))
    if status_filter:
        status_val = AccountStatus.ACTIVE if status_filter == "active" else AccountStatus.INACTIVE
        query = query.filter_by(status=status_val)
    if calendar_year_filter:
        try:
            cy_obj = CalendarYear.query.get(int(calendar_year_filter))
            if cy_obj:
                start_dt = datetime.combine(cy_obj.start_date, datetime.min.time())
                end_dt = datetime.combine(cy_obj.end_date, datetime.max.time())
                query = query.filter(Employee.date_joined >= start_dt, Employee.date_joined <= end_dt)
        except (ValueError, TypeError):
            pass

    records = query.order_by(Employee.employee_id.asc()).all()

    if fmt == "csv":
        si = io.StringIO()
        cw = csv.writer(si)
        cw.writerow(["Employee ID", "Full Name", "Email", "Department", "Designation", "Joining Year", "Joining Date", "Status"])
        for e in records:
            cw.writerow([
                e.employee_id,
                e.full_name,
                e.email,
                e.department.name if e.department else "—",
                e.designation or "—",
                e.joining_calendar_year.name if e.joining_calendar_year else "—",
                e.date_joined.strftime("%Y-%m-%d") if e.date_joined else "—",
                e.status.value.title() if hasattr(e.status, "value") else str(e.status).title()
            ])
        output = make_response(si.getvalue())
        output.headers["Content-Disposition"] = f"attachment; filename=Employee_Roster_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
        output.headers["Content-type"] = "text/csv; charset=utf-8"
        return output

    # Excel Export using openpyxl
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from flask import send_file

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Employee Directory"
        ws.views.sheetView[0].showGridLines = True

        title_font = Font(name="Calibri", size=15, bold=True, color="0B192C")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
        thin_border = Border(
            left=Side(style="thin", color="CBD5E1"),
            right=Side(style="thin", color="CBD5E1"),
            top=Side(style="thin", color="CBD5E1"),
            bottom=Side(style="thin", color="CBD5E1"),
        )

        ws.cell(row=1, column=1, value="HRMS360 — Workforce Personnel Directory").font = title_font
        ws.cell(row=2, column=1, value=f"Generated on {datetime.now().strftime('%d %B %Y at %I:%M %p')} | Total Records: {len(records)}").font = Font(size=9, color="64748B", italic=True)

        headers = ["Employee ID", "Full Name", "Email", "Department", "Designation", "Joining Year", "Joining Date", "Status"]
        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=4, column=col_idx, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center" if col_idx in [1, 6, 7, 8] else "left", vertical="center")
            cell.border = thin_border
        ws.row_dimensions[4].height = 26

        for r_idx, e in enumerate(records, start=5):
            ws.cell(row=r_idx, column=1, value=e.employee_id).alignment = Alignment(horizontal="center")
            ws.cell(row=r_idx, column=2, value=e.full_name)
            ws.cell(row=r_idx, column=3, value=e.email)
            ws.cell(row=r_idx, column=4, value=e.department.name if e.department else "—")
            ws.cell(row=r_idx, column=5, value=e.designation or "—")
            ws.cell(row=r_idx, column=6, value=e.joining_calendar_year.name if e.joining_calendar_year else "—").alignment = Alignment(horizontal="center")
            ws.cell(row=r_idx, column=7, value=e.date_joined.strftime("%d %b %Y") if e.date_joined else "—").alignment = Alignment(horizontal="center")
            
            st_cell = ws.cell(row=r_idx, column=8, value=e.status.value.title() if hasattr(e.status, "value") else str(e.status).title())
            st_cell.alignment = Alignment(horizontal="center")
            if (e.status.value if hasattr(e.status, "value") else str(e.status)).lower() == "active":
                st_cell.font = Font(color="047857", bold=True)
            else:
                st_cell.font = Font(color="B91C1C", bold=True)

            for col_idx in range(1, 9):
                ws.cell(row=r_idx, column=col_idx).border = thin_border
            ws.row_dimensions[r_idx].height = 20

        col_widths = {1: 16, 2: 26, 3: 32, 4: 20, 5: 24, 6: 22, 7: 18, 8: 16}
        for col_idx, width in col_widths.items():
            ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = width

        out = io.BytesIO()
        wb.save(out)
        out.seek(0)

        filename = f"HRMS360_Employees_Export_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
        return send_file(out, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", as_attachment=True, download_name=filename)
    except Exception as e:
        flash(f"Excel export failed: {str(e)}. Falling back to CSV.", "warning")
        return redirect(url_for("employees.export_employees", format="csv", q=q, dept=dept_filter, status=status_filter, calendar_year=calendar_year_filter))


@employees_bp.route("/import/template")
@login_required
@admin_required
def download_import_template():
    """Download formatted Excel (.xlsx) template for bulk employee import."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from flask import send_file

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Employee Import Template"

    headers = [
        "employee_id", "full_name", "email", "phone", "department",
        "designation", "location", "company_name", "role", "date_joined",
        "username", "password", "highest_qualification", "skills"
    ]
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    req_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    opt_fill = PatternFill(start_color="334155", end_color="334155", fill_type="solid")
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = req_fill if h in ("full_name", "email") else opt_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = thin_border
        ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = 20

    # Sample row
    sample = [
        "", "Rohan Verma", "rohan.verma@hrms360.com", "+91 98765 43210",
        "Information Technology", "Software Developer", "Bengaluru",
        _get_company_display_name(), "Employee", date.today().strftime("%Y-%m-%d"),
        "rohan.verma", "Welcome@123", "B.Tech Computer Science", "Python, Flask, SQL"
    ]
    for col_idx, val in enumerate(sample, start=1):
        c = ws.cell(row=2, column=col_idx, value=val)
        c.border = thin_border

    ws.row_dimensions[1].height = 24
    ws.row_dimensions[2].height = 20

    # Instructions sheet
    ws2 = wb.create_sheet("Instructions")
    ws2.cell(row=1, column=1, value="HRMS360 — Employee Bulk Excel Import Guide").font = Font(size=13, bold=True, color="0B192C")
    notes = [
        ("Required Columns:", "full_name, email (must be unique and valid email format)"),
        ("Employee ID:", "Leave employee_id blank for automatic sequential ID (EMPXXX), or enter a unique custom ID."),
        ("Role Values:", "Employee, HR, Supervisor, Admin (defaults to Employee if omitted)."),
        ("Date Format:", "YYYY-MM-DD (e.g. 2026-12-01)."),
        ("Default Password:", "Leave password blank to assign 'Welcome@123'."),
    ]
    for idx, (k, v) in enumerate(notes, start=3):
        ws2.cell(row=idx, column=1, value=k).font = Font(bold=True)
        ws2.cell(row=idx, column=2, value=v)
    ws2.column_dimensions["A"].width = 22
    ws2.column_dimensions["B"].width = 75

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return send_file(
        out,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name="HRMS360_Employee_Import_Template.xlsx",
    )


@employees_bp.route("/import", methods=["POST"])
@login_required
@admin_required
def import_employees():
    """
    Bulk import workforce members via Excel (.xlsx) or CSV file.
    Validates file format, required columns, prevents duplicate records,
    and records row-level errors in session['last_import_report'].
    """
    file = request.files.get("excel_file") or request.files.get("csv_file")
    if not file or not file.filename:
        flash("Please select an Excel (.xlsx) or CSV file to upload.", "danger")
        return redirect(url_for("employees.list_employees"))

    fname_lower = file.filename.lower()
    is_excel = fname_lower.endswith(".xlsx")
    is_csv = fname_lower.endswith(".csv")
    if not (is_excel or is_csv):
        flash("Invalid file format. Please upload an Excel (.xlsx) or CSV (.csv) file.", "danger")
        return redirect(url_for("employees.list_employees"))

    email_pattern = re.compile(r"^[\w\.-]+@[\w\.-]+\.\w+$")

    try:
        rows_with_num = []
        raw_headers = []

        if is_excel:
            import openpyxl
            wb = openpyxl.load_workbook(file.stream, data_only=True)
            ws = wb.active
            sheet_rows = list(ws.iter_rows(values_only=True))
            if not sheet_rows:
                flash("The uploaded Excel file is empty.", "danger")
                return redirect(url_for("employees.list_employees"))
            raw_headers = [str(h).strip().lower().replace(" ", "_") if h is not None else "" for h in sheet_rows[0]]
            for r_idx, row_vals in enumerate(sheet_rows[1:], start=2):
                if all(v is None or str(v).strip() == "" for v in row_vals):
                    continue
                row_dict = {}
                for c_idx, key in enumerate(raw_headers):
                    if key:
                        val = row_vals[c_idx] if c_idx < len(row_vals) else None
                        if isinstance(val, (datetime, date)):
                            row_dict[key] = val.strftime("%Y-%m-%d")
                        else:
                            row_dict[key] = str(val).strip() if val is not None else ""
                rows_with_num.append((r_idx, row_dict))
        else:
            stream = io.StringIO(file.stream.read().decode("utf-8-sig"), newline=None)
            reader = csv.DictReader(stream)
            raw_headers = [h.strip().lower().replace(" ", "_") if h else "" for h in (reader.fieldnames or [])]
            for r_idx, row in enumerate(reader, start=2):
                clean_row = {k.strip().lower().replace(" ", "_") if k else "": (v.strip() if v else "") for k, v in row.items()}
                if any(clean_row.values()):
                    rows_with_num.append((r_idx, clean_row))

        # Validate required columns in header
        has_name_col = ("full_name" in raw_headers) or ("name" in raw_headers)
        has_email_col = "email" in raw_headers
        if not (has_name_col and has_email_col):
            flash("Invalid template columns: file must include 'full_name' (or 'name') and 'email' headers.", "danger")
            return redirect(url_for("employees.list_employees"))

        imported_count = 0
        skipped_count = 0
        errors = []
        seen_emails = set()
        seen_emp_ids = set()
        seen_usernames = set()

        for row_idx, clean_row in rows_with_num:
            full_name = clean_row.get("full_name") or clean_row.get("name") or ""
            email = (clean_row.get("email") or "").lower()
            manual_emp_id = clean_row.get("employee_id") or clean_row.get("id") or ""
            phone = clean_row.get("phone") or ""
            dept_name = clean_row.get("department") or ""
            designation = clean_row.get("designation") or "Team Member"
            location = clean_row.get("location") or clean_row.get("work_location") or "Bengaluru"
            company_name = clean_row.get("company_name") or _get_company_display_name()
            role_str = clean_row.get("role") or "employee"
            password = clean_row.get("password") or "Welcome@123"
            date_joined_str = clean_row.get("date_joined") or clean_row.get("joining_date") or ""
            qual = clean_row.get("highest_qualification") or ""
            skills = clean_row.get("skills") or ""

            if not full_name:
                skipped_count += 1
                errors.append(f"Row {row_idx}: Missing required Full Name.")
                continue
            if not email:
                skipped_count += 1
                errors.append(f"Row {row_idx} ({full_name}): Missing required Email.")
                continue
            if not email_pattern.match(email):
                skipped_count += 1
                errors.append(f"Row {row_idx} ({full_name}): Invalid email format '{email}'.")
                continue
            if len(password) < 8:
                skipped_count += 1
                errors.append(f"Row {row_idx} ({full_name}): Password must be at least 8 characters.")
                continue

            # Duplicate email check (DB + current batch)
            if email in seen_emails or Employee.query.filter(db.func.lower(Employee.email) == email).first() or User.query.filter(db.func.lower(User.email) == email).first():
                skipped_count += 1
                errors.append(f"Row {row_idx} ({full_name}): Duplicate email '{email}' already exists.")
                continue

            # Employee ID check (manual must be unique; blank auto-generates)
            if manual_emp_id:
                emp_id_low = manual_emp_id.lower()
                if emp_id_low in seen_emp_ids or Employee.query.filter(db.func.lower(Employee.employee_id) == emp_id_low).first():
                    skipped_count += 1
                    errors.append(f"Row {row_idx} ({full_name}): Duplicate Employee ID '{manual_emp_id}'.")
                    continue
                emp_id = manual_emp_id
            else:
                emp_id = get_next_employee_id()
                while emp_id.lower() in seen_emp_ids:
                    num = int(re.sub(r"\D", "", emp_id) or "0") + 1
                    emp_id = f"EMP{num:03d}"

            # Username generation / duplicate check
            raw_username = clean_row.get("username") or re.sub(r"[^a-zA-Z0-9._]", "", email.split("@")[0].lower()) or emp_id.lower()
            if clean_row.get("username"):
                if raw_username.lower() in seen_usernames or User.query.filter(db.func.lower(User.username) == raw_username.lower()).first():
                    skipped_count += 1
                    errors.append(f"Row {row_idx} ({full_name}): Duplicate username '{raw_username}'.")
                    continue
                username = raw_username
            else:
                username = raw_username
                c_idx = 1
                while username.lower() in seen_usernames or User.query.filter(db.func.lower(User.username) == username.lower()).first():
                    username = f"{raw_username}{c_idx}"
                    c_idx += 1

            # Parse date_joined
            joined_dt = datetime.now()
            if date_joined_str:
                parsed_ok = False
                for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
                    try:
                        joined_dt = datetime.strptime(date_joined_str, fmt)
                        parsed_ok = True
                        break
                    except ValueError:
                        pass
                if not parsed_ok:
                    skipped_count += 1
                    errors.append(f"Row {row_idx} ({full_name}): Invalid date format '{date_joined_str}' (use YYYY-MM-DD).")
                    continue

            # Department lookup or creation
            dept = None
            if dept_name:
                dept = Department.query.filter(Department.name.ilike(dept_name)).first()
                if not dept:
                    dept = Department(name=dept_name.title())
                    db.session.add(dept)
                    db.session.flush()

            account_role = normalize_user_role(role_str)
            if account_role == UserRole.SUPERADMIN and not current_user.is_superadmin:
                account_role = UserRole.EMPLOYEE

            user = User(
                username=username,
                email=email,
                password_hash=generate_password_hash(password),
                role=account_role,
                is_active=True,
                is_verified=True,
            )
            db.session.add(user)
            db.session.flush()

            emp = Employee(
                employee_id=emp_id,
                full_name=full_name,
                email=email,
                phone=phone or None,
                department_id=dept.id if dept else None,
                designation=designation,
                company_name=company_name,
                location=location,
                status=AccountStatus.ACTIVE,
                user_id=user.id,
                date_joined=joined_dt,
            )
            db.session.add(emp)
            db.session.flush()

            prof = EmployeeProfile(
                employee_id=emp.id,
                work_location=location,
                highest_qualification=qual or None,
                skills=skills or None,
            )
            prof.calculate_completion()
            db.session.add(prof)

            seen_emails.add(email)
            seen_emp_ids.add(emp_id.lower())
            seen_usernames.add(username.lower())
            imported_count += 1

        db.session.commit()
        session["last_import_report"] = {
            "imported": imported_count,
            "skipped": skipped_count,
            "errors": errors[:50],
        }
        if imported_count > 0:
            flash(f"Successfully imported {imported_count} employee(s).", "success")
        if skipped_count > 0:
            flash(f"Skipped {skipped_count} duplicate or invalid row(s). See row-level details below.", "warning")

    except Exception as e:
        db.session.rollback()
        flash(f"Import failed: {str(e)}", "danger")

    return redirect(url_for("employees.list_employees"))

