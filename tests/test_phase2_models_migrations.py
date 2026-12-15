"""
Phase 2 Tests: Database Models & Safe Idempotent Migrations
"""

import os
import shutil
import sqlite3
from datetime import date, datetime, timezone
import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from app.models import (
    User, UserRole, Employee, Attendance, Break, BreakCategory,
    OfferLetter, BirthdayTemplate, BroadcastMessage
)


class TestPhase2ModelsAndMigrations:
    def test_01_break_description_column_and_500_char_limit(self, app, db):
        with app.app_context():
            u = User(
                username="p2_brk_u",
                email="p2_brk@hrms360.local",
                password_hash=generate_password_hash("Pass123!"),
                role=UserRole.EMPLOYEE,
                is_active=True,
                is_verified=True,
            )
            db.session.add(u)
            db.session.flush()
            emp = Employee(employee_id="P2-001", full_name="Phase2 Emp", email="p2_brk@hrms360.local", user_id=u.id)
            db.session.add(emp)
            db.session.flush()
            att = Attendance(employee_id=emp.id, date=date(2026, 12, 4), check_in=datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc).replace(tzinfo=None))
            db.session.add(att)
            db.session.flush()

            long_desc = "D" * 500
            brk = Break(
                attendance_id=att.id,
                employee_id=emp.id,
                category=BreakCategory.LUNCH,
                start_time=datetime(2026, 12, 4, 13, 0, tzinfo=timezone.utc).replace(tzinfo=None),
                description=long_desc,
            )
            db.session.add(brk)
            db.session.commit()

            fetched = db.session.get(Break, brk.id)
            assert fetched is not None
            assert len(fetched.description) == 500

    def test_02_new_tables_and_foreign_key_relationships(self, app, db):
        with app.app_context():
            inspector = inspect(db.engine)
            tables = set(inspector.get_table_names())
            assert {"offer_letters", "birthday_templates", "broadcast_messages"}.issubset(tables)

            issuer = User(
                username="p2_admin",
                email="p2_admin@hrms360.local",
                password_hash=generate_password_hash("Pass123!"),
                role=UserRole.ADMIN,
                is_active=True,
                is_verified=True,
            )
            db.session.add(issuer)
            db.session.flush()

            emp = Employee.query.filter_by(employee_id="P2-001").first()
            ol = OfferLetter(
                employee_id=emp.id,
                title="Software Engineer Offer",
                position="Software Engineer",
                department_name="Engineering",
                joining_date=date(2026, 12, 15),
                ctc_amount=1200000.0,
                status="issued",
                issued_by_id=issuer.id,
            )
            db.session.add(ol)

            # Global BirthdayTemplate (employee_id=None)
            bt_global = BirthdayTemplate(
                employee_id=None,
                title="Global Birthday Card",
                message="Happy Birthday {name}!",
                theme_color="#00C4D8",
                is_active=True,
                created_by_id=issuer.id,
            )
            db.session.add(bt_global)
            db.session.commit()

            assert ol.employee.id == emp.id
            assert ol.issued_by.id == issuer.id
            assert bt_global.employee_id is None
            assert bt_global.created_by.id == issuer.id

    def test_03_broadcast_categories_constraint(self, app, db):
        with app.app_context():
            issuer = User.query.filter_by(username="p2_admin").first()
            for cat in ("meeting", "announcement", "urgent"):
                bm = BroadcastMessage(
                    title=f"Test {cat}",
                    message="Important update",
                    category=cat,
                    created_by_id=issuer.id,
                )
                db.session.add(bm)
            db.session.commit()

            bad = BroadcastMessage(
                title="Invalid Cat",
                message="Should fail",
                category="invalid_category",
                created_by_id=issuer.id,
            )
            db.session.add(bad)
            with pytest.raises(IntegrityError):
                db.session.commit()
            db.session.rollback()

    def test_04_idempotent_double_boot_on_db_copy(self, tmp_path):
        copy_db = tmp_path / "phase2_idem_copy.db"
        shutil.copy2("ebt_system.db", copy_db)
        conn_pre = sqlite3.connect(copy_db)
        pre_breaks = conn_pre.execute("SELECT COUNT(*) FROM breaks").fetchone()[0]
        pre_emps = conn_pre.execute("SELECT COUNT(*) FROM employees").fetchone()[0]
        pre_users = conn_pre.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        conn_pre.close()

        old_db_url = os.environ.get("DATABASE_URL")
        old_env = os.environ.get("FLASK_ENV")
        try:
            os.environ["DATABASE_URL"] = f"sqlite:///{copy_db.as_posix()}"
            os.environ["FLASK_ENV"] = "development"
            from app import create_app

            a1 = create_app()
            with a1.app_context():
                h1 = a1.test_client().get("/health").get_json()
                assert h1["status"] == "ok"

            a2 = create_app()
            with a2.app_context():
                h2 = a2.test_client().get("/health").get_json()
                assert h2["status"] == "ok"
                assert h2["table_count"] == h1["table_count"]

            conn = sqlite3.connect(copy_db)
            brk_cols = [r[1] for r in conn.execute("PRAGMA table_info(breaks)").fetchall()]
            assert brk_cols.count("description") == 1
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            assert {"offer_letters", "birthday_templates", "broadcast_messages"}.issubset(tables)
            assert conn.execute("SELECT COUNT(*) FROM breaks").fetchone()[0] == pre_breaks
            assert conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0] == pre_emps
            assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == pre_users
            conn.close()
        finally:
            if old_db_url is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = old_db_url
            if old_env is None:
                os.environ.pop("FLASK_ENV", None)
            else:
                os.environ["FLASK_ENV"] = old_env
