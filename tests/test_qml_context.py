"""The selected project comes along to the Sandbox and Business, with the arrows on the strip, a key or the mouse alike."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from test_qml_hub import clean, env, key, make  # noqa: F401 (fixtures)
from test_qml_hub_more import click, named
from test_qml_windows import business  # noqa: F401 (fixture)


@pytest.fixture
def two(env):
    """A project in Web, and one in every category between Web and the Sandbox that has one selected of its own."""
    make(env, "VISUAL", name="Passed")
    make(env, "AUDIO", name="Passed too")
    web = make(env, "WEB", name="Mine", client="Bakery")
    env.window.enter("categories")
    assert env.hub.session.project["id"] == web["id"]
    return web


def walk(env, to):
    """With the arrows, one place at a time."""
    keys = env.hub._keys
    by = keys.index(to) - keys.index(env.hub.primary)
    for _ in range(abs(by)):
        key(env, Qt.Key_Down if by > 0 else Qt.Key_Up)
    assert env.hub.primary == to


def current(env):
    return env.hub.session.project["name"]


def test_the_arrows_pass_categories_without_changing_the_project(env, two):
    walk(env, "VISUAL")
    assert env.tracker.selected_project["project_name"] == "Passed" and current(env) == "Mine"      # it shows, that is all
    assert env.hub.passingWith == "Mine" and "Still with Mine" in env.window.property("keysHere")
    walk(env, "SANDBOX")
    assert env.hub.sandbox.place == "WEB" and current(env) == "Mine" and env.hub.backLabel == "Mine"
    walk(env, "OVERVIEW")
    walk(env, "SANDBOX")
    assert env.hub.sandbox.place == "WEB"
    walk(env, "VISUAL")
    walk(env, "BUSINESS")
    assert current(env) == "Mine" and env.tracker.selected_project["project_name"] == "Mine"
    assert env.warnings == []


@pytest.mark.parametrize("go_in", ["D", "right", "pick", "click", "letter", "do"])
def test_going_into_a_category_does_change_it(env, two, go_in):
    walk(env, "AUDIO")
    assert current(env) == "Mine"
    {"D": lambda: key(env, Qt.Key_D), "right": lambda: key(env, Qt.Key_Right),
     "pick": lambda: env.tracker.choose(env.tracker.selected, ""), "click": lambda: click(env, named(env, "place_AUDIO")),
     "letter": lambda: key(env, Qt.Key_A, Qt.ShiftModifier), "do": lambda: env.tracker.do("open")}[go_in]()
    assert current(env) == "Passed too" and env.hub.passingWith == ""
    if go_in == "click" and env.hub.placeList.folded:
        env.hub.placeList.fold(False)
    env.window.enter("categories")
    walk(env, "SANDBOX")
    assert env.hub.sandbox.place == "AUDIO"


def test_walking_back_to_where_you_were(env, two):
    walk(env, "AUDIO")
    walk(env, "WEB")
    assert env.hub.passingWith == "" and env.tracker.selected == two["id"] and current(env) == "Mine"


def test_the_mouse_and_the_keys_take_it_along_the_same_way(env, two):
    for go in (lambda: click(env, named(env, "place_SANDBOX")), lambda: key(env, Qt.Key_S, Qt.ShiftModifier)):
        env.hub.showProject(two["id"])
        go()
        assert env.hub.view == "sandbox" and env.hub.sandbox.place == "WEB"
        key(env, Qt.Key_Backspace)
        assert env.hub.view == "projects" and env.hub.primary == "WEB" and env.tracker.selected == two["id"]
        assert env.hub.backLabel == ""


def test_a_key_opens_compose_for_the_project(env, business, two):
    walk(env, "PHYSICAL")
    key(env, Qt.Key_C, Qt.ShiftModifier)
    QTest.qWait(80)
    manager = env.hub.business.invoice_manager
    compose = manager.sections["compose"]
    assert env.hub.view == "business" and manager._active == "compose"
    assert compose.is_for(two["id"]) and compose._customer()["name"] == "Bakery" and compose._line_items[0].description == "Mine"
    env.hub.goBack()
    assert env.tracker.selected == two["id"] and env.hub.primary == "WEB"


def test_the_sandbox_names_the_project_and_a_click_goes_back(env, two):
    key(env, Qt.Key_S, Qt.ShiftModifier)
    QTest.qWait(40)
    back = named(env, "sandboxBack")
    assert back.property("text").endswith("Mine")
    click(env, back)
    assert env.hub.primary == "WEB" and env.tracker.selected == two["id"]
    assert env.warnings == []


def test_from_the_overview(env, two):
    env.hub.select("OVERVIEW", False)
    env.hub.overview.select(two["id"])
    key(env, Qt.Key_S, Qt.ShiftModifier)
    assert env.hub.sandbox.place == "WEB"
    key(env, Qt.Key_Backspace)
    assert env.hub.view == "overview" and env.hub.overview.selected == two["id"]
