"""
EBT System – Attendance Routes
"""

from datetime import date, datetime, time, timezone, timedelta
import calendar
from functools import wraps
from flask import Blueprint, render_template, redirect, url_for, flash, request, abort
from flask_login import login_required, current_user

from app.extensions import db
from app.models import (
    Employee, Attendance, Break, AttendanceStatus, AccountStatus,
    UserRole, Department, WorkSchedule, LeaveRequest, LeaveStatus
)
from app.time_utils import (
    utc_now, local_today, local_now, to_local, get_app_timezone,
    format_hours_mins, parse_iso_date,
)

attendance_bp = Blueprint("attendance", __name__, url_prefix="/attendance")


def _require_admin_attendance():
    if not current_user.is_admin:
        abort(403)


def _is_late_checkin(att: Attendance) -> bool:
    if not att or not att.check_in:
        return False
    local_in = to_local(att.check_in)
    if not local_in:
        return False
    sched_start = time(9, 30)
    if att.employee and att.employee.work_schedule and att.employee.work_schedule.start_time:
        # 15-minute grace window on assigned shift start time
        dt_sched = datetime.combine(att.date, att.employee.work_schedule.start_time) + timedelta(minutes=15)
        sched_start = dt_sched.time()
    return local_in.time() > sched_start


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


@attendance_bp.route("/")
@login_required
def index():
    today = local_today()
    from_date = parse_iso_date(request.args.get("from_date"))
    to_date = parse_iso_date(request.args.get("to_date"))
    dept_filter = request.args.get("dept")
    q_filter = (request.args.get("q") or "").strip()
    status_filter = (request.args.get("status") or "").strip()

    base_query = Attendance.query.join(Employee)

    if not current_user.is_admin:
        if current_user.employee:
            base_query = base_query.filter(Attendance.employee_id == current_user.employee.id)
        else:
            base_query = base_query.filter(db.false())

    if from_date:
        base_query = base_query.filter(Attendance.date >= from_date)
    if to_date:
        base_query = base_query.filter(Attendance.date <= to_date)
    if dept_filter and current_user.is_admin and str(dept_filter).isdigit():
        base_query = base_query.filter(Employee.department_id == int(dept_filter))
    if q_filter and current_user.is_admin:
        base_query = base_query.filter(
            db.or_(
                Employee.full_name.ilike(f"%{q_filter}%"),
                Employee.employee_id.ilike(f"%{q_filter}%"),
            )
        )
    if status_filter and current_user.is_admin and status_filter != "Late":
        for st in AttendanceStatus:
            if st.value == status_filter:
                base_query = base_query.filter(Attendance.status == st)
                break

    records = base_query.order_by(Attendance.date.desc(), Attendance.created_at.desc()).limit(200).all()
    if status_filter == "Late" and current_user.is_admin:
        records = [r for r in records if _is_late_checkin(r)]
    late_record_ids = {r.id for r in records if _is_late_checkin(r)}
    departments = Department.query.order_by(Department.name).all() if current_user.is_admin else []

    # ── Real Database-Backed Analytics Calculation ───────────────────────────
    # Reference target employee if employee user
    target_emp_id = current_user.employee.id if (not current_user.is_admin and current_user.employee) else None

    # Determine reference date for the 7-day trend (use to_date if provided, else today, or latest record date)
    if to_date:
        trend_end_date = to_date
    elif records:
        trend_end_date = max(today, records[0].date)
    else:
        trend_end_date = today

    # 1. Weekly Attendance Trend (Last 7 Days)
    weekly_dates = [trend_end_date - timedelta(days=i) for i in range(6, -1, -1)]
    trend_labels = [d.strftime("%a, %d %b") for d in weekly_dates]
    trend_present = []
    trend_absent = []
    trend_pct = []

    for d in weekly_dates:
        # Check approved leave for this date
        leave_q = LeaveRequest.query.filter(
            LeaveRequest.status == LeaveStatus.APPROVED,
            LeaveRequest.start_date <= d,
            LeaveRequest.end_date >= d
        )
        if target_emp_id:
            leave_q = leave_q.filter(LeaveRequest.employee_id == target_emp_id)
        leave_count = leave_q.count()

        att_q = Attendance.query.filter(Attendance.date == d)
        if target_emp_id:
            att_q = att_q.filter(Attendance.employee_id == target_emp_id)
        elif dept_filter and current_user.is_admin:
            att_q = att_q.join(Employee).filter(Employee.department_id == int(dept_filter))

        day_recs = att_q.all()
        # Count completed or present checkins
        p_count = sum(1 for r in day_recs if r.status in (AttendanceStatus.PRESENT, AttendanceStatus.HALF_DAY))

        if target_emp_id:
            # For individual employee: 1 if present, else 0; absent if 0 and not weekend and not future
            total_target = 1
            a_count = 1 if (p_count == 0 and leave_count == 0 and d <= today and d.weekday() < 5) else 0
            rate = 100.0 if p_count > 0 else 0.0
        else:
            total_target = Employee.query.filter_by(status='Active').count() or len(day_recs) or 1
            a_count = max(0, total_target - p_count - leave_count) if d <= today else 0
            rate = round((p_count / total_target * 100), 1) if total_target > 0 else 0.0

        trend_present.append(p_count)
        trend_absent.append(a_count)
        trend_pct.append(rate)

    # 2. Working Hours vs Break Hours (Last 7 active days from filtered records or weekly window)
    hours_labels = []
    hours_gross = []
    hours_break = []
    hours_net = []

    # Get completed records with check_out for accurate calculation, up to 7 distinct days
    comp_recs_by_date = {}
    for r in sorted(records, key=lambda x: x.date):
        if r.check_out and r.check_in:
            d_key = r.date.strftime("%d %b")
            if d_key not in comp_recs_by_date:
                comp_recs_by_date[d_key] = {"gross": 0.0, "break": 0.0, "net": 0.0}
            
            # Gross hours: exact delta between check_in and check_out
            if r.check_out > r.check_in:
                gross_mins = max(0.0, (r.check_out - r.check_in).total_seconds() / 60.0)
            else:
                gross_mins = 0.0

            # Break hours: validated non-negative
            break_mins = max(0.0, r.break_duration_minutes or 0.0)

            # Net working hours: gross minus breaks, bounded
            net_mins = max(0.0, gross_mins - break_mins)

            comp_recs_by_date[d_key]["gross"] += round(gross_mins / 60.0, 2)
            comp_recs_by_date[d_key]["break"] += round(break_mins / 60.0, 2)
            comp_recs_by_date[d_key]["net"] += round(net_mins / 60.0, 2)

    # Take the latest 7 days for the chart
    recent_hour_days = list(comp_recs_by_date.keys())[-7:]
    for d_key in recent_hour_days:
        hours_labels.append(d_key)
        hours_gross.append(round(comp_recs_by_date[d_key]["gross"], 1))
        hours_break.append(round(comp_recs_by_date[d_key]["break"], 1))
        hours_net.append(round(comp_recs_by_date[d_key]["net"], 1))

    # 3. Attendance Status Distribution (Present, Absent, On Approved Leave)
    # Based on records in current view/filter
    status_present_count = 0
    status_absent_count = 0
    status_leave_count = 0

    for r in records:
        if r.status in (AttendanceStatus.PRESENT, AttendanceStatus.HALF_DAY):
            status_present_count += 1
        elif r.status == AttendanceStatus.ABSENT:
            status_absent_count += 1
        elif r.status == AttendanceStatus.ON_LEAVE:
            status_leave_count += 1

    # Check leaves matching the date range or filtered records
    if records:
        earliest_rec_date = min(r.date for r in records)
        latest_rec_date = max(r.date for r in records)
    else:
        earliest_rec_date = from_date or today
        latest_rec_date = to_date or today

    leave_filter_q = LeaveRequest.query.filter(
        LeaveRequest.status == LeaveStatus.APPROVED,
        LeaveRequest.start_date <= latest_rec_date,
        LeaveRequest.end_date >= earliest_rec_date
    )
    if target_emp_id:
        leave_filter_q = leave_filter_q.filter(LeaveRequest.employee_id == target_emp_id)
    status_leave_count += leave_filter_q.count()

    # 4. Monthly Attendance Summary Metrics
    # Month reference: month of latest record or today
    ref_month = trend_end_date.month
    ref_year = trend_end_date.year
    month_name = calendar.month_name[ref_month]

    # Calculate standard working days in the month (excluding Saturdays and Sundays up to today/month end)
    _, num_days_in_month = calendar.monthrange(ref_year, ref_month)
    cutoff_day = min(num_days_in_month, today.day if (ref_year == today.year and ref_month == today.month) else num_days_in_month)
    month_working_days = sum(1 for day in range(1, cutoff_day + 1) if date(ref_year, ref_month, day).weekday() < 5)

    month_recs = [r for r in records if r.date.year == ref_year and r.date.month == ref_month]
    month_present_days = len(set(r.date for r in month_recs if r.status in (AttendanceStatus.PRESENT, AttendanceStatus.HALF_DAY)))
    
    # Calculate absent days
    month_absent_days = max(0, month_working_days - month_present_days)

    # Calculate monthly gross, break, and net hours strictly on completed shifts
    month_gross_mins = 0.0
    month_break_mins = 0.0
    month_net_mins = 0.0

    for r in month_recs:
        if r.check_in and r.check_out and r.check_out > r.check_in:
            g_m = max(0.0, (r.check_out - r.check_in).total_seconds() / 60.0)
            b_m = max(0.0, r.break_duration_minutes or 0.0)
            n_m = max(0.0, g_m - b_m)
            month_gross_mins += g_m
            month_break_mins += b_m
            month_net_mins += n_m

    month_total_work_hours = round(month_net_mins / 60.0, 1)
    month_total_break_hours = round(month_break_mins / 60.0, 1)
    month_attendance_pct = round((month_present_days / month_working_days * 100), 1) if month_working_days > 0 else 0.0

    analytics = {
        "month_name": month_name,
        "month_year": ref_year,
        "working_days": month_working_days,
        "present_days": month_present_days,
        "absent_days": month_absent_days,
        "total_work_hours": month_total_work_hours,
        "total_break_hours": month_total_break_hours,
        "attendance_pct": month_attendance_pct,
        "trend_labels": trend_labels,
        "trend_present": trend_present,
        "trend_absent": trend_absent,
        "trend_pct": trend_pct,
        "hours_labels": hours_labels,
        "hours_gross": hours_gross,
        "hours_break": hours_break,
        "hours_net": hours_net,
        "status_present": status_present_count,
        "status_absent": status_absent_count,
        "status_leave": status_leave_count,
    }

    admin_overview = None
    admin_employees = []
    emp_att_status = {}
    if current_user.is_admin:
        active_emps = Employee.query.filter_by(status=AccountStatus.ACTIVE).order_by(Employee.full_name.asc()).all()
        admin_employees = active_emps
        today_atts = Attendance.query.filter(Attendance.date == today).all()
        active_open_atts = Attendance.query.filter(Attendance.check_out.is_(None), Attendance.check_in.isnot(None)).all()
        open_by_emp = {a.employee_id: a for a in active_open_atts}
        today_by_emp = {a.employee_id: a for a in today_atts}

        leave_today_count = LeaveRequest.query.filter(
            LeaveRequest.status == LeaveStatus.APPROVED,
            LeaveRequest.start_date <= today,
            LeaveRequest.end_date >= today,
        ).count()

        present_today = sum(1 for a in today_atts if a.status in (AttendanceStatus.PRESENT, AttendanceStatus.HALF_DAY))
        checked_in_now = len(open_by_emp)
        checked_out_today = sum(1 for a in today_atts if a.check_in and a.check_out)
        late_arrivals = sum(1 for a in today_atts if _is_late_checkin(a))
        absent_today = max(0, len(active_emps) - present_today - leave_today_count)

        admin_overview = {
            "total_employees": len(active_emps),
            "present_today": present_today,
            "checked_in": checked_in_now,
            "checked_out": checked_out_today,
            "absent": absent_today,
            "late_arrivals": late_arrivals,
        }

        for emp in active_emps:
            att = open_by_emp.get(emp.id) or today_by_emp.get(emp.id)
            if att and att.check_in and not att.check_out:
                st_label = "Checked In"
            elif att and att.check_in and att.check_out:
                st_label = "Checked Out"
            elif att:
                st_label = att.status.value
            else:
                st_label = "Not Checked In"
            emp_att_status[emp.id] = {
                "employee_id": emp.employee_id,
                "full_name": emp.full_name,
                "department": emp.department.name if emp.department else "General",
                "designation": emp.designation or "Team Member",
                "avatar_url": emp.avatar_url,
                "status_label": st_label,
                "is_checked_in": bool(att and att.check_in and not att.check_out),
                "is_checked_out": bool(att and att.check_in and att.check_out),
                "check_in_str": to_local(att.check_in).strftime("%I:%M %p") if (att and att.check_in) else "—",
                "check_out_str": to_local(att.check_out).strftime("%I:%M %p") if (att and att.check_out) else "—",
            }

    return render_template(
        "attendance/index.html",
        records=records,
        departments=departments,
        today=today,
        now_local=local_now(),
        analytics=analytics,
        admin_overview=admin_overview,
        admin_employees=admin_employees,
        emp_att_status=emp_att_status,
        late_record_ids=late_record_ids,
    )


@attendance_bp.route("/history")
@login_required
def history():
    return redirect(url_for("attendance.index"))


def _resolve_personal_employee(user):
    """Return the user's linked Employee record, auto-linking safely by exact email if unlinked."""
    if not user or not user.is_authenticated:
        return None
    if getattr(user, "employee", None):
        return user.employee
    if getattr(user, "email", None):
        from sqlalchemy import func
        cand = Employee.query.filter(
            func.lower(Employee.email) == user.email.strip().lower(),
            Employee.user_id.is_(None),
        ).first()
        if cand:
            cand.user_id = user.id
            db.session.commit()
            return cand
    return None


def _attendance_redirect_target():
    if current_user.is_hr_or_admin:
        return url_for("dashboard.admin_dashboard")
    if current_user.is_supervisor:
        return url_for("dashboard.supervisor_dashboard")
    return url_for("dashboard.employee_dashboard")


@attendance_bp.route("/checkin", methods=["POST"])
@login_required
def checkin():
    employee = _resolve_personal_employee(current_user)
    target_url = _attendance_redirect_target()
    if not employee:
        if current_user.is_hr_or_admin:
            flash("Your Admin account does not have an Employee profile linked to it. Please link an Employee profile in Employee Management before marking personal attendance.", "danger")
        else:
            flash("No employee record linked to your account.", "danger")
        return redirect(target_url)

    today = local_today()
    # Check for active (non-checked-out) attendance session first
    active_att = Attendance.query.filter_by(employee_id=employee.id, check_out=None).first()
    if active_att:
        flash("You already have an active check-in session.", "warning")
        return redirect(target_url)

    existing = Attendance.query.filter_by(employee_id=employee.id, date=today).first()
    if existing:
        flash("You have already completed attendance for today.", "warning")
        return redirect(target_url)

    attendance = Attendance(
        employee_id=employee.id,
        date=today,
        check_in=utc_now(),
        status=AttendanceStatus.PRESENT,
    )
    db.session.add(attendance)
    db.session.commit()
    try:
        from app.notifications.service import create_notification
        create_notification(
            user_id=current_user.id,
            title="Checked In",
            message=f"Daily attendance checked in for {today.strftime('%d %b %Y')}.",
            category="attendance",
            link_url=url_for("attendance.index"),
            dedup_key=f"att_in_{attendance.id}",
        )
    except Exception:
        pass
    flash("Checked in successfully!", "success")
    return redirect(target_url)


@attendance_bp.route("/checkout", methods=["POST"])
@login_required
def checkout():
    employee = _resolve_personal_employee(current_user)
    target_url = _attendance_redirect_target()
    if not employee:
        if current_user.is_hr_or_admin:
            flash("Your Admin account does not have an Employee profile linked to it. Please link an Employee profile in Employee Management before marking personal attendance.", "danger")
        else:
            flash("No employee record linked to your account.", "danger")
        return redirect(target_url)

    today = local_today()
    # Prefer finding an active attendance session (without checkout), fallback to today's record
    attendance = Attendance.query.filter_by(employee_id=employee.id, check_out=None).order_by(Attendance.created_at.desc()).first()
    if not attendance:
        attendance = Attendance.query.filter_by(employee_id=employee.id, date=today).first()

    if not attendance or not attendance.check_in:
        flash("You haven't checked in.", "warning")
        return redirect(target_url)
    if attendance.check_out:
        flash("You have already checked out.", "warning")
        return redirect(target_url)

    # Safely handle active/unfinished break if employee checks out during a break
    active_break = Break.query.filter_by(attendance_id=attendance.id, end_time=None).first()
    now = utc_now()
    if active_break:
        active_break.close(now)
        flash(f"Active {active_break.category.value} break ended upon checkout ({active_break.duration_minutes:.0f}m).", "info")

    attendance.check_out = now
    attendance.recalculate()
    db.session.commit()

    net_str = format_hours_mins(attendance.net_working_minutes)
    total_str = format_hours_mins(attendance.total_duration_minutes)
    try:
        from app.notifications.service import create_notification
        create_notification(
            user_id=current_user.id,
            title="Checked Out",
            message=f"Checked out cleanly. Net working time: {net_str}.",
            category="attendance",
            link_url=url_for("attendance.index"),
            dedup_key=f"att_out_{attendance.id}",
        )
    except Exception:
        pass
    flash(f"Checked out successfully! Total: {total_str}, Net Working Time: {net_str}.", "success")
    return redirect(target_url)


# ── Shift & Work Schedule Management ─────────────────────────────────────────

@attendance_bp.route("/schedules")
@login_required
def schedules_list():
    """View and configure company work schedules and shifts."""
    if not current_user.is_admin:
        abort(403)

    schedules = WorkSchedule.query.order_by(WorkSchedule.name.asc()).all()
    employees = Employee.query.order_by(Employee.full_name.asc()).all()
    return render_template("attendance/schedules.html", schedules=schedules, employees=employees)


@attendance_bp.route("/schedules/add", methods=["POST"])
@login_required
def add_schedule():
    """Create a new work shift schedule."""
    if not current_user.is_admin:
        abort(403)

    name = request.form.get("name", "").strip()
    start_time_str = request.form.get("start_time", "").strip()
    end_time_str = request.form.get("end_time", "").strip()
    description = request.form.get("description", "").strip()

    if not name or not start_time_str or not end_time_str:
        flash("Shift name, start time, and end time are required.", "danger")
        return redirect(url_for("attendance.schedules_list"))

    try:
        from datetime import time
        sh, sm = map(int, start_time_str.split(":")[:2])
        eh, em = map(int, end_time_str.split(":")[:2])
        start_time = time(sh, sm)
        end_time = time(eh, em)

        # Calculate total hours
        duration_hours = (eh + em/60.0) - (sh + sm/60.0)
        if duration_hours < 0:
            duration_hours += 24.0

        sched = WorkSchedule(
            name=name,
            start_time=start_time,
            end_time=end_time,
            total_hours=round(duration_hours, 2),
            description=description
        )
        db.session.add(sched)
        db.session.commit()
        flash(f"Shift schedule '{name}' created successfully.", "success")
    except Exception as e:
        flash(f"Error creating shift: {str(e)}", "danger")

    return redirect(url_for("attendance.schedules_list"))


@attendance_bp.route("/schedules/assign", methods=["POST"])
@login_required
def assign_schedule():
    """Assign an employee or group to a work shift schedule."""
    if not current_user.is_admin:
        abort(403)

    employee_id = request.form.get("employee_id", type=int)
    schedule_id = request.form.get("schedule_id", type=int)

    if not employee_id or not schedule_id:
        flash("Please select both an employee and a shift schedule.", "warning")
        return redirect(url_for("attendance.schedules_list"))

    emp = Employee.query.get_or_404(employee_id)
    sched = WorkSchedule.query.get_or_404(schedule_id)

    emp.work_schedule_id = sched.id
    db.session.commit()
    flash(f"Assigned {emp.full_name} to '{sched.name}' shift.", "success")
    return redirect(url_for("attendance.schedules_list"))


# ── Admin Manual Check-In / Check-Out & Correction ───────────────────────────

@attendance_bp.route("/admin/checkin", methods=["POST"])
@login_required
def admin_checkin():
    """Allow authorized Admin/Super Admin to check in an employee."""
    _require_admin_attendance()
    from app.utils.audit_service import log_audit

    emp_id = request.form.get("employee_id", type=int)
    remarks = (request.form.get("remarks") or "").strip()
    if not emp_id:
        flash("Please select an employee to check in.", "warning")
        return redirect(url_for("attendance.index"))

    emp = db.session.get(Employee, emp_id)
    if not emp:
        flash("Selected employee was not found.", "danger")
        return redirect(url_for("attendance.index"))
    if emp.status != AccountStatus.ACTIVE:
        flash(f"Cannot check in inactive employee {emp.full_name}.", "danger")
        return redirect(url_for("attendance.index"))

    today = local_today()
    active_att = Attendance.query.filter_by(employee_id=emp.id, check_out=None).first()
    if active_att:
        flash(f"{emp.full_name} already has an active check-in session.", "warning")
        return redirect(url_for("attendance.index"))

    existing = Attendance.query.filter_by(employee_id=emp.id, date=today).first()
    if existing:
        flash(f"{emp.full_name} already has an attendance record for today.", "warning")
        return redirect(url_for("attendance.index"))

    now = utc_now()
    local_ts = to_local(now).strftime("%I:%M %p")
    note_line = f"Admin Check-In by {current_user.username} at {local_ts}"
    if remarks:
        note_line += f" — Remarks: {remarks}"

    attendance = Attendance(
        employee_id=emp.id,
        date=today,
        check_in=now,
        status=AttendanceStatus.PRESENT,
        notes=note_line,
    )
    db.session.add(attendance)
    db.session.commit()

    log_audit(
        "Admin Check-In",
        "Attendance",
        f"Admin {current_user.username} checked in {emp.employee_id} ({emp.full_name}) at {local_ts}. Remarks: {remarks or 'None'}",
        affected_record_id=emp.employee_id,
        employee_id=emp.employee_id,
        old_values={"status": "Not Checked In"},
        new_values={"status": "Present", "check_in": local_ts},
    )

    if emp.user_id:
        try:
            from app.notifications.service import create_notification
            create_notification(
                user_id=emp.user_id,
                title="Admin Recorded Check-In",
                message=f"Your attendance check-in was recorded by {current_user.username} on {today.strftime('%d %b %Y')} at {local_ts}.",
                category="attendance",
                link_url=url_for("attendance.index"),
                dedup_key=f"admin_att_in_{attendance.id}",
            )
        except Exception:
            pass

    flash(f"Checked in {emp.full_name} ({emp.employee_id}) at {local_ts}.", "success")
    return redirect(url_for("attendance.index"))


@attendance_bp.route("/admin/checkout", methods=["POST"])
@login_required
def admin_checkout():
    """Allow authorized Admin/Super Admin to check out an employee."""
    _require_admin_attendance()
    from app.utils.audit_service import log_audit

    emp_id = request.form.get("employee_id", type=int)
    remarks = (request.form.get("remarks") or "").strip()
    if not emp_id:
        flash("Please select an employee to check out.", "warning")
        return redirect(url_for("attendance.index"))

    emp = db.session.get(Employee, emp_id)
    if not emp:
        flash("Selected employee was not found.", "danger")
        return redirect(url_for("attendance.index"))

    today = local_today()
    attendance = (
        Attendance.query.filter_by(employee_id=emp.id, check_out=None)
        .order_by(Attendance.created_at.desc())
        .first()
    )
    if not attendance:
        attendance = Attendance.query.filter_by(employee_id=emp.id, date=today).first()

    if not attendance or not attendance.check_in:
        flash(f"Cannot check out {emp.full_name}: no active check-in found.", "warning")
        return redirect(url_for("attendance.index"))
    if attendance.check_out:
        flash(f"{emp.full_name} has already checked out.", "warning")
        return redirect(url_for("attendance.index"))

    now = utc_now()
    if now < attendance.check_in:
        flash("Check-out time cannot be earlier than check-in time.", "danger")
        return redirect(url_for("attendance.index"))

    active_break = Break.query.filter_by(attendance_id=attendance.id, end_time=None).first()
    if active_break:
        active_break.close(now)

    prev_status = attendance.status.value if attendance.status else "Present"
    attendance.check_out = now
    attendance.recalculate()

    local_ts = to_local(now).strftime("%I:%M %p")
    note_add = f"Admin Check-Out by {current_user.username} at {local_ts}"
    if remarks:
        note_add += f" — Remarks: {remarks}"
    attendance.notes = f"{attendance.notes}\n{note_add}".strip() if attendance.notes else note_add
    db.session.commit()

    net_str = format_hours_mins(attendance.net_working_minutes)
    log_audit(
        "Admin Check-Out",
        "Attendance",
        f"Admin {current_user.username} checked out {emp.employee_id} ({emp.full_name}) at {local_ts} (Net: {net_str}). Remarks: {remarks or 'None'}",
        affected_record_id=emp.employee_id,
        employee_id=emp.employee_id,
        old_values={"status": prev_status, "state": "Checked In"},
        new_values={"status": prev_status, "check_out": local_ts, "net_working": net_str},
    )

    if emp.user_id:
        try:
            from app.notifications.service import create_notification
            create_notification(
                user_id=emp.user_id,
                title="Admin Recorded Check-Out",
                message=f"Your check-out was recorded by {current_user.username} on {today.strftime('%d %b %Y')} at {local_ts}. Net working time: {net_str}.",
                category="attendance",
                link_url=url_for("attendance.index"),
                dedup_key=f"admin_att_out_{attendance.id}",
            )
        except Exception:
            pass

    flash(f"Checked out {emp.full_name} ({emp.employee_id}) at {local_ts}. Net Working Time: {net_str}.", "success")
    return redirect(url_for("attendance.index"))


@attendance_bp.route("/admin/correct/<int:att_id>", methods=["POST"])
@login_required
def admin_correct_attendance(att_id):
    """Allow authorized Admin/Super Admin to correct an attendance record with a mandatory reason."""
    _require_admin_attendance()
    from app.utils.audit_service import log_audit

    att = Attendance.query.get_or_404(att_id)
    reason = (request.form.get("reason") or "").strip()
    if not reason:
        flash("A mandatory reason is required to correct an attendance record.", "danger")
        return redirect(url_for("attendance.index"))

    new_status_str = (request.form.get("status") or "").strip()
    check_in_str = (request.form.get("check_in_time") or "").strip()
    check_out_str = (request.form.get("check_out_time") or "").strip()

    prev_status = att.status.value if att.status else "Unknown"
    tz = get_app_timezone()

    def _parse_local_hhmm(hhmm: str):
        parsed_t = datetime.strptime(hhmm, "%H:%M").time()
        local_dt = datetime.combine(att.date, parsed_t).replace(tzinfo=tz)
        return local_dt.astimezone(timezone.utc).replace(tzinfo=None)

    new_in = att.check_in
    new_out = att.check_out
    try:
        if check_in_str:
            new_in = _parse_local_hhmm(check_in_str)
        if check_out_str:
            new_out = _parse_local_hhmm(check_out_str)
            if new_in and new_out < new_in:
                # Handle overnight shift if check-out time is earlier than check-in time
                new_out = new_out + timedelta(days=1)
    except ValueError:
        flash("Invalid time format. Please use HH:MM.", "danger")
        return redirect(url_for("attendance.index"))

    if new_out and not new_in:
        flash("Cannot set a check-out time without a check-in time.", "danger")
        return redirect(url_for("attendance.index"))

    att.check_in = new_in
    att.check_out = new_out
    for st in AttendanceStatus:
        if st.value == new_status_str:
            att.status = st
            break

    att.recalculate()
    corr_note = f"Corrected by {current_user.username}: {reason}"
    att.notes = f"{att.notes}\n{corr_note}".strip() if att.notes else corr_note
    db.session.commit()

    emp = att.employee
    log_audit(
        "Attendance Correction",
        "Attendance",
        f"Admin {current_user.username} corrected attendance for {emp.employee_id if emp else att.employee_id} on {att.date.isoformat()}. Reason: {reason}",
        affected_record_id=emp.employee_id if emp else str(att.id),
        employee_id=emp.employee_id if emp else None,
        old_values={"status": prev_status},
        new_values={"status": att.status.value if att.status else prev_status},
    )
    flash(f"Attendance record updated for {emp.full_name if emp else 'employee'}.", "success")
    return redirect(url_for("attendance.index"))

