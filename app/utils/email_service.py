"""Centralized Important Notification & Email Delivery Helper with Company -> Personal Email fallback."""

import os
import re
import smtplib
from email.message import EmailMessage
from app.extensions import db
from app.models import Notification
from app.utils.audit_service import log_audit

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _is_valid_email(addr: str | None) -> bool:
    return bool(addr and _EMAIL_RE.match(addr.strip()))


def resolve_employee_email(employee) -> tuple[str | None, str | None]:
    """Return (email_address, error_reason) using Company Email -> Personal Email fallback."""
    if not employee:
        return None, "Employee record not found."
    company_email = (getattr(employee, "email", None) or "").strip()
    if _is_valid_email(company_email):
        return company_email, None

    profile = getattr(employee, "profile", None)
    personal_email = (getattr(profile, "personal_email", None) or "").strip() if profile else ""
    if _is_valid_email(personal_email):
        return personal_email, None

    return None, "No valid Company Email or Personal Email found."


def send_email_smtp(to_addr: str, subject: str, body_text: str, body_html: str | None = None) -> tuple[bool, str]:
    """Send an email using configured SMTP environment variables. Never hardcodes credentials."""
    host = os.environ.get("MAIL_SERVER", "").strip()
    port = int(os.environ.get("MAIL_PORT", "587") or 587)
    username = os.environ.get("MAIL_USERNAME", "").strip()
    password = os.environ.get("MAIL_PASSWORD", "").strip()
    sender = os.environ.get("MAIL_DEFAULT_SENDER", username or "noreply@hrms360.local").strip()

    if not host:
        return False, "SMTP server (MAIL_SERVER) is not configured."

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = to_addr
    msg.set_content(body_text)
    if body_html:
        msg.add_alternative(body_html, subtype="html")

    try:
        with smtplib.SMTP(host, port, timeout=10) as server:
            server.starttls()
            if username and password:
                server.login(username, password)
            server.send_message(msg)
        return True, "Sent"
    except Exception as exc:
        return False, str(exc)[:200]


def send_important_notification(
    employee,
    title: str,
    message: str,
    category: str = "General",
    send_in_app: bool = True,
    send_email: bool = True,
) -> dict:
    """Deliver an important notification in-app and/or via email with Company -> Personal fallback."""
    result = {"in_app_saved": False, "email_sent": False, "recipient": None, "error": None}

    if send_in_app and employee and getattr(employee, "user_id", None):
        notif = Notification(
            user_id=employee.user_id,
            title=title[:160],
            message=message,
            category=category[:50],
        )
        db.session.add(notif)
        db.session.commit()
        result["in_app_saved"] = True

    if send_email:
        to_addr, err = resolve_employee_email(employee)
        result["recipient"] = to_addr
        if not to_addr:
            result["error"] = err
            log_audit("Email Failed", "Notifications", f"{title}: {err}", affected_record_id=getattr(employee, "employee_id", None))
            return result

        ok, info = send_email_smtp(to_addr, f"HRMS360: {title}", message)
        result["email_sent"] = ok
        if not ok:
            result["error"] = info
        log_audit(
            "Email Sent" if ok else "Email Failed",
            "Notifications",
            f"To {to_addr} ({category}): {info}",
            affected_record_id=getattr(employee, "employee_id", None),
        )

    return result
