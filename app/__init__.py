"""
EBT System — Application Factory
"""

import os
from flask import Flask
from config import get_config
from app.extensions import db, login_manager, csrf, mail


def create_app(config_class=None):
    flask_app = Flask(__name__, template_folder="templates", static_folder="static")

    # Load config (instantiate if a class is provided to evaluate dynamic __init__)
    if config_class is None:
        config_class = get_config()
    if isinstance(config_class, type):
        config_obj = config_class()
    else:
        config_obj = config_class
    flask_app.config.from_object(config_obj)

    # Ensure reports directory exists
    os.makedirs(flask_app.config.get("REPORTS_DIR", "app/static/reports"), exist_ok=True)

    # Trust 1 upstream reverse proxy hop (Render) without trusting arbitrary client-spoofed headers
    from werkzeug.middleware.proxy_fix import ProxyFix
    flask_app.wsgi_app = ProxyFix(flask_app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    # Init extensions
    db.init_app(flask_app)
    login_manager.init_app(flask_app)
    csrf.init_app(flask_app)
    mail.init_app(flask_app)

    # User loader
    from app.models import User
    from app.utils.avatar_service import get_employee_avatar_url, get_uploaded_photo_url

    flask_app.jinja_env.globals["employee_avatar_url"] = get_employee_avatar_url
    flask_app.jinja_env.globals["employee_has_uploaded_photo"] = lambda emp: bool(get_uploaded_photo_url(emp))

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    # Register blueprints
    from app.auth.routes import auth_bp
    from app.dashboard.routes import dashboard_bp
    from app.employees.routes import employees_bp
    from app.attendance.routes import attendance_bp
    from app.breaks.routes import breaks_bp
    from app.leave.routes import leave_bp
    from app.reports.routes import reports_bp
    from app.ml.routes import ml_bp
    from app.holidays.routes import holidays_bp
    from app.payroll.routes import payroll_bp
    from app.superadmin.routes import superadmin_bp
    from app.roles.routes import roles_bp
    from app.settings.routes import settings_bp
    from app.expenses.routes import expenses_bp
    from app.notifications.routes import notifications_bp
    from app.offer_letters.routes import offer_letters_bp
    from app.engagement.routes import engagement_bp
    from app.enterprise.routes import enterprise_bp

    flask_app.register_blueprint(auth_bp)
    flask_app.register_blueprint(dashboard_bp)
    flask_app.register_blueprint(employees_bp)
    flask_app.register_blueprint(attendance_bp)
    flask_app.register_blueprint(breaks_bp)
    flask_app.register_blueprint(leave_bp)
    flask_app.register_blueprint(reports_bp)
    flask_app.register_blueprint(ml_bp)
    flask_app.register_blueprint(holidays_bp)
    flask_app.register_blueprint(payroll_bp)
    flask_app.register_blueprint(superadmin_bp)
    flask_app.register_blueprint(roles_bp)
    flask_app.register_blueprint(settings_bp)
    flask_app.register_blueprint(expenses_bp)
    flask_app.register_blueprint(notifications_bp)
    flask_app.register_blueprint(offer_letters_bp)
    flask_app.register_blueprint(engagement_bp)
    flask_app.register_blueprint(enterprise_bp)

    # Register custom template filters
    import json
    @flask_app.template_filter("from_json")
    def from_json_filter(value):
        if not value:
            return []
        try:
            return json.loads(value)
        except Exception:
            return []

    # Lightweight idempotent database table check on first boot
    if not flask_app.config.get("TESTING", False):
        try:
            with flask_app.app_context():
                # Ensure all defined model tables exist (e.g. holidays, company_locations, calendar_years)
                from app.models import (
                    Holiday, Employee, EmployeeDocument, CompanyPolicy, EmployeeProfile,
                    CompanyLocation, CalendarYear, ExpenseType, ExpenseApprovalLog, Notification,
                    OfferLetter, BirthdayTemplate, BroadcastMessage
                )  # Explicitly import models to register with metadata
                from sqlalchemy import inspect
                inspector = inspect(db.engine)
                existing_tables = inspector.get_table_names()
                if any(t not in existing_tables for t in ["holidays", "employee_documents", "company_policies", "employee_profiles", "calendar_years", "expense_types", "expense_approval_logs", "notifications", "offer_letters", "birthday_templates", "broadcast_messages"]) or len(existing_tables) < 5:
                    flask_app.logger.info("Creating any missing database tables (tables found: %s)...", existing_tables)
                    db.create_all()
                    if len(existing_tables) < 5:
                        try:
                            import bootstrap
                            bootstrap.bootstrap_database()
                        except Exception as bs_err:
                            flask_app.logger.warning("Startup bootstrap error: %s", bs_err)

                try:
                    from app.roles.seeder import seed_rbac_and_packages
                    seed_rbac_and_packages(db.session)
                except Exception as rbac_seed_err:
                    flask_app.logger.warning("Auto RBAC seed warning: %s", rbac_seed_err)

                try:
                    from app.expenses.seeder import seed_default_expense_types
                    seed_default_expense_types()
                except Exception as exp_seed_err:
                    flask_app.logger.warning("Auto expense type seed warning: %s", exp_seed_err)

                # Seed Karnataka 2026 holidays idempotently if missing
                try:
                    from app.holidays.seeder import seed_karnataka_holidays_2026
                    seed_karnataka_holidays_2026()
                except Exception as seed_err:
                    flask_app.logger.warning("Auto holiday seed error: %s", seed_err)

                # Seed Default Calendar Year 2026 idempotently if missing
                try:
                    from app.holidays.seeder import seed_default_calendar_years
                    seed_default_calendar_years()
                except Exception as cal_err:
                    flask_app.logger.warning("Auto calendar year seed error: %s", cal_err)

                # Safe idempotent column migration for existing tables
                inspector = inspect(db.engine)
                existing_tables = inspector.get_table_names()
                # Ensure companies table columns exist
                if "companies" in existing_tables:
                    comp_cols = [c["name"] for c in inspector.get_columns("companies")]
                    comp_cols_to_add = [
                        ("logo", "VARCHAR(255) NULL"),
                        ("registration_number", "VARCHAR(100) NULL"),
                        ("gstin", "VARCHAR(50) NULL"),
                        ("pan", "VARCHAR(50) NULL"),
                        ("industry", "VARCHAR(100) NULL"),
                        ("country", "VARCHAR(100) DEFAULT 'India'"),
                        ("state", "VARCHAR(100) NULL"),
                        ("city", "VARCHAR(100) NULL"),
                        ("pincode", "VARCHAR(20) NULL"),
                        ("employee_limit", "INT NULL"),
                        ("user_limit", "INT NULL"),
                    ]
                    for col_name, col_sql in comp_cols_to_add:
                        if col_name not in comp_cols:
                            try:
                                from sqlalchemy import text
                                db.session.execute(text(f"ALTER TABLE companies ADD COLUMN {col_name} {col_sql}"))
                                db.session.commit()
                                flask_app.logger.info("Migrated companies table: added %s column.", col_name)
                            except Exception as c_mig_err:
                                db.session.rollback()

                # Ensure packages table columns exist
                if "packages" in existing_tables:
                    pkg_cols = [c["name"] for c in inspector.get_columns("packages")]
                    pkg_cols_to_add = [
                        ("description", "VARCHAR(255) NULL"),
                        ("billing_cycle", "VARCHAR(20) DEFAULT 'monthly'"),
                        ("max_users", "INT DEFAULT 5"),
                        ("trial_period_days", "INT DEFAULT 14"),
                    ]
                    for col_name, col_sql in pkg_cols_to_add:
                        if col_name not in pkg_cols:
                            try:
                                from sqlalchemy import text
                                db.session.execute(text(f"ALTER TABLE packages ADD COLUMN {col_name} {col_sql}"))
                                db.session.commit()
                                flask_app.logger.info("Migrated packages table: added %s column.", col_name)
                            except Exception as p_mig_err:
                                db.session.rollback()

                # Create company_locations table if missing
                if "company_locations" not in existing_tables:
                    try:
                        CompanyLocation.__table__.create(db.engine, checkfirst=True)
                    except Exception as loc_err:
                        flask_app.logger.warning("Error creating company_locations table: %s", loc_err)

                from app.models import (
                    RecoveryState, RecoveryAttempt,
                    LoginHistory, SystemSetting, DatabaseBackupLog, AuditLog,
                    Meeting, PolicyAcknowledgement, BirthdayEmailLog, BirthdayPoster,
                    WorkforceRequest, PerformanceReview, TrainingProgram, TrainingAssignment,
                    EmployeeLifecycleEvent, AssetItem, HelpDeskTicket, KnowledgeArticle,
                )
                for rec_model in (
                    RecoveryState, RecoveryAttempt,
                    LoginHistory, SystemSetting, DatabaseBackupLog, AuditLog,
                    Meeting, PolicyAcknowledgement, BirthdayEmailLog, BirthdayPoster,
                    WorkforceRequest, PerformanceReview, TrainingProgram, TrainingAssignment,
                    EmployeeLifecycleEvent, AssetItem, HelpDeskTicket, KnowledgeArticle,
                ):
                    try:
                        rec_model.__table__.create(db.engine, checkfirst=True)
                    except Exception as rec_err:
                        flask_app.logger.warning("Error creating %s table: %s", rec_model.__tablename__, rec_err)

                if "company_policies" in existing_tables:
                    try:
                        cp_cols = {c["name"] for c in inspector.get_columns("company_policies")}
                        for col_name, col_ddl in [
                            ("target_audience", "VARCHAR(40) NOT NULL DEFAULT 'all'"),
                            ("target_roles", "TEXT"),
                            ("target_department_ids", "TEXT"),
                            ("target_employee_ids", "TEXT"),
                            ("mandatory_ack", "BOOLEAN NOT NULL DEFAULT 1"),
                        ]:
                            if col_name not in cp_cols:
                                db.session.execute(db.text(f"ALTER TABLE company_policies ADD COLUMN {col_name} {col_ddl}"))
                        db.session.commit()
                    except Exception:
                        db.session.rollback()

                if "audit_logs" in existing_tables:
                    try:
                        al_cols = {c["name"] for c in inspector.get_columns("audit_logs")}
                        for col_name, col_ddl in [
                            ("employee_id", "VARCHAR(40)"),
                            ("old_values", "TEXT"),
                            ("new_values", "TEXT"),
                            ("status", "VARCHAR(30) NOT NULL DEFAULT 'Success'"),
                            ("user_agent", "VARCHAR(255)"),
                        ]:
                            if col_name not in al_cols:
                                db.session.execute(db.text(f"ALTER TABLE audit_logs ADD COLUMN {col_name} {col_ddl}"))
                        db.session.commit()
                    except Exception:
                        db.session.rollback()

                if "employees" in existing_tables:
                    cols = [c["name"] for c in inspector.get_columns("employees")]
                    if "company_name" not in cols:
                        try:
                            from sqlalchemy import text
                            db.session.execute(text("ALTER TABLE employees ADD COLUMN company_name VARCHAR(150) DEFAULT 'HRMS360'"))
                            db.session.commit()
                            flask_app.logger.info("Migrated employees table: added company_name column.")
                        except Exception as mig_err:
                            db.session.rollback()
                            flask_app.logger.warning("Column migration skipped or failed: %s", mig_err)
                    if "manager_id" not in cols:
                        try:
                            from sqlalchemy import text
                            db.session.execute(text("ALTER TABLE employees ADD COLUMN manager_id INT NULL"))
                            db.session.commit()
                            flask_app.logger.info("Migrated employees table: added manager_id column.")
                        except Exception as mig_err:
                            db.session.rollback()
                            flask_app.logger.warning("manager_id column migration skipped: %s", mig_err)
                    if "location" not in cols:
                        try:
                            from sqlalchemy import text
                            db.session.execute(text("ALTER TABLE employees ADD COLUMN location VARCHAR(120) DEFAULT 'Bengaluru'"))
                            db.session.commit()
                            flask_app.logger.info("Migrated employees table: added location column.")
                        except Exception as mig_err:
                            db.session.rollback()
                            flask_app.logger.warning("location column migration skipped: %s", mig_err)

                # Ensure employee_profiles table columns exist
                if "employee_profiles" in existing_tables:
                    ep_cols = [c["name"] for c in inspector.get_columns("employee_profiles")]
                    ep_new_cols = [
                        ("bank_account_encrypted", "VARCHAR(255) NULL"),
                        ("education_details", "TEXT NULL"),
                        ("skills", "TEXT NULL"),
                        ("certifications", "TEXT NULL"),
                        ("work_experience_details", "TEXT NULL"),
                        ("city", "VARCHAR(100) NULL"),
                        ("state", "VARCHAR(100) NULL"),
                        ("pincode", "VARCHAR(20) NULL"),
                        ("country", "VARCHAR(80) DEFAULT 'India'"),
                        ("other_details", "TEXT NULL"),
                        ("onboarding_completed", "TINYINT(1) NOT NULL DEFAULT 0"),
                        ("completion_percentage", "INT NOT NULL DEFAULT 0"),
                    ]
                    for col_name, col_sql in ep_new_cols:
                        if col_name not in ep_cols:
                            try:
                                from sqlalchemy import text
                                db.session.execute(text(f"ALTER TABLE employee_profiles ADD COLUMN {col_name} {col_sql}"))
                                db.session.commit()
                                flask_app.logger.info("Migrated employee_profiles table: added %s column.", col_name)
                            except Exception as ep_mig_err:
                                db.session.rollback()

                # Ensure expenses table columns exist
                if "expenses" in existing_tables:
                    exp_cols = [c["name"] for c in inspector.get_columns("expenses")]
                    exp_new_cols = [
                        ("expense_name", "VARCHAR(180) NULL"),
                        ("calendar_year_id", "INT NULL"),
                        ("expense_type_id", "INT NULL"),
                        ("approved_amount", "FLOAT NULL"),
                        ("receipt_path", "VARCHAR(255) NULL"),
                        ("receipt_filename", "VARCHAR(255) NULL"),
                        ("rejection_reason", "TEXT NULL"),
                        ("approval_notes", "TEXT NULL"),
                        ("submitted_at", "DATETIME NULL"),
                    ]
                    for col_name, col_sql in exp_new_cols:
                        if col_name not in exp_cols:
                            try:
                                from sqlalchemy import text
                                db.session.execute(text(f"ALTER TABLE expenses ADD COLUMN {col_name} {col_sql}"))
                                db.session.commit()
                                flask_app.logger.info("Migrated expenses table: added %s column.", col_name)
                            except Exception:
                                db.session.rollback()

                # Ensure breaks table has description column
                if "breaks" in existing_tables:
                    brk_cols = [c["name"] for c in inspector.get_columns("breaks")]
                    if "description" not in brk_cols:
                        try:
                            from sqlalchemy import text
                            db.session.execute(text("ALTER TABLE breaks ADD COLUMN description VARCHAR(500) NULL"))
                            db.session.commit()
                            flask_app.logger.info("Migrated breaks table: added description column.")
                        except Exception:
                            db.session.rollback()

                # Ensure users table columns exist
                if "users" in existing_tables:
                    user_cols = [c["name"] for c in inspector.get_columns("users")]
                    cols_to_add = [
                        ("is_verified", "TINYINT(1) NOT NULL DEFAULT 1"),
                        ("two_factor_enabled", "TINYINT(1) NOT NULL DEFAULT 0"),
                        ("otp_code", "VARCHAR(6) NULL"),
                        ("otp_expires_at", "DATETIME NULL"),
                        ("company_id", "INT NULL"),
                    ]
                    for col_name, col_sql in cols_to_add:
                        if col_name not in user_cols:
                            try:
                                from sqlalchemy import text
                                db.session.execute(text(f"ALTER TABLE users ADD COLUMN {col_name} {col_sql}"))
                                db.session.commit()
                                flask_app.logger.info("Migrated users table: added %s column.", col_name)
                            except Exception as u_mig_err:
                                db.session.rollback()
                                flask_app.logger.warning("User column %s migration warning: %s", col_name, u_mig_err)

                    # Also ensure users.role is VARCHAR(30) to allow superadmin
                    try:
                        from sqlalchemy import text
                        db.session.execute(text("ALTER TABLE users MODIFY COLUMN role VARCHAR(30) NOT NULL DEFAULT 'employee'"))
                        db.session.commit()
                    except Exception as role_mod_err:
                        db.session.rollback()
        except Exception as init_err:
            flask_app.logger.warning("Auto db table creation skipped on startup: %s", init_err)

    # Health check endpoint for cloud deployment (e.g., Render, Railway, K8s)
    @flask_app.route("/health")
    def health():
        from flask import jsonify, request
        from sqlalchemy import text, inspect
        db_status = "healthy"
        tables = []
        migration_result = None
        try:
            db.session.execute(text("SELECT 1"))
            inspector = inspect(db.engine)
            tables = inspector.get_table_names()

            # Ensure all model tables exist, or run on demand via query param or if missing
            if "holidays" not in tables:
                from app.models import Holiday
                Holiday.__table__.create(db.engine, checkfirst=True)
                inspector = inspect(db.engine)
                tables = inspector.get_table_names()
                migration_result = "Created holidays table"

            # Ensure payroll, superadmin, and RBAC tables exist
            if any(t not in tables for t in ["payroll_items", "expenses", "expense_types", "expense_approval_logs", "notifications", "offer_letters", "birthday_templates", "broadcast_messages", "companies", "packages", "subscriptions", "roles", "permissions", "designations", "leave_type_policies", "job_openings", "job_candidates", "employee_documents", "company_policies", "employee_profiles", "company_locations", "calendar_years"]):
                db.create_all()
                inspector = inspect(db.engine)
                tables = inspector.get_table_names()
                migration_result = (migration_result or "") + " Initialized enterprise models."

            try:
                from app.expenses.seeder import seed_default_expense_types
                seed_default_expense_types()
            except Exception as exp_seed_err:
                flask_app.logger.warning("Expense type seeder warning: %s", exp_seed_err)

            # Ensure users table columns exist in production
            if "users" in tables:
                u_cols = [c["name"] for c in inspector.get_columns("users")]
                cols_to_add = [
                    ("is_verified", "TINYINT(1) NOT NULL DEFAULT 1"),
                    ("two_factor_enabled", "TINYINT(1) NOT NULL DEFAULT 0"),
                    ("otp_code", "VARCHAR(6) NULL"),
                    ("otp_expires_at", "DATETIME NULL"),
                    ("company_id", "INT NULL"),
                ]
                for col_name, col_sql in cols_to_add:
                    if col_name not in u_cols:
                        try:
                            from sqlalchemy import text
                            db.session.execute(text(f"ALTER TABLE users ADD COLUMN {col_name} {col_sql}"))
                            db.session.commit()
                            migration_result = (migration_result or "") + f" Added users.{col_name}."
                        except Exception as c_err:
                            db.session.rollback()

                try:
                    from sqlalchemy import text
                    db.session.execute(text("ALTER TABLE users MODIFY COLUMN role VARCHAR(30) NOT NULL DEFAULT 'employee'"))
                    db.session.commit()
                except Exception:
                    db.session.rollback()

            # Seed default RBAC permissions, roles, and SaaS packages
            try:
                from app.roles.seeder import seed_rbac_and_packages
                seed_rbac_and_packages(db.session)
            except Exception as rbac_err:
                flask_app.logger.warning("RBAC seeder warning: %s", rbac_err)

            # Seed default payroll components
            try:
                from app.payroll.seeder import seed_default_payroll_items
                seed_default_payroll_items(db.session)

                # Correct any erroneously seeded or legacy description for TRAVEL component
                from app.models import PayrollItem
                travel_item = PayrollItem.query.filter(
                    (PayrollItem.code == "TRAVEL_ALLOW") | (PayrollItem.code == "TRAVEL") | (PayrollItem.name.ilike("%travel%"))
                ).first()
                if travel_item and "administrative access" in (travel_item.description or "").lower():
                    travel_item.name = "Travel Allowance"
                    travel_item.description = "Reimbursement for official business travel and conveyance expenses"
                    db.session.commit()
            except Exception as pay_seed_err:
                flask_app.logger.warning("Payroll seeder warning: %s", pay_seed_err)

            # Ensure 2026 Karnataka holidays are seeded
            from app.holidays.seeder import seed_karnataka_holidays_2026
            inserted, existing = seed_karnataka_holidays_2026()
            if inserted > 0:
                migration_result = (migration_result or "") + f" Seeded {inserted} holidays."
        except Exception as e:
            flask_app.logger.error("Health check database probe failed: %s", e)
            db_status = f"unhealthy: {str(e)}"
            migration_result = f"Error: {str(e)}"

        return jsonify({
            "status": "ok" if db_status == "healthy" else "degraded",
            "database": db_status,
            "table_count": len(tables),
            "tables": tables,
            "tables_initialized": len(tables) >= 5,
            "migration": migration_result,
        }), (200 if db_status == "healthy" else 503)

    # Automatic 6:00 PM IST Session Logout Policy
    @flask_app.before_request
    def enforce_daily_6pm_logout():
        from flask import request, redirect, url_for, flash, session
        from flask_login import current_user, logout_user
        from app.time_utils import get_current_session_cycle_id

        # Skip static assets and public endpoints
        if request.endpoint in ("static", "health", "auth.login", "auth.logout", "auth.register", "auth.forgot_password", "auth.reset_password", "auth.verify_email"):
            return

        if current_user.is_authenticated:
            curr_cycle = get_current_session_cycle_id()
            user_cycle = session.get("login_cycle_id")

            # In testing environments, allow test sessions created without cycle
            if flask_app.config.get("TESTING") and not user_cycle:
                session["login_cycle_id"] = curr_cycle
                return

            # If user logged in during a previous cycle (i.e. before 6:00 PM IST), invalidate session
            if not user_cycle or user_cycle != curr_cycle:
                session.pop("login_cycle_id", None)
                session.pop("is_locked", None)
                logout_user()
                flash("Your session has expired due to the automatic logout policy. Please log in again.", "warning")
                return redirect(url_for("auth.login", next=request.path if request.method == "GET" else None))

    # Error handlers
    @flask_app.errorhandler(403)
    def forbidden(e):
        from flask import render_template
        return render_template("errors/403.html"), 403

    @flask_app.errorhandler(404)
    def not_found(e):
        from flask import render_template
        return render_template("errors/404.html"), 404

    @flask_app.errorhandler(500)
    def server_error(e):
        flask_app.logger.error("Internal Server Error (500) caught: %s", getattr(e, "description", e), exc_info=True)
        from flask import render_template
        return render_template("errors/500.html"), 500

    # Security headers
    @flask_app.after_request
    def set_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    # Template globals and filters
    from app.time_utils import (
        format_local_time, format_local_date, to_local,
        format_hours_mins, format_mins, get_ms_until_next_6pm_ist
    )

    flask_app.jinja_env.filters["local_time"] = format_local_time
    flask_app.jinja_env.filters["local_date"] = format_local_date
    flask_app.jinja_env.filters["hours_mins"] = format_hours_mins
    flask_app.jinja_env.filters["mins"] = format_mins
    from app.utils.custom_dropdown import get_dropdown_options, OTHER_SENTINEL
    flask_app.jinja_env.globals["get_dropdown_options"] = get_dropdown_options
    flask_app.jinja_env.globals["OTHER_SENTINEL"] = OTHER_SENTINEL

    @flask_app.context_processor
    def inject_globals():
        from flask_login import current_user
        unread_count = 0
        try:
            if current_user and current_user.is_authenticated:
                from app.models import Notification
                unread_count = Notification.query.filter_by(
                    user_id=current_user.id, is_read=False
                ).count()
        except Exception:
            unread_count = 0
        return {
            "app_name": flask_app.config.get("APP_NAME", "HRMS360"),
            "current_user": current_user,
            "unread_notifications_count": unread_count,
            "format_local_time": format_local_time,
            "format_local_date": format_local_date,
            "format_hours_mins": format_hours_mins,
            "format_mins": format_mins,
            "ms_until_6pm_ist": get_ms_until_next_6pm_ist(),
        }

    return flask_app
