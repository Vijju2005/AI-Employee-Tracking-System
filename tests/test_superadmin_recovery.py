"""Tests for one-time Super Admin recovery endpoint."""

from werkzeug.security import generate_password_hash
import app.auth.routes as auth_routes
from app.models import User, UserRole


class TestSuperAdminRecovery:
    def test_recovery_disabled_without_env_secret(self, app, db, monkeypatch):
        monkeypatch.delenv("SUPERADMIN_RECOVERY_SECRET", raising=False)
        auth_routes._SUPERADMIN_RECOVERY_USED = False
        client = app.test_client()
        r = client.post("/auth/superadmin-recover", headers={"X-Recovery-Secret": "anything"})
        assert r.status_code == 404

    def test_recovery_rejects_wrong_secret(self, app, db, monkeypatch):
        monkeypatch.setenv("SUPERADMIN_RECOVERY_SECRET", "SuperSecretRecoveryKey123456!")
        auth_routes._SUPERADMIN_RECOVERY_USED = False
        client = app.test_client()
        r = client.post("/auth/superadmin-recover", headers={"X-Recovery-Secret": "wrong-secret"})
        assert r.status_code == 403

    def test_recovery_one_time_reset_and_login(self, app, db, monkeypatch):
        secret = "SuperSecretRecoveryKey123456!"
        monkeypatch.setenv("SUPERADMIN_RECOVERY_SECRET", secret)
        auth_routes._SUPERADMIN_RECOVERY_USED = False

        with app.app_context():
            sa = User.query.filter_by(role=UserRole.SUPERADMIN).first()
            if not sa:
                sa = User(
                    username="sa_rec_test",
                    email="sa_rec@hrms360.local",
                    password_hash=generate_password_hash("OldPassword123!"),
                    role=UserRole.SUPERADMIN,
                    is_active=True,
                    is_verified=True,
                )
                db.session.add(sa)
                db.session.commit()

        client = app.test_client()
        r1 = client.post("/auth/superadmin-recover", headers={"X-Recovery-Secret": secret})
        assert r1.status_code == 200
        data = r1.get_json()
        assert data["status"] == "ok"
        temp_pw = data["temporary_password"]
        username = data["username"]

        # Second attempt must be disabled (404)
        r2 = client.post("/auth/superadmin-recover", headers={"X-Recovery-Secret": secret})
        assert r2.status_code == 404

        # Login with the new temporary password must succeed
        r_login = client.post("/auth/login", data={"identifier": username, "password": temp_pw}, follow_redirects=True)
        assert r_login.status_code == 200
        assert b"Super Admin" in r_login.data or b"SaaS Hub" in r_login.data
