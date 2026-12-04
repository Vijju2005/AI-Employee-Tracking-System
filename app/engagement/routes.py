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
