"""The Hardware page of the Data Manager, on a made-up hardware folder."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from test_qml_hub import clean, env, key, until  # noqa: F401 (fixtures)
from test_qml_hub_more import click, items, named

import shared_data_map as dm
from qml_hub import datamap

FILES = ("Denon/DN-SC2000/SC2000_Traktor_MIDI.zip", "Denon/DN-SC2000/READ_ME.pdf", "Denon/DN-SC2000/_OLD/one.tsi",
         "HP ZBook/Camera driver.exe", "HP ZBook/Mouse driver.exe", "Epson TM-T70II/TM-T70II_CD600.zip", "Wacom Intuos Pro M/Backup.wacomprefs")


@pytest.fixture
def hardware(env, tmp_path, monkeypatch):
    root = tmp_path / "Hardware"
    for name in FILES:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(b"x")
    data, shown = env.hub.dataMap, []
    before = dm.load()
    monkeypatch.setattr(data, "_hardware_root", lambda: str(root))
    monkeypatch.setattr(data, "_pipeline_root", None)
    monkeypatch.setattr(data, "_app_names", lambda: ["Traktor Pro"])
    monkeypatch.setattr(datamap, "reveal_path", lambda path: shown.append(path) or True)
    env.hub.settings.config.setdefault("software_sync", {})
    monkeypatch.setitem(env.hub.settings.config["software_sync"], "mapped_hardware_path", str(root))
    data.rescan_pipeline()
    until(lambda: data._hardware_state == "ok")
    yield type("Hardware", (), dict(root=root, data=data, shown=shown))
    env.hub.frames.leave()
    env.hub.placeList.turn_to("home")
    dm.save(before)
    data.reload()
    data._hardware, data._hardware_state = {}, "idle"
    env.hub.select("OVERVIEW", False)
    QTest.qWait(400)
    assert env.warnings == []


def rows(hardware):
    return {r["name"]: r for r in hardware.data.deviceRows}


def test_every_folder_shows_with_its_files(env, hardware):
    found = rows(hardware)
    assert list(found) == ["Denon DN-SC2000", "Epson TM-T70II", "HP ZBook", "Wacom Intuos Pro M"] and all(r["new"] for r in found.values())
    assert [l["text"] for l in found["Denon DN-SC2000"]["links"]] == ["Folder", "Mapping", "Manual"]
    assert [l["text"] for l in found["HP ZBook"]["links"]] == ["Folder", "Drivers \u00b7 2"]
    assert [l["text"] for l in found["Wacom Intuos Pro M"]["links"]] == ["Folder", "Settings backup"]


def test_the_page_opens_files_and_only_shows_a_driver(env, hardware):
    env.hub.show_device("")
    QTest.qWait(120)
    assert env.hub.view == "data" and env.hub.placeList.dataPage == env.hub.placeList.active == "hardware" and env.hub.folderLabel == "Folder"

    def button(device, text):
        return items(named(env, f"device-{device}"), lambda i: i.objectName() != "" or i.property("text") == text and i.property("hint") is not None and i.property("base") is not None)

    def press(device, text):
        click(env, next(i for i in button(device, text) if i.property("text") == text))
    press("Denon DN-SC2000", "Mapping")
    assert [str(p) for p in env.opened] == [str(hardware.root / "Denon" / "DN-SC2000" / "SC2000_Traktor_MIDI.zip")]
    press("Epson TM-T70II", "Driver")
    assert hardware.shown == [str(hardware.root / "Epson TM-T70II" / "TM-T70II_CD600.zip")] and len(env.opened) == 1
    press("Denon DN-SC2000", "Add")
    ds = dm.find(dm.load()["datasets"], hardware.data.selectedKey)
    assert (ds["name"], ds["folder"], ds["app"]) == ("Denon DN-SC2000", "Denon/DN-SC2000", "Traktor Pro")
    assert hardware.data.details["green"]["text"] == "Open folder" and hardware.data.newDevices == 3


def test_add_all_and_the_keys_stay_with_the_devices(env, hardware):
    env.hub.show_device("")
    hardware.data.addDevice("")
    assert hardware.data.newDevices == 0 and hardware.data.onDevice
    env.window.enter("content")
    first = hardware.data.selectedKey
    key(env, Qt.Key_Down)
    assert hardware.data.selectedKey != first and hardware.data.onDevice
    for _ in range(6):
        key(env, Qt.Key_Up)
    assert hardware.data.selectedKey == first
    hardware.data.addDevice("")
    assert len(hardware.data.deviceRows) == 4, "never twice"


def test_the_program_has_a_button_for_its_device(env, hardware):
    hardware.data.addDevice("Denon/DN-SC2000")
    hardware.data.data["datasets"].append({**dm.normalize({"datasets": [{"key": "tp", "name": "Traktor files", "app": "Traktor Pro"}]})["datasets"][0]})
    hardware.data.select("tp")
    assert [d["text"] for d in hardware.data.details["devices"]] == ["Denon DN-SC2000"]


def test_a_renamed_folder_is_found_again(env, hardware):
    hardware.data.addDevice("Wacom Intuos Pro M")
    ds = hardware.data._dataset(hardware.data.selectedKey)
    ds["folder"] = "Wacom"
    hardware.data._save()
    assert "isn't there" in next(r for r in hardware.data.deviceRows if r["key"])["gapText"]
    hardware.data.rescan_pipeline()
    until(lambda: hardware.data._hardware_state == "ok" and dm.find(dm.load()["datasets"], ds["key"])["folder"] != "Wacom")
    assert dm.find(dm.load()["datasets"], ds["key"])["folder"] == "Wacom Intuos Pro M"


def test_find_opens_the_device_and_its_mapping(env, hardware):
    finder = env.hub.finder
    finder.start()

    def first(text):
        finder.search(text)
        return finder.rows.rows[0]["name"]
    assert first("denon") == "Denon DN-SC2000"
    finder.run(0, False)
    assert str(env.opened[-1]) == str(hardware.root / "Denon" / "DN-SC2000")
    assert first("midi mapping") == "Denon DN-SC2000 mapping"
    finder.run(0, False)
    assert str(env.opened[-1]).endswith("SC2000_Traktor_MIDI.zip")
    finder.run(0, True)
    assert env.hub.placeList.dataPage == "hardware"


def test_the_dashboard_is_back_after_leaving(env, hardware):
    env.hub.show_device("")
    env.hub.select("AUDIO", False)
    env.hub.select("DATA", False)
    assert env.hub.placeList.dataPage == "home"
    env.window.enter("tools")
    QTest.qWait(120)
    assert env.hub.placeList.dataPage == "collections"
    key(env, Qt.Key_Down)
    QTest.qWait(120)
    assert env.hub.placeList.dataPage == "software"
    key(env, Qt.Key_Down)
    QTest.qWait(120)
    assert env.hub.placeList.dataPage == "hardware"
    env.window.leaveList()
    assert env.hub.placeList.dataPage == "home"
