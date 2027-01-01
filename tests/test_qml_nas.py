"""The NAS in the hub: its address in Settings, its menu on the Data page, and Ctrl+K."""
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "modules")]

from PySide6.QtCore import QObject, Qt
from PySide6.QtTest import QTest

import shared_nas as nas
from test_qml_find import ask
from test_qml_hub import clean, env, until            # noqa: F401 (fixtures)
from test_qml_settings import at, saved               # noqa: F401 (fixture)


@pytest.fixture
def opened(env, monkeypatch):
    """What was opened, with a NAS that answers."""
    out = []
    monkeypatch.setattr(nas, "_answers", lambda host, port: host == "BoxOne")
    monkeypatch.setattr(nas, "open_folder", lambda target: out.append(target))
    monkeypatch.setattr(nas, "open_web", lambda target: out.append(target))
    yield out
    env.hub.settings.set_nas("", "")


def all_items(root):
    todo = [root]
    while todo:
        item = todo.pop()
        yield item
        todo += item.childItems()


def test_fill_it_in_and_open_it(env, at, opened):
    import rack_settings
    page = at("Paths")
    page.put("paths/nas-address", "address", r"\\BoxOne")
    page.put("paths/nas-web", "web", "two words")                # refused
    assert saved()["nas"] == {"address": r"\\BoxOne", "web": ""}
    assert rack_settings.RackSettings(rack_settings.get_rack_settings().config_path).get_nas() == (r"\\BoxOne", "")     # after a restart
    env.hub.dataMap.openNas("folder")
    until(lambda: len(opened) == 1)
    env.hub.dataMap.openNas("web")
    until(lambda: len(opened) == 2)
    assert opened[0].strip("\\/").endswith("BoxOne") and opened[1] == "http://BoxOne:5000/"
    page.put("paths/nas-web", "web", "https://example.com")
    env.hub.dataMap.openNas("web")
    until(lambda: opened[2:] == ["https://example.com"])
    page.undo()
    assert env.hub.settings.get_nas() == (r"\\BoxOne", "")


def test_a_nas_that_is_off_opens_nothing(env, opened, monkeypatch):
    said = []
    monkeypatch.setattr(env.hub.dataMap, "_status", lambda text, level="": said.append((text, level)))
    env.hub.settings.set_nas("BoxTwo", "")
    env.hub.dataMap.openNas("folder")
    until(lambda: said[-1][1] == "warning")
    assert "BoxTwo" in said[-1][0] and not opened


def test_ctrl_k_finds_both_and_asks_for_the_address_first(env, at, opened):
    assert {r[1] for r in ask(env, "nas")} >= {"NAS folder", "NAS web interface"}
    env.hub.dataMap.openNas("folder")
    QTest.qWait(60)
    assert env.hub.frames.settings.section == "paths" and not opened


def test_a_click_on_the_column_shows_the_menu(env, opened):
    env.hub.settings.set_nas(r"\\BoxOne", "")
    env.hub.select("DATA", False)
    QTest.qWait(80)
    menu = env.window.findChild(QObject, "nasMenu")
    head = next(i for i in all_items(env.window.contentItem()) if i.objectName() == "location-nas" and i.isVisible())
    spot = head.mapToScene(head.boundingRect().center()).toPoint()
    QTest.mouseClick(env.window, Qt.LeftButton, Qt.NoModifier, spot)
    until(lambda: menu.property("opened"))
    QTest.keyClick(env.window, Qt.Key_Return)
    until(lambda: len(opened) == 1)
    assert not menu.property("visible")
    assert not env.warnings, env.warnings[:5]
