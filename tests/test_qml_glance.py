"""The list beside the strip: what the keyboard is at shows at once, and nothing runs or opens a window because of it. And the titles
of the pages, with the buttons beside them, which stay in the same place."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from test_qml_hub import clean, env, key, make, until  # noqa: F401 (fixtures)
from test_qml_hub_more import click, named
from test_qml_jobs import Program
from test_qml_windows import business  # noqa: F401 (fixture)


@pytest.fixture(autouse=True)
def tidy(env):
    yield
    env.window.enter("categories")
    env.hub.frames.leave()
    for frame in list(env.hub.frames.open_ones):
        env.hub.frames.close(frame)
    QTest.qWait(20)
    assert env.warnings == []


def into_list(env, category):
    env.hub.select(category, False)
    env.window.enter("categories")
    key(env, Qt.Key_Right)
    assert env.window.property("panel") == "tools"


def shown(env):
    QTest.qWait(90)
    frame = env.hub.frames.current
    return frame.ref[2] if frame else None


def settled(env):
    """The page that shows has looked."""
    until(lambda: env.hub.frames.current is None or not env.hub.frames.current.busy)


def down(env, k=Qt.Key_Down):
    key(env, k)
    QTest.qWait(90)


def test_the_tools_of_a_category_show_while_you_walk(env):
    into_list(env, "AUDIO")
    names = [t["key"] for t in env.hub.tools]
    before = env.hub.config_manager.config.get("recent_tools")
    for name in names:
        assert shown(env) == name and env.window.property("panel") == "tools"
        settled(env)
        down(env)
    for name in reversed(names[:-1]):
        down(env, Qt.Key_Up)
        assert shown(env) == name
    assert Program.started == [] and env.ran == [] and env.hub.config_manager.config.get("recent_tools") == before
    settled(env)
    key(env, Qt.Key_Left)
    assert env.hub.frames.current is None and env.window.property("panel") == "categories" and env.hub.view == "projects"


def test_an_arrow_held_down_opens_only_where_it_stops(env, monkeypatch):
    into_list(env, "AUDIO")
    settled(env)
    opened = []
    real = env.hub.frames.glance
    monkeypatch.setattr(env.hub.frames, "glance", lambda ref: opened.append(ref[2]) or real(ref))
    for _ in range(3):
        QTest.keyClick(env.window, Qt.Key_Down)
    assert opened == []
    QTest.qWait(90)
    assert opened == [env.hub.tools[3]["key"]] == [shown(env)]
    # A key right after it is about the row you see, not the one before.
    QTest.keyClick(env.window, Qt.Key_Up)
    QTest.keyClick(env.window, Qt.Key_R)
    assert env.hub.frames.current.ref[2] == env.hub.tools[2]["key"] and Program.started == []
    settled(env)


def test_going_into_it_keeps_it(env):
    into_list(env, "AUDIO")
    for go in (Qt.Key_D, Qt.Key_Return):
        at = next(i for i, t in enumerate(env.hub.tools) if not t["direct"])
        env.window.setProperty("tool", at)
        env.window.look()
        settled(env)
        key(env, go)
        assert env.window.property("panel") == "content" and shown(env) == env.hub.tools[at]["key"] and not env.hub.frames.glanced
        key(env, Qt.Key_A)
        assert env.window.property("panel") == "tools" and env.window.property("tool") == at
        key(env, Qt.Key_Left)
        assert shown(env) is None and env.window.property("panel") == "categories"
        key(env, Qt.Key_Right)


def test_enter_runs_a_tool_that_runs_with_one_click(env):
    into_list(env, "AUDIO")
    at = next(i for i, t in enumerate(env.hub.tools) if t["direct"])
    env.window.setProperty("tool", at)
    env.window.look()
    settled(env)
    key(env, Qt.Key_Return)
    assert len(Program.started) == 1 and env.window.property("panel") == "tools"
    assert env.hub.frames.current.running_          # its page shows how it goes


def test_a_click_in_a_tool_that_shows_goes_into_it(env):
    into_list(env, "AUDIO")
    settled(env)
    named(env, "toolList").forceActiveFocus()
    QTest.qWait(40)
    assert env.window.property("panel") == "content" and not env.hub.frames.glanced and shown(env)


def test_business_follows_the_arrows(env, business):
    into_list(env, "BUSINESS")
    manager = env.hub.business.invoice_manager
    key(env, Qt.Key_Home)
    rows = [r["key"] for r in env.hub.placeList.rows]
    env.window.setProperty("tool", 0)
    env.window.look()
    for at, name in enumerate(rows):
        assert env.window.property("tool") == at and env.window.property("panel") == "tools"
        if name in manager.sections and name != "contacts":
            assert manager._active == name and not env.window.property("glancing")
        else:
            assert env.window.property("glancing") and named(env, "glanceTitle").property("text") == env.hub.placeList.rows[at]["name"]
        down(env)
    assert env.ran == [] and env.opened == [] and rows[-1].startswith("group-")
    count = len(rows)
    key(env, Qt.Key_Return)                         # the group folds open
    assert len(env.hub.placeList.rows) > count and env.window.property("glancing")
    key(env, Qt.Key_Return)
    assert len(env.hub.placeList.rows) == count
    env.window.setProperty("tool", rows.index("contacts"))
    env.window.look()
    key(env, Qt.Key_Return)
    assert len(env.ran) == 1 and env.window.property("panel") == "tools"


@pytest.mark.parametrize("back", [Qt.Key_Left, Qt.Key_W, Qt.Key_Escape])
def test_back_to_the_strip_is_back_to_the_dashboard(env, business, back):
    manager = env.hub.business.invoice_manager
    into_list(env, "BUSINESS")
    for go_in in (False, True):
        env.window.setProperty("tool", 1)
        env.window.look()
        if go_in:
            key(env, Qt.Key_Return)
            key(env, Qt.Key_A)
        assert manager._active == "outgoing" and env.window.property("panel") == "tools"
        key(env, back)
        assert manager._active == "dashboard" and env.window.property("panel") == "categories"
        rows = named(env, "place-compose"), named(env, "place-outgoing")
        assert not any(r.property("on") or r.property("here") for r in rows), "nothing is chosen in the list"
        key(env, Qt.Key_Right)
        assert env.window.property("tool") == 1 and rows[1].property("on") and rows[1].property("here"), "where you were"
    QTest.keyClick(env.window, Qt.Key_Down)         # and right after an arrow
    QTest.keyClick(env.window, back)
    QTest.qWait(90)
    assert manager._active == "dashboard"
    into_list(env, "DATA")
    down(env)
    down(env)
    settled(env)
    key(env, Qt.Key_Return)
    key(env, Qt.Key_A)
    key(env, back)
    assert shown(env) is None and env.hub.placeList.active == "home"
    QTest.qWait(400)


def test_folding_the_list_keeps_what_shows(env, business):
    into_list(env, "BUSINESS")
    env.window.setProperty("tool", 1)
    env.window.look()
    key(env, Qt.Key_Q)
    assert env.hub.business.active == "outgoing" and env.window.property("panel") == "content"
    env.hub.placeList.fold(False)


def test_data_shows_its_tools_and_its_dashboard_again(env):
    env.window.setProperty("tool", 3)               # of another place
    into_list(env, "DATA")
    assert env.window.property("tool") == 0
    assert shown(env) is None and env.hub.placeList.rows[0]["key"] == env.hub.placeList.active == "collections"
    down(env)
    assert shown(env) is None and env.hub.placeList.active == "software"
    down(env)
    assert shown(env) is None and env.hub.placeList.active == "hardware"
    down(env)
    assert shown(env) == env.hub.placeList.rows[3]["key"] == env.hub.placeList.active
    settled(env)
    down(env, Qt.Key_Up)
    assert shown(env) is None and env.hub.placeList.active == "hardware"
    key(env, Qt.Key_Left)
    assert env.hub.placeList.active == "home"
    QTest.qWait(400)                                # Data's rows are made in the background


def test_a_tool_in_its_own_window_stays_there(env):
    into_list(env, "AUDIO")
    settled(env)
    first = env.hub.frames.current
    first.popOut()
    QTest.qWait(80)
    env.window.enter("tools")
    down(env)
    settled(env)
    down(env, Qt.Key_Up)
    assert first.popped_ and env.hub.frames.current is None and env.window.property("glancing")
    env.hub.frames.close(first)


@pytest.mark.parametrize("width", [1100, 1500, 2300])
def test_titles_and_their_buttons_are_in_one_place(env, business, width):
    env.window.resize(width, 900)
    seen = {}
    for category, title in (("WEB", "projectsTitle"), ("PHOTO", "projectsTitle"), ("SANDBOX", "sandboxTitle"), ("BUSINESS", "businessTitle"), ("DATA", "glanceTitle")):
        env.hub.select(category, False)
        QTest.qWait(400 if category == "DATA" else 80)

        def at(name):
            item = next(i for i in _visible(env) if i.objectName() == name)
            spot = item.mapToItem(env.window.contentItem(), QPointF(0, item.height() / 2))
            return round(spot.x()), round(spot.y())
        seen[category] = at(title), at("folderButton"), at("notesButton")
        if category == "DATA":
            env.hub.show_device("")
            QTest.qWait(200)
            seen["HARDWARE"] = at("hardwareTitle"), at("folderButton"), at("notesButton")
    env.window.resize(1500, 900)
    assert len({s[0] for s in seen.values()}) == 1, seen
    assert len({s[1] for s in seen.values()}) == 1, seen
    assert len({s[2] for s in seen.values()}) == 1, seen


def _visible(env):
    from test_qml_hub_more import items
    return items(env.window.contentItem(), lambda i: i.isVisible())
