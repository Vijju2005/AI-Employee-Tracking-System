"""Persistent employee profile photo & illustrated avatar resolution service."""

from __future__ import annotations

import json
import os
import threading
from flask import current_app

AVATAR_FILENAMES = [f"avatar_{i:02d}.svg" for i in range(1, 13)]
_LOCK = threading.Lock()


def _registry_path() -> str:
    """Persist avatar registry on PERSISTENT_UPLOAD_DIR when configured, else instance_path."""
    persist_dir = os.environ.get("PERSISTENT_UPLOAD_DIR")
    if persist_dir and os.path.isdir(persist_dir):
        os.makedirs(persist_dir, exist_ok=True)
        return os.path.join(persist_dir, "employee_avatars.json")
    try:
        instance_dir = current_app.instance_path
    except RuntimeError:
        instance_dir = os.path.join(os.getcwd(), "instance")
    os.makedirs(instance_dir, exist_ok=True)
    return os.path.join(instance_dir, "employee_avatars.json")


def _load_registry() -> dict:
    path = _registry_path()
    if not os.path.exists(path):
        return {"uploaded": {}, "assigned": {}, "removed": {}}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {"uploaded": {}, "assigned": {}, "removed": {}}
        data.setdefault("uploaded", {})
        data.setdefault("assigned", {})
        data.setdefault("removed", {})
        return data
    except Exception:
        return {"uploaded": {}, "assigned": {}, "removed": {}}


def _save_registry(data: dict) -> None:
    path = _registry_path()
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True)
    os.replace(tmp_path, path)


def _avatar_search_dirs() -> list[str]:
    dirs: list[str] = []
    persist_dir = os.environ.get("PERSISTENT_UPLOAD_DIR")
    if persist_dir and os.path.isdir(persist_dir):
        dirs.append(os.path.join(persist_dir, "avatars"))
    try:
        static_dir = os.path.join(current_app.root_path, "static", "uploads", "avatars")
        if static_dir not in dirs:
            dirs.append(static_dir)
    except RuntimeError:
        pass
    return dirs


def _resolve_upload_disk_path(web_path: str) -> str | None:
    if not web_path:
        return None
    fname = os.path.basename(web_path)
    if not fname:
        return None
    for d in _avatar_search_dirs():
        cand = os.path.abspath(os.path.join(d, fname))
        if cand.startswith(os.path.abspath(d) + os.sep) and os.path.isfile(cand):
            return cand
    return None


def _upload_file_exists(web_path: str) -> bool:
    return _resolve_upload_disk_path(web_path) is not None


def _scan_existing_upload(emp_id: int | None, user_id: int | None) -> str | None:
    """Scan persistent & static avatar directories for an existing uploaded photo."""
    prefixes = []
    if emp_id:
        prefixes.append(f"emp_avatar_{emp_id}_")
    if user_id:
        prefixes.append(f"avatar_{user_id}_")
    if not prefixes:
        return None

    matches = []
    for idx, avatars_dir in enumerate(_avatar_search_dirs()):
        if not os.path.isdir(avatars_dir):
            continue
        for fname in os.listdir(avatars_dir):
            if any(fname.startswith(p) for p in prefixes):
                full = os.path.join(avatars_dir, fname)
                if os.path.isfile(full):
                    matches.append((os.path.getmtime(full), idx, avatars_dir, fname))
    if not matches:
        return None
    matches.sort(reverse=True)
    _, _, chosen_dir, fname = matches[0]
    try:
        static_dir = os.path.join(current_app.root_path, "static", "uploads", "avatars")
        if os.path.abspath(chosen_dir) == os.path.abspath(static_dir):
            return f"/static/uploads/avatars/{fname}"
    except RuntimeError:
        pass
    return f"/employees/avatars/{fname}"


def get_uploaded_photo_url(employee) -> str | None:
    """Return the genuine uploaded photo URL for an employee if one exists on disk."""
    if employee is None:
        return None
    emp_id = getattr(employee, "id", None)
    user_id = getattr(employee, "user_id", None)

    with _LOCK:
        reg = _load_registry()
        for key in (f"emp_{emp_id}" if emp_id else None, f"user_{user_id}" if user_id else None):
            if key and reg.get("removed", {}).get(key):
                return None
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
    """Persist an uploaded photo URL for an employee/user without modifying assigned avatar."""
    with _LOCK:
        reg = _load_registry()
        if emp_id:
            reg["uploaded"][f"emp_{emp_id}"] = web_path
            reg.get("removed", {}).pop(f"emp_{emp_id}", None)
        if user_id:
            reg["uploaded"][f"user_{user_id}"] = web_path
            reg.get("removed", {}).pop(f"user_{user_id}", None)
        _save_registry(reg)


def remove_employee_uploaded_photo(emp_id: int | None, user_id: int | None) -> bool:
    """Remove uploaded photo mapping (preserving assigned avatar so it restores automatically)."""
    removed = False
    with _LOCK:
        reg = _load_registry()
        reg.setdefault("removed", {})
        paths_to_check = set()
        for key in (f"emp_{emp_id}" if emp_id else None, f"user_{user_id}" if user_id else None):
            if key:
                reg["removed"][key] = True
                if key in reg["uploaded"]:
                    paths_to_check.add(reg["uploaded"].pop(key))
                    removed = True
        _save_registry(reg)

    for web_path in paths_to_check:
        full_path = _resolve_upload_disk_path(web_path)
        if full_path:
            try:
                fname = os.path.basename(full_path)
                allowed_prefixes = []
                if emp_id:
                    allowed_prefixes.append(f"emp_avatar_{emp_id}_")
                if user_id:
                    allowed_prefixes.append(f"avatar_{user_id}_")
                if any(fname.startswith(p) for p in allowed_prefixes):
                    os.remove(full_path)
            except OSError:
                pass

    # Also remove any lingering prefixed upload files for this employee/user in active avatar dirs
    prefixes = []
    if emp_id:
        prefixes.append(f"emp_avatar_{emp_id}_")
    if user_id:
        prefixes.append(f"avatar_{user_id}_")
    if prefixes:
        for d in _avatar_search_dirs():
            if not os.path.isdir(d):
                continue
            for fname in os.listdir(d):
                if any(fname.startswith(p) for p in prefixes):
                    try:
                        os.remove(os.path.join(d, fname))
                        removed = True
                    except OSError:
                        pass
    return removed


def get_assigned_avatar_filename(emp_id: int) -> str:
    """Return or persistently assign a deterministic, stable illustrated avatar for emp_id."""
    key = str(emp_id)
    with _LOCK:
        reg = _load_registry()
        existing = reg["assigned"].get(key)
        if existing in AVATAR_FILENAMES:
            return existing

        # Deterministic assignment by emp_id ensures stability even across restarts/deployments
        chosen = AVATAR_FILENAMES[(int(emp_id) - 1) % len(AVATAR_FILENAMES)]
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
    if user_id:
        with _LOCK:
            reg = _load_registry()
            cand = reg["uploaded"].get(f"user_{user_id}")
            if cand and _upload_file_exists(cand):
                return cand
        scanned = _scan_existing_upload(None, user_id)
        if scanned:
            return scanned
        return f"/static/img/avatars/{AVATAR_FILENAMES[(int(user_id) - 1) % len(AVATAR_FILENAMES)]}"
    return f"/static/img/avatars/{AVATAR_FILENAMES[0]}"
