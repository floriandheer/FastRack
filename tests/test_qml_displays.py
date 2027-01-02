"""The page of Display Profiles (qml_hub/display_tools.py), on two made-up monitors."""
import datetime as dt
import os
import shutil
import sys

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

from test_display_profiles import _desc, _xyz, make_icc
from test_qml_computer import bar  # noqa: F401 (a fixture)
from test_qml_frames import finish, fresh, windows_tool, words  # noqa: F401 (fresh: a fixture)
from test_qml_hub import Program, clean, env, key  # noqa: F401 (fixtures)
from test_qml_hub_more import click, named
from test_qml_more_tools import settled, shown


@pytest.fixture
def desk(env, tmp_path, monkeypatch, bar):  # noqa: F811
    """Two monitors and the color folder of Windows. uses: {stable_id: the profile it uses}."""
    import shared_display_profiles as dp
    from types import SimpleNamespace
    folder = tmp_path / "color"
    folder.mkdir()
    left = dp.Display("\\\\.\\DISPLAY1", "L", "", model="BenQ SW270C", serial="AB12345678", pnp_id="BNQ", primary=True, width=1920, height=1080)
    right = dp.Display("\\\\.\\DISPLAY2", "R", "", model="DELL U2720Q", serial="CD99887766", pnp_id="DEL", x=1920, width=1920, height=1080)
    dp.assign_positions([left, right])
    desk = SimpleNamespace(dp=dp, left=left, right=right, all=[left, right], uses={}, loaded=[], folder=folder, bar=bar)

    def spyder(name, day):
        (folder / name).write_bytes(make_icc({"desc": _desc(name), "lumi": _xyz(1, 120, 1)}, created=dt.datetime(2026, 1, 1) + dt.timedelta(days=day)))
        return str(folder / name)
    desk.spyder = spyder
    monkeypatch.setattr(dp, "get_store_dir", lambda: tmp_path / "store")
    monkeypatch.setattr(dp, "color_directory", lambda: str(folder))
    monkeypatch.setattr(dp, "list_displays", lambda: list(desk.all))
    monkeypatch.setattr(dp, "get_default_profile", lambda d: desk.uses.get(d.stable_id, ""))
    monkeypatch.setattr(dp, "set_default_profile", lambda d, name: desk.uses.update({d.stable_id: name}))
    monkeypatch.setattr(dp, "disassociate_profile", lambda d, name: True)
    monkeypatch.setattr(dp, "install_profile", lambda src, name=None: shutil.copy2(src, folder / (name or os.path.basename(src))))
    monkeypatch.setattr(dp, "uninstall_profile", lambda name: os.remove(folder / name))
    monkeypatch.setattr(dp, "load_calibration", lambda d, path: desk.loaded.append((d.position, os.path.basename(path))) or True)
    desk.ref = windows_tool(monkeypatch, "display_profiles")
    return desk


def run(monkeypatch, frame, desk):
    """The job that was started last, here."""
    import PipelineScript_Global_DisplayProfiles as tool
    monkeypatch.setattr(sys, "argv", ["tool", *Program.started[-1].command[-2:]])
    desk.bar.clear()
    code = tool.main()
    finish(frame, {"result": desk.bar.get("text", ""), "attention": desk.bar.get("attention", False)})
    settled(frame)
    return code


def used(desk, display, *days):
    """Calibrations of these days, saved: the last one is in use."""
    store = desk.dp.ProfileStore.load()
    for day in days:
        desk.dp.save_calibration(store, display, desk.spyder("Spyder.icm", day))


def test_save_what_spyder_made_and_go_back(env, desk, monkeypatch):
    used(desk, desk.left, 1, 40)
    used(desk, desk.right, 2)
    desk.spyder("BenQ-1.icm", 80)
    desk.uses[desk.left.stable_id] = "BenQ-1.icm"
    frame = shown(env, desk.ref)
    assert words(env, "toolTitle") == "Display Profiles"
    assert [(t["name"], t["tone"], t["on"]) for t in frame.tiles] == [("Left", "warning", True), ("Right", "good", False)]
    assert [(r["name"], r["on"]) for r in frame.rows.rows] == [("BenQ-1.icm", True), ("Left_2026-02-10_120cd.icm", False), ("Left_2026-01-02_120cd.icm", False)]
    assert words(env, "toolGo") == "Save this calibration" and "Left_2026-03-22_120cd.icm" in words(env, "toolSays")
    click(env, named(env, "toolGo"))
    assert run(monkeypatch, frame, desk) == 0
    assert desk.uses[desk.left.stable_id] == "Left_2026-03-22_120cd.icm" and desk.loaded[-1] == ("Left", "Left_2026-03-22_120cd.icm")
    assert frame.chosen == ["Left_2026-03-22_120cd.icm"] and not frame.can and words(env, "toolGo") == "Use this profile"
    key(env, Qt.Key_Down)
    key(env, Qt.Key_Down)
    key(env, Qt.Key_Space)
    assert words(env, "toolGo") == "Use this profile" and frame.can
    click(env, named(env, "toolGo"))
    os.remove(desk.folder / "Left_2026-01-02_120cd.icm")            # it comes back from the archive
    assert run(monkeypatch, frame, desk) == 0
    assert desk.uses[desk.left.stable_id] == "Left_2026-01-02_120cd.icm" and (desk.folder / "Left_2026-01-02_120cd.icm").exists()
    assert desk.uses[desk.right.stable_id] == "Right_2026-01-03_120cd.icm"


def test_the_other_monitor_by_keyboard_by_click_and_its_name(env, desk):
    used(desk, desk.left, 1)
    used(desk, desk.right, 2, 3)
    frame = shown(env, desk.ref)
    key(env, Qt.Key_Right)
    settled(frame)
    assert frame.now["label"] == "Right" and frame.chosen == ["Right_2026-01-04_120cd.icm"]
    click(env, named(env, f"toolTile-{desk.left.stable_id}"))
    settled(frame)
    assert frame.now["label"] == "Left" and frame.rows.count == 1
    frame.put("label", "Photo screen")
    settled(frame)
    assert frame.tiles[0]["name"] == "Photo screen" and "Photo-screen_" in words(env, "toolSettled").replace(" ", "-")
    frame.put("label", " ")
    settled(frame)
    assert frame.now["label"] == "Photo screen"
    desk.all.remove(desk.left)                                      # unplugged
    frame.reread()
    settled(frame)
    assert frame.now["label"] == "Right" and len(frame.tiles) == 1


def test_swapped_cables_no_profile_and_a_file_you_pick(env, desk, tmp_path, monkeypatch):
    used(desk, desk.left, 1)
    desk.uses[desk.right.stable_id] = desk.uses[desk.left.stable_id]
    frame = shown(env, desk.ref)
    frame.nextTile(1)
    settled(frame)
    assert frame.tiles[1]["tone"] == "error" and "cables swapped" in words(env, "toolEmpty") and not frame.can
    (tmp_path / "no.icm").write_text("x")
    frame.put("source", str(tmp_path / "no.icm"))
    settled(frame)
    assert "is not a profile" in words(env, "toolEmpty") and not frame.can
    shutil.move(desk.spyder("mine.icm", 9), tmp_path / "mine.icm")
    frame.put("source", str(tmp_path / "mine.icm"))
    settled(frame)
    assert words(env, "toolGo") == "Save this calibration" and frame.can
    click(env, named(env, "toolGo"))
    assert run(monkeypatch, frame, desk) == 0 and desk.uses[desk.right.stable_id] == "Right_2026-01-10_120cd.icm"
    assert frame.now["source"] == "" and frame.rows.count == 1
    desk.all.clear()
    frame.reread()
    settled(frame)
    assert "No monitors found" in words(env, "toolEmpty") and not frame.also and not frame.menu


def test_more_removes_old_ones_and_loads_the_curves(env, desk, monkeypatch):
    from tkinter import messagebox
    used(desk, desk.left, 1, 2, 3, 4)
    frame = shown(env, desk.ref)
    key(env, Qt.Key_Return, Qt.ShiftModifier)
    menu = named(env, "more-old")
    assert menu is not None
    asked = []
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: asked.append(a) or True)
    click(env, menu)
    assert "Remove 2 old profiles" in asked[0][1]
    assert run(monkeypatch, frame, desk) == 0 and desk.bar["text"] == "2 old profiles removed from Windows"
    assert sorted(p.name for p in desk.folder.glob("Left*")) == ["Left_2026-01-04_120cd.icm", "Left_2026-01-05_120cd.icm"] and frame.rows.count == 4
    desk.loaded.clear()
    frame.pressAlso("curves")
    assert run(monkeypatch, frame, desk) == 0 and desk.loaded == [("Left", "Left_2026-01-05_120cd.icm")]
    assert desk.bar["text"] == "Curves of 1 monitor loaded"


def test_identify_shows_a_sign_on_each_monitor(env, desk):
    used(desk, desk.left, 1)
    frame = shown(env, desk.ref)
    click(env, named(env, "toolAlso-identify"))
    signs = [w for w in QGuiApplication.topLevelWindows() if w.objectName() == "monitorSign" and w.isVisible()]
    assert sorted(s.property("modelData").toVariant()["name"] if hasattr(s.property("modelData"), "toVariant") else s.property("modelData")["name"] for s in signs) == ["Left", "Right"]
    frame.unsign()
    settled(frame)
    assert not [w for w in QGuiApplication.topLevelWindows() if w.objectName() == "monitorSign" and w.isVisible()]
