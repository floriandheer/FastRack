"""The hub's right-hand panel must show its project/file view at the same place in every category.

Physical used to add a third header row (its Type pills) and the Sandbox browser had a header of its own (title, path,
filter bar, breadcrumb), so the cards jumped up and down when switching categories. Below the view sits one footer row
(count left, "+ New Project" right) of a fixed height, so the view's bottom edge does not move either.
All files live in tmp_path.
"""

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))

from test_project_explorer_grid import app, settle  # noqa: E402,F401  (fixture re-used)


class _FixedSettings:
    def __init__(self, view_mode):
        self.values = {"view_mode": view_mode, "list_scale": 100, "grid_scale": 100, "details_collapsed": False}

    def get(self, key):
        return self.values.get(key, 100)

    def set(self, key, value):
        self.values[key] = value


def view_edges(container, view):
    """(top, bottom) of the list/grid area, measured from the panel's top and bottom edges."""
    top = view.winfo_rooty() - container.winfo_rooty()
    bottom = (container.winfo_rooty() + container.winfo_height()) - (view.winfo_rooty() + view.winfo_height())
    return top, bottom


def view_top(container, view):
    return view_edges(container, view)[0]


def tracker_edges(app, window, categories):
    app.set_categories(categories)
    app.set_scopes({"personal", "client"})
    settle(window, 0.2)
    return view_edges(app.tracker_outer, app.view_container)


def tracker_top(app, window, categories):
    return tracker_edges(app, window, categories)[0]


@pytest.fixture
def shown(tk_window):
    tk_window.geometry("1100x600+200+150")
    tk_window.deiconify()
    yield tk_window
    tk_window.withdraw()


def test_physical_type_filter_does_not_add_a_header_row(app, shown):
    visual = tracker_top(app, shown, ["Visual"])
    physical = tracker_top(app, shown, ["Physical"])
    assert app.physical_subtype_frame.winfo_ismapped()           # the Type pills are shown ...
    assert physical == visual                                     # ... without pushing the projects down


@pytest.mark.parametrize("view_mode", ["list", "grid"])
def test_the_sandbox_view_starts_where_the_projects_do(app, shown, tmp_path, monkeypatch, view_mode):
    import ui_sandbox_browser as ui
    from sandbox_tag_store import SandboxTagStore

    monkeypatch.setattr(ui, "SandboxTagStore", lambda: SandboxTagStore(str(tmp_path / "tags.json")))
    monkeypatch.setattr(ui, "SandboxViewSettings", lambda: _FixedSettings(view_mode))
    docs = tmp_path / "sandbox"
    (docs / "Drawing").mkdir(parents=True)
    (docs / "notes.txt").write_text("x", encoding="utf-8")

    visual = tracker_top(app, shown, ["Visual"])
    app.tracker_outer.pack_forget()
    panel = ui.SandboxBrowserPanel(shown, str(docs))
    panel.pack(fill="both", expand=True)
    settle(shown, 0.2)

    assert view_top(panel, panel.view_container) == visual

    app.tracker_outer.pack(fill="both", expand=True)
    panel.pack_forget()
    visual_edges = tracker_edges(app, shown, ["Visual"])
    app.tracker_outer.pack_forget()
    panel.pack(fill="both", expand=True)
    settle(shown, 0.2)
    assert view_edges(panel, panel.view_container) == visual_edges
    assert panel.count_label.cget("text") == "2 items"


def right_edge(w):
    return w.winfo_rootx() + w.winfo_width()


def bottom_edge(w):
    return w.winfo_rooty() + w.winfo_height()


@pytest.mark.parametrize("view_mode", ["grid", "list"])
def test_the_green_plus_floats_clear_of_the_scrollbar(app, shown, view_mode):
    app.view_mode.set(view_mode)
    app._switch_view()
    tracker_edges(app, shown, ["Photo"])
    fab, bar = app.fab_button, (app._grid_scrollbar if view_mode == "grid" else app._list_scrollbar)
    assert fab.winfo_ismapped() and fab.winfo_manager() == "place" and fab.master is app.view_container
    assert right_edge(fab) + app.FAB_MARGIN == bar.winfo_rootx()            # a fixed gap left of the scrollbar
    assert bottom_edge(fab) + app.FAB_MARGIN == bottom_edge(app.view_container)


def test_the_grid_scrolls_the_last_row_clear_of_the_plus(app, shown):
    tracker_edges(app, shown, ["Photo"])
    cards_bottom = app.grid_canvas.bbox("card")[3]
    region_bottom = float(app.grid_canvas.cget("scrollregion").split()[3])
    assert region_bottom - cards_bottom >= app.FAB_SIZE


def test_no_plus_without_a_single_creative_category_and_the_list_stays_put(app, shown):
    one = tracker_edges(app, shown, ["Photo"])
    two = tracker_edges(app, shown, ["Photo", "Audio"])
    assert not app.fab_button.winfo_ismapped()
    assert one == two


def test_the_footer_says_how_many_projects_there_are(app, shown):
    tracker_edges(app, shown, ["Photo"])
    app._set_count(0, 12)
    assert app.count_label.cget("text") == "12 projects"
    app._set_count(3, 12)
    assert app.count_label.cget("text") == "3 of 12 selected"
    app._set_count(0, 1)
    assert app.count_label.cget("text") == "1 project"
