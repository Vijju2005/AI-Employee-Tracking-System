"""Realistic Layered Birthday Poster Design Studio Engine (20 PDF-Matched Editable Templates + Optional AI Backgrounds)."""

from __future__ import annotations

import base64
import io
import json
import math
import os
import random
import re
import textwrap
import urllib.error
import urllib.request
import uuid
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from flask import current_app

from app.utils.avatar_service import get_uploaded_photo_url

# ---------------------------------------------------------------------------
# 20 Individually Editable Poster Designs (matched to HRMS360 PDF References)
# ---------------------------------------------------------------------------

POSTER_TEMPLATES = {
    "Obsidian Crown & Gold": {
        "id": "01",
        "category": "Luxury",
        "bg_top": "#090B10",
        "bg_bottom": "#171412",
        "card_bg": "#11131B",
        "accent": "#D4AF37",
        "accent_2": "#FDE68A",
        "heading": "#FFFFFF",
        "text": "#E5E7EB",
        "badge_bg": "#262118",
        "badge_text": "#FDE68A",
        "decor": "luxury_crown_balloons",
        "decor_items": ["crown", "balloons_left", "gift_box", "sparkles", "ribbon_banner"],
        "border_style": "double_gold",
        "font_style": "serif",
        "dark": True,
        "default_photo_pos": "center",
    },
    "Midnight Navy & Cake": {
        "id": "02",
        "category": "Corporate",
        "bg_top": "#0B1938",
        "bg_bottom": "#142B5C",
        "card_bg": "#0F224A",
        "accent": "#D4AF37",
        "accent_2": "#93C5FD",
        "heading": "#FFFFFF",
        "text": "#E2E8F0",
        "badge_bg": "#1E3A8A",
        "badge_text": "#FDE68A",
        "decor": "navy_cake_balloons",
        "decor_items": ["balloons_left", "cake", "ribbon_banner", "sparkles"],
        "border_style": "gold_frame",
        "font_style": "serif",
        "dark": True,
        "default_photo_pos": "center",
    },
    "Blush Rose Gold Frame": {
        "id": "03",
        "category": "Floral",
        "bg_top": "#FDF5F6",
        "bg_bottom": "#FCE7EC",
        "card_bg": "#FFFDFD",
        "accent": "#C98A7B",
        "accent_2": "#F472B6",
        "heading": "#9D174D",
        "text": "#475569",
        "badge_bg": "#FCE7F3",
        "badge_text": "#831843",
        "decor": "floral_roses_pink",
        "decor_items": ["roses_pink", "sparkles"],
        "border_style": "gold_frame",
        "font_style": "serif",
        "dark": False,
        "default_photo_pos": "center",
    },
    "Rose Gold Foil & Ribbon": {
        "id": "04",
        "category": "Luxury",
        "bg_top": "#FFF0F3",
        "bg_bottom": "#FDE2E7",
        "card_bg": "#FFF9FA",
        "accent": "#B76E79",
        "accent_2": "#E8B4B8",
        "heading": "#9F1239",
        "text": "#475569",
        "badge_bg": "#FFE4E6",
        "badge_text": "#881337",
        "decor": "rosegold_balloons",
        "decor_items": ["balloons_left", "gift_box", "ribbon_banner", "heart_accent", "confetti"],
        "border_style": "gold_frame",
        "font_style": "serif",
        "dark": False,
        "default_photo_pos": "center",
    },
    "Gold Sunburst Champagne": {
        "id": "05",
        "category": "Premium",
        "bg_top": "#0A0C12",
        "bg_bottom": "#1C1917",
        "card_bg": "#12131A",
        "accent": "#E6C79C",
        "accent_2": "#D4AF37",
        "heading": "#F3E5AB",
        "text": "#E2E8F0",
        "badge_bg": "#27272A",
        "badge_text": "#F3E5AB",
        "decor": "champagne_bokeh",
        "decor_items": ["sunburst", "crown", "balloons_left", "champagne", "ribbon_banner"],
        "border_style": "double_gold",
        "font_style": "serif",
        "dark": True,
        "default_photo_pos": "center",
    },
    "Sky Confetti & Gift": {
        "id": "06",
        "category": "Colorful",
        "bg_top": "#F0F9FF",
        "bg_bottom": "#E0F2FE",
        "card_bg": "#FFFFFF",
        "accent": "#2563EB",
        "accent_2": "#EF4444",
        "heading": "#1E3A8A",
        "text": "#334155",
        "badge_bg": "#DBEAFE",
        "badge_text": "#1E40AF",
        "decor": "colorful_balloons",
        "decor_items": ["balloons_left", "balloons_right", "gift_box", "confetti"],
        "border_style": "none",
        "font_style": "rounded",
        "dark": False,
        "default_photo_pos": "center",
    },
    "Pink Berry Cake & Balloons": {
        "id": "07",
        "category": "Floral",
        "bg_top": "#FDF2F8",
        "bg_bottom": "#FBCFE8",
        "card_bg": "#FFF9FC",
        "accent": "#DB2777",
        "accent_2": "#F472B6",
        "heading": "#9D174D",
        "text": "#475569",
        "badge_bg": "#FCE7F3",
        "badge_text": "#831843",
        "decor": "pink_cake_balloons",
        "decor_items": ["balloons_left", "pink_cake", "heart_accent", "sparkles"],
        "border_style": "none",
        "font_style": "rounded",
        "dark": False,
        "default_photo_pos": "center",
    },
    "Ice Blue & Silver Royal": {
        "id": "08",
        "category": "Corporate",
        "bg_top": "#EFF6FF",
        "bg_bottom": "#DBEAFE",
        "card_bg": "#F8FAFC",
        "accent": "#2563EB",
        "accent_2": "#94A3B8",
        "heading": "#0F172A",
        "text": "#334155",
        "badge_bg": "#E2E8F0",
        "badge_text": "#1E3A8A",
        "decor": "silver_balloons",
        "decor_items": ["balloons_left", "blue_cake", "ribbon_banner", "sparkles"],
        "border_style": "silver_frame",
        "font_style": "sans",
        "dark": False,
        "default_photo_pos": "center",
    },
    "Golden Bokeh Chocolate Cake": {
        "id": "09",
        "category": "Premium",
        "bg_top": "#FFFBEB",
        "bg_bottom": "#FDE68A",
        "card_bg": "#FFFDF7",
        "accent": "#B45309",
        "accent_2": "#D97706",
        "heading": "#78350F",
        "text": "#451A03",
        "badge_bg": "#FEF3C7",
        "badge_text": "#92400E",
        "decor": "choco_cake_bokeh",
        "decor_items": ["choco_cake", "sparkles"],
        "border_style": "gold_frame",
        "font_style": "serif",
        "dark": False,
        "default_photo_pos": "center",
    },
    "Emerald Velvet & Gold": {
        "id": "10",
        "category": "Luxury",
        "bg_top": "#064E3B",
        "bg_bottom": "#022C22",
        "card_bg": "#053B2C",
        "accent": "#D4AF37",
        "accent_2": "#6EE7B7",
        "heading": "#FDE68A",
        "text": "#ECFDF5",
        "badge_bg": "#065F46",
        "badge_text": "#FDE68A",
        "decor": "emerald_luxury",
        "decor_items": ["balloons_left", "gift_box", "eucalyptus", "ribbon_banner", "sparkles"],
        "border_style": "double_gold",
        "font_style": "serif",
        "dark": True,
        "default_photo_pos": "center",
    },
    "Lavender Roses & Butterflies": {
        "id": "11",
        "category": "Floral",
        "bg_top": "#F5F3FF",
        "bg_bottom": "#EDE9FE",
        "card_bg": "#FFFFFF",
        "accent": "#7C3AED",
        "accent_2": "#C084FC",
        "heading": "#4C1D95",
        "text": "#475569",
        "badge_bg": "#EDE9FE",
        "badge_text": "#5B21B6",
        "decor": "pastel_floral",
        "decor_items": ["roses_purple", "butterflies", "sparkles"],
        "border_style": "none",
        "font_style": "serif",
        "dark": False,
        "default_photo_pos": "center",
    },
    "Champagne Cream & Ivory Roses": {
        "id": "12",
        "category": "Luxury",
        "bg_top": "#FAF6EE",
        "bg_bottom": "#F3E8D2",
        "card_bg": "#FFFDF9",
        "accent": "#B8860B",
        "accent_2": "#E6C79C",
        "heading": "#5C4012",
        "text": "#475569",
        "badge_bg": "#FEF3C7",
        "badge_text": "#78350F",
        "decor": "floral_gold",
        "decor_items": ["balloons_left", "roses_cream", "sparkles"],
        "border_style": "filigree",
        "font_style": "serif",
        "dark": False,
        "default_photo_pos": "center",
    },
    "Neon Aurora Celebration": {
        "id": "13",
        "category": "Modern",
        "bg_top": "#3B0764",
        "bg_bottom": "#0891B2",
        "card_bg": "#1E1B4B",
        "accent": "#38BDF8",
        "accent_2": "#F472B6",
        "heading": "#FFFFFF",
        "text": "#E0F2FE",
        "badge_bg": "#312E81",
        "badge_text": "#7DD3FC",
        "decor": "confetti_gifts",
        "decor_items": ["balloons_left", "balloons_right", "gift_box", "heart_accent", "confetti"],
        "border_style": "neon_glow",
        "font_style": "sans",
        "dark": True,
        "default_photo_pos": "center",
    },
    "Crimson Roses Watercolor": {
        "id": "14",
        "category": "Floral",
        "bg_top": "#FFF5F5",
        "bg_bottom": "#FFE4E6",
        "card_bg": "#FFFFFF",
        "accent": "#BE123C",
        "accent_2": "#FB7185",
        "heading": "#881337",
        "text": "#475569",
        "badge_bg": "#FFE4E6",
        "badge_text": "#9F1239",
        "decor": "crimson_roses",
        "decor_items": ["roses_red", "heart_accent", "sparkles"],
        "border_style": "none",
        "font_style": "serif",
        "dark": False,
        "default_photo_pos": "center",
    },
    "Royal Purple & Gold Crown": {
        "id": "15",
        "category": "Premium",
        "bg_top": "#2E1065",
        "bg_bottom": "#4C1D95",
        "card_bg": "#240B52",
        "accent": "#FBBF24",
        "accent_2": "#C084FC",
        "heading": "#FEF3C7",
        "text": "#F3E8FF",
        "badge_bg": "#5B21B6",
        "badge_text": "#FDE68A",
        "decor": "royal_purple_crown",
        "decor_items": ["crown", "balloons_left", "balloons_right", "gift_box", "ribbon_banner", "sparkles"],
        "border_style": "double_gold",
        "font_style": "serif",
        "dark": True,
        "default_photo_pos": "center",
    },
    "Party Hat & Confetti Blast": {
        "id": "16",
        "category": "Colorful",
        "bg_top": "#FFFFFF",
        "bg_bottom": "#F0F9FF",
        "card_bg": "#FFFFFF",
        "accent": "#2563EB",
        "accent_2": "#F59E0B",
        "heading": "#1D4ED8",
        "text": "#334155",
        "badge_bg": "#FEF3C7",
        "badge_text": "#92400E",
        "decor": "party_confetti",
        "decor_items": ["gift_box", "party_hat", "ribbon_banner", "confetti"],
        "border_style": "none",
        "font_style": "rounded",
        "dark": False,
        "default_photo_pos": "center",
    },
    "Botanical Minimalist Kraft": {
        "id": "17",
        "category": "Minimal",
        "bg_top": "#F8FAFC",
        "bg_bottom": "#F1F5F9",
        "card_bg": "#FFFFFF",
        "accent": "#657B5A",
        "accent_2": "#C2A67D",
        "heading": "#1E293B",
        "text": "#475569",
        "badge_bg": "#ECFDF5",
        "badge_text": "#3F6212",
        "decor": "botanical_minimal",
        "decor_items": ["eucalyptus", "gift_box", "heart_accent"],
        "border_style": "botanical_frame",
        "font_style": "serif",
        "dark": False,
        "default_photo_pos": "center",
    },
    "Candlelit Evening Bokeh": {
        "id": "18",
        "category": "Premium",
        "bg_top": "#1A120B",
        "bg_bottom": "#2C1810",
        "card_bg": "#21150E",
        "accent": "#F59E0B",
        "accent_2": "#FDE68A",
        "heading": "#FDE68A",
        "text": "#FEF3C7",
        "badge_bg": "#451A03",
        "badge_text": "#FDE68A",
        "decor": "evening_bokeh",
        "decor_items": ["choco_cake", "ribbon_banner", "sparkles"],
        "border_style": "gold_frame",
        "font_style": "serif",
        "dark": True,
        "default_photo_pos": "center",
    },
    "Warm Cream & Peach Roses": {
        "id": "19",
        "category": "Corporate",
        "bg_top": "#FDF8F3",
        "bg_bottom": "#F5EBE0",
        "card_bg": "#FFFDFB",
        "accent": "#9A6B4C",
        "accent_2": "#FDBA74",
        "heading": "#5C3D2E",
        "text": "#475569",
        "badge_bg": "#FFEDD5",
        "badge_text": "#7C2D12",
        "decor": "peach_roses",
        "decor_items": ["roses_peach", "gift_box", "ribbon_banner"],
        "border_style": "gold_frame",
        "font_style": "serif",
        "dark": False,
        "default_photo_pos": "center",
    },
    "Crimson Velvet & Gold Roses": {
        "id": "20",
        "category": "Luxury",
        "bg_top": "#580A17",
        "bg_bottom": "#3B0610",
        "card_bg": "#4A0914",
        "accent": "#FDE68A",
        "accent_2": "#FB7185",
        "heading": "#FDE68A",
        "text": "#FFF1F2",
        "badge_bg": "#7F1D1D",
        "badge_text": "#FDE68A",
        "decor": "crimson_gold_luxury",
        "decor_items": ["roses_red", "balloons_left", "ribbon_banner", "sparkles"],
        "border_style": "double_gold",
        "font_style": "serif",
        "dark": True,
        "default_photo_pos": "center",
    },
}

TEMPLATE_NAMES = list(POSTER_TEMPLATES.keys())
TEMPLATE_BY_ID = {cfg["id"]: name for name, cfg in POSTER_TEMPLATES.items()}
TEMPLATE_CATEGORIES = ["All", "Corporate", "Luxury", "Floral", "Colorful", "Minimal", "Modern", "Premium"]

ALL_DECOR_ITEMS = [
    {"key": "crown", "label": "Royal Crown"},
    {"key": "balloons_left", "label": "Left Balloons"},
    {"key": "balloons_right", "label": "Right Balloons"},
    {"key": "cake", "label": "Classic Cake"},
    {"key": "choco_cake", "label": "Chocolate Cake"},
    {"key": "pink_cake", "label": "Pink Frosted Cake"},
    {"key": "blue_cake", "label": "Blue Royal Cake"},
    {"key": "gift_box", "label": "Gift Box"},
    {"key": "champagne", "label": "Champagne Flute"},
    {"key": "party_hat", "label": "Party Hat"},
    {"key": "roses_red", "label": "Red Roses"},
    {"key": "roses_pink", "label": "Pink Roses"},
    {"key": "roses_cream", "label": "Ivory Roses"},
    {"key": "roses_peach", "label": "Peach Roses"},
    {"key": "roses_purple", "label": "Lavender Roses"},
    {"key": "eucalyptus", "label": "Botanical Leaves"},
    {"key": "butterflies", "label": "Butterflies"},
    {"key": "ribbon_banner", "label": "Ribbon Banner"},
    {"key": "confetti", "label": "Confetti & Streamers"},
    {"key": "sparkles", "label": "Golden Sparkles"},
    {"key": "sunburst", "label": "Sunburst Glow"},
    {"key": "heart_accent", "label": "Heart Accent"},
]

# Backward-compatible aliases from earlier 8-template and 12-template names
THEME_ALIASES = {
    "Blue Corporate Birthday": "Midnight Navy & Cake",
    "Blue and Gold Corporate": "Midnight Navy & Cake",
    "Luxury Gold and Black": "Obsidian Crown & Gold",
    "Elegant Floral Birthday": "Blush Rose Gold Frame",
    "Rose Gold Celebration": "Rose Gold Foil & Ribbon",
    "Royal Blue and Silver": "Ice Blue & Silver Royal",
    "Colorful Balloon Celebration": "Sky Confetti & Gift",
    "Colourful Birthday Celebration": "Sky Confetti & Gift",
    "Premium Black and Champagne": "Gold Sunburst Champagne",
    "Pastel Birthday Celebration": "Lavender Roses & Butterflies",
    "Pastel Birthday": "Lavender Roses & Butterflies",
    "Luxury Birthday Cake": "Golden Bokeh Chocolate Cake",
    "Gift and Cake Birthday": "Golden Bokeh Chocolate Cake",
    "Emerald Green and Gold": "Emerald Velvet & Gold",
    "Modern Gradient Celebration": "Neon Aurora Celebration",
    "Modern Gradient Birthday": "Neon Aurora Celebration",
    "Elegant Cream and Gold": "Champagne Cream & Ivory Roses",
    "Minimal Professional Birthday": "Botanical Minimalist Kraft",
    "Balloons and Confetti": "Party Hat & Confetti Blast",
}


def resolve_theme_name(name: str | None) -> str:
    if not name:
        return "Midnight Navy & Cake"
    raw = str(name).strip()
    if raw in POSTER_TEMPLATES:
        return raw
    if raw in TEMPLATE_BY_ID:
        return TEMPLATE_BY_ID[raw]
    padded = raw.zfill(2) if raw.isdigit() else raw
    if padded in TEMPLATE_BY_ID:
        return TEMPLATE_BY_ID[padded]
    return THEME_ALIASES.get(raw, "Midnight Navy & Cake")


def get_template_catalog() -> list[dict]:
    """Return structured metadata for all 20 templates for the Gallery and Studio."""
    items = []
    for name, cfg in POSTER_TEMPLATES.items():
        items.append({
            "id": cfg["id"],
            "name": name,
            "category": cfg["category"],
            "bg_top": cfg["bg_top"],
            "bg_bottom": cfg["bg_bottom"],
            "card_bg": cfg["card_bg"],
            "accent": cfg["accent"],
            "accent_2": cfg["accent_2"],
            "heading": cfg["heading"],
            "text": cfg["text"],
            "font_style": cfg["font_style"],
            "dark": bool(cfg.get("dark")),
            "decor_items": list(cfg.get("decor_items") or []),
            "border_style": cfg.get("border_style", "gold_frame"),
            "thumb_url": f"/engagement/birthday-gallery/thumb/{cfg['id']}",
        })
    return items


def get_poster_storage_dir() -> str:
    """
    Use the same persistent disk policy as Employee uploads (PERSISTENT_UPLOAD_DIR).
    Never silently writes to ephemeral container storage in production.
    """
    base_dir = os.environ.get("PERSISTENT_UPLOAD_DIR")
    if base_dir:
        if not os.path.exists(base_dir):
            raise RuntimeError(
                f"PERSISTENT STORAGE ERROR: Configured persistent disk path '{base_dir}' is not mounted."
            )
        target = os.path.join(base_dir, "posters")
    else:
        is_prod = (
            os.environ.get("FLASK_ENV") == "production"
            or os.environ.get("RENDER") == "true"
            or os.environ.get("ENVIRONMENT") == "production"
        )
        if is_prod:
            raise RuntimeError(
                "PERSISTENT STORAGE ERROR: PERSISTENT_UPLOAD_DIR is not configured in production."
            )
        target = os.path.join(current_app.root_path, "static", "uploads", "posters")
    os.makedirs(target, exist_ok=True)
    return target


def is_ai_image_configured() -> bool:
    """Return True if an optional AI image-generation API key is configured."""
    return bool(
        os.environ.get("OPENAI_API_KEY")
        or os.environ.get("AI_IMAGE_API_KEY")
    )


def _match_template(prompt_lower: str) -> str | None:
    if any(k in prompt_lower for k in ("gold and black", "black and gold", "obsidian", "luxury gold")):
        return "Obsidian Crown & Gold"
    if any(k in prompt_lower for k in ("champagne", "sunburst")):
        return "Gold Sunburst Champagne"
    if any(k in prompt_lower for k in ("emerald", "green and gold")):
        return "Emerald Velvet & Gold"
    if any(k in prompt_lower for k in ("rose gold", "foil")):
        return "Rose Gold Foil & Ribbon"
    if any(k in prompt_lower for k in ("blush",)):
        return "Blush Rose Gold Frame"
    if any(k in prompt_lower for k in ("royal blue", "silver", "ice blue")):
        return "Ice Blue & Silver Royal"
    if any(k in prompt_lower for k in ("cream", "ivory")):
        return "Champagne Cream & Ivory Roses"
    if any(k in prompt_lower for k in ("peach", "warm cream")):
        return "Warm Cream & Peach Roses"
    if any(k in prompt_lower for k in ("crimson", "velvet")):
        return "Crimson Velvet & Gold Roses"
    if any(k in prompt_lower for k in ("red rose", "watercolor")):
        return "Crimson Roses Watercolor"
    if any(k in prompt_lower for k in ("royal purple", "purple")):
        return "Royal Purple & Gold Crown"
    if any(k in prompt_lower for k in ("gold and navy", "navy and gold", "blue and gold", "corporate", "executive")):
        return "Midnight Navy & Cake"
    if any(k in prompt_lower for k in ("floral", "flower", "rose")):
        return "Blush Rose Gold Frame"
    if any(k in prompt_lower for k in ("chocolate", "bokeh")):
        return "Golden Bokeh Chocolate Cake"
    if any(k in prompt_lower for k in ("pink", "berry")):
        return "Pink Berry Cake & Balloons"
    if any(k in prompt_lower for k in ("cake", "gift")):
        return "Golden Bokeh Chocolate Cake"
    if any(k in prompt_lower for k in ("pastel", "lavender", "butterfly", "butterflies")):
        return "Lavender Roses & Butterflies"
    if any(k in prompt_lower for k in ("gradient", "modern", "neon", "aurora")):
        return "Neon Aurora Celebration"
    if any(k in prompt_lower for k in ("minimal", "botanical", "kraft")):
        return "Botanical Minimalist Kraft"
    if any(k in prompt_lower for k in ("party hat",)):
        return "Party Hat & Confetti Blast"
    if any(k in prompt_lower for k in ("colorful", "colourful", "balloon", "confetti", "vibrant", "bright")):
        return "Sky Confetti & Gift"
    if any(k in prompt_lower for k in ("candle", "evening")):
        return "Candlelit Evening Bokeh"
    if any(k in prompt_lower for k in ("luxurious", "luxury")):
        return "Obsidian Crown & Gold"
    return None


def get_company_branding() -> dict:
    """Safely retrieve default company name and logo from SystemSetting / Company."""
    company_name = "HRMS360"
    logo_url = ""
    try:
        from app.models import Company, SystemSetting
        row = SystemSetting.query.filter_by(setting_key="company_name").first()
        if row and (row.setting_value or "").strip():
            company_name = row.setting_value.strip()
        comp = Company.query.filter_by(is_active=True).order_by(Company.id.asc()).first()
        if comp:
            if company_name == "HRMS360" and (comp.name or "").strip():
                company_name = comp.name.strip()
            if (comp.logo or "").strip():
                logo_url = comp.logo.strip()
    except Exception:
        pass
    return {"company_name": company_name, "logo_url": logo_url}


def extract_poster_state_from_dict(data: dict) -> dict:
    """Normalize editor/form/JSON payload into a clean, complete poster state dict."""
    tpl_name = resolve_theme_name(data.get("template_id") or data.get("template_name"))
    tpl = POSTER_TEMPLATES[tpl_name]

    def _to_int(val, default, lo, hi):
        try:
            return max(lo, min(hi, int(val)))
        except (TypeError, ValueError):
            return default

    def _to_float(val, default, lo, hi):
        try:
            return max(lo, min(hi, float(val)))
        except (TypeError, ValueError):
            return default

    def _to_bool(val, default=True):
        if val is None:
            return default
        if isinstance(val, bool):
            return val
        return str(val).strip().lower() not in ("0", "false", "no", "off")

    raw_decors = data.get("active_decors")
    if isinstance(raw_decors, str):
        try:
            parsed = json.loads(raw_decors)
            active_decors = parsed if isinstance(parsed, list) else [x.strip() for x in raw_decors.split(",") if x.strip()]
        except ValueError:
            active_decors = [x.strip() for x in raw_decors.split(",") if x.strip()]
    elif isinstance(raw_decors, list):
        active_decors = [str(x).strip() for x in raw_decors if str(x).strip()]
    else:
        active_decors = list(tpl["decor_items"])

    return {
        "template_id": tpl["id"],
        "template_name": tpl_name,
        "employee_id": _to_int(data.get("employee_id"), 0, 0, 10**9) or None,
        "employee_code": (data.get("employee_code") or "").strip(),
        "employee_name": (data.get("employee_name") or "").strip(),
        "department_name": (data.get("department_name") or "").strip(),
        "designation": (data.get("designation") or "").strip(),
        "heading": (data.get("heading") or "HAPPY BIRTHDAY!").strip(),
        "message": (data.get("message") or "").strip(),
        "company_name": (data.get("company_name") or "HRMS360").strip(),
        "logo_url": (data.get("logo_url") or "").strip() or None,
        "show_company_name": _to_bool(data.get("show_company_name"), True),
        "show_logo": _to_bool(data.get("show_logo"), True),
        "logo_size": _to_float(data.get("logo_size"), 1.0, 0.5, 1.8),
        "branding_position": (data.get("branding_position") or "top_center").strip().lower(),
        "branding_offset_x": _to_int(data.get("branding_offset_x"), 0, -600, 600),
        "branding_offset_y": _to_int(data.get("branding_offset_y"), 0, -900, 900),
        "company_font": (data.get("company_font") or "sans").strip().lower(),
        "company_font_size": _to_int(data.get("company_font_size"), 32, 18, 54),
        "company_color": (data.get("company_color") or tpl["accent"]).strip(),
        "company_align": (data.get("company_align") or "center").strip().lower(),
        "sender_name": (data.get("sender_name") or "HRMS360 Team").strip(),
        "footer_message": (data.get("footer_message") or "HRMS360 — Together We Grow").strip(),
        "photo_url": (data.get("photo_url") or data.get("avatar_url") or "").strip() or None,
        "photo_position": (data.get("photo_position") or tpl.get("default_photo_pos", "center")).strip().lower(),
        "photo_shape": (data.get("photo_shape") or "circle").strip().lower(),
        "photo_zoom": _to_float(data.get("photo_zoom"), 1.0, 1.0, 1.8),
        "photo_size": _to_float(data.get("photo_size"), 1.0, 0.7, 1.4),
        "photo_offset_x": _to_int(data.get("photo_offset_x"), 0, -450, 450),
        "photo_offset_y": _to_int(data.get("photo_offset_y"), 0, -350, 350),
        "photo_mode": (data.get("photo_mode") or "auto").strip().lower(),
        "show_photo": _to_bool(data.get("show_photo"), True),
        "show_heading": _to_bool(data.get("show_heading"), True),
        "show_name": _to_bool(data.get("show_name"), True),
        "show_department": _to_bool(data.get("show_department"), True),
        "show_designation": _to_bool(data.get("show_designation"), True),
        "show_message": _to_bool(data.get("show_message"), True),
        "show_footer": _to_bool(data.get("show_footer"), True),
        "show_decorations": _to_bool(data.get("show_decorations"), True),
        "font_family": (data.get("font_family") or tpl["font_style"]).strip().lower(),
        "heading_size_px": _to_int(data.get("heading_size_px"), 96, 56, 136),
        "name_size_px": _to_int(data.get("name_size_px"), 92, 56, 136),
        "body_size_px": _to_int(data.get("body_size_px"), 44, 28, 68),
        "line_spacing": _to_float(data.get("line_spacing"), 1.35, 1.0, 1.8),
        "text_bold": _to_bool(data.get("text_bold"), False),
        "text_italic": _to_bool(data.get("text_italic"), False),
        "text_align": (data.get("text_align") or "center").strip().lower(),
        "text_offset_x": _to_int(data.get("text_offset_x"), 0, -350, 350),
        "text_offset_y": _to_int(data.get("text_offset_y"), 0, -350, 350),
        "name_color": (data.get("name_color") or tpl["accent"]).strip(),
        "heading_color": (data.get("heading_color") or tpl["heading"]).strip(),
        "text_color": (data.get("text_color") or tpl["text"]).strip(),
        "bg_color_override": (data.get("bg_color_override") or "").strip(),
        "bg_url": (data.get("bg_url") or "").strip() or None,
        "decor_override": (data.get("decor_override") or "").strip() or None,
        "decor_scale": _to_float(data.get("decor_scale"), 1.0, 0.6, 1.5),
        "decor_offset_x": _to_int(data.get("decor_offset_x"), 0, -300, 300),
        "decor_offset_y": _to_int(data.get("decor_offset_y"), 0, -300, 300),
        "active_decors": active_decors,
        "design_seed": _to_int(data.get("design_seed"), 1, 1, 9999),
    }


def parse_poster_prompt(prompt: str, employees: list, departments: list, current_state: dict | None = None) -> dict:
    """
    Understand initial and follow-up conversational instructions against real DB employees/departments.
    Never invents employee names or generates artificial faces.
    """
    state = dict(current_state or {})
    text = (prompt or "").strip()
    lower = text.lower()

    matched_tpl = _match_template(lower)
    if matched_tpl:
        state["template_name"] = matched_tpl
        tpl_cfg = POSTER_TEMPLATES[matched_tpl]
        state["template_id"] = tpl_cfg["id"]
        state["name_color"] = tpl_cfg["accent"]
        state["heading_color"] = tpl_cfg["heading"]
        state["text_color"] = tpl_cfg["text"]
        state["active_decors"] = list(tpl_cfg["decor_items"])
    elif not state.get("template_name"):
        state["template_name"] = "Midnight Navy & Cake"
        state["template_id"] = "02"

    if any(k in lower for k in ("another design", "regenerate", "new design", "different design")):
        state["design_seed"] = int(state.get("design_seed", 1)) + 1
    if "more luxurious" in lower or "luxury" in lower:
        if state.get("template_name") in ("Midnight Navy & Cake", "Sky Confetti & Gift", "Lavender Roses & Butterflies"):
            state["template_name"] = "Obsidian Crown & Gold"
            state["template_id"] = "01"
            state["name_color"] = POSTER_TEMPLATES["Obsidian Crown & Gold"]["accent"]
        state["design_seed"] = int(state.get("design_seed", 1)) + 1
    if "more realistic balloons" in lower or "more balloons" in lower or "add balloons" in lower:
        state["decor_override"] = "balloons_extra"
        decs = list(state.get("active_decors") or [])
        for k in ("balloons_left", "balloons_right"):
            if k not in decs:
                decs.append(k)
        state["active_decors"] = decs
    if "cake" in lower and "floral" not in lower:
        state["decor_override"] = "cake_gifts"
    if "name larger" in lower or "bigger name" in lower:
        state["name_size_px"] = min(132, int(state.get("name_size_px", 92)) + 16)
    if "name smaller" in lower:
        state["name_size_px"] = max(60, int(state.get("name_size_px", 92)) - 14)
    if "left" in lower and ("photo" in lower or "picture" in lower or "portrait" in lower or "move" in lower):
        state["photo_position"] = "left"
    elif "right" in lower and ("photo" in lower or "picture" in lower or "portrait" in lower or "move" in lower):
        state["photo_position"] = "right"
    elif "center" in lower and ("photo" in lower or "picture" in lower or "portrait" in lower or "move" in lower):
        state["photo_position"] = "center"
    if "original photo" in lower or "real photo" in lower or "uploaded photo" in lower:
        state["photo_mode"] = "auto"

    matched_emp = None
    for emp in employees:
        full_lower = (emp.full_name or "").strip().lower()
        code_lower = (emp.employee_id or "").strip().lower()
        first_lower = full_lower.split()[0] if full_lower else ""
        if full_lower and re.search(rf"\b{re.escape(full_lower)}\b", lower):
            matched_emp = emp
            break
        if code_lower and re.search(rf"\b{re.escape(code_lower)}\b", lower):
            matched_emp = emp
            break
        if first_lower and len(first_lower) >= 3 and re.search(rf"\b{re.escape(first_lower)}\b", lower):
            matched_emp = emp
            break

    if matched_emp:
        state["employee_id"] = matched_emp.id
        state["employee_code"] = matched_emp.employee_id
        state["employee_name"] = matched_emp.full_name
        state["designation"] = matched_emp.designation or ""
        state["photo_url"] = get_uploaded_photo_url(matched_emp) or ""
        if matched_emp.department:
            state["department_name"] = matched_emp.department.name
    else:
        m_for = re.search(r"\bfor\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?)", text)
        if m_for:
            candidate = m_for.group(1).strip()
            if candidate.lower() not in ("the", "our", "my", "an", "a"):
                state["employee_name"] = candidate

    for dept in departments:
        if dept.name and re.search(rf"\b{re.escape(dept.name.lower())}\b", lower):
            state["department_name"] = dept.name
            break
    if not state.get("department_name"):
        m_dept = re.search(r"\b([A-Za-z]+)\s+department\b", text, re.IGNORECASE)
        if m_dept:
            state["department_name"] = m_dept.group(1).strip().title()

    tpl_display = resolve_theme_name(state.get("template_name"))
    state["template_name"] = tpl_display
    state["template_id"] = POSTER_TEMPLATES[tpl_display]["id"]
    state.setdefault("heading", "HAPPY BIRTHDAY!")
    state.setdefault("company_name", "HRMS360")
    state.setdefault("sender_name", "HRMS360 Team")
    state.setdefault("footer_message", "HRMS360 — Together We Grow")
    state.setdefault("show_department", True)
    state.setdefault("photo_position", "center")
    state.setdefault("photo_shape", "circle")
    state.setdefault("photo_zoom", 1.0)
    state.setdefault("photo_mode", "auto")
    state.setdefault("name_size_px", 92)
    state.setdefault("text_align", "center")
    state.setdefault("font_family", POSTER_TEMPLATES[tpl_display]["font_style"])
    state.setdefault("name_color", POSTER_TEMPLATES[tpl_display]["accent"])
    state.setdefault("active_decors", list(POSTER_TEMPLATES[tpl_display]["decor_items"]))
    state.setdefault("design_seed", 1)

    emp_display = state.get("employee_name") or ""
    if "change the birthday greeting" in lower or "new greeting" in lower or (emp_display and not state.get("message")) or matched_emp:
        greeting_variants = [
            f"Dear {emp_display or 'Colleague'},\n\nWishing you good health, happiness, and success in all that you do. May all your dreams come true!",
            f"Dear {emp_display or 'Colleague'},\n\nWarmest wishes on your special day! Thank you for your dedication and positive energy at {state['company_name']}.",
            f"Dear {emp_display or 'Colleague'},\n\nMay your birthday bring wonderful moments, continued growth, and a bright year ahead!",
        ]
        seed_idx = (int(state.get("design_seed", 1)) - 1) % len(greeting_variants)
        if emp_display:
            state["message"] = greeting_variants[seed_idx]

    missing = []
    if not state.get("employee_name"):
        missing.append("employee_name")
    if not state.get("department_name"):
        missing.append("department_name")
    if not state.get("message"):
        missing.append("message")

    if missing:
        needed = []
        if "employee_name" in missing:
            needed.append("the employee's name")
        if "department_name" in missing:
            needed.append("their department")
        if "message" in missing:
            needed.append("a birthday greeting")
        reply = (
            f"I've prepared design **#{POSTER_TEMPLATES[tpl_display]['id']} {tpl_display}**. "
            f"Please share {' and '.join(needed)} (or select an employee on the right) so I can compose the full poster."
        )
    else:
        photo_note = (
            "using their genuine uploaded profile photograph"
            if state.get("photo_url")
            else "using an elegant monogram crest (no profile photo uploaded yet)"
        )
        reply = (
            f"Generated **#{POSTER_TEMPLATES[tpl_display]['id']} {tpl_display}** birthday poster for **{state['employee_name']}** "
            f"({state['department_name']}) {photo_note}."
        )

    return {
        "poster_state": state,
        "missing_fields": missing,
        "reply": reply,
    }


def generate_ai_background(prompt: str, template_name: str) -> dict:
    """
    Optionally generate a decorative birthday background (without text/faces) via configured OpenAI-compatible API.
    Validates image format & dimensions and stores in persistent poster storage.
    """
    api_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("AI_IMAGE_API_KEY")
    if not api_key:
        return {"used_ai": False, "bg_filename": None, "bg_url": None, "mode": "template"}

    safe_prompt = (
        f"Luxury celebratory birthday poster background for '{template_name}' theme. "
        f"Photorealistic balloons with soft specular reflections, delicate floral accents, bokeh lights, "
        f"realistic shadows, clean uncluttered center area for text overlay. "
        f"Extra details: {prompt[:160]}. STRICTLY NO TEXT, NO LETTERS, NO FACES, NO PEOPLE."
    )
    payload = json.dumps({
        "model": os.environ.get("AI_IMAGE_MODEL", "gpt-image-1"),
        "prompt": safe_prompt,
        "size": "1024x1536",
    }).encode("utf-8")

    req = urllib.request.Request(
        os.environ.get("AI_IMAGE_ENDPOINT", "https://api.openai.com/v1/images/generations"),
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        b64_data = body.get("data", [{}])[0].get("b64_json")
        if not b64_data:
            return {"used_ai": False, "bg_filename": None, "bg_url": None, "mode": "template"}
        raw = base64.b64decode(b64_data)

        probe = Image.open(io.BytesIO(raw))
        probe.verify()
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        if im.width < 256 or im.height < 256:
            return {"used_ai": False, "bg_filename": None, "bg_url": None, "mode": "template"}

        posters_dir = get_poster_storage_dir()
        fname = f"ai_bg_{uuid.uuid4().hex[:12]}.png"
        im.save(os.path.join(posters_dir, fname), format="PNG")
        return {
            "used_ai": True,
            "bg_filename": fname,
            "bg_url": f"/engagement/poster-assets/{fname}",
            "mode": "ai",
        }
    except (urllib.error.URLError, TimeoutError, ValueError, OSError, RuntimeError):
        return {"used_ai": False, "bg_filename": None, "bg_url": None, "mode": "template"}


# ---------------------------------------------------------------------------
# Color, Font & Drawing Primitives
# ---------------------------------------------------------------------------

def _hex_to_rgb(hex_color: str, fallback: tuple[int, int, int] = (37, 99, 235)) -> tuple[int, int, int]:
    val = (hex_color or "").strip().lstrip("#")
    if len(val) == 6:
        try:
            return tuple(int(val[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
        except ValueError:
            pass
    return fallback


def _load_font(size: int, style: str = "sans", bold: bool = False, italic: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    font_map = {
        "serif": [
            "C:\\Windows\\Fonts\\BOD_BI.TTF" if (bold and italic) else (
                "C:\\Windows\\Fonts\\BOD_B.TTF" if bold else (
                    "C:\\Windows\\Fonts\\georgiai.ttf" if italic else "C:\\Windows\\Fonts\\BKANT.TTF"
                )
            ),
            "C:\\Windows\\Fonts\\georgiab.ttf" if bold else "C:\\Windows\\Fonts\\georgia.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        ],
        "rounded": [
            "C:\\Windows\\Fonts\\ARLRDBD.TTF",
            "C:\\Windows\\Fonts\\bahnschrift.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ],
        "sans": [
            "C:\\Windows\\Fonts\\arialbi.ttf" if (bold and italic) else (
                "C:\\Windows\\Fonts\\arialbd.ttf" if bold else (
                    "C:\\Windows\\Fonts\\ariali.ttf" if italic else "C:\\Windows\\Fonts\\arial.ttf"
                )
            ),
            "C:\\Windows\\Fonts\\bahnschrift.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ],
    }
    for path in font_map.get(style, font_map["sans"]) + font_map["sans"]:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _resolve_local_image_file(web_path: str | None) -> str | None:
    if not web_path:
        return None
    if web_path.startswith("/engagement/poster-assets/"):
        fname = os.path.basename(web_path)
        try:
            pdir = os.path.abspath(get_poster_storage_dir())
            cand = os.path.abspath(os.path.join(pdir, fname))
            if cand.startswith(pdir + os.sep) and os.path.isfile(cand):
                return cand
        except RuntimeError:
            return None
    if web_path.startswith("/employees/avatars/"):
        from app.utils.avatar_service import _resolve_upload_disk_path
        return _resolve_upload_disk_path(web_path)
    if web_path.startswith("/static/"):
        static_root = os.path.abspath(os.path.join(current_app.root_path, "static"))
        rel = web_path[len("/static/"):].replace("/", os.sep)
        cand = os.path.abspath(os.path.join(static_root, rel))
        if cand.startswith(static_root + os.sep) and os.path.isfile(cand):
            return cand
    return None


def _draw_shaded_balloon(canvas: Image.Image, cx: int, cy: int, rx: int, ry: int, color: tuple[int, int, int], string_len: int = 180) -> None:
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    d.line([(cx, cy + ry), (cx - 10, cy + ry + string_len // 2), (cx + 8, cy + ry + string_len)], fill=(203, 213, 225, 190), width=max(2, int(rx * 0.04)))
    dark = tuple(max(0, int(c * 0.58)) for c in color)
    light = tuple(min(255, int(c + (255 - c) * 0.45)) for c in color)
    d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=dark + (235,))
    d.ellipse((cx - int(rx * 0.92), cy - int(ry * 0.94), cx + int(rx * 0.84), cy + int(ry * 0.86)), fill=color + (240,))
    d.ellipse((cx - int(rx * 0.72), cy - int(ry * 0.82), cx + int(rx * 0.38), cy + int(ry * 0.35)), fill=light + (210,))
    d.ellipse((cx - int(rx * 0.52), cy - int(ry * 0.65), cx - int(rx * 0.14), cy - int(ry * 0.25)), fill=(255, 255, 255, 210))
    d.polygon([(cx - 8, cy + ry - 2), (cx + 8, cy + ry - 2), (cx, cy + ry + 12)], fill=dark + (240,))
    canvas.alpha_composite(overlay)


def _draw_crown(canvas: Image.Image, cx: int, cy: int, scale: float, gold: tuple[int, int, int]) -> None:
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    s = scale
    pts = [
        (cx - int(95 * s), cy + int(38 * s)),
        (cx - int(115 * s), cy - int(32 * s)),
        (cx - int(55 * s), cy + int(4 * s)),
        (cx, cy - int(56 * s)),
        (cx + int(55 * s), cy + int(4 * s)),
        (cx + int(115 * s), cy - int(32 * s)),
        (cx + int(95 * s), cy + int(38 * s)),
    ]
    d.polygon(pts, fill=gold + (245,), outline=(255, 251, 235, 220), width=max(2, int(4 * s)))
    d.rounded_rectangle([cx - int(98 * s), cy + int(34 * s), cx + int(98 * s), cy + int(52 * s)], radius=int(8 * s), fill=gold + (255,))
    for px, py in ((cx - int(115 * s), cy - int(34 * s)), (cx, cy - int(58 * s)), (cx + int(115 * s), cy - int(34 * s))):
        r = max(4, int(10 * s))
        d.ellipse((px - r, py - r, px + r, py + r), fill=(254, 240, 138, 255))
    canvas.alpha_composite(overlay)


def _draw_champagne_flute(canvas: Image.Image, cx: int, cy: int, scale: float, gold: tuple[int, int, int]) -> None:
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    s = scale
    # Bowl
    d.polygon([
        (cx - int(38 * s), cy - int(120 * s)),
        (cx + int(38 * s), cy - int(120 * s)),
        (cx + int(14 * s), cy + int(10 * s)),
        (cx - int(14 * s), cy + int(10 * s)),
    ], fill=(254, 240, 138, 175), outline=gold + (245,), width=max(2, int(4 * s)))
    # Stem & base
    d.line([(cx, cy + int(10 * s)), (cx, cy + int(105 * s))], fill=gold + (245,), width=max(2, int(6 * s)))
    d.ellipse((cx - int(42 * s), cy + int(96 * s), cx + int(42 * s), cy + int(116 * s)), fill=gold + (240,))
    # Effervescent bubbles
    for bx, by, br in [(-12, -135, 5), (14, -155, 6), (-4, -172, 4), (10, -130, 4)]:
        r = max(2, int(br * s))
        d.ellipse((cx + int(bx * s) - r, cy + int(by * s) - r, cx + int(bx * s) + r, cy + int(by * s) + r), fill=(254, 249, 195, 220))
    canvas.alpha_composite(overlay)


def _draw_party_hat(canvas: Image.Image, cx: int, cy: int, scale: float, primary: tuple[int, int, int], accent: tuple[int, int, int]) -> None:
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    s = scale
    d.polygon([
        (cx, cy - int(130 * s)),
        (cx - int(72 * s), cy + int(40 * s)),
        (cx + int(72 * s), cy + int(40 * s)),
    ], fill=primary + (240,), outline=accent + (240,), width=max(2, int(4 * s)))
    d.line([(cx - int(38 * s), cy - int(40 * s)), (cx + int(38 * s), cy - int(40 * s))], fill=accent + (235,), width=max(3, int(10 * s)))
    d.line([(cx - int(58 * s), cy + int(5 * s)), (cx + int(58 * s), cy + int(5 * s))], fill=(255, 255, 255, 225), width=max(3, int(10 * s)))
    pr = max(6, int(18 * s))
    d.ellipse((cx - pr, cy - int(134 * s) - pr, cx + pr, cy - int(134 * s) + pr), fill=accent + (255,))
    canvas.alpha_composite(overlay)


def _draw_butterfly(canvas: Image.Image, cx: int, cy: int, scale: float, wing_rgb: tuple[int, int, int]) -> None:
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    s = scale
    d.ellipse((cx - int(44 * s), cy - int(34 * s), cx - int(4 * s), cy + int(4 * s)), fill=wing_rgb + (215,))
    d.ellipse((cx + int(4 * s), cy - int(34 * s), cx + int(44 * s), cy + int(4 * s)), fill=wing_rgb + (215,))
    d.ellipse((cx - int(34 * s), cy, cx - int(4 * s), cy + int(32 * s)), fill=wing_rgb + (185,))
    d.ellipse((cx + int(4 * s), cy, cx + int(34 * s), cy + int(32 * s)), fill=wing_rgb + (185,))
    d.line([(cx, cy - int(22 * s)), (cx, cy + int(24 * s))], fill=(76, 29, 149, 245), width=max(2, int(5 * s)))
    canvas.alpha_composite(overlay)


def _draw_heart(canvas: Image.Image, cx: int, cy: int, scale: float, color: tuple[int, int, int], outline_only: bool = False) -> None:
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    s = scale
    r = int(18 * s)
    if outline_only:
        d.ellipse((cx - int(26 * s), cy - r, cx, cy + r), outline=color + (235,), width=max(2, int(4 * s)))
        d.ellipse((cx, cy - r, cx + int(26 * s), cy + r), outline=color + (235,), width=max(2, int(4 * s)))
    else:
        d.ellipse((cx - int(26 * s), cy - r, cx + int(2 * s), cy + int(10 * s)), fill=color + (235,))
        d.ellipse((cx - int(2 * s), cy - r, cx + int(26 * s), cy + int(10 * s)), fill=color + (235,))
        d.polygon([(cx - int(25 * s), cy + int(2 * s)), (cx + int(25 * s), cy + int(2 * s)), (cx, cy + int(34 * s))], fill=color + (235,))
    canvas.alpha_composite(overlay)


def _draw_luxury_cake(
    canvas: Image.Image,
    cx: int,
    base_y: int,
    scale: float,
    accent: tuple[int, int, int],
    frosting_rgb: tuple[int, int, int] = (255, 251, 235),
    candles: int = 3,
) -> None:
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    s = scale
    d.ellipse((cx - int(190 * s), base_y - int(18 * s), cx + int(190 * s), base_y + int(22 * s)), fill=(226, 232, 240, 230), outline=accent + (220,), width=max(2, int(3 * s)))
    d.rounded_rectangle([cx - int(150 * s), base_y - int(95 * s), cx + int(150 * s), base_y], radius=int(18 * s), fill=frosting_rgb + (245,), outline=accent + (200,), width=max(2, int(3 * s)))
    d.rounded_rectangle([cx - int(152 * s), base_y - int(98 * s), cx + int(152 * s), base_y - int(68 * s)], radius=int(14 * s), fill=accent + (235,))
    d.rounded_rectangle([cx - int(105 * s), base_y - int(172 * s), cx + int(105 * s), base_y - int(94 * s)], radius=int(16 * s), fill=frosting_rgb + (250,), outline=accent + (200,), width=max(2, int(3 * s)))
    d.rounded_rectangle([cx - int(107 * s), base_y - int(175 * s), cx + int(107 * s), base_y - int(148 * s)], radius=int(12 * s), fill=accent + (235,))

    offsets = (-64, -32, 0, 32, 64) if candles >= 5 else (-52, 0, 52)
    for offset in offsets:
        kx = cx + int(offset * s)
        ky_top = base_y - int(225 * s)
        ky_bot = base_y - int(173 * s)
        d.rounded_rectangle([kx - int(6 * s), ky_top, kx + int(6 * s), ky_bot], radius=4, fill=(248, 250, 252, 255), outline=accent + (220,), width=max(1, int(2 * s)))
        d.ellipse((kx - int(18 * s), ky_top - int(32 * s), kx + int(18 * s), ky_top + int(6 * s)), fill=(253, 224, 71, 75))
        d.ellipse((kx - int(8 * s), ky_top - int(24 * s), kx + int(8 * s), ky_top - int(2 * s)), fill=(251, 146, 60, 245))
        d.ellipse((kx - int(4 * s), ky_top - int(18 * s), kx + int(4 * s), ky_top - int(6 * s)), fill=(254, 240, 138, 255))
    canvas.alpha_composite(overlay)


def _draw_floral_cluster(canvas: Image.Image, cx: int, cy: int, petal_rgb: tuple[int, int, int], leaf_rgb: tuple[int, int, int], scale: float = 1.0) -> None:
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    for ang in range(0, 360, 45):
        rad = math.radians(ang)
        lx = cx + int(math.cos(rad) * 78 * scale)
        ly = cy + int(math.sin(rad) * 78 * scale)
        d.ellipse((lx - int(26 * scale), ly - int(14 * scale), lx + int(26 * scale), ly + int(14 * scale)), fill=leaf_rgb + (180,))
    for ang in range(0, 360, 60):
        rad = math.radians(ang)
        px = cx + int(math.cos(rad) * 44 * scale)
        py = cy + int(math.sin(rad) * 44 * scale)
        d.ellipse((px - int(32 * scale), py - int(32 * scale), px + int(32 * scale), py + int(32 * scale)), fill=petal_rgb + (215,))
    d.ellipse((cx - int(24 * scale), cy - int(24 * scale), cx + int(24 * scale), cy + int(24 * scale)), fill=(253, 224, 71, 235))
    canvas.alpha_composite(overlay)


def _draw_gift_box(canvas: Image.Image, cx: int, cy: int, size: int, box_rgb: tuple[int, int, int], ribbon_rgb: tuple[int, int, int]) -> None:
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    half = size // 2
    d.rounded_rectangle([cx - half, cy - half, cx + half, cy + half], radius=max(4, size // 10), fill=box_rgb + (235,))
    d.rounded_rectangle([cx - half - 6, cy - half - 10, cx + half + 6, cy - half + 14], radius=max(4, size // 12), fill=box_rgb + (250,))
    rw = max(4, size // 10)
    d.rectangle([cx - rw, cy - half - 10, cx + rw, cy + half], fill=ribbon_rgb + (245,))
    d.rectangle([cx - half, cy - rw, cx + half, cy + rw], fill=ribbon_rgb + (245,))
    bow = max(10, size // 4)
    d.ellipse((cx - bow - 4, cy - half - bow - 6, cx - 2, cy - half - 4), outline=ribbon_rgb + (250,), width=max(2, size // 20))
    d.ellipse((cx + 2, cy - half - bow - 6, cx + bow + 4, cy - half - 4), outline=ribbon_rgb + (250,), width=max(2, size // 20))
    canvas.alpha_composite(overlay)


def _draw_ribbon_banner(canvas: Image.Image, cx: int, cy: int, bw: int, bh: int, fill_rgb: tuple[int, int, int], text_str: str, text_rgb: tuple[int, int, int], font) -> None:
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    half_w = bw // 2
    half_h = bh // 2
    tail = max(18, bh // 2)
    # Left & right notched ribbon tails
    d.polygon([
        (cx - half_w - tail, cy - half_h + 6),
        (cx - half_w + 10, cy - half_h + 6),
        (cx - half_w + 10, cy + half_h + 6),
        (cx - half_w - tail, cy + half_h + 6),
        (cx - half_w - tail // 2, cy + 6),
    ], fill=tuple(max(0, int(c * 0.78)) for c in fill_rgb) + (235,))
    d.polygon([
        (cx + half_w + tail, cy - half_h + 6),
        (cx + half_w - 10, cy - half_h + 6),
        (cx + half_w - 10, cy + half_h + 6),
        (cx + half_w + tail, cy + half_h + 6),
        (cx + half_w + tail // 2, cy + 6),
    ], fill=tuple(max(0, int(c * 0.78)) for c in fill_rgb) + (235,))
    d.rounded_rectangle([cx - half_w, cy - half_h, cx + half_w, cy + half_h], radius=max(6, bh // 6), fill=fill_rgb + (248,))
    d.text((cx, cy), text_str, fill=text_rgb + (255,), font=font, anchor="mm")
    canvas.alpha_composite(overlay)


# ---------------------------------------------------------------------------
# Main Layered PNG Renderer
# ---------------------------------------------------------------------------

def render_poster_png(poster_data: dict, width: int = 2000, height: int = 2500) -> bytes:
    """
    Render a layered 4:5 portrait PNG poster (2000x2500 by default for crisp export,
    or 800x1000 / 320x400 for live preview & gallery thumbnails). Never invents an employee face.
    """
    state = extract_poster_state_from_dict(poster_data or {})
    w, h = int(width), int(height)
    sc = w / 2000.0

    tpl_name = state["template_name"]
    tpl = POSTER_TEMPLATES[tpl_name]

    bg_top = _hex_to_rgb(state["bg_color_override"] or tpl["bg_top"])
    bg_bot = _hex_to_rgb(state["bg_color_override"] or tpl["bg_bottom"])
    card_bg = _hex_to_rgb(tpl["card_bg"])
    accent = _hex_to_rgb(state["name_color"] or tpl["accent"])
    accent_2 = _hex_to_rgb(tpl["accent_2"])
    heading_rgb = _hex_to_rgb(state["heading_color"] or tpl["heading"])
    text_rgb = _hex_to_rgb(state["text_color"] or tpl["text"])
    badge_bg = _hex_to_rgb(tpl["badge_bg"])
    badge_text = _hex_to_rgb(tpl["badge_text"])
    is_dark = bool(tpl.get("dark"))

    # 1. Base gradient canvas
    base = Image.new("RGBA", (w, h), bg_top + (255,))
    grad_draw = ImageDraw.Draw(base)
    for y in range(h):
        ratio = y / max(1, h - 1)
        r = int(bg_top[0] * (1 - ratio) + bg_bot[0] * ratio)
        g = int(bg_top[1] * (1 - ratio) + bg_bot[1] * ratio)
        b = int(bg_top[2] * (1 - ratio) + bg_bot[2] * ratio)
        grad_draw.line([(0, y), (w, y)], fill=(r, g, b, 255))

    # 2. Optional validated AI / custom background image
    bg_file = _resolve_local_image_file(state.get("bg_url"))
    if bg_file and not bg_file.lower().endswith(".svg"):
        try:
            bg_img = Image.open(bg_file).convert("RGBA").resize((w, h), Image.Resampling.LANCZOS)
            base = Image.blend(base, bg_img, alpha=0.68)
        except Exception:
            pass

    # 3. Lighting bokeh + sunburst
    seed = state["design_seed"]
    rng = random.Random(seed + sum(ord(c) for c in tpl_name))

    active_decors = set(state.get("active_decors") or tpl["decor_items"])
    if state.get("decor_override") == "balloons_extra":
        active_decors.update(["balloons_left", "balloons_right"])
    elif state.get("decor_override") == "cake_gifts":
        active_decors.update(["cake", "gift_box"])

    if "sunburst" in active_decors and state["show_decorations"]:
        sun = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sd_sun = ImageDraw.Draw(sun)
        sx, sy = int(1700 * sc), int(250 * sc)
        for deg in range(0, 360, 18):
            rad1 = math.radians(deg)
            rad2 = math.radians(deg + 7)
            r_len = int(950 * sc)
            sd_sun.polygon([
                (sx, sy),
                (sx + int(math.cos(rad1) * r_len), sy + int(math.sin(rad1) * r_len)),
                (sx + int(math.cos(rad2) * r_len), sy + int(math.sin(rad2) * r_len)),
            ], fill=accent + (26,))
        base.alpha_composite(sun)

    bokeh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bokeh)
    for _ in range(18):
        bx = rng.randint(40, w - 40)
        by = rng.randint(40, h - 40)
        br = rng.randint(int(38 * sc), int(145 * sc))
        bd.ellipse((bx - br, by - br, bx + br, by + br), fill=accent_2 + (rng.randint(18, 42),))
    bokeh = bokeh.filter(ImageFilter.GaussianBlur(radius=max(1, int(16 * sc))))
    base.alpha_composite(bokeh)

    # 4. Card Frame & Border Style
    pad = int(130 * sc)
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle([pad + int(10 * sc), pad + int(16 * sc), w - pad + int(10 * sc), h - pad + int(16 * sc)], radius=int(44 * sc), fill=(0, 0, 0, 75))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=max(1, int(18 * sc))))
    base.alpha_composite(shadow)

    cd = ImageDraw.Draw(base)
    border_style = tpl.get("border_style", "gold_frame")
    outline_col = accent if border_style != "none" else accent_2
    outline_w = max(2, int(7 * sc)) if border_style != "none" else max(1, int(2 * sc))
    cd.rounded_rectangle([pad, pad, w - pad, h - pad], radius=int(44 * sc), fill=card_bg + (242,), outline=outline_col + (255,), width=outline_w)
    if border_style in ("double_gold", "filigree", "neon_glow", "botanical_frame"):
        cd.rounded_rectangle([pad + int(22 * sc), pad + int(22 * sc), w - pad - int(22 * sc), h - pad - int(22 * sc)], radius=int(32 * sc), outline=accent_2 + (170,), width=max(1, int(3 * sc)))

    # 5. Decorative Layer (individually toggleable & scalable/offsettable)
    d_sc = sc * state["decor_scale"]
    dx = int(state["decor_offset_x"] * sc)
    dy = int(state["decor_offset_y"] * sc)

    if state["show_decorations"]:
        if "balloons_left" in active_decors:
            palette = [accent, accent_2, (234, 88, 12), (22, 163, 74), (219, 39, 119)] if tpl["category"] == "Colorful" else [accent, accent_2, (253, 224, 71)]
            for idx, (bx, by, rx, ry) in enumerate([(195, 270, 88, 110), (315, 190, 72, 92)]):
                _draw_shaded_balloon(base, int(bx * sc) + dx, int(by * sc) + dy, int(rx * d_sc), int(ry * d_sc), palette[(idx + seed) % len(palette)], string_len=int(170 * d_sc))

        if "balloons_right" in active_decors:
            palette = [accent_2, accent, (59, 130, 246), (236, 72, 153)]
            for idx, (bx, by, rx, ry) in enumerate([(1805, 270, 88, 110), (1685, 190, 72, 92)]):
                _draw_shaded_balloon(base, int(bx * sc) + dx, int(by * sc) + dy, int(rx * d_sc), int(ry * d_sc), palette[(idx + seed) % len(palette)], string_len=int(170 * d_sc))

        if "crown" in active_decors:
            _draw_crown(base, w // 2 + dx, int(190 * sc) + dy, d_sc * 0.92, accent)

        floral_map = {
            "roses_pink": ((236, 72, 153), (34, 197, 94)),
            "roses_red": ((190, 18, 60), (22, 163, 74)),
            "roses_cream": ((230, 199, 156), (101, 163, 13)),
            "roses_peach": ((251, 146, 60), (77, 124, 15)),
            "roses_purple": ((168, 85, 247), (52, 211, 153)),
            "eucalyptus": ((101, 123, 90), (77, 124, 15)),
        }
        for fk, (petal, leaf) in floral_map.items():
            if fk in active_decors:
                _draw_floral_cluster(base, int(205 * sc) + dx, int(215 * sc) + dy, petal, leaf, scale=1.25 * d_sc)
                _draw_floral_cluster(base, int(205 * sc) + dx, int(2265 * sc) + dy, petal, leaf, scale=1.15 * d_sc)
                if fk != "eucalyptus":
                    _draw_floral_cluster(base, int(1795 * sc) + dx, int(215 * sc) + dy, petal, leaf, scale=1.15 * d_sc)

        if "butterflies" in active_decors:
            _draw_butterfly(base, int(1735 * sc) + dx, int(350 * sc) + dy, d_sc * 1.1, accent_2)
            _draw_butterfly(base, int(1650 * sc) + dx, int(1960 * sc) + dy, d_sc * 0.95, accent)

        if "party_hat" in active_decors:
            _draw_party_hat(base, int(1670 * sc) + dx, int(1990 * sc) + dy, d_sc * 1.05, accent, accent_2)

        if "champagne" in active_decors:
            _draw_champagne_flute(base, int(355 * sc) + dx, int(1980 * sc) + dy, d_sc * 1.15, accent)

        # Cakes (bottom center or left/right balance)
        if "choco_cake" in active_decors:
            _draw_luxury_cake(base, w // 2 + dx, int(2055 * sc) + dy, scale=1.08 * d_sc, accent=(120, 53, 15), frosting_rgb=(254, 243, 199), candles=3)
        elif "pink_cake" in active_decors:
            _draw_luxury_cake(base, w // 2 + dx, int(2055 * sc) + dy, scale=1.08 * d_sc, accent=(219, 39, 119), frosting_rgb=(253, 242, 248), candles=5)
        elif "blue_cake" in active_decors:
            _draw_luxury_cake(base, w // 2 + dx, int(2055 * sc) + dy, scale=1.08 * d_sc, accent=(37, 99, 235), frosting_rgb=(248, 250, 252), candles=5)
        elif "cake" in active_decors:
            _draw_luxury_cake(base, w // 2 + dx, int(2055 * sc) + dy, scale=1.08 * d_sc, accent=accent, candles=5)

        if "gift_box" in active_decors:
            _draw_gift_box(base, int(345 * sc) + dx, int(2005 * sc) + dy, int(120 * d_sc), accent, accent_2)
            _draw_gift_box(base, int(1655 * sc) + dx, int(2005 * sc) + dy, int(120 * d_sc), accent_2, accent)

        if "sparkles" in active_decors or "confetti" in active_decors:
            conf_draw = ImageDraw.Draw(base)
            for _ in range(28):
                side_left = rng.choice([True, False])
                cx_c = rng.randint(pad + int(45 * sc), pad + int(235 * sc)) if side_left else rng.randint(w - pad - int(235 * sc), w - pad - int(45 * sc))
                cy_c = rng.randint(pad + int(45 * sc), pad + int(580 * sc))
                cr = rng.randint(max(2, int(4 * sc)), max(3, int(9 * sc)))
                conf_draw.ellipse((cx_c - cr, cy_c - cr, cx_c + cr, cy_c + cr), fill=rng.choice([accent, accent_2, (245, 158, 11)]) + (190,))

    # 6. Typography Setup
    font_style = state["font_family"] if state["font_family"] in ("serif", "sans", "rounded") else tpl["font_style"]
    is_bold = state["text_bold"]
    is_italic = state["text_italic"]

    f_brand = _load_font(max(10, int(state["company_font_size"] * sc)), state["company_font"] if state["company_font"] in ("serif", "sans", "rounded") else "sans", bold=True)
    f_head = _load_font(max(14, int(state["heading_size_px"] * sc)), font_style, bold=True, italic=is_italic)
    f_name = _load_font(max(14, int(state["name_size_px"] * sc)), font_style, bold=True, italic=is_italic)
    f_dept = _load_font(max(10, int(36 * sc)), "sans", bold=True)
    f_body = _load_font(max(10, int(state["body_size_px"] * sc)), font_style, bold=is_bold, italic=is_italic)
    f_foot = _load_font(max(10, int(32 * sc)), "sans", bold=True)
    f_sub = _load_font(max(9, int(26 * sc)), "sans", bold=False)

    tx_off = int(state["text_offset_x"] * sc)
    ty_off = int(state["text_offset_y"] * sc)

    # 6b. Company Branding (Company Name + Optional Logo at chosen position)
    company = (state["company_name"] or "HRMS360").strip()
    brand_rgb = _hex_to_rgb(state.get("company_color") or tpl["accent"], fallback=accent)
    bpos = state.get("branding_position", "top_center")
    b_align = state.get("company_align", "center")
    bx_off = int(state.get("branding_offset_x", 0) * sc)
    by_off = int(state.get("branding_offset_y", 0) * sc)

    if bpos == "bottom_left":
        brand_x, brand_y, brand_anchor = int(230 * sc), int(2235 * sc), "lm"
    elif bpos == "bottom_right":
        brand_x, brand_y, brand_anchor = w - int(230 * sc), int(2235 * sc), "rm"
    elif bpos == "bottom_center":
        brand_x, brand_y, brand_anchor = w // 2, int(2315 * sc), "mm"
    elif bpos == "custom":
        brand_x = w // 2 + bx_off
        brand_y = int(255 * sc) + by_off
        brand_anchor = "mm" if b_align == "center" else ("lm" if b_align == "left" else "rm")
    else:  # top_center
        brand_x = (w // 2 if b_align == "center" else (int(240 * sc) if b_align == "left" else w - int(240 * sc))) + tx_off
        brand_y = int(255 * sc) + ty_off
        brand_anchor = "mm" if b_align == "center" else ("lm" if b_align == "left" else "rm")

    logo_file = _resolve_local_image_file(state.get("logo_url")) if state.get("show_logo") else None
    logo_drawn_w = 0
    if logo_file and not logo_file.lower().endswith(".svg"):
        try:
            logo_im = ImageOps.exif_transpose(Image.open(logo_file)).convert("RGBA")
            target_lh = max(18, int(56 * sc * state.get("logo_size", 1.0)))
            ratio_l = target_lh / max(1, logo_im.height)
            target_lw = min(int(240 * sc * state.get("logo_size", 1.0)), max(18, int(logo_im.width * ratio_l)))
            logo_resized = logo_im.resize((target_lw, target_lh), Image.Resampling.LANCZOS)
            lx = brand_x - target_lw // 2 if brand_anchor == "mm" else (brand_x if brand_anchor == "lm" else brand_x - target_lw)
            ly = brand_y - target_lh - int(18 * sc) if bpos in ("bottom_center", "bottom_left", "bottom_right") else brand_y - target_lh // 2
            if state.get("show_company_name") and bpos == "top_center":
                lx = brand_x - int(220 * sc) - target_lw if brand_anchor == "mm" else lx
            base.paste(logo_resized, (max(pad + 10, min(w - pad - target_lw - 10, lx)), max(pad + 10, ly)), logo_resized)
            logo_drawn_w = target_lw
        except Exception:
            logo_drawn_w = 0

    if state.get("show_company_name", True):
        text_bx = brand_x + (logo_drawn_w + int(14 * sc) if (logo_drawn_w and brand_anchor == "lm") else 0)
        cd.text((text_bx, brand_y), company.upper(), fill=brand_rgb, font=f_brand, anchor=brand_anchor)

    if state["show_heading"]:
        cd.text((w // 2 + tx_off, int(355 * sc) + ty_off), state["heading"], fill=heading_rgb, font=f_head, anchor="mm")
        if "heart_accent" in active_decors and state["show_decorations"]:
            _draw_heart(base, w // 2 + int(510 * sc) + tx_off, int(350 * sc) + ty_off, sc * 0.85, accent, outline_only=(tpl["category"] == "Minimal"))
        cd.line([(w // 2 - int(180 * sc) + tx_off, int(420 * sc) + ty_off), (w // 2 + int(180 * sc) + tx_off, int(420 * sc) + ty_off)], fill=accent, width=max(2, int(5 * sc)))

    # 7. Genuine Employee Portrait
    photo_pos = state["photo_position"]
    photo_mode = state["photo_mode"]
    photo_shape = state["photo_shape"]
    photo_zoom = state["photo_zoom"]
    r_av = int(198 * sc * state["photo_size"])

    px_cx = (w // 2 if photo_pos == "center" else (int(490 * sc) if photo_pos == "left" else int(1510 * sc))) + int(state["photo_offset_x"] * sc)
    px_cy = int(685 * sc) + int(state["photo_offset_y"] * sc)

    emp_name = state["employee_name"] or "Valued Colleague"
    photo_file = None if photo_mode == "none" else _resolve_local_image_file(state.get("photo_url"))
    if photo_file and photo_file.lower().endswith(".svg"):
        photo_file = None

    has_portrait = state["show_photo"] and photo_mode != "none"
    if has_portrait:
        ring_w = max(2, int(11 * sc))
        if photo_shape == "square":
            cd.rectangle([px_cx - r_av - ring_w, px_cy - r_av - ring_w, px_cx + r_av + ring_w, px_cy + r_av + ring_w], fill=accent)
            cd.rectangle([px_cx - r_av, px_cy - r_av, px_cx + r_av, px_cy + r_av], fill=badge_bg)
        elif photo_shape == "rounded":
            cd.rounded_rectangle([px_cx - r_av - ring_w, px_cy - r_av - ring_w, px_cx + r_av + ring_w, px_cy + r_av + ring_w], radius=int(44 * sc), fill=accent)
            cd.rounded_rectangle([px_cx - r_av, px_cy - r_av, px_cx + r_av, px_cy + r_av], radius=int(36 * sc), fill=badge_bg)
        else:
            cd.ellipse((px_cx - r_av - ring_w, px_cy - r_av - ring_w, px_cx + r_av + ring_w, px_cy + r_av + ring_w), fill=accent)
            cd.ellipse((px_cx - r_av, px_cy - r_av, px_cx + r_av, px_cy + r_av), fill=badge_bg)

        if photo_file and photo_mode != "monogram":
            try:
                src = ImageOps.exif_transpose(Image.open(photo_file)).convert("RGBA")
                side = min(src.width, src.height)
                crop_side = max(1, int(side / photo_zoom))
                left = max(0, (src.width - crop_side) // 2)
                top = max(0, (src.height - crop_side) // 2)
                cropped = src.crop((left, top, left + crop_side, top + crop_side)).resize((r_av * 2, r_av * 2), Image.Resampling.LANCZOS)
                mask = Image.new("L", (r_av * 2, r_av * 2), 0)
                md = ImageDraw.Draw(mask)
                if photo_shape == "square":
                    md.rectangle([0, 0, r_av * 2, r_av * 2], fill=255)
                elif photo_shape == "rounded":
                    md.rounded_rectangle([0, 0, r_av * 2, r_av * 2], radius=int(36 * sc), fill=255)
                else:
                    md.ellipse((0, 0, r_av * 2, r_av * 2), fill=255)
                base.paste(cropped, (px_cx - r_av, px_cy - r_av), mask)
            except Exception:
                photo_file = None

        if not photo_file or photo_mode == "monogram":
            initials = "".join(p[0].upper() for p in emp_name.split()[:2]) or "H"
            f_mono = _load_font(max(18, int(138 * sc * state["photo_size"])), "serif", bold=True)
            cd.text((px_cx, px_cy), initials, fill=accent, font=f_mono, anchor="mm")

    # 8. Employee Name, Department Badge & Ribbon, Greeting Body
    name_y = (int(985 * sc) if has_portrait else int(560 * sc)) + ty_off
    if photo_pos in ("left", "right") and has_portrait:
        text_x = (int(1240 * sc) if photo_pos == "left" else int(760 * sc)) + tx_off
        if state["show_name"]:
            cd.text((text_x, int(635 * sc) + ty_off), emp_name, fill=accent, font=f_name, anchor="mm")
        dept_y = int(735 * sc) + ty_off
        msg_start_y = int(1015 * sc) + ty_off
    else:
        text_x = w // 2 + tx_off
        if state["show_name"]:
            cd.text((text_x, name_y), emp_name, fill=accent, font=f_name, anchor="mm")
        dept_y = name_y + int(90 * sc)
        msg_start_y = dept_y + int(112 * sc)

    dept = state["department_name"]
    if dept and state["show_department"]:
        bw = int(min(740, max(360, len(dept) * 28 + 160)) * sc)
        bh = int(64 * sc)
        if "ribbon_banner" in active_decors and state["show_decorations"]:
            _draw_ribbon_banner(base, text_x, dept_y, bw, bh, accent, f"{dept} Department", (255, 255, 255) if not is_dark else (15, 23, 42), f_dept)
        else:
            cd.rounded_rectangle([text_x - bw // 2, dept_y - bh // 2, text_x + bw // 2, dept_y + bh // 2], radius=int(32 * sc), fill=badge_bg, outline=accent + (180,), width=max(1, int(2 * sc)))
            cd.text((text_x, dept_y), f"{dept} Department", fill=badge_text, font=f_dept, anchor="mm")

    if state["show_message"] and state["message"]:
        wrapped: list[str] = []
        for para in state["message"].splitlines():
            if not para.strip():
                wrapped.append("")
            else:
                wrapped.extend(textwrap.wrap(para, width=48))
        y_cursor = msg_start_y
        step_y = int(state["body_size_px"] * state["line_spacing"] * sc)
        align = state["text_align"]
        msg_x = w // 2 + tx_off if align == "center" else (int(260 * sc) + tx_off if align == "left" else int(w - 260 * sc) + tx_off)
        anchor = "mm" if align == "center" else ("lm" if align == "left" else "rm")
        for line in wrapped[:10]:
            cd.text((msg_x, y_cursor), line, fill=text_rgb, font=f_body, anchor=anchor)
            y_cursor += step_y

    # 9. Footer Signature
    if state["show_footer"]:
        cd.line([(int(320 * sc), int(2145 * sc)), (w - int(320 * sc), int(2145 * sc))], fill=accent + (150,), width=max(1, int(3 * sc)))
        cd.text((w // 2, int(2205 * sc)), f"Warm Wishes, {state['sender_name']}", fill=heading_rgb, font=f_foot, anchor="mm")
        cd.text((w // 2, int(2265 * sc)), state["footer_message"], fill=text_rgb, font=f_sub, anchor="mm")

    buf = io.BytesIO()
    base.convert("RGB").save(buf, format="PNG", optimize=True)
    return buf.getvalue()


@lru_cache(maxsize=24)
def render_template_thumbnail(tpl_id_or_name: str) -> bytes:
    """Render and cache a crisp 320x400 thumbnail preview for each of the 20 templates."""
    tpl_name = resolve_theme_name(tpl_id_or_name)
    cfg = POSTER_TEMPLATES[tpl_name]
    return render_poster_png({
        "template_name": tpl_name,
        "heading": "HAPPY BIRTHDAY!",
        "employee_name": "Employee Name",
        "department_name": cfg["category"],
        "message": "Wishing you joy, good health,\nand continued success ahead!",
        "company_name": "HRMS360",
        "sender_name": "HRMS360 Team",
        "photo_mode": "monogram",
    }, width=320, height=400)


# ---------------------------------------------------------------------------
# Persistent Poster Assets & Gallery Preferences (Favourites / Recently Used)
# ---------------------------------------------------------------------------

def _poster_assets_path() -> str:
    return os.path.join(get_poster_storage_dir(), "poster_assets.json")


def _gallery_prefs_path() -> str:
    return os.path.join(get_poster_storage_dir(), "gallery_prefs.json")


def save_poster_assets(poster_id: int, meta: dict) -> None:
    """Persist poster metadata & file references (no binary blobs in JSON)."""
    path = _poster_assets_path()
    data = {}
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f) or {}
        except Exception:
            data = {}
    data[str(poster_id)] = meta
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def get_poster_assets(poster_id: int) -> dict:
    try:
        path = _poster_assets_path()
    except RuntimeError:
        return {}
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f) or {}
        return data.get(str(poster_id), {})
    except Exception:
        return {}


def load_gallery_prefs() -> dict:
    try:
        path = _gallery_prefs_path()
    except RuntimeError:
        return {"favourites": [], "recently_used": []}
    if not os.path.exists(path):
        return {"favourites": [], "recently_used": []}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f) or {}
        return {
            "favourites": list(data.get("favourites") or []),
            "recently_used": list(data.get("recently_used") or []),
        }
    except Exception:
        return {"favourites": [], "recently_used": []}


def save_gallery_prefs(prefs: dict) -> None:
    try:
        path = _gallery_prefs_path()
    except RuntimeError:
        return
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({
            "favourites": list(prefs.get("favourites") or []),
            "recently_used": list(prefs.get("recently_used") or [])[:12],
        }, f, indent=2)
    os.replace(tmp, path)


def mark_template_recently_used(tpl_id_or_name: str) -> None:
    tpl_name = resolve_theme_name(tpl_id_or_name)
    tpl_id = POSTER_TEMPLATES[tpl_name]["id"]
    prefs = load_gallery_prefs()
    recent = [x for x in prefs.get("recently_used", []) if x != tpl_id]
    recent.insert(0, tpl_id)
    prefs["recently_used"] = recent[:10]
    save_gallery_prefs(prefs)


def toggle_template_favourite(tpl_id: str) -> list[str]:
    tpl_name = resolve_theme_name(tpl_id)
    canon_id = POSTER_TEMPLATES[tpl_name]["id"]
    prefs = load_gallery_prefs()
    favs = list(prefs.get("favourites") or [])
    if canon_id in favs:
        favs.remove(canon_id)
    else:
        favs.append(canon_id)
    prefs["favourites"] = favs
    save_gallery_prefs(prefs)
    return favs
