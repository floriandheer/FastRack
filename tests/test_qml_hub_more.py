"""More of the Qt Quick hub: mouse, selection, windows and what runs in the background. See test_qml_hub.py."""
import ctypes
import importlib
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QObject, Q_ARG, QPoint, QPointF, Qt
from PySide6.QtTest import QTest

from test_qml_hub import ROOT, activate, clean, env, key, make, tap, until  # noqa: F401 (fixtures)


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
        env.tracker.do("nextStep")
        env.tracker.do("archive")
    finally:
        env.hub.dialogs.auto = env.answers
    project = env.tracker.db.get_project_by_id(pid)
    assert project["status"] == "archived" and env.archive in Path(project["path"]).parents
    assert board.selected == "" and len(env.opened) >= before
    assert env.tracker.selected_project is None and not env.tracker.details       # off the board, so out of the panel
    assert all(r["pid"] != pid for r in board.rows.rows)


def test_deck_window(env):
    from PySide6.QtGui import QGuiApplication
    make(env, name="Decked")
    before = set(QGuiApplication.topLevelWindows())
    env.tracker.do("deck")
    QTest.qWait(80)
    deck = [w for w in QGuiApplication.topLevelWindows() if w not in before and w.isVisible()]
    assert len(deck) == 1 and deck[0].title() == "Decked"
    for _ in range(3):              # nothing else refers to it: QML would clean it up
        env.engine.collectGarbage()
        QTest.qWait(20)
    assert deck[0] in QGuiApplication.topLevelWindows() and deck[0].isVisible()
    deck[0].close()
    QTest.qWait(40)
    assert env.window.property("decks").toVariant() == []


def test_tools_that_need_a_project_are_not_in_the_tools_list(env):
    from ui_pipeline_categories import PIPELINE_CATEGORIES
    for category in env.hub._keys:
        env.hub.select(category, False)
        data = PIPELINE_CATEGORIES[category]
        for tool in env.hub.tools:
            scripts = data["subcategories"][tool["sub"]]["scripts"] if tool["sub"] else data["scripts"]
            assert scripts[tool["key"]].get("context") != "project", (category, tool["name"])
    env.hub.select("AUDIO", False)
    names = [t["name"] for t in env.hub.tools]
    assert "Traktor Stems" in names and names.count("Import Recording") == 1
    # The keyboard isn't left at a tool that is gone.
    env.window.setProperty("tool", 5)
    env.window.enter("tools")
    env.window.enter("content")
    assert env.window.property("lastLeft") == "tools"
    env.hub.select("PHOTO", False)
    assert env.hub.tools == [] and env.window.property("panel") == "content"
    key(env, Qt.Key_A)
    assert env.window.property("panel") == "categories" and env.window.property("tool") == 0
    assert env.warnings == []


def test_filter_keys_only_work_where_the_filters_show(env):
    t, scopes = env.tracker, lambda: sorted(env.hub.session.scopes)
    env.hub.select("VISUAL", False)
    env.hub.setScopes(["personal", "client"])
    t.setStatus("active")
    for category in ("OVERVIEW", "SANDBOX", "BUSINESS", "DATA"):
        env.hub.select(category, False)
        QTest.qWait(60)
        env.window.home()
        for k in (Qt.Key_1, Qt.Key_2, Qt.Key_QuoteLeft, Qt.Key_5, Qt.Key_6, Qt.Key_7):
            key(env, k)
            assert (scopes(), t.status) == (["client", "personal"], "active"), (category, k)
    env.hub.select("VISUAL", False)
    key(env, Qt.Key_1)
    key(env, Qt.Key_6)
    assert (scopes(), t.status) == (["personal"], "archived")
    key(env, Qt.Key_3)
    key(env, Qt.Key_4)
    assert (scopes(), t.status) == (["client", "personal"], "active")
    QTest.qWait(500)        # Data's rows are made in the background; leaving before that makes Qt warn
    assert env.warnings == []


def test_mode_switch(env, monkeypatch):
    env.hub.select("AUDIO", False)
    index = next(i for i, t in enumerate(env.hub.tools) if t["module"])
    module, saved = importlib.import_module(env.hub.tools[index]["module"]), []
    monkeypatch.setattr(module.ConfigManager, "update_settings", lambda _s, **o: saved.append(o))
    monkeypatch.setattr(type(env.hub), "_is_mode_locked", lambda _s, _m: False)
    assert env.hub.setMode(index, "in") and saved == [{"last_mode": "in"}]


def test_each_filter_is_one_choice(env):
    t, scopes = env.tracker, lambda: sorted(env.hub.session.scopes)
    make(env, "PHYSICAL", name="Filtered")
    env.hub.setScopes(["personal", "client"])
    t.setStatus("active")

    def pick(strip, choice):
        env.window.grabWindow()         # lays everything out, also on a locked screen
        bar = items(env.window.contentItem(), lambda i: i.objectName() == strip)[0]
        click(env, items(bar, lambda i: i.objectName() == "segment-" + choice)[0])
        return bar.property("value")

    for strip, choices, now in (
            ("statusFilter", ("sandbox", "archived", "all", "active"), lambda: t.status),
            ("subtypeFilter", ("Order", "Product", "Project", "all"), lambda: t.subtype),
            ("scopeFilter", ("client", "personal", "all"), lambda: scopes()[0] if len(scopes()) == 1 else "all")):
        for choice in choices:
            assert pick(strip, choice) == now() == choice
            assert pick(strip, choice) == now() == choice       # again: it can't be switched off
    assert any(p["project_name"] == "Filtered" for p in t.listed)
    assert t.settings.get("filter_statuses") == ["active"]


def test_an_archived_project_leaves_the_active_ones(env):
    other, pid = make(env, name="Stays")["id"], make(env, name="Leaves")["id"]
    env.tracker.setStatus("active")
    env.tracker.choose(pid, "")
    env.answers.next = [0, 0]
    env.tracker.do("archive")
    listed = lambda: {p["id"] for p in env.tracker.listed}      # noqa: E731
    assert {other, pid} <= listed()             # until another is picked
    env.tracker.choose(other, "")
    env.tracker.refresh_project_list()
    assert other in listed() and pid not in listed()


def test_two_statuses_saved_by_the_tk_hub_open_as_all(env):
    from qml_hub.tracker import Tracker
    settings, saved = env.tracker.settings, env.tracker.settings.get("filter_statuses")
    try:
        for stored, status in ((["active", "sandbox"], "all"), (["archived"], "archived"), ([], "active")):
            settings.set("filter_statuses", stored)
            fresh = Tracker(env.hub.root, type(env.hub.session)(), lambda *a: None, lambda *a: None)
            assert fresh.status == status
    finally:
        settings.set("filter_statuses", saved)


def test_sidebar_shift_click_and_header(env):
    env.hub.select("VISUAL", False)
    QTest.qWait(60)
    env.window.grabWindow()         # lays everything out, also on a locked screen
    tile = items(env.window.contentItem(), lambda i: i.property("text") == "Web" and i.isVisible())[0]
    click(env, tile, Qt.ShiftModifier)
    assert set(env.hub.session.categories) == {"VISUAL", "WEB"}
    env.window.grabWindow()
    click(env, items(env.window.contentItem(), lambda i: i.property("text") == "Audio" and i.isVisible())[0])
    assert list(env.hub.session.categories) == ["AUDIO"]


def offered(env, command):
    """Is this in the More menu of the selected project?"""
    return any(row["command"] == command for row in env.tracker.details.get("more", []))


def named(env, name):
    env.window.grabWindow()         # lays everything out, also on a locked screen
    return next(iter(items(env.window.contentItem(), lambda i: i.objectName() == name)), None)


def test_every_place_is_on_one_strip(env):
    """The Overview and the Sandbox first, then the categories, Business and the Data Manager last."""
    hub, w = env.hub, env.window
    assert hub._keys[:2] == ["OVERVIEW", "SANDBOX"] and hub._keys[-2:] == ["BUSINESS", "DATA"]
    assert [i["key"] for s in hub.sidebar for i in s["items"]] == hub._keys
    hub.select("VISUAL", False)
    QTest.qWait(40)
    at = [named(env, "place_" + k).mapToScene(QPointF(0, 0)) for k in hub._keys]
    assert len({p.x() for p in at}) == 1 and [p.y() for p in at] == sorted({p.y() for p in at})
    top = named(env, "place_OVERVIEW")
    click(env, top)
    assert hub.view == "overview" and top.property("on") and w.property("panel") == "categories"
    first = hub._keys[2]
    for k, now in ((Qt.Key_Down, "SANDBOX"), (Qt.Key_Down, first), (Qt.Key_Up, "SANDBOX"), (Qt.Key_Up, "OVERVIEW"), (Qt.Key_Up, "OVERVIEW"),
                   (Qt.Key_Left, "OVERVIEW"), (Qt.Key_Right, "OVERVIEW")):
        key(env, k)
        assert hub.session.categories == [now]
    hub.select("OVERVIEW", True)            # never together with a category
    assert hub.session.categories == ["OVERVIEW"]
    hub.select("WEB", True)
    assert hub.session.categories == ["WEB"]
    key(env, Qt.Key_Down)
    key(env, Qt.Key_Down)
    key(env, Qt.Key_Down)
    assert hub.view == "data", "Business, the Data Manager, and there it ends"
    key(env, Qt.Key_O, Qt.ShiftModifier)
    assert hub.view == "overview" and w.property("panel") == "categories"
    assert env.warnings == []


def test_the_sandbox_gives_the_keys_back(env):
    """After its filter, the tags, a note or a click on a file, as on the pages with projects."""
    note = env.work / "_Sandbox" / "keys.txt"
    for file in (note, note.with_name("other.txt")):
        file.write_text("one")
    key(env, Qt.Key_O, Qt.ShiftModifier)
    keys = env.window.activeFocusItem()
    env.hub.select("SANDBOX", False)
    box = env.hub.sandbox
    box.setPlace("")
    box.setView("view_mode", "list")
    box.reload()
    box.select(str(note))
    QTest.qWait(40)

    def field(name, value):
        return next(iter(items(env.window.contentItem(), lambda i: str(i.property(name)).startswith(value))))
    search = field("placeholderText", "Filter by name")
    for item, k in ((search, Qt.Key_Escape), (search, Qt.Key_Return), (search, Qt.Key_Down),
                    (field("placeholderText", "comma-separated"), Qt.Key_Escape), (env.window.findChild(QObject, "sandboxNote").findChild(QObject, "noteArea"), Qt.Key_Escape)):
        item.forceActiveFocus()
        assert env.window.activeFocusItem() is not keys
        key(env, k)
        assert env.window.activeFocusItem() is keys, item.property("placeholderText")
    key(env, Qt.Key_Slash)
    assert search.property("activeFocus")
    click(env, field("text", "other.txt"))
    key(env, Qt.Key_T)
    assert box.gridView, "T is a key again, not a letter in the field"
    box.setView("view_mode", "list")


def test_overview_removed_in_settings(env, monkeypatch):
    import pipeline_layout
    layout = pipeline_layout.remove_item(pipeline_layout.current_layout(), "Overview")
    try:
        with monkeypatch.context() as m:
            m.setattr(pipeline_layout, "current_layout", lambda: layout)
            env.hub._load_sidebar()
        env.hub.select("SANDBOX", False)
        QTest.qWait(40)
        assert "OVERVIEW" not in env.hub._keys and named(env, "place_OVERVIEW") is None and named(env, "place_SANDBOX")
    finally:
        env.hub._load_sidebar()
        env.hub.select("VISUAL", False)


def test_overview_always_opens_on_all_projects(env):
    hub, board = env.hub, env.hub.overview
    make(env, name="OnTheBoard")
    env.tracker.settings.set("overview_category", "Audio")          # what an earlier version kept
    tile = named(env, "place_OVERVIEW")
    ways = {"tile": lambda: click(env, tile), "tile again": lambda: click(env, tile),
            "keys": lambda: key(env, Qt.Key_O, Qt.ShiftModifier),
            "up": lambda: (hub.select(hub._keys[2], False), (hub.moveCategory(-1), hub.moveCategory(-1)))}
    for way, go in ways.items():
        go()
        assert hub.view == "overview" and board.filter == "*" and len(board.rows.rows) == board.board.count > 0, way
        board.setCategory("Audio")
        assert board.filter == "Audio" and len(board.rows.rows) < board.board.count
        hub.refresh()
        hub.activated()
        assert board.filter == "Audio", way         # it stays while you are here
        if way != "tile":
            hub.select("VISUAL", False)
    assert env.tracker.settings.get("overview_category") == "Audio"
    assert env.warnings == []


def test_overview_rows_have_the_colour_of_their_category(env):
    from pipeline_categories import category_color
    wanted = {make(env, c, name="Tinted", **f)["id"]: category_color(c.capitalize())
              for c, f in (("VISUAL", {}), ("AUDIO", {}), ("PHOTO", dict(location="Gent", activity="Tinted", importCard=False)))}
    env.hub.select("OVERVIEW", False)
    rows = {r["pid"]: r for r in env.hub.overview.rows.rows}
    assert {pid: rows[pid]["tint"] for pid in wanted} == wanted and len(set(wanted.values())) == 3
    assert all(rows[pid]["icon"] for pid in wanted)


@pytest.mark.parametrize("saved, starts", [(["OVERVIEW"], ["OVERVIEW"]), (["OVERVIEW", "WEB"], ["WEB"]), (["GONE"], ["VISUAL"])])
def test_it_starts_where_it_was(env, saved, starts):
    from qml_hub.hub import Hub
    config = env.hub.config_manager.config
    kept = config.get("last_selected_categories")
    config["last_selected_categories"] = saved
    env.hub.config_manager._save_config()
    try:
        code = ("import sys; sys.path[:0] = [r'%s', r'%s', r'%s']\n"
                "import fastrack_hub, qml_tool_driver\n"
                "hub = fastrack_hub.create(live=False)[-1]\n"
                "print('starts', hub.session.categories, flush=True); qml_tool_driver.leave()" % (ROOT, ROOT / "modules", ROOT / "tests"))
        out = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True, text=True, timeout=30)
        assert f"starts {starts}" in out.stdout, out.stderr[-600:]
    finally:
        config["last_selected_categories"] = kept
        env.hub.config_manager._save_config()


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
    assert env.hub.frames.settings
    key(env, Qt.Key_Escape)
    assert not env.hub.frames.settings


def theme(env, expression):
    from PySide6.QtQml import QQmlExpression, qmlContext
    value, undefined = QQmlExpression(qmlContext(env.window), env.window, expression).evaluate()
    assert not undefined, expression
    return value


def test_light_and_dark_mode(env):
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQuick import QQuickItem
    from ui_config_manager import ConfigManager
    scheme = QGuiApplication.styleHints().colorScheme
    dark, had = env.window.color().name(), scheme()
    assert dark == "#0d1117" and not env.hub.light
    assert env.window.findChild(QQuickItem, "theme") is None, "it is in Settings, and in Ctrl+K"
    try:
        env.hub.openSettings("", "General")
        env.hub.frames.settings.put("general/light", "light", "light")
        env.hub.frames.settings.close()
        QTest.qWait(20)
        assert env.hub.light
        assert env.window.color().lightnessF() > 0.9
        assert ConfigManager().config["qml_light"] is True      # the next start is light too
        if QGuiApplication.platformName() == "windows":         # the title bars
            assert scheme() == Qt.ColorScheme.Light
    finally:
        env.hub.setLight(False)
        QTest.qWait(20)
    assert env.window.color().name() == dark and scheme() == had
    assert ConfigManager().config["qml_light"] is False
    assert not env.warnings, env.warnings[:5]


def test_colours_from_python_can_be_read_in_light_mode(env):
    from pipeline_categories import CATEGORIES
    from data_map_commands import ROLE_COLORS
    from sandbox_listing import KIND_STYLES
    from ui_theme import COLORS
    colours = {c["color"] for c in CATEGORIES.values()} | set(ROLE_COLORS.values()) | {c for _g, c in KIND_STYLES.values()}
    for c in colours:                   # dark mode shows them as they are
        assert theme(env, f"Theme.ink('{c}')").name() == theme(env, f"Theme.tint('{c}')").name() == c
    env.hub.setLight(True)
    try:
        for c in colours - {"#6e7681"}:     # that one is meant to be faint
            assert theme(env, f"Theme.contrast(Theme.ink('{c}'), Theme.bg)") >= 4.5, c
            assert theme(env, f"Theme.contrast(Theme.tint('{c}'), Theme.raised)") >= 3, c
        main, second, page, raised = (COLORS[k] for k in ("text_primary", "text_secondary", "bg_primary", "bg_secondary"))
        strengths = [theme(env, f"Theme.contrast(Theme.ink('{c}'), Theme.bg)") for c in (main, second, "#6e7681")]
        assert strengths == sorted(strengths, reverse=True) and strengths[0] > 12
        assert theme(env, f"Theme.surface('{page}')").name() == theme(env, "Theme.bg").name()
        assert theme(env, f"Theme.surface('{raised}')").name() == theme(env, "Theme.raised").name()
        # White stays white on a blue button, and becomes dark on a grey one.
        assert theme(env, "Theme.over('#1f6feb', '#ffffff')").name() == "#ffffff"
        assert theme(env, "Theme.over('#161b22', '#ffffff')").lightnessF() < 0.2
    finally:
        env.hub.setLight(False)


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


def test_what_lifts_the_hub_in_fullscreen(monkeypatch):
    """What Windows asks, message by message, and whether the hub stays where it is among the windows."""
    from qml_hub import behind
    stay, focus = behind.StayBehind(), [None]
    stay._hwnd = 5
    monkeypatch.setattr(behind, "QGuiApplication", SimpleNamespace(focusWindow=lambda: focus[0]))

    def stays(message=behind.WM_WINDOWPOSCHANGING, flags=3, hwnd=5):
        pos = behind.WINDOWPOS(flags=flags)
        msg = behind.MSG(hwnd, message, 1, ctypes.addressof(pos))
        assert stay.nativeEventFilter(b"", ctypes.addressof(msg)) == (False, 0)
        return bool(pos.flags & behind.SWP_NOZORDER)
    assert not stays(), "Alt+Tab and the taskbar bring it to the front"
    for click in (behind.WM_MOUSEACTIVATE, behind.WM_POINTERACTIVATE):
        stays(click)
        assert stays() and not stays(hwnd=6), "a click doesn't, and other windows are left alone"
        stays(behind.WM_ACTIVATE)
        assert not stays(), "only that click"
    assert stays(flags=3 | behind.SWP_NOACTIVATE), "Settings opens over it"
    focus[0] = SimpleNamespace(isVisible=lambda: False)
    assert stays(), "Settings closes, and the hub gets the keys back"
    focus[0] = SimpleNamespace(isVisible=lambda: True)
    assert not stays(), "Alt+Tab from one of its windows to the hub"


def test_staying_behind_is_for_fullscreen_and_a_setting(env, monkeypatch):
    hub, on = env.hub, []
    monkeypatch.setattr(hub._behind, "set", lambda wanted, window: on.append(wanted and window is env.window))
    had = hub.settings.get_always_on_bottom()
    try:
        for setting in (True, False):
            hub.settings.set_always_on_bottom(setting)
            for fullscreen in (True, False):
                hub.rememberFullscreen(fullscreen)
            hub.config_manager.config["qml_fullscreen"] = True
            hub._settings_closed()
        assert on == [True, False, True, False, False, False]
    finally:
        hub.settings.set_always_on_bottom(had)
        hub.rememberFullscreen(False)


def test_business_says_why_it_did_not_start(env, monkeypatch):
    from qml_hub import tkqt
    from qml_business_demo import seed
    business = env.hub.business

    def texts(widget):
        return [w.cget("text") for kid in widget.winfo_children() for w in [kid] if "text" in kid.keys()] + [
            t for kid in widget.winfo_children() for t in texts(kid)]
    app = tkqt.load("invoice_manager.app")

    def broken(*_a, **_k):
        raise ValueError("Settings file is damaged")
    with monkeypatch.context() as patch:
        patch.setattr(app, "InvoiceManager", broken)
        business.invoice_manager = None         # as at the first visit
        env.hub.select("BUSINESS", False)
        QTest.qWait(60)
        shown = texts(business.window)
        assert "Business could not start" in shown and "Settings file is damaged" in shown
        assert any(str(Path(os.environ["FASTRACK_APPDATA"]) / "global_invoice" / "config.json") in t for t in shown), "where it is here"
        key(env, Qt.Key_D, Qt.ControlModifier)
        assert not business.apart, "there is nothing to pop out"
    seed(env.work / "Books")
    key(env, Qt.Key_F5)                         # as the text says
    QTest.qWait(60)
    assert business.invoice_manager is not None and "Business could not start" not in texts(business.window)
    assert not env.warnings, env.warnings[:5]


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


def test_sidebar_tiles_and_the_places_beside_the_title(env, monkeypatch):
    from ui_pipeline_categories import PIPELINE_CATEGORIES
    env.hub.select("PHOTO", False)
    QTest.qWait(60)
    assert named(env, "placeList") and named(env, "noTools")            # Photo has none, and says so
    shown = lambda name: named(env, name)
    folder, notes = shown("folderButton"), shown("notesButton")
    assert folder.property("text") == "Folder" and notes.property("text") == "Notes" and shown("settingsButton")
    done = []
    monkeypatch.setattr(type(env.hub), "open_note", lambda _s, key: done.append(key))
    monkeypatch.setattr(type(env.hub), "open_folder", lambda _s, path: done.append(path))
    click(env, notes)
    click(env, folder)
    assert done == ["PHOTO", PIPELINE_CATEGORIES["PHOTO"]["folder_path"]]
    env.hub.select("VISUAL", False)
    QTest.qWait(40)
    assert shown("settingsButton") is None and named(env, "placeList")
    env.hub.select("WEB", True)                             # which one is it about?
    assert shown("notesButton").property("text") == "Web notes" and shown("folderButton").property("text") == "Web folder"
    for page, places in (("BUSINESS", 2), ("SANDBOX", 2), ("OVERVIEW", 1), ("DATA", 1)):
        env.hub.select(page, False)
        QTest.qWait(80)
        env.window.grabWindow()
        assert bool(shown("notesButton")) and bool(shown("folderButton")) == (places == 2 or page == "DATA"), page
    assert env.warnings == []


def test_business_and_the_data_manager_have_their_pages_in_the_list(env):
    hub, w, places = env.hub, env.window, env.hub.placeList
    make(env, "WEB", name="StaysSelected")
    picked = env.tracker.selected
    names = lambda: [r["name"] for r in places.rows]
    for key_, first_row, view in (("DATA", "Collections", "data"), ("BUSINESS", "Compose", "business")):
        click(env, named(env, "place_" + key_))
        assert hub.view == view and hub.listTitle == "Pages" and names()[0] == first_row and "Dashboard" not in names()
        assert hub.session.project["id"] == picked, "the project stays, for Compose"
        assert hub.tools == [] and named(env, "tools") is None, "its tools are among its pages"
    click(env, named(env, "place-outgoing"))
    assert places.active == "outgoing" and places.away and not places.folded
    click(env, named(env, "place_BUSINESS"))
    assert hub.business.title == hub.business.places[0]["name"] == "Business" and named(env, "businessTitle").property("text") == "Business"
    assert places.active == "dashboard" and not places.folded, "first back to its Dashboard"
    click(env, named(env, "place_BUSINESS"))
    assert places.folded, "and then it folds"
    click(env, named(env, "place_BUSINESS"))
    click(env, named(env, "place_DATA"))
    click(env, named(env, "place-hardware"))
    assert places.dataPage == "hardware"
    click(env, named(env, "place_DATA"))
    assert places.dataPage == "home" and not places.folded and named(env, "glanceTitle").property("text") == "Data"
    for arrive in (lambda: w.go("BUSINESS"), lambda: (hub.select("DATA", False), hub.moveCategory(-1))):       # by a key too
        hub.business.go("outgoing")
        hub.select("WEB", False)
        arrive()
        assert hub.view == "business" and places.active == "dashboard"
    hub.select("WEB", False)
    assert places.rows == [] and places.active == ""
    for key_ in ("WEB", "AUDIO", "PHOTO", "OVERVIEW", "SANDBOX"):
        hub.select(key_, False)
        assert hub.listTitle == "Tools", key_
    click(env, named(env, "place_BUSINESS"))
    assert places.active == "dashboard", "from another place it opens its Dashboard"

    hub.select("DATA", False)
    assert "Global Cleanup" in names() and places.active == "home"
    click(env, named(env, "place-global_cleanup"))
    assert hub.frames.current.ref[2] == "global_cleanup" == places.active
    click(env, named(env, "place_DATA"))
    assert hub.frames.current is None and not places.folded, "back from the tool, and the list stays"
    hub.select("WEB", False)
    assert env.tracker.selected == picked and env.warnings == []


def test_the_tools_of_business_are_in_its_list_the_groups_folded(env):
    from qml_hub.place_list import PlaceList
    hub, dock = env.hub, env.hub.placeList
    names = lambda: [r["name"] for r in dock.rows]
    pages = ["Compose", "Outgoing", "Incoming", "Orders", "Companies"]
    hub.select("BUSINESS", False)
    QTest.qWait(40)
    assert names() == [*pages, "Contacts", "Channels", "Inventory"]
    click(env, named(env, "place-group-Channels"))
    assert names() == [*pages, "Contacts", "Channels", "Webshop", "Portfolio", "HYPHEN-V", "Social post", "Inventory"]
    click(env, named(env, "place-channel_portfolio"))
    assert hub.frames.current.ref[2] == "channel_portfolio" == dock.active
    click(env, named(env, "place-group-Channels"))
    assert "Portfolio" not in names() and dock.active == "group-Channels", "you still see where you are"
    hub.frames.current.close()
    assert dock.active == "dashboard"

    click(env, named(env, "place-group-Inventory"))
    again = PlaceList(hub)                                  # FastRack starts again
    assert [r["name"] for r in again.rows] == names() and names()[-2:] == ["Homebox", "InvenTree"]
    started = []
    hub.run_script, was = lambda *a, **k: started.append((a, k)), hub.run_script
    try:
        click(env, named(env, "place-homebox"))
        click(env, named(env, "place-contacts"))
    finally:
        hub.run_script = was
    assert [a for a, _k in started] == [("BUSINESS", "homebox", "INVENTORY"), ("BUSINESS", "contacts", None)]
    click(env, named(env, "place-group-Inventory"))
    assert names() == [*pages, "Contacts", "Channels", "Inventory"] and env.warnings == []


def test_the_arrow_that_folds_the_panel_on_the_right_stays_in_its_place(env):
    hub, w = env.hub, env.window
    project = make(env, name="Folded")
    hub.tracker.setSetting("details_collapsed", False)
    strip, side = lambda: named(env, "foldPanel"), lambda: w.property("side")

    def spot():
        QTest.qWait(250)
        arrow = named(env, "foldPanelArrow")
        at = arrow.mapToScene(QPointF(arrow.width() / 2, arrow.height() / 2))
        return round(at.x()), round(at.y())
    seen = set()
    for place in ("AUDIO", "OVERVIEW", "SANDBOX", "DATA"):
        w.go(place)
        for _again in range(2):
            seen.add(spot())
            assert side().width() == 338, place
            click(env, strip())
            assert hub.tracker.detailsCollapsed
            seen.add(spot())
            assert side().width() == 26, place
            click(env, strip())
            assert not hub.tracker.detailsCollapsed
    assert len(seen) == 1 and seen.pop()[0] == w.width() - 17
    w.go("VISUAL")
    hub.tracker.choose(project["id"], "")
    w.enter("side")
    assert w.property("panel") == "side"
    click(env, strip())
    assert w.property("panel") == "content"
    key(env, Qt.Key_E)                                      # the key does the same
    assert not hub.tracker.detailsCollapsed
    key(env, Qt.Key_N)                                      # typing in the note, which folds away: the keys work again
    note = w.findChild(QObject, "projectNote").findChild(QObject, "noteArea")
    assert note.property("activeFocus")
    click(env, strip())
    assert not note.property("activeFocus")
    key(env, Qt.Key_E)
    assert not hub.tracker.detailsCollapsed and env.warnings == []


def test_both_panels_are_the_same_island_and_stay_in_the_window(env):
    w, size = env.window, (env.window.width(), env.window.height())
    env.hub.placeList.fold(False)
    env.hub.tracker.setSetting("details_collapsed", False)
    try:
        for width in (900, 1100, 1280):
            w.resize(width, 700)
            for place in ("VISUAL", "OVERVIEW", "SANDBOX", "DATA"):
                w.go(place)
                QTest.qWait(250)
                left, right = named(env, "listIsland"), named(env, "panelIsland")
                assert left.property("color") == right.property("color") and left.property("radius") == right.property("radius") == 10
                a, b = (i.mapRectToScene(i.boundingRect()) for i in (left, right))
                assert (a.top(), a.height()) == (b.top(), b.height()) and b.right() == width - 8, (width, place)
    finally:
        w.resize(*size)
    assert env.warnings == []


def test_q_folds_the_list_and_the_strip_stays(env):
    from qml_hub.place_list import PlaceList
    hub, w, places = env.hub, env.window, env.hub.placeList
    page = lambda: named(env, "place_WEB").window().property("page").width()
    w.go("AUDIO")
    QTest.qWait(250)
    wide, keys = page(), lambda: w.property("keysHere")
    assert named(env, "placeList") and "Q / E" in keys()
    key(env, Qt.Key_Q)
    QTest.qWait(250)
    assert places.folded and named(env, "placeList") is None and named(env, "place_AUDIO") and page() == wide + 244
    assert hub.config_manager.config["sidebar_folded"] is True and PlaceList(hub).folded, "also the next time"
    for place in ("VISUAL", "BUSINESS", "DATA"):
        w.go(place)
        assert named(env, "placeList") is None, place
    w.go("PHOTO")                                           # also without tools
    assert "Q / E" in keys() and named(env, "placeList") is None and page() == wide + 244
    key(env, Qt.Key_Q)
    for place in ("PHOTO", "PHYSICAL", "OVERVIEW", "SANDBOX", "WEB", "DATA"):
        w.go(place)
        QTest.qWait(40)
        assert not places.folded and named(env, "placeList") and named(env, "foldList"), place
        assert place in ("SANDBOX", "DATA") or page() == wide, f"{place}: nothing moves"
    key(env, Qt.Key_Q)
    assert places.folded
    w.go("AUDIO")
    key(env, Qt.Key_Q)
    assert not places.folded and named(env, "placeList")

    click(env, named(env, "place_AUDIO"))                   # with the mouse: the place you are in, or the button
    assert places.folded and hub.session.categories == ["AUDIO"]
    click(env, named(env, "place_AUDIO"))
    assert not places.folded
    fold = lambda: named(env, "foldList")
    click(env, fold())
    assert places.folded and fold(), "the arrow is still there, to open it again"
    click(env, fold())
    assert not places.folded
    for place in ("AUDIO", "DATA"):                         # the arrow is beside the place you are in
        w.go(place)
        QTest.qWait(250)
        item = named(env, "place_" + place)
        assert abs(fold().property("at") - item.mapToItem(fold(), QPointF(0, item.height() / 2)).y()) <= 3, place
    for place in ("OVERVIEW", "SANDBOX"):                   # a click there means something else
        click(env, named(env, "place_" + place))
        click(env, named(env, "place_" + place))
        assert not places.folded
    w.go("PHOTO")
    click(env, fold())
    assert places.folded
    click(env, fold())
    w.go("AUDIO")
    click(env, fold())
    click(env, named(env, "place_WEB"))
    assert places.folded and hub.session.categories == ["WEB"]
    w.go("AUDIO")
    w.enter("content")
    key(env, Qt.Key_A)
    assert w.property("panel") == "categories" and places.folded
    key(env, Qt.Key_S)                                      # into the list: it opens
    assert w.property("panel") == "tools" and not places.folded
    key(env, Qt.Key_Q)
    assert w.property("panel") == "content", "the keyboard isn't left in what is gone"
    places.fold(False)
    assert env.warnings == []


def test_the_keys_go_from_the_strip_into_the_list(env):
    hub, w, places = env.hub, env.window, env.hub.placeList
    at = lambda: (w.property("panel"), w.property("tool"))
    w.go("AUDIO")
    w.setProperty("tool", 0)
    bar = lambda: named(env, "leftBar").mapToScene(QPointF(0, 0)).x()
    assert bar() == 0
    key(env, Qt.Key_Right)
    assert at() == ("tools", 0) and bar() == 0, "the blue bar stays at the far left"
    for _ in range(20):
        key(env, Qt.Key_Down)
    assert at() == ("tools", len(hub.tools) - 1)
    key(env, Qt.Key_Left)
    assert at()[0] == "categories" and hub.primary == "AUDIO"
    w.go("PHOTO")
    key(env, Qt.Key_Right)
    assert at() == ("categories", 0), "there is no list"
    w.go("BUSINESS")
    key(env, Qt.Key_S)
    key(env, Qt.Key_Down)
    key(env, Qt.Key_Return)
    assert at() == ("content", 1) and places.active == "outgoing", "it shows already, so Enter goes into it"
    key(env, Qt.Key_A)
    assert at() == ("tools", 1) and places.active == "outgoing"
    key(env, Qt.Key_Escape)
    assert at()[0] == "categories" and not places.folded
    assert env.warnings == []


def test_the_strip_fits_in_a_low_window(env):
    w = env.window
    size, log_was = (w.width(), w.height()), env.hub.logOpen
    try:
        w.resize(900, 600)
        for log in (False, True):
            env.hub.setLogOpen(log)
            for place in ("OVERVIEW", "DATA"):
                w.go(place)
                QTest.qWait(80)
                item = named(env, "place_" + place)
                rail = named(env, "strip")
                y = item.mapToItem(rail, QPointF(0, 0)).y()
                assert 0 <= y and y + item.height() <= rail.height() + 4, (place, log)
        w.go("AUDIO")
        for _ in range(8):
            key(env, Qt.Key_S)
            key(env, Qt.Key_Down)
        row = named(env, "tools").childItems()[w.property("tool")]
        rail = named(env, "strip")
        assert row.mapToItem(rail, QPointF(0, row.height())).y() <= rail.height()
    finally:
        w.resize(*size)
        env.hub.setLogOpen(log_was)
    assert env.warnings == []


def test_one_panel_for_the_overview_and_the_categories(env):
    """A project selected on the Overview is the selected project: also in its own category, but not in another."""
    starred = make(env, "AUDIO", name="Boarded1")["id"]
    env.tracker.star()
    other = make(env, name="LeftHere")["id"]
    assert env.tracker.selected == other
    env.hub.select("OVERVIEW", False)
    board = env.hub.overview
    until(lambda: not board.busy)
    board.select(starred)
    assert env.tracker.details["pid"] == starred and env.tracker.selected == board.selected == starred
    assert env.hub.session.project["id"] == starred and offered(env, "category")
    env.hub.refresh()
    until(lambda: not board.busy)
    env.hub.activated()
    until(lambda: not board.busy)
    assert env.tracker.details["pid"] == board.selected == starred      # not back to the one of the list
    env.hub.dialogs.auto = lambda kind, *a: "Renamed here" if kind == "text" else 0
    try:
        env.tracker.do("rename")
    finally:
        env.hub.dialogs.auto = env.answers
    until(lambda: not board.busy)
    assert env.tracker.details["name"] == board.rows.get(board.rows.find(starred))["name"] == "Renamed here"
    env.hub.select("VISUAL", False)
    assert env.tracker.selected == other and not offered(env, "category")       # where you left Visual
    make(env, "AUDIO", name="Later")
    env.hub.select("OVERVIEW", False)
    board.select(starred)
    env.hub.select("AUDIO", False)
    assert env.tracker.selected == starred
    env.hub.select("OVERVIEW", False)
    board.select(starred)
    env.tracker.star()                      # F: the one on the board, not the one left in the list
    import project_focus
    assert not any(project_focus.is_starred(env.tracker.db.get_project_by_id(i)) for i in (starred, other))
    assert env.warnings == []


def test_back_to_where_you_came_from(env):
    pid = make(env, "AUDIO", name="Jumped")["id"]
    env.tracker.star()
    hub, board = env.hub, env.hub.overview
    hub.select("OVERVIEW", False)
    until(lambda: not board.busy)
    board.setCategory("Audio")
    board.select(pid)
    env.window.metaObject().invokeMethod(env.window, "enter", Q_ARG("QVariant", "content"))
    opened = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(env.tracker, "_open_in_file_manager", opened.append)
        key(env, Qt.Key_Return)             # Enter opens its folder, as in its category
    assert hub.view == "overview" and [p.name for p in opened] == [Path(env.tracker.selected_project["path"]).name]
    env.tracker.do("category")
    assert hub.view == "projects" and env.tracker.selected == pid and hub.backLabel == "Overview"
    assert "back to Overview" in env.window.property("keysHere") and named(env, "back")
    key(env, Qt.Key_Backspace)
    assert hub.view == "overview" and board.filter == "Audio" and board.selected == pid and hub.backLabel == ""
    hub.showProject(pid)
    click(env, named(env, "back"))
    assert hub.view == "overview"
    hub.showProject(pid)
    hub.select("WEB", False)                # you went somewhere yourself
    assert hub.backLabel == "" and named(env, "back") is None
    key(env, Qt.Key_Backspace)
    assert hub.session.categories == ["WEB"]
    env.tracker.toggle_star([pid])
    assert env.warnings == []


def test_overview_filter_strip_and_board_button(env):
    hub, board = env.hub, env.hub.overview
    hub.select("OVERVIEW", False)
    until(lambda: not board.busy)
    strip = named(env, "categoryFilter")
    keys = [f["key"] for f in board.filters]
    assert keys[-1] == "*" and keys[0] == "Visual" and strip.property("value") == "all"
    env.window.metaObject().invokeMethod(env.window, "enter", Q_ARG("QVariant", "content"))
    key(env, Qt.Key_Right)
    assert board.filter == keys[0] and strip.property("value") == keys[0]
    key(env, Qt.Key_Left)
    assert board.filter == "*"
    was = board.rules["auto"]
    try:
        for auto, text in ((True, "Starred + automatic"), (False, "Starred only")):
            board.setRule("auto", auto)
            assert text in named(env, "boardRule").property("text")
        click(env, named(env, "boardRule"))
        QTest.qWait(250)
        key(env, Qt.Key_Escape)
        QTest.qWait(250)
        key(env, Qt.Key_Right)              # the board has the keys again
        assert board.filter == keys[0]
    finally:
        board.setRule("auto", was)
        board.setCategory("*")
    assert env.warnings == []


def test_header_and_the_keys_at_the_bottom(env):
    hub, w = env.hub, env.window
    said = {}
    for category in ("VISUAL", "OVERVIEW", "SANDBOX", "BUSINESS", "DATA"):
        hub.select(category, False)
        said[category] = w.property("keysHere")
    assert len(set(said.values())) == 5
    assert {c for c, t in said.items() if "F: star" in t} == {"VISUAL", "OVERVIEW"}
    assert {c for c, t in said.items() if "list or grid" in t} == {"VISUAL", "SANDBOX"}
    assert named(env, "exit") is None and named(env, "logs")     # a window has its own X


@pytest.mark.skipif(sys.platform != "darwin", reason="a Mac's keys")
def test_hints_name_the_keys_of_a_mac(env):
    for text, there in (("New project (Ctrl+N)", "New project (\u2318N)"), ("Refresh what's on screen (F5)", "Refresh what's on screen (\u2318R)"),
                        ("Show in Explorer   Ctrl+E", "Show in Finder   \u2318E"), ("Back (Backspace)", "Back (\u232b)"), ("1/125 s (F5.6)", "1/125 s (F5.6)")):
        assert theme(env, f"Theme.keys({json.dumps(text)})") == there


def test_list_in_a_small_window(env):
    """The names keep their room, whatever size the lines are set to."""
    make(env, name="A rather long project name")
    t, w, before = env.tracker, env.window, (env.window.width(), env.window.height())
    kept = {k: t.settings.get(k) for k in ("view_mode", "list_scale")}
    t.setSetting("view_mode", "list")
    try:
        for size, scale, room in (((1400, 900), 200, 190), ((1400, 900), 100, 150), ((900, 600), 200, 60), ((2560, 1300), 200, 500)):
            t.setSetting("list_scale", scale)
            w.resize(*size)
            QTest.qWait(80)
            w.grabWindow()
            row = next(i for i in items(w.contentItem(), lambda i: i.metaObject().className().startswith("ProjectRow")) if i.isVisible())
            name = next(i for i in items(row, lambda i: i.property("text") == row.property("p")["name"]))
            assert name.width() >= room, (size, scale, name.width())
    finally:
        w.resize(*before)
        for k, v in kept.items():
            t.setSetting(k, v if v is not None else {"view_mode": "grid", "list_scale": 100}[k])
        QTest.qWait(60)
    assert env.warnings == []


def test_log_fills_and_unfolds(env):
    lines = lambda: [r["line"] for r in env.hub._log.rows]
    env.hub.start()
    assert "FastRack ready" in lines()
    env.hub.select("DATA", False)
    env.hub.refresh()
    assert lines()[-1] == "Data Manager refreshed"
    env.hub.setLogOpen(True)
    QTest.qWait(80)
    env.window.grabWindow()
    root = env.window.property("footer")
    assert items(root, lambda i: i.property("text") == "Data Manager refreshed")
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
