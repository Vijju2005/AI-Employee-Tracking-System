"""
EBT System — Roles & Permissions Blueprint (RBAC)
Enterprise User & Access Management:
- Dynamic Role Management (Super Admin, Admin, HR Manager, Team Lead, Employee)
- Permission Management (module-based permissions like users, attendance, payroll, reports)
- Role-Permission Matrix (Assign granular permissions to roles)
- User-Role Assignment
"""

from functools import wraps
from flask import Blueprint, render_template, redirect, url_for, flash, request, abort
from flask_login import login_required, current_user

from app.extensions import db
from app.models import Role, Permission, User, UserRole, normalize_user_role, user_roles, role_permissions

roles_bp = Blueprint("roles", __name__, url_prefix="/roles")

# Canonical alias normalization to prevent duplicate "Admin" / "Administrator" / "Super Admin" roles
ROLE_ALIAS_MAP = {
    "admin": "administrator",
    "administrator": "administrator",
    "super admin": "super admin",
    "superadmin": "super admin",
    "super administrator": "super admin",
    "hr": "hr manager",
    "hr manager": "hr manager",
    "supervisor": "supervisor / manager",
    "manager": "supervisor / manager",
    "supervisor / manager": "supervisor / manager",
    "manager / supervisor": "supervisor / manager",
    "employee": "standard employee",
    "standard employee": "standard employee",
}


def _canonical_role_key(name: str) -> str:
    low = (name or "").strip().lower()
    return ROLE_ALIAS_MAP.get(low, low)


def _deduplicate_roles(role_list):
    seen = set()
    unique = []
    for r in role_list:
        key = _canonical_role_key(r.name)
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique


def admin_or_rbac_required(permission_slug=None):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if not current_user.is_authenticated:
                abort(401)
            # Super Admin has unrestricted access
            if current_user.is_superadmin:
                return f(*args, **kwargs)
            # Admin has management access
            if current_user.is_admin:
                return f(*args, **kwargs)
            # Granular check
            if permission_slug and current_user.has_permission(permission_slug):
                return f(*args, **kwargs)
            flash("You do not possess the required permissions to perform this operation.", "danger")
            abort(403)
        return decorated
    return decorator


# ── Roles Overview & List ──────────────────────────────────────────────────────

@roles_bp.route("/")
@login_required
@admin_or_rbac_required("manage_roles")
def index():
    raw_roles = Role.query.order_by(Role.id.asc()).all()
    roles = _deduplicate_roles(raw_roles)
    permissions = Permission.query.order_by(Permission.module.asc(), Permission.name.asc()).all()
    # Group permissions by module
    modules = {}
    for p in permissions:
        modules.setdefault(p.module.title(), []).append(p)

    return render_template("roles/index.html", roles=roles, permissions=permissions, modules=modules)


@roles_bp.route("/add", methods=["POST"])
@login_required
@admin_or_rbac_required("manage_roles")
def add_role():
    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()
    permission_ids = request.form.getlist("permission_ids", type=int)

    if not name:
        flash("Role name is required.", "danger")
        return redirect(url_for("roles.index"))

    # Case-insensitive & alias-aware duplicate check (prevents duplicate Admin / Administrator)
    target_key = _canonical_role_key(name)
    for existing in Role.query.all():
        if existing.name.strip().lower() == name.lower() or _canonical_role_key(existing.name) == target_key:
            flash(f"Role '{name}' conflicts with existing role '{existing.name}'. Duplicate roles are not permitted.", "danger")
            return redirect(url_for("roles.index"))

    role = Role(name=name, description=description, is_system=False)
    if permission_ids:
        selected_perms = Permission.query.filter(Permission.id.in_(permission_ids)).all()
        role.permissions = selected_perms

    db.session.add(role)
    db.session.commit()
    flash(f"Role '{name}' created successfully with {len(role.permissions)} permission(s).", "success")
    return redirect(url_for("roles.index"))


@roles_bp.route("/<int:role_id>/edit", methods=["GET", "POST"])
@login_required
@admin_or_rbac_required("manage_roles")
def edit_role(role_id):
    role = db.session.get(Role, role_id)
    if not role:
        flash(f"Role with ID {role_id} does not exist.", "danger")
        return redirect(url_for("roles.index"))

    if request.method == "GET":
        return redirect(url_for("roles.index"))

    description = request.form.get("description", "").strip()
    permission_ids = request.form.getlist("permission_ids", type=int)

    # Allow editing name only if not a system role
    if not role.is_system:
        name = request.form.get("name", "").strip()
        if name:
            target_key = _canonical_role_key(name)
            for other in Role.query.filter(Role.id != role.id).all():
                if other.name.strip().lower() == name.lower() or _canonical_role_key(other.name) == target_key:
                    flash(f"Role name '{name}' conflicts with existing role '{other.name}'.", "danger")
                    return redirect(url_for("roles.index"))
            role.name = name

    role.description = description
    selected_perms = Permission.query.filter(Permission.id.in_(permission_ids)).all() if permission_ids else []
    role.permissions = selected_perms

    db.session.commit()
    flash(f"Role '{role.name}' permissions updated successfully ({len(selected_perms)} assigned).", "success")
    return redirect(url_for("roles.index"))


# ── Permissions Management ─────────────────────────────────────────────────────

@roles_bp.route("/permissions")
@login_required
@admin_or_rbac_required("manage_permissions")
def permissions_list():
    permissions = Permission.query.order_by(Permission.module.asc(), Permission.name.asc()).all()
    modules = {}
    for p in permissions:
        modules.setdefault(p.module.title(), []).append(p)
    return render_template("roles/permissions.html", permissions=permissions, modules=modules)


@roles_bp.route("/permissions/add", methods=["POST"])
@login_required
@admin_or_rbac_required("manage_permissions")
def add_permission():
    name = request.form.get("name", "").strip()
    slug = request.form.get("slug", "").strip().lower().replace(" ", "_")
    module = request.form.get("module", "general").strip().lower()
    description = request.form.get("description", "").strip()

    if not name or not slug:
        flash("Permission name and slug identifier are required.", "danger")
        return redirect(url_for("roles.permissions_list"))

    if Permission.query.filter_by(slug=slug).first():
        flash(f"Permission identifier '{slug}' already exists.", "danger")
        return redirect(url_for("roles.permissions_list"))

    perm = Permission(name=name, slug=slug, module=module, description=description)
    db.session.add(perm)
    db.session.commit()
    flash(f"Permission '{name}' added successfully.", "success")
    return redirect(url_for("roles.permissions_list"))


# ── User Role Assignments ──────────────────────────────────────────────────────

@roles_bp.route("/users")
@login_required
@admin_or_rbac_required("manage_users")
def user_roles_list():
    q = request.args.get("q", "").strip()
    role_filter = request.args.get("role", "").strip().lower()
    query = User.query.distinct()
    if q:
        query = query.filter(
            db.or_(
                User.username.ilike(f"%{q}%"),
                User.email.ilike(f"%{q}%"),
            )
        )
    if role_filter:
        try:
            target_enum = normalize_user_role(role_filter)
            query = query.filter(User.role == target_enum)
        except Exception:
            pass

    page = request.args.get("page", 1, type=int)
    pagination = query.order_by(User.id.asc()).paginate(page=page, per_page=15, error_out=False)
    roles = _deduplicate_roles(Role.query.order_by(Role.name.asc()).all())

    return render_template(
        "roles/user_assignments.html",
        pagination=pagination,
        users=pagination.items,
        roles=roles,
        search_q=q,
        role_filter=role_filter,
        user_roles_enum=UserRole,
    )


@roles_bp.route("/users/<int:user_id>/assign", methods=["GET", "POST"])
@login_required
@admin_or_rbac_required("manage_users")
def assign_user_roles(user_id):
    user = db.session.get(User, user_id)
    if not user:
        flash(f"User with ID {user_id} does not exist.", "danger")
        return redirect(url_for("roles.user_roles_list"))

    if request.method == "GET":
        return redirect(url_for("roles.user_roles_list"))

    base_role_val = request.form.get("base_role", "").strip()
    if base_role_val:
        new_base_role = normalize_user_role(base_role_val)
        # Prevent non-superadmin from elevating accounts to SuperAdmin
        if new_base_role == UserRole.SUPERADMIN and not current_user.is_superadmin:
            flash("Only a Super Admin can assign the Super Admin role.", "danger")
            return redirect(url_for("roles.user_roles_list"))
        if user.id == current_user.id and user.role == UserRole.SUPERADMIN and new_base_role != UserRole.SUPERADMIN:
            flash("You cannot demote your own Super Admin account.", "warning")
            return redirect(url_for("roles.user_roles_list"))
        user.role = new_base_role

    role_ids = request.form.getlist("role_ids", type=int)
    selected_roles = Role.query.filter(Role.id.in_(role_ids)).all() if role_ids else []
    user.roles = selected_roles

    # Optional 2FA switch toggle per user
    user.two_factor_enabled = request.form.get("two_factor_enabled") == "on"

    db.session.commit()
    flash(f"Roles and security settings updated for user '{user.username}'.", "success")
    return redirect(url_for("roles.user_roles_list"))
