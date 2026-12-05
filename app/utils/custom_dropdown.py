"""
Reusable backend helpers for handling "Other" dropdown options with custom text entry.
"""

import sqlalchemy as sa
from app.extensions import db

OTHER_SENTINEL = "__other__"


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
