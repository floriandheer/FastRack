"""Categories and Operations are one keyboard context: the arrows move
through every square (Sandbox, the six categories, Business, Data Manager)
as one grid, and W/S only steps between that grid, Tools and the tracker."""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))

from ui_keyboard_navigator import KeyboardNavigatorMixin  # noqa: E402


class FakeRoot:
    def focus_get(self):
        return None

    def focus_set(self):
        pass


class Nav(KeyboardNavigatorMixin):
    CATEGORY_ORDER = ["SANDBOX", "VISUAL", "REALTIME", "AUDIO", "PHYSICAL", "PHOTO", "WEB"]
    OPERATIONS_ORDER = ["BUSINESS", "DATA"]
    LEFT_PANEL_ORDER = ["categories", "tools"]

    def __init__(self, selected=("SANDBOX",)):
        self.root = FakeRoot()
        self.focused_panel = "categories"
        self.last_left_panel = "categories"
        self.category_focus_index = 0
        self.tools_focus_index = 0
        self.tool_buttons = []
        self.selected_categories = list(selected)
        self._sync_focus_to_selection()

    def _select_category(self, key):
        self.selected_categories = [key]

    def _update_panel_focus(self):
        pass

    def _focus_tracker_widget(self):
        pass

    def at(self):
        return self.selected_categories[-1]


def press(nav, *keys):
    actions = {"up": nav._nav_item_up, "down": nav._nav_item_down,
               "left": nav._nav_item_left, "right": nav._nav_item_right,
               "w": nav._nav_panel_up, "s": nav._nav_panel_down}
    for k in keys:
        actions[k]()


def test_rows_put_operations_on_a_row_of_their_own():
    nav = Nav()
    names = [[nav.NAV_ORDER[i] for i in row] for row in nav._category_grid_rows()]
    assert names == [["SANDBOX"], ["VISUAL", "REALTIME"], ["AUDIO", "PHYSICAL"],
                     ["PHOTO", "WEB"], ["BUSINESS", "DATA"]]


def test_down_from_the_last_category_row_reaches_the_operations():
    nav = Nav(("PHOTO",))
    press(nav, "down")
    assert nav.at() == "BUSINESS" and nav.focused_panel == "categories"
    nav = Nav(("WEB",))
    press(nav, "down")
    assert nav.at() == "DATA"


def test_up_from_an_operation_returns_to_the_categories():
    nav = Nav(("DATA",))
    press(nav, "up")
    assert nav.at() == "WEB"
    press(nav, "up", "up", "up")
    assert nav.at() == "SANDBOX"


def test_left_and_right_run_through_every_square():
    nav = Nav(("VISUAL",))
    seen = [nav.at()]
    for _ in range(9):
        press(nav, "right")
        seen.append(nav.at())
    assert seen[:8] == nav.NAV_ORDER[1:] and seen[8:] == ["DATA", "DATA"]   # stops at the end
    press(nav, "left")
    assert nav.at() == "BUSINESS"
    press(nav, "left")
    assert nav.at() == "WEB"
    press(nav, "left", "left", "left", "left", "left", "left")   # ... PHYSICAL, AUDIO, REALTIME, VISUAL
    assert nav.at() == "SANDBOX"


def test_left_and_right_on_sandbox_go_down_left_and_down_right():
    nav = Nav(("SANDBOX",))
    press(nav, "left")
    assert nav.at() == "VISUAL"
    nav = Nav(("SANDBOX",))
    press(nav, "right")
    assert nav.at() == "REALTIME"


def test_down_from_sandbox_returns_to_the_square_it_came_from():
    nav = Nav(("REALTIME",))
    press(nav, "up")
    assert nav.at() == "SANDBOX"
    press(nav, "down")
    assert nav.at() == "REALTIME"
    nav = Nav(("VISUAL",))
    press(nav, "up", "down")
    assert nav.at() == "VISUAL"
    # From further down too: up the right column, then straight back
    nav = Nav(("PHYSICAL",))
    press(nav, "up", "up")
    assert nav.at() == "SANDBOX"
    press(nav, "down")
    assert nav.at() == "REALTIME"


def test_down_from_sandbox_without_a_way_up_takes_the_first_square():
    nav = Nav(("SANDBOX",))
    press(nav, "down")
    assert nav.at() == "VISUAL"
    # Up from REALTIME, then a sideways step: the way back is forgotten
    nav = Nav(("REALTIME",))
    press(nav, "up", "left")
    assert nav.at() == "VISUAL"
    press(nav, "up", "down")
    assert nav.at() == "VISUAL"


def test_s_goes_straight_from_the_grid_to_tools_and_w_back():
    nav = Nav(("DATA",))
    press(nav, "s")
    assert nav.focused_panel == "tools"
    press(nav, "w")
    assert nav.focused_panel == "categories"
    press(nav, "w")                       # wraps to the bottom
    assert nav.focused_panel == "tools"


def test_from_the_tracker_s_without_a_selection_lands_in_the_grid():
    nav = Nav(())
    nav.focused_panel = "tracker"
    press(nav, "s")
    assert nav.focused_panel == "categories"


def test_the_arrows_start_from_the_restored_or_clicked_selection():
    nav = Nav(("BUSINESS",))
    press(nav, "right")
    assert nav.at() == "DATA"
    nav.selected_categories = ["AUDIO"]   # a mouse click
    nav._sync_focus_to_selection()
    press(nav, "right")
    assert nav.at() == "PHYSICAL"


def test_shift_letter_on_an_operation_stays_in_the_one_grid():
    nav = Nav(("VISUAL",))
    import ui_keyboard_navigator as kn
    kn.PIPELINE_CATEGORIES.setdefault("DATA", {})
    nav._quick_select_category("DATA")
    assert nav.focused_panel == "categories" and nav.at() == "DATA"
    press(nav, "left")
    assert nav.at() == "BUSINESS"


class FakeDataMap:
    def __init__(self):
        self.moves = []

    def move_selection(self, step):
        self.moves.append(step)


class FakeTracker:
    def __init__(self):
        self.calls = []
        self.view_mode = type("V", (), {"get": staticmethod(lambda: "grid")})()

    def __getattr__(self, name):
        if name.startswith("_on_"):
            return lambda _e: self.calls.append(name)
        raise AttributeError(name)


def test_arrows_on_the_data_page_move_through_the_map_not_the_hidden_tracker():
    nav = Nav(("DATA",))
    nav.data_apps, nav.project_tracker = FakeDataMap(), FakeTracker()
    nav.right_panel_showing = lambda name: name == "data"
    nav.focused_panel = "tracker"
    press(nav, "down", "down", "up", "left", "right")
    nav._on_enter_key()
    assert nav.data_apps.moves == [1, 1, -1]
    assert nav.project_tracker.calls == []
