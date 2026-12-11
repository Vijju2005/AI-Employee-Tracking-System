"""
Reusable backend helpers for handling "Other" dropdown options with custom text entry.
"""

import sqlalchemy as sa
from app.extensions import db

OTHER_SENTINEL = "__other__"

DROPDOWN_OPTIONS = {
    "department": [
        "Human Resources",
        "Information Technology",
        "Finance",
        "Marketing",
        "Sales",
        "Operations",
        "Engineering",
        "Administration",
    ],
    "designation": [
        "Software Developer",
        "Software Engineer",
        "Data Analyst",
        "Data Engineer",
        "HR Executive",
        "Project Manager",
        "Business Analyst",
        "System Administrator",
    ],
    "employment_type": [
        "Full-Time",
        "Part-Time",
        "Contract",
        "Internship",
    ],
    "work_mode": [
        "Work From Office",
        "Work From Home",
        "Hybrid",
    ],
    "work_schedule": [
        "Mon-Fri, 9:30 AM - 6:30 PM",
        "Mon-Fri, 9:00 AM - 6:00 PM",
        "Mon-Sat, 9:30 AM - 6:30 PM",
        "Flexible / Shift-based",
    ],
    "work_location": [
        "Work From Office",
        "Work From Home",
        "Hybrid",
        "Bengaluru",
        "Hyderabad",
        "Mumbai",
        "Delhi NCR",
        "Pune",
        "Chennai",
    ],
    "industry": [
        "Information Technology",
        "Software & SaaS",
        "Finance & Banking",
        "Healthcare",
        "Manufacturing",
        "Retail & E-Commerce",
        "Education",
        "Consulting",
        "Telecommunications",
    ],
    "country": [
        "India",
        "United States",
        "United Kingdom",
        "Canada",
        "Australia",
        "Singapore",
        "United Arab Emirates",
        "Germany",
    ],
    "subscription_plan": [
        "Free",
        "Basic",
        "Standard",
        "Professional",
        "Enterprise",
    ],
    "payment_frequency": [
        "Monthly",
        "Quarterly",
        "Half-Yearly",
        "Yearly",
    ],
    "status": [
        "Active",
        "Inactive",
        "Pending",
        "Suspended",
    ],
}


def get_dropdown_options(key: str) -> list[str]:
    """Return predefined dropdown options for a given field key."""
    return list(DROPDOWN_OPTIONS.get(key, []))


def resolve_custom_text(
    form,
    field_name: str,
    custom_field_name: str,
    sentinel: str = OTHER_SENTINEL,
    default: str | None = None,
    max_len: int = 120,
) -> str | None:
    """
    Resolve a text-based dropdown field that supports an "Other" option.
    If sentinel is selected, validates and returns the trimmed custom text.
    Raises ValueError if sentinel is selected and custom text is empty.
    """
    val = (form.get(field_name) or "").strip()
    if val == sentinel:
        custom_val = (form.get(custom_field_name) or "").strip()
        if not custom_val:
            raise ValueError("Please enter a custom value for 'Other'.")
        return custom_val[:max_len]
    return val if val else default


def resolve_or_create_lookup(
    form,
    field_name: str,
    custom_field_name: str,
    model_cls,
    name_attr: str = "name",
    sentinel: str = OTHER_SENTINEL,
    extra_defaults: dict | None = None,
    max_len: int = 120,
) -> int | None:
    """
    Resolve an ID-based lookup dropdown that supports an "Other" option.
    If sentinel is selected, trims and validates the custom name, performs a
    case-insensitive lookup to prevent duplicates, or creates a new record.
    Returns the integer ID of the resolved/created record, or None if empty.
    """
    raw_val = (form.get(field_name) or "").strip()
    if not raw_val:
        return None

    if raw_val == sentinel:
        custom_val = (form.get(custom_field_name) or "").strip()
        if not custom_val:
            raise ValueError("Please enter a custom value for 'Other'.")
        custom_val = custom_val[:max_len]

        col = getattr(model_cls, name_attr)
        existing = model_cls.query.filter(sa.func.lower(col) == custom_val.lower()).first()
        if existing:
            return existing.id

        kwargs = {name_attr: custom_val}
        if extra_defaults:
            kwargs.update(extra_defaults)
        obj = model_cls(**kwargs)
        db.session.add(obj)
        db.session.flush()
        return obj.id

    try:
        return int(raw_val)
    except (TypeError, ValueError):
        return None
