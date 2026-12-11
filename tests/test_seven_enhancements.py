"""Tests for Photo Audit Logging and Important Notification Email Fallback."""

from types import SimpleNamespace
from app.models import AuditLog, Employee, Notification, User, UserRole
from app.utils.email_service import resolve_employee_email, send_important_notification
from werkzeug.security import generate_password_hash


def test_email_fallback_company_to_personal():
    emp_company = SimpleNamespace(email="emp@company.com", profile=SimpleNamespace(personal_email="emp@gmail.com"))
    addr, err = resolve_employee_email(emp_company)
    assert addr == "emp@company.com"
    assert err is None

    emp_personal = SimpleNamespace(email="", profile=SimpleNamespace(personal_email="personal@gmail.com"))
    addr2, err2 = resolve_employee_email(emp_personal)
    assert addr2 == "personal@gmail.com"
    assert err2 is None

    emp_none = SimpleNamespace(email="invalid-email", profile=None)
    addr3, err3 = resolve_employee_email(emp_none)
    assert addr3 is None
    assert "No valid" in err3


def test_important_notification_preserves_in_app_when_smtp_unconfigured(app, db):
    with app.app_context():
        u = User.query.filter_by(username="notif_fb_user").first()
        if not u:
            u = User(
                username="notif_fb_user",
                email="notif_fb@hrms360.com",
                password_hash=generate_password_hash("Pass@123"),
                role=UserRole.EMPLOYEE,
                is_active=True,
                is_verified=True,
            )
            db.session.add(u)
            db.session.flush()
            emp = Employee(
                employee_id="EMP_NOTIF_FB",
                full_name="Notif Fallback Emp",
                email="notif_fb@hrms360.com",
                user_id=u.id,
            )
            db.session.add(emp)
            db.session.commit()
        else:
            emp = Employee.query.filter_by(user_id=u.id).first()

        res = send_important_notification(
            emp,
            title="Policy Update",
            message="Please review the updated policy.",
            category="Policy",
            send_in_app=True,
            send_email=True,
        )
        assert res["in_app_saved"] is True
        assert res["email_sent"] is False
        assert Notification.query.filter_by(user_id=u.id, title="Policy Update").first() is not None
        assert AuditLog.query.filter_by(module="Notifications", action="Email Failed").first() is not None


def test_admin_attendance_checkin_and_checkout(app, db):
    from app.models import Attendance
    from app.time_utils import get_current_session_cycle_id

    client = app.test_client()
    with app.app_context():
        adm = User.query.filter_by(username="adm_att_user").first()
        if not adm:
            adm = User(
                username="adm_att_user",
                email="adm_att@hrms360.com",
                password_hash=generate_password_hash("Pass@123"),
                role=UserRole.ADMIN,
                is_active=True,
                is_verified=True,
            )
            db.session.add(adm)
            db.session.flush()
            emp = Employee(
                employee_id="EMP_ADM_ATT",
                full_name="Admin Attendance Emp",
                email="adm_att@hrms360.com",
                user_id=adm.id,
            )
            db.session.add(emp)
            db.session.commit()
        else:
            emp = Employee.query.filter_by(user_id=adm.id).first()
        adm_id, emp_id = adm.id, emp.id

    with client.session_transaction() as sess:
        sess["_user_id"] = str(adm_id)
        sess["_fresh"] = True
        sess["login_cycle_id"] = get_current_session_cycle_id()

    r_in = client.post("/attendance/checkin", follow_redirects=True)
    assert r_in.status_code == 200
    with app.app_context():
        att = Attendance.query.filter_by(employee_id=emp_id).first()
        assert att is not None
        assert att.check_in is not None
        assert att.check_out is None

    r_out = client.post("/attendance/checkout", follow_redirects=True)
    assert r_out.status_code == 200
    with app.app_context():
        att2 = Attendance.query.filter_by(employee_id=emp_id).first()
        assert att2.check_out is not None


def test_birthday_email_delivery_and_duplicate_prevention(app, db):
    from datetime import date
    from app.models import BirthdayEmailLog
    from app.time_utils import get_current_session_cycle_id

    client = app.test_client()
    with app.app_context():
        sa = User.query.filter_by(username="adm_att_user").first()
        if not sa:
            sa = User(
                username="sa_bday_test",
                email="sa_bday@hrms360.com",
                password_hash=generate_password_hash("Pass@123"),
                role=UserRole.SUPERADMIN,
                is_active=True,
                is_verified=True,
            )
            db.session.add(sa)
        emp = Employee.query.filter_by(employee_id="EMP_BDAY_01").first()
        if not emp:
            emp = Employee(
                employee_id="EMP_BDAY_01",
                full_name="Birthday Test Emp",
                email="bday_emp@hrms360.com",
            )
            db.session.add(emp)
        db.session.commit()
        sa_id, emp_id = sa.id, emp.id

    with client.session_transaction() as sess:
        sess["_user_id"] = str(sa_id)
        sess["_fresh"] = True
        sess["login_cycle_id"] = get_current_session_cycle_id()

    r1 = client.post("/engagement/birthdays/send-email", data={
        "recipient_scope": "individual",
        "employee_id": str(emp_id),
        "theme": "Elegant Gold",
        "message": "Happy Birthday!",
    }, follow_redirects=True)
    assert r1.status_code == 200
    assert b"Processed 1 birthday greeting(s)" in r1.data

    # Duplicate in same year should be skipped
    r2 = client.post("/engagement/birthdays/send-email", data={
        "recipient_scope": "individual",
        "employee_id": str(emp_id),
        "theme": "Elegant Gold",
        "message": "Happy Birthday!",
    }, follow_redirects=True)
    assert r2.status_code == 200
    assert b"1 duplicate(s) skipped" in r2.data

    with app.app_context():
        assert BirthdayEmailLog.query.filter_by(employee_id=emp_id, birthday_year=date.today().year).count() == 1


def test_company_policy_targeted_distribution(app, db):
    from app.models import CompanyPolicy, Department
    from app.time_utils import get_current_session_cycle_id

    client = app.test_client()
    with app.app_context():
        d1 = Department.query.filter_by(name="PolicyTargetDeptA").first()
        if not d1:
            d1 = Department(name="PolicyTargetDeptA")
            db.session.add(d1)
            db.session.flush()
        d2 = Department.query.filter_by(name="PolicyTargetDeptB").first()
        if not d2:
            d2 = Department(name="PolicyTargetDeptB")
            db.session.add(d2)
            db.session.flush()

        u_a = User.query.filter_by(username="pol_tgt_a").first()
        if not u_a:
            u_a = User(
                username="pol_tgt_a",
                email="pol_a@hrms360.com",
                password_hash=generate_password_hash("Pass@123"),
                role=UserRole.EMPLOYEE,
                is_active=True,
                is_verified=True,
            )
            db.session.add(u_a)
            db.session.flush()
            emp_a = Employee(
                employee_id="EMP_POL_A",
                full_name="Policy Emp A",
                email="pol_a@hrms360.com",
                user_id=u_a.id,
                department_id=d1.id,
            )
            db.session.add(emp_a)

        pol_dept_b = CompanyPolicy.query.filter_by(title="Dept B Only Policy").first()
        if not pol_dept_b:
            pol_dept_b = CompanyPolicy(
                title="Dept B Only Policy",
                category="HR",
                target_audience="departments",
                target_department_ids=str(d2.id),
            )
            db.session.add(pol_dept_b)

        pol_dept_a = CompanyPolicy.query.filter_by(title="Dept A Only Policy").first()
        if not pol_dept_a:
            pol_dept_a = CompanyPolicy(
                title="Dept A Only Policy",
                category="HR",
                target_audience="departments",
                target_department_ids=str(d1.id),
            )
            db.session.add(pol_dept_a)
        db.session.commit()
        ua_id = u_a.id

    with client.session_transaction() as sess:
        sess["_user_id"] = str(ua_id)
        sess["_fresh"] = True
        sess["login_cycle_id"] = get_current_session_cycle_id()

    resp = client.get("/engagement/policies/acknowledgements")
    assert resp.status_code == 200
    assert b"Dept A Only Policy" in resp.data
    assert b"Dept B Only Policy" not in resp.data


def test_admin_and_superadmin_onboarding_edit_and_audit_log(app, db):
    from app.time_utils import get_current_session_cycle_id

    client = app.test_client()
    with app.app_context():
        sa = User.query.filter_by(username="adm_att_user").first()
        emp_u = User.query.filter_by(username="onb_edit_emp").first()
        if not emp_u:
            emp_u = User(
                username="onb_edit_emp",
                email="onb_edit@hrms360.com",
                password_hash=generate_password_hash("Pass@123"),
                role=UserRole.EMPLOYEE,
                is_active=True,
                is_verified=True,
            )
            db.session.add(emp_u)
            db.session.flush()
            emp = Employee(
                employee_id="EMP_ONB_01",
                full_name="Onboarding Emp",
                email="onb_edit@hrms360.com",
                user_id=emp_u.id,
            )
            db.session.add(emp)
            db.session.commit()
        else:
            emp = Employee.query.filter_by(user_id=emp_u.id).first()
        sa_id, emp_uid, emp_id = sa.id, emp_u.id, emp.id

    # Admin can edit and preserve Employee ID
    sa_client = app.test_client()
    with sa_client.session_transaction() as sess:
        sess["_user_id"] = str(sa_id)
        sess["_fresh"] = True
        sess["login_cycle_id"] = get_current_session_cycle_id()
    r_edit = sa_client.post(f"/employees/{emp_id}/edit", data={
        "employee_id": "EMP_ONB_01",
        "full_name": "Onboarding Emp Updated",
        "email": "onb_edit@hrms360.com",
        "phone": "9876543210",
    }, follow_redirects=True)
    assert r_edit.status_code == 200
    with app.app_context():
        emp_after = db.session.get(Employee, emp_id)
        assert emp_after.employee_id == "EMP_ONB_01"
        assert emp_after.full_name == "Onboarding Emp Updated"
        assert AuditLog.query.filter_by(module="Employee Onboarding", affected_record_id="EMP_ONB_01").first() is not None


def test_audit_log_old_and_new_values_tracking(app, db):
    from app.utils.audit_service import log_audit
    import json

    with app.app_context():
        log_audit(
            action="Update",
            module="Employee Onboarding",
            details="Updated phone and department",
            affected_record_id="EMP_ONB_01",
            employee_id="EMP_ONB_01",
            old_values={"phone": "1111111111", "department": "HR"},
            new_values={"phone": "9999999999", "department": "Engineering"},
            status="Success",
        )
        entry = AuditLog.query.filter_by(employee_id="EMP_ONB_01", module="Employee Onboarding").order_by(AuditLog.id.desc()).first()
        assert entry is not None
        assert entry.status == "Success"
        assert json.loads(entry.old_values)["department"] == "HR"
        assert json.loads(entry.new_values)["department"] == "Engineering"
