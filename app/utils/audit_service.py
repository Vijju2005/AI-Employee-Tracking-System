"""Centralized Login History and System Audit Logging helpers."""

import uuid
from datetime import datetime, timezone
from flask import request, session
from flask_login import current_user
from app.extensions import db
from app.models import AuditLog, LoginHistory


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _client_ip() -> str:
    try:
        return (request.remote_addr or "")[:64]
    except RuntimeError:
        return ""


def record_login(user=None, status: str = "Success", username_attempted: str | None = None) -> None:
    """Record a successful or failed login attempt in LoginHistory."""
    try:
        emp_code = None
        full_name = None
        role_val = None
        uid = None
        uname = (username_attempted or "").strip()

        if user is not None:
            uid = user.id
            uname = user.username
            role_val = user.role.value if hasattr(user.role, "value") else str(user.role)
            if getattr(user, "employee", None):
                emp_code = user.employee.employee_id
                full_name = user.employee.full_name
            else:
                full_name = user.username

        token = uuid.uuid4().hex[:32] if status == "Success" else None
        now = _utcnow()
        entry = LoginHistory(
            user_id=uid,
            employee_code=emp_code,
            username=uname or "unknown",
            full_name=full_name,
            role=role_val,
            login_at=now,
            last_activity_at=now if status == "Success" else None,
            ip_address=_client_ip(),
            user_agent=(request.headers.get("User-Agent") or "")[:255] if request else "",
            status=status,
            session_token=token,
        )
        db.session.add(entry)
        db.session.flush()
        if status == "Success":
            session["login_history_id"] = entry.id
        db.session.commit()
    except Exception:
        db.session.rollback()


def record_logout(status: str = "Logged Out") -> None:
    """Update the active LoginHistory record on logout or session expiration."""
    try:
        lh_id = session.pop("login_history_id", None)
        if not lh_id:
            return
        entry = db.session.get(LoginHistory, lh_id)
        if not entry:
            return
        now = _utcnow()
        entry.logout_at = now
        entry.last_activity_at = now
        if entry.login_at:
            entry.session_duration_seconds = max(0, int((now - entry.login_at).total_seconds()))
        entry.status = status
        db.session.commit()
    except Exception:
        db.session.rollback()


def log_audit(
    action: str,
    module: str,
    details: str = "",
    affected_record_id=None,
    user=None,
    employee_id: str | None = None,
    old_values: dict | None = None,
    new_values: dict | None = None,
    status: str = "Success",
) -> None:
    """Record a genuine administrative or system activity in AuditLog."""
    import json
    try:
        actor = user
        if actor is None and current_user and getattr(current_user, "is_authenticated", False):
            actor = current_user
        uid = getattr(actor, "id", None) if actor else None
        uname = getattr(actor, "username", None) if actor else "system"
        urole = (
            actor.role.value
            if actor and hasattr(actor, "role") and hasattr(actor.role, "value")
            else (str(getattr(actor, "role", "")) if actor else "system")
        )
        emp_code = employee_id
        if not emp_code and actor and getattr(actor, "employee", None):
            emp_code = actor.employee.employee_id
        ua = (request.headers.get("User-Agent") or "")[:255] if request else ""
        entry = AuditLog(
            user_id=uid,
            employee_id=str(emp_code)[:40] if emp_code else None,
            username=uname,
            user_role=urole,
            action=action[:80],
            module=module[:80],
            details=details,
            affected_record_id=str(affected_record_id)[:80] if affected_record_id is not None else None,
            old_values=json.dumps(old_values, default=str) if old_values else None,
            new_values=json.dumps(new_values, default=str) if new_values else None,
            status=(status or "Success")[:30],
            ip_address=_client_ip(),
            user_agent=ua,
        )
        db.session.add(entry)
        db.session.commit()
    except Exception:
        db.session.rollback()
