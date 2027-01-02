"""The Qt Quick hub (modules/qml_hub), on a temporary profile and temporary project folders.

Needs PySide6, so it runs from its own environment and is skipped elsewhere:
    .venv-qml/Scripts/python -m pytest tests/test_qml_hub.py
"""
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import deque
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog

import pytest

pytest.importorskip("PySide6")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "modules")]

from PySide6.QtCore import Qt, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from qml_tool_driver import catch_open

NOT_OURS = ("This plugin does not support raise()", "This plugin does not support propagateSizeHints()")     # without a screen (QT_QPA_PLATFORM=offscreen) no window can
if sys.platform == "win32":
    ctypes.CDLL("ucrtbase")._setmaxstdio(4096)          # and Qt opens the font files itself: more than the usual 512 at once


def until(check, ms=6000):
    end = time.monotonic() + ms / 1000
    while not check():
        assert time.monotonic() < end, "timed out"
        QTest.qWait(1)
        time.sleep(0.01)        # lets the threads run: qWait keeps Python to itself, and each of their file reads would wait for it


class Answers:
    """Answers questions in order and keeps what was asked. An unexpected question fails the test."""

    def __init__(self):
        self.asked, self.next = [], []

    def __call__(self, kind, title, message, initial):
        self.asked.append((title, message))
        assert self.next, f"unexpected question: {title}: {message}"
        return self.next.pop(0)


class Program:
    """In place of a program that runs as a job (qml_hub/process.py): the test says what it prints and when it ends."""
    started = []

    def __init__(self, command, env, came):
        self.command, self.env, self.lines, self.code, self.asked, self._came = command, env, deque(), None, False, came
        self.started.append(self)

    def say(self, *lines, **told):
        from shared_job import MARK
        self.lines.extend([*lines, *([MARK + json.dumps(told)] if told else [])])
        self._came()
        QTest.qWait(90)

    def finish(self, code=0):
        if self.code is None:
            self.code = code
            self._came()
            QTest.qWait(90)

    def ask(self):
        self.asked = True

    def end(self, now=False):
        self.finish(1)

    def wait(self, _seconds):
        return self.code is not None


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    assert os.environ.get("FASTRACK_APPDATA"), "run this from tests/: conftest.py keeps the tests off the real profile"
    import rack_settings
    base = tmp_path_factory.mktemp("qml_hub")
    work, archive = base / "Active", base / "Archive"
    settings = rack_settings.get_rack_settings()
    old = dict(settings.config["drives"])
    settings.config["drives"].update(work=str(work), active_base=str(work), archive_base=str(archive))
    for name in ("Visual", "Audio", "Physical", "Photo", "Web", "Realtime", "_Sandbox"):
        (work / name).mkdir(parents=True)
    archive.mkdir()
    opened = []
    saved = [(m, n, getattr(m, n)) for m in (messagebox, simpledialog, filedialog) for n in dir(m)
             if n.startswith(("show", "ask"))]
    patch = pytest.MonkeyPatch()
    catch_open(opened, lambda owner, name, stand_in: patch.setattr(owner, name, stand_in, raising=False))
    from qml_hub import jobs
    patch.setattr(jobs, "Program", Program)
    import ui_script_runner
    ran = []                                # and the tools with a window: never open one for real, it would stay
    patch.setattr(ui_script_runner.ScriptRunner, "run_script", staticmethod(lambda path, *_a, **_k: ran.append(Path(path).stem) or True))
    warnings = []
    previous = qInstallMessageHandler(lambda _kind, _context, text: text in NOT_OURS or warnings.append(text))
    import fastrack_hub
    app, engine, window, hub = fastrack_hub.create(live=False)
    window.setTitle("Hub under test")       # the Startup Apps watcher places a window titled FastRack, and sends it F11
    window.resize(1500, 900)
    window.show()
    hub.answers = hub.dialogs.auto = Answers()
    env = type("Env", (), dict(hub=hub, window=window, work=work, archive=archive, opened=opened, ran=ran, warnings=warnings,
                               tracker=hub.tracker, answers=hub.answers, engine=engine))
    yield env
    window.close()
    from qml_hub import tkqt
    tkqt.finish()
    qInstallMessageHandler(previous)
    patch.undo()
    settings.config["drives"].update(old)
    for module, name, fn in saved:
        setattr(module, name, fn)


@pytest.fixture(autouse=True)
def clean(env):
    env.answers.asked.clear()
    env.answers.next.clear()
    env.opened.clear()
    env.ran.clear()
    yield
    env.hub.creation.cancel()
    for program in Program.started:
        program.finish()
    Program.started.clear()
    for job in env.hub.jobs.shown:
        env.hub.jobs.remove(job.id)
    assert not env.answers.next, "a question that was expected never came"


def activate(window):
    """Shortcuts only work in the active window, and whoever uses the computer may have clicked elsewhere."""
    if not window.isActive():
        window.requestActivate()
        end = time.monotonic() + 1
        while not window.isActive() and time.monotonic() < end:
            QTest.qWait(20)
        if not window.isActive():
            print("NOT ACTIVE: keys may not arrive")        # shown with a failure


def tap(window, k, modifiers=Qt.NoModifier):
    """A key as the keyboard sends it: once the press has closed its window, the rest goes to the window in front.

    QTest.keyClick() sends all of it to the same window, and Qt crashes on one that is gone."""
    QTest.keyPress(window, k, modifiers)
    for up in (k, Qt.Key_Control) if modifiers & Qt.ControlModifier else (k,):
        there = window if window in QGuiApplication.topLevelWindows() else QGuiApplication.focusWindow()
        if there is not None:
            QTest.keyRelease(there, up)


def key(env, k, modifier=Qt.NoModifier):
    activate(env.window)
    tap(env.window, k, modifier)
    QTest.qWait(20)


def make(env, category="VISUAL", client="Acme", name="Logo", subtype=None, **fields):
    env.hub.select(category, False)
    env.hub.newProject()
    form = env.hub.creation
    form.choose(subtype or form.subtypes[0]["key"])
    form.set("client", client)
    if form.kind != "photo":
        form.set("project", name)
    for field, value in fields.items():
        form.set(field, value)
    form.create()
    return env.tracker.selected_project


@pytest.mark.skipif(sys.platform != "darwin", reason="on Windows the taskbar shows the window's title")
def test_the_dock_and_the_menu_bar_say_fastrack(env):
    """A program is called after the app its file is in, and that is Python's."""
    assert QGuiApplication.applicationName() == "FastRack"


def test_no_qml_warnings(env):
    for category in env.hub._keys:
        env.hub.select(category, False)
        QTest.qWait(80)
    assert env.warnings == []


def test_create_a_project_with_its_folder(env):
    project = make(env, name="Created")
    folder = Path(project["path"])
    assert folder.is_dir() and env.work in folder.parents and any(folder.iterdir())
    assert folder.name.endswith("Acme_Created")
    assert not env.hub.creation.active
    assert env.tracker.db.get_project_by_id(project["id"])["client_name"] == "Acme"


def test_the_next_start_selects_the_same_project(env):
    from project_commands import TrackerSettings
    saved = lambda: TrackerSettings().get("remembered_projects", {}).get("Visual")
    made = [make(env, name=name)["id"] for name in ("Earlier", "Later")]
    until(lambda: saved() == made[1])
    env.tracker.choose(made[0], "")
    env.tracker.save_now()              # the window closes before that is saved by itself
    assert saved() == made[0]
    for pid in made:
        env.tracker.db.remove_synced_projects([pid])


START = """
import sys; sys.path[:0] = [r'%s', r'%s', r'%s']
import fastrack_hub
from qml_tool_driver import leave
from PySide6.QtTest import QTest
app, engine, window, hub = fastrack_hub.create(live=False)
window.setTitle("Hub under test")
window.show()
QTest.qWait(400)
page = window.property("page")
print("shows", page.metaObject().className(), int(page.width()) > 300, bool(hub.business.invoice_manager), flush=True)
leave()
""" % (ROOT, ROOT / "modules", ROOT / "tests")


def test_it_starts_on_the_page_it_was_left_on(tmp_path):
    """Business is drawn by tkqt.py, which gets its engine after Main.qml has loaded: that start crashed."""
    runs = {}
    for page in ("OVERVIEW", "SANDBOX", "BUSINESS", "DATA"):
        profile = tmp_path / page
        (profile / "global_invoice").mkdir(parents=True)
        shutil.copy(ROOT / "modules/invoice_manager/core/config.json.example", profile / "global_invoice/config.json")
        (profile / "config.json").write_text(json.dumps({"last_selected_categories": [page]}), encoding="utf-8")
        runs[page] = subprocess.Popen([sys.executable, "-X", "utf8", "-c", START], text=True, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, env={**os.environ, "FASTRACK_APPDATA": str(profile)})
    shown = {}
    for page, run in runs.items():
        out, said = run.communicate(timeout=60)
        shown[page] = re.findall(r"shows (\w+?)(?:_QMLTYPE\w*)? (\w+) (\w+)", out) or said[-600:]
    assert shown == {"OVERVIEW": [("OverviewPage", "True", "False")], "SANDBOX": [("SandboxPage", "True", "False")],
                     "BUSINESS": [("BusinessPage", "True", "True")], "DATA": [("DataGlance", "True", "False")]}


def test_creation_asks_for_what_is_missing(env):
    env.answers.next = [0]
    env.hub.select("VISUAL", False)
    env.hub.newProject()
    env.hub.creation.choose(env.hub.creation.subtypes[0]["key"])
    env.hub.creation.create()
    assert "project name" in env.answers.asked[0][1]
    assert env.hub.creation.active


def test_physical_order_locks_its_library_folder(env):
    env.hub.select("PHYSICAL", False)
    env.hub.newProject()
    form = env.hub.creation
    form.set("order", True)
    assert form.values["library"] and form.values["libraryLocked"]
    form.set("library", False)
    assert form.values["library"]
    assert form.values["base"].endswith("/Order")
    form.set("product", True)
    assert not form.values["library"] and form.values["client"] == "alles3d" and not form.values["order"]


def test_photo_project_is_named_by_place_and_activity(env):
    env.hub.select("PHOTO", False)
    env.hub.newProject()
    assert sys.platform == "win32" or "\\" not in env.hub.creation.values["importPath"], "the card, without a drive letter"
    project = make(env, "PHOTO", location="Gent", activity="Concert", client="Acme", importCard=False)
    assert Path(project["path"]).name.endswith("_Gent_Concert")
    assert project["client_name"] == "Acme"


def test_rename_archive_restore(env):
    project = make(env, name="Mover")
    pid, before = project["id"], Path(project["path"])
    env.answers.next = ["Moved"]
    env.tracker.do("rename")
    after = Path(env.tracker.db.get_project_by_id(pid)["path"])
    assert after.name.endswith("Moved") and after.is_dir() and not before.exists()

    env.answers.next = [1]
    env.tracker.do("archive")
    assert after.is_dir()       # No: nothing moved
    env.answers.next = [0, 0]       # Yes, then OK on the result
    env.tracker.do("archive")
    archived = env.tracker.db.get_project_by_id(pid)
    assert archived["status"] == "archived" and env.archive in Path(archived["path"]).parents
    assert Path(archived["path"]).is_dir() and not after.exists()
    assert env.tracker.selected == pid       # stays in view until another is picked

    env.answers.next = [0, 0]
    env.tracker.do("restore")
    back = env.tracker.db.get_project_by_id(pid)
    assert back["status"] == "active" and Path(back["path"]).is_dir()


def test_promote_a_sandbox_project(env):
    env.tracker.setStatus("all")
    project = make(env, name="Try", sandbox=True)
    assert "_Sandbox" in project["path"]
    env.answers.next = [0, 0]       # Yes, then OK on "promoted"
    env.tracker.do("promote")
    moved = env.tracker.db.get_project_by_id(project["id"])
    assert "_Sandbox" not in moved["path"] and Path(moved["path"]).is_dir()


def test_search_scopes_and_statuses_filter_the_list(env):
    make(env, name="Needle")
    make(env, name="Hay")
    env.tracker.setSearch("needle")
    assert [p["project_name"] for p in env.tracker.listed] == ["Needle"]
    env.tracker.setSearch("")
    env.hub.setScopes(["personal"])
    assert not any(p["project_name"] == "Needle" for p in env.tracker.listed)
    env.hub.setScopes(["personal", "client"])
    env.tracker.setStatus("sandbox")
    assert all(p["metadata"].get("is_sandbox") for p in env.tracker.listed)
    env.tracker.setStatus("active")
    assert any(p["project_name"] == "Needle" for p in env.tracker.listed)


def test_star_shows_on_the_overview(env):
    project = make(env, name="Starry")
    env.tracker.star()
    env.hub.select("OVERVIEW", False)
    board = env.hub.overview
    board.setCategory("*")
    until(lambda: not board.busy)
    assert board.rows.get(board.rows.find(project["id"]))["starred"]
    board.select(project["id"])
    env.hub.showProject(project["id"])
    assert env.hub.view == "projects" and env.tracker.selected == project["id"]
    env.tracker.star()


def test_ticking_a_step_is_saved(env):
    project = make(env, name="Steps")
    until(lambda: env.tracker.details["steps"])
    step = next((s for s in env.tracker.details["steps"] if s["tickable"]), None)
    if step is None:
        pytest.skip("this project type has no step to tick")
    env.tracker.tick(step["key"], True)
    assert next(s for s in env.tracker.details["steps"] if s["key"] == step["key"])["ticked"]
    assert step["key"] in str(env.tracker.db.get_project_by_id(project["id"])["metadata"])


def test_folder_sync_finds_a_new_folder(env):
    (env.work / "Visual" / "2026-01-02_GD_Beta_FromDisk").mkdir()
    done = []
    assert env.tracker.sync_projects(on_done=done.append)
    until(lambda: done)
    assert any("FromDisk" in p["path"] for p in env.tracker.db.get_all_projects())


def test_keyboard(env):
    make(env, name="KeyA")
    make(env, name="KeyB")
    w = env.window
    key(env, Qt.Key_P, Qt.ShiftModifier)
    assert env.hub.primary == "PHYSICAL"
    key(env, Qt.Key_V, Qt.ShiftModifier)
    assert env.hub.primary == "VISUAL" and w.property("panel") == "categories"
    key(env, Qt.Key_D)
    assert w.property("panel") == "content"
    before = env.tracker.selected
    key(env, Qt.Key_Home)
    key(env, Qt.Key_Right if env.tracker.gridView else Qt.Key_Down)
    key(env, Qt.Key_Down)
    assert env.tracker.selected != before or len(env.tracker.listed) == 1
    key(env, Qt.Key_Return)
    assert env.opened and Path(env.opened[-1]).name == Path(env.tracker.selected_project["path"]).name
    grid = env.tracker.gridView
    key(env, Qt.Key_T)
    assert env.tracker.gridView != grid
    key(env, Qt.Key_T)
    key(env, Qt.Key_D)
    assert w.property("panel") == "side"
    key(env, Qt.Key_Down)
    key(env, Qt.Key_Escape)
    assert w.property("panel") == "content"
    key(env, Qt.Key_1)
    assert env.hub.scopes == ["personal"]
    key(env, Qt.Key_3)
    assert env.hub.scopes == ["client", "personal"]
    for k, status in ((Qt.Key_5, "sandbox"), (Qt.Key_6, "archived"), (Qt.Key_6, "archived"), (Qt.Key_7, "all"), (Qt.Key_4, "active")):
        key(env, k)
        assert env.tracker.status == status
    key(env, Qt.Key_Slash)
    for letter in "keya":
        QTest.keyClick(w, letter)
    assert [p["project_name"] for p in env.tracker.listed] == ["KeyA"]
    key(env, Qt.Key_Escape)
    assert env.tracker.search == ""
    key(env, Qt.Key_N, Qt.ControlModifier)
    assert env.hub.creation.active
    key(env, Qt.Key_Escape)
    assert not env.hub.creation.active
    key(env, Qt.Key_A)
    assert w.property("panel") == "categories"


def test_a_question_waits_for_its_answer(env):
    env.hub.dialogs.auto = None
    try:
        env.hub.root.after(150, lambda: QTest.keyClick(env.window, Qt.Key_Return))
        assert messagebox.askyesno("Sure?", "Really") is True
        env.hub.root.after(150, lambda: QTest.keyClick(env.window, Qt.Key_Escape))
        assert messagebox.askyesno("Sure?", "Really") is False
        env.hub.root.after(150, lambda: QTest.keyClick(env.window, Qt.Key_Escape))
        assert simpledialog.askstring("Name", "New name", initialvalue="x") is None
    finally:
        env.hub.dialogs.auto = env.answers
    assert env.hub.dialogs.current == {}


def test_sandbox_versions_tags_and_notes(env):
    folder = env.work / "_Sandbox"
    (folder / "idea.txt").write_text("one")
    (folder / "deep").mkdir()
    (folder / "deep" / "sketch.txt").write_text("two")
    env.hub.select("SANDBOX", False)
    box = env.hub.sandbox
    box.setPlace("")
    box.setView("view_mode", "list")
    box.reload()
    assert [Path(r["path"]).name for r in box.rows.rows][:2] == ["deep", "idea.txt"]
    box.fold(str(folder / "deep"), True)
    assert any(r["name"] == "sketch.txt" and r["depth"] == 1 for r in box.rows.rows)
    box.select(str(folder / "idea.txt"))
    box.saveTags("fun, later")
    box.versionUp()
    assert Path(box.selected).is_file() and Path(box.selected).name != "idea.txt"
    assert box.details["tags"] == "fun, later" and len(box.details["versions"]) == 2
    box.saveNote(box.details["target"], "remember this")
    assert box.details["note"].strip() == "remember this"
    box.setFilter("later")
    until(lambda: [r["name"] for r in box.rows.rows] == [Path(box.selected).name])
    box.setFilter("")
    box.setView("view_mode", "grid")
    box.enter(str(folder / "deep"))
    assert [r["name"] for r in box.rows.rows] == ["sketch.txt"]
    box.up()
    assert box.selected == str(folder / "deep")
    assert (folder / "idea.txt").read_text() == "one"


def test_running_a_tool_uses_the_script_runner(env, monkeypatch):
    runs = []
    import ui_script_runner
    monkeypatch.setattr(ui_script_runner.ScriptRunner, "run_script", staticmethod(lambda path, *a, **k: runs.append(path) or True))
    env.hub.select("AUDIO", False)
    env.hub.run_script("DATA", "format_genres")         # it has only a window
    until(lambda: runs)
    direct = next(i for i, t in enumerate(env.hub.tools) if t["direct"])
    env.hub.runTool(direct, False)          # a click on its name: without its page, see test_qml_jobs.py
    assert len(runs) == 1 and Path(runs[0]).is_file()
    assert Program.started[0].command[-1] == "--auto-run"


def test_settings_changes_are_picked_up(env):
    env.hub._settings_closed()
    assert env.hub.settings.get_active_base() is not None


def test_data_map_edits_are_saved(env):
    import shared_data_map as dm
    env.hub.select("DATA", False)
    page, forms = env.hub.dataMap, env.hub.forms
    specs = []

    def fill(action, **values):
        def answer(spec):
            specs.append(spec)
            if "items" in spec:
                return action, values.get("items", spec["items"])
            return action, {**spec["values"], **values}
        forms.auto = answer

    try:
        fill("save", name="Test vault", notes="why it is here")
        page.newDataset("")
        key = page.selectedKey
        assert dm.find(dm.load()["datasets"], key)["notes"] == "why it is here"

        location = page.locations[0]["key"]
        fill("save", role="backup", path=r"X:\vault")
        page.editPlace(key, location)
        place = dm.place_at(dm.find(dm.load()["datasets"], key), location)
        assert (place["role"], place["path"]) == ("backup", r"X:\vault")
        assert page.details["places"][0]["path"] == r"X:\vault"

        fill("delete")
        page.editPlace(key, location)
        assert dm.place_at(dm.find(dm.load()["datasets"], key), location) is None

        fill("")            # cancelled: nothing changes
        page.editDataset(key)
        assert dm.find(dm.load()["datasets"], key)["name"] == "Test vault"

        fill("save")
        before = dm.load()
        for which in ("groups", "locations", "transports"):
            page.editList(which, "")
        assert dm.load() == before      # opening and saving a list alters nothing

        fill("delete")
        page.editDataset(key)
        assert dm.find(dm.load()["datasets"], key) is None
    finally:
        forms.auto = None


def test_a_form_can_be_typed_and_saved(env):
    """The real FormDialog: the first field has the focus, Ctrl+Enter saves."""
    env.hub.select("DATA", False)

    def fill():
        QTest.qWait(150)
        for letter in "abc":
            QTest.keyClick(env.window, letter)
        QTest.keyClick(env.window, Qt.Key_Return, Qt.ControlModifier)

    env.hub.root.after(100, fill)
    env.hub.dataMap.newDataset("")
    assert env.hub.dataMap.details["name"].endswith("abc")
    assert env.hub.forms.spec == {}


def test_the_lists_show_what_is_there_and_keep_it(env):
    """The real FormDialog again, for a list: Save writes what it shows, so an empty one would remove everything."""
    import shared_data_map as dm
    env.hub.select("DATA", False)

    def save(which, key="", typed=""):
        def press():
            for letter in typed:
                QTest.keyClick(env.window, letter)
            QTest.keyClick(env.window, Qt.Key_Return, Qt.ControlModifier)
        env.hub.root.after(150, press)
        env.hub.dataMap.editList(which, key)
        return dm.load()[which]
    for which in ("groups", "locations", "transports"):
        had = dm.load()[which]
        assert len(had) > 1 and save(which) == had, which
    last = had[-1]
    try:
        assert save("transports", last["key"], "x") == had[:-1] + [{**last, "name": last["name"] + "x"}]
    finally:
        save("transports", last["key"], "\b")
    assert dm.load()["transports"] == had


def delete_folder(project):
    shutil.rmtree(project["path"])


def test_a_project_can_be_removed_once_its_folder_is_deleted(env):
    from shared_project_db import ProjectDatabase
    project = make(env, name="Gone")
    pid, client, db = project["id"], project["client_id"], env.tracker.db
    count = lambda: next(c["project_count"] for c in db.data["clients"] if c["id"] == client)
    before = count()
    delete_folder(project)
    env.answers.next = [0]              # Close
    env.tracker.do("open")
    assert env.answers.asked[0][0] == "Folder Not Found" and project["path"] in env.answers.asked[0][1]
    assert db.get_project_by_id(pid) and env.opened == []
    env.answers.next = [-1]             # Esc
    env.tracker.do("open")
    assert db.get_project_by_id(pid)
    env.answers.next = [1]
    env.tracker.do("open")
    assert db.get_project_by_id(pid) is None and count() == before - 1
    assert ProjectDatabase().get_project_by_id(pid) is None
    assert env.tracker.selected != pid and pid not in [p["id"] for p in env.tracker.listed]
    assert (env.hub.session.project or {}).get("id") != pid


@pytest.mark.parametrize("command", ["rename", "archive", "promote"])
def test_what_moves_a_folder_says_first_that_it_is_gone(env, command):
    env.tracker.setStatus("all")
    project = make(env, name=f"Gone {command}", sandbox=command == "promote")
    delete_folder(project)
    env.answers.next = [1]              # and asks nothing else
    env.tracker.do(command)
    assert env.tracker.db.get_project_by_id(project["id"]) is None
    env.tracker.setStatus("active")


def test_a_project_on_a_drive_that_is_off_is_not_removed(env):
    project = make(env, name="Away")
    drive = Path(project["path"]).parent
    drive.rename(drive.with_name("off"))
    try:
        env.answers.next = [1]          # there is only OK
        env.tracker.do("open")
        assert "drive is connected" in env.answers.asked[0][1]
        assert env.tracker.db.get_project_by_id(project["id"])
    finally:
        drive.with_name("off").rename(drive)


def test_not_removed_when_the_folder_came_back_meanwhile(env):
    project = make(env, name="Back")
    delete_folder(project)

    def answer(*_question):
        Path(project["path"]).mkdir()
        return 1
    env.hub.dialogs.auto = answer
    try:
        env.tracker.do("open")
    finally:
        env.hub.dialogs.auto = env.answers
    assert env.tracker.db.get_project_by_id(project["id"])


def test_removed_from_the_overview(env):
    project = make(env, name="Off the board")
    pid = project["id"]
    env.tracker.do("star")
    env.hub.select("OVERVIEW", False)
    overview = env.hub._overview
    overview.select(pid)
    assert pid in [r["pid"] for r in overview._rows.rows]
    delete_folder(project)
    env.answers.next = [1]
    env.tracker.openFolderOf(pid)
    assert pid not in [r["pid"] for r in overview._rows.rows] and env.tracker.selected == ""
    QTest.qWait(100)
    assert env.warnings == []
