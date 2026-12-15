"""Comprehensive tests for the 20-Template Birthday Poster Design Gallery & Studio."""

from __future__ import annotations

import io
import uuid
import pytest
from PIL import Image
from werkzeug.security import generate_password_hash

from app.engagement.poster_ai_service import (
    POSTER_TEMPLATES,
    TEMPLATE_BY_ID,
    THEME_ALIASES,
    get_poster_assets,
    get_template_catalog,
    load_gallery_prefs,
    render_poster_png,
    render_template_thumbnail,
    resolve_theme_name,
)
from app.extensions import db as _db
from app.models import BirthdayPoster, Department, Employee, Notification, User, UserRole
from app.time_utils import get_current_session_cycle_id


def _login_user(client, user_id: int):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user_id)
        sess["_fresh"] = True
        sess["login_cycle_id"] = get_current_session_cycle_id()


def _setup_actors():
    uid = uuid.uuid4().hex[:6]
    dept = Department(name=f"Engineering_{uid}")
    _db.session.add(dept)
    _db.session.flush()

    admin_user = User(
        username=f"hr_studio_{uid}",
        email=f"hr_studio_{uid}@example.com",
        password_hash=generate_password_hash("StrongPass123!"),
        role=UserRole.ADMIN,
        is_active=True,
        is_verified=True,
    )
    emp_user = User(
        username=f"emp_studio_{uid}",
        email=f"emp_studio_{uid}@example.com",
        password_hash=generate_password_hash("StrongPass123!"),
        role=UserRole.EMPLOYEE,
        is_active=True,
        is_verified=True,
    )
    _db.session.add_all([admin_user, emp_user])
    _db.session.flush()

    emp = Employee(
        employee_id=f"EMP{uid.upper()}",
        full_name="Ananya Sharma",
        email=f"ananya_{uid}@example.com",
        department_id=dept.id,
        designation="Senior Engineer",
        user_id=emp_user.id,
    )
    _db.session.add(emp)
    _db.session.commit()
    return admin_user.id, emp_user.id, emp.id, emp.full_name, dept.id, dept.name


def test_01_all_20_templates_configured_and_unique():
    assert len(POSTER_TEMPLATES) == 20
    assert len(TEMPLATE_BY_ID) == 20
    expected_ids = {f"{i:02d}" for i in range(1, 21)}
    assert set(TEMPLATE_BY_ID.keys()) == expected_ids

    catalog = get_template_catalog()
    assert len(catalog) == 20
    for item in catalog:
        assert item["category"] in {"Corporate", "Luxury", "Floral", "Colorful", "Minimal", "Modern", "Premium"}
        assert len(item["decor_items"]) >= 2
        png = render_template_thumbnail(item["id"])
        im = Image.open(io.BytesIO(png))
        assert im.size == (320, 400)


def test_02_backward_compatible_theme_aliases():
    for old_name in THEME_ALIASES:
        resolved = resolve_theme_name(old_name)
        assert resolved in POSTER_TEMPLATES
    assert resolve_theme_name("01") == "Obsidian Crown & Gold"
    assert resolve_theme_name("20") == "Crimson Velvet & Gold Roses"


def test_03_gallery_access_and_20_cards_rendered(app):
    client = app.test_client()
    with app.app_context():
        admin_id, emp_uid, emp_id, _, _, _ = _setup_actors()

    _login_user(client, emp_uid)
    resp_emp = client.get("/engagement/birthday-gallery")
    assert resp_emp.status_code == 403

    _login_user(client, admin_id)
    resp = client.get(f"/engagement/birthday-gallery?employee_id={emp_id}")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    for tpl_name in POSTER_TEMPLATES:
        assert tpl_name in html or tpl_name.replace("&", "&amp;") in html

    thumb_resp = client.get("/engagement/birthday-gallery/thumb/05")
    assert thumb_resp.status_code == 200
    assert thumb_resp.mimetype == "image/png"


def test_04_favourite_toggle_and_recently_used(app, monkeypatch, tmp_path):
    monkeypatch.setenv("PERSISTENT_UPLOAD_DIR", str(tmp_path))
    client = app.test_client()
    with app.app_context():
        admin_id, _, _, _, _, _ = _setup_actors()

    _login_user(client, admin_id)
    fav_resp = client.post("/engagement/birthday-gallery/favourite", json={"template_id": "11"})
    assert fav_resp.status_code == 200
    assert "11" in fav_resp.get_json()["favourites"]

    # Toggle again removes it cleanly
    fav_resp2 = client.post("/engagement/birthday-gallery/favourite", json={"template_id": "11"})
    assert fav_resp2.status_code == 200
    assert "11" not in fav_resp2.get_json()["favourites"]

    studio_resp = client.get("/engagement/birthday-assistant?template_id=15")
    assert studio_resp.status_code == 200
    assert "Royal Purple &amp; Gold Crown" in studio_resp.get_data(as_text=True)

    with app.app_context():
        prefs = load_gallery_prefs()
        assert prefs["recently_used"][0] == "15"


def test_05_full_layer_editing_preview_and_2000x2500_export(app):
    client = app.test_client()
    with app.app_context():
        admin_id, _, emp_id, emp_name, _, _ = _setup_actors()

    _login_user(client, admin_id)
    payload = {
        "template_id": "15",
        "employee_id": emp_id,
        "employee_name": emp_name,
        "department_name": "Engineering",
        "heading": "CELEBRATING YOU!",
        "message": "Happy Birthday! Wishing you a fantastic year ahead.",
        "company_name": "HRMS360",
        "sender_name": "HR Team",
        "font_family": "serif",
        "text_bold": True,
        "text_italic": True,
        "text_align": "left",
        "name_size_px": 108,
        "heading_size_px": 104,
        "body_size_px": 48,
        "line_spacing": 1.45,
        "photo_position": "left",
        "photo_shape": "rounded",
        "photo_zoom": 1.25,
        "photo_size": 1.15,
        "photo_offset_x": 20,
        "photo_offset_y": -10,
        "show_heading": True,
        "show_photo": True,
        "show_name": True,
        "show_department": True,
        "show_message": True,
        "show_decorations": True,
        "show_footer": True,
        "active_decors": ["crown", "balloons_left", "gift_box", "ribbon_banner"],
        "decor_scale": 1.1,
    }
    prev_resp = client.post("/engagement/birthday-assistant/preview", json=payload)
    assert prev_resp.status_code == 200
    im_prev = Image.open(io.BytesIO(prev_resp.data))
    assert im_prev.size == (800, 1000)

    dl_resp = client.post("/engagement/birthday-assistant/download", json=payload)
    assert dl_resp.status_code == 200
    im_dl = Image.open(io.BytesIO(dl_resp.data))
    assert im_dl.size == (2000, 2500)


def test_06_draft_save_reopen_publish_and_dedup_notifications(app):
    client = app.test_client()
    with app.app_context():
        admin_id, emp_uid, emp_id, emp_name, _, dept_name = _setup_actors()

    _login_user(client, admin_id)
    draft_resp = client.post("/engagement/birthday-assistant/publish", json={
        "action": "draft",
        "template_id": "10",
        "employee_id": emp_id,
        "employee_name": emp_name,
        "department_name": dept_name,
        "heading": "HAPPY BIRTHDAY!",
        "message": "Draft greeting message",
        "recipient_scope": "individual",
        "active_decors": ["balloons_left", "gift_box", "ribbon_banner"],
    })
    assert draft_resp.status_code == 200
    poster_id = draft_resp.get_json()["poster_id"]

    reopen_resp = client.get(f"/engagement/birthday-assistant?draft_id={poster_id}")
    assert reopen_resp.status_code == 200
    assert f"Editing Draft #{poster_id}" in reopen_resp.get_data(as_text=True)

    pub_resp = client.post("/engagement/birthday-assistant/publish", json={
        "action": "publish",
        "draft_id": poster_id,
        "template_id": "10",
        "employee_id": emp_id,
        "employee_name": emp_name,
        "department_name": dept_name,
        "heading": "HAPPY BIRTHDAY!",
        "message": "Updated final greeting message!",
        "recipient_scope": "individual",
        "active_decors": ["balloons_left", "gift_box", "ribbon_banner", "sparkles"],
    })
    assert pub_resp.status_code == 200
    assert pub_resp.get_json()["poster_id"] == poster_id
    assert pub_resp.get_json()["notified_count"] == 1

    with app.app_context():
        p = _db.session.get(BirthdayPoster, poster_id)
        assert p.status == "Published"
        assert p.message == "Updated final greeting message!"
        assets = get_poster_assets(poster_id)
        assert assets.get("template_id") == "10"
        assert "sparkles" in assets.get("active_decors", [])
        notifs = Notification.query.filter_by(user_id=emp_uid, category="Birthday").all()
        assert len(notifs) == 1


def test_07_employee_photo_upload_validation_and_frames(app, monkeypatch, tmp_path):
    monkeypatch.setenv("PERSISTENT_UPLOAD_DIR", str(tmp_path))
    client = app.test_client()
    with app.app_context():
        admin_id, emp_uid, emp_id, emp_name, _, dept_name = _setup_actors()

    # Create a real 300x300 PNG in memory
    img_buf = io.BytesIO()
    Image.new("RGB", (300, 300), color=(37, 99, 235)).save(img_buf, format="PNG")
    valid_png = img_buf.getvalue()

    # Employee role blocked (403)
    _login_user(client, emp_uid)
    r_unauth = client.post("/engagement/birthday-assistant/upload-photo", data={"photo": (io.BytesIO(valid_png), "face.png")}, content_type="multipart/form-data")
    assert r_unauth.status_code == 403

    _login_user(client, admin_id)
    # Invalid extension
    r_bad_ext = client.post("/engagement/birthday-assistant/upload-photo", data={"photo": (io.BytesIO(b"hello"), "notes.txt")}, content_type="multipart/form-data")
    assert r_bad_ext.status_code == 400

    # Oversized > 5MB
    r_big = client.post("/engagement/birthday-assistant/upload-photo", data={"photo": (io.BytesIO(b"0" * (5 * 1024 * 1024 + 10)), "big.png")}, content_type="multipart/form-data")
    assert r_big.status_code == 400

    # Valid photo upload
    r_ok = client.post("/engagement/birthday-assistant/upload-photo", data={"photo": (io.BytesIO(valid_png), "portrait.png")}, content_type="multipart/form-data")
    assert r_ok.status_code == 200
    photo_url = r_ok.get_json()["photo_url"]
    assert photo_url.startswith("/engagement/poster-assets/emp_photo_")

    # Render circle, square, and rounded frames at 2000x2500
    with app.app_context():
        for shape in ("circle", "square", "rounded"):
            png = render_poster_png({
                "template_id": "03",
                "employee_id": emp_id,
                "employee_name": emp_name,
                "department_name": dept_name,
                "photo_url": photo_url,
                "photo_shape": shape,
                "photo_zoom": 1.2,
                "message": "Happy Birthday!",
            }, width=2000, height=2500)
            assert Image.open(io.BytesIO(png)).size == (2000, 2500)


def test_08_company_branding_autoload_logo_and_positions(app, monkeypatch, tmp_path):
    from app.models import SystemSetting
    monkeypatch.setenv("PERSISTENT_UPLOAD_DIR", str(tmp_path))
    client = app.test_client()
    with app.app_context():
        admin_id, emp_uid, emp_id, emp_name, _, dept_name = _setup_actors()
        row = SystemSetting.query.filter_by(setting_key="company_name").first()
        if not row:
            row = SystemSetting(category="company", setting_key="company_name", setting_value="Acme Global Corp")
            _db.session.add(row)
        else:
            row.setting_value = "Acme Global Corp"
        _db.session.commit()

    # Employee blocked from studio
    _login_user(client, emp_uid)
    assert client.get("/engagement/birthday-assistant").status_code == 403

    _login_user(client, admin_id)
    studio_html = client.get("/engagement/birthday-assistant").get_data(as_text=True)
    assert "Acme Global Corp" in studio_html

    # Upload company logo
    logo_buf = io.BytesIO()
    Image.new("RGBA", (200, 80), color=(212, 175, 55, 255)).save(logo_buf, format="PNG")
    r_logo = client.post("/engagement/birthday-assistant/upload-logo", data={"logo": (io.BytesIO(logo_buf.getvalue()), "logo.png")}, content_type="multipart/form-data")
    assert r_logo.status_code == 200
    logo_url = r_logo.get_json()["logo_url"]
    assert logo_url.startswith("/engagement/poster-assets/comp_logo_")

    # Render across all 5 branding positions with temporary company override
    with app.app_context():
        for bpos in ("top_center", "bottom_center", "bottom_left", "bottom_right", "custom"):
            png = render_poster_png({
                "template_id": "02",
                "employee_name": emp_name,
                "department_name": dept_name,
                "company_name": "Acme Temporary Poster Brand",
                "logo_url": logo_url,
                "branding_position": bpos,
                "branding_offset_x": 40,
                "branding_offset_y": 80,
                "company_font": "serif",
                "company_font_size": 36,
                "logo_size": 1.2,
                "message": "Happy Birthday!",
            }, width=800, height=1000)
            assert Image.open(io.BytesIO(png)).size == (800, 1000)

        # Master SystemSetting remains unchanged
        assert SystemSetting.query.filter_by(setting_key="company_name").first().setting_value == "Acme Global Corp"
