"""Comprehensive tests for Permanent Employee Avatars & Profile Photo Persistence."""

from __future__ import annotations

import io
import os
import uuid
from PIL import Image
from werkzeug.security import generate_password_hash

from app.extensions import db as _db
from app.models import Department, Employee, User, UserRole
from app.time_utils import get_current_session_cycle_id
from app.utils.avatar_service import (
    AVATAR_FILENAMES,
    get_assigned_avatar_filename,
    get_employee_avatar_url,
    remove_employee_uploaded_photo,
    set_employee_uploaded_photo,
)


def _login_user(client, user_id: int):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user_id)
        sess["_fresh"] = True
        sess["login_cycle_id"] = get_current_session_cycle_id()


def test_01_all_12_svg_avatars_exist_and_serve_200(app):
    client = app.test_client()
    assert len(AVATAR_FILENAMES) == 12
    for fname in AVATAR_FILENAMES:
        resp = client.get(f"/static/img/avatars/{fname}")
        assert resp.status_code == 200
        assert b"<svg" in resp.data


def test_02_avatar_stable_across_refresh_edit_relogin_and_restart(app, db, monkeypatch, tmp_path):
    monkeypatch.setenv("PERSISTENT_UPLOAD_DIR", str(tmp_path))
    client = app.test_client()
    uid = uuid.uuid4().hex[:6]

    with app.app_context():
        dept = Department(name=f"AvDept_{uid}")
        _db.session.add(dept)
        _db.session.flush()
        adm = User(
            username=f"adm_av_{uid}",
            email=f"adm_av_{uid}@example.com",
            password_hash=generate_password_hash("StrongPass123!"),
            role=UserRole.ADMIN,
            is_active=True,
            is_verified=True,
        )
        eu = User(
            username=f"emp_av_{uid}",
            email=f"emp_av_{uid}@example.com",
            password_hash=generate_password_hash("StrongPass123!"),
            role=UserRole.EMPLOYEE,
            is_active=True,
            is_verified=True,
        )
        _db.session.add_all([adm, eu])
        _db.session.flush()
        emp = Employee(
            employee_id=f"AV{uid.upper()}",
            full_name=f"Maya Rao {uid}",
            email=f"maya_{uid}@example.com",
            department_id=dept.id,
            designation="Analyst",
            user_id=eu.id,
        )
        _db.session.add(emp)
        _db.session.commit()
        emp_id = emp.id
        adm_id = adm.id
        eu_id = eu.id
        first_avatar = get_employee_avatar_filename = get_assigned_avatar_filename(emp_id)
        first_url = get_employee_avatar_url(emp)
        assert first_url.endswith(first_avatar)

    # Refresh / Directory / Edit employee info -> avatar remains identical
    _login_user(client, adm_id)
    dir_resp = client.get("/employees/")
    assert dir_resp.status_code == 200
    assert first_avatar.encode() in dir_resp.data

    with app.app_context():
        emp_obj = _db.session.get(Employee, emp_id)
        emp_obj.designation = "Lead Analyst"
        _db.session.commit()
        assert get_employee_avatar_url(emp_obj) == first_url

    # Simulated restart (wipe employee_avatars.json) -> deterministic assignment restores same avatar
    reg_file = os.path.join(str(tmp_path), "employee_avatars.json")
    if os.path.exists(reg_file):
        os.remove(reg_file)
    with app.app_context():
        emp_obj = _db.session.get(Employee, emp_id)
        assert get_employee_avatar_url(emp_obj) == first_url

    # Logout & login -> avatar remains identical
    client.get("/auth/logout")
    _login_user(client, eu_id)
    prof_resp = client.get("/employees/profile")
    assert prof_resp.status_code == 200
    assert first_avatar.encode() in prof_resp.data


def test_03_uploaded_photo_priority_persistent_serve_and_restore(app, db, monkeypatch, tmp_path):
    monkeypatch.setenv("PERSISTENT_UPLOAD_DIR", str(tmp_path))
    client = app.test_client()
    uid = uuid.uuid4().hex[:6]

    with app.app_context():
        dept = Department(name=f"PhotoDept_{uid}")
        _db.session.add(dept)
        _db.session.flush()
        eu = User(
            username=f"emp_ph_{uid}",
            email=f"emp_ph_{uid}@example.com",
            password_hash=generate_password_hash("StrongPass123!"),
            role=UserRole.EMPLOYEE,
            is_active=True,
            is_verified=True,
        )
        _db.session.add(eu)
        _db.session.flush()
        emp = Employee(
            employee_id=f"PH{uid.upper()}",
            full_name=f"Neha Verma {uid}",
            email=f"neha_{uid}@example.com",
            department_id=dept.id,
            designation="Designer",
            user_id=eu.id,
        )
        _db.session.add(emp)
        _db.session.commit()
        emp_id = emp.id
        eu_id = eu.id
        orig_avatar_url = get_employee_avatar_url(emp)

    _login_user(client, eu_id)
    buf = io.BytesIO()
    Image.new("RGB", (120, 120), (37, 99, 235)).save(buf, format="PNG")
    buf.seek(0)
    up_resp = client.post("/employees/profile/update", data={
        "phone": "9999988888",
        "avatar": (buf, "me.png"),
    }, content_type="multipart/form-data", follow_redirects=True)
    assert up_resp.status_code == 200

    with app.app_context():
        emp_obj = _db.session.get(Employee, emp_id)
        uploaded_url = get_employee_avatar_url(emp_obj)
        assert uploaded_url.startswith("/employees/avatars/avatar_")

    # Uploaded photo is served cleanly from persistent dir
    img_resp = client.get(uploaded_url)
    assert img_resp.status_code == 200
    assert img_resp.mimetype == "image/png"

    # Remove uploaded photo -> restores original illustrated avatar
    rm_resp = client.post("/employees/profile/photo/remove", follow_redirects=True)
    assert rm_resp.status_code == 200
    with app.app_context():
        emp_obj = _db.session.get(Employee, emp_id)
        assert get_employee_avatar_url(emp_obj) == orig_avatar_url

    # Missing file on disk falls back cleanly to illustrated avatar
    set_employee_uploaded_photo(emp_id, eu_id, "/employees/avatars/nonexistent_file.png")
    with app.app_context():
        emp_obj = _db.session.get(Employee, emp_id)
        assert get_employee_avatar_url(emp_obj) == orig_avatar_url
    remove_employee_uploaded_photo(emp_id, eu_id)
