"""Ctrl+K, the box that finds and starts anything (modules/qml_hub/finder.py and FindBox.qml), on made-up projects."""
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "modules")]

from PySide6.QtCore import QObject, Qt
from PySide6.QtTest import QTest

from qml_hub.finder import words
from test_qml_hub import Program, clean, env, key, make, tap, until         # noqa: F401 (fixtures)
from test_qml_hub_more import button, click, items


@pytest.fixture(scope="module")
def projects(env):
    """Websites, one of them made with VitePress, a DJ set and a render."""
    made = {"hobo": make(env, "WEB", client="Acme", name="Hobo Shop"), "bakery": make(env, "WEB", client="Déjà Vu", name="Bakery"),
            "set": make(env, "AUDIO", client="Personal", name="Harbour Night", subtype="DJ"), "render": make(env, client="Acme", name="Harbour Render")}
    dev = Path(made["hobo"]["path"]) / "02_Development"
    dev.mkdir(exist_ok=True)
    (dev / "package.json").write_text(json.dumps({"scripts": {"docs:dev": "x", "docs:build": "x"}}))
    yield made
    env.tracker.db.remove_synced_projects([p["id"] for p in made.values()])


@pytest.fixture(autouse=True)
def nothing_used_yet(env, projects):
    env.hub.config_manager.config.pop("recent_tools", None)
    env.hub.select("OVERVIEW", False)
    yield
    box(env).setProperty("visible", False)


def box(env):
    return env.window.findChild(QObject, "findBox")


def ask(env, text):
    """What it finds for that, as (kind, name, about)."""
    env.hub.finder.start()
    env.hub.finder.search(text)
    return [(r["kind"], r["name"], r["about"]) for r in env.hub.finder.rows.rows]



def write(env, text):
    """Into the box, as the keyboard does."""
    for letter in text:
        QTest.keyClick(env.window, letter)
    QTest.qWait(30)


def here(env):
    """The row that Enter takes."""
    found = env.window.findChild(QObject, "found")
    row = env.hub.finder.rows.get(found.property("currentIndex"))
    return row and (row["name"], row["about"])


def press(env, k, modifier=Qt.NoModifier):
    key(env, k, modifier)
    QTest.qWait(60)             # what it starts comes after the box has closed


# ----- what it finds

def test_names_are_split_as_you_would_type_them():
    assert words("VitePress-\u00dcbung_3D") == ["vite", "press", "ubung", "3", "d"]
    assert words("  HYPHEN-V, \u0160uma & \u0110or\u0111e ") == ["hyphen", "v", "suma", "dorde"]
    assert words("") == words("\u2013 / ?") == []


def test_every_word_counts_and_the_start_of_a_name_comes_first(env):
    assert ask(env, "hob")[0] == ("Project", "Hobo Shop", "Acme \u00b7 Web Development")
    assert {n for k, n, _a in ask(env, "harbour") if k == "Project"} == {"Harbour Night", "Harbour Render"}
    assert [n for _k, n, _a in ask(env, "render harb")] == ["Harbour Render"]
    assert ask(env, "shop acme")[0][1] == ask(env, "acme shop")[0][1] == "Hobo Shop"
    assert ask(env, "DEJA")[0][1] == ask(env, "d\u00e9j\u00e0 bak")[0][1] == "Bakery"
    assert ask(env, "hobo nothinglikeit") == ask(env, "zzz") == ask(env, " -") == []
    assert ask(env, "web")[0] == ("Page", "Web", "")                    # the whole name before one that only starts like it


def test_a_tool_and_a_project_in_one_go(env):
    assert ask(env, "dev hob")[0] == ("Tool", "Dev Server", "Hobo Shop")
    assert ask(env, "bakery pub")[0] == ("Tool", "Publish", "Bakery")
    assert ("Tool", "Dev Server", "Bakery") not in ask(env, "dev bak")              # that one isn't made with VitePress
    assert {a for _k, n, a in ask(env, "publish") if n == "Publish"} == {"Bakery", "Hobo Shop"}
    assert not [n for k, n, _a in ask(env, "acme") if k == "Tool"]                  # its tools only when you ask for one


def test_tools_folders_settings_and_pages(env):
    kinds = {name: kind for text in ("traktor", "web", "photo", "settings", "invoice", "notes", "homebox", "new dj", "drives")
             for kind, name, _about in ask(env, text)}
    for name, kind in {"Traktor Music Sync": "Tool", "Web folder": "Folder", "Web archive folder": "Folder", "Web notes": "Notes",
                       "Photo settings": "Settings", "Settings": "Settings", "Outgoing": "Page", "Homebox": "Tool", "New DJ project": "New project",
                       "Drives": "Settings"}.items():
        assert kinds.get(name) == kind, name


def test_settings_tabs_and_business_sections_are_the_real_ones(env):
    from qml_hub import finder, tkqt
    env.hub.openSettings("", "Drives")
    window = env.hub._settings_window
    book = next(w for w in window.winfo_children() if isinstance(w, tkqt.Notebook))
    titles = [book.tab(t, "text") for t in book.tabs()]
    assert set(titles) == set(finder.TABS) - (set() if sys.platform == "win32" else {"Startup Apps"})
    assert book.tab(book.select(), "text") == "Drives"
    env.hub.openSettings("", "Paths")                                   # it is open: only the tab changes
    assert env.hub._settings_window is window and book.tab(book.select(), "text") == "Paths"
    window._close_asked()
    until(lambda: not window.winfo_exists())
    invoices = Path(os.environ["FASTRACK_APPDATA"]) / "global_invoice"
    invoices.mkdir(exist_ok=True)
    shutil.copy(ROOT / "modules/invoice_manager/core/config.json.example", invoices / "config.json")
    env.hub.business.go("outgoing")                                     # it is made at that moment
    manager = env.hub.business.invoice_manager
    assert manager._active == "outgoing" and set(manager.sections) == set(finder.SECTIONS)


def test_archived_projects_come_last_and_their_tools_not_at_all(env, projects):
    pid = projects["bakery"]["id"]
    env.tracker.db.data["projects"][[p["id"] for p in env.tracker.db.data["projects"]].index(pid)]["status"] = "archived"
    try:
        found = ask(env, "acme") + ask(env, "bak")
        assert ("Project", "Bakery", "D\u00e9j\u00e0 Vu \u00b7 Web Development \u00b7 Archived") in found
        assert not ask(env, "publish bakery") or ask(env, "publish bakery")[0][0] != "Tool"
    finally:
        env.tracker.db.get_project_by_id(pid)["status"] = "active"


# ----- the box itself

def test_a_few_letters_and_enter(env, projects):
    key(env, Qt.Key_K, Qt.ControlModifier)
    assert box(env).property("opened")
    write(env, "hob")
    assert here(env) == ("Hobo Shop", "Acme \u00b7 Web Development")
    press(env, Qt.Key_Return)
    assert not box(env).property("opened")
    assert env.hub.view == "projects" and env.tracker.selected == projects["hobo"]["id"] and env.window.property("panel") == "content"
    assert env.hub.backLabel == "Overview"
    press(env, Qt.Key_Backspace)                                        # the keys are the hub's again
    assert env.hub.view == "overview"


def test_shift_enter_opens_a_projects_folder(env, projects):
    key(env, Qt.Key_K, Qt.ControlModifier)
    write(env, "bakery")
    press(env, Qt.Key_Return, Qt.ShiftModifier)
    until(lambda: env.opened)
    assert Path(env.opened[0]) == Path(projects["bakery"]["path"]) and env.hub.view == "overview"


def test_the_last_job_is_ctrl_k_enter(env, projects):
    key(env, Qt.Key_K, Qt.ControlModifier)
    write(env, "dev hob")
    press(env, Qt.Key_Return)
    assert len(Program.started) == 1 and str(projects["hobo"]["path"]) in " ".join(map(str, Program.started[0].command))
    Program.started[0].finish()
    key(env, Qt.Key_K, Qt.ControlModifier)
    assert here(env) == ("Dev Server", "Hobo Shop")
    press(env, Qt.Key_Return)
    assert len(Program.started) == 2 and Program.started[1].command == Program.started[0].command


def test_a_running_job_can_be_stopped_from_it(env, projects):
    env.tracker.runAction(projects["hobo"]["id"], "vitepress_dev")
    key(env, Qt.Key_K, Qt.ControlModifier)
    write(env, "stop")
    assert here(env) == ("Stop Dev Server", "Hobo Shop")
    press(env, Qt.Key_Return)
    until(lambda: not env.hub.jobs.running)


def test_arrows_escape_and_the_key_again(env):
    key(env, Qt.Key_K, Qt.ControlModifier)
    write(env, "harbour")
    first = here(env)
    key(env, Qt.Key_Down)
    assert here(env) != first
    key(env, Qt.Key_Up)
    key(env, Qt.Key_Up)
    assert here(env) == first
    write(env, "x")
    key(env, Qt.Key_Return)                                             # nothing found: nothing to take
    assert box(env).property("opened") and not env.hub.finder.rows.rows
    key(env, Qt.Key_Escape)
    assert not box(env).property("opened")
    key(env, Qt.Key_K, Qt.ControlModifier)
    assert here(env) and env.window.findChild(QObject, "find").property("text") == ""          # each time from the start
    key(env, Qt.Key_K, Qt.ControlModifier)
    assert not box(env).property("opened")
    key(env, Qt.Key_W, Qt.ShiftModifier)
    assert env.hub.primaryKey == "WEB"


def test_other_shortcuts_wait_while_it_is_open(env):
    env.hub.select("WEB", False)
    key(env, Qt.Key_K, Qt.ControlModifier)
    key(env, Qt.Key_N, Qt.ControlModifier)
    assert not env.hub.creation.active
    key(env, Qt.Key_Escape)
    key(env, Qt.Key_N, Qt.ControlModifier)
    assert env.hub.creation.active
    key(env, Qt.Key_K, Qt.ControlModifier)                              # and it doesn't come over a form you are filling in
    assert not box(env).property("opened")


def test_a_new_project_of_a_kind(env):
    key(env, Qt.Key_K, Qt.ControlModifier)
    write(env, "new dj")
    press(env, Qt.Key_Return)
    assert env.hub.creation.ready and env.hub.creation.title == "New DJ project"
    QTest.qWait(50)
    write(env, "Someone")                                               # the first field has the keys
    assert "Someone" in env.hub.creation.values.values()


def test_the_mouse(env, projects):
    click(env, items(env.window.contentItem(), lambda i: i.objectName() == "findButton")[0])
    assert box(env).property("opened")
    write(env, "hobo")
    row = items(env.window.contentItem(), lambda i: i.objectName() == "foundRow")[0]
    click(env, row)
    QTest.qWait(60)
    assert env.tracker.selected == projects["hobo"]["id"] and env.hub.view == "projects"


# ----- Run again

def test_run_again_on_the_overview(env, projects):
    strip = env.window.findChild(QObject, "runAgain")
    assert not strip.isVisible()
    env.tracker.runAction(projects["hobo"]["id"], "vitepress_build")
    env.hub.run_script("DATA", "format_genres")
    until(lambda: env.ran)
    env.hub.run_script("AUDIO", "sync_playlists", "DJ", direct_run=True)
    assert [(r["name"], r["about"]) for r in env.hub.recents.rows] == [
        ("Traktor Music Sync", ""), ("Format Genres", ""), ("Build", "Hobo Shop")]
    assert env.ran == ["PipelineScript_Audio_FormatGenres"], "it has a window"
    for program in Program.started:
        program.finish()
    count = len(Program.started)
    QTest.qWait(50)
    click(env, button(env, "Build  \u00b7  Hobo Shop"))
    assert len(Program.started) == count + 1 and "--build" in Program.started[-1].command
    assert env.hub.recents.rows[0]["name"] == "Build"                   # each only once, the last one first
    saved = json.loads((Path(os.environ["FASTRACK_APPDATA"]) / "config.json").read_text(encoding="utf-8"))["recent_tools"]
    assert [s["tool"][2] for s in saved] == ["vitepress_build", "sync_playlists", "format_genres"]


def test_a_tool_that_moved_is_still_there_once(env):
    env.hub.config_manager.config["recent_tools"] = [{"tool": ["DATA", None, "poweramp_sync"], "project": "", "window": True, "when": 1.0}]
    env.hub.recents.refresh()
    assert [(r["name"], r["category"], r["sub"], r["window"]) for r in env.hub.recents.rows] == [("Sync to PowerAmp", "AUDIO", "DJ", True)]
    env.hub.run_script("AUDIO", "poweramp_sync", "DJ", direct_run=True)
    assert [r["name"] for r in env.hub.recents.rows] == ["Sync to PowerAmp"] and not env.hub.recents.rows[0]["window"]
    assert Program.started[-1].command[-1] == "--auto-run"


def test_what_is_gone_is_not_offered(env):
    pid = make(env, "WEB", client="Acme", name="Short")["id"]
    env.hub.config_manager.config["recent_tools"] = [
        {"tool": ["WEB", None, "publish_static"], "project": pid, "window": False, "when": 1.0},
        {"tool": ["WEB", None, "no such tool"], "project": "", "window": False, "when": 1.0}, "nonsense", {"when": "x"}]
    assert [r["name"] for r in env.hub.recents.list()] == ["Publish"]
    env.tracker.db.remove_synced_projects([pid])
    env.hub.recents.refresh()
    assert env.hub.recents.rows == []


# ----- R

def test_r_presses_the_green_button(env, projects, monkeypatch):
    did = []
    monkeypatch.setattr(type(env.tracker), "_run_workflow_step", lambda _s, project, step: did.append((project["id"], step.name)))
    env.hub.showProject(projects["render"]["id"])
    until(lambda: env.tracker.details["steps"])
    assert env.tracker.details["green"]["command"] == "open"            # its next step only ticks a box: that is not R's work
    opened = []
    monkeypatch.setattr(env.tracker, "_open_in_file_manager", lambda path: opened.append(path.name))
    key(env, Qt.Key_R)
    assert opened == [Path(projects["render"]["path"]).name] and did == []
    env.hub.showProject(projects["set"]["id"])
    until(lambda: env.tracker.details["green"]["command"] == "nextStep")
    assert "R: Import the recording" in env.window.property("keysHere")
    key(env, Qt.Key_R)
    assert did == [(projects["set"]["id"], "Import the recording")]


def test_r_right_after_selecting_waits_for_the_folder(env, projects, monkeypatch):
    did = []
    monkeypatch.setattr(type(env.tracker), "_run_workflow_step", lambda _s, project, step: did.append(project["id"]))
    env.hub.showProject(projects["set"]["id"])
    env.tracker.next()                                                  # its folder is being read
    until(lambda: did)
    assert did == [projects["set"]["id"]]
    env.hub.showProject(projects["render"]["id"])
    env.tracker._workflow = env.tracker._detail_data = None
    env.tracker.next()
    env.hub.showProject(projects["hobo"]["id"])                         # you went on: not for that one any more
    until(lambda: env.tracker.details["steps"])
    QTest.qWait(100)
    assert len(did) == 1


def test_r_archives_what_is_done_after_asking(env, monkeypatch):
    from project_workflow import DONE, StepState, WorkflowState
    project = make(env, name="All done")
    env.tracker._workflow = WorkflowState([StepState("a", "Only step", "", "confirm", "", DONE, "")])
    env.tracker.detailsChanged.emit()
    until(lambda: env.tracker._detail_data)
    env.tracker._workflow = WorkflowState([StepState("a", "Only step", "", "confirm", "", DONE, "")])
    env.tracker.detailsChanged.emit()
    assert env.tracker.details["ready"] and "R: Archive\u2026" in env.window.property("keysHere")
    env.answers.next = [1]                                              # No
    key(env, Qt.Key_R)
    until(lambda: not env.answers.next)
    assert "archive" in " ".join(env.answers.asked[0]).lower() and Path(project["path"]).is_dir()
    env.tracker.db.remove_synced_projects([project["id"]])


def test_r_opens_the_folder_of_what_is_archived(env, projects, monkeypatch):
    env.hub.showProject(projects["render"]["id"])
    until(lambda: env.tracker._detail_data)
    monkeypatch.setattr(env.tracker, "selected_project", {**env.tracker.selected_project, "status": "archived"})
    env.tracker._workflow = None
    opened = []
    monkeypatch.setattr(env.tracker, "_open_in_file_manager", lambda path: opened.append(path.name))
    key(env, Qt.Key_R)
    assert opened == [Path(projects["render"]["path"]).name]


def test_no_warnings_from_any_of_this(env):
    assert env.warnings == []
