"""Your ongoing websites on the Overview and in the panel (qml_hub/sites.py)."""
import json
import os
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from test_qml_hub import clean, env, key, make, until          # noqa: F401 (fixtures; it also puts modules/ on the path)
from test_qml_hub_more import click, named

from invoice_manager.order_project_linker import set_website_url
from shared_appdata import get_appdata_path


@pytest.fixture(scope="module")
def sites(env):
    made, records, now = {}, {}, time.time()
    for name, address in (("floriandheer", "https://example.com"), ("wiki", "https://example.com/wiki"),
                          ("hobi", "https://example.com/hobi"), ("alles", "https://alles.example")):
        project = made[name] = make(env, "WEB", client="Personal", name=name)
        folder = Path(project["path"])
        dev, built = folder / "02_Development", folder / "03_Publish" / "site" / "index.html"
        dev.mkdir(exist_ok=True)
        built.parent.mkdir(parents=True, exist_ok=True)
        (dev / "package.json").write_text(json.dumps({"scripts": {"docs:dev": "x", "docs:build": "x"}}))
        built.write_text("x")
        set_website_url(project, address)
        for path in dev.rglob("*"):
            os.utime(path, (now - 9000, now - 9000))
        os.utime(built, (now - 8000, now - 8000))
        if name != "alles":
            records[folder.name] = {"published_at": now - 3 * 86400, "published_content": now - 7000}
    (Path(made["wiki"]["path"]) / "02_Development" / "page.md").write_text("new")
    made["bakery"] = make(env, "WEB", client="Acme", name="bakery")
    (get_appdata_path() / "web_publish_config.json").write_text(json.dumps({"sites": records}))
    env.hub.select("OVERVIEW", False)
    until(lambda: "Published" in str(env.hub.overview.sites))
    until(lambda: not env.hub.overview.busy)
    return made


def note_a_tool(env, pid):
    from ui_pipeline_categories import all_tool_refs
    env.tracker.recents.note(next(ref for ref, _label in all_tool_refs() if ref[2] == "publish_static"), pid)


def names(env):
    return [[s["name"] for s in family] for family in env.hub.overview.sites]


def test_they_have_a_fixed_place_below_the_board(env, sites):
    board = env.hub.overview
    assert names(env) == [["floriandheer", "hobi", "wiki"], ["alles"]]
    status = {s["name"]: (s["status"], s["waiting"]) for family in board.sites for s in family}
    assert status == {"alles": ("Not published from here yet", False), "floriandheer": ("Published 3 days ago", False),
                      "hobi": ("Published 3 days ago", False), "wiki": ("Changes not online yet", True)}
    listed = [r["name"] for r in board.rows.rows]
    assert "bakery" in listed and not {"wiki", "hobi", "floriandheer", "alles"} & set(listed)      # not twice
    board.setCategory("Audio")
    assert names(env) == [["floriandheer", "hobi", "wiki"], ["alles"]] and named(env, "sites")      # whatever the board shows
    board.setCategory("*")


def test_a_click_shows_the_site_in_the_panel(env, sites):
    click(env, named(env, "site-" + sites["wiki"]["id"]))
    until(lambda: env.tracker.details["green"]["command"])
    shown = env.tracker.details
    assert shown["name"] == "wiki" and shown["steps"] == [] and shown["green"]["text"] == "Dev Server"
    assert shown["site"]["status"] == "Changes not online yet" and shown["site"]["note"].endswith("Since then: page.md")
    assert [s["name"] for s in shown["site"]["family"]] == ["floriandheer"] and shown["site"]["familyName"] == "PART OF"
    assert named(env, "siteStatus").property("text").endswith("Changes not online yet")
    env.tracker.do("site:" + sites["floriandheer"]["id"])
    assert env.hub.overview.selected == sites["floriandheer"]["id"]
    assert [s["name"] for s in env.tracker.details["site"]["family"]] == ["hobi", "wiki"]
    env.hub.overview.refresh()                                      # and it stays selected
    until(lambda: not env.hub.overview.busy)
    assert env.hub.overview.selected == sites["floriandheer"]["id"]


def test_by_keyboard(env, sites):
    board = env.hub.overview
    last = board.rows.rows[-1]["pid"]
    env.window.metaObject().invokeMethod(env.window, "home")
    board.select(last)
    key(env, Qt.Key_Down)
    assert board.selected == sites["floriandheer"]["id"]
    key(env, Qt.Key_Right)
    assert board.selected == sites["hobi"]["id"] and board.filter == "*"
    key(env, Qt.Key_Up)
    assert board.selected == last


def test_run_again_leaves_them_out(env, sites):
    recents = env.tracker.recents
    note_a_tool(env, sites["bakery"]["id"])
    note_a_tool(env, sites["wiki"]["id"])
    assert [r["about"] for r in recents.rows if r["key"] == "publish_static"] == ["bakery"]
    assert recents.list()[0]["about"] == "wiki"                     # Ctrl+K still has it


def test_a_client_site_keeps_its_steps_until_you_say_so(env, sites):
    pid, board = sites["bakery"]["id"], env.hub.overview
    board.select(pid)
    until(lambda: env.tracker.details["green"]["command"])
    assert env.tracker.details["steps"] and env.tracker.details["site"] == {}
    env.tracker.do("ongoing")
    until(lambda: ["bakery"] in names(env))
    assert board.selected == pid and env.tracker.details["steps"] == []
    env.tracker.do("under:" + sites["alles"]["id"])
    until(lambda: ["alles", "bakery"] in names(env))
    assert any(r["text"] == "Take out from under alles" for r in env.tracker.details["more"])
    env.tracker.do("under:")
    until(lambda: ["bakery"] in names(env))
    env.tracker.do("ongoing")
    until(lambda: "bakery" in [r["name"] for r in board.rows.rows])
    until(lambda: env.tracker.details["steps"])


def test_they_stay_below_the_list(env, sites):
    note_a_tool(env, sites["bakery"]["id"])
    tile, row = named(env, "site-" + sites["wiki"]["id"]), named(env, "runAgain")
    top = lambda item: item.mapToScene(QPointF(0, 0)).y()
    assert top(named(env, "categoryFilter")) < top(row) < top(tile) <= env.window.height()
    left = lambda item: item.mapToScene(QPointF(0, 0)).x()
    first = row.childItems()[0]
    assert first.property("text").startswith("Publish") and left(first) == left(named(env, "sites"))
    assert left(named(env, "sign-code")) == left(named(env, "sign-globe")) < left(first)        # a sign before each, no words


def test_it_fits_a_small_window(env, sites):
    size = env.window.width(), env.window.height()
    try:
        env.window.resize(640, 600)
        QTest.qWait(150)
        for project in ("floriandheer", "hobi", "wiki"):
            tile = named(env, "site-" + sites[project]["id"])
            assert tile.mapToScene(tile.boundingRect().bottomRight()).x() <= env.window.width()
    finally:
        env.window.resize(*size)
        QTest.qWait(100)
    assert env.warnings == []
