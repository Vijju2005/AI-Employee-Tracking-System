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
    """Display today's birthdays, upcoming birthdays (next 90 days), and monthly birthday calendar."""
    import calendar
    from datetime import date

    today = date.today()
    view_all = request.args.get("view") == "all"
    all_year = get_upcoming_birthdays(months=12)
    upcoming = all_year if view_all else get_upcoming_birthdays(months=3)
    today_birthdays = [u for u in all_year if u.get("days_until") == 0]
    month_birthdays = [
        u for u in all_year
        if u.get("birthday_date") and u["birthday_date"].month == today.month
    ]

    cal_year = request.args.get("year", today.year, type=int)
    cal_month = request.args.get("month", today.month, type=int)
    if cal_month < 1:
        cal_month = 12
        cal_year -= 1
    elif cal_month > 12:
        cal_month = 1
        cal_year += 1

    prev_month = cal_month - 1 if cal_month > 1 else 12
    prev_year = cal_year if cal_month > 1 else cal_year - 1
    next_month = cal_month + 1 if cal_month < 12 else 1
    next_year = cal_year if cal_month < 12 else cal_year + 1

    cal_weeks = calendar.Calendar(firstweekday=6).monthdatescalendar(cal_year, cal_month)
    bday_by_day = {}
    for u in all_year:
        nb = u.get("birthday_date")
        if nb and nb.month == cal_month:
            bday_by_day.setdefault(nb.day, []).append({
                "id": u["employee"].id,
                "name": u["employee"].full_name,
                "department": u.get("department") or "General",
                "designation": u.get("designation") or "Employee",
                "poster_url": url_for("engagement.birthday_posters", employee_id=u["employee"].id),
            })

    templates = BirthdayTemplate.query.filter_by(is_active=True).order_by(BirthdayTemplate.created_at.desc()).all()
    return render_template(
        "engagement/birthdays.html",
        upcoming=upcoming,
        today_birthdays=today_birthdays,
        month_birthdays=month_birthdays,
        templates=templates,
        today=today,
        view_all=view_all,
        cal_year=cal_year,
        cal_month=cal_month,
        cal_month_name=calendar.month_name[cal_month],
        cal_weeks=cal_weeks,
        bday_by_day=bday_by_day,
        prev_year=prev_year,
        prev_month=prev_month,
        next_year=next_year,
        next_month=next_month,
    )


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


# ── Birthday Poster Creator & Employee Notifications ─────────────────────────

@engagement_bp.route("/birthday-posters", methods=["GET", "POST"])
@login_required
def birthday_posters():
    from app.models import BirthdayPoster, Department, Employee, Notification
    from app.utils.audit_service import log_audit

    if not current_user.is_hr_or_admin:
        abort(403)

    if request.method == "POST":
        action = (request.form.get("action") or "publish").strip().lower()
        emp_name = (request.form.get("employee_name") or "").strip()
        dept_name = (request.form.get("department_name") or "").strip()
        template_name = (request.form.get("template_name") or "Blue Corporate Birthday").strip()
        heading = (request.form.get("heading") or "Happy Birthday!").strip()
        message = (request.form.get("message") or "").strip()
        company_name = (request.form.get("company_name") or "HRMS360").strip()
        sender_name = (request.form.get("sender_name") or "HR Department").strip()
        footer_message = (request.form.get("footer_message") or "").strip()
        scope = (request.form.get("recipient_scope") or "all").strip()
        dept_id = request.form.get("department_id", type=int)
        emp_id = request.form.get("employee_id", type=int)

        if not emp_name or not message:
            flash("Birthday employee name and greeting message are required.", "danger")
            return redirect(url_for("engagement.birthday_posters"))

        if scope == "department" and dept_id:
            targets = Employee.query.filter_by(department_id=dept_id).all()
        elif scope == "individual" and emp_id:
            targets = Employee.query.filter_by(id=emp_id).all()
        elif scope == "selected":
            sel_ids = [int(x) for x in request.form.getlist("selected_employee_ids") if str(x).isdigit()]
            targets = Employee.query.filter(Employee.id.in_(sel_ids)).all() if sel_ids else []
        else:
            targets = Employee.query.all()

        is_draft = action == "draft"
        poster = BirthdayPoster(
            employee_id=emp_id,
            employee_name=emp_name[:120],
            department_name=dept_name[:120] if dept_name else None,
            template_name=template_name[:80],
            heading=heading[:200],
            message=message,
            company_name=company_name[:160],
            sender_name=sender_name[:120],
            footer_message=footer_message[:255] if footer_message else None,
            recipient_scope=scope,
            recipient_count=len(targets),
            status="Draft" if is_draft else "Published",
            created_by=current_user.id,
        )
        db.session.add(poster)
        db.session.flush()

        notified_users = set()
        if not is_draft:
            for t_emp in targets:
                if t_emp.user_id and t_emp.user_id not in notified_users:
                    notified_users.add(t_emp.user_id)
                    create_notification(
                        user_id=t_emp.user_id,
                        title=f"Birthday Poster: {emp_name}",
                        message=f"{heading} — {message[:180]}",
                        category="Birthday",
                        link_url=url_for("engagement.view_birthday_poster", poster_id=poster.id),
                        dedup_key=f"bday_poster_{poster.id}_u{t_emp.user_id}",
                        commit=False,
                    )

        db.session.commit()
        log_audit(
            "Draft" if is_draft else "Publish",
            "Birthday Poster",
            f"{'Saved draft' if is_draft else 'Published'} birthday poster for {emp_name} ({len(notified_users)} recipients)",
            affected_record_id=poster.id,
        )
        if is_draft:
            flash(f"Birthday poster draft for {emp_name} saved.", "info")
        else:
            flash(f"Birthday poster for {emp_name} published to {len(notified_users)} employee(s).", "success")
        return redirect(url_for("engagement.birthday_posters"))

    sel_emp_id = request.args.get("employee_id", type=int)
    selected_emp = db.session.get(Employee, sel_emp_id) if sel_emp_id else None
    posters = BirthdayPoster.query.order_by(BirthdayPoster.created_at.desc()).limit(50).all()
    employees = Employee.query.order_by(Employee.full_name.asc()).all()
    departments = Department.query.order_by(Department.name.asc()).all()
    return render_template(
        "engagement/birthday_posters.html",
        posters=posters,
        employees=employees,
        departments=departments,
        selected_emp=selected_emp,
    )


@engagement_bp.route("/birthday-posters/<int:poster_id>")
@login_required
def view_birthday_poster(poster_id):
    from app.models import BirthdayPoster
    from app.engagement.poster_ai_service import get_poster_assets, POSTER_TEMPLATES, resolve_theme_name

    poster = db.session.get(BirthdayPoster, poster_id)
    if not poster:
        abort(404)
    assets = get_poster_assets(poster.id)
    tpl_style = POSTER_TEMPLATES[resolve_theme_name(poster.template_name)]
    return render_template(
        "engagement/birthday_poster_view.html",
        poster=poster,
        assets=assets,
        tpl_style=tpl_style,
    )


@engagement_bp.route("/poster-assets/<path:filename>")
@login_required
def serve_poster_asset(filename):
    import os
    from flask import send_from_directory
    from werkzeug.utils import secure_filename
    from app.engagement.poster_ai_service import get_poster_storage_dir

    safe_name = secure_filename(os.path.basename(filename))
    if not safe_name or safe_name != filename:
        abort(404)
    pdir = get_poster_storage_dir()
    full_path = os.path.join(pdir, safe_name)
    if not os.path.isfile(full_path):
        abort(404)
    return send_from_directory(pdir, safe_name)


@engagement_bp.route("/birthday-posters/<int:poster_id>/download")
@login_required
def download_birthday_poster(poster_id):
    import io
    import os
    from flask import send_file
    from app.models import BirthdayPoster
    from app.engagement.poster_ai_service import (
        extract_poster_state_from_dict,
        get_poster_assets,
        get_poster_storage_dir,
        render_poster_png,
    )
    from app.utils.avatar_service import get_uploaded_photo_url

    poster = db.session.get(BirthdayPoster, poster_id)
    if not poster:
        abort(404)
    assets = get_poster_assets(poster.id)
    png_filename = assets.get("png_filename")
    if png_filename:
        try:
            saved_path = os.path.join(get_poster_storage_dir(), os.path.basename(png_filename))
            if os.path.isfile(saved_path):
                return send_file(
                    saved_path,
                    mimetype="image/png",
                    as_attachment=True,
                    download_name=f"birthday_poster_{poster.id}.png",
                )
        except RuntimeError:
            pass

    merged = dict(assets)
    merged.update({
        "employee_id": poster.employee_id,
        "employee_name": poster.employee_name,
        "department_name": poster.department_name,
        "template_name": poster.template_name,
        "heading": poster.heading,
        "message": poster.message,
        "company_name": poster.company_name,
        "sender_name": poster.sender_name,
        "footer_message": poster.footer_message,
        "photo_url": assets.get("photo_url") or (get_uploaded_photo_url(poster.employee) if poster.employee else None),
    })
    payload = extract_poster_state_from_dict(merged)
    png_bytes = render_poster_png(payload, width=2000, height=2500)
    return send_file(
        io.BytesIO(png_bytes),
        mimetype="image/png",
        as_attachment=True,
        download_name=f"birthday_poster_{poster.id}.png",
    )


# ── Birthday Poster Design Gallery (20 Templates) ────────────────────────────

@engagement_bp.route("/birthday-gallery")
@login_required
def birthday_gallery():
    from app.models import Employee
    from app.engagement.poster_ai_service import (
        TEMPLATE_CATEGORIES,
        get_template_catalog,
        load_gallery_prefs,
    )

    if not current_user.is_hr_or_admin:
        abort(403)

    catalog = get_template_catalog()
    prefs = load_gallery_prefs()
    sel_emp_id = request.args.get("employee_id", type=int)
    selected_emp = db.session.get(Employee, sel_emp_id) if sel_emp_id else None

    return render_template(
        "engagement/birthday_gallery.html",
        catalog=catalog,
        categories=TEMPLATE_CATEGORIES,
        favourites=prefs["favourites"],
        recently_used=prefs["recently_used"],
        selected_emp=selected_emp,
    )


@engagement_bp.route("/birthday-gallery/thumb/<tpl_id>")
@login_required
def birthday_gallery_thumb(tpl_id):
    import io
    from flask import send_file
    from app.engagement.poster_ai_service import render_template_thumbnail

    png_bytes = render_template_thumbnail(tpl_id)
    return send_file(io.BytesIO(png_bytes), mimetype="image/png")


@engagement_bp.route("/birthday-gallery/favourite", methods=["POST"])
@login_required
def birthday_gallery_favourite():
    from flask import jsonify
    from app.engagement.poster_ai_service import toggle_template_favourite

    if not current_user.is_hr_or_admin:
        abort(403)

    data = request.get_json(silent=True) or request.form.to_dict()
    tpl_id = (data.get("template_id") or "").strip()
    if not tpl_id:
        return jsonify({"status": "error", "message": "template_id is required"}), 400
    favs = toggle_template_favourite(tpl_id)
    return jsonify({"status": "ok", "favourites": favs})


# ── AI Birthday Poster Assistant & Design Studio ─────────────────────────────

@engagement_bp.route("/birthday-assistant")
@login_required
def birthday_assistant():
    from app.models import BirthdayPoster, Department, Employee
    from app.engagement.poster_ai_service import (
        ALL_DECOR_ITEMS,
        POSTER_TEMPLATES,
        TEMPLATE_CATEGORIES,
        extract_poster_state_from_dict,
        get_company_branding,
        get_poster_assets,
        get_template_catalog,
        is_ai_image_configured,
        load_gallery_prefs,
        mark_template_recently_used,
    )
    from app.utils.avatar_service import get_uploaded_photo_url

    if not current_user.is_hr_or_admin:
        abort(403)

    sel_emp_id = request.args.get("employee_id", type=int)
    tpl_param = (request.args.get("template_id") or request.args.get("template") or "").strip()
    draft_id = request.args.get("draft_id", type=int)

    selected_emp = db.session.get(Employee, sel_emp_id) if sel_emp_id else None
    employees = Employee.query.order_by(Employee.full_name.asc()).all()
    departments = Department.query.order_by(Department.name.asc()).all()
    posters = BirthdayPoster.query.order_by(BirthdayPoster.created_at.desc()).limit(20).all()
    emp_photos = {e.id: (get_uploaded_photo_url(e) or "") for e in employees}
    branding = get_company_branding()
    dept_counts = {}
    for e in employees:
        if e.department_id:
            dept_counts[e.department_id] = dept_counts.get(e.department_id, 0) + 1

    initial_seed: dict = {
        "company_name": branding["company_name"],
        "logo_url": branding["logo_url"],
    }
    if draft_id:
        draft_obj = db.session.get(BirthdayPoster, draft_id)
        if draft_obj:
            assets = get_poster_assets(draft_obj.id)
            initial_seed.update(assets)
            initial_seed.update({
                "employee_id": draft_obj.employee_id,
                "employee_name": draft_obj.employee_name,
                "department_name": draft_obj.department_name,
                "template_name": draft_obj.template_name,
                "heading": draft_obj.heading,
                "message": draft_obj.message,
                "company_name": draft_obj.company_name or branding["company_name"],
                "sender_name": draft_obj.sender_name,
                "footer_message": draft_obj.footer_message,
            })
            if draft_obj.employee_id and not selected_emp:
                selected_emp = db.session.get(Employee, draft_obj.employee_id)
    else:
        if tpl_param:
            initial_seed["template_id"] = tpl_param
            mark_template_recently_used(tpl_param)
        if selected_emp:
            initial_seed.update({
                "employee_id": selected_emp.id,
                "employee_code": selected_emp.employee_id,
                "employee_name": selected_emp.full_name,
                "department_name": selected_emp.department.name if selected_emp.department else "",
                "designation": selected_emp.designation or "",
                "photo_url": emp_photos.get(selected_emp.id, ""),
                "message": f"Dear {selected_emp.full_name},\n\nWishing you a joyful birthday filled with happiness, good health, and continued success!",
            })

    initial_state = extract_poster_state_from_dict(initial_seed)
    if not initial_state.get("message"):
        initial_state["message"] = "Wishing you good health, happiness, and continued success in all that you do!"

    return render_template(
        "engagement/birthday_assistant.html",
        employees=employees,
        departments=departments,
        selected_emp=selected_emp,
        selected_emp_photo=emp_photos.get(selected_emp.id, "") if selected_emp else "",
        emp_photos=emp_photos,
        dept_counts=dept_counts,
        total_employees=len(employees),
        branding=branding,
        posters=posters,
        templates=POSTER_TEMPLATES,
        catalog=get_template_catalog(),
        categories=TEMPLATE_CATEGORIES,
        all_decors=ALL_DECOR_ITEMS,
        gallery_prefs=load_gallery_prefs(),
        initial_state=initial_state,
        draft_id=draft_id,
        ai_configured=is_ai_image_configured(),
    )


def _save_validated_poster_image(file_storage, prefix: str) -> tuple[str | None, str | None]:
    """Validate JPG/JPEG/PNG/WEBP image (<= 5MB) and store in persistent poster directory."""
    import io
    import os
    import uuid
    from PIL import Image, ImageOps
    from werkzeug.utils import secure_filename
    from app.engagement.poster_ai_service import get_poster_storage_dir

    if not file_storage or not file_storage.filename:
        return None, "No image file provided."
    fname = secure_filename(file_storage.filename)
    ext = os.path.splitext(fname)[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        return None, "Invalid image format. Allowed: JPG, JPEG, PNG, WEBP."
    raw = file_storage.read()
    if len(raw) > 5 * 1024 * 1024:
        return None, "Image must be 5 MB or smaller."
    try:
        probe = Image.open(io.BytesIO(raw))
        probe.verify()
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGBA")
    except Exception:
        return None, "Uploaded file is not a valid image."
    posters_dir = get_poster_storage_dir()
    out_name = f"{prefix}_{uuid.uuid4().hex[:10]}.png"
    img.save(os.path.join(posters_dir, out_name), format="PNG")
    return f"/engagement/poster-assets/{out_name}", None


@engagement_bp.route("/birthday-assistant/upload-photo", methods=["POST"])
@login_required
def birthday_assistant_upload_photo():
    from flask import jsonify
    from app.utils.audit_service import log_audit

    if not current_user.is_hr_or_admin:
        abort(403)
    file_obj = request.files.get("photo") if request.files else None
    url_path, err = _save_validated_poster_image(file_obj, "emp_photo")
    if err:
        return jsonify({"status": "error", "message": err}), 400
    log_audit("Upload", "Birthday Poster", "Uploaded employee photograph for birthday poster studio")
    return jsonify({"status": "ok", "photo_url": url_path})


@engagement_bp.route("/birthday-assistant/upload-logo", methods=["POST"])
@login_required
def birthday_assistant_upload_logo():
    from flask import jsonify
    from app.utils.audit_service import log_audit

    if not current_user.is_hr_or_admin:
        abort(403)
    file_obj = request.files.get("logo") if request.files else None
    url_path, err = _save_validated_poster_image(file_obj, "comp_logo")
    if err:
        return jsonify({"status": "error", "message": err}), 400
    log_audit("Upload", "Birthday Poster", "Uploaded company logo for birthday poster studio")
    return jsonify({"status": "ok", "logo_url": url_path})


@engagement_bp.route("/birthday-assistant/preview", methods=["POST"])
@login_required
def birthday_assistant_preview():
    import io
    from flask import send_file
    from app.engagement.poster_ai_service import render_poster_png

    if not current_user.is_hr_or_admin:
        abort(403)

    payload = request.get_json(silent=True) or request.form.to_dict()
    png_bytes = render_poster_png(payload, width=800, height=1000)
    return send_file(io.BytesIO(png_bytes), mimetype="image/png")


@engagement_bp.route("/birthday-assistant/chat", methods=["POST"])
@login_required
def birthday_assistant_chat():
    from flask import jsonify
    from app.models import Department, Employee
    from app.engagement.poster_ai_service import (
        generate_ai_background,
        is_ai_image_configured,
        parse_poster_prompt,
    )
    from app.utils.audit_service import log_audit

    if not current_user.is_hr_or_admin:
        abort(403)

    data = request.get_json(silent=True) or {}
    prompt = (data.get("prompt") or "").strip()
    state = data.get("state") if isinstance(data.get("state"), dict) else {}
    use_ai = bool(data.get("use_ai", True))

    if not prompt:
        return jsonify({"status": "error", "message": "Please enter a poster description."}), 400

    employees = Employee.query.order_by(Employee.full_name.asc()).all()
    departments = Department.query.order_by(Department.name.asc()).all()
    result = parse_poster_prompt(prompt, employees, departments, state)

    ai_info = {"used_ai": False, "bg_url": None, "mode": "template"}
    if use_ai and is_ai_image_configured() and not result["missing_fields"]:
        ai_info = generate_ai_background(prompt, result["poster_state"].get("template_name", "Blue Corporate Birthday"))
        if ai_info.get("bg_url"):
            result["poster_state"]["bg_url"] = ai_info["bg_url"]

    log_audit(
        "AI Poster Generate",
        "Birthday Poster",
        f"Assistant generated poster draft ({ai_info['mode']}) for {result['poster_state'].get('employee_name') or 'unspecified employee'}",
    )

    return jsonify({
        "status": "ok",
        "reply": result["reply"],
        "missing_fields": result["missing_fields"],
        "poster_state": result["poster_state"],
        "ai_configured": is_ai_image_configured(),
        "mode": ai_info["mode"],
    })


@engagement_bp.route("/birthday-assistant/download", methods=["POST"])
@login_required
def birthday_assistant_download():
    import io
    from flask import send_file
    from app.engagement.poster_ai_service import render_poster_png

    if not current_user.is_hr_or_admin:
        abort(403)

    payload = request.get_json(silent=True) or request.form.to_dict()
    png_bytes = render_poster_png(payload, width=2000, height=2500)
    return send_file(
        io.BytesIO(png_bytes),
        mimetype="image/png",
        as_attachment=True,
        download_name="hrms360_birthday_poster_2000x2500.png",
    )


@engagement_bp.route("/birthday-assistant/publish", methods=["POST"])
@login_required
def birthday_assistant_publish():
    import io
    import os
    import uuid
    from datetime import date
    from PIL import Image
    from flask import jsonify
    from werkzeug.utils import secure_filename
    from app.models import BirthdayPoster, Employee, Notification
    from app.engagement.poster_ai_service import (
        extract_poster_state_from_dict,
        get_poster_storage_dir,
        mark_template_recently_used,
        render_poster_png,
        resolve_theme_name,
        save_poster_assets,
    )
    from app.utils.audit_service import log_audit
    from app.utils.avatar_service import get_uploaded_photo_url

    if not current_user.is_hr_or_admin:
        abort(403)

    data = request.form if request.form else (request.get_json(silent=True) or {})
    action = (data.get("action") or "publish").strip().lower()
    state = extract_poster_state_from_dict(data)
    emp_name = state["employee_name"]
    dept_name = state["department_name"]
    template_name = state["template_name"]
    heading = state["heading"]
    message = state["message"]
    company_name = state["company_name"]
    sender_name = state["sender_name"]
    footer_message = state["footer_message"]
    scope = (data.get("recipient_scope") or "all").strip()
    emp_id = state["employee_id"]
    dept_id = int(data.get("department_id")) if str(data.get("department_id") or "").isdigit() else None
    draft_id = int(data.get("draft_id")) if str(data.get("draft_id") or "").isdigit() else None
    send_email_flag = str(data.get("send_email") or "").lower() in ("1", "true", "on", "yes")

    if not emp_name or not message:
        if request.is_json:
            return jsonify({"status": "error", "message": "Employee name and greeting message are required."}), 400
        flash("Employee name and greeting message are required.", "danger")
        return redirect(url_for("engagement.birthday_assistant"))

    # If employee_id selected and no explicit photo_url passed, use genuine uploaded photo if available
    if emp_id and not state.get("photo_url"):
        emp_obj = db.session.get(Employee, emp_id)
        if emp_obj:
            state["photo_url"] = get_uploaded_photo_url(emp_obj)

    # Optional validated background image upload -> persistent poster storage
    bg_file = request.files.get("bg_image") if request.files else None
    if bg_file and bg_file.filename:
        fname = secure_filename(bg_file.filename)
        ext = os.path.splitext(fname)[1].lower()
        if ext not in (".png", ".jpg", ".jpeg", ".webp"):
            flash("Invalid background image format (PNG, JPG, WEBP only).", "danger")
            return redirect(url_for("engagement.birthday_assistant"))
        raw_bg = bg_file.read()
        if len(raw_bg) > 5 * 1024 * 1024:
            flash("Background image must be 5MB or smaller.", "danger")
            return redirect(url_for("engagement.birthday_assistant"))
        try:
            Image.open(io.BytesIO(raw_bg)).verify()
            bg_img = Image.open(io.BytesIO(raw_bg)).convert("RGB")
        except Exception:
            flash("Uploaded background file is not a valid image.", "danger")
            return redirect(url_for("engagement.birthday_assistant"))
        posters_dir = get_poster_storage_dir()
        bg_fname = f"poster_bg_{uuid.uuid4().hex[:10]}.png"
        bg_img.save(os.path.join(posters_dir, bg_fname), format="PNG")
        state["bg_url"] = f"/engagement/poster-assets/{bg_fname}"

    if scope == "department" and dept_id:
        targets = Employee.query.filter_by(department_id=dept_id).all()
    elif scope == "individual" and emp_id:
        targets = Employee.query.filter_by(id=emp_id).all()
    elif scope == "selected":
        if request.form:
            sel_ids = [int(x) for x in request.form.getlist("selected_employee_ids") if str(x).isdigit()]
        else:
            raw_ids = data.get("selected_employee_ids") or []
            sel_ids = [int(x) for x in raw_ids if str(x).isdigit()]
        targets = Employee.query.filter(Employee.id.in_(sel_ids)).all() if sel_ids else []
    else:
        targets = Employee.query.all()

    is_draft = action == "draft"
    poster = db.session.get(BirthdayPoster, draft_id) if draft_id else None
    if poster:
        poster.employee_id = emp_id
        poster.employee_name = emp_name[:120]
        poster.department_name = dept_name[:120] if dept_name else None
        poster.template_name = template_name[:80]
        poster.heading = heading[:200]
        poster.message = message
        poster.company_name = company_name[:160]
        poster.sender_name = sender_name[:120]
        poster.footer_message = footer_message[:255] if footer_message else None
        poster.recipient_scope = scope
        poster.recipient_count = len(targets)
        poster.status = "Draft" if is_draft else "Published"
    else:
        poster = BirthdayPoster(
            employee_id=emp_id,
            employee_name=emp_name[:120],
            department_name=dept_name[:120] if dept_name else None,
            template_name=template_name[:80],
            heading=heading[:200],
            message=message,
            company_name=company_name[:160],
            sender_name=sender_name[:120],
            footer_message=footer_message[:255] if footer_message else None,
            recipient_scope=scope,
            recipient_count=len(targets),
            status="Draft" if is_draft else "Published",
            created_by=current_user.id,
        )
        db.session.add(poster)
    db.session.flush()
    mark_template_recently_used(template_name)

    # Render and save 2000x2500 PNG into persistent storage
    png_filename = None
    png_url = None
    try:
        png_bytes = render_poster_png(state, width=2000, height=2500)
        posters_dir = get_poster_storage_dir()
        png_filename = f"poster_{poster.id}_{uuid.uuid4().hex[:8]}.png"
        with open(os.path.join(posters_dir, png_filename), "wb") as f:
            f.write(png_bytes)
        png_url = f"/engagement/poster-assets/{png_filename}"
    except Exception:
        pass

    asset_meta = dict(state)
    asset_meta["png_filename"] = png_filename
    asset_meta["png_url"] = png_url
    save_poster_assets(poster.id, asset_meta)

    notified_users = set()
    today_iso = date.today().isoformat()
    if not is_draft:
        for t_emp in targets:
            if not t_emp.user_id or t_emp.user_id in notified_users:
                continue
            # Prevent duplicate birthday poster notifications for the same poster/user or same celebrant today
            dedup_key = f"bday_poster_{emp_id or poster.id}_{today_iso}_u{t_emp.user_id}"
            existing_notif = Notification.query.filter_by(user_id=t_emp.user_id, dedup_key=dedup_key).first()
            if existing_notif:
                continue
            notified_users.add(t_emp.user_id)
            create_notification(
                user_id=t_emp.user_id,
                title=f"Birthday Poster: {emp_name}",
                message=f"{heading} — {message[:180]}",
                category="Birthday",
                link_url=url_for("engagement.view_birthday_poster", poster_id=poster.id),
                dedup_key=dedup_key,
                commit=False,
            )
            if send_email_flag:
                try:
                    from app.utils.email_service import send_important_notification
                    send_important_notification(
                        t_emp,
                        title=f"Happy Birthday {emp_name}!",
                        message=message,
                        category="Birthday",
                        send_in_app=False,
                        send_email=True,
                    )
                except Exception:
                    pass

    db.session.commit()
    log_audit(
        "Draft" if is_draft else "Publish",
        "Birthday Poster",
        f"{'Saved AI poster draft' if is_draft else 'Published AI birthday poster'} for {emp_name} ({len(notified_users)} recipients)",
        affected_record_id=poster.id,
    )

    if request.is_json:
        return jsonify({
            "status": "ok",
            "poster_id": poster.id,
            "notified_count": len(notified_users),
            "view_url": url_for("engagement.view_birthday_poster", poster_id=poster.id),
            "download_url": url_for("engagement.download_birthday_poster", poster_id=poster.id),
        })

    flash(
        f"Birthday poster for {emp_name} {'saved as draft' if is_draft else f'published to {len(notified_users)} employee(s)'}.",
        "info" if is_draft else "success",
    )
    return redirect(url_for("engagement.view_birthday_poster", poster_id=poster.id))
