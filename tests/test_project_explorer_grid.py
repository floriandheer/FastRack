"""The Project Finder's grid-size slider must not freeze the app.

The slider's command rebuilt the whole grid from inside the Scale's own redraw; the rebuild ends in
update_idletasks(), which redraws the Scale, which runs the command again - endlessly on macOS (Tk 9). The grid is
now rebuilt from the event loop, once per burst of slider movement, and a rebuild can never start inside another.
All files live in tmp_path; the real config, project database and tracker settings are never touched.
"""

import json
import sys
import time
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))

import fastrack_project_explorer as fpe  # noqa: E402
import project_commands  # noqa: E402
import shared_project_db  # noqa: E402

PROJECTS = 12


@pytest.fixture
def app(tk_window, tmp_path, monkeypatch):
    active, archive = tmp_path / "_work" / "Active", tmp_path / "_work" / "Archive"
    for n in range(PROJECTS):
        (active / "Photo" / "_Personal" / f"2025-10-{n + 1:02d}_Zele_Shoot{n}").mkdir(parents=True)
    archive.mkdir(parents=True)
    settings = SimpleNamespace(
        get_active_base=lambda: str(active), get_archive_base=lambda: str(archive),
        get_work_drive=lambda: str(active), convert_to_work_drive_path=lambda p: p,
        get_work_path=lambda category: str(active / category), get_archive_path=lambda c: str(archive / c),
    )
    monkeypatch.setattr(project_commands, "get_rack_settings", lambda: settings)
    monkeypatch.setattr(shared_project_db, "get_rack_settings", lambda: settings)
    monkeypatch.setattr(project_commands, "get_appdata_path", lambda: tmp_path)
    real_db = shared_project_db.ProjectDatabase
    monkeypatch.setattr(fpe, "ProjectDatabase", lambda *a, **k: real_db(db_path=str(tmp_path / "db.json")))

    tracker = fpe.ProjectTrackerApp(tk_window, embedded=True)
    tracker.refresh_and_import(silent=True)
    deadline = time.time() + 10
    while getattr(tracker, "_sync_running", False) and time.time() < deadline:
        tk_window.update()          # the sync scans on a worker thread
        time.sleep(0.01)
    tracker.view_mode.set("grid")
    tracker._switch_view()
    tk_window.update()
    tracker.tmp_path = tmp_path
    return tracker


def settle(window, seconds=0.5):
    end = time.time() + seconds
    while time.time() < end:
        window.update()
        time.sleep(0.01)


def count_rebuilds(app, monkeypatch):
    """Wrap the rebuild; returns a dict with how often it ran and how deeply it nested."""
    seen = {"runs": 0, "depth": 0, "max_depth": 0}
    original = fpe.ProjectTrackerApp._populate_grid_now

    def wrapped(self):
        seen["runs"] += 1
        seen["depth"] += 1
        seen["max_depth"] = max(seen["max_depth"], seen["depth"])
        try:
            return original(self)
        finally:
            seen["depth"] -= 1
    monkeypatch.setattr(fpe.ProjectTrackerApp, "_populate_grid_now", wrapped)
    return seen


def test_the_slider_command_only_schedules_the_rebuild(app, tk_window, monkeypatch):
    seen = count_rebuilds(app, monkeypatch)
    app.grid_scale_value.set(180)

    app._on_grid_scale_changed(180)

    assert seen["runs"] == 0                    # nothing is rebuilt inside the Scale's callback
    settle(tk_window)
    assert seen["runs"] == 1
    assert app._get_scaled_card_size() == 216 and len(app.grid_cards) == PROJECTS
    assert json.loads((app.tmp_path / "tracker_settings.json").read_text(encoding="utf-8"))["grid_scale"] == 180


def test_a_burst_of_slider_steps_is_one_rebuild_with_the_last_value(app, tk_window, monkeypatch):
    seen = count_rebuilds(app, monkeypatch)
    for value in range(100, 226, 5):
        app.grid_scale_value.set(value)
        app._on_grid_scale_changed(value)
        tk_window.update()

    settle(tk_window)

    assert seen["runs"] == 1 and seen["max_depth"] == 1
    assert app._get_scaled_card_size() == 270
    assert json.loads((app.tmp_path / "tracker_settings.json").read_text(encoding="utf-8"))["grid_scale"] == 225


def test_dragging_the_real_slider_does_not_recurse(app, tk_window, monkeypatch):
    tk_window.deiconify()
    tk_window.update()
    seen = count_rebuilds(app, monkeypatch)
    try:
        for value in range(100, 226, 25):
            app.grid_scale_slider.set(value)
            settle(tk_window, 0.15)
        settle(tk_window)
    finally:
        tk_window.withdraw()

    assert seen["max_depth"] == 1 and seen["runs"] <= 8
    assert app._get_scaled_card_size() == int(120 * app.grid_scale_value.get() / 100)
    assert len(app.grid_cards) == PROJECTS


def test_a_rebuild_asked_for_during_a_rebuild_runs_afterwards_not_inside(app, tk_window, monkeypatch):
    runs = {"count": 0, "depth": 0, "max_depth": 0}
    original = fpe.ProjectTrackerApp._populate_grid_now

    def reentrant(self):
        runs["count"] += 1
        runs["depth"] += 1
        runs["max_depth"] = max(runs["max_depth"], runs["depth"])
        try:
            if runs["count"] == 1:
                self._populate_grid()           # e.g. a <Configure> processed by update_idletasks()
            return original(self)
        finally:
            runs["depth"] -= 1
    monkeypatch.setattr(fpe.ProjectTrackerApp, "_populate_grid_now", reentrant)

    app._populate_grid()
    settle(tk_window)

    assert runs["count"] == 2 and runs["max_depth"] == 1       # one extra pass, never nested
    assert len(app.grid_cards) == PROJECTS


def _has_touchpad_scroll(window):
    """Only binding a handler tells: Tk 8.6 happily answers a query for an event type it does not know."""
    probe = tk.Frame(window)
    try:
        probe.bind("<TouchpadScroll>", lambda event: None)
        return True
    except tk.TclError:
        return False
    finally:
        probe.destroy()


def test_a_trackpad_swipe_scrolls_the_grid(app, tk_window):
    """Tk 9 sends a two-finger swipe as <TouchpadScroll>, not <MouseWheel>; the grid used to ignore it."""
    if not _has_touchpad_scroll(tk_window):
        pytest.skip("this Tk predates TIP 684 and has no <TouchpadScroll>")
    tk_window.geometry("700x300")
    tk_window.deiconify()
    try:
        settle(tk_window, 0.3)
        bbox = app.grid_canvas.bbox("all")
        assert bbox[3] - bbox[1] > app.grid_canvas.winfo_height()      # more cards than fit
        app.grid_canvas.yview_moveto(0)                 # the selected card, as high as this window on a Mac, was put in view
        assert app.grid_canvas.yview()[0] == 0.0

        app.grid_canvas.event_generate("<TouchpadScroll>", delta=(-5) & 0xFFFF)      # swipe up: view moves down
        scrolled = app.grid_canvas.yview()[0]
        assert scrolled > 0.0

        app.grid_canvas.event_generate("<TouchpadScroll>", delta=5)                  # swipe down: view moves up
        assert app.grid_canvas.yview()[0] < scrolled
    finally:
        tk_window.withdraw()


def test_the_trackpad_still_scrolls_the_grid_after_the_left_column_was_used(app, tk_window):
    """Embedded in the hub, the grid shares one Tk interpreter with the left column's ScrollableFrame; the pointer
    entering and leaving that column (e.g. to click a category) must not switch the grid's scrolling off."""
    from shared_scrollable_frame import ScrollableFrame
    if not _has_touchpad_scroll(tk_window):
        pytest.skip("this Tk predates TIP 684 and has no <TouchpadScroll>")
    tk_window.geometry("700x300+300+200")               # away from the screen's (0, 0) corner
    tk_window.deiconify()
    try:
        left = ScrollableFrame(tk_window)
        left.place(x=0, y=0, width=40, height=40)       # packing would leave it unmapped: the grid fills the window
        settle(tk_window, 0.3)
        assert left.winfo_ismapped()
        left.event_generate("<Enter>")          # pointer goes to the category list ...
        left.event_generate("<Leave>")          # ... and back out to the project grid

        app.grid_canvas.event_generate("<TouchpadScroll>", delta=(-5) & 0xFFFF)
        assert app.grid_canvas.yview()[0] > 0.0

        app.grid_canvas.yview_moveto(0)
        app.grid_canvas.event_generate("<MouseWheel>", delta=-120)
        assert app.grid_canvas.yview()[0] > 0.0

        app.grid_canvas.yview_moveto(0)                 # a swipe over the left column leaves the grid alone
        left.canvas.event_generate("<TouchpadScroll>", delta=(-5) & 0xFFFF)
        left.canvas.event_generate("<MouseWheel>", delta=-120)
        assert app.grid_canvas.yview()[0] == 0.0
    finally:
        tk_window.withdraw()


def test_cards_after_an_empty_grid_are_not_covered(app, tk_window):
    """Showing "No projects found" once left a frame embedded at the top of
    the canvas. Tk draws embedded windows above canvas items, and the frame
    kept its height after the label went, hiding each first-row card's colour
    bar and name. The grid now draws only canvas items."""
    tk_window.geometry("1100x600+200+150")
    tk_window.deiconify()
    try:
        canvas = app.grid_canvas
        projects = app.tree_item_to_project
        app.tree_item_to_project = {}
        app._populate_grid_now()
        settle(tk_window, 0.1)
        assert canvas.find_withtag("grid_empty")

        app.tree_item_to_project = projects
        app._populate_grid_now()
        settle(tk_window, 0.1)
        assert not canvas.find_withtag("grid_empty")
        assert all(canvas.type(item) != "window" for item in canvas.find_all())

        card = app.grid_cards[0]
        band = canvas.find_overlapping(card.x + 1, card.y + 1, card.x + card.size - 1, card.y + 30)
        names = [canvas.itemcget(item, "text") for item in band if canvas.type(item) == "text"]
        assert app.grid_projects[0]["project_name"] in names
    finally:
        tk_window.withdraw()


def test_refresh_reuses_items_and_detects_in_place_changes(app):
    app.refresh_project_list()
    items = list(app.tree_item_to_project)
    cards = [c.bg_item for c in app.grid_cards]
    commands = len(app.grid_canvas._tclCommands)
    app.refresh_project_list()
    assert items == list(app.tree_item_to_project)
    assert cards == [c.bg_item for c in app.grid_cards]
    app.grid_projects[0]["project_name"] = "New title"
    app.refresh_project_list()
    assert app.project_tree.item(items[0], "values")[2] == "New title"
    assert app.grid_cards[0].bg_item != cards[0]
    assert [c.bg_item for c in app.grid_cards[1:]] == cards[1:]
    assert len(app.grid_canvas._tclCommands) == commands


def test_reused_card_click_uses_current_row(app, tk_window, monkeypatch):
    tk_window.geometry("1100x600+200+150")
    tk_window.deiconify()
    try:
        settle(tk_window, 0.1)
        item = next(iter(app.tree_item_to_project))
        replacement = dict(app.tree_item_to_project[item], id="replacement")
        app.tree_item_to_project[item] = replacement
        app._populate_grid_now()
        seen = []
        monkeypatch.setattr(app, "_display_project_details", seen.append)
        canvas = app.grid_canvas
        canvas.yview_moveto(0)
        card = app.grid_cards[0]
        for event in ("<Motion>", "<Button-1>", "<ButtonRelease-1>"):
            canvas.event_generate(event, x=card.x + 5, y=card.y + 5)
        assert seen and seen[-1] is replacement
    finally:
        tk_window.withdraw()


def test_web_probe_never_paints_an_old_result_on_a_new_row(app, tk_window, monkeypatch):
    import threading
    started, release = threading.Event(), threading.Event()

    def probe(path):
        assert threading.current_thread() is not threading.main_thread()
        if path == "old":
            started.set()
            release.wait(3)
            return True
        return False

    monkeypatch.setattr(project_commands, "is_wordpress_project", probe)
    row = dict(app.grid_projects[0], project_type="Web", path="old")
    app.tree_item_to_project = {"one": row}
    app._populate_grid_now()
    try:
        assert started.wait(1)
        row["path"] = "new"
        app._populate_grid_now()
    finally:
        release.set()
    deadline = time.monotonic() + 2
    while app._web_running and time.monotonic() < deadline:
        settle(tk_window, 0.03)
    assert not app._web_running
    assert ("old", "old") not in app._web_variants
    assert app.grid_canvas.itemcget("variant0", "text") == "Static"


def test_reflow_moves_existing_cards_and_scroll_targets(app, monkeypatch):
    width = app._get_scaled_card_size() + 16
    monkeypatch.setattr(app.grid_canvas, "winfo_width", lambda: width)
    app._populate_grid_now()
    card = app.grid_cards[1]
    monkeypatch.setattr(app.grid_canvas, "winfo_width", lambda: width * 2)
    app._populate_grid_now()
    assert app.grid_cards[1] is card
    assert (card.x, card.y) == (8 + width, 8)
    assert app.grid_canvas.coords(card.bg_item)[:2] == [card.x, card.y]


def test_large_grid_scroll_selection_and_return(app, tk_window, monkeypatch):
    from shared_selection_style import ITEM_BG_SELECTED

    tk_window.geometry("1280x800+20+20")
    tk_window.deiconify()
    try:
        tk_window.update()
        seed = app.grid_projects[0]
        rows = {str(i): dict(seed, id=str(i), project_name=f"Shoot{i}") for i in range(1000)}
        app.tree_item_to_project = rows
        app.grid_selected_index = 0
        app._pending_selection_id = "0"
        app._populate_grid()
        tk_window.update_idletasks()
        canvas = app.grid_canvas
        commands = len(canvas._tclCommands)
        assert app.grid_cards[0] and app.grid_cards[-1] is None
        assert len(app._card_keys) < 100

        # A scrollbar jump must populate the end immediately, even when no
        # intermediate row has ever been drawn.
        canvas.yview_moveto(1)
        tk_window.update_idletasks()
        assert app.grid_cards[0] is None
        last = app.grid_cards[-1]
        assert last and last.y + last.size <= canvas.canvasy(canvas.winfo_height())
        seen = []
        monkeypatch.setattr(app, "_display_project_details", seen.append)
        for event in ("<Motion>", "<Button-1>", "<ButtonRelease-1>"):
            canvas.event_generate(event, x=last.x + 5, y=int(last.y - canvas.canvasy(0)) + 5, state=1)
        assert seen[-1] is rows["999"]
        assert app.grid_selected_indices == set(range(1000))
        canvas.yview_moveto(0)
        tk_window.update_idletasks()
        assert canvas.itemcget(app.grid_cards[0].bg_item, "fill") == ITEM_BG_SELECTED

        # Keyboard navigation can start with the cursor entirely offscreen.
        app._on_grid_left(None)
        tk_window.update_idletasks()
        assert seen[-1] is rows["998"]
        assert app.grid_selected_indices == {998}
        assert canvas.itemcget(app.grid_cards[998].bg_item, "fill") == ITEM_BG_SELECTED
        assert len(canvas._tclCommands) == commands
        assert len(app._card_keys) < 100

        app.tree_item_to_project = {"0": rows["0"]}
        app._populate_grid()
        tk_window.update_idletasks()
        assert not canvas.find_withtag("card998")
        assert app.grid_cards[0] and canvas.yview()[0] == 0
    finally:
        tk_window.withdraw()


def test_web_grid_checks_only_drawn_paths_and_restores_labels(app, tk_window, monkeypatch):
    checked = []
    monkeypatch.setattr(project_commands, "is_wordpress_project", lambda path: checked.append(path) or True)
    row = app.grid_projects[0]
    app.tree_item_to_project = {
        str(i): dict(row, id=str(i), project_type="Web", path=str(i)) for i in range(500)
    }
    app.grid_selected_index = 0
    app._populate_grid()
    settle(tk_window, 0.15)
    assert 0 < len(checked) < 500
    assert "499" not in checked
    canvas = app.grid_canvas
    canvas.yview_moveto(1)
    settle(tk_window, 0.15)
    assert canvas.itemcget("variant499", "text") == "WordPress"
    canvas.yview_moveto(0)
    settle(tk_window, 0.15)
    assert canvas.itemcget("variant0", "text") == "WordPress"
    assert checked.count("0") == 1


def test_path_selection_after_grid_refresh_survives_queued_list_events(app, tk_window):
    first, second = app.grid_projects[:2]
    app.select_project_by_id(first["id"])
    tk_window.update()
    app.refresh_project_list()
    app._select_project_by_path(second["path"])
    tk_window.update()
    assert app.selected_project["id"] == second["id"]
    assert app.grid_projects[app.grid_selected_index]["id"] == second["id"]
    item, = app.project_tree.selection()
    assert app.tree_item_to_project[item]["id"] == second["id"]
