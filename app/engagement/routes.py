"""
HRMS360 – Engagement Routes (Upcoming Birthdays, Birthday Templates, Broadcast Messages)
"""

from datetime import datetime
from flask import Blueprint, render_template, redirect, url_for, flash, request, abort
from flask_login import login_required, current_user

from app.extensions import db
from app.models import Employee, BirthdayTemplate, BroadcastMessage, User, AccountStatus
from app.engagement.birthday_service import get_upcoming_birthdays
from app.notifications.service import create_notification

engagement_bp = Blueprint("engagement", __name__, url_prefix="/engagement")


@engagement_bp.route("/birthdays")
@login_required
def birthdays():
    """Display upcoming employee birthdays for the next 3 months and active templates."""
    upcoming = get_upcoming_birthdays(months=3)
    templates = BirthdayTemplate.query.filter_by(is_active=True).order_by(BirthdayTemplate.created_at.desc()).all()
    return render_template("engagement/birthdays.html", upcoming=upcoming, templates=templates)


@engagement_bp.route("/birthday-templates", methods=["GET", "POST"])
@login_required
def birthday_templates():
    """Admin/HR: Create, edit, preview, and publish birthday announcement templates."""
    if not current_user.is_hr_or_admin:
        abort(403)

    if request.method == "POST":
        tpl_id = request.form.get("template_id", type=int)
        emp_id = request.form.get("employee_id", type=int) or None
        title = request.form.get("title", "").strip()
        message = request.form.get("message", "").strip()
        theme_color = request.form.get("theme_color", "#1E50D4").strip() or "#1E50D4"

        if not title or not message:
            flash("Template title and greeting message are required.", "danger")
            return redirect(url_for("engagement.birthday_templates"))

        if tpl_id:
            tpl = db.session.get(BirthdayTemplate, tpl_id)
            if not tpl:
                flash("Birthday template not found.", "danger")
                return redirect(url_for("engagement.birthday_templates"))
            tpl.employee_id = emp_id
            tpl.title = title
            tpl.message = message
            tpl.theme_color = theme_color
            flash(f"Birthday template '{tpl.title}' updated.", "success")
        else:
            tpl = BirthdayTemplate(
                employee_id=emp_id,
                title=title,
                message=message,
                theme_color=theme_color,
                is_active=True,
                created_by_id=current_user.id,
            )
            db.session.add(tpl)
            flash(f"Birthday template '{tpl.title}' created.", "success")

        db.session.commit()
        return redirect(url_for("engagement.birthday_templates"))

    templates = BirthdayTemplate.query.order_by(BirthdayTemplate.created_at.desc()).all()
    employees = Employee.query.filter_by(status=AccountStatus.ACTIVE).order_by(Employee.full_name).all()
    return render_template("engagement/birthday_templates.html", templates=templates, employees=employees)


@engagement_bp.route("/birthday-templates/<int:tpl_id>/publish", methods=["POST"])
@login_required
def publish_birthday_template(tpl_id):
    """Publish a birthday announcement to all active users without duplicate notifications."""
    if not current_user.is_hr_or_admin:
        abort(403)

    tpl = db.session.get(BirthdayTemplate, tpl_id)
    if not tpl:
        abort(404)

    emp = tpl.employee
    target_name = emp.full_name if emp else "our Team Member"
    rendered_msg = tpl.message.replace("{name}", target_name)
    year_tag = datetime.now().year
    dedup_base = f"bday_pub_{tpl.id}_{emp.id if emp else 'global'}_{year_tag}"

    active_users = User.query.filter(User.is_active.is_(True)).all()
    for u in active_users:
        create_notification(
            user_id=u.id,
            title=tpl.title,
            message=rendered_msg,
            category="system",
            link_url=url_for("engagement.birthdays"),
            dedup_key=f"{dedup_base}_u{u.id}",
        )

    flash(f"Birthday announcement '{tpl.title}' published to employees.", "success")
    return redirect(url_for("engagement.birthday_templates"))


@engagement_bp.route("/broadcasts", methods=["GET", "POST"])
@login_required
def broadcasts():
    """Company Broadcast Messages: view active broadcasts; Admin/HR/Super Admin can publish."""
    if request.method == "POST":
        if not current_user.is_hr_or_admin:
            abort(403)

        title = request.form.get("title", "").strip()
        message = request.form.get("message", "").strip()
        category = request.form.get("category", "announcement").strip().lower()
        meeting_date_str = request.form.get("meeting_date", "").strip()
        meeting_link = request.form.get("meeting_link", "").strip() or None

        if category not in ("meeting", "announcement", "urgent"):
            category = "announcement"
        if not title or not message:
            flash("Broadcast title and message are required.", "danger")
            return redirect(url_for("engagement.broadcasts"))

        meeting_dt = None
        if meeting_date_str:
            for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
                try:
                    meeting_dt = datetime.strptime(meeting_date_str, fmt)
                    break
                except ValueError:
                    continue

        bm = BroadcastMessage(
            title=title,
            message=message,
            category=category,
            meeting_date=meeting_dt,
            meeting_link=meeting_link,
            is_active=True,
            created_by_id=current_user.id,
        )
        db.session.add(bm)
        db.session.commit()

        active_users = User.query.filter(User.is_active.is_(True)).all()
        for u in active_users:
            if u.id == current_user.id:
                continue
            create_notification(
                user_id=u.id,
                title=f"[{category.title()}] {bm.title}",
                message=bm.message[:300],
                category="system",
                link_url=url_for("engagement.broadcasts"),
                dedup_key=f"bcast_{bm.id}_u{u.id}",
            )

        flash(f"Broadcast '{bm.title}' published to all employees.", "success")
        return redirect(url_for("engagement.broadcasts"))

    if current_user.is_hr_or_admin:
        items = BroadcastMessage.query.order_by(BroadcastMessage.created_at.desc()).all()
    else:
        items = BroadcastMessage.query.filter_by(is_active=True).order_by(BroadcastMessage.created_at.desc()).all()

    return render_template("engagement/broadcasts.html", broadcasts=items)


@engagement_bp.route("/broadcasts/<int:bm_id>/toggle", methods=["POST"])
@login_required
def toggle_broadcast(bm_id):
    if not current_user.is_hr_or_admin:
        abort(403)
    bm = db.session.get(BroadcastMessage, bm_id)
    if not bm:
        abort(404)
    bm.is_active = not bm.is_active
    db.session.commit()
    flash(f"Broadcast '{bm.title}' is now {'Active' if bm.is_active else 'Inactive'}.", "success")
    return redirect(url_for("engagement.broadcasts"))


# ── Meetings Management ──────────────────────────────────────────────────────

@engagement_bp.route("/meetings", methods=["GET", "POST"])
@login_required
def meetings():
    from app.models import Meeting
    from app.utils.audit_service import log_audit
    from datetime import datetime

    if request.method == "POST":
        if not current_user.is_hr_or_admin:
            abort(403)
        title = (request.form.get("title") or "").strip()
        date_str = (request.form.get("meeting_date") or "").strip()
        start_time = (request.form.get("start_time") or "").strip()
        end_time = (request.form.get("end_time") or "").strip()
        location = (request.form.get("location") or "").strip()
        meeting_link = (request.form.get("meeting_link") or "").strip()
        participants = (request.form.get("participants") or "").strip()
        description = (request.form.get("description") or "").strip()

        if not title or not date_str or not start_time:
            flash("Meeting title, date, and start time are required.", "danger")
            return redirect(url_for("engagement.meetings"))

        try:
            m_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            flash("Invalid meeting date format.", "danger")
            return redirect(url_for("engagement.meetings"))

        m = Meeting(
            title=title[:200],
            description=description,
            meeting_date=m_date,
            start_time=start_time[:20],
            end_time=end_time[:20] if end_time else None,
            location=location[:200] if location else None,
            meeting_link=meeting_link[:500] if meeting_link else None,
            organizer_id=current_user.id,
            organizer_name=current_user.username,
            participants=participants,
            status="Scheduled",
        )
        db.session.add(m)
        db.session.commit()
        log_audit("Create", "Meetings", f"Scheduled meeting '{m.title}' on {m.meeting_date}", affected_record_id=m.id)
        flash(f"Meeting '{m.title}' scheduled successfully.", "success")
        return redirect(url_for("engagement.meetings"))

    status_filter = (request.args.get("status") or "").strip()
    query = Meeting.query
    if status_filter in ("Scheduled", "Completed", "Cancelled"):
        query = query.filter(Meeting.status == status_filter)
    all_meetings = query.order_by(Meeting.meeting_date.desc(), Meeting.start_time.asc()).all()
    return render_template("engagement/meetings.html", meetings=all_meetings, status_filter=status_filter)


@engagement_bp.route("/meetings/<int:meeting_id>/status", methods=["POST"])
@login_required
def update_meeting_status(meeting_id):
    from app.models import Meeting
    from app.utils.audit_service import log_audit

    if not current_user.is_hr_or_admin:
        abort(403)
    m = db.session.get(Meeting, meeting_id)
    if not m:
        abort(404)
    new_status = (request.form.get("status") or "").strip()
    if new_status not in ("Scheduled", "Completed", "Cancelled"):
        flash("Invalid meeting status.", "danger")
        return redirect(url_for("engagement.meetings"))
    m.status = new_status
    db.session.commit()
    log_audit("Update", "Meetings", f"Updated meeting '{m.title}' status to {new_status}", affected_record_id=m.id)
    flash(f"Meeting '{m.title}' marked as {new_status}.", "success")
    return redirect(url_for("engagement.meetings"))


# ── Policy Acknowledgements ──────────────────────────────────────────────────

@engagement_bp.route("/policies/<int:policy_id>/acknowledge", methods=["POST"])
@login_required
def acknowledge_policy(policy_id):
    from app.models import CompanyPolicy, Employee, PolicyAcknowledgement

    policy = db.session.get(CompanyPolicy, policy_id)
    if not policy:
        abort(404)

    emp = getattr(current_user, "employee", None)
    if not emp:
        emp = Employee.query.filter_by(user_id=current_user.id).first()
    if not emp:
        flash("No employee profile linked to your account.", "warning")
        return redirect(url_for("engagement.policy_acknowledgements"))

    existing = PolicyAcknowledgement.query.filter_by(employee_id=emp.id, policy_id=policy.id).first()
    if existing:
        flash(f"You have already acknowledged '{policy.title}'.", "info")
        return redirect(url_for("engagement.policy_acknowledgements"))

    ack = PolicyAcknowledgement(employee_id=emp.id, policy_id=policy.id, status="Acknowledged")
    db.session.add(ack)
    db.session.commit()
    flash(f"Policy '{policy.title}' acknowledged successfully.", "success")
    return redirect(url_for("engagement.policy_acknowledgements"))


def _policy_applies_to_user(policy, user, emp) -> bool:
    audience = (getattr(policy, "target_audience", None) or "all").strip().lower()
    if audience == "all":
        return True
    if audience == "roles":
        roles = {r.strip().lower() for r in (policy.target_roles or "").split(",") if r.strip()}
        user_role = user.role.value.lower() if hasattr(user.role, "value") else str(user.role).lower()
        return user_role in roles
    if audience == "departments" and emp and emp.department_id:
        depts = {d.strip() for d in (policy.target_department_ids or "").split(",") if d.strip()}
        return str(emp.department_id) in depts
    if audience == "employees" and emp:
        emps = {e.strip() for e in (policy.target_employee_ids or "").split(",") if e.strip()}
        return str(emp.id) in emps
    return False


@engagement_bp.route("/policies/acknowledgements")
@login_required
def policy_acknowledgements():
    from app.models import CompanyPolicy, Employee, PolicyAcknowledgement

    all_policies = CompanyPolicy.query.order_by(CompanyPolicy.title.asc()).all()
    if current_user.is_hr_or_admin:
        acks = PolicyAcknowledgement.query.order_by(PolicyAcknowledgement.acknowledged_at.desc()).all()
        employees = Employee.query.order_by(Employee.full_name.asc()).all()
        return render_template(
            "engagement/policy_acknowledgements.html",
            policies=all_policies,
            acks=acks,
            employees=employees,
            is_admin=True,
        )

    emp = getattr(current_user, "employee", None) or Employee.query.filter_by(user_id=current_user.id).first()
    policies = [p for p in all_policies if _policy_applies_to_user(p, current_user, emp)]
    my_acks = {}
    if emp:
        for a in PolicyAcknowledgement.query.filter_by(employee_id=emp.id).all():
            my_acks[a.policy_id] = a
    return render_template(
        "engagement/policy_acknowledgements.html",
        policies=policies,
        my_acks=my_acks,
        is_admin=False,
    )


# ── Birthday Themes & Email Delivery ─────────────────────────────────────────

@engagement_bp.route("/birthdays/send-email", methods=["POST"])
@login_required
def send_birthday_email():
    from datetime import date
    from app.models import BirthdayEmailLog, Employee
    from app.utils.email_service import send_important_notification

    if not current_user.is_hr_or_admin:
        abort(403)

    scope = (request.form.get("recipient_scope") or "individual").strip()
    theme = (request.form.get("theme") or "Corporate Blue").strip()
    message = (request.form.get("message") or "").strip()
    emp_id = request.form.get("employee_id", type=int)
    dept_id = request.form.get("department_id", type=int)

    if scope == "individual" and emp_id:
        targets = Employee.query.filter_by(id=emp_id).all()
    elif scope == "department" and dept_id:
        targets = Employee.query.filter_by(department_id=dept_id).all()
    else:
        targets = Employee.query.all()

    curr_year = date.today().year
    sent_count = 0
    skipped_count = 0
    for emp in targets:
        existing = BirthdayEmailLog.query.filter_by(employee_id=emp.id, birthday_year=curr_year).first()
        if existing:
            skipped_count += 1
            continue
        greeting = message or f"Happy Birthday, {emp.full_name}! Wishing you a wonderful year ahead."
        res = send_important_notification(
            emp,
            title=f"Happy Birthday ({theme})",
            message=greeting,
            category="Birthday",
            send_in_app=True,
            send_email=True,
        )
        log_entry = BirthdayEmailLog(
            employee_id=emp.id,
            birthday_year=curr_year,
            theme=theme[:80],
            recipient_email=res.get("recipient"),
            status="Sent" if res.get("email_sent") else "Failed",
            error_message=res.get("error"),
            sent_by=current_user.id,
        )
        db.session.add(log_entry)
        sent_count += 1
    db.session.commit()
    flash(f"Processed {sent_count} birthday greeting(s) ({skipped_count} duplicate(s) skipped).", "success")
    return redirect(url_for("engagement.birthday_email_history"))


@engagement_bp.route("/birthdays/history")
@login_required
def birthday_email_history():
    from app.models import BirthdayEmailLog
    if not current_user.is_hr_or_admin:
        abort(403)
    logs = BirthdayEmailLog.query.order_by(BirthdayEmailLog.sent_at.desc()).limit(100).all()
    return render_template("engagement/birthday_history.html", logs=logs)
