"""Hardware: devices in the Data Manager. Each one's files (driver,
preference backups, manuals) live in its folder under the hardware path
(P:\\Hardware). That path is listed, never scanned into datasets: the user
adds the devices they care about. A known device (Wacom) gets its driver
folder, preferences folder and utility filled in."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import shared_data_map as dm  # noqa: E402
import shared_hardware as hw  # noqa: E402
import shared_pipeline_files as pf  # noqa: E402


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


def _tree(root, *files):
    for name in files:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")


def test_devices_are_the_folders_and_a_brand_holds_several(tmp_path):
    _tree(tmp_path, "Denon/DN-SC2000/map.tsi", "Denon/_OLD/x.zip", "HP ZBook/a.exe", "HP ZBook/_OLD/b.exe", "_OLD/c/d.exe")
    (tmp_path / "Empty").mkdir()
    assert [f.name for f in hw.scan_devices(str(tmp_path))] == ["Denon/DN-SC2000", "Empty", "HP ZBook"]
    assert hw.scan_devices(str(tmp_path / "gone")) is None
    assert hw.device_name("Denon\\DN-SC2000") == "Denon DN-SC2000"
    assert hw.device_path(str(tmp_path), "Denon/DN-SC2000") == str(tmp_path / "Denon" / "DN-SC2000")


def test_what_a_file_is_for():
    kinds = {"SC2000_Traktor_MIDI.zip": "mapping", "STEMS.tsi": "mapping", "READ_ME_-_Upload_Instructions-v1.25..pdf": "manual",
             "Nikon Z7II.pdf": "manual", "SpyderXElite Licence Code.pdf": "licence", "Backup.wacomprefs": "settings",
             "Asus_Xonar_U3.zip": "driver", "WacomTablet_6.4.10-3 (Intuos Pro M PTH-651).exe": "driver", "bitmap.zip": "driver", "photo.raw": ""}
    assert {name: hw.kind_of(name) for name in kinds} == kinds
    entries = [pf.Entry("old.exe", False, 1, 1.0), pf.Entry("new.exe", False, 1, 2.0), pf.Entry("a.pdf", False), pf.Entry("x.exe", True)]
    found = hw.files_by_kind(entries)
    assert list(found) == ["manual", "driver"] and [e.name for e in found["driver"]] == ["new.exe", "old.exe"]


def test_a_mapping_says_which_app():
    apps = ["Resolume Arena", "Traktor Pro"]
    assert hw.works_with([pf.Entry("SC2000_Traktor_MIDI.zip", False)], apps) == "Traktor Pro"
    assert hw.works_with([pf.Entry("midi.zip", False)], apps) == ""


def test_a_renamed_folder_is_linked_again_only_without_doubt():
    wacom, printer, denon = _wacom(), {"name": "Printer", "folder": "Printer"}, {"name": "Denon", "folder": "Denon"}
    changes = hw.relink([wacom, printer, denon], ["Wacom Intuos Pro M", "Epson TM-T70II", "Denon/DN-SC2000"])
    assert (wacom["folder"], printer["folder"], denon["folder"]) == ("Wacom Intuos Pro M", "Printer", "Denon/DN-SC2000")
    assert len(changes) == 2
    two = _wacom()
    assert hw.relink([two], ["Wacom One", "Wacom Two"]) == [] and two["folder"] == "Wacom"
    assert hw.relink([two], ["Wacom", "Wacom Two"]) == []
