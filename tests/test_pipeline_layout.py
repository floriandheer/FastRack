"""The user's pipeline layout (pipeline_layout.py): the hub sidebar's two
sections, item order, removals and per-item name/icon/colour/style, edited in
Rack Settings > Pipeline. Without a layout file FastRack shows what it ships."""

import json
import sys
import tkinter as tk
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))

import pipeline_categories as pc  # noqa: E402
import pipeline_layout as pl  # noqa: E402

SHIPPED_CATEGORIES = ["Overview", "Sandbox", "Visual", "RealTime", "Audio", "Physical", "Photo", "Web"]
SHIPPED_OPERATIONS = ["Business", "Data"]


def test_default_layout_is_what_fastrack_ships():
    layout = pl.default_layout()
    assert pl.section_items(layout, "categories") == SHIPPED_CATEGORIES
    assert pl.section_items(layout, "operations") == SHIPPED_OPERATIONS
    assert pl.section_title(layout, "categories") == "Categories"
    assert pl.section_title(layout, "operations") == "Operations"
    assert layout["removed"] == [] and layout["items"] == {}
    assert pl.item_style(layout, "Sandbox") == pl.STYLE_BANNER
    assert pl.item_style(layout, "Overview") == pl.STYLE_BANNER
    assert pl.item_style(layout, "Visual") == pl.STYLE_TILE
    assert pl.item_value(layout, "Visual", "name") == "Visual"


def test_missing_file_gives_defaults(tmp_path):
    assert pl.load_layout(tmp_path / "none.json") == pl.default_layout()
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert pl.load_layout(broken) == pl.default_layout()


def test_normalize_drops_unknown_and_adds_missing_categories():
    raw = {"sections": [{"key": "categories", "title": "Work",
                         "items": ["Web", "Nope", "Web", "Visual"]},
                        {"key": "operations", "title": "", "items": ["Data"]}],
           "removed": ["Audio", "Ghost"],
           "items": {"Ghost": {"name": "x"}, "Web": {"color": "red", "style": "weird", "name": " "}}}
    layout = pl.normalize(raw)
    cats = pl.section_items(layout, "categories")
    # The order the file gives is kept; categories it doesn't mention go back
    # to their default section, where FastRack ships them: right after the
    # nearest one that ships before them (RealTime after Visual), or first.
    assert cats == ["Overview", "Sandbox", "Web", "Visual", "RealTime", "Physical", "Photo"]
    assert pl.section_items(layout, "operations") == ["Business", "Data"]
    assert layout["removed"] == ["Audio"]
    assert pl.section_title(layout, "categories") == "Work"
    assert pl.section_title(layout, "operations") == "Operations"   # empty title -> default
    assert layout["items"] == {}   # nothing valid was overridden
    everything = cats + pl.section_items(layout, "operations") + layout["removed"]
    assert sorted(everything) == sorted(pc.CATEGORIES)


def test_a_category_added_later_turns_up_where_fastrack_ships_it():
    """A layout saved before the Overview existed (both sections spelled
    out) gets it at the top of Categories, not after Web."""
    saved = {"version": 1, "sections": [
        {"key": "categories", "title": "Categories",
         "items": ["Sandbox", "Visual", "RealTime", "Audio", "Physical", "Photo", "Web"]},
        {"key": "operations", "title": "Operations", "items": ["Business", "Data"]}],
        "removed": [], "items": {}}
    layout = pl.normalize(saved)
    assert pl.section_items(layout, "categories")[:2] == ["Overview", "Sandbox"]
    # Reordered by the user: their order stays, the Overview still goes first.
    saved["sections"][0]["items"] = ["Web", "Visual", "Sandbox"]
    cats = pl.section_items(pl.normalize(saved), "categories")
    assert cats[:4] == ["Overview", "Web", "Visual", "RealTime"]
    # Removed by the user: stays removed.
    saved["removed"] = ["Overview"]
    layout = pl.normalize(saved)
    assert "Overview" not in pl.section_items(layout, "categories")
    assert layout["removed"] == ["Overview"]


def test_editing_round_trip(tmp_path):
    layout = pl.default_layout()
    layout = pl.set_section_title(layout, "categories", "Disciplines")
    layout = pl.set_item_field(layout, "Visual", "name", "VFX")
    layout = pl.set_item_field(layout, "Visual", "icon", "🎞️")
    layout = pl.set_item_field(layout, "Visual", "color", "#112233")
    layout = pl.set_item_field(layout, "Data", "style", pl.STYLE_BANNER)
    layout = pl.move_item(layout, "Web", -1)
    layout = pl.move_to_section(layout, "Business", "categories")
    layout = pl.remove_item(layout, "Physical")

    path = tmp_path / "layout.json"
    saved = pl.save_layout(layout, path)
    loaded = pl.load_layout(path)
    assert loaded == saved
    assert pl.section_title(loaded, "categories") == "Disciplines"
    assert pl.section_items(loaded, "categories") == [
        "Overview", "Sandbox", "Visual", "RealTime", "Audio", "Web", "Photo", "Business"]
    assert pl.section_items(loaded, "operations") == ["Data"]
    assert loaded["removed"] == ["Physical"]
    assert loaded["items"]["Visual"] == {"name": "VFX", "icon": "🎞️", "color": "#112233"}
    assert pl.item_style(loaded, "Data") == pl.STYLE_BANNER
    # Only overrides are written, keyed by the canonical category key.
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert set(on_disk["items"]) == {"Visual", "Data"}

    restored = pl.restore_item(loaded, "Physical")
    assert restored["removed"] == []
    assert pl.section_items(restored, "categories")[-1] == "Physical"


def test_setting_the_default_value_clears_the_override():
    layout = pl.set_item_field(pl.default_layout(), "Visual", "name", "VFX")
    layout = pl.set_item_field(layout, "Visual", "name", "Visual")
    assert layout["items"] == {}
    layout = pl.set_item_field(layout, "Sandbox", "style", pl.STYLE_BANNER)
    assert layout["items"] == {}
    layout = pl.reset_item(pl.set_item_field(layout, "Web", "icon", "🌍"), "Web")
    assert layout["items"] == {}


def test_last_item_cannot_be_removed():
    layout = pl.default_layout()
    for key in SHIPPED_CATEGORIES + SHIPPED_OPERATIONS:
        layout = pl.remove_item(layout, key)
    remaining = pl.section_items(layout, "categories") + pl.section_items(layout, "operations")
    assert remaining == ["Data"]
    # A hand-edited file that removes everything still gets a sidebar.
    raw = {"sections": [{"key": "categories", "items": []}, {"key": "operations", "items": []}],
           "removed": list(pc.CATEGORIES)}
    assert pl.normalize(raw)["removed"] == []


def test_label_overrides_reach_category_lookups():
    layout = pl.set_item_field(pl.default_layout(), "Photo", "name", "Fotografie")
    layout = pl.set_item_field(layout, "Photo", "color", "#123456")
    try:
        pc.apply_label_overrides(pl.label_overrides(layout))
        assert pc.category_display_name("Photo") == "Fotografie"
        assert pc.category_color("Photo") == "#123456"
        info = pc.project_type_info("Photo")
        assert info["category_color"] == "#123456"
        assert pc.category_default("Photo", "display_name") == "Photo"
    finally:
        pc.apply_label_overrides({})
    assert pc.category_display_name("Photo") == "Photo"


def test_grid_rows_give_banners_a_row_of_their_own():
    keys = ["A", "B", "BAN", "C", "D", "E"]
    rows = pl.grid_rows(keys, lambda k: k == "BAN")
    assert rows == [[0, 1], [2], [3, 4], [5]]


def test_keyboard_rows_follow_the_layout_styles():
    from ui_keyboard_navigator import KeyboardNavigatorMixin

    class Nav(KeyboardNavigatorMixin):
        CATEGORY_ORDER = ["VISUAL", "SANDBOX", "AUDIO"]
        OPERATIONS_ORDER = ["BUSINESS", "DATA"]
        _banner_keys = {"DATA"}

    # Sandbox styled as a tile here: it pairs up; Data as a banner sits alone.
    assert Nav()._category_grid_rows() == [[0, 1], [2], [3], [4]]


def _bare_pipeline_tab(window, layout):
    """The Pipeline tab built on its own (no full Rack Settings dialog)."""
    from ui_settings_dialog import SettingsDialog
    dialog = SettingsDialog.__new__(SettingsDialog)
    dialog.dialog = window
    frame = tk.Frame(window)
    frame.pack(fill=tk.BOTH, expand=True)
    dialog._build_pipeline_tab(frame)
    dialog._pipeline_change(layout)
    window.update_idletasks()
    return dialog


def _texts(widget):
    out = []
    for child in widget.winfo_children():
        try:
            out.append(str(child.cget("text")))
        except tk.TclError:
            pass
        out.extend(_texts(child))
    return out


def test_pipeline_tab_shows_sections_removed_items_and_templates(tk_window):
    layout = pl.set_section_title(pl.default_layout(), "operations", "Admin")
    layout = pl.remove_item(layout, "Physical")
    dialog = _bare_pipeline_tab(tk_window, layout)
    texts = _texts(dialog._pipeline_list)
    assert "CATEGORIES  ·  7" in texts
    assert "ADMIN  ·  2" in texts
    assert "REMOVED FROM THE SIDEBAR" in texts
    assert "Restore" in texts

    # Expanding an item lists its folder templates.
    dialog._pipeline_expanded.add("Visual")
    dialog._pipeline_refresh()
    assert any(t.startswith("visual_fx_structure.txt") for t in _texts(dialog._pipeline_list))

    # An empty section still renders, with a hint how to fill it.
    for key in SHIPPED_OPERATIONS:
        layout = pl.move_to_section(dialog._layout, key, "categories")
        dialog._pipeline_change(layout)
    assert any("Empty" in t for t in _texts(dialog._pipeline_list))
    assert dialog._layout_dirty
