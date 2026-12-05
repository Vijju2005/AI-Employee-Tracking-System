"""Integration tests for HRMS360 final requirements:
- Login Company selector & 3-role pills (Employee, Admin, Super Admin) + HR/Supervisor compatibility
- Break & Lunch descriptions + Admin notifications
- Offer Letters (create, upload, view, download, accept, employee isolation)
- Upcoming Birthdays (90-day window + Dec->Jan wrap), Birthday Templates, deduplicated publish
- Broadcast Messages (meeting, announcement, urgent) + notifications
- Employee Workspace Shortcuts
"""
import io
from datetime import date, datetime

import pytest
from werkzeug.security import generate_password_hash

from app.engagement.birthday_service import get_upcoming_birthdays
from app.extensions import db as _db
from app.models import (
    Attendance,
    BirthdayTemplate,
    Break,
    BroadcastMessage,
    Company,
    Department,
    Employee,
    EmployeeProfile,
    Notification,
    OfferLetter,
    User,
    UserRole,
)


@pytest.fixture(scope="module")
def seeded(app, db):
    with app.app_context():
        dept = Department.query.filter_by(name="Engineering").first()
        if not dept:
            dept = Department(name="Engineering")
            db.session.add(dept)
            db.session.flush()

        c1 = Company(name="Alpha Corp", code="ALP", email="alpha@hrms360.test", status="active")
        c2 = Company(name="Beta Corp", code="BET", email="beta@hrms360.test", status="active")
        db.session.add_all([c1, c2])
        db.session.flush()

        def make_user(username, role, full_name=None, emp_code=None, company_name=None):
            u = User(
                username=username,
                email=f"{username}@hrms360.test",
                password_hash=generate_password_hash("password123"),
                role=role,
                is_active=True,
                company_id=c1.id if company_name == "Alpha Corp" else None,
            )
            db.session.add(u)
            db.session.flush()
            if emp_code:
                e = Employee(
                    employee_id=emp_code,
                    full_name=full_name or username,
                    email=f"{username}@hrms360.test",
                    department_id=dept.id,
                    company_name=company_name,
                    user_id=u.id,
                )
                db.session.add(e)
                db.session.flush()
            return u

        make_user("admin_nr", UserRole.SUPERADMIN)
        make_user("hr_nr", UserRole.HR)
        make_user("sup_nr", UserRole.SUPERVISOR)
        make_user("emp1_nr", UserRole.EMPLOYEE, "Alice One", "EMP-NR-1", "Alpha Corp")
        make_user("emp2_nr", UserRole.EMPLOYEE, "Bob Two", "EMP-NR-2", "Alpha Corp")
        db.session.commit()
        return {"c1_id": c1.id, "c2_id": c2.id}


@pytest.fixture
def client(app, seeded):
    return app.test_client()


def _login(client, username, password="password123", extra_data=None):
    data = {"identifier": username, "password": password}
    if extra_data:
        data.update(extra_data)
    return client.post("/auth/login", data=data, follow_redirects=True)


def test_login_page_has_company_and_three_role_pills(client):
    resp = client.get("/auth/login")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "company_id" in html
    assert "Employee" in html
    assert "Admin" in html
    assert "Super Admin" in html


def test_login_company_mismatch_rejected_and_hr_supervisor_still_work(client, seeded):
    resp = _login(client, "emp1_nr", extra_data={"company_id": str(seeded["c2_id"])})
    assert b"selected company" in resp.data.lower() or b"invalid" in resp.data.lower()

    resp_hr = _login(client, "hr_nr")
    assert resp_hr.status_code == 200
    client.get("/auth/logout", follow_redirects=True)

    resp_sup = _login(client, "sup_nr")
    assert resp_sup.status_code == 200
    client.get("/auth/logout", follow_redirects=True)


def test_break_and_lunch_description_saved_and_notifies_admin(client, app):
    with app.app_context():
        emp = Employee.query.join(User).filter(User.username == "emp1_nr").first()
        att = Attendance(employee_id=emp.id, date=date.today(), check_in=datetime.utcnow())
        _db.session.add(att)
        _db.session.commit()

    _login(client, "emp1_nr")
    resp = client.post(
        "/breaks/start",
        data={"break_type": "Lunch", "description": "Team lunch meeting"},
        follow_redirects=True,
    )
    assert resp.status_code == 200

    with app.app_context():
        emp = Employee.query.join(User).filter(User.username == "emp1_nr").first()
        brk = (
            Break.query.filter_by(employee_id=emp.id)
            .order_by(Break.start_time.desc())
            .first()
        )
        assert brk is not None
        assert brk.description == "Team lunch meeting"

        admin = User.query.filter_by(username="admin_nr").first()
        notif = (
            Notification.query.filter_by(user_id=admin.id)
            .order_by(Notification.created_at.desc())
            .first()
        )
        assert notif is not None
        assert "Team lunch meeting" in notif.message
    client.get("/auth/logout", follow_redirects=True)


def test_offer_letter_lifecycle_and_isolation(client, app):
    with app.app_context():
        emp1 = Employee.query.join(User).filter(User.username == "emp1_nr").first()
        emp1_id = emp1.id

    _login(client, "admin_nr")
    resp = client.post(
        "/offer-letters/create",
        data={
            "employee_id": str(emp1_id),
            "title": "Senior Engineer Offer",
            "position": "Senior Engineer",
            "department_name": "Engineering",
            "joining_date": "2026-06-01",
            "ctc_amount": "1200000",
            "offer_file": (io.BytesIO(b"%PDF-1.4 test offer"), "offer.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Senior Engineer Offer" in resp.data

    with app.app_context():
        ol = OfferLetter.query.filter_by(employee_id=emp1_id).first()
        assert ol is not None
        ol_id = ol.id
        assert ol.status == "issued"

    client.get("/auth/logout", follow_redirects=True)

    _login(client, "emp2_nr")
    resp_forbidden = client.get(f"/offer-letters/{ol_id}")
    assert resp_forbidden.status_code == 403
    client.get("/auth/logout", follow_redirects=True)

    _login(client, "emp1_nr")
    resp_view = client.get(f"/offer-letters/{ol_id}")
    assert resp_view.status_code == 200
    assert b"Senior Engineer Offer" in resp_view.data

    resp_dl = client.get(f"/offer-letters/{ol_id}/download", follow_redirects=True)
    assert resp_dl.status_code == 200

    resp_acc = client.post(f"/offer-letters/{ol_id}/accept", follow_redirects=True)
    assert resp_acc.status_code == 200

    with app.app_context():
        ol_after = _db.session.get(OfferLetter, ol_id)
        assert ol_after.status == "accepted"
    client.get("/auth/logout", follow_redirects=True)


def test_upcoming_birthdays_dec_to_jan_wrap_and_templates_publish(client, app):
    with app.app_context():
        emp = Employee.query.join(User).filter(User.username == "emp1_nr").first()
        prof = EmployeeProfile(employee_id=emp.id, date_of_birth=date(1995, 1, 10))
        _db.session.add(prof)
        _db.session.commit()

        upcoming = get_upcoming_birthdays(days=90, ref_date=date(2026, 12, 1))
        assert any(item["employee"].id == emp.id for item in upcoming)

    _login(client, "admin_nr")
    resp_tpl = client.post(
        "/engagement/birthday-templates",
        data={
            "title": "Happy Birthday {name}!",
            "message": "Wishing {name} a wonderful year ahead!",
            "theme_color": "#0EA5E9",
            "is_active": "on",
        },
        follow_redirects=True,
    )
    assert resp_tpl.status_code == 200

    with app.app_context():
        tpl = BirthdayTemplate.query.filter_by(title="Happy Birthday {name}!").first()
        assert tpl is not None
        tpl_id = tpl.id

    client.post(f"/engagement/birthday-templates/{tpl_id}/publish", follow_redirects=True)
    with app.app_context():
        count_first = BroadcastMessage.query.filter(
            BroadcastMessage.title.contains("Happy Birthday")
        ).count()
    client.post(f"/engagement/birthday-templates/{tpl_id}/publish", follow_redirects=True)
    with app.app_context():
        count_second = BroadcastMessage.query.filter(
            BroadcastMessage.title.contains("Happy Birthday")
        ).count()
        assert count_first == count_second
    client.get("/auth/logout", follow_redirects=True)


def test_broadcast_messages_and_employee_workspace_shortcuts(client):
    _login(client, "admin_nr")
    resp = client.post(
        "/engagement/broadcasts",
        data={
            "title": "All-Hands Townhall",
            "category": "meeting",
            "message": "Quarterly townhall at 4 PM.",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"All-Hands Townhall" in resp.data
    client.get("/auth/logout", follow_redirects=True)

    _login(client, "emp1_nr")
    dash = client.get("/dashboard/employee")
    assert dash.status_code == 200
    html = dash.get_data(as_text=True)
    assert "Upcoming Birthdays" in html
    assert "Notifications" in html
    assert "Broadcasts" in html
    assert "All-Hands Townhall" in html
