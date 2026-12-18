"""Hardware: devices in the Data Manager. Each one's files (driver,
preference backups, manuals) live in its folder under the hardware path
(P:\\Hardware). That path is listed, never scanned into datasets: the user
adds the devices they care about. A known device (Wacom) gets its driver
folder, preferences folder and utility filled in."""

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import shared_data_map as dm  # noqa: E402
import shared_hardware as hw  # noqa: E402
import shared_pipeline_files as pf  # noqa: E402
from ui_pipeline_categories import resolve_tool_ref  # noqa: E402


def _wait(panel, done, timeout=5.0):
    end = time.time() + timeout
    while not done() and time.time() < end:
        panel.update()
        time.sleep(0.02)
    assert done()


def _labels(widget):
    out = []
    for child in widget.winfo_children():
        if child.winfo_class() == "Label":
            out.append(child)
        out.extend(_labels(child))
    return out


def _wacom(folder="Wacom", **extra):
    return dict({"key": "wacom", "name": "Wacom Intuos Pro", "icon": "", "group": "hardware",
                 "folder": folder, "places": [], "tools": []}, **extra)


def test_hardware_path_defaults_to_next_to_the_software_path():
    assert hw.default_root(os.path.join("P:" + os.sep, "Software")) == os.path.join("P:" + os.sep,
                                                                                    "Hardware")
    assert hw.default_root("") == ""


def test_a_map_saved_before_hardware_gets_the_group_once():
    saved = {"version": 2, "groups": [{"key": "collections", "name": "Collections", "kind": "data"}],
             "datasets": []}
    data = dm.normalize(saved)
    assert [(g["key"], g["kind"]) for g in data["groups"]] == [("collections", "data"),
                                                                ("hardware", "hardware")]
    # Deleted after that (saved as version 3): it stays deleted
    dm.remove_group(data, "hardware")
    assert [g["key"] for g in dm.normalize(data)["groups"]] == ["collections"]


def test_device_fields_are_kept():
    data = dm.normalize({"groups": [{"key": "hardware", "name": "Hardware", "kind": "hardware"}],
                         "datasets": [_wacom(program_dir="%ProgramFiles%\\Tablet\\Wacom",
                                             settings_dir="%APPDATA%\\WTablet",
                                             utility="%ProgramFiles%\\Tablet\\Wacom\\PrefUtil.exe")]})
    ds = data["datasets"][0]
    assert ds["settings_dir"] == "%APPDATA%\\WTablet" and ds["utility"].endswith("PrefUtil.exe")
    assert dm.group_kind(data, ds) == "hardware"


def test_a_device_needs_a_folder_but_no_places():
    assert dm.warnings_for(_wacom(folder=""), kind="hardware") == [
        "No device folder: the driver and preference backups have nowhere to live"]
    assert dm.warnings_for(_wacom(), kind="hardware") == []
    # Copied somewhere too: then the usual checks apply
    places = [{"location": "nas", "role": "mirror", "transport": "", "path": "", "notes": ""}]
    assert dm.warnings_for(_wacom(places=places), kind="hardware")


def test_the_software_scan_never_claims_a_device_folder():
    data = dm.default_map()
    data["datasets"].append(_wacom())
    changes = pf.merge(data, ["Wacom"], [], root="P:\\Software", synced=set())
    assert changes == ["added Wacom"]
    software = pf.linked_dataset(data, "Wacom")
    assert software["group"] == "software" and software["key"] != "wacom"


def test_wacom_preset_fills_only_what_exists_and_never_overwrites():
    present = {hw.expand("%ProgramFiles%\\Tablet\\Wacom"), hw.expand("%APPDATA%\\WTablet")}
    ds = _wacom(icon=hw.DEVICE_ICON, notes="mine")
    filled = hw.apply_preset(ds, platform="win32", exists=lambda p: p in present)
    assert ds["program_dir"] == "%ProgramFiles%\\Tablet\\Wacom"
    assert ds["settings_dir"] == "%APPDATA%\\WTablet"
    assert "utility" not in ds            # PrefUtil.exe isn't there
    assert ds["icon"] == "🖊️" and ds["notes"] == "mine"
    assert "notes" not in filled
    # Matched by folder too; unknown devices are left alone
    assert hw.find_preset("Pen tablet", "Wacom")["key"] == "wacom"
    assert hw.find_preset("Printer", "Printer") is None
    assert hw.apply_preset({"name": "Printer", "folder": "Printer"}) == []
    assert hw.app_label({"name": "Wacom", "utility": "C:\\x\\PrefUtil.exe"}) == "Back up / restore prefs"
    assert hw.app_label({"name": "Wacom", "utility": "C:\\x\\Other.exe"}) == "Other"
    assert hw.app_label({"name": "Printer", "utility": "/opt/tool"}) == "tool"
    assert hw.app_label({"name": "Wacom", "configure": "C:\\x\\Professional_CPL.exe"},
                        "configure") == "Configure tablet"
    assert hw.app_label({"name": "Printer", "configure": "C:\\x\\Setup.exe"}, "configure") == "Configure"


def test_panel_lists_device_files_without_adding_devices(tk_window, tmp_path):
    from ui_data_map_panel import DataMapPanel

    hardware = tmp_path / "Hardware"
    (hardware / "Wacom").mkdir(parents=True)
    (hardware / "Wacom" / "Backup.wacomprefs").write_bytes(b"x")
    (hardware / "Printer").mkdir()
    driver = tmp_path / "Tablet" / "Wacom"
    driver.mkdir(parents=True)
    map_file = tmp_path / "data_map.json"
    data = dm.default_map()
    data["datasets"].append(_wacom(program_dir=str(driver), utility=str(driver / "PrefUtil.exe"),
                                   configure=str(driver / "Professional_CPL.exe")))
    dm.save(data, map_file)
    before = len(dm.load(map_file)["datasets"])

    panel = DataMapPanel(tk_window, lambda parent, *a: None, resolve_tool_ref, map_file=map_file,
                         hardware_root=lambda: str(hardware))
    panel.pack(fill="both", expand=True)
    _wait(panel, lambda: panel._hardware_state == "ok")
    # Printer is in P:\Hardware but nobody added it
    assert len(panel.data["datasets"]) == before
    assert sorted(panel._hardware) == ["printer", "wacom"]

    panel._select("wacom")
    panel.update_idletasks()
    texts = [w.cget("text") for w in _labels(panel._shown_page)]
    assert "PIPELINE FILES" in texts
    assert any("Backup.wacomprefs" in t for t in texts)
    assert "Program folder" in texts and "Back up / restore prefs ↗" in texts
    assert "Configure tablet ↗" in texts
    chips = panel._rows["wacom"]["link_chips"]
    assert [c.cget("text") for c in chips] == ["Pipeline", "Program", "Configure"]
    # Each in its own slot: AppData's stays empty, so Configure is in the 4th
    assert [c.grid_info()["column"] for c in chips] == [0, 1, 3]
    assert chips[2].cget("fg") == panel._accent != chips[0].cget("fg")
    assert panel._row_link_targets(dm.find(panel.data["datasets"], "wacom"))[0][1] == \
        str(hardware / "Wacom")
    panel.destroy()


def test_dataset_dialog_switches_folder_root_with_the_group(tk_window):
    from ui_data_map_editors import DatasetDialog

    groups = [("software", "Software setups"), ("hardware", "Hardware")]
    kinds = {"software": "software", "hardware": "hardware"}
    dialog = DatasetDialog(tk_window, None, [], [], [], groups, "software",
                           pipeline_folders=["Blender"], pipeline_root="P:\\Software",
                           hardware_folders=["Printer", "Wacom"], hardware_root="P:\\Hardware",
                           group_kinds=kinds)
    name, _box, hint = dialog._folder_row
    assert name.cget("text") == "Pipeline folder" and hint.cget("text") == "in P:\\Software"
    assert not dialog._device_rows[0][0].winfo_manager()
    dialog.group.set("hardware")
    dialog._kind_changed()
    assert name.cget("text") == "Device folder" and hint.cget("text") == "in P:\\Hardware"
    assert [v for v, _l in dialog._folder_pick._choices] == ["Printer", "Wacom"]
    assert dialog._device_rows[0][0].winfo_manager() == "grid"
    dialog.name.set("Wacom")
    dialog.folder.set("Wacom")
    dialog.device_vars["settings_dir"].set("%APPDATA%\\WTablet")
    dialog._save()
    assert dialog.result["folder"] == "Wacom" and dialog.result["group"] == "hardware"
    assert dialog.result["settings_dir"] == "%APPDATA%\\WTablet"
