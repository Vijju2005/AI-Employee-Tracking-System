"""
Development-only script to populate synthetic Date of Birth values for employees
whose EmployeeProfile.date_of_birth is currently NULL/empty.

Usage:
  python scripts/seed_dev_birthdays.py --confirm
  python scripts/seed_dev_birthdays.py --reset --confirm
"""

import argparse
import calendar
import json
import os
import random
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from app.extensions import db
from app.models import Employee, EmployeeProfile


MANIFEST_NAME = "synthetic_dob_manifest.json"


def _manifest_path(app) -> str:
    os.makedirs(app.instance_path, exist_ok=True)
    return os.path.join(app.instance_path, MANIFEST_NAME)


def seed_synthetic_dobs(app) -> int:
    today = date.today()
    m_path = _manifest_path(app)
    existing_manifest = []
    if os.path.isfile(m_path):
        with open(m_path, "r", encoding="utf-8") as f:
            existing_manifest = json.load(f)

    seeded_ids = set(existing_manifest)
    employees = Employee.query.order_by(Employee.id.asc()).all()
    missing = []
    for emp in employees:
        prof = emp.profile
        if not prof or not prof.date_of_birth:
            missing.append(emp)

    if not missing:
        print("No employees with missing Date of Birth found.")
        return 0

    updated = 0
    for idx, emp in enumerate(missing):
        if idx == 0:
            # Ensure at least 1 today's birthday for testing
            dob_month, dob_day = today.month, today.day
        elif idx <= 3:
            # Ensure upcoming birthdays in the next few days
            fut = today + timedelta(days=idx * 2)
            dob_month, dob_day = fut.month, fut.day
        else:
            # Distribute across all 12 months
            dob_month = ((idx - 1) % 12) + 1
            max_d = calendar.monthrange(1992, dob_month)[1]
            dob_day = random.randint(1, max_d)

        birth_year = random.randint(1985, 2000)
        max_day_for_year = calendar.monthrange(birth_year, dob_month)[1]
        dob = date(birth_year, dob_month, min(dob_day, max_day_for_year))

        prof = emp.profile
        if not prof:
            prof = EmployeeProfile(employee_id=emp.id, date_of_birth=dob)
            db.session.add(prof)
        else:
            prof.date_of_birth = dob
        seeded_ids.add(emp.id)
        updated += 1

    db.session.commit()
    with open(m_path, "w", encoding="utf-8") as f:
        json.dump(sorted(seeded_ids), f, indent=2)
    print(f"Seeded synthetic DOBs for {updated} employee(s). Manifest saved to {m_path}.")
    return updated


def reset_synthetic_dobs(app) -> int:
    m_path = _manifest_path(app)
    if not os.path.isfile(m_path):
        print("No synthetic DOB manifest found; nothing to reset.")
        return 0
    with open(m_path, "r", encoding="utf-8") as f:
        seeded_ids = json.load(f)

    reverted = 0
    for emp_id in seeded_ids:
        prof = EmployeeProfile.query.filter_by(employee_id=emp_id).first()
        if prof and prof.date_of_birth is not None:
            prof.date_of_birth = None
            reverted += 1
    db.session.commit()
    os.remove(m_path)
    print(f"Reverted synthetic DOBs for {reverted} employee(s) and removed manifest.")
    return reverted


def main():
    if os.environ.get("RENDER") or os.environ.get("FLASK_ENV") == "production":
        print("ERROR: Refusing to run synthetic DOB script in production/Render environment.")
        sys.exit(1)

    parser = argparse.ArgumentParser(description="Dev-only synthetic DOB seeder/resetter.")
    parser.add_argument("--confirm", action="store_true", help="Explicit confirmation to update local DB.")
    parser.add_argument("--reset", action="store_true", help="Remove previously seeded synthetic DOBs.")
    args = parser.parse_args()

    if not args.confirm:
        print("Pass --confirm to execute this development-only database operation.")
        sys.exit(1)

    app = create_app()
    with app.app_context():
        if args.reset:
            reset_synthetic_dobs(app)
        else:
            seed_synthetic_dobs(app)


if __name__ == "__main__":
    main()
