"""Tests for Super Admin Login History, System Settings, Database & Backup, and Audit Logs."""

import io
import json
from werkzeug.security import generate_password_hash
from app.models import AuditLog, DatabaseBackupLog, LoginHistory, SystemSetting, User, UserRole


def _ensure_superadmin(app, db):
    with app.app_context():
        sa = User.query.filter_by(username="sa_enterprise_test").first()
        if not sa:
            sa = User(
                username="sa_enterprise_test",
                email="sa_ent@hrms360.com",
                password_hash=generate_password_hash("StrongPass@123"),
                role=UserRole.SUPERADMIN,
                is_active=True,
                is_verified=True,
            )
            db.session.add(sa)
            db.session.commit()
        return sa.id


def _login_as(client, user_id):
    from app.time_utils import get_current_session_cycle_id
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user_id)
        sess["_fresh"] = True
        sess["login_cycle_id"] = get_current_session_cycle_id()


def test_login_history_records_success_failed_and_logout(app, db):
    client = app.test_client()
    client.get("/auth/logout")
    with app.app_context():
        u = User.query.filter_by(username="lh_test_user").first()
        if not u:
            u = User(
                username="lh_test_user",
                email="lh_test@hrms360.com",
                password_hash=generate_password_hash("ValidPass@123"),
                role=UserRole.EMPLOYEE,
                is_active=True,
                is_verified=True,
            )
            db.session.add(u)
            db.session.commit()

    # Failed login
    from app.utils.audit_service import record_login, record_logout
    with app.test_request_context("/auth/login", method="POST"):
        record_login(user=None, status="Failed", username_attempted="lh_test_user")
    with app.app_context():
        failed = LoginHistory.query.filter_by(username="lh_test_user", status="Failed").first()
        assert failed is not None

    # Successful login + logout
    with app.test_request_context("/auth/login", method="POST"):
        u_obj = User.query.filter_by(username="lh_test_user").first()
        record_login(user=u_obj, status="Success")
        record_logout(status="Logged Out")
    with app.app_context():
        logged_out = LoginHistory.query.filter_by(username="lh_test_user", status="Logged Out").first()
        assert logged_out is not None
        assert logged_out.logout_at is not None
        assert logged_out.session_duration_seconds is not None


def test_superadmin_settings_persistence_and_audit_log(app, db):
    client = app.test_client()
    sa_id = _ensure_superadmin(app, db)
    _login_as(client, sa_id)

    resp = client.post("/superadmin/settings", data={
        "company_name": "HRMS360 Enterprise",
        "default_timezone": "UTC",
        "currency": "USD",
        "min_password_length": "10",
    }, follow_redirects=True)
    assert resp.status_code == 200
    assert b"System settings saved successfully" in resp.data

    with app.app_context():
        row = SystemSetting.query.filter_by(setting_key="company_name").first()
        assert row is not None
        assert row.setting_value == "HRMS360 Enterprise"
        audit = AuditLog.query.filter_by(module="System Settings", action="Update").first()
        assert audit is not None


def test_superadmin_database_backup_and_restore_validation(app, db):
    client = app.test_client()
    sa_id = _ensure_superadmin(app, db)
    _login_as(client, sa_id)

    resp = client.post("/superadmin/database/backup", follow_redirects=True)
    assert resp.status_code == 200
    assert b"created successfully" in resp.data

    with app.app_context():
        b = DatabaseBackupLog.query.filter_by(status="Success").order_by(DatabaseBackupLog.id.desc()).first()
        assert b is not None
        b_id = b.id

    dl = client.get(f"/superadmin/database/backup/{b_id}/download")
    assert dl.status_code == 200

    # Restore validation
    valid_json = json.dumps({"dialect": "sqlite", "tables": {"users": []}}).encode("utf-8")
    res = client.post("/superadmin/database/restore", data={
        "confirm_restore": "1",
        "backup_file": (io.BytesIO(valid_json), "test_backup.json"),
    }, content_type="multipart/form-data", follow_redirects=True)
    assert res.status_code == 200
    assert b"validated and restore logged successfully" in res.data


def test_superadmin_audit_logs_and_login_history_csv_export(app, db):
    client = app.test_client()
    sa_id = _ensure_superadmin(app, db)
    _login_as(client, sa_id)

    r1 = client.get("/superadmin/audit-logs?export=csv")
    assert r1.status_code == 200
    assert b"Audit ID" in r1.data

    r2 = client.get("/superadmin/login-history?export=csv")
    assert r2.status_code == 200
    assert b"Employee Code" in r2.data
