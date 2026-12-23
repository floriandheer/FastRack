"""More of the Qt Quick hub: mouse, selection, windows and what runs in the background. See test_qml_hub.py."""
import ctypes
import importlib
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest

from test_qml_hub import clean, env, key, make, until  # noqa: F401 (fixtures)


def items(root, test):
    out, stack = [], [root]
    while stack:
        item = stack.pop()
        if item.isVisible() and test(item):
            out.append(item)
        stack.extend(item.childItems())
    return out


def click(env, item, modifier=Qt.NoModifier):
    at = item.mapToScene(item.boundingRect().center())
    QTest.mouseClick(env.window, Qt.LeftButton, modifier, QPoint(int(at.x()), int(at.y())))
    QTest.qWait(40)


def button(env, text):
    found = items(env.window.contentItem(), lambda i: i.property("text") == text and i.metaObject().indexOfSignal("clicked()") >= 0)
    assert found, f"no button {text!r}"
    return found[0]


def test_select_several_and_sort(env):
    ids = [make(env, name=n)["id"] for n in ("Aa", "Bb", "Cc")]
    t = env.tracker
    t.setSearch("")
    t.sortBy("project")
    listed = [p["id"] for p in t.listed]
    assert set(ids) <= set(listed)
    order = [i for i in listed if i in ids]
    t.sortBy("project")
    assert [p["id"] for p in t.listed if p["id"] in ids] == order[::-1]
    listed = [p["id"] for p in t.listed]
    t.choose(listed[0], "")
    t.choose(listed[2], "shift")
    assert set(t.selected_ids) == set(listed[:3])
    t.choose(listed[1], "ctrl")
    assert set(t.selected_ids) == {listed[0], listed[2]}
    env.tracker.star()
    starred = {p["pid"] for p in t.rows if p["starred"]}
    assert {listed[0], listed[2]} <= starred and listed[1] not in starred


def test_archive_and_next_step_from_the_overview(env):
    pid = make(env, name="Boarded")["id"]
    env.tracker.star()
    env.hub.select("OVERVIEW", False)
    board = env.hub.overview
    until(lambda: any(r.get("pid") == pid for r in board._rows.rows))
    board.select(pid)
    before = len(env.opened)
    env.hub.dialogs.auto = lambda *a: 0
    try:
        board.do("nextStep")
        board.do("archive")
    finally:
        env.hub.dialogs.auto = env.answers
    project = env.tracker.db.get_project_by_id(pid)
    assert project["status"] == "archived" and env.archive in Path(project["path"]).parents
    assert board.selected == "" and len(env.opened) >= before


def test_note_goes_to_the_category_log(env, tmp_path, monkeypatch):
    import fastrack_project_explorer as fpe
    monkeypatch.setattr(fpe, "SCRIPT_DIR", tmp_path)
    make(env, name="Noted")
    monkeypatch.setattr(env.hub.dialogs, "auto", lambda kind, *a: "tried it" if kind == "text" else 0)
    env.tracker.do("log")
    text = (tmp_path / "notes" / "visual_notes.txt").read_text(encoding="utf-8")
    assert "tried it" in text and "Noted" in text


def test_deck_window(env):
    from PySide6.QtGui import QGuiApplication
    make(env, name="Decked")
    before = set(QGuiApplication.topLevelWindows())
    env.tracker.do("deck")
    QTest.qWait(80)
    deck = [w for w in QGuiApplication.topLevelWindows() if w not in before and w.isVisible()]
    assert len(deck) == 1
    deck[0].close()


def test_mode_switch(env, monkeypatch):
    env.hub.select("AUDIO", False)
    index = next(i for i, t in enumerate(env.hub.tools) if t["module"])
    module, saved = importlib.import_module(env.hub.tools[index]["module"]), []
    monkeypatch.setattr(module.ConfigManager, "update_settings", lambda _s, **o: saved.append(o))
    monkeypatch.setattr(type(env.hub), "_is_mode_locked", lambda _s, _m: False)
    assert env.hub.setMode(index, "in") and saved == [{"last_mode": "in"}]


def test_sidebar_shift_click_and_header(env):
    env.hub.select("VISUAL", False)
    QTest.qWait(60)
    env.window.grabWindow()         # lays everything out, also on a locked screen
    tile = items(env.window.contentItem(), lambda i: i.property("text") == "Web" and i.height() < 40)[0]
    click(env, tile, Qt.ShiftModifier)
    assert set(env.hub.session.categories) == {"VISUAL", "WEB"}
    env.window.grabWindow()
    click(env, items(env.window.contentItem(), lambda i: i.property("text") == "Audio" and i.height() < 40)[0])
    assert list(env.hub.session.categories) == ["AUDIO"]


def test_function_keys(env, monkeypatch):
    done = []
    hub = type(env.hub)
    monkeypatch.setattr(hub, "open_help", lambda s: done.append("help"))
    monkeypatch.setattr(hub, "open_logs_folder", lambda s, *a: done.append("logs"))
    key(env, Qt.Key_F1)
    key(env, Qt.Key_L, Qt.ControlModifier)
    assert done == ["help", "logs"]
    key(env, Qt.Key_Comma, Qt.ControlModifier)
    QTest.qWait(80)
    window = env.hub._settings_window
    assert window.winfo_exists()
    QTest.keyClick(window._popup, Qt.Key_Escape)
    QTest.qWait(40)
    assert not window.winfo_exists()


@pytest.mark.skipif(sys.platform != "win32", reason="asks Windows for the key")
def test_only_a_pressed_f11_goes_fullscreen(env, monkeypatch):
    from PySide6.QtGui import QWindow
    env.window.showNormal()
    monkeypatch.setattr(ctypes.windll.user32, "GetAsyncKeyState", lambda _k: 0, raising=False)
    key(env, Qt.Key_F11)            # posted by the Startup Apps watcher
    assert env.window.visibility() != QWindow.FullScreen
    monkeypatch.setattr(ctypes.windll.user32, "GetAsyncKeyState", lambda _k: -32768)
    key(env, Qt.Key_F11)
    assert env.window.visibility() == QWindow.FullScreen and env.hub.config_manager.config["qml_fullscreen"]
    key(env, Qt.Key_F11)
    assert env.window.visibility() == QWindow.Maximized and not env.hub.config_manager.config["qml_fullscreen"]
    env.window.showNormal()
    env.window.resize(1500, 900)
    QTest.qWait(60)


def test_background_work_starts_and_folders_sync_on_activation(env, monkeypatch):
    import profile_backup
    import startup_apps_manager
    started = []
    monkeypatch.setattr(profile_backup.AutoBackup, "start", lambda s: started.append("backup"))
    monkeypatch.setattr(startup_apps_manager, "start_reopen_watch", lambda: started.append("watch") or (True, ""))
    monkeypatch.setattr(env.hub, "live", True)
    monkeypatch.setattr(env.hub.dialogs, "auto", lambda *a: 0)
    (env.work / "Visual" / "2026-02-03_CG_Nova_Synced").mkdir()
    env.hub._last_sync = -1e9
    env.hub.start()
    until(lambda: any(p["project_name"] == "Synced" for p in env.tracker.db.get_all_projects()), 5000)
    until(lambda: {"backup", "watch"} <= set(started), 6000)


@pytest.mark.skipif(sys.platform != "win32", reason="looks for the window through the Windows API")
def test_print_preview_opens_in_its_own_process(env):
    import ctypes
    from ctypes import wintypes
    from qml_hub import bridge
    project = make(env, name="Printed")
    assert env.work in Path(project["path"]).parents
    user32 = ctypes.windll.user32
    process = subprocess.Popen([sys.executable, "-X", "utf8", bridge.__file__, "print", project["id"]])

    user32.FindWindowW.restype = wintypes.HWND

    def shown():        # by title: a venv's python.exe hands over to a second process, so the ids differ
        assert process.poll() is None, "it ended without showing a window"
        handle = user32.FindWindowW(None, "Print - Printed")
        return handle if handle and user32.IsWindowVisible(wintypes.HWND(handle)) else None
    try:
        until(shown, 10000)
        user32.PostMessageW(wintypes.HWND(shown()), 0x10, 0, 0)     # WM_CLOSE
        assert process.wait(8) == 0
    finally:
        if process.poll() is None:
            process.kill()


def test_sidebar_tiles_and_strips(env, monkeypatch):
    env.hub.select("PHOTO", False)
    QTest.qWait(60)
    env.window.grabWindow()
    by_name = lambda name: next((i for i in items(env.window.contentItem(), lambda i: i.objectName() == name)), None)
    square, banner = by_name("tile_VISUAL"), by_name("tile_OVERVIEW")
    assert square.height() > 100 and square.width() > 100 and banner.width() > 2 * square.width()
    assert by_name("folderStrip").property("text").startswith("Photo") and by_name("settingsStrip")
    bottom = lambda i: i.mapToScene(QPointF(0, i.height())).y()
    assert bottom(by_name("notesStrip")) > bottom(by_name("tile_DATA"))
    done = []
    monkeypatch.setattr(type(env.hub), "open_note", lambda _s, key: done.append(key))
    bar = by_name("notesStrip")
    while bar.metaObject().indexOfProperty("boxHeight") < 0:
        bar = bar.parentItem()
    env.window.grabWindow()
    bar.setProperty("contentY", max(0, bar.property("contentHeight") - bar.height()))
    env.window.grabWindow()
    click(env, by_name("notesStrip"))
    assert done == ["PHOTO"]
    env.hub.select("VISUAL", False)
    QTest.qWait(40)
    assert by_name("settingsStrip") is None and by_name("notesStrip").property("text") == "Visual Notes"
    assert env.warnings == []


def test_log_fills_and_unfolds(env):
    lines = lambda: [r["line"] for r in env.hub._log.rows]
    env.hub.start()
    assert "FastRack ready" in lines()
    env.hub.select("DATA", False)
    env.hub.refresh()
    assert lines()[-1] == "Data map reloaded"
    env.hub.setLogOpen(True)
    QTest.qWait(80)
    env.window.grabWindow()
    root = env.window.property("footer")
    assert items(root, lambda i: i.property("text") == "Data map reloaded")
    env.hub.setLogOpen(False)
    QTest.qWait(500)        # Data's rows are made in the background; leaving before that makes Qt warn
    assert env.warnings == []


def test_plus_button_starts_a_project(env):
    env.hub.select("VISUAL", False)
    QTest.qWait(60)
    env.window.grabWindow()
    plus = items(env.window.contentItem(), lambda i: i.objectName() == "newProject")[0]
    click(env, plus)
    assert env.hub.creation.active
    env.hub.creation.cancel()
    env.hub.select("VISUAL", False)
    env.hub.select("WEB", True)         # which category would it be for?
    QTest.qWait(40)
    assert not items(env.window.contentItem(), lambda i: i.objectName() == "newProject")
    env.hub.select("VISUAL", False)
    assert env.warnings == []
