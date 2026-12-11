"""
Tests for Global Dropdown "Other" Option with Custom Entry across HRMS360 modules.
"""

from datetime import date, time
from app.models import (
    Department, WorkSchedule, Employee, User, UserRole,
    ExpenseType, EmployeeSalary, OfferLetter
)
from app.utils.custom_dropdown import resolve_custom_text, resolve_or_create_lookup
from werkzeug.security import generate_password_hash


class TestCustomDropdownHelpers:
    def test_resolve_custom_text_existing_and_other(self):
        assert resolve_custom_text({"employment_type": "Full-Time"}, "employment_type", "custom_employment_type") == "Full-Time"
        assert resolve_custom_text(
            {"employment_type": "__other__", "custom_employment_type": "  Consultant  "},
            "employment_type",
            "custom_employment_type",
        ) == "Consultant"

    def test_resolve_custom_text_empty_other_raises(self):
        import pytest
        with pytest.raises(ValueError, match="custom value"):
            resolve_custom_text(
                {"employment_type": "__other__", "custom_employment_type": "   "},
                "employment_type",
                "custom_employment_type",
            )

    def test_resolve_or_create_lookup_prevents_duplicates_case_insensitive(self, app, db):
        with app.app_context():
            d1_id = resolve_or_create_lookup(
                {"department_id": "__other__", "custom_department": "  Research and Development  "},
                "department_id",
                "custom_department",
                Department,
            )
            db.session.commit()
            assert d1_id is not None

            # Case-insensitive duplicate should reuse the same ID
            d2_id = resolve_or_create_lookup(
                {"department_id": "__other__", "custom_department": "research and development"},
                "department_id",
                "custom_department",
                Department,
            )
            assert d2_id == d1_id


class TestCustomDropdownRoutes:
    def _login_admin(self, client, app, db):
        with app.app_context():
            admin = User.query.filter_by(role=UserRole.ADMIN).first()
            if not admin:
                admin = User(
                    username="admin_other_test",
                    email="admin_other_test@hrms360.com",
                    password_hash=generate_password_hash("Admin@123"),
                    role=UserRole.ADMIN,
                    is_active=True,
                    is_verified=True,
                )
                db.session.add(admin)
                db.session.commit()
            admin_id = admin.id

        with client.session_transaction() as sess:
            sess["_user_id"] = str(admin_id)
            sess["_fresh"] = True
            from app.time_utils import get_current_session_cycle_id
            sess["login_cycle_id"] = get_current_session_cycle_id()

    def test_employee_add_with_other_department_designation_schedule(self, app, db):
        client = app.test_client()
        self._login_admin(client, app, db)

        # 1. Empty custom department should fail validation
        resp = client.post("/employees/add", data={
            "employee_id": "EMP_OTH_01",
            "full_name": "Other Tester",
            "email": "other.tester01@hrms360.com",
            "username": "other_tester_01",
            "password": "Password@123",
            "department_id": "__other__",
            "custom_department": "   ",
        }, follow_redirects=True)
        assert resp.status_code == 200

    def test_superadmin_dropdown_options_helper(self, app):
        from app.utils.custom_dropdown import get_dropdown_options
        assert "Engineering" in get_dropdown_options("department")
        assert "Data Engineer" in get_dropdown_options("designation")
        assert "Full-Time" in get_dropdown_options("employment_type")
        assert "India" in get_dropdown_options("country")
        assert "Information Technology" in get_dropdown_options("industry")

    def test_offer_letter_dropdown_and_other_fields(self, app, db):
        client = app.test_client()
        self._login_admin(client, app, db)

        with app.app_context():
            emp = Employee.query.first()
            emp_id = emp.id

        resp = client.post("/offer-letters/create", data={
            "employee_id": str(emp_id),
            "title": "Offer of Employment",
            "position": "__other__",
            "custom_position": "Principal AI Architect",
            "department_name": "__other__",
            "custom_department_name": "AI Research",
            "work_location": "__other__",
            "custom_work_location": "Remote - Global",
            "work_schedule": "__other__",
            "custom_work_schedule": "Flexible 4-Day Week",
            "employment_type": "Full-Time",
            "payment_frequency": "Monthly",
            "offer_date": date.today().isoformat(),
        }, follow_redirects=True)
        assert resp.status_code == 200
        assert b"Principal AI Architect" in resp.data
        assert b"AI Research" in resp.data

    def test_superadmin_company_other_industry_and_country(self, app, db):
        client = app.test_client()
        with app.app_context():
            sa_user = User.query.filter_by(role=UserRole.SUPERADMIN).first()
            if not sa_user:
                sa_user = User(
                    username="sa_dropdown_test",
                    email="sa_dropdown@hrms360.com",
                    password_hash=generate_password_hash("Pass@123"),
                    role=UserRole.SUPERADMIN,
                    is_active=True,
                    is_verified=True,
                )
                db.session.add(sa_user)
                db.session.commit()
            sa_id = sa_user.id

        with client.session_transaction() as sess:
            sess["_user_id"] = str(sa_id)
            sess["_fresh"] = True

        resp = client.post("/superadmin/companies/create", data={
            "name": "Dropdown Test Corp",
            "code": "DRPTST01",
            "email": "corp@dropdowntest.com",
            "industry": "__other__",
            "custom_industry": "Quantum Computing",
            "country": "__other__",
            "custom_country": "Japan",
        }, follow_redirects=True)
        assert resp.status_code == 200
        with app.app_context():
            from app.models import Company
            comp = Company.query.filter_by(code="DRPTST01").first()
            assert comp is not None
            assert comp.industry == "Quantum Computing"
            assert comp.country == "Japan"
        assert b"Please enter a custom value" in resp.data

        # 2. Valid custom department, designation, and work schedule
        resp = client.post("/employees/add", data={
            "employee_id": "EMP_OTH_02",
            "full_name": "Other Tester Two",
            "email": "other.tester02@hrms360.com",
            "username": "other_tester_02",
            "password": "Password@123",
            "department_id": "__other__",
            "custom_department": "AI & Robotics",
            "designation": "__other__",
            "custom_designation": "Principal AI Architect",
            "work_schedule_id": "__other__",
            "custom_work_schedule": "Flexible 11-7",
        }, follow_redirects=True)
        assert resp.status_code == 200

    def test_superadmin_dropdown_options_helper(self, app):
        from app.utils.custom_dropdown import get_dropdown_options
        assert "Engineering" in get_dropdown_options("department")
        assert "Data Engineer" in get_dropdown_options("designation")
        assert "Full-Time" in get_dropdown_options("employment_type")
        assert "India" in get_dropdown_options("country")
        assert "Information Technology" in get_dropdown_options("industry")

    def test_offer_letter_dropdown_and_other_fields(self, app, db):
        client = app.test_client()
        self._login_admin(client, app, db)

        with app.app_context():
            emp = Employee.query.first()
            emp_id = emp.id

        resp = client.post("/offer-letters/create", data={
            "employee_id": str(emp_id),
            "title": "Offer of Employment",
            "position": "__other__",
            "custom_position": "Principal AI Architect",
            "department_name": "__other__",
            "custom_department_name": "AI Research",
            "work_location": "__other__",
            "custom_work_location": "Remote - Global",
            "work_schedule": "__other__",
            "custom_work_schedule": "Flexible 4-Day Week",
            "employment_type": "Full-Time",
            "payment_frequency": "Monthly",
            "offer_date": date.today().isoformat(),
        }, follow_redirects=True)
        assert resp.status_code == 200
        assert b"Principal AI Architect" in resp.data
        assert b"AI Research" in resp.data

    def test_superadmin_company_other_industry_and_country(self, app, db):
        client = app.test_client()
        with app.app_context():
            sa_user = User.query.filter_by(role=UserRole.SUPERADMIN).first()
            if not sa_user:
                sa_user = User(
                    username="sa_dropdown_test",
                    email="sa_dropdown@hrms360.com",
                    password_hash=generate_password_hash("Pass@123"),
                    role=UserRole.SUPERADMIN,
                    is_active=True,
                    is_verified=True,
                )
                db.session.add(sa_user)
                db.session.commit()
            sa_id = sa_user.id

        with client.session_transaction() as sess:
            sess["_user_id"] = str(sa_id)
            sess["_fresh"] = True

        resp = client.post("/superadmin/companies/create", data={
            "name": "Dropdown Test Corp",
            "code": "DRPTST01",
            "email": "corp@dropdowntest.com",
            "industry": "__other__",
            "custom_industry": "Quantum Computing",
            "country": "__other__",
            "custom_country": "Japan",
        }, follow_redirects=True)
        assert resp.status_code == 200
        with app.app_context():
            from app.models import Company
            comp = Company.query.filter_by(code="DRPTST01").first()
            assert comp is not None
            assert comp.industry == "Quantum Computing"
            assert comp.country == "Japan"

        with app.app_context():
            emp = Employee.query.filter_by(employee_id="EMP_OTH_02").first()
            assert emp is not None
            assert emp.department is not None
            assert emp.department.name == "AI & Robotics"
            assert emp.designation == "Principal AI Architect"
            assert emp.work_schedule is not None
            assert emp.work_schedule.name == "Flexible 11-7"

            # 3. Edit page preserves custom designation
            edit_resp = client.get(f"/employees/{emp.id}/edit")
            assert edit_resp.status_code == 200
            assert b"Principal AI Architect" in edit_resp.data
            assert b"AI &amp; Robotics" in edit_resp.data or b"AI & Robotics" in edit_resp.data

    def test_offer_letter_other_employment_type_and_frequency(self, app, db):
        client = app.test_client()
        self._login_admin(client, app, db)

        with app.app_context():
            emp = Employee.query.first()
            if not emp:
                u = User(
                    username="ol_other_emp",
                    email="ol_other@hrms360.com",
                    password_hash=generate_password_hash("Pass@123"),
                    role=UserRole.EMPLOYEE,
                    is_active=True,
                    is_verified=True,
                )
                db.session.add(u)
                db.session.flush()
                emp = Employee(
                    employee_id="EMP_OL_OTH",
                    full_name="OL Other Emp",
                    email="ol_other@hrms360.com",
                    user_id=u.id,
                )
                db.session.add(emp)
                db.session.commit()
            emp_id = emp.id

        resp = client.post("/offer-letters/create", data={
            "employee_id": str(emp_id),
            "position_title": "Advisory Consultant",
            "employment_type": "__other__",
            "custom_employment_type": "Retainer Consultant",
            "payment_frequency": "__other__",
            "custom_payment_frequency": "Quarterly",
            "offer_date": date.today().isoformat(),
        }, follow_redirects=True)
        assert resp.status_code == 200

    def test_superadmin_dropdown_options_helper(self, app):
        from app.utils.custom_dropdown import get_dropdown_options
        assert "Engineering" in get_dropdown_options("department")
        assert "Data Engineer" in get_dropdown_options("designation")
        assert "Full-Time" in get_dropdown_options("employment_type")
        assert "India" in get_dropdown_options("country")
        assert "Information Technology" in get_dropdown_options("industry")

    def test_offer_letter_dropdown_and_other_fields(self, app, db):
        client = app.test_client()
        self._login_admin(client, app, db)

        with app.app_context():
            emp = Employee.query.first()
            emp_id = emp.id

        resp = client.post("/offer-letters/create", data={
            "employee_id": str(emp_id),
            "title": "Offer of Employment",
            "position": "__other__",
            "custom_position": "Principal AI Architect",
            "department_name": "__other__",
            "custom_department_name": "AI Research",
            "work_location": "__other__",
            "custom_work_location": "Remote - Global",
            "work_schedule": "__other__",
            "custom_work_schedule": "Flexible 4-Day Week",
            "employment_type": "Full-Time",
            "payment_frequency": "Monthly",
            "offer_date": date.today().isoformat(),
        }, follow_redirects=True)
        assert resp.status_code == 200
        assert b"Principal AI Architect" in resp.data
        assert b"AI Research" in resp.data

    def test_superadmin_company_other_industry_and_country(self, app, db):
        client = app.test_client()
        with app.app_context():
            sa_user = User.query.filter_by(role=UserRole.SUPERADMIN).first()
            if not sa_user:
                sa_user = User(
                    username="sa_dropdown_test",
                    email="sa_dropdown@hrms360.com",
                    password_hash=generate_password_hash("Pass@123"),
                    role=UserRole.SUPERADMIN,
                    is_active=True,
                    is_verified=True,
                )
                db.session.add(sa_user)
                db.session.commit()
            sa_id = sa_user.id

        with client.session_transaction() as sess:
            sess["_user_id"] = str(sa_id)
            sess["_fresh"] = True

        resp = client.post("/superadmin/companies/create", data={
            "name": "Dropdown Test Corp",
            "code": "DRPTST01",
            "email": "corp@dropdowntest.com",
            "industry": "__other__",
            "custom_industry": "Quantum Computing",
            "country": "__other__",
            "custom_country": "Japan",
        }, follow_redirects=True)
        assert resp.status_code == 200
        with app.app_context():
            from app.models import Company
            comp = Company.query.filter_by(code="DRPTST01").first()
            assert comp is not None
            assert comp.industry == "Quantum Computing"
            assert comp.country == "Japan"
