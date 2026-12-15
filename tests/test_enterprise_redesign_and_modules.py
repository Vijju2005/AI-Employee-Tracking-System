"""Tests for Light-Blue Enterprise UI/UX, System Usage Metrics, and Enterprise HR Modules."""

from __future__ import annotations

import os
import uuid
from werkzeug.security import generate_password_hash

from app.extensions import db as _db
from app.models import (
    AssetItem,
    AuditLog,
    Department,
    Employee,
    EmployeeLifecycleEvent,
    HelpDeskTicket,
    KnowledgeArticle,
    PerformanceReview,
    TrainingAssignment,
    TrainingProgram,
    User,
    UserRole,
    WorkforceRequest,
)
from app.time_utils import get_current_session_cycle_id


def _login_user(client, user_id: int):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user_id)
        sess["_fresh"] = True
        sess["login_cycle_id"] = get_current_session_cycle_id()


def _create_actors():
    uid = uuid.uuid4().hex[:6]
    dept = Department(name=f"EntDept_{uid}")
    _db.session.add(dept)
    _db.session.flush()

    sa = User(
        username=f"sa_ent_{uid}",
        email=f"sa_ent_{uid}@example.com",
        password_hash=generate_password_hash("StrongPass123!"),
        role=UserRole.SUPERADMIN,
        is_active=True,
        is_verified=True,
    )
    adm = User(
        username=f"adm_ent_{uid}",
        email=f"adm_ent_{uid}@example.com",
        password_hash=generate_password_hash("StrongPass123!"),
        role=UserRole.ADMIN,
        is_active=True,
        is_verified=True,
    )
    emp_u = User(
        username=f"emp_ent_{uid}",
        email=f"emp_ent_{uid}@example.com",
        password_hash=generate_password_hash("StrongPass123!"),
        role=UserRole.EMPLOYEE,
        is_active=True,
        is_verified=True,
    )
    _db.session.add_all([sa, adm, emp_u])
    _db.session.flush()

    emp = Employee(
        employee_id=f"EMP{uid.upper()}",
        full_name="Karthik Nair",
        email=f"karthik_{uid}@example.com",
        department_id=dept.id,
        designation="Software Engineer",
        user_id=emp_u.id,
    )
    _db.session.add(emp)
    _db.session.commit()
    return sa.id, adm.id, emp_u.id, emp.id, uid


def test_01_light_blue_design_system_tokens_and_sidebar():
    css_path = os.path.join("app", "static", "css", "main.css")
    with open(css_path, "r", encoding="utf-8") as f:
        css = f.read()
    assert "--primary:        #3B82F6;" in css
    assert "--background:     #F7FAFE;" in css
    assert "--heading:        #1E3A5F;" in css
    assert "background: linear-gradient(180deg, #0B192C" not in css
    assert "background: linear-gradient(135deg, #0B192C" not in css


def test_02_superadmin_usage_metrics_rbac_and_csv(app, db):
    client = app.test_client()
    with app.app_context():
        sa_id, adm_id, emp_uid, _, _ = _create_actors()

    _login_user(client, adm_id)
    assert client.get("/superadmin/usage-metrics").status_code == 403

    _login_user(client, emp_uid)
    assert client.get("/superadmin/usage-metrics").status_code == 403

    _login_user(client, sa_id)
    resp = client.get("/superadmin/usage-metrics")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Usage Metrics" in html
    assert "Employee Profile Images" in html
    assert "Module Usage Breakdown" in html

    csv_resp = client.get("/superadmin/usage-metrics?export=csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.mimetype
    assert b"Employee Management" in csv_resp.data


def test_03_workforce_requests_overtime_wfh_approval(app, db):
    client = app.test_client()
    with app.app_context():
        _, adm_id, emp_uid, emp_id, _ = _create_actors()

    _login_user(client, emp_uid)
    r_sub = client.post("/enterprise/workforce-requests", data={
        "request_type": "wfh",
        "request_date": "2026-12-20",
        "hours": "8",
        "details": "Working remotely on release QA",
    }, follow_redirects=True)
    assert r_sub.status_code == 200
    assert b"Workforce request submitted" in r_sub.data

    with app.app_context():
        req = WorkforceRequest.query.filter_by(employee_id=emp_id, request_type="wfh").first()
        assert req is not None
        req_id = req.id

    # Employee cannot approve
    assert client.post(f"/enterprise/workforce-requests/{req_id}/review", data={"decision": "Approved"}).status_code == 403

    _login_user(client, adm_id)
    r_app = client.post(f"/enterprise/workforce-requests/{req_id}/review", data={"decision": "Approved"}, follow_redirects=True)
    assert r_app.status_code == 200
    with app.app_context():
        assert _db.session.get(WorkforceRequest, req_id).status == "Approved"


def test_04_performance_training_and_lifecycle_preserve_employee(app, db):
    client = app.test_client()
    with app.app_context():
        _, adm_id, emp_uid, emp_id, uid = _create_actors()

    _login_user(client, adm_id)
    # Performance
    assert client.post("/enterprise/performance", data={
        "employee_id": str(emp_id),
        "review_period": "Q4 2026",
        "goal_title": f"Goal_{uid}",
        "kpi_score": "92",
        "rating": "5",
        "feedback": "Great delivery",
    }, follow_redirects=True).status_code == 200

    # Training create + assign + employee complete
    assert client.post("/enterprise/training", data={
        "title": f"Security_{uid}",
        "trainer_name": "SecLead",
        "certification_name": "OWASP Cert",
    }, follow_redirects=True).status_code == 200
    with app.app_context():
        prog_id = TrainingProgram.query.filter_by(title=f"Security_{uid}").first().id

    assert client.post("/enterprise/training/assign", data={
        "program_id": str(prog_id),
        "employee_id": str(emp_id),
    }, follow_redirects=True).status_code == 200
    with app.app_context():
        assign_id = TrainingAssignment.query.filter_by(program_id=prog_id, employee_id=emp_id).first().id

    _login_user(client, emp_uid)
    assert client.post(f"/enterprise/training/assignments/{assign_id}/complete", follow_redirects=True).status_code == 200
    with app.app_context():
        assert _db.session.get(TrainingAssignment, assign_id).status == "Completed"

    # Lifecycle Promotion updates designation while preserving Employee row
    _login_user(client, adm_id)
    assert client.post("/enterprise/lifecycle", data={
        "employee_id": str(emp_id),
        "event_type": "Promotion",
        "effective_date": "2026-12-15",
        "new_role": "Lead Engineer",
        "notes": "Annual promotion",
    }, follow_redirects=True).status_code == 200
    with app.app_context():
        ev_id = EmployeeLifecycleEvent.query.filter_by(employee_id=emp_id, event_type="Promotion").first().id

    assert client.post(f"/enterprise/lifecycle/{ev_id}/status", data={"status": "Approved"}, follow_redirects=True).status_code == 200
    with app.app_context():
        emp_after = _db.session.get(Employee, emp_id)
        assert emp_after is not None
        assert emp_after.designation == "Lead Engineer"


def test_05_assets_helpdesk_and_knowledge_base(app, db):
    client = app.test_client()
    with app.app_context():
        _, adm_id, emp_uid, emp_id, uid = _create_actors()

    _login_user(client, adm_id)
    assert client.post("/enterprise/assets", data={
        "asset_tag": f"LAP-{uid}",
        "name": "ThinkPad T14",
        "category": "Laptop",
    }, follow_redirects=True).status_code == 200
    with app.app_context():
        asset_id = AssetItem.query.filter_by(asset_tag=f"LAP-{uid}").first().id

    assert client.post(f"/enterprise/assets/{asset_id}/assign", data={"employee_id": str(emp_id)}, follow_redirects=True).status_code == 200
    assert client.post("/enterprise/knowledge-base", data={
        "title": f"Leave Guide {uid}",
        "category": "HR Policy",
        "content": "Apply leave via Leave Requests.",
        "visibility": "all",
    }, follow_redirects=True).status_code == 200

    # Employee opens helpdesk ticket & reads KB
    _login_user(client, emp_uid)
    assert client.post("/enterprise/helpdesk", data={
        "category": "IT / Access",
        "priority": "High",
        "subject": f"VPN Issue {uid}",
        "description": "Cannot connect to VPN",
    }, follow_redirects=True).status_code == 200
    kb_resp = client.get(f"/enterprise/knowledge-base?q={uid}")
    assert kb_resp.status_code == 200
    assert f"Leave Guide {uid}".encode() in kb_resp.data

    with app.app_context():
        tkt_id = HelpDeskTicket.query.filter_by(subject=f"VPN Issue {uid}").first().id

    _login_user(client, adm_id)
    assert client.post(f"/enterprise/helpdesk/{tkt_id}/update", data={"status": "Resolved"}, follow_redirects=True).status_code == 200
    with app.app_context():
        assert _db.session.get(HelpDeskTicket, tkt_id).status == "Resolved"
        assert _db.session.get(AssetItem, asset_id).assigned_to_id == emp_id
