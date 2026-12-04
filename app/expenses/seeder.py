"""Idempotent seeder for Enterprise Expense Types."""

from app.extensions import db
from app.models import ExpenseType


DEFAULT_EXPENSE_TYPES = [
    ("Travel Allowance", "TRV", "Flight, train, cab, fuel, and local business transit.", "travel", 15000.0, True),
    ("Meals & Refreshments", "MEL", "Client or business travel meals and team working lunches.", "meals", 3000.0, False),
    ("Office Equipment", "EQP", "Workstation accessories, headsets, monitors, and hardware.", "equipment", 25000.0, True),
    ("Internet & Telecom", "NET", "Monthly broadband, mobile data, and work communication bills.", "internet_phone", 2500.0, True),
    ("Training & Certification", "TRN", "Workshops, professional courses, and technical exam fees.", "training", 20000.0, True),
    ("Office Supplies & Other", "SUP", "Stationery, courier charges, and miscellaneous reimbursements.", "office_supplies", 5000.0, False),
]


def seed_default_expense_types():
    """Seed standard enterprise expense types only if table is empty or missing defaults by name."""
    existing_names = {et.name.strip().lower() for et in ExpenseType.query.all()}
    added = 0
    for name, code, desc, cat_slug, max_lim, req_rcpt in DEFAULT_EXPENSE_TYPES:
        if name.lower() not in existing_names:
            db.session.add(
                ExpenseType(
                    name=name,
                    code=code,
                    description=desc,
                    category_slug=cat_slug,
                    max_limit=max_lim,
                    requires_receipt=req_rcpt,
                    is_active=True,
                )
            )
            added += 1
    if added:
        db.session.commit()
    return added
