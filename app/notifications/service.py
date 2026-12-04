"""
In-app Notification Service for EBT System.
Safe, deduplicated persistence for Expense, Onboarding, Break, Attendance, and System events.
"""

from app.extensions import db
from app.models import Notification, User


def create_notification(user_id, title, message, category="system", link_url=None, dedup_key=None, commit=True):
    """Create a notification for user_id, skipping duplicates if dedup_key already exists."""
    if not user_id:
        return None
    if dedup_key:
        existing = Notification.query.filter_by(user_id=user_id, dedup_key=dedup_key).first()
        if existing:
            return existing

    notif = Notification(
        user_id=user_id,
        title=(title or "Notification")[:160],
        message=(message or "")[:500],
        category=(category or "system")[:40],
        link_url=link_url[:255] if link_url else None,
        dedup_key=dedup_key[:120] if dedup_key else None,
        is_read=False,
    )
    db.session.add(notif)
    if commit:
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            return None
    return notif


def notify_roles(roles, title, message, category="system", link_url=None, dedup_prefix=None, exclude_user_id=None, commit=True):
    """Notify all active users holding any of the given UserRole enum members."""
    if not roles:
        return 0
    users = User.query.filter(
        User.role.in_(roles),
        User.is_active.is_(True),
    ).all()
    count = 0
    for user in users:
        if exclude_user_id and user.id == exclude_user_id:
            continue
        dkey = f"{dedup_prefix}_u{user.id}" if dedup_prefix else None
        if create_notification(
            user_id=user.id,
            title=title,
            message=message,
            category=category,
            link_url=link_url,
            dedup_key=dkey,
            commit=False,
        ):
            count += 1
    if commit and count > 0:
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            return 0
    return count
