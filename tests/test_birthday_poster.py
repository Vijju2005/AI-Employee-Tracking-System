"""Tests for Admin Birthday Poster Creator & Employee Notification Integration."""

from werkzeug.security import generate_password_hash
from app.models import AuditLog, BirthdayPoster, Employee, Notification, User, UserRole
from app.time_utils import get_current_session_cycle_id


def _login_session(client, user_id):
    from flask import g
    g.pop("_login_user", None)
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user_id)
        sess["_fresh"] = True
        sess["login_cycle_id"] = get_current_session_cycle_id()


def test_birthday_poster_publish_and_employee_notification(app, db):
    client = app.test_client()
    with app.app_context():
        sa = User.query.filter_by(role=UserRole.SUPERADMIN).first()
        emp_u = User.query.filter_by(username="poster_emp_u").first()
        if not emp_u:
            emp_u = User(
                username="poster_emp_u",
                email="poster_emp@hrms360.com",
                password_hash=generate_password_hash("Pass@123"),
                role=UserRole.EMPLOYEE,
                is_active=True,
                is_verified=True,
            )
            db.session.add(emp_u)
            db.session.flush()
            emp = Employee(
                employee_id="EMP_PSTR_01",
                full_name="Poster Recipient Emp",
                email="poster_emp@hrms360.com",
                user_id=emp_u.id,
            )
            db.session.add(emp)
            db.session.commit()
        sa_id, emp_uid = sa.id, emp_u.id

    _login_session(client, sa_id)
    r_pub = client.post("/engagement/birthday-posters", data={
        "employee_name": "Poster Recipient Emp",
        "template_name": "Corporate Blue & Gold",
        "heading": "Happy Birthday!",
        "message": "Wishing you a fantastic year ahead!",
        "recipient_scope": "all",
    }, follow_redirects=True)
    assert r_pub.status_code == 200
    assert b"Poster Recipient Emp" in r_pub.data

    with app.app_context():
        poster = BirthdayPoster.query.filter_by(employee_name="Poster Recipient Emp").first()
        assert poster is not None
        assert poster.status == "Published"
        notif = Notification.query.filter_by(user_id=emp_uid, title="Birthday Poster: Poster Recipient Emp").first()
        assert notif is not None
        assert AuditLog.query.filter_by(module="Birthday Poster", action="Publish").first() is not None
        poster_id = poster.id

    # Employee can view the published poster
    emp_client = app.test_client()
    _login_session(emp_client, emp_uid)
    r_view = emp_client.get(f"/engagement/birthday-posters/{poster_id}")
    assert r_view.status_code == 200
    assert b"Wishing you a fantastic year ahead!" in r_view.data


def test_birthday_poster_draft_and_official_name_preserved(app, db):
    client = app.test_client()
    with app.app_context():
        sa = User.query.filter_by(role=UserRole.SUPERADMIN).first()
        emp = Employee.query.filter_by(employee_id="EMP_PSTR_01").first()
        sa_id, emp_id, orig_name = sa.id, emp.id, emp.full_name

    _login_session(client, sa_id)
    r_pre = client.get(f"/engagement/birthday-posters?employee_id={emp_id}")
    assert r_pre.status_code == 200
    assert orig_name.encode("utf-8") in r_pre.data

    # Save as Draft with custom poster name
    r_draft = client.post("/engagement/birthday-posters", data={
        "action": "draft",
        "employee_id": str(emp_id),
        "employee_name": "Happy Birthday Priya!",
        "template_name": "Blue Corporate Birthday",
        "heading": "Happy Birthday!",
        "message": "Draft greeting",
        "recipient_scope": "individual",
    }, follow_redirects=True)
    assert r_draft.status_code == 200
    assert b"saved" in r_draft.data

    with app.app_context():
        draft = BirthdayPoster.query.filter_by(employee_name="Happy Birthday Priya!", status="Draft").first()
        assert draft is not None
        emp_after = db.session.get(Employee, emp_id)
        assert emp_after.full_name == orig_name  # Official name untouched!


def test_birthday_dashboard_cards_calendar_and_permissions(app, db):
    from datetime import date
    from app.models import EmployeeProfile

    client = app.test_client()
    today = date.today()
    with app.app_context():
        sa = User.query.filter_by(role=UserRole.SUPERADMIN).first()
        emp = Employee.query.filter_by(employee_id="EMP_PSTR_01").first()
        prof = emp.profile
        if not prof:
            prof = EmployeeProfile(employee_id=emp.id, date_of_birth=date(1995, today.month, today.day))
            db.session.add(prof)
        else:
            prof.date_of_birth = date(1995, today.month, today.day)
        emp_only = User.query.filter_by(username="bday_emp_only").first()
        if not emp_only:
            emp_only = User(
                username="bday_emp_only",
                email="bday_emp_only@test.local",
                password_hash=generate_password_hash("Test@1234"),
                role=UserRole.EMPLOYEE,
                is_active=True,
                is_verified=True,
            )
            db.session.add(emp_only)
        db.session.commit()
        sa_id, emp_uid = sa.id, emp_only.id

    # Admin sees Create Birthday Poster, Manage Birthday Templates, Today's Birthdays, Calendar, Upcoming
    _login_session(client, sa_id)
    r_adm = client.get("/engagement/birthdays")
    assert r_adm.status_code == 200
    assert b"Birthday Celebrations" in r_adm.data
    assert b"Create Birthday Poster" in r_adm.data
    assert b"Manage Birthday Templates" in r_adm.data
    assert b"Monthly Birthday Calendar" in r_adm.data
    assert b"Poster Recipient Emp" in r_adm.data

    # Employee sees birthday dashboard and is blocked from Admin-only poster editor
    emp_client = app.test_client()
    _login_session(emp_client, emp_uid)
    r_emp = emp_client.get("/engagement/birthdays")
    assert r_emp.status_code == 200
    assert b"Birthday Celebrations" in r_emp.data
    assert emp_client.get("/engagement/birthday-posters").status_code in (302, 403)
    from flask import g
    g.pop("_login_user", None)
