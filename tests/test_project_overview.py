"""The Overview board (ui_project_overview) and starring in the project
tracker: the Star button, F, the ★ in the list and grid, what FastRack
records as work on a project, the board's rules, its folder reading, its
keyboard moves and the hub's routing. Everything lives in tmp_path."""

import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))

import tkinter as tk

import project_commands  # noqa: E402
import project_focus  # noqa: E402
import project_workflow  # noqa: E402
from ui_project_overview import (  # noqa: E402
    ACCENT, ALL, ITEM_BG_SELECTED, LIST_BG, WARNING, ProjectOverviewPanel, next_step_line,
)
from ui_session_state import SessionState  # noqa: E402
from test_project_explorer_grid import app, settle  # noqa: E402,F401  (fixture re-used)


@pytest.fixture(autouse=True)
def activity_file(tmp_path, monkeypatch):
    path = tmp_path / "activity.json"
    monkeypatch.setenv("FASTRACK_ACTIVITY", str(path))
    return path


@pytest.fixture(autouse=True)
def no_dialogs(monkeypatch):
    shown = []
    for name in ("showinfo", "showerror", "showwarning"):
        monkeypatch.setattr(project_commands.messagebox, name, lambda *a, _n=name, **k: shown.append((_n, a)))
    return shown


def photo_ids(app):
    return [p["id"] for p in sorted(app.db.get_all_projects("all"),
                                    key=lambda p: p["project_name"])]


def add_web_project(app, name="Site"):
    folder = app.tmp_path / "_work" / "Active" / "Web" / f"2026-12-01_{name}"
    folder.mkdir(parents=True)
    return app.db.register_project({
        "client_name": "Client", "project_name": name, "project_type": "Web",
        "date_created": "2025-01-01", "path": str(folder),
        "base_directory": str(folder.parent), "metadata": {}})


def wait_for(panel, window, seconds=10):
    deadline = time.time() + seconds
    while (panel._worker_running or panel._selection_reader.busy) and time.time() < deadline:
        window.update()
        time.sleep(0.01)
    window.update()
    assert not panel._worker_running and not panel._selection_reader.busy


def make_panel(app, window, **kw):
    shown = []
    panel = ProjectOverviewPanel(window, app, on_show_project=shown.append, **kw)
    panel.pack(fill="both", expand=True)
    panel.shown = shown
    app.on_star_changed = panel.refresh     # what the hub wires
    return panel


def row_texts(panel, pid):
    row = panel._rows[pid]
    return [str(row[k].cget("text")) for k in ("name", "sub", "step")]


def details_texts(panel):
    out = []

    def walk(w):
        for child in w.winfo_children():
            try:
                out.append(str(child.cget("text")))
            except tk.TclError:
                pass
            walk(child)
    walk(panel.details_sections)
    return out


# ---- starring in the tracker ------------------------------------------------

def test_star_the_selected_project(app, tk_window):
    pid = photo_ids(app)[0]
    changed = []
    app.on_star_changed = lambda: changed.append(True)
    assert app.select_project_by_id(pid)
    settle(tk_window, 0.2)
    assert app.star_btn.cget("text") == app._STAR_TEXT[False]

    assert app.toggle_star() is True
    assert project_focus.is_starred(app.db.get_project_by_id(pid))
    assert app.star_btn.cget("text") == app._STAR_TEXT[True]
    item = next(i for i, p in app.tree_item_to_project.items() if p["id"] == pid)
    assert app.project_tree.item(item, "values")[2].startswith("\u2605 ")
    stars = [i for i in app.grid_canvas.find_all()
             if app.grid_canvas.type(i) == "text" and app.grid_canvas.itemcget(i, "text") == "\u2605"]
    assert len(stars) == 1                      # the grid card carries a star too
    assert changed == [True]

    assert app.toggle_star() is False
    assert not project_focus.is_starred(app.db.get_project_by_id(pid))
    assert not app.project_tree.item(item, "values")[2].startswith("\u2605")


def test_several_projects_are_starred_together_and_unstarred_when_all_are(app):
    a, b, c = photo_ids(app)[:3]
    project_focus.set_starred(app.db, a, True)
    assert app.toggle_star([a, b]) is True          # not all starred yet: star both
    assert all(project_focus.is_starred(app.db.get_project_by_id(i)) for i in (a, b))
    assert app.toggle_star([a, b]) is False         # all starred: unstar both
    assert not any(project_focus.is_starred(app.db.get_project_by_id(i)) for i in (a, b, c))
    assert app.toggle_star([]) is None


def test_what_fastrack_does_to_a_project_counts_as_work(app, monkeypatch):
    pid = photo_ids(app)[0]
    project = app.db.get_project_by_id(pid)
    opened = []
    monkeypatch.setattr(app, "_open_in_file_manager", opened.append)
    app._open_project_folder(project)
    assert opened and project_focus.activity_log().get(pid)["what"] == "Opened its folder"

    import subprocess
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: None)
    app._run_project_action_for(project, {"name": "Export", "path": "tool.py"})
    assert project_focus.activity_log().get(pid)["what"] == "Ran Export"


# ---- the board --------------------------------------------------------------

def test_the_board_lists_starred_projects_and_cleaned_up_categories(app, tk_window):
    ids = photo_ids(app)
    project_focus.set_starred(app.db, ids[3], True)
    panel = make_panel(app, tk_window)
    panel.refresh()
    wait_for(panel, tk_window)
    # 12 open shoots: Photo isn't cleaned up, only the starred one shows.
    assert panel._order == [ids[3]]
    assert panel._filters[ALL]["count"].cget("text") == "1"
    assert panel._filters["Photo"]["count"].cget("text") == "1"

    panel.set_few(15)                                  # 12 or fewer: the whole category shows
    assert set(panel._order) == set(ids) and panel._order[0] == ids[3]   # starred first
    assert app.settings.get("overview_few") == 15
    assert panel.subtitle_label.cget("text").startswith("Starred, worked on in the last 14 days")

    panel.set_auto(False)                              # starred only
    assert panel._order == [ids[3]]
    assert not panel.rules_box.winfo_manager()
    assert app.settings.get("overview_auto") is False


def test_a_category_narrows_the_list(app, tk_window):
    ids = photo_ids(app)
    project_focus.set_starred(app.db, ids[0], True)
    site = add_web_project(app)
    project_focus.set_starred(app.db, site, True)
    panel = make_panel(app, tk_window, categories=lambda: ["Photo", "Web"])
    panel.refresh()
    assert set(panel._order) == {ids[0], site}
    assert "Web" in row_texts(panel, site)[1]          # the category is said when all show

    panel.set_category("Web")
    assert panel._order == [site]
    assert "Web" in panel.title_label.cget("text")
    assert panel.subtitle_label.cget("text") == "Its one open project"
    assert app.settings.get("overview_category") == "Web"

    panel.move_selection(-1, 0)                        # Left: the previous category
    assert panel.category == "Photo" and panel._order == [ids[0]]
    panel.move_selection(-1, 0)
    panel.move_selection(-1, 0)                        # stops at All categories
    assert panel.category == ALL


def test_an_empty_board_says_how_to_fill_it(app, tk_window):
    panel = make_panel(app, tk_window)
    panel.set_auto(False)
    assert panel.empty_label.winfo_manager() and not panel._rows
    assert "Star" in panel.empty_label.cget("text")


def test_the_board_reads_folders_for_recent_work_and_next_steps(app, tk_window, activity_file):
    ids = photo_ids(app)
    project_focus.set_starred(app.db, ids[0], True)
    panel = make_panel(app, tk_window)
    panel.refresh(rescan=True)
    wait_for(panel, tk_window)
    log = project_focus.ActivityLog(activity_file)
    assert all(log.get(i).get("scanned") for i in ids)     # every open project's folder was read
    assert panel._order == [ids[0]]
    # An empty shoot: its next step is the first of the Photo workflow.
    assert row_texts(panel, ids[0])[2] == "Import from card"

    # A file written in another shoot's folder: it was worked on just now.
    folder = Path(app.db.get_project_by_id(ids[5])["path"])
    (folder / "edit.xmp").write_text("x", encoding="utf-8")
    panel.refresh(rescan=True)
    wait_for(panel, tk_window)
    assert panel._order == [ids[0], ids[5]]
    assert "Folder changed just now" in row_texts(panel, ids[5])[1]


def test_row_actions(app, tk_window, monkeypatch):
    ids = photo_ids(app)
    project_focus.set_starred(app.db, ids[1], True)
    panel = make_panel(app, tk_window)
    panel.set_auto(False)
    assert panel._order == [ids[1]]

    opened = []
    monkeypatch.setattr(app, "_open_in_file_manager", opened.append)
    panel.select(ids[1])
    panel.open_folder()
    assert opened and project_focus.activity_log().get(ids[1])["what"] == "Opened its folder"

    panel.activate_selected()
    assert panel.shown == [ids[1]]

    panel.toggle_star()                                # unstar from the board
    assert not project_focus.is_starred(app.db.get_project_by_id(ids[1]))
    assert panel._rows == {} and panel.selected_id is None


def test_overview_selection_and_collapsible_settings(app, tk_window):
    first, second = photo_ids(app)[:2]
    for pid in (first, second):
        project_focus.set_starred(app.db, pid, True)
    panel = make_panel(app, tk_window)
    panel.refresh()
    wait_for(panel, tk_window)
    assert not panel.settings_box.winfo_manager()
    panel.select(first)
    panel._toggle_settings()
    assert panel.settings_box.winfo_manager()
    panel._toggle_settings()
    assert panel.selected_id == first
    panel.select(second)
    assert panel._rows[first]["bar"].cget("bg") == LIST_BG
    assert panel._rows[second]["bar"].cget("bg") == ACCENT
    for side in ("left", "right"):
        assert panel._rows[second][side].cget("bg") == ITEM_BG_SELECTED


def test_the_side_panel_shows_progress_and_the_next_step(app, tk_window):
    pid = photo_ids(app)[2]
    project_focus.set_starred(app.db, pid, True)
    panel = make_panel(app, tk_window)
    panel.set_auto(False)
    assert "Select a project to see where it is." == panel.details_empty.cget("text")
    panel.select(pid)
    wait_for(panel, tk_window)
    texts = details_texts(panel)
    assert app.db.get_project_by_id(pid)["project_name"] in texts
    assert "PROGRESS" in texts and "Import from card" in texts
    assert "\u2605  Starred" in texts
    panel.toggle_paths()
    assert any(t.startswith("Project record") for t in details_texts(panel))
    assert app.settings.get("overview_paths_open") is True


def test_steps_run_from_the_board_act_on_its_project(app, tk_window):
    """The tracker has another project selected: ticking on the board still
    ticks the board's project."""
    ids = photo_ids(app)
    app.select_project_by_id(ids[0])
    settle(tk_window, 0.2)
    folder = app.tmp_path / "_work" / "Active" / "Photo" / "2026-12-01_Studio_Wedding"
    folder.mkdir(parents=True)
    client = app.db.register_project({
        "client_name": "Studio", "project_name": "Wedding", "project_type": "Photo",
        "date_created": "2026-12-01", "path": str(folder), "base_directory": str(folder.parent),
        "metadata": {"is_personal": False, "starred": True}})
    panel = make_panel(app, tk_window)
    panel.set_auto(False)
    panel.select(client)

    panel.tick_step(client, "invoice")
    assert "invoice" in app.db.get_project_by_id(client)["metadata"]["workflow_done"]
    assert not app.db.get_project_by_id(ids[0])["metadata"].get("workflow_done")
    assert app.selected_project["id"] == ids[0]
    assert project_focus.activity_log().get(client)["what"] == "Ticked Invoice"


def test_a_finished_project_is_archived_from_the_board(app, tk_window, monkeypatch):
    pid = photo_ids(app)[3]
    project_focus.set_starred(app.db, pid, True)
    panel = make_panel(app, tk_window)
    panel.set_auto(False)
    monkeypatch.setattr(project_commands.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(project_commands.ArchiveManager, "archive_project",
                        staticmethod(lambda project, db: db.update_project_status(project["id"], "archived")
                                     or True))
    panel.select(pid)
    panel.archive(pid)
    assert app.db.get_project_by_id(pid)["status"] == "archived"
    assert panel._rows == {}                           # archived projects leave the board


def test_selecting_a_row_makes_it_the_current_project(app, tk_window):
    pid = photo_ids(app)[2]
    project_focus.set_starred(app.db, pid, True)
    app.session = SessionState()
    panel = make_panel(app, tk_window)
    panel.set_auto(False)
    panel.select(pid)
    assert app.session.project["id"] == pid
    assert panel.selected_project()["id"] == pid


def test_up_and_down_move_through_the_list(app, tk_window):
    ids = photo_ids(app)
    for pid in ids[:3]:
        project_focus.set_starred(app.db, pid, True)
    panel = make_panel(app, tk_window)
    panel.set_auto(False)
    order = list(panel._order)
    assert len(order) == 3
    panel.move_selection(0, 0)                         # nothing selected: the first row
    assert panel.selected_id == order[0]
    panel.move_selection(0, 1)
    panel.move_selection(0, 1)
    panel.move_selection(0, 1)                         # stops at the bottom
    assert panel.selected_id == order[2]
    panel.move_selection(0, -1)
    assert panel.selected_id == order[1]


def _state(*steps):
    return project_workflow.WorkflowState(steps=[
        project_workflow.StepState(key=k, name=n, icon="", action=a, folder="", state=st, note=note)
        for k, n, a, st, note in steps])


def test_the_next_step_column_says_where_a_project_is():
    active = {"status": "active"}
    nxt = _state(("a", "Import", "x", project_workflow.DONE, ""),
                 ("b", "Export", "x", project_workflow.NEXT, ""))
    assert next_step_line(nxt, active)[0] == "Export"
    done = _state(("a", "Import", "x", project_workflow.DONE, ""))
    assert next_step_line(done, active) == ("Ready to archive", ACCENT)
    draft = _state(("i", "Invoice", "invoice", project_workflow.NEXT, "draft saved, not numbered yet"))
    assert next_step_line(draft, active)[0] == "Invoice: draft saved"
    stuck = _state(("a", "HYPHEN-V", "x", project_workflow.BLOCKED, "Broken link"))
    assert next_step_line(stuck, active)[0] == "HYPHEN-V: Broken link"
    repair = _state(("publish", "Publish to HYPHEN-V", "publish_hyphenv",
                     project_workflow.NEXT, "Local link needs repair"))
    assert next_step_line(repair, active) == ("Repair link", WARNING)
    assert next_step_line(None, active)[0] == ""


# ---- going to a project: the filters follow it ------------------------------

def listed(app, pid):
    return any(p["id"] == pid for p in app.tree_item_to_project.values())


def test_going_to_a_hidden_project_switches_the_filters_to_its_own(app, tk_window):
    pid = photo_ids(app)[4]                      # the fixture's shoots: personal, active
    app.set_scopes({"client"})                   # Work only...
    for key, var in app.filter_toggles.items():
        var.set(key == "archived")               # ...and Archive only: it is hidden twice over
    app._on_filter_changed()
    assert not listed(app, pid)

    assert app.focus_project(pid)
    settle(tk_window, 0.2)
    assert app.filter_scopes == {"personal"}
    assert app._get_active_statuses() == {"active"}
    assert listed(app, pid) and app.selected_project["id"] == pid
    assert app.settings.get("filter_scopes") == ["personal"]
    assert app.settings.get("filter_statuses") == ["active"]


def test_filters_that_already_show_the_project_stay(app, tk_window):
    pid = photo_ids(app)[0]
    app.set_scopes({"personal", "client"})
    for key, var in app.filter_toggles.items():
        var.set(key in ("active", "archived"))
    assert app._show_view_of(app.db.get_project_by_id(pid)) == []
    assert app.filter_scopes == {"personal", "client"}
    assert app._get_active_statuses() == {"active", "archived"}


def test_a_sandbox_project_turns_on_sandbox(app, tk_window):
    pid = photo_ids(app)[2]
    app.db.update_project_metadata(pid, {"is_sandbox": True})
    for key, var in app.filter_toggles.items():
        var.set(key == "active")
    app._on_filter_changed()
    assert app._show_view_of(app.db.get_project_by_id(pid)) == ["Sandbox"]
    assert app._get_active_statuses() == {"sandbox"} and listed(app, pid)


def test_the_shared_filter_follows_too(app, tk_window):
    session = SessionState(initial_scopes=["client"])
    app.session = session
    session.add_listener(app._on_session_change)
    app.filter_scopes = {"client"}
    pid = photo_ids(app)[1]
    app.focus_project(pid)
    assert session.scopes == {"personal"} and app.filter_scopes == {"personal"}
    assert listed(app, pid)


# ---- the hub ----------------------------------------------------------------

def test_the_hub_routes_the_board():
    from fastrack_hub_tk import ProfessionalPipelineGUI as Hub
    hub = object.__new__(Hub)
    hub.CATEGORY_ORDER = ["OVERVIEW", "SANDBOX", "WEB", "VISUAL"]
    hub.OPERATIONS_ORDER = ["BUSINESS", "PHOTO"]
    assert hub._overview_categories() == ["Web", "Visual", "Photo"]

    project = {"id": "p1", "project_type": "Photo"}
    calls = []
    hub.project_tracker = SimpleNamespace(
        db=SimpleNamespace(get_project_by_id=lambda pid: project if pid == "p1" else None),
        focus_project=lambda pid: calls.append(("focus", pid)),
        select_project_by_id=lambda pid: calls.append(("select", pid)),
        toggle_star=lambda: calls.append(("star", None)))
    hub.session = SessionState(["OVERVIEW"])
    hub._flush_category_apply = lambda: calls.append(("apply", None))
    hub._update_panel_focus = lambda: None
    hub._focus_tracker_widget = lambda: calls.append(("focus_list", None))
    hub._show_project_from_overview("p1")
    assert hub.session.categories == ["PHOTO"]
    assert calls[0] == ("focus", "p1") and ("focus_list", None) in calls
    assert hub.focused_panel == "tracker"

    # F stars on the board when it is in front, in the list otherwise.
    board = SimpleNamespace(toggle_star=lambda: calls.append(("board_star", None)))
    hub.root = SimpleNamespace(focus_get=lambda: None)
    hub.overview = board
    hub._right_panel = "overview"
    hub.toggle_star()
    hub._right_panel = "tracker"
    hub.toggle_star()
    assert calls[-2:] == [("board_star", None), ("star", None)]


def test_overview_selection_reads_off_thread_and_keeps_cached_progress(app, tk_window, monkeypatch):
    import threading
    import ui_project_overview as overview

    first, second = photo_ids(app)[:2]
    for pid in (first, second):
        project_focus.set_starred(app.db, pid, True)
    panel = make_panel(app, tk_window)
    reads = []

    def trace(owner, name):
        original = getattr(owner, name)

        def wrapped(*args, **kwargs):
            reads.append((name, threading.get_ident()))
            return original(*args, **kwargs)

        monkeypatch.setattr(owner, name, wrapped)

    trace(overview, "existing_folder")
    trace(project_workflow, "assess")
    panel.refresh()
    wait_for(panel, tk_window)
    assert reads and all(tid != threading.get_ident() for _, tid in reads)
    reads.clear()
    panel.paths_open = True
    panel.select(first)
    panel.select(second)
    assert "Import from card" in details_texts(panel)
    wait_for(panel, tk_window)
    assert panel._details_for == second
    assert {name for name, _ in reads} == {"existing_folder", "assess"}
    assert all(tid != threading.get_ident() for _, tid in reads)
