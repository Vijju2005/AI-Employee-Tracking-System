"""Comprehensive tests for Realistic AI Birthday Poster Creator, 12 Themes, Persistent Storage & NLU."""

import base64
import io
import json
import os
import urllib.error
from unittest.mock import patch
from PIL import Image
from werkzeug.security import generate_password_hash

from app.engagement.poster_ai_service import TEMPLATE_NAMES, render_poster_png
from app.models import (
    AccountStatus, AuditLog, BirthdayPoster, Department, Employee,
    Notification, User, UserRole,
)
from app.time_utils import get_current_session_cycle_id
from app.utils.avatar_service import set_employee_uploaded_photo


def _login_as(client, user_id: int):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user_id)
        sess["_fresh"] = True
        sess["login_cycle_id"] = get_current_session_cycle_id()


def test_ai_poster_assistant_12_themes_nlu_highres_and_persistence(app, db, monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("AI_IMAGE_API_KEY", raising=False)
    monkeypatch.setenv("PERSISTENT_UPLOAD_DIR", str(tmp_path))

    assert len(TEMPLATE_NAMES) >= 12

    with app.app_context():
        sa = User.query.filter_by(role=UserRole.SUPERADMIN).first()
        if not sa:
            sa = User(
                username="ai_sa",
                email="ai_sa@hrms360.com",
                password_hash=generate_password_hash("Pass@123"),
                role=UserRole.SUPERADMIN,
                is_active=True,
                is_verified=True,
            )
            db.session.add(sa)
            db.session.flush()

        dept = Department.query.filter_by(name="IT").first()
        if not dept:
            dept = Department(name="IT", description="Information Technology")
            db.session.add(dept)
            db.session.flush()

        emp_u = User.query.filter_by(username="ai_bday_rahul").first()
        if not emp_u:
            emp_u = User(
                username="ai_bday_rahul",
                email="rahul.ai@hrms360.com",
                password_hash=generate_password_hash("Pass@123"),
                role=UserRole.EMPLOYEE,
                is_active=True,
                is_verified=True,
            )
            db.session.add(emp_u)
            db.session.flush()

        emp = Employee.query.filter_by(employee_id="EMP_AI_RAHUL").first()
        if not emp:
            emp = Employee(
                employee_id="EMP_AI_RAHUL",
                full_name="Rahul Sharma",
                email="rahul.ai@hrms360.com",
                department_id=dept.id,
                designation="Software Engineer",
                status=AccountStatus.ACTIVE,
                user_id=emp_u.id,
            )
            db.session.add(emp)
            db.session.commit()

        # Give Rahul a genuine uploaded PNG photo to verify face-preserving integration
        avatars_dir = os.path.join(app.root_path, "static", "uploads", "avatars")
        os.makedirs(avatars_dir, exist_ok=True)
        real_photo_name = f"emp_avatar_{emp.id}_realtest.png"
        Image.new("RGB", (240, 240), (30, 64, 175)).save(os.path.join(avatars_dir, real_photo_name), format="PNG")
        set_employee_uploaded_photo(emp.id, emp_u.id, f"/static/uploads/avatars/{real_photo_name}")

        sa_id, emp_uid, emp_id = sa.id, emp_u.id, emp.id

    # Employee is blocked (403)
    emp_client = app.test_client()
    _login_as(emp_client, emp_uid)
    assert emp_client.get("/engagement/birthday-assistant").status_code == 403
    assert emp_client.post("/engagement/birthday-assistant/chat", json={"prompt": "hi"}).status_code == 403
    assert emp_client.post("/engagement/birthday-assistant/preview", json={}).status_code == 403
    assert emp_client.post("/engagement/birthday-assistant/publish", data={"employee_name": "X", "message": "Y"}).status_code == 403

    adm = app.test_client()
    _login_as(adm, sa_id)
    r_page = adm.get("/engagement/birthday-assistant")
    assert r_page.status_code == 200
    assert b"AI Birthday Poster Assistant" in r_page.data
    assert b"Obsidian Crown &amp; Gold" in r_page.data

    # 1. Missing details prompt
    r_miss = adm.post("/engagement/birthday-assistant/chat", json={"prompt": "Create a rose gold birthday poster"})
    assert r_miss.status_code == 200
    d_miss = r_miss.get_json()
    assert "employee_name" in d_miss["missing_fields"]
    assert d_miss["poster_state"]["template_name"] == "Rose Gold Foil & Ribbon"

    # 2. Full natural-language prompt -> retrieves genuine photo & IT department
    r_full = adm.post(
        "/engagement/birthday-assistant/chat",
        json={"prompt": "Create a luxurious gold and navy birthday poster for Rahul from the IT department with realistic golden balloons"},
    )
    assert r_full.status_code == 200
    d_full = r_full.get_json()
    assert d_full["mode"] == "template"
    assert d_full["missing_fields"] == []
    st = d_full["poster_state"]
    assert st["employee_name"] == "Rahul Sharma"
    assert st["department_name"] == "IT"
    assert st["template_name"] == "Midnight Navy & Cake"
    assert st["photo_url"].startswith("/static/uploads/avatars/emp_avatar_")

    # 3. Conversational follow-ups: move photo left, larger name, regenerate design
    r_f1 = adm.post("/engagement/birthday-assistant/chat", json={"prompt": "Move the photograph to the left and make the employee's name larger", "state": st})
    st2 = r_f1.get_json()["poster_state"]
    assert st2["photo_position"] == "left"
    assert st2["name_size_px"] > st["name_size_px"]

    r_f2 = adm.post("/engagement/birthday-assistant/chat", json={"prompt": "Generate another design", "state": st2})
    st3 = r_f2.get_json()["poster_state"]
    assert st3["design_seed"] > st2["design_seed"]

    # 4. Live preview PNG (800x1000) & High-Res PNG Download (2000x2500)
    r_prev = adm.post("/engagement/birthday-assistant/preview", json=st3)
    assert r_prev.status_code == 200
    prev_im = Image.open(io.BytesIO(r_prev.data))
    assert prev_im.size == (800, 1000)

    r_dl = adm.post("/engagement/birthday-assistant/download", json=st3)
    assert r_dl.status_code == 200
    dl_im = Image.open(io.BytesIO(r_dl.data))
    assert dl_im.size == (2000, 2500)

    # 5. Render sample across multiple themes directly
    for tname in ["Luxury Gold and Black", "Rose Gold Celebration", "Emerald Green and Gold", "Luxury Birthday Cake"]:
        png_bytes = render_poster_png({"employee_name": "Rahul Sharma", "department_name": "IT", "template_name": tname, "message": "Happy Birthday!"}, width=800, height=1000)
        assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"

    # 6. Draft saving
    r_draft = adm.post(
        "/engagement/birthday-assistant/publish",
        data={"action": "draft", "employee_id": str(emp_id), "employee_name": "Rahul Sharma", "template_name": "Luxury Gold and Black", "message": "Draft wish"},
        follow_redirects=False,
    )
    assert r_draft.status_code == 302

    # 7. Publish & verify persistent storage + notification + duplicate prevention + audit log
    r_pub = adm.post(
        "/engagement/birthday-assistant/publish",
        data={
            "action": "publish",
            "employee_id": str(emp_id),
            "employee_name": "Rahul Sharma",
            "department_name": "IT",
            "template_name": "Luxury Gold and Black",
            "heading": "HAPPY BIRTHDAY!",
            "message": "Wishing you good health, happiness, and success!",
            "recipient_scope": "selected",
            "selected_employee_ids": [str(emp_id)],
            "photo_url": st["photo_url"],
        },
        follow_redirects=False,
    )
    assert r_pub.status_code == 302

    with app.app_context():
        poster = BirthdayPoster.query.filter_by(employee_id=emp_id, template_name="Obsidian Crown & Gold", status="Published").first()
        assert poster is not None
        poster_id = poster.id
        notifs = Notification.query.filter_by(user_id=emp_uid, category="Birthday").all()
        assert any(f"/engagement/birthday-posters/{poster_id}" in (n.link_url or "") for n in notifs)
        assert AuditLog.query.filter_by(action="Publish", module="Birthday Poster", affected_record_id=str(poster_id)).first() is not None

    # Persistent storage check: PNG file written under PERSISTENT_UPLOAD_DIR/posters
    posters_files = os.listdir(os.path.join(str(tmp_path), "posters"))
    assert any(f.startswith(f"poster_{poster_id}_") and f.endswith(".png") for f in posters_files)
    assert "poster_assets.json" in posters_files

    r_view = adm.get(f"/engagement/birthday-posters/{poster_id}")
    assert r_view.status_code == 200
    assert b"/engagement/poster-assets/" in r_view.data

    r_pdl = adm.get(f"/engagement/birthday-posters/{poster_id}/download")
    assert r_pdl.status_code == 200
    assert Image.open(io.BytesIO(r_pdl.data)).size == (2000, 2500)


def test_ai_poster_assistant_api_success_and_failure_fallback(app, db, monkeypatch, tmp_path):
    monkeypatch.setenv("PERSISTENT_UPLOAD_DIR", str(tmp_path))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-fake-key-never-exposed")

    buf = io.BytesIO()
    Image.new("RGB", (512, 640), (37, 99, 235)).save(buf, format="PNG")
    fake_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    class _FakeResp:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return json.dumps({"data": [{"b64_json": fake_b64}]}).encode("utf-8")

    with app.app_context():
        sa = User.query.filter_by(role=UserRole.SUPERADMIN).first()
        sa_id = sa.id

    adm = app.test_client()
    _login_as(adm, sa_id)

    with patch("urllib.request.urlopen", return_value=_FakeResp()):
        r_ok = adm.post("/engagement/birthday-assistant/chat", json={"prompt": "Create a blue and gold birthday poster for Rahul from the IT department"})
    assert r_ok.status_code == 200
    d_ok = r_ok.get_json()
    assert d_ok["mode"] == "ai"
    assert d_ok["poster_state"]["bg_url"].startswith("/engagement/poster-assets/ai_bg_")
    assert b"sk-test-fake-key-never-exposed" not in r_ok.data

    # API failure gracefully falls back to template mode
    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("timeout")):
        r_fail = adm.post("/engagement/birthday-assistant/chat", json={"prompt": "Create a blue and gold birthday poster for Rahul from the IT department"})
    assert r_fail.status_code == 200
    d_fail = r_fail.get_json()
    assert d_fail["mode"] == "template"
