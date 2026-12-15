"""Tests for Personal Check-In / Check-Out on the Admin Dashboard."""

from __future__ import annotations

import uuid
from datetime import timedelta
from werkzeug.security import generate_password_hash

from app.extensions import db as _db
from app.models import Attendance, Break, BreakCategory, Department, Employee, User, UserRole
from app.time_utils import get_current_session_cycle_id, local_today, utc_now


def _login_user(client, user_id: int):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user_id)
        sess["_fresh"] = True
        sess["login_cycle_id"] = get_current_session_cycle_id()


def _create_admin_and_employee():
    uid = uuid.uuid4().hex[:6]
    dept = Department(name=f"AdmAtt_{uid}")
    _db.session.add(dept)
    _db.session.flush()

    adm_user = User(
        username=f"adm_att_{uid}",
        email=f"adm_att_{uid}@example.com",
        password_hash=generate_password_hash("StrongPass123!"),
        role=UserRole.ADMIN,
        is_active=True,
        is_verified=True,
    )
    emp_user = User(
        username=f"emp_att_{uid}",
        email=f"emp_att_{uid}@example.com",
        password_hash=generate_password_hash("StrongPass123!"),
        role=UserRole.EMPLOYEE,
        is_active=True,
        is_verified=True,
    )
    _db.session.add_all([adm_user, emp_user])
    _db.session.flush()

    adm_emp = Employee(
        employee_id=f"ADM{uid.upper()}",
        full_name="Admin Self",
        email=f"adm_self_{uid}@example.com",
        department_id=dept.id,
        designation="HR Admin",
        user_id=adm_user.id,
    )
    std_emp = Employee(
        employee_id=f"EMP{uid.upper()}",
        full_name="Standard Employee",
        email=f"std_emp_{uid}@example.com",
        department_id=dept.id,
        designation="Developer",
        user_id=emp_user.id,
    )
    _db.session.add_all([adm_emp, std_emp])
    _db.session.commit()
    return adm_user.id, adm_emp.id, emp_user.id, std_emp.id


def test_01_admin_checkout_without_checkin_prevented(app, db):
    client = app.test_client()
    with app.app_context():
        adm_uid, adm_emp_id, _, _ = _create_admin_and_employee()

    _login_user(client, adm_uid)
    resp = client.post("/attendance/checkout", follow_redirects=True)
    assert resp.status_code == 200
    assert b"haven&#39;t checked in" in resp.data or b"haven't checked in" in resp.data
    with app.app_context():
        assert Attendance.query.filter_by(employee_id=adm_emp_id).count() == 0


def test_02_admin_checkin_duplicate_prevention_and_checkout_hours(app, db):
    client = app.test_client()
    with app.app_context():
        adm_uid, adm_emp_id, _, std_emp_id = _create_admin_and_employee()

    _login_user(client, adm_uid)

    # Admin dashboard renders Personal Attendance Card initially Not Checked In
    r_dash = client.get("/dashboard/admin")
    assert r_dash.status_code == 200
    assert b"My Daily Attendance" in r_dash.data
    assert b"Not Checked In" in r_dash.data

    # 1. Admin checks in (redirects to /dashboard/admin)
    r_in = client.post("/attendance/checkin", follow_redirects=False)
    assert r_in.status_code == 302
    assert "/dashboard/admin" in r_in.headers["Location"]

    with app.app_context():
        att = Attendance.query.filter_by(employee_id=adm_emp_id, date=local_today()).first()
        assert att is not None
        assert att.check_in is not None
        assert att.check_out is None
        # Other employee remains untouched
        assert Attendance.query.filter_by(employee_id=std_emp_id).count() == 0
        # Back-date check_in by 2 hours to verify working-hours calculation
        att.check_in = utc_now() - timedelta(hours=2)
        _db.session.commit()

    # 2. Duplicate check-in is prevented
    r_dup = client.post("/attendance/checkin", follow_redirects=True)
    assert r_dup.status_code == 200
    assert b"already have an active check-in session" in r_dup.data

    # 3. Admin checks out
    r_out = client.post("/attendance/checkout", follow_redirects=False)
    assert r_out.status_code == 302
    assert "/dashboard/admin" in r_out.headers["Location"]

    with app.app_context():
        att = Attendance.query.filter_by(employee_id=adm_emp_id, date=local_today()).first()
        assert att.check_out is not None
        assert att.total_duration_minutes >= 119
        assert att.net_working_minutes >= 119

    r_after = client.get("/dashboard/admin")
    assert b"Checked Out" in r_after.data


def test_03_employee_checkin_checkout_still_works(app, db):
    client = app.test_client()
    with app.app_context():
        _, _, emp_uid, std_emp_id = _create_admin_and_employee()

    _login_user(client, emp_uid)
    r_in = client.post("/attendance/checkin", follow_redirects=False)
    assert r_in.status_code == 302
    assert "/dashboard/employee" in r_in.headers["Location"]

    r_out = client.post("/attendance/checkout", follow_redirects=False)
    assert r_out.status_code == 302
    assert "/dashboard/employee" in r_out.headers["Location"]

    with app.app_context():
        att = Attendance.query.filter_by(employee_id=std_emp_id, date=local_today()).first()
        assert att is not None and att.check_out is not None


def test_04_admin_without_linked_employee_shows_clear_error(app, db):
    client = app.test_client()
    uid = uuid.uuid4().hex[:6]
    with app.app_context():
        unlinked_adm = User(
            username=f"unlinked_adm_{uid}",
            email=f"unlinked_adm_{uid}@example.com",
            password_hash=generate_password_hash("StrongPass123!"),
            role=UserRole.ADMIN,
            is_active=True,
            is_verified=True,
        )
        _db.session.add(unlinked_adm)
        _db.session.commit()
        adm_uid = unlinked_adm.id

    _login_user(client, adm_uid)
    r_in = client.post("/attendance/checkin", follow_redirects=True)
    assert r_in.status_code == 200
    assert b"does not have an Employee profile linked to it" in r_in.data


def test_05_admin_checkout_closes_active_break_and_unauth_blocked(app, db):
    client = app.test_client()
    # Unauthenticated access blocked
    assert client.post("/attendance/checkin", follow_redirects=False).status_code == 302
    assert client.post("/attendance/checkout", follow_redirects=False).status_code == 302

    with app.app_context():
        adm_uid, adm_emp_id, _, _ = _create_admin_and_employee()

    _login_user(client, adm_uid)
    client.post("/attendance/checkin", follow_redirects=False)
    with app.app_context():
        att = Attendance.query.filter_by(employee_id=adm_emp_id, date=local_today()).first()
        brk = Break(
            employee_id=adm_emp_id,
            attendance_id=att.id,
            category=BreakCategory.TEA,
            start_time=utc_now() - timedelta(minutes=15),
        )
        _db.session.add(brk)
        _db.session.commit()

    r_out = client.post("/attendance/checkout", follow_redirects=True)
    assert r_out.status_code == 200
    assert b"break ended upon checkout" in r_out.data
    with app.app_context():
        brk_after = Break.query.filter_by(employee_id=adm_emp_id).first()
        assert brk_after.end_time is not None
