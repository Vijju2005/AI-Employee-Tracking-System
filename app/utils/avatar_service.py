"""Persistent employee profile photo & illustrated avatar resolution service."""

from __future__ import annotations

import json
import os
import random
import threading
from flask import current_app

AVATAR_FILENAMES = [f"avatar_{i:02d}.svg" for i in range(1, 13)]
_LOCK = threading.Lock()


def _registry_path() -> str:
    try:
        instance_dir = current_app.instance_path
    except RuntimeError:
        instance_dir = os.path.join(os.getcwd(), "instance")
    os.makedirs(instance_dir, exist_ok=True)
    return os.path.join(instance_dir, "employee_avatars.json")


def _load_registry() -> dict:
    path = _registry_path()
    if not os.path.exists(path):
        return {"uploaded": {}, "assigned": {}}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {"uploaded": {}, "assigned": {}}
        data.setdefault("uploaded", {})
        data.setdefault("assigned", {})
        return data
    except Exception:
        return {"uploaded": {}, "assigned": {}}


def _save_registry(data: dict) -> None:
    path = _registry_path()
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True)
    os.replace(tmp_path, path)


def _upload_file_exists(web_path: str) -> bool:
    if not web_path or not web_path.startswith("/static/"):
        return False
    try:
        rel = web_path[len("/static/"):].replace("/", os.sep)
        full_path = os.path.join(current_app.root_path, "static", rel)
        return os.path.isfile(full_path)
    except Exception:
        return False


def _scan_existing_upload(emp_id: int | None, user_id: int | None) -> str | None:
    """Scan static/uploads/avatars for an existing uploaded photo for this employee/user."""
    try:
        avatars_dir = os.path.join(current_app.root_path, "static", "uploads", "avatars")
    except RuntimeError:
        return None
    if not os.path.isdir(avatars_dir):
        return None

    prefixes = []
    if emp_id:
        prefixes.append(f"emp_avatar_{emp_id}_")
    if user_id:
        prefixes.append(f"avatar_{user_id}_")
    if not prefixes:
        return None

    matches = []
    for fname in os.listdir(avatars_dir):
        if any(fname.startswith(p) for p in prefixes):
            full = os.path.join(avatars_dir, fname)
            if os.path.isfile(full):
                matches.append((os.path.getmtime(full), fname))
    if not matches:
        return None
    matches.sort(reverse=True)
    return f"/static/uploads/avatars/{matches[0][1]}"


def get_uploaded_photo_url(employee) -> str | None:
    """Return the genuine uploaded photo URL for an employee if one exists on disk."""
    if employee is None:
        return None
    emp_id = getattr(employee, "id", None)
    user_id = getattr(employee, "user_id", None)

    with _LOCK:
        reg = _load_registry()
        for key in (f"emp_{emp_id}" if emp_id else None, f"user_{user_id}" if user_id else None):
            if key and key in reg["uploaded"]:
                candidate = reg["uploaded"][key]
                if _upload_file_exists(candidate):
                    return candidate

    scanned = _scan_existing_upload(emp_id, user_id)
    if scanned:
        set_employee_uploaded_photo(emp_id, user_id, scanned)
        return scanned
    return None


def set_employee_uploaded_photo(emp_id: int | None, user_id: int | None, web_path: str) -> None:
    """Persist an uploaded photo URL for an employee/user so it takes priority over avatars."""
    with _LOCK:
        reg = _load_registry()
        if emp_id:
            reg["uploaded"][f"emp_{emp_id}"] = web_path
        if user_id:
            reg["uploaded"][f"user_{user_id}"] = web_path
        _save_registry(reg)


def remove_employee_uploaded_photo(emp_id: int | None, user_id: int | None) -> bool:
    """Remove uploaded photo mapping (and delete only this employee's avatar file if present)."""
    removed = False
    with _LOCK:
        reg = _load_registry()
        paths_to_check = set()
        for key in (f"emp_{emp_id}" if emp_id else None, f"user_{user_id}" if user_id else None):
            if key and key in reg["uploaded"]:
                paths_to_check.add(reg["uploaded"].pop(key))
                removed = True
        if removed:
            _save_registry(reg)

    for web_path in paths_to_check:
        if _upload_file_exists(web_path):
            try:
                rel = web_path[len("/static/"):].replace("/", os.sep)
                full_path = os.path.join(current_app.root_path, "static", rel)
                fname = os.path.basename(full_path)
                # Safety guard: only delete files explicitly prefixed for this employee/user
                allowed_prefixes = []
                if emp_id:
                    allowed_prefixes.append(f"emp_avatar_{emp_id}_")
                if user_id:
                    allowed_prefixes.append(f"avatar_{user_id}_")
                if any(fname.startswith(p) for p in allowed_prefixes):
                    os.remove(full_path)
            except OSError:
                pass
    return removed


def get_assigned_avatar_filename(emp_id: int) -> str:
    """Return or persistently assign a random corporate illustrated avatar for emp_id."""
    key = str(emp_id)
    with _LOCK:
        reg = _load_registry()
        existing = reg["assigned"].get(key)
        if existing in AVATAR_FILENAMES:
            return existing

        # Prefer least-used avatars to avoid repetitive identical avatars across the directory
        counts = {name: 0 for name in AVATAR_FILENAMES}
        for val in reg["assigned"].values():
            if val in counts:
                counts[val] += 1
        min_count = min(counts.values())
        candidates = [name for name, cnt in counts.items() if cnt == min_count]
        chosen = random.SystemRandom().choice(candidates)
        reg["assigned"][key] = chosen
        _save_registry(reg)
        return chosen


def get_employee_avatar_url(employee) -> str:
    """Return genuine uploaded photo URL if present, else persistent illustrated avatar URL."""
    if employee is None:
        return f"/static/img/avatars/{AVATAR_FILENAMES[0]}"

    uploaded = get_uploaded_photo_url(employee)
    if uploaded:
        return uploaded

    emp_id = getattr(employee, "id", None)
    if emp_id:
        fname = get_assigned_avatar_filename(int(emp_id))
        return f"/static/img/avatars/{fname}"

    return f"/static/img/avatars/{AVATAR_FILENAMES[0]}"


def get_user_avatar_url(user) -> str:
    """Resolve avatar URL for a User (delegating to linked Employee if present)."""
    if user is None:
        return f"/static/img/avatars/{AVATAR_FILENAMES[0]}"
    emp = getattr(user, "employee", None)
    if emp is not None:
        return get_employee_avatar_url(emp)
    user_id = getattr(user, "id", None)
    scanned = _scan_existing_upload(None, user_id)
    if scanned:
        return scanned
    if user_id:
        idx = (int(user_id) - 1) % len(AVATAR_FILENAMES)
        return f"/static/img/avatars/{AVATAR_FILENAMES[idx]}"
    return f"/static/img/avatars/{AVATAR_FILENAMES[0]}"
