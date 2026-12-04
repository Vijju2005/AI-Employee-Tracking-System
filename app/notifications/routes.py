"""
Notifications Blueprint Routes
Provides notification feed page and JSON endpoints for topbar bell dropdown.
"""

from flask import Blueprint, render_template, jsonify, request, redirect, url_for, flash, abort
from flask_login import login_required, current_user

from app.extensions import db
from app.models import Notification

notifications_bp = Blueprint("notifications", __name__, url_prefix="/notifications")


@notifications_bp.route("/")
@login_required
def index():
    """Full notification center page for the current user."""
    status_filter = request.args.get("status", "").strip()
    cat_filter = request.args.get("category", "").strip()

    query = Notification.query.filter_by(user_id=current_user.id)
    if status_filter == "unread":
        query = query.filter_by(is_read=False)
    elif status_filter == "read":
        query = query.filter_by(is_read=True)
    if cat_filter:
        query = query.filter_by(category=cat_filter)

    items = query.order_by(Notification.created_at.desc()).limit(100).all()
    unread_count = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()

    return render_template(
        "notifications/index.html",
        notifications=items,
        unread_count=unread_count,
        status_filter=status_filter,
        cat_filter=cat_filter,
    )


@notifications_bp.route("/api/list")
@login_required
def api_list():
    """Return latest notifications & unread count for current user's bell dropdown."""
    items = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(12)
        .all()
    )
    unread_count = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    return jsonify({
        "unread_count": unread_count,
        "items": [n.to_dict() for n in items],
    })


@notifications_bp.route("/<int:notif_id>/read", methods=["POST"])
@login_required
def mark_read(notif_id):
    """Mark a single notification as read (ownership enforced)."""
    notif = db.session.get(Notification, notif_id)
    if not notif:
        abort(404)
    if notif.user_id != current_user.id:
        abort(403)

    notif.is_read = True
    db.session.commit()

    unread_count = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({"ok": True, "unread_count": unread_count})

    next_url = request.form.get("next") or url_for("notifications.index")
    return redirect(next_url)


@notifications_bp.route("/read-all", methods=["POST"])
@login_required
def mark_all_read():
    """Mark all unread notifications for the current user as read."""
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({"ok": True, "unread_count": 0})

    flash("All notifications marked as read.", "success")
    return redirect(url_for("notifications.index"))
