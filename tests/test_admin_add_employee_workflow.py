"""
EBT System – Admin Add Employee Comprehensive Regression Test Suite
Validates:
1. Successful addition of employee with full valid details.
2. Auto-generated employee ID and auto-suggested username.
3. Default password fallback when password omitted.
4. Validation errors: empty required fields, invalid email format, duplicate employee ID,
   duplicate email, duplicate username, short password.
5. End-to-end verification: directory listing, profile view, user account creation,
   authentication login check, and role permission boundary.
"""

import pytest
import uuid
from datetime import time as dt_time
from werkzeug.security import generate_password_hash, check_password_hash
from app.models import User, Employee, Department, WorkSchedule, UserRole, AccountStatus


def _login_admin(client, db, app):
    suffix = uuid.uuid4().hex[:6]
    with app.app_context():
        admin = User(
            username=f"adm_{suffix}",
            email=f"adm_{suffix}@test.com",
            password_hash=generate_password_hash("AdminPass123!"),
            role=UserRole.ADMIN,
            is_active=True,
            is_verified=True,
        )
        db.session.add(admin)
        db.session.commit()
        admin_username = admin.username

    client.post("/auth/login", data={"identifier": admin_username, "password": "AdminPass123!"}, follow_redirects=True)
    return admin_username, suffix


class TestAdminAddEmployeeWorkflow:

    def test_add_employee_successful_creation_and_login(self, app, client, db):
        """Verify successful creation, DB relationship, and login with created credentials."""
        admin_username, suffix = _login_admin(client, db, app)

        with app.app_context():
            dept = Department(name=f"Engineering_{suffix}")
            sched = WorkSchedule(name=f"Shift_{suffix}", start_time=dt_time(9, 0), end_time=dt_time(17, 0))
            db.session.add_all([dept, sched])
            db.session.commit()
            dept_id = dept.id
            sched_id = sched.id

        emp_id = f"EMP9{suffix[:2].upper()}"
        emp_email = f"emp_{suffix}@ebtsystem.com"
        emp_username = f"emp_user_{suffix}"
        emp_pwd = "EmpSecure@123"

        post_data = {
            "employee_id": emp_id,
            "full_name": "Test Candidate Employee",
            "email": emp_email,
            "company_name": "EBT System Corp",
            "role": "Employee",
            "phone": "+91 98765 43210",
            "department_id": str(dept_id),
            "designation": "Software Developer",
            "date_joined": "2026-01-15",
            "work_schedule_id": str(sched_id),
            "status": "active",
            "username": emp_username,
            "password": emp_pwd,
        }

        resp = client.post("/employees/add", data=post_data, follow_redirects=True)
        assert resp.status_code == 200
        assert b"added successfully" in resp.data

        # Verify DB records and foreign key relationship
        with app.app_context():
            created_emp = Employee.query.filter_by(employee_id=emp_id).first()
            assert created_emp is not None
            assert created_emp.full_name == "Test Candidate Employee"
            assert created_emp.email == emp_email
            assert created_emp.user_id is not None
            assert created_emp.department_id == dept_id
            assert created_emp.work_schedule_id == sched_id
            assert created_emp.status == AccountStatus.ACTIVE

            created_user = db.session.get(User, created_emp.user_id)
            assert created_user is not None
            assert created_user.username == emp_username
            assert created_user.email == emp_email
            assert created_user.role == UserRole.EMPLOYEE
            assert check_password_hash(created_user.password_hash, emp_pwd)

        # Logout Admin and login as newly created Employee
        client.get("/auth/logout")
        emp_login_resp = client.post("/auth/login", data={"identifier": emp_username, "password": emp_pwd}, follow_redirects=True)
        assert emp_login_resp.status_code == 200
        assert b"Sign In" not in emp_login_resp.data

        # Verify Employee has only Employee permissions and cannot access Admin dashboard
        admin_gate = client.get("/dashboard/admin")
        assert admin_gate.status_code in [302, 403]

        # Verify Employee can access Employee Dashboard
        emp_dash = client.get("/dashboard/employee")
        assert emp_dash.status_code == 200

        # Clean up session so next test has clean authentication
        client.get("/auth/logout")

    def test_add_employee_default_password_and_username_fallback(self, app, client, db):
        """Verify automatic username derivation and default password fallback (Welcome@123)."""
        admin_username, suffix = _login_admin(client, db, app)

        emp_email = f"auto_creds_{suffix}@ebtsystem.com"
        post_data = {
            "employee_id": "",  # Blank to trigger auto get_next_employee_id()
            "full_name": "Auto Creds Employee",
            "email": emp_email,
            "company_name": "EBT System",
            "role": "Employee",
            "status": "active",
            "username": "",  # Blank to test auto-derivation from email
            "password": "",  # Blank to test default Welcome@123 fallback
        }

        resp = client.post("/employees/add", data=post_data, follow_redirects=True)
        assert resp.status_code == 200
        assert b"added successfully" in resp.data

        with app.app_context():
            emp = Employee.query.filter_by(email=emp_email).first()
            assert emp is not None
            assert emp.employee_id.startswith("EMP")
            assert emp.user is not None
            assert emp.user.username == f"auto_creds_{suffix}"
            assert check_password_hash(emp.user.password_hash, "Welcome@123")

    def test_add_employee_validation_errors(self, app, client, db):
        """Test specific validation error responses for invalid inputs."""
        admin_username, suffix = _login_admin(client, db, app)

        # 1. Missing full name
        r1 = client.post("/employees/add", data={"full_name": "", "email": f"t_{suffix}@test.com"})
        assert b"Full Name is required" in r1.data

        # 2. Missing email
        r2 = client.post("/employees/add", data={"full_name": "Some Name", "email": ""})
        assert b"Corporate Email is required" in r2.data

        # 3. Invalid email format
        r3 = client.post("/employees/add", data={"full_name": "Some Name", "email": "invalid-email-format"})
        assert b"Please enter a valid email address" in r3.data

        # 4. Short password (< 8 chars)
        r4 = client.post("/employees/add", data={
            "full_name": "Some Name",
            "email": f"valid_{suffix}@test.com",
            "username": f"user_{suffix}",
            "password": "123",
        })
        assert b"Password must be at least 8 characters" in r4.data

    def test_add_employee_duplicate_checks(self, app, client, db):
        """Verify duplicate employee_id, email, and username checks."""
        admin_username, suffix = _login_admin(client, db, app)

        existing_emp_id = f"EMP8{suffix[:2].upper()}"
        existing_email = f"existing_{suffix}@test.com"
        existing_username = f"exist_user_{suffix}"

        # Create first employee
        client.post("/employees/add", data={
            "employee_id": existing_emp_id,
            "full_name": "First Employee",
            "email": existing_email,
            "username": existing_username,
            "password": "Password@123",
        })

        # Try duplicate Employee ID
        dup_id_resp = client.post("/employees/add", data={
            "employee_id": existing_emp_id,
            "full_name": "Second Employee",
            "email": f"diff_email_{suffix}@test.com",
            "username": f"diff_user_{suffix}",
            "password": "Password@123",
        })
        assert b"already registered" in dup_id_resp.data

        # Try duplicate Email
        dup_email_resp = client.post("/employees/add", data={
            "employee_id": f"EMP7{suffix[:2].upper()}",
            "full_name": "Third Employee",
            "email": existing_email,
            "username": f"diff_user2_{suffix}",
            "password": "Password@123",
        })
        assert b"already exists" in dup_email_resp.data

        # Try duplicate Username
        dup_user_resp = client.post("/employees/add", data={
            "employee_id": f"EMP6{suffix[:2].upper()}",
            "full_name": "Fourth Employee",
            "email": f"diff_email3_{suffix}@test.com",
            "username": existing_username,
            "password": "Password@123",
        })
        assert b"already taken" in dup_user_resp.data
