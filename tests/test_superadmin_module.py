"""
Tests for Complete Super Admin Module: Dashboard, User Management, Audit Logs,
Login History, System Settings, System Health, and RBAC restrictions.
"""

from werkzeug.security import generate_password_hash
from app.models import User, UserRole
from app.time_utils import get_current_session_cycle_id


class TestSuperAdminModule:
    def _create_and_login_sa(self, client, app, db):
        with app.app_context():
            sa = User.query.filter_by(username="sa_mod_test").first()
            if not sa:
                sa = User(
                    username="sa_mod_test",
                    email="sa_mod_test@hrms360.local",
                    password_hash=generate_password_hash("SuperAdmin@123"),
                    role=UserRole.SUPERADMIN,
                    is_active=True,
                    is_verified=True,
                )
                db.session.add(sa)
                db.session.commit()
        client.post("/auth/login", data={"identifier": "sa_mod_test", "password": "SuperAdmin@123"}, follow_redirects=False)

    def test_01_employee_forbidden_on_superadmin_routes(self, app, db):
        with app.app_context():
            emp = User.query.filter_by(username="emp_mod_test").first()
            if not emp:
                emp = User(
                    username="emp_mod_test",
                    email="emp_mod_test@hrms360.local",
                    password_hash=generate_password_hash("Emp@12345"),
                    role=UserRole.EMPLOYEE,
                    is_active=True,
                    is_verified=True,
                )
                db.session.add(emp)
                db.session.commit()

        emp_client = app.test_client()
        emp_client.post("/auth/login", data={"identifier": "emp_mod_test", "password": "Emp@12345"}, follow_redirects=False)

        for path in [
            "/superadmin/dashboard",
            "/superadmin/users",
            "/superadmin/audit-logs",
            "/superadmin/login-history",
            "/superadmin/settings",
            "/superadmin/system-health",
        ]:
            r = emp_client.get(path, follow_redirects=False)
            assert r.status_code == 403, f"Expected 403 for employee on {path}, got {r.status_code}"
        emp_client.get("/auth/logout", follow_redirects=False)

    def test_02_superadmin_routes_accessible(self, app, db):
        sa_client = app.test_client()
        self._create_and_login_sa(sa_client, app, db)

        for path in [
            "/superadmin/dashboard",
            "/superadmin/users",
            "/superadmin/audit-logs",
            "/superadmin/login-history",
            "/superadmin/settings",
            "/superadmin/system-health",
        ]:
            r = sa_client.get(path)
            assert r.status_code == 200, f"Expected 200 for {path}, got {r.status_code}"
        sa_client.get("/auth/logout", follow_redirects=False)

        # Employee must be forbidden (403) — covered in test_01_employee_forbidden_on_superadmin_routes

    def test_superadmin_create_and_protect_users(self, app, db):
        sa_client = app.test_client()
        self._create_and_login_sa(sa_client, app, db)

        # Cannot create another superadmin
        r_block = sa_client.post("/superadmin/users/create", data={
            "username": "rogue_sa",
            "email": "rogue@hrms360.local",
            "password": "Password@123",
            "role": "superadmin",
        }, follow_redirects=True)
        assert b"restricted" in r_block.data

        # Can create HR user
        r_hr = sa_client.post("/superadmin/users/create", data={
            "username": "hr_sa_test",
            "email": "hr_sa_test@hrms360.local",
            "password": "Password@123",
            "role": "hr",
        }, follow_redirects=True)
        assert r_hr.status_code == 200
        assert b"hr_sa_test" in r_hr.data
