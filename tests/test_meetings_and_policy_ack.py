"""Tests for Meetings CRUD, Permissions, and PolicyAcknowledgement duplicate prevention."""

from datetime import date
from werkzeug.security import generate_password_hash
from app.models import CompanyPolicy, Employee, Meeting, PolicyAcknowledgement, User, UserRole
from app.time_utils import get_current_session_cycle_id


def _login_user_session(client, user_id):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user_id)
        sess["_fresh"] = True
        sess["login_cycle_id"] = get_current_session_cycle_id()


def test_meetings_crud_and_permissions(app, db):
    client = app.test_client()
    with app.app_context():
        hr = User.query.filter_by(role=UserRole.SUPERADMIN).first()
        if not hr:
            hr = User(
                username="sa_mtg_test",
                email="sa_mtg@hrms360.com",
                password_hash=generate_password_hash("Pass@123"),
                role=UserRole.SUPERADMIN,
                is_active=True,
                is_verified=True,
            )
            db.session.add(hr)
        emp_u = User.query.filter_by(username="emp_mtg_test").first()
        if not emp_u:
            emp_u = User(
                username="emp_mtg_test",
                email="emp_mtg@hrms360.com",
                password_hash=generate_password_hash("Pass@123"),
                role=UserRole.EMPLOYEE,
                is_active=True,
                is_verified=True,
            )
            db.session.add(emp_u)
        db.session.commit()
        hr_id, emp_uid = hr.id, emp_u.id

    # HR/Admin can create and update meeting status
    hr_client = app.test_client()
    _login_user_session(hr_client, hr_id)
    r_create = hr_client.post("/engagement/meetings", data={
        "title": "Q1 Townhall",
        "meeting_date": date.today().isoformat(),
        "start_time": "11:00",
        "location": "Main Hall",
    }, follow_redirects=True)
    assert r_create.status_code == 200
    assert b"Q1 Townhall" in r_create.data

    with app.app_context():
        m = Meeting.query.filter_by(title="Q1 Townhall").first()
        assert m is not None
        assert m.status == "Scheduled"
        m_id = m.id

    r_upd = hr_client.post(f"/engagement/meetings/{m_id}/status", data={"status": "Completed"}, follow_redirects=True)
    assert r_upd.status_code == 200
    with app.app_context():
        m2 = db.session.get(Meeting, m_id)
        assert m2.status == "Completed"

    # Employee cannot create meeting
    _login_user_session(client, emp_uid)
    r_forbid = client.post("/engagement/meetings", data={
        "title": "Unauthorized Meeting",
        "meeting_date": date.today().isoformat(),
        "start_time": "10:00",
    })
    assert r_forbid.status_code in (302, 403)


def test_policy_acknowledgement_and_duplicate_prevention(app, db):
    client = app.test_client()
    with app.app_context():
        emp_u = User.query.filter_by(username="emp_ack_test").first()
        if not emp_u:
            emp_u = User(
                username="emp_ack_test",
                email="emp_ack@hrms360.com",
                password_hash=generate_password_hash("Pass@123"),
                role=UserRole.EMPLOYEE,
                is_active=True,
                is_verified=True,
            )
            db.session.add(emp_u)
            db.session.flush()
            emp = Employee(
                employee_id="EMP_ACK_01",
                full_name="Ack Test Employee",
                email="emp_ack@hrms360.com",
                user_id=emp_u.id,
            )
            db.session.add(emp)
        else:
            emp = Employee.query.filter_by(user_id=emp_u.id).first()

        pol = CompanyPolicy.query.filter_by(title="Test Security Policy").first()
        if not pol:
            pol = CompanyPolicy(title="Test Security Policy", category="IT", description="Follow security rules.")
            db.session.add(pol)
        db.session.commit()
        emp_uid, emp_id, pol_id = emp_u.id, emp.id, pol.id

    _login_user_session(client, emp_uid)
    r1 = client.post(f"/engagement/policies/{pol_id}/acknowledge", follow_redirects=True)
    assert r1.status_code == 200
    assert b"acknowledged successfully" in r1.data

    # Duplicate acknowledgement should be prevented
    r2 = client.post(f"/engagement/policies/{pol_id}/acknowledge", follow_redirects=True)
    assert r2.status_code == 200
    assert b"already acknowledged" in r2.data

    with app.app_context():
        count = PolicyAcknowledgement.query.filter_by(employee_id=emp_id, policy_id=pol_id).count()
        assert count == 1
