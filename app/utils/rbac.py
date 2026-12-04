"""
EBT System — Role & Permission Access Control Utilities (RBAC)
Provides unified decorators and helpers across all 5 enterprise roles:
- Super Admin (superadmin)
- Admin (admin)
- HR (hr)
- Supervisor / Manager (supervisor)
- Employee (employee)
"""

from functools import wraps
from flask import abort, flash
from flask_login import current_user

from app.models import UserRole


def role_required(*allowed_roles):
    """
    Restrict route access to users matching one of the allowed UserRole values.
    Super Admin is always permitted unless explicitly excluded by using @superadmin_required.
    """
    allowed_set = set(allowed_roles)

    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if not current_user.is_authenticated:
                abort(401)
            if current_user.is_superadmin:
                return f(*args, **kwargs)
            if current_user.role in allowed_set:
                return f(*args, **kwargs)
            # Also support dynamic RBAC role mapping
            if UserRole.HR in allowed_set and current_user.is_hr:
                return f(*args, **kwargs)
            if UserRole.SUPERVISOR in allowed_set and current_user.is_supervisor:
                return f(*args, **kwargs)
            flash("Unauthorized access: your role does not permit this action.", "danger")
            abort(403)
        return decorated
    return decorator


def permission_required(permission_slug: str):
    """
    Restrict route access based on granular RBAC permission slug.
    """
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if not current_user.is_authenticated:
                abort(401)
            if current_user.is_superadmin or current_user.has_permission(permission_slug):
                return f(*args, **kwargs)
            flash("You do not possess the required permission to access this resource.", "danger")
            abort(403)
        return decorated
    return decorator


def hr_or_admin_required(f):
    """Allow Super Admin, Admin, or HR."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            abort(401)
        if current_user.is_hr_or_admin:
            return f(*args, **kwargs)
        flash("Access restricted to Admin or HR personnel.", "danger")
        abort(403)
    return decorated


def supervisor_or_above_required(f):
    """Allow Super Admin, Admin, HR, or Supervisor / Manager."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            abort(401)
        if current_user.is_supervisor_or_above:
            return f(*args, **kwargs)
        flash("Access restricted to Supervisor / Manager or above.", "danger")
        abort(403)
    return decorated
