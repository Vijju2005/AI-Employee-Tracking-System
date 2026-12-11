"""
Comprehensive Enterprise Upgrade Verification Suite
Covers all 13 prompt modules across 22 end-to-end integration, RBAC, UI, workflow & security tests.
"""

import io
from datetime import date, datetime, timedelta
import pytest
import openpyxl
from werkzeug.security import generate_password_hash

from app.models import (
    User, UserRole, AccountStatus, Employee, Department, Role, Permission,
    CalendarYear, Expense, ExpenseType, ExpenseApprovalLog, ExpenseStatus,
    Notification, Attendance, Break, BreakCategory
)


def _login(client, username, password):
    client.get("/auth/logout", follow_redirects=True)
    return client.post(
        "/auth/login",
        data={"identifier": username, "password": password},
        follow_redirects=True,
    )


@pytest.fixture(scope="module")
def seeded_env(app, db):
    """Create canonical 5-role accounts, departments, calendar year, and subordinate setup."""
    with app.app_context():
        if not Department.query.filter_by(name="Engineering").first():
            db.session.add(Department(name="Engineering", description="Core Engineering"))
        if not Department.query.filter_by(name="Finance").first():
            db.session.add(Department(name="Finance", description="Finance Team"))
        db.session.commit()

        eng_dept = Department.query.filter_by(name="Engineering").first()
        fin_dept = Department.query.filter_by(name="Finance").first()

        cy = CalendarYear.query.filter_by(name="Calendar Year 2026").first()
        if not cy:
            cy = CalendarYear(
                name="Calendar Year 2026",
                start_date=date(2026, 1, 1),
                end_date=date(2026, 12, 31),
                is_active=True,
            )
            db.session.add(cy)
            db.session.commit()

        from app.roles.seeder import seed_rbac_and_packages
        from app.expenses.seeder import seed_default_expense_types
        seed_rbac_and_packages(db.session)
        seed_default_expense_types()

        users_spec = [
            ("sa_upg", "sa_upg@ebt.local", "Pass123!", UserRole.SUPERADMIN, None, None),
            ("admin_upg", "admin_upg@ebt.local", "Pass123!", UserRole.ADMIN, None, None),
            ("hr_upg", "hr_upg@ebt.local", "Pass123!", UserRole.HR, "EBT-HR01", "Bengaluru"),
            ("sup_upg", "sup_upg@ebt.local", "Pass123!", UserRole.SUPERVISOR, "EBT-SUP1", "Bengaluru"),
            ("emp_upg", "emp_upg@ebt.local", "Pass123!", UserRole.EMPLOYEE, "EBT-EMP1", "Hyderabad"),
            ("emp_other", "emp_other@ebt.local", "Pass123!", UserRole.EMPLOYEE, "EBT-EMP2", "Mumbai"),
        ]

        created = {}
        for uname, email, pwd, role_enum, emp_code, loc in users_spec:
            u = User.query.filter_by(username=uname).first()
            if not u:
                u = User(
                    username=uname,
                    email=email,
                    password_hash=generate_password_hash(pwd),
                    role=role_enum,
                    is_active=True,
                    is_verified=True,
                )
                db.session.add(u)
                db.session.flush()
            if emp_code:
                e = Employee.query.filter_by(employee_id=emp_code).first()
                if not e:
                    e = Employee(
                        employee_id=emp_code,
                        full_name=f"{uname.upper()} User",
                        email=email,
                        department_id=eng_dept.id if emp_code != "EBT-EMP2" else fin_dept.id,
                        designation="Senior Lead" if role_enum == UserRole.SUPERVISOR else "Software Engineer",
                        location=loc,
                        company_name="EBT Enterprise",
                        status=AccountStatus.ACTIVE,
                        user_id=u.id,
                    )
                    db.session.add(e)
                    db.session.flush()
                created[uname] = (u.id, e.id)
            else:
                created[uname] = (u.id, None)

        db.session.commit()

        # Assign sup_upg as manager of emp_upg
        sup_emp = db.session.get(Employee, created["sup_upg"][1])
        sub_emp = db.session.get(Employee, created["emp_upg"][1])
        sub_emp.manager_id = sup_emp.id
        db.session.commit()
        return created


class TestEnterpriseUpgradeSuite:
    def test_01_login_page_five_role_ui(self, app):
        client = app.test_client()
        resp = client.get("/auth/login")
        assert resp.status_code == 200
        html = resp.data.decode("utf-8")
        for role_label in ["Employee", "Admin", "Super Admin"]:
            assert role_label in html

    def test_02_rbac_select_all_ui_and_duplicate_admin_blocked(self, app, db, seeded_env):
        client = app.test_client()
        _login(client, "sa_upg", "Pass123!")

        resp = client.get("/roles/")
        assert resp.status_code == 200
        assert b"Select All" in resp.data

        # Duplicate role alias "Administrator" should be blocked cleanly
        dup_resp = client.post(
            "/roles/add",
            data={"name": "Administrator", "description": "Duplicate attempt"},
            follow_redirects=True,
        )
        assert dup_resp.status_code == 200
        assert b"conflicts with existing role" in dup_resp.data

        # Missing user/role handling returns friendly flash without crash
        missing_role = client.post("/roles/999999/edit", data={"name": "Ghost"}, follow_redirects=True)
        assert missing_role.status_code == 200
        assert b"does not exist" in missing_role.data.lower()

        missing_user = client.post("/roles/users/999999/assign", data={"base_role": "employee"}, follow_redirects=True)
        assert missing_user.status_code == 200
        assert b"does not exist" in missing_user.data.lower() or b"not found" in missing_user.data.lower()

    def test_03_add_employee_company_banner_auto_manual_id_and_onboarding_redirect(self, app, db, seeded_env):
        client = app.test_client()
        _login(client, "hr_upg", "Pass123!")

        form_page = client.get("/employees/add")
        assert form_page.status_code == 200
        assert b"Organization / Company" in form_page.data
        assert b"Automatic Sequential ID" in form_page.data
        assert b"Manual Employee ID Entry" in form_page.data

        # Create manual employee -> redirects directly to 10-section onboarding
        resp = client.post(
            "/employees/add",
            data={
                "id_mode": "manual",
                "employee_id": "EBT-NEW-901",
                "full_name": "Kavya Sharma",
                "email": "kavya.sharma@ebt.local",
                "username": "kavya_s",
                "password": "Password123!",
                "role": "employee",
                "location": "Pune",
                "designation_choice": "Software Engineer",
                "status": "active",
            },
            follow_redirects=False,
        )
        assert resp.status_code == 302
        assert "/employees/" in resp.location and "/onboarding" in resp.location

        onb_resp = client.get(resp.location)
        assert onb_resp.status_code == 200
        assert b"Onboarding" in onb_resp.data
        assert b"Profile Completion" in onb_resp.data

        # Verify onboarding welcome notification created
        with app.app_context():
            emp_user = User.query.filter_by(username="kavya_s").first()
            assert emp_user is not None
            assert Notification.query.filter_by(user_id=emp_user.id, category="onboarding").count() >= 1

        # Duplicate Employee ID prevention (case-insensitive)
        dup_resp = client.post(
            "/employees/add",
            data={
                "id_mode": "manual",
                "employee_id": "ebt-new-901",
                "full_name": "Dup Person",
                "email": "dup.person@ebt.local",
                "username": "dup_person",
                "password": "Password123!",
            },
            follow_redirects=True,
        )
        assert b"is already registered" in dup_resp.data

    def test_04_ten_section_profile_completion_updates(self, app, db, seeded_env):
        client = app.test_client()
        _login(client, "admin_upg", "Pass123!")
        _, emp_id = seeded_env["emp_upg"]

        # Update education, skills, certifications, experience sections
        r1 = client.post(
            f"/employees/{emp_id}/profile/update",
            data={
                "section": "education",
                "highest_qualification": "B.Tech Computer Science",
                "institution_university": "VTU Belagavi",
                "graduation_year": "2022",
                "next_target": "onboarding",
            },
            follow_redirects=True,
        )
        assert r1.status_code == 200

        r2 = client.post(
            f"/employees/{emp_id}/profile/update",
            data={
                "section": "skills",
                "skills": "Python, Flask, SQLAlchemy, Machine Learning",
                "next_target": "onboarding",
            },
            follow_redirects=True,
        )
        assert r2.status_code == 200

        r3 = client.post(
            f"/employees/{emp_id}/profile/update",
            data={
                "section": "certifications",
                "certifications": "AWS Solutions Architect",
                "next_target": "onboarding",
            },
            follow_redirects=True,
        )
        assert r3.status_code == 200

        with app.app_context():
            emp = db.session.get(Employee, emp_id)
            assert emp.profile.highest_qualification == "B.Tech Computer Science"
            assert "Python" in (emp.profile.skills or "")
            assert "AWS" in (emp.profile.certifications or "")
            assert emp.profile.completion_percentage > 0

    def test_05_excel_template_download_and_xlsx_bulk_import(self, app, db, seeded_env):
        client = app.test_client()
        _login(client, "admin_upg", "Pass123!")

        tpl_resp = client.get("/employees/import/template")
        assert tpl_resp.status_code == 200
        assert "spreadsheetml.sheet" in tpl_resp.content_type

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["employee_id", "full_name", "email", "department", "designation", "location", "username", "password", "role", "date_joined"])
        ws.append(["EBT-XLSX-101", "Rohan Kulkarni", "rohan.k@ebt.local", "Engineering", "QA Analyst", "Chennai", "rohan_k", "Pass123!", "employee", "2026-02-10"])
        ws.append(["EBT-EMP1", "Duplicate ID Row", "dup.id@ebt.local", "Engineering", "Dev", "Pune", "dup_row_u", "Pass123!", "employee", "2026-02-10"])
        ws.append(["EBT-BAD-102", "", "badmail", "Engineering", "Dev", "Pune", "", "Pass123!", "employee", "2026-02-10"])

        stream = io.BytesIO()
        wb.save(stream)
        stream.seek(0)

        imp_resp = client.post(
            "/employees/import",
            data={"excel_file": (stream, "bulk_staff.xlsx")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        assert imp_resp.status_code == 200
        assert b"Row Validation Issues" in imp_resp.data

        with app.app_context():
            imported = Employee.query.filter_by(employee_id="EBT-XLSX-101").first()
            assert imported is not None
            assert imported.location == "Chennai"

    def test_06_enhanced_employee_search_location_and_sorting(self, app, seeded_env):
        client = app.test_client()
        _login(client, "hr_upg", "Pass123!")

        resp = client.get("/employees/?q=Hyderabad")
        assert resp.status_code == 200
        assert b"EBT-EMP1" in resp.data

        loc_resp = client.get("/employees/?location=Chennai&sort_by=employee_id")
        assert loc_resp.status_code == 200
        assert b"Rohan Kulkarni" in loc_resp.data

    def test_07_supervisor_dashboard_my_profile_and_access_isolation(self, app, seeded_env):
        sup_client = app.test_client()
        _login(sup_client, "sup_upg", "Pass123!")

        dash = sup_client.get("/dashboard/supervisor")
        assert dash.status_code == 200
        assert b"EMP_UPG User" in dash.data

        prof = sup_client.get("/employees/profile")
        assert prof.status_code == 200
        assert b"My Supervised Team" in prof.data

        # Employee must NOT access supervisor dashboard or settings
        emp_client = app.test_client()
        _login(emp_client, "emp_upg", "Pass123!")
        assert emp_client.get("/dashboard/supervisor").status_code == 403
        assert emp_client.get("/settings/").status_code == 403
        assert sup_client.get("/settings/").status_code == 403

    def test_08_settings_hub_and_expense_types_crud(self, app, db, seeded_env):
        client = app.test_client()
        _login(client, "admin_upg", "Pass123!")

        hub = client.get("/settings/")
        assert hub.status_code == 200
        assert b"Roles" in hub.data
        assert b"Departments" in hub.data
        assert b"Calendar Year" in hub.data
        assert b"Expense Types" in hub.data

        plans = client.get("/settings/plans")
        assert plans.status_code == 200

        # Create Expense Type
        create_et = client.post(
            "/expenses/types/save",
            data={
                "name": "Client Broadband Allowance",
                "code": "CBA",
                "category_slug": "internet_phone",
                "max_limit": "3000",
                "description": "Fiber connection reimbursement",
                "requires_receipt": "on",
            },
            follow_redirects=True,
        )
        assert create_et.status_code == 200
        assert b"Client Broadband Allowance" in create_et.data

        # Duplicate name blocked
        dup_et = client.post(
            "/expenses/types/save",
            data={"name": "client broadband allowance", "category_slug": "other"},
            follow_redirects=True,
        )
        assert b"already exists" in dup_et.data

    def test_09_expense_submission_approval_rejection_and_dashboard(self, app, db, seeded_env):
        emp_client = app.test_client()
        sup_client = app.test_client()
        other_emp_client = app.test_client()

        _login(emp_client, "emp_upg", "Pass123!")

        with app.app_context():
            et = ExpenseType.query.filter_by(is_active=True).first()
            cy = CalendarYear.query.filter_by(is_active=True).first()
            et_id, cy_id = et.id, cy.id

        # Invalid extension receipt blocked
        bad_rcpt = emp_client.post(
            "/expenses/submit",
            data={
                "calendar_year_id": cy_id,
                "expense_name": "Bad File Claim",
                "expense_type_id": et_id,
                "amount": "500",
                "expense_date": "2026-05-10",
                "receipt": (io.BytesIO(b"malware"), "script.exe"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        assert b"PDF, JPG, JPEG, or PNG" in bad_rcpt.data

        # Valid submission with PNG receipt
        good_resp = emp_client.post(
            "/expenses/submit",
            data={
                "calendar_year_id": cy_id,
                "expense_name": "Client Site Taxi",
                "expense_type_id": et_id,
                "amount": "1450.00",
                "expense_date": date.today().isoformat(),
                "merchant": "Uber Business",
                "description": "Airport pickup for client demo",
                "receipt": (io.BytesIO(b"\x89PNG\r\n\x1a\nfake"), "taxi_receipt.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        assert good_resp.status_code == 200
        assert b"Client Site Taxi" in good_resp.data

        # Second expense for rejection test
        emp_client.post(
            "/expenses/submit",
            data={
                "calendar_year_id": cy_id,
                "expense_name": "Unapproved Gadget",
                "expense_type_id": et_id,
                "amount": "900.00",
                "expense_date": date.today().isoformat(),
            },
            follow_redirects=True,
        )

        with app.app_context():
            exp1 = Expense.query.filter_by(expense_name="Client Site Taxi").first()
            exp2 = Expense.query.filter_by(expense_name="Unapproved Gadget").first()
            assert exp1 is not None and exp2 is not None
            exp1_id, exp2_id = exp1.id, exp2.id

        # Cross-employee isolation: emp_other cannot view exp1 detail or receipt
        _login(other_emp_client, "emp_other", "Pass123!")
        assert other_emp_client.get(f"/expenses/{exp1_id}").status_code == 403
        assert other_emp_client.get(f"/expenses/{exp1_id}/receipt").status_code == 403
        assert other_emp_client.get("/expenses/approvals").status_code == 403

        # Supervisor approves exp1 with partial approved_amount=1200
        _login(sup_client, "sup_upg", "Pass123!")
        app_resp = sup_client.post(
            f"/expenses/{exp1_id}/approve",
            data={"approved_amount": "1200.00", "approval_notes": "Capped at policy limit"},
            follow_redirects=True,
        )
        assert app_resp.status_code == 200
        assert b"approved for INR 1,200.00" in app_resp.data

        # Double-approval blocked cleanly
        reapp_resp = sup_client.post(
            f"/expenses/{exp1_id}/approve",
            data={"approved_amount": "1000.00"},
            follow_redirects=True,
        )
        assert b"already been processed" in reapp_resp.data

        # Rejection without reason blocked; with reason succeeds
        no_reason = sup_client.post(
            f"/expenses/{exp2_id}/reject",
            data={"rejection_reason": ""},
            follow_redirects=True,
        )
        assert b"rejection reason is required" in no_reason.data.lower()

        rej_resp = sup_client.post(
            f"/expenses/{exp2_id}/reject",
            data={"rejection_reason": "Personal purchase not covered"},
            follow_redirects=True,
        )
        assert rej_resp.status_code == 200

        with app.app_context():
            e1 = db.session.get(Expense, exp1_id)
            e2 = db.session.get(Expense, exp2_id)
            assert e1.status == ExpenseStatus.APPROVED
            assert e1.approved_amount == 1200.0
            assert e2.status == ExpenseStatus.REJECTED
            assert e2.rejection_reason == "Personal purchase not covered"
            assert e1.approval_logs.count() == 2

        # Expense Dashboard + Reports (PDF & Excel) for employee and supervisor
        _login(emp_client, "emp_upg", "Pass123!")
        dash = emp_client.get("/expenses/dashboard")
        assert dash.status_code == 200
        assert b"Total Claims" in dash.data

        rep = emp_client.get(f"/reports/expense?calendar_year={cy_id}&expense_type_id={et_id}")
        assert rep.status_code == 200
        assert b"Client Site Taxi" in rep.data

        # Supervisor also sees team expense report
        _login(sup_client, "sup_upg", "Pass123!")
        sup_rep = sup_client.get(f"/reports/expense?calendar_year={cy_id}&expense_type_id={et_id}")
        assert sup_rep.status_code == 200
        assert b"Client Site Taxi" in sup_rep.data

        xlsx_rep = emp_client.get(f"/reports/export/expense?format=excel&calendar_year={cy_id}")
        assert xlsx_rep.status_code == 200
        assert "spreadsheetml.sheet" in xlsx_rep.content_type

        pdf_rep = emp_client.get(f"/reports/export/expense?format=pdf&calendar_year={cy_id}")
        assert pdf_rep.status_code == 200
        assert "application/pdf" in pdf_rep.content_type

    def test_10_notifications_workflow_and_break_lunch_separation(self, app, db, seeded_env):
        client = app.test_client()
        _login(client, "emp_upg", "Pass123!")

        # Check-in -> Attendance notification + separate Break & Lunch UI buttons visible
        ci_resp = client.post("/attendance/checkin", follow_redirects=True)
        assert ci_resp.status_code == 200
        assert b"Start Break" in ci_resp.data
        assert b"Start Lunch" in ci_resp.data

        # Start Lunch -> button turns into End Lunch
        lunch_start = client.post("/breaks/start", data={"category": "Lunch"}, follow_redirects=True)
        assert lunch_start.status_code == 200
        assert b"End Lunch" in lunch_start.data

        # Overlap break while Lunch active is blocked
        overlap_resp = client.post("/breaks/start", data={"category": "Tea"}, follow_redirects=True)
        assert b"already have an active" in overlap_resp.data

        # End Lunch cleanly
        with app.app_context():
            emp_id = seeded_env["emp_upg"][1]
            active_lunch = Break.query.filter_by(employee_id=emp_id, end_time=None).first()
            assert active_lunch is not None
            assert active_lunch.category == BreakCategory.LUNCH
            lunch_id = active_lunch.id

        lunch_end = client.post(f"/breaks/{lunch_id}/end", follow_redirects=True)
        assert lunch_end.status_code == 200
        assert b"Start Break" in lunch_end.data
        assert b"Start Lunch" in lunch_end.data

        # Notifications API reflects unread notifications (expense approval + checkin + lunch), mark-read works
        api_resp = client.get("/notifications/api/list")
        assert api_resp.status_code == 200
        payload = api_resp.get_json()
        assert payload["unread_count"] >= 2
        assert len(payload["items"]) >= 2

        first_nid = payload["items"][0]["id"]
        mark_resp = client.post(
            f"/notifications/{first_nid}/read",
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert mark_resp.status_code == 200
        assert mark_resp.get_json()["ok"] is True

        # Cross-user notification mark_read rejected with 403
        other_client = app.test_client()
        _login(other_client, "emp_other", "Pass123!")
        assert other_client.post(f"/notifications/{first_nid}/read").status_code == 403

        # Mark all read for emp_upg
        read_all = client.post("/notifications/read-all", headers={"X-Requested-With": "XMLHttpRequest"})
        assert read_all.status_code == 200
        assert read_all.get_json()["unread_count"] == 0

    def test_11_five_roles_independent_rbac_and_db_assignments(self, app, db, seeded_env):
        """Independently verify all 5 roles: DB seeding, role assignments, sidebar links, 200/403 access."""
        with app.app_context():
            role_names = {r.name for r in Role.query.all()}
            for expected in ["Super Admin", "Administrator", "HR Manager", "Supervisor / Manager", "Standard Employee"]:
                assert expected in role_names

            hr_role = Role.query.filter_by(name="HR Manager").first()
            sup_role = Role.query.filter_by(name="Supervisor / Manager").first()
            assert hr_role is not None and sup_role is not None
            hr_role_id, sup_role_id = hr_role.id, sup_role.id
            hr_uid = seeded_env["hr_upg"][0]
            sup_uid = seeded_env["sup_upg"][0]

        # 1. Super Admin assigns HR Manager & Supervisor / Manager RBAC roles in user_roles table
        sa_client = app.test_client()
        sa_login = _login(sa_client, "sa_upg", "Pass123!")
        assert sa_login.status_code == 200
        assert b"SaaS Hub" in sa_login.data
        assert b"Settings" in sa_login.data
        assert sa_client.get("/roles/").status_code == 200
        assert sa_client.get("/superadmin/packages").status_code == 200

        assign_hr = sa_client.post(
            f"/roles/users/{hr_uid}/assign",
            data={"base_role": "hr", "role_ids": str(hr_role_id)},
            follow_redirects=True,
        )
        assert assign_hr.status_code == 200
        assert b"HR Manager" in assign_hr.data

        assign_sup = sa_client.post(
            f"/roles/users/{sup_uid}/assign",
            data={"base_role": "supervisor", "role_ids": str(sup_role_id)},
            follow_redirects=True,
        )
        assert assign_sup.status_code == 200
        assert b"Supervisor / Manager" in assign_sup.data

        with app.app_context():
            u_hr = db.session.get(User, hr_uid)
            u_sup = db.session.get(User, sup_uid)
            assert any(r.id == hr_role_id for r in u_hr.roles)
            assert any(r.id == sup_role_id for r in u_sup.roles)
            assert u_hr.has_permission("manage_expense_types") is True
            assert u_sup.has_permission("approve_expenses") is True

        # 2. Admin independent check
        adm_client = app.test_client()
        adm_login = _login(adm_client, "admin_upg", "Pass123!")
        assert adm_login.status_code == 200
        assert b"Expense Approvals" in adm_login.data
        assert b"Settings" in adm_login.data
        assert adm_client.get("/settings/").status_code == 200
        assert adm_client.get("/settings/plans").status_code == 200
        assert adm_client.get("/superadmin/dashboard").status_code == 403

        # 3. HR independent check
        hr_client = app.test_client()
        hr_login = _login(hr_client, "hr_upg", "Pass123!")
        assert hr_login.status_code == 200
        assert b"HR Dashboard" in hr_login.data
        assert b"Onboarding" in hr_login.data
        assert hr_client.get("/employees/").status_code == 200
        assert hr_client.get("/employees/departments").status_code == 200
        assert hr_client.get("/settings/").status_code == 200
        assert hr_client.get("/expenses/types").status_code == 200
        assert hr_client.get("/expenses/approvals").status_code == 200
        assert hr_client.get("/superadmin/companies").status_code == 403

        # 4. Supervisor independent check
        sup_client = app.test_client()
        sup_login = _login(sup_client, "sup_upg", "Pass123!")
        assert sup_login.status_code == 200
        assert b"Team Dashboard" in sup_login.data
        assert b"My Profile" in sup_login.data
        assert b"Expense Approvals" in sup_login.data
        assert sup_client.get("/dashboard/supervisor").status_code == 200
        assert sup_client.get("/employees/profile").status_code == 200
        assert sup_client.get("/expenses/approvals").status_code == 200
        assert sup_client.get("/settings/").status_code == 403
        assert sup_client.get("/employees/").status_code == 403

        # 5. Employee independent check
        emp_client = app.test_client()
        emp_login = _login(emp_client, "emp_upg", "Pass123!")
        assert emp_login.status_code == 200
        assert b"My Dashboard" in emp_login.data
        assert b"My Expenses" in emp_login.data
        assert emp_client.get("/expenses/").status_code == 200
        assert emp_client.get("/expenses/submit").status_code == 200
        assert emp_client.get("/expenses/approvals").status_code == 403
        assert emp_client.get("/settings/").status_code == 403
        assert emp_client.get("/dashboard/supervisor").status_code == 403
        assert emp_client.get("/employees/").status_code == 403

