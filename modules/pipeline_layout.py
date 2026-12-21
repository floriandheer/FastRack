"""
Pipeline layout -- the user's own arrangement of the hub's selection sidebar.

pipeline_categories.CATEGORIES defines what each category *is* (its tools,
project types, folder templates). This module holds how the user wants them
*shown*: the two sidebar sections (titles and the items in each, in order),
which items were removed, and per-item overrides for name, icon, colour and
button style. Rack Settings > Pipeline edits it.

Nothing here is required: with no layout file FastRack starts with
DEFAULT_SECTIONS below, the categories and operations it ships with. The file
stores only what differs from the defaults (overrides, order, removals), so a
category added to the code later still turns up on its own, where FastRack
ships it (the Overview board, added later, lands at the top of Categories).

    <appdata>/pipeline_layout.json
    {
      "version": 1,
      "sections": [{"key": "categories", "title": "Categories", "items": ["Sandbox", ...]},
                   {"key": "operations", "title": "Operations", "items": ["Business", "Data"]}],
      "removed": ["Physical"],
      "items": {"Visual": {"name": "VFX", "icon": "🎞️", "color": "#ff8800", "style": "banner"}}
    }

Item keys are the canonical CATEGORIES keys ("RealTime"), never display
names, so renaming a category never touches its folders or projects.
"""

from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

LAYOUT_FILENAME = "pipeline_layout.json"
LAYOUT_VERSION = 1
# Tests point this at a path of their own so they never read the real file.
LAYOUT_PATH_ENV = "FASTRACK_PIPELINE_LAYOUT"

# Button styles. "tile": the square icon-over-name button, two per row.
# "banner": full-width and short, icon beside the name, a row of its own
# (the look the Sandbox ships with).
STYLE_TILE = "tile"
STYLE_BANNER = "banner"
STYLES = (STYLE_TILE, STYLE_BANNER)

# The sidebar has exactly these two sections; the user can rename them and
# move items between them.
SECTION_KEYS = ("categories", "operations")

# What FastRack ships with.
DEFAULT_SECTIONS: List[Dict[str, Any]] = [
    {"key": "categories", "title": "Categories",
     "items": ["Overview", "Sandbox", "Visual", "RealTime", "Audio", "Physical", "Photo", "Web"]},
    {"key": "operations", "title": "Operations",
     "items": ["Business", "Data"]},
]
DEFAULT_STYLES: Dict[str, str] = {"Overview": STYLE_BANNER, "Sandbox": STYLE_BANNER}

# Per-item override fields, and the CATEGORIES field each one stands in for.
OVERRIDE_FIELDS = {"name": "display_name", "icon": "emoji", "color": "color", "style": None}

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


# ----------------------------------------------------------------------------
# File location
# ----------------------------------------------------------------------------

def layout_path() -> Path:
    override = os.environ.get(LAYOUT_PATH_ENV)
    if override:
        return Path(override)
    from shared_appdata import get_appdata_path
    return get_appdata_path() / LAYOUT_FILENAME


# ----------------------------------------------------------------------------
# Defaults and normalising
# ----------------------------------------------------------------------------

def _category_keys() -> List[str]:
    import pipeline_categories
    return list(pipeline_categories.CATEGORIES.keys())


def _default_section_for(key: str) -> str:
    """Where a category the layout doesn't mention goes: its default section,
    else Categories for project categories and Operations for the rest."""
    for section in DEFAULT_SECTIONS:
        if key in section["items"]:
            return section["key"]
    import pipeline_categories
    return "categories" if pipeline_categories.is_creative_category(key) else "operations"


def _insert_where_shipped(items: List[str], key: str, section_key: str) -> None:
    """Put `key` in `items` where FastRack ships it: right after the nearest
    item that ships before it, or first when nothing does. The items the user
    placed keep their order. A key its section doesn't ship goes at the end."""
    shipped = next((s["items"] for s in DEFAULT_SECTIONS if s["key"] == section_key), [])
    if key not in shipped:
        items.append(key)
        return
    for earlier in reversed(shipped[:shipped.index(key)]):
        if earlier in items:
            items.insert(items.index(earlier) + 1, key)
            return
    items.insert(0, key)


def default_layout() -> Dict[str, Any]:
    return normalize({})


def normalize(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Return a clean layout from whatever was on disk: both sections present
    with a title, every known category in exactly one place (a section or
    removed), unknown keys dropped, and overrides that are valid and differ
    from nothing-at-all."""
    raw = raw if isinstance(raw, dict) else {}
    known = _category_keys()
    known_set = set(known)

    raw_sections = {s.get("key"): s for s in raw.get("sections", []) if isinstance(s, dict)}
    defaults = {s["key"]: s for s in DEFAULT_SECTIONS}
    seen = set()
    sections = []
    for key in SECTION_KEYS:
        src = raw_sections.get(key) or defaults[key]
        title = str(src.get("title") or "").strip() or defaults[key]["title"]
        items = []
        for item in src.get("items", []):
            if item in known_set and item not in seen:
                items.append(item)
                seen.add(item)
        sections.append({"key": key, "title": title, "items": items})

    removed = []
    for item in raw.get("removed", []):
        if item in known_set and item not in seen:
            removed.append(item)
            seen.add(item)

    # Categories the layout doesn't mention (new in the code, or a fresh
    # layout): their default section, where FastRack ships them.
    by_key = {s["key"]: s for s in sections}
    for key in known:
        if key not in seen:
            section_key = _default_section_for(key)
            _insert_where_shipped(by_key[section_key]["items"], key, section_key)
            seen.add(key)

    # The sidebar always keeps at least one item.
    if not any(s["items"] for s in sections):
        for key in removed:
            by_key[_default_section_for(key)]["items"].append(key)
        removed = []

    items: Dict[str, Dict[str, str]] = {}
    for key, over in (raw.get("items") or {}).items():
        if key not in known_set or not isinstance(over, dict):
            continue
        clean = {}
        name = str(over.get("name") or "").strip()
        if name:
            clean["name"] = name
        icon = str(over.get("icon") or "").strip()
        if icon:
            clean["icon"] = icon
        color = str(over.get("color") or "").strip()
        if _HEX.match(color):
            clean["color"] = color.lower()
        style = over.get("style")
        if style in STYLES and style != DEFAULT_STYLES.get(key, STYLE_TILE):
            clean["style"] = style
        if clean:
            items[key] = clean

    return {"version": LAYOUT_VERSION, "sections": sections, "removed": removed, "items": items}


# ----------------------------------------------------------------------------
# Load / save
# ----------------------------------------------------------------------------

_current: Optional[Dict[str, Any]] = None


def load_layout(path: Optional[Path] = None) -> Dict[str, Any]:
    """The layout on disk, normalised; the defaults when there is no file or
    it can't be read."""
    path = Path(path) if path else layout_path()
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        raw = {}
    return normalize(raw)


def save_layout(layout: Dict[str, Any], path: Optional[Path] = None) -> Dict[str, Any]:
    """Normalise, write and make current. Returns what was written."""
    global _current
    clean = normalize(layout)
    path = Path(path) if path else layout_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(clean, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
    if path == layout_path():
        _current = clean
    return clean


def current_layout() -> Dict[str, Any]:
    """The layout the running app uses (read once, refreshed by save_layout)."""
    global _current
    if _current is None:
        _current = load_layout()
    return _current


def reload_current() -> Dict[str, Any]:
    global _current
    _current = None
    return current_layout()


# ----------------------------------------------------------------------------
# Reading a layout
# ----------------------------------------------------------------------------

def section(layout: Dict[str, Any], key: str) -> Dict[str, Any]:
    for s in layout["sections"]:
        if s["key"] == key:
            return s
    raise KeyError(key)


def section_items(layout: Dict[str, Any], key: str) -> List[str]:
    return list(section(layout, key)["items"])


def section_title(layout: Dict[str, Any], key: str) -> str:
    return section(layout, key)["title"]


def default_value(cat_key: str, field: str) -> str:
    """The shipped value of an override field (name/icon/color/style)."""
    if field == "style":
        return DEFAULT_STYLES.get(cat_key, STYLE_TILE)
    import pipeline_categories
    return pipeline_categories.category_default(cat_key, OVERRIDE_FIELDS[field])


def item_value(layout: Dict[str, Any], cat_key: str, field: str) -> str:
    over = layout.get("items", {}).get(cat_key, {})
    return over.get(field) or default_value(cat_key, field)


def item_style(layout: Dict[str, Any], cat_key: str) -> str:
    return item_value(layout, cat_key, "style")


def label_overrides(layout: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    """{category: {display_name/emoji/color: value}} for pipeline_categories."""
    out = {}
    for key, over in layout.get("items", {}).items():
        fields = {OVERRIDE_FIELDS[f]: v for f, v in over.items() if OVERRIDE_FIELDS.get(f)}
        if fields:
            out[key] = fields
    return out


def grid_rows(keys: Iterable[str], is_banner, cols: int = 2) -> List[List[int]]:
    """Lay ``keys`` out in rows of ``cols`` positions (indices into keys);
    a banner takes a row of its own. Shared by the sidebar's grid and the
    arrow-key navigation so the two always agree."""
    rows, current = [], []
    for i, key in enumerate(keys):
        if is_banner(key):
            if current:
                rows.append(current)
                current = []
            rows.append([i])
            continue
        current.append(i)
        if len(current) == cols:
            rows.append(current)
            current = []
    if current:
        rows.append(current)
    return rows


# ----------------------------------------------------------------------------
# Editing a layout (pure: each returns a new layout)
# ----------------------------------------------------------------------------

def set_section_title(layout, key: str, title: str):
    out = copy.deepcopy(layout)
    section(out, key)["title"] = title
    return out


def set_item_field(layout, cat_key: str, field: str, value: Optional[str]):
    """Set one override; an empty value or the default clears it."""
    out = copy.deepcopy(layout)
    over = out.setdefault("items", {}).setdefault(cat_key, {})
    value = (value or "").strip()
    if not value or value == default_value(cat_key, field):
        over.pop(field, None)
    else:
        over[field] = value
    if not over:
        out["items"].pop(cat_key, None)
    return out


def reset_item(layout, cat_key: str):
    out = copy.deepcopy(layout)
    out.get("items", {}).pop(cat_key, None)
    return out


def _locate(layout, cat_key):
    for s in layout["sections"]:
        if cat_key in s["items"]:
            return s
    return None


def move_item(layout, cat_key: str, delta: int):
    """Move an item up (-1) or down (+1) within its section."""
    out = copy.deepcopy(layout)
    s = _locate(out, cat_key)
    if s is None:
        return out
    items = s["items"]
    i = items.index(cat_key)
    j = max(0, min(len(items) - 1, i + delta))
    items.insert(j, items.pop(i))
    return out


def move_to_section(layout, cat_key: str, section_key: str):
    out = copy.deepcopy(layout)
    s = _locate(out, cat_key)
    if s is not None:
        s["items"].remove(cat_key)
    if cat_key in out["removed"]:
        out["removed"].remove(cat_key)
    section(out, section_key)["items"].append(cat_key)
    return out


def remove_item(layout, cat_key: str):
    """Take an item off the sidebar. Refused (returns the layout unchanged)
    for the last item left."""
    out = copy.deepcopy(layout)
    if sum(len(s["items"]) for s in out["sections"]) <= 1:
        return out
    s = _locate(out, cat_key)
    if s is None:
        return out
    s["items"].remove(cat_key)
    out["removed"].append(cat_key)
    return out


def restore_item(layout, cat_key: str):
    """Put a removed item back, at the end of its default section."""
    return move_to_section(layout, cat_key, _default_section_for(cat_key))
