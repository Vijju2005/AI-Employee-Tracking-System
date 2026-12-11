"""Tests for hardened persistent, rate-limited Super Admin recovery endpoint."""

from werkzeug.security import generate_password_hash
from app.models import User, UserRole, RecoveryState, RecoveryAttempt


class TestSuperAdminRecovery:
    def _reset_recovery_tables(self, app, db):
        with app.app_context():
            RecoveryState.query.delete()
            RecoveryAttempt.query.delete()
            db.session.commit()

    def test_recovery_disabled_without_env_secret(self, app, db, monkeypatch):
        self._reset_recovery_tables(app, db)
        monkeypatch.delenv("SUPERADMIN_RECOVERY_SECRET", raising=False)
        client = app.test_client()
        r = client.post("/auth/superadmin-recover", headers={"X-Recovery-Secret": "anything"})
        assert r.status_code == 404

    def test_recovery_rejects_body_secret_and_rate_limits(self, app, db, monkeypatch):
        self._reset_recovery_tables(app, db)
        monkeypatch.setenv("SUPERADMIN_RECOVERY_SECRET", "SuperSecretRecoveryKey123456!")
        client = app.test_client()

        # Secret in JSON body (no header) must be rejected with JSON 403
        for _ in range(5):
            r = client.post("/auth/superadmin-recover", json={"secret": "SuperSecretRecoveryKey123456!"})
            assert r.status_code == 403
            assert r.get_json() == {"status": "error", "message": "Invalid or missing recovery secret."}

        # 6th attempt from same IP must be rate-limited (429)
        r_rl = client.post("/auth/superadmin-recover", headers={"X-Recovery-Secret": "SuperSecretRecoveryKey123456!"})
        assert r_rl.status_code == 429

    def test_recovery_refuses_multiple_superadmins(self, app, db, monkeypatch):
        self._reset_recovery_tables(app, db)
        secret = "SuperSecretRecoveryKey123456!"
        monkeypatch.setenv("SUPERADMIN_RECOVERY_SECRET", secret)

        with app.app_context():
            sa1 = User(username="sa_multi_1", email="sa1@hrms360.local", password_hash=generate_password_hash("Pass@1234"), role=UserRole.SUPERADMIN, is_active=True, is_verified=True)
            sa2 = User(username="sa_multi_2", email="sa2@hrms360.local", password_hash=generate_password_hash("Pass@1234"), role=UserRole.SUPERADMIN, is_active=True, is_verified=True)
            db.session.add_all([sa1, sa2])
            db.session.commit()

        client = app.test_client()
        r = client.post("/auth/superadmin-recover", headers={"X-Recovery-Secret": secret}, json={"new_password": "NewStrongPassword1!"})
        assert r.status_code == 409

        # Clean up extra superadmin
        with app.app_context():
            User.query.filter(User.username.in_(["sa_multi_1", "sa_multi_2"])).delete(synchronize_session=False)
            db.session.commit()

    def test_recovery_one_time_username_password_and_login(self, app, db, monkeypatch):
        self._reset_recovery_tables(app, db)
        secret = "SuperSecretRecoveryKey123456!"
        monkeypatch.setenv("SUPERADMIN_RECOVERY_SECRET", secret)

        with app.app_context():
            # Ensure exactly 1 SuperAdmin exists for this test
            User.query.filter_by(role=UserRole.SUPERADMIN).delete(synchronize_session=False)
            sa = User(
                username="sa_rec_old",
                email="sa_rec@hrms360.local",
                password_hash=generate_password_hash("OldPassword123!"),
                role=UserRole.SUPERADMIN,
                is_active=True,
                is_verified=True,
            )
            db.session.add(sa)
            db.session.commit()

        client = app.test_client()

        # Weak password rejected (400)
        r_weak = client.post("/auth/superadmin-recover", headers={"X-Recovery-Secret": secret}, json={"new_password": "weak"})
        assert r_weak.status_code == 400

        # Valid reset with new_username + new_password
        new_pw = "BrandNewStrongPass99!"
        r1 = client.post(
            "/auth/superadmin-recover",
            headers={"X-Recovery-Secret": secret},
            json={"new_username": "sa_rec_new", "new_password": new_pw},
        )
        assert r1.status_code == 200
        data = r1.get_json()
        assert data["username"] == "sa_rec_new"
        assert "temporary_password" not in data
        assert new_pw not in r1.get_data(as_text=True)

        # Persistent lock: second request returns 404
        r2 = client.post("/auth/superadmin-recover", headers={"X-Recovery-Secret": secret}, json={"new_password": new_pw})
        assert r2.status_code == 404

        # Login with new username & password succeeds
        r_login = client.post("/auth/login", data={"identifier": "sa_rec_new", "password": new_pw}, follow_redirects=True)
        assert r_login.status_code == 200
        assert b"Super Admin" in r_login.data or b"SaaS Hub" in r_login.data

    def test_recovery_rate_limit_ignores_spoofed_xff_behind_proxy(self, app, db, monkeypatch):
        self._reset_recovery_tables(app, db)
        secret = "SuperSecretRecoveryKey123456!"
        monkeypatch.setenv("SUPERADMIN_RECOVERY_SECRET", secret)
        client = app.test_client()

        # 5 failed attempts with spoofed left-side IP + real proxy-appended IP 203.0.113.50
        for i in range(5):
            r = client.post(
                "/auth/superadmin-recover",
                headers={
                    "X-Recovery-Secret": "wrong",
                    "X-Forwarded-For": f"10.0.0.{i+1}, 203.0.113.50",
                },
            )
            assert r.status_code == 403

        # 6th attempt changes spoofed left-side IP, keeps real client IP 203.0.113.50 -> still 429
        r_rl = client.post(
            "/auth/superadmin-recover",
            headers={
                "X-Recovery-Secret": secret,
                "X-Forwarded-For": "198.51.100.99, 203.0.113.50",
            },
        )
        assert r_rl.status_code == 429

    def test_recovery_tables_created_idempotently_on_existing_db(self, app, db):
        with app.app_context():
            RecoveryState.__table__.drop(db.engine, checkfirst=True)
            RecoveryAttempt.__table__.drop(db.engine, checkfirst=True)
            assert not db.inspect(db.engine).has_table("recovery_state")
            assert not db.inspect(db.engine).has_table("recovery_attempts")

            RecoveryState.__table__.create(db.engine, checkfirst=True)
            RecoveryAttempt.__table__.create(db.engine, checkfirst=True)
            # Calling a second time must be idempotent
            RecoveryState.__table__.create(db.engine, checkfirst=True)
            RecoveryAttempt.__table__.create(db.engine, checkfirst=True)

            assert db.inspect(db.engine).has_table("recovery_state")
            assert db.inspect(db.engine).has_table("recovery_attempts")

    def test_recovery_missing_superadmin_does_not_promote_admin(self, app, db, monkeypatch):
        self._reset_recovery_tables(app, db)
        secret = "SuperSecretRecoveryKey123456!"
        monkeypatch.setenv("SUPERADMIN_RECOVERY_SECRET", secret)

        with app.app_context():
            User.query.filter_by(role=UserRole.SUPERADMIN).delete(synchronize_session=False)
            User.query.filter(db.func.lower(User.username) == "superadmin").delete(synchronize_session=False)
            admin_u = User.query.filter_by(username="admin").first()
            if not admin_u:
                admin_u = User(username="admin", email="admin_only@hrms360.local", password_hash=generate_password_hash("AdminPass1!"), role=UserRole.ADMIN, is_active=True, is_verified=True)
                db.session.add(admin_u)
            else:
                admin_u.role = UserRole.ADMIN
            db.session.commit()

        client = app.test_client()
        r = client.post("/auth/superadmin-recover", headers={"X-Recovery-Secret": secret}, json={"new_password": "NewStrongPassword1!"})
        assert r.status_code == 404

        with app.app_context():
            admin_after = User.query.filter_by(username="admin").first()
            assert admin_after.role == UserRole.ADMIN

    def test_recovery_promotes_existing_superadmin_username_only(self, app, db, monkeypatch):
        self._reset_recovery_tables(app, db)
        secret = "SuperSecretRecoveryKey123456!"
        monkeypatch.setenv("SUPERADMIN_RECOVERY_SECRET", secret)

        with app.app_context():
            User.query.filter_by(role=UserRole.SUPERADMIN).delete(synchronize_session=False)
            User.query.filter(db.func.lower(User.username) == "superadmin").delete(synchronize_session=False)
            sa_u = User(username="superadmin", email="sa_only@hrms360.local", password_hash=generate_password_hash("OldPass1!"), role=UserRole.ADMIN, is_active=True, is_verified=True)
            db.session.add(sa_u)
            db.session.commit()

        client = app.test_client()
        r = client.post("/auth/superadmin-recover", headers={"X-Recovery-Secret": secret}, json={"new_password": "NewStrongPassword1!"})
        assert r.status_code == 200
        assert r.get_json()["username"] == "superadmin"

        with app.app_context():
            sa_after = User.query.filter_by(username="superadmin").first()
            assert sa_after.role == UserRole.SUPERADMIN
