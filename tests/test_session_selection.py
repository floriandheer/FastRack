"""There is always a selection: Shift+click can add and remove squares, but
never the last one, so the sidebar never ends up with nothing selected."""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

from ui_session_state import SessionState  # noqa: E402


def make(categories):
    return SessionState(initial_categories=categories, initial_scopes=["personal"])


def test_shift_click_on_the_only_selected_square_keeps_it():
    s = make(["AUDIO"])
    s.toggle_category("AUDIO", additive=True)
    assert s.categories == ["AUDIO"]


def test_shift_click_still_adds_and_removes_when_more_are_selected():
    s = make(["AUDIO"])
    s.toggle_category("VISUAL", additive=True)
    assert s.categories == ["AUDIO", "VISUAL"]
    s.toggle_category("AUDIO", additive=True)
    assert s.categories == ["VISUAL"]
    s.toggle_category("VISUAL", additive=True)
    assert s.categories == ["VISUAL"]


def test_a_plain_click_replaces_the_selection():
    s = make(["AUDIO", "VISUAL"])
    s.toggle_category("WEB")
    assert s.categories == ["WEB"]


def test_there_is_no_way_to_clear_the_selection():
    assert not hasattr(SessionState, "clear_categories")
