"""Tests for Employee Directory Redesign, Persistent Avatars, and Admin Attendance Check-In/Out."""

import io
from datetime import date, datetime, timedelta
from werkzeug.security import generate_password_hash

from app.models import (
    AccountStatus, Attendance, AttendanceStatus, AuditLog, Break, BreakCategory,
    Department, Employee, LeaveRequest, LeaveStatus, LeaveType, Notification,
    User, UserRole,
)
from app.time_utils import get_current_session_cycle_id, local_today, utc_now


def _login_as(client, user_id: int):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user_id)
        sess["_fresh"] = True
        sess["login_cycle_id"] = get_current_session_cycle_id()


def test_directory_full_names_persistent_avatars_and_filters(app, db):
    with app.app_context():
        sa = User.query.filter_by(role=UserRole.SUPERADMIN).first()
        if not sa:
            sa = User(
                username="dir_sa",
                email="dir_sa@hrms360.com",
                password_hash=generate_password_hash("Pass@123"),
                role=UserRole.SUPERADMIN,
                is_active=True,
                is_verified=True,
            )
            db.session.add(sa)
            db.session.flush()

        dept = Department.query.filter_by(name="Directory QA").first()
        if not dept:
            dept = Department(name="Directory QA", description="QA Dept")
            db.session.add(dept)
            db.session.flush()

        emp_u = User.query.filter_by(username="dir_emp_01").first()
        if not emp_u:
            emp_u = User(
                username="dir_emp_01",
                email="arjun.mehta.dir@hrms360.com",
                password_hash=generate_password_hash("Pass@123"),
                role=UserRole.EMPLOYEE,
                is_active=True,
                is_verified=True,
            )
            db.session.add(emp_u)
            db.session.flush()

        emp = Employee.query.filter_by(employee_id="EMP_DIR_01").first()
        if not emp:
            emp = Employee(
                employee_id="EMP_DIR_01",
                full_name="Arjun Mehta",
                email="arjun.mehta.dir@hrms360.com",
                department_id=dept.id,
                designation="Operations Lead",
                status=AccountStatus.ACTIVE,
                date_joined=datetime(2026, 2, 10),
                user_id=emp_u.id,
            )
            db.session.add(emp)
            db.session.commit()

        sa_id, emp_id, emp_uid = sa.id, emp.id, emp_u.id
        avatar_1 = emp.avatar_url
        avatar_2 = emp.avatar_url
        assert avatar_1.startswith("/static/img/avatars/avatar_")
        assert avatar_1 == avatar_2  # Persistent across calls

    client = app.test_client()
    _login_as(client, sa_id)

    # List View displays full name, avatar, email, dept, designation, joining year
    r_list = client.get("/employees/?q=Arjun+Mehta")
    assert r_list.status_code == 200
    assert b"Employee Directory" in r_list.data
    assert b"Personnel Roster" in r_list.data
    assert b"Arjun Mehta" in r_list.data
    assert b"arjun.mehta.dir@hrms360.com" in r_list.data
    assert b"Operations Lead" in r_list.data
    assert avatar_1.encode() in r_list.data

    # Grid View preserves filters & avatar
    r_grid = client.get("/employees/?view=grid&q=EMP_DIR_01")
    assert r_grid.status_code == 200
    assert b"Arjun Mehta" in r_grid.data
    assert avatar_1.encode() in r_grid.data

    # Admin photo upload overrides default illustrated avatar; invalid format rejected
    r_bad = client.post(
        f"/employees/{emp_id}/photo",
        data={"action": "upload", "avatar": (io.BytesIO(b"notanimage"), "bad.txt")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert r_bad.status_code == 200
    assert b"Invalid photo format" in r_bad.data

    r_ok = client.post(
        f"/employees/{emp_id}/photo",
        data={"action": "upload", "avatar": (io.BytesIO(b"\x89PNG\r\n\x1a\nfake"), "photo.png")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert r_ok.status_code == 200
    with app.app_context():
        emp_ref = db.session.get(Employee, emp_id)
        uploaded_url = emp_ref.avatar_url
        assert uploaded_url.startswith("/static/uploads/avatars/emp_avatar_")

    # Removing uploaded photo restores persistent illustrated avatar
    r_rm = client.post(
        f"/employees/{emp_id}/photo",
        data={"action": "remove"},
        follow_redirects=True,
    )
    assert r_rm.status_code == 200
    with app.app_context():
        emp_ref = db.session.get(Employee, emp_id)
        assert emp_ref.avatar_url == avatar_1

    # On Leave status filter
    today = local_today()
    with app.app_context():
        lv = LeaveRequest(
            employee_id=emp_id,
            leave_type=LeaveType.ANNUAL,
            start_date=today,
            end_date=today,
            reason="Family event",
            status=LeaveStatus.APPROVED,
        )
        db.session.add(lv)
        db.session.commit()

    r_leave = client.get("/employees/?status=on_leave")
    assert r_leave.status_code == 200
    assert b"Arjun Mehta" in r_leave.data
    assert b"On Leave" in r_leave.data

    # Unauthorized employee cannot upload photo for another employee
    emp_client = app.test_client()
    _login_as(emp_client, emp_uid)
    assert emp_client.post(f"/employees/{emp_id}/photo", data={"action": "remove"}).status_code == 403


def test_admin_attendance_checkin_checkout_validation_and_audit(app, db):
    with app.app_context():
        sa = User.query.filter_by(role=UserRole.SUPERADMIN).first()
        emp_u = User.query.filter_by(username="att_adm_emp").first()
        if not emp_u:
            emp_u = User(
                username="att_adm_emp",
                email="att_adm_emp@hrms360.com",
                password_hash=generate_password_hash("Pass@123"),
                role=UserRole.EMPLOYEE,
                is_active=True,
                is_verified=True,
            )
            db.session.add(emp_u)
            db.session.flush()

        emp = Employee.query.filter_by(employee_id="EMP_ATT_ADM_01").first()
        if not emp:
            emp = Employee(
                employee_id="EMP_ATT_ADM_01",
                full_name="Kavya Reddy",
                email="att_adm_emp@hrms360.com",
                designation="Software Developer",
                status=AccountStatus.ACTIVE,
                user_id=emp_u.id,
            )
            db.session.add(emp)
            db.session.commit()
        sa_id, emp_id, emp_uid = sa.id, emp.id, emp_u.id

    # Employee cannot access Admin check-in/check-out
    emp_client = app.test_client()
    _login_as(emp_client, emp_uid)
    assert emp_client.post("/attendance/admin/checkin", data={"employee_id": emp_id}).status_code == 403
    assert emp_client.post("/attendance/admin/checkout", data={"employee_id": emp_id}).status_code == 403

    # Admin login
    adm_client = app.test_client()
    _login_as(adm_client, sa_id)

    # Check-out without check-in is rejected gracefully
    r_no_in = adm_client.post("/attendance/admin/checkout", data={"employee_id": emp_id}, follow_redirects=True)
    assert r_no_in.status_code == 200
    assert b"no active check-in found" in r_no_in.data

    # Admin Check-In succeeds
    r_in = adm_client.post(
        "/attendance/admin/checkin",
        data={"employee_id": emp_id, "remarks": "Front desk verified"},
        follow_redirects=True,
    )
    assert r_in.status_code == 200
    assert b"Checked in Kavya Reddy" in r_in.data

    # Duplicate Check-In is prevented
    r_dup_in = adm_client.post("/attendance/admin/checkin", data={"employee_id": emp_id}, follow_redirects=True)
    assert r_dup_in.status_code == 200
    assert b"already has an active check-in session" in r_dup_in.data

    # Add an active break to verify Admin Check-Out closes it & calculates working hours
    with app.app_context():
        att = Attendance.query.filter_by(employee_id=emp_id, check_out=None).first()
        assert att is not None
        att_id = att.id
        att.check_in = utc_now() - timedelta(hours=2)
        brk = Break(
            attendance_id=att.id,
            employee_id=emp_id,
            category=BreakCategory.TEA,
            start_time=utc_now() - timedelta(minutes=15),
        )
        db.session.add(brk)
        db.session.commit()

    # Admin Check-Out succeeds
    r_out = adm_client.post(
        "/attendance/admin/checkout",
        data={"employee_id": emp_id, "remarks": "Shift completed"},
        follow_redirects=True,
    )
    assert r_out.status_code == 200
    assert b"Checked out Kavya Reddy" in r_out.data

    # Duplicate Check-Out is prevented
    r_dup_out = adm_client.post("/attendance/admin/checkout", data={"employee_id": emp_id}, follow_redirects=True)
    assert r_dup_out.status_code == 200
    assert b"already checked out" in r_dup_out.data

    # Attendance correction requires mandatory reason
    r_corr_no_reason = adm_client.post(
        f"/attendance/admin/correct/{att_id}",
        data={"status": "Half Day", "reason": ""},
        follow_redirects=True,
    )
    assert r_corr_no_reason.status_code == 200
    assert b"mandatory reason is required" in r_corr_no_reason.data

    r_corr_ok = adm_client.post(
        f"/attendance/admin/correct/{att_id}",
        data={"status": "Half Day", "reason": "Approved half day leave"},
        follow_redirects=True,
    )
    assert r_corr_ok.status_code == 200
    assert b"Attendance record updated" in r_corr_ok.data

    with app.app_context():
        att_after = db.session.get(Attendance, att_id)
        assert att_after.status == AttendanceStatus.HALF_DAY
        assert att_after.total_duration_minutes > 100
        assert att_after.break_duration_minutes >= 14
        assert att_after.net_working_minutes < att_after.total_duration_minutes
        assert AuditLog.query.filter_by(action="Admin Check-In", affected_record_id="EMP_ATT_ADM_01").first() is not None
        assert AuditLog.query.filter_by(action="Admin Check-Out", affected_record_id="EMP_ATT_ADM_01").first() is not None
        assert AuditLog.query.filter_by(action="Attendance Correction", affected_record_id="EMP_ATT_ADM_01").first() is not None
        assert Notification.query.filter_by(user_id=emp_uid, title="Admin Recorded Check-In").first() is not None
        assert Notification.query.filter_by(user_id=emp_uid, title="Admin Recorded Check-Out").first() is not None
