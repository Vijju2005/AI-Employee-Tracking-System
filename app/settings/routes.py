"""
EBT System – Dedicated Enterprise Settings Hub
Contains role-gated sub-modules: Roles & RBAC, Departments, Plans, Calendar Year, Expense Types.
"""

from flask import Blueprint, render_template, abort
from flask_login import login_required, current_user

from app.models import Department, Role, Package, CalendarYear, ExpenseType

settings_bp = Blueprint("settings", __name__, url_prefix="/settings")


@settings_bp.route("/")
@login_required
def index():
    """Dedicated Enterprise Settings Hub with RBAC sub-module cards."""
    if not current_user.is_hr_or_admin:
        abort(403)

    counts = {
        "roles": Role.query.count(),
        "departments": Department.query.count(),
        "plans": Package.query.filter_by(is_active=True).count(),
        "calendar_years": CalendarYear.query.count(),
        "expense_types": ExpenseType.query.count(),
    }
    return render_template("settings/index.html", counts=counts)


@settings_bp.route("/plans")
@login_required
def plans_overview():
    """Subscription Plans & Quotas overview inside Settings for Admin & Super Admin."""
    if not current_user.is_admin:
        abort(403)
    packages = Package.query.order_by(Package.price_per_month.asc()).all()
    return render_template("settings/plans.html", packages=packages)
