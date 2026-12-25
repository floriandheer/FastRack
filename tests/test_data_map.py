"""The Data Manager's editable data map: seeding, normalization, saving,
cascading deletes, setup-gap warnings, and that the panel builds."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import shared_data_map as dm  # noqa: E402
from test_data_apps import NOT_HERE  # noqa: E402
from ui_pipeline_categories import resolve_tool_ref, all_tool_refs  # noqa: E402


def test_default_map_seeds_from_categories_and_tools_resolve():
    data = dm.default_map()
    keys = {d["key"] for d in data["datasets"]}
    assert {"musicbee", "obsidian", "traktor", "resolume", "kiosk", "kodi"} <= keys
    for ds in data["datasets"]:
        for ref in ds["tools"]:
            assert (resolve_tool_ref(ref) is None) == (ref[2] in NOT_HERE), (ds["key"], ref)
    for t in data["transports"]:
        if t["tool"]:
            assert (resolve_tool_ref(t["tool"]) is None) == (t["tool"][2] in NOT_HERE)
    music = dm.find(data["datasets"], "musicbee")
    assert dm.place_at(music, "workstation")["role"] == "master"


def test_missing_file_gives_default_and_save_roundtrips(tmp_path):
    path = tmp_path / "data_map.json"
    data = dm.load(path)
    assert data["datasets"]
    data["locations"][0]["notes"] = "Main PC, 192.168.1.10"
    dm.save(data, path)
    again = dm.load(path)
    assert again["locations"][0]["notes"] == "Main PC, 192.168.1.10"
    assert not list(tmp_path.glob(".data_map_*"))


def test_a_saved_map_follows_a_tool_that_moved(tmp_path):
    """Sync to PowerAmp was in the Data category; a map saved then still has it, once and in its place."""
    path = tmp_path / "data_map.json"
    path.write_text(json.dumps({"version": dm.MAP_VERSION, "groups": [{"key": "collections", "name": "Collections", "kind": "data"}], "datasets": [
        {"key": "musicbee", "name": "MusicBee", "tools": [["DATA", None, "backup_musicbee"], ["DATA", None, "poweramp_sync"],
                                                          ["AUDIO", "DJ", "poweramp_sync"], ["DATA", None, "format_genres"]]}]}), encoding="utf-8")
    tools = dm.load(path)["datasets"][0]["tools"]
    assert tools == [["DATA", None, "backup_musicbee"], ["AUDIO", "DJ", "poweramp_sync"], ["DATA", None, "format_genres"]]
    assert all(ref in [r for r, _label in all_tool_refs()] for ref in tools)      # what its editor offers


def test_corrupt_file_is_reported_not_overwritten(tmp_path):
    path = tmp_path / "data_map.json"
    path.write_text("{not json", encoding="utf-8")
    data = dm.load(path)
    assert "_load_error" in data
    assert path.read_text(encoding="utf-8") == "{not json"


def test_normalize_drops_dangling_references_and_dedupes_keys():
    data = dm.normalize({
        "locations": [{"key": "pc", "name": "PC"}, {"key": "pc", "name": "PC 2"}],
        "transports": [{"key": "st", "name": "Syncthing"}],
        "datasets": [{"name": "Notes", "places": [
            {"location": "pc", "role": "nonsense", "transport": "gone"},
            {"location": "pc", "role": "backup"},
            {"location": "nowhere", "role": "master"},
        ]}],
    })
    assert [l["key"] for l in data["locations"]] == ["pc", "pc_2"]
    places = data["datasets"][0]["places"]
    assert places == [{"location": "pc", "role": "live", "transport": "", "path": "", "notes": ""}]
    assert data["datasets"][0]["key"] == "notes"


def test_removing_location_and_transport_cascades():
    data = dm.default_map()
    dm.remove_transport(data, "onedrive")
    music = dm.find(data["datasets"], "musicbee")
    assert dm.place_at(music, "cloud")["transport"] == ""
    dm.remove_location(data, "cloud")
    assert dm.place_at(music, "cloud") is None
    assert all(l["key"] != "cloud" for l in data["locations"])


def test_warnings():
    assert dm.warnings_for({"places": []})
    ok = {"places": [
        {"location": "pc", "role": "master", "transport": "", "path": "", "notes": ""},
        {"location": "nas", "role": "backup", "transport": "rb", "path": "", "notes": ""},
    ]}
    assert dm.warnings_for(ok) == []
    live_only = {"places": [{"location": "pc", "role": "live", "transport": "st", "path": "", "notes": ""}]}
    assert any("deletions" in w for w in dm.warnings_for(live_only))
    central = {"places": [{"location": "nas", "role": "server", "transport": "", "path": "", "notes": ""},
                          {"location": "pc", "role": "client", "transport": "", "path": "", "notes": ""}]}
    assert dm.warnings_for(central) == ["No backup"]


def test_all_tool_refs_resolve():
    refs = all_tool_refs()
    assert refs
    for ref, label in refs:
        assert resolve_tool_ref(ref) is not None, label


def test_panel_builds_and_saves(tk_window, tmp_path):
    from ui_data_map_panel import DataMapPanel

    rows = []
    path = tmp_path / "data_map.json"
    panel = DataMapPanel(tk_window, lambda parent, *a: rows.append(a), resolve_tool_ref,
                         map_file=path)
    panel.pack()
    panel.update_idletasks()
    assert rows, "selected dataset's tools are drawn"
    ds = panel.data["datasets"][0]
    dm.set_place(ds, {"role": "backup", "transport": "", "path": "", "notes": "x"}, "nas")
    panel._save()
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert dm.place_at(saved["datasets"][0], "nas")["notes"] == "x"
    panel.destroy()


def _panel(tk_window, tmp_path):
    from ui_data_map_panel import DataMapPanel

    panel = DataMapPanel(tk_window, lambda parent, *a: None, resolve_tool_ref,
                         map_file=tmp_path / "data_map.json")
    panel.pack(fill="both", expand=True)
    panel.update_idletasks()
    return panel


def test_selecting_repaints_rows_without_rebuilding_the_map(tk_window, tmp_path):
    panel = _panel(tk_window, tmp_path)
    first, second = (d["key"] for d in panel.data["datasets"][:2])
    map_widgets = [str(w) for w in panel._content.winfo_children()]
    rows = {k: str(r["name"]) for k, r in panel._rows.items()}

    panel._select(second)
    panel.update_idletasks()
    assert [str(w) for w in panel._content.winfo_children()] == map_widgets
    assert {k: str(r["name"]) for k, r in panel._rows.items()} == rows
    assert panel._rows[second]["bar"].winfo_manager() == "pack"
    assert panel._rows[first]["bar"].winfo_manager() == ""
    assert panel._rows[second]["name"].cget("bg") != panel._rows[first]["name"].cget("bg")
    panel.destroy()


def test_each_detail_page_is_built_once_and_raised(tk_window, tmp_path):
    panel = _panel(tk_window, tmp_path)
    keys = [d["key"] for d in panel.data["datasets"][:3]]
    for k in keys:
        panel._select(k)
    pages = dict(panel._detail_pages)
    for k in reversed(keys):
        panel._select(k)
    assert panel._detail_pages == pages
    assert panel._shown_page is pages[keys[0]]
    panel.destroy()


def test_up_down_step_through_datasets_and_stop_at_the_ends(tk_window, tmp_path):
    panel = _panel(tk_window, tmp_path)
    keys = [d["key"] for d in panel.data["datasets"]]
    assert len(keys) >= 2
    panel._select(keys[0])
    panel.move_selection(-1)
    assert panel.selected == keys[0]
    panel.move_selection(1)
    assert panel.selected == keys[1]
    for _ in range(len(keys) + 3):
        panel.move_selection(1)
    assert panel.selected == keys[-1]
    panel.destroy()


def test_an_edit_rebuilds_with_fresh_pages(tk_window, tmp_path):
    panel = _panel(tk_window, tmp_path)
    keys = [d["key"] for d in panel.data["datasets"][:2]]
    panel._select(keys[1])
    old_page = panel._detail_pages[keys[1]]
    panel._save()
    assert keys[1] in panel._detail_pages and panel._detail_pages[keys[1]] is not old_page
    assert keys[0] not in panel._detail_pages  # built on first select, not on every save
    panel._select(keys[0])
    assert keys[0] in panel._detail_pages
    panel.destroy()


def test_default_map_has_collections_software_and_hardware_groups():
    data = dm.default_map()
    assert [(g["key"], g["kind"]) for g in data["groups"]] == [("collections", "data"),
                                                                ("software", "software"),
                                                                ("hardware", "hardware")]
    groups = {d["key"]: d["group"] for d in data["datasets"]}
    assert groups["resolume"] == "software"
    assert all(g == "collections" for k, g in groups.items() if k != "resolume")
    # Stored in display order: group by group
    order = [d["group"] for d in data["datasets"]]
    assert order == sorted(order, key=["collections", "software"].index)


def test_a_map_from_before_groups_is_migrated():
    data = dm.normalize({
        "locations": [], "transports": [],
        "datasets": [{"key": "resolume", "name": "Resolume"}, {"key": "notes", "name": "Notes"},
                     {"key": "houdini", "name": "Houdini"}],
    })
    assert [g["key"] for g in data["groups"]] == ["collections", "software", "hardware"]
    assert [(d["key"], d["group"]) for d in data["datasets"]] == [
        ("notes", "collections"), ("resolume", "software"), ("houdini", "software")]


def test_groups_saved_by_the_user_are_kept_and_unknown_groups_fall_back():
    data = dm.normalize({
        "groups": [{"key": "apps", "name": "Apps", "kind": "software"},
                   {"key": "mine", "name": "Mine", "kind": "bogus"}],
        "datasets": [{"key": "a", "name": "A", "group": "mine"},
                     {"key": "b", "name": "B", "group": "gone"},
                     {"key": "resolume", "name": "Resolume", "group": "mine"}],
    })
    assert [g["kind"] for g in data["groups"]] == ["software", "data"]
    # No re-sorting of Resolume once groups exist: the user's choice stands
    assert [(d["key"], d["group"]) for d in data["datasets"]] == [
        ("b", "apps"), ("a", "mine"), ("resolume", "mine")]
    assert dm.normalize({"groups": [], "datasets": [{"name": "X"}]})["datasets"][0]["group"] == ""


def test_removing_a_group_moves_its_datasets_to_the_first_one_left():
    data = dm.default_map()
    dm.remove_group(data, "software")
    assert dm.find(data["datasets"], "resolume")["group"] == "collections"
    assert [g for g, _ds in dm.grouped_datasets(data)] == data["groups"]
    dm.remove_group(data, "collections")
    dm.remove_group(data, "hardware")
    assert dm.grouped_datasets(data) == [(None, data["datasets"])]


def test_panel_shows_a_header_per_group(tk_window, tmp_path):
    panel = _panel(tk_window, tmp_path)
    texts = []

    def walk(w):
        for c in w.winfo_children():
            if isinstance(c, __import__("tkinter").Label):
                texts.append(c.cget("text"))
            walk(c)
    walk(panel._content)
    assert any("COLLECTIONS" in t for t in texts)
    assert any("SOFTWARE SETUPS" in t for t in texts)
    # Up/Down cross from the last collection into the software group
    keys = [d["key"] for d in panel.data["datasets"]]
    assert keys[-1] == "resolume"
    panel._select(keys[-2])
    panel.move_selection(1)
    assert panel.selected == "resolume"
    panel.destroy()


def test_dataset_dialog_picks_and_saves_a_group(tk_window):
    from ui_data_map_editors import DatasetDialog

    groups = [("collections", "Collections"), ("software", "Software setups")]
    dialog = DatasetDialog(tk_window, None, [], [], [], groups, "software")
    assert dialog.group.get() == "software"
    dialog.name.set("Houdini")
    dialog.group.set("software")
    dialog._save()
    assert dialog.result["group"] == "software" and dialog.result["key"] == "houdini"
