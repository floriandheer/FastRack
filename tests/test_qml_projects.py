"""The project browser of the Qt Quick hub: cards, timeline and photo covers. See test_qml_hub.py."""
import json
import os
import random
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QEventLoop, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage
from PySide6.QtQml import QQmlExpression, qmlContext
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

from test_qml_hub import ROOT, clean, env, key, make  # noqa: F401 (fixtures)
from test_qml_hub_more import click, items
from qml_hub import covers


def wait(check, ms=8000):
    """until(), but in an event loop: QTest.qWait doesn't let the other threads run."""
    loop, tick, end = QEventLoop(), QTimer(), QTimer()
    tick.timeout.connect(lambda: check() and loop.quit())
    end.setSingleShot(True)
    end.timeout.connect(loop.quit)
    tick.start(10)
    end.start(ms)
    loop.exec()
    tick.stop()
    assert check(), "timed out"


def on_screen(env):
    """[(number, line, its cards or itself)], asked of the view: Qt also keeps items it no longer shows, to use them again."""
    grid = env.tracker.gridView
    view = env.window.findChild(QQuickItem, "grid" if grid else "rows")
    found = []
    for i in range(view.property("count")):
        line = QQmlExpression(qmlContext(view), view, f"itemAtIndex({i})").evaluate()[0]
        if line:
            cells = items(line, lambda c: c.metaObject().className().startswith("ProjectCard")) if grid else [line]
            found.append((i, line, sorted((c for c in cells if c.isVisible()), key=lambda c: c.x())))
    return found


def shown(env):
    return {c.property("p")["pid"]: c for _, _, cells in on_screen(env) for c in cells}


def drawn(env):
    return [(i, line.property("heading"), [c.property("p")["pid"] for c in cells]) for i, line, cells in on_screen(env)]


def expected(env, numbers):
    lines = env.tracker._lines.rows
    return [(i, lines[i]["heading"], [c["pid"] for c in lines[i]["cells"]]) for i in numbers]


@pytest.fixture(scope="module")
def many(env):
    """Projects over three years: 7, 2 and 6 of them."""
    db = env.tracker.db
    for year, count in ((2024, 7), (2023, 2), (2022, 6)):
        for i in range(count):
            db.register_project({"project_name": f"Y{year}n{i}", "client_name": "Many" if i % 2 else "Other", "project_type": "VJ",
                                 "date_created": f"{year}-0{9 - i}-01", "path": str(env.work / "Visual" / f"{year}_{i}"),
                                 "status": "active", "metadata": {}})
    for i in range(5):
        db.register_project({"project_name": f"Y2023p{i}", "client_name": "Many", "project_type": "Photo", "date_created": f"202{i}-05-01",
                             "path": str(env.work / "Photo" / f"none_{i}"), "status": "active", "metadata": {"location": "Gent"}})
    return db


@pytest.fixture
def grid(env, many):
    env.tracker.setSetting("view_mode", "grid")
    for key in ("card_width", "photo_card_width"):      # Photo has its own
        env.tracker.setSetting(key, 260)
    env.hub.select("VISUAL", False)
    env.tracker.setSearch("Y202")
    QTest.qWait(80)
    assert env.tracker._columns in (2, 3)
    env.tracker.edge(False)
    QTest.qWait(20)
    yield env.tracker
    env.tracker.sort_column, env.tracker.sort_reverse = "date", True
    env.tracker.setSearch("")
    for key in ("card_width", "photo_card_width"):
        env.tracker.setSetting(key, 340)
    env.tracker.setSetting("view_mode", "list")
    assert env.warnings == []


def names(tracker):
    return [[c["name"] for c in line["cells"]] for line in tracker._lines.rows]


def test_the_grid_groups_by_year_and_fills_the_width(env, grid):
    assert [line["heading"] for line in grid._lines.rows if line["heading"]] == ["2024", "2023", "2022"]
    cells = shown(env)
    assert len(cells) >= 9
    right = max(c.mapToScene(QPoint(int(c.width()), 0)).x() for c in cells.values())
    page = next(i for i in items(env.window.contentItem(), lambda i: i.metaObject().className().startswith("ProjectsPage")))
    assert 0 <= page.mapToScene(QPoint(int(page.width()), 0)).x() - right < 14 + grid._columns
    before = grid._columns
    grid.setSetting("card_width", 560)
    QTest.qWait(60)
    assert grid._columns < before and sum(names(grid), []) == [r["name"] for r in grid.rows]


def test_up_and_down_keep_their_column_past_a_short_line(env, grid):
    grid.edge(False)
    last = grid._columns - 1
    for _ in range(last):
        grid.step(1, 0, False)
    order = names(grid)
    here = lambda: next((i, line.index(grid.selected_project["project_name"])) for i, line in enumerate(order)
                        if grid.selected_project["project_name"] in line)
    assert here() == (0, last)
    seen = [here()]
    for _ in range(len(order)):
        grid.step(0, 1, False)
        seen.append(here())
    assert seen[-1][0] == len(order) - 1            # stops at the end
    assert all(col == min(last, len(order[i]) - 1) for i, col in seen)
    assert any(len(line) <= last for line in order[:-1])        # there was a short line on the way


def test_shift_and_an_arrow_select_a_range(env, grid):
    grid.edge(False)
    grid.step(1, 0, True)
    grid.step(1, 0, True)
    assert set(grid.selected_ids) == {r["pid"] for r in grid.rows[:3]}


def test_the_selected_project_is_scrolled_into_view(env, grid):
    grid.setSetting("card_width", 560)
    env.window.resize(1500, 620)
    try:
        QTest.qWait(80)
        env.window.setProperty("panel", "content")
        for k, at in ((Qt.Key_End, -1), (Qt.Key_Home, 0)):
            key(env, k)
            QTest.qWait(60)
            pid = grid.rows[at]["pid"]
            assert grid.selected == pid
            card = shown(env)[pid]
            top = card.mapToScene(QPoint(0, 0)).y()
            assert 72 < top and top + card.height() < env.window.height() - 36, k
    finally:
        env.window.resize(1500, 900)
        QTest.qWait(60)


def test_the_last_project_is_clear_of_the_plus_button(env, grid):
    plus = env.window.findChild(QQuickItem, "newProject")
    for year in range(2014, 2020):          # a heading on each of the last lines: they are higher than Qt expects
        env.tracker.db.register_project({"project_name": f"Y{year}", "client_name": "Old", "project_type": "VJ", "date_created": f"{year}-01-01",
                                         "path": str(env.work / "Visual" / f"old_{year}"), "status": "active", "metadata": {}})
    grid.setSearch("Y20")
    env.window.resize(1500, 620)
    try:
        for view in ("grid", "list"):
            grid.setSetting("view_mode", view)
            QTest.qWait(80)
            grid.edge(False)
            grid.edge(True)
            QTest.qWait(60)
            item = shown(env)[grid.rows[-1]["pid"]]
            assert item.mapToScene(QPoint(0, 0)).y() + item.height() <= plus.mapToScene(QPoint(0, 0)).y(), view
    finally:
        env.window.resize(1500, 900)
        QTest.qWait(60)


def test_mouse_on_cards(env, grid):
    cells = shown(env)
    first, second = grid.rows[0]["pid"], grid.rows[1]["pid"]
    click(env, cells[first])
    assert grid.selected == first and cells[first].property("chosen") and not cells[second].property("chosen")
    click(env, cells[second], Qt.ControlModifier)
    assert set(grid.selected_ids) == {first, second}


def test_the_timeline_sorts_by_its_headers(env, grid):
    grid.setSetting("view_mode", "list")
    QTest.qWait(60)
    assert len(shown(env)) >= 10
    header = lambda text: next(i for i in items(env.window.contentItem(), lambda i: str(i.property("text")).startswith(text)
                                                 and i.childItems() and i.height() == 24))
    click(env, header("Client"))
    assert grid.sort_column == "client"
    assert [line["heading"] for line in grid._lines.rows if line["heading"]] == ["Many", "Other"]
    assert grid.rows[0]["day"].endswith(("2024", "2023", "2022"))
    click(env, header("Project"))
    assert [r["name"] for r in grid.rows] == sorted(r["name"] for r in grid.rows)
    click(env, header("Date"))
    assert grid.rows[0]["group"] == "2024"


def test_a_shorter_list_leaves_nothing_behind(env, grid):
    # What is drawn: Qt keeps the cards it no longer shows, to use them again.
    spots = [c.mapToScene(QPoint(4, 40)).toPoint() for c in shown(env).values()]
    spots = [p for p in spots if p.y() < 690]           # above the status log
    drawn = lambda: sum(env.window.grabWindow().pixelColor(p).name() != "#0d1117" for p in spots)
    assert drawn() == len(spots) >= 9
    grid.setSearch("Y2023")
    QTest.qWait(60)
    assert drawn() <= 2
    grid.setSearch("no such project")
    QTest.qWait(60)
    assert drawn() == 0 and grid.selected == ""
    assert items(env.window.contentItem(), lambda i: i.property("text") == "No projects found")


def test_lines_kept_from_before_do_not_come_back(env, grid):
    """The list became empty, then the view was switched off and on: Qt brought the old lines back as they were."""
    grid.setSearch("no such project")
    QTest.qWait(30)
    grid.setSetting("view_mode", "list")
    grid.setSearch("Y2022")
    QTest.qWait(30)
    grid.setSetting("view_mode", "grid")
    QTest.qWait(60)
    assert drawn(env) and drawn(env) == expected(env, [line[0] for line in drawn(env)])


def test_each_view_has_only_its_own_lines(env, grid):
    """Lines made for the other view would be drawn twice at every switch."""
    drawn_for = {}
    for view in ("grid", "list"):
        grid._views[view].dataChanged.connect(lambda *_, v=view: drawn_for.__setitem__(v, drawn_for.get(v, 0) + 1))
        grid._views[view].rowsInserted.connect(lambda *_, v=view: drawn_for.__setitem__(v, drawn_for.get(v, 0) + 1))
    grid.setSetting("view_mode", "list")
    assert drawn_for == {"list": 1} and grid._views["grid"].rows == []
    drawn_for.clear()
    grid.setSetting("view_mode", "grid")
    assert drawn_for == {"grid": 1} and grid._views["list"].rows == []
    columns = grid._columns
    for category in ("AUDIO", "VISUAL"):           # with a list beside the strip, both
        env.hub.select(category, False)
        QTest.qWait(60)
        assert grid._columns == columns         # covers stand in the same columns


def test_another_program_switched_the_view(env, grid):
    """The settings are shared with the other hub: after reading them again the right view is filled."""
    path = grid.settings.settings_path
    path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8")) | {"view_mode": "list"}), encoding="utf-8")
    grid.reload()
    QTest.qWait(60)
    assert not grid.gridView and drawn(env) and drawn(env) == expected(env, [line[0] for line in drawn(env)])
    grid.setSetting("view_mode", "grid")


def test_the_view_always_shows_the_lines_there_are(env, grid):
    """A walk through searches, sorting, sizes, categories and both views, with a look at every step."""
    walk = random.Random(7)
    steps = {
        "search": lambda: grid.setSearch(walk.choice(["", "Y202", "Y2023", "Many", "no such project"])),
        "view": lambda: grid.setSetting("view_mode", walk.choice(["grid", "list"])),
        "size": lambda: grid.setSetting("card_width", walk.choice([260, 340, 560])),
        "sort": lambda: grid.sortBy(walk.choice(["date", "project", "client"])),
        "category": lambda: env.hub.select(walk.choice(["VISUAL", "VISUAL", "PHOTO", "PHOTO", "AUDIO"]), walk.random() < 0.3),
        "end": lambda: grid.edge(walk.random() < 0.5)}
    seen = 0
    for i in range(150):
        name = walk.choice(list(steps))
        steps[name]()
        QTest.qWait(15)
        lines = drawn(env)
        assert lines == expected(env, [line[0] for line in lines]), (i, name)
        assert bool(lines) == bool(grid.rows), (i, name)
        seen += bool(lines)
    assert seen > 50


START = """
import sys; sys.path[:0] = [r'%s', r'%s', r'%s']
import fastrack_hub, qml_tool_driver
from PySide6.QtQml import QQmlExpression, qmlContext
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
app, engine, window, hub = fastrack_hub.create(live=False)
window.setTitle("Hub under test")
window.resize(1200, 900)
window.show()
QTest.qWait(400)
window.grabWindow()         # lays everything out, also on a locked screen
view = window.findChild(QQuickItem, sys.argv[1])
shown = [i for i in range(view.property("count")) if QQmlExpression(qmlContext(view), view, f"itemAtIndex({i})").evaluate()[0]]
print("shows", hub.tracker._columns, hub.tracker.selectedLine(), shown, flush=True)
qml_tool_driver.leave()
""" % (ROOT, ROOT / "modules", ROOT / "tests")


@pytest.mark.parametrize("view", ["grid", "rows"])
def test_it_starts_with_the_projects_in_view(env, grid, view):
    """With one column nothing is regrouped once the window has its size, so the first lines must be right by themselves."""
    config = env.hub.config_manager.config
    kept = config.get("last_selected_categories")
    grid.setSetting("view_mode", "grid" if view == "grid" else "list")
    grid.setSetting("card_width", 560)
    grid.select_project_by_id(next(r["pid"] for r in grid.rows if r["name"] == "Y2024n3"))     # not on the first line
    grid._save_remembered()
    config["last_selected_categories"] = ["VISUAL"]
    env.hub.config_manager._save_config()
    try:
        out = subprocess.run([sys.executable, "-X", "utf8", "-c", START, view], capture_output=True, text=True, timeout=30)
    finally:
        config["last_selected_categories"] = kept
        env.hub.config_manager._save_config()
    columns, selected, shown = re.search(r"shows (\d+) (\d+) \[(.*)\]", out.stdout + out.stderr[-600:]).groups()
    assert int(columns) == 1 and int(selected) > 0
    assert {"0", selected} <= set(shown.split(", ")), out.stdout


# ----- covers

def photo(path, dark=False, size=(400, 300)):
    path.parent.mkdir(parents=True, exist_ok=True)
    image = QImage(QSize(*size), QImage.Format_RGB32)
    image.fill(QColor("#050505" if dark else "#d08020"))
    if not dark:
        for x in range(0, size[0], 2):
            image.setPixelColor(x, 5, QColor("white"))
    assert image.save(str(path))
    return path


def color(file):
    return QImage(str(covers.folder() / file)).pixelColor(200, 200).lightness()


def test_cover_prefers_exports_and_a_lively_picture(env, tmp_path):
    shot = {"id": "cover-1", "project_type": "Photo", "metadata": {}}
    assert covers.find(shot, str(tmp_path)) == "" and covers.find(shot, "") == ""
    photo(tmp_path / "a.jpg", dark=True)
    dark = covers.find(shot, str(tmp_path))
    assert color(dark) < 40
    photo(tmp_path / "b.jpg")
    lively = covers.find(shot, str(tmp_path))
    assert lively != dark and color(lively) > 90
    assert not (covers.folder() / dark).exists()        # only the newest is kept
    photo(tmp_path / "_export" / "c.jpg", dark=True)
    assert color(covers.find(shot, str(tmp_path))) < 40
    assert len(list(covers.folder().glob(lively.split("-")[0] + "*"))) == 1


def test_cover_is_made_once(env, tmp_path, monkeypatch):
    shot = {"id": "cover-2", "project_type": "Photo", "metadata": {}}
    photo(tmp_path / "a.jpg", size=(3000, 2000))
    name = covers.find(shot, str(tmp_path))
    assert QImage(str(covers.folder() / name)).size() == QSize(960, 640)
    monkeypatch.setattr(covers, "_read", lambda *a: pytest.fail("opened the picture again"))
    assert covers.find(shot, str(tmp_path)) == name


@pytest.mark.skipif(os.name != "nt", reason="Windows' file attributes")
def test_cover_never_opens_a_picture_that_is_only_in_the_cloud(env, tmp_path, monkeypatch):
    photo(tmp_path / "a.jpg")
    monkeypatch.setattr(covers, "CLOUD_ONLY", 0x20)      # "archive", which every new file has
    monkeypatch.setattr(covers, "_read", lambda *a: pytest.fail("opened it"))
    assert covers.find({"id": "cover-3", "project_type": "Photo", "metadata": {}}, str(tmp_path)) == ""


def test_a_damaged_picture_is_passed_over(env, tmp_path):
    (tmp_path / "a.jpg").write_bytes(b"not a picture")
    shot = {"id": "cover-4", "project_type": "Photo", "metadata": {}}
    assert covers.find(shot, str(tmp_path)) == ""
    photo(tmp_path / "b.jpg")
    assert covers.find(shot, str(tmp_path))


def test_photo_projects_show_their_cover(env):
    project = make(env, "PHOTO", location="Gent", activity="Covers", client="Acme", importCard=False)
    photo(Path(project["path"]) / "shot.jpg")
    env.tracker.setSetting("view_mode", "grid")
    try:
        env.tracker.refresh_project_list()
        row = lambda: next(r for r in env.tracker.rows if r["pid"] == project["id"])
        wait(lambda: row()["picture"])
        card = lambda: shown(env).get(project["id"])
        wait(card)
        assert env.tracker.showCovers and card().property("cover")
        pictures = lambda: items(card(), lambda i: i.property("source") and "cover/" in i.property("source").toString())
        wait(lambda: pictures() and pictures()[0].implicitWidth() > 200)        # loaded, at about the size it shows
        env.hub.select("VISUAL", True)          # with another category they are cards like the others
        QTest.qWait(60)
        assert not env.tracker.showCovers and row()["picture"]
    finally:
        env.tracker.setSetting("view_mode", "list")
    assert env.warnings == []


def test_covers_stay_while_a_side_panel_folds(env):
    w, t = env.window, env.tracker
    projects = [make(env, "PHOTO", location=f"Place {n}", activity="Fold", client="Acme", importCard=False) for n in range(12)]
    for project in projects:
        photo(Path(project["path"]) / "shot.jpg")
    size = w.width(), w.height()
    ours = {p["id"] for p in projects}
    try:
        w.resize(1400, 900)
        env.hub.select("PHOTO", False)
        t.setSetting("view_mode", "grid")
        t.setSetting("card_width", 260)
        t.refresh_project_list()
        wait(lambda: all(r["picture"] for r in t.rows if r["pid"] in ours))
        QTest.qWait(900)                        # the ones out of view are made ahead
        cover = lambda i: "cover/" in str(i.property("source")) and i.isVisible()
        empty = lambda: [i for i in items(w.contentItem(), cover) if not i.implicitWidth()]
        assert items(w.contentItem(), cover) and not empty()
        frames, look = [], lambda: frames.append(len(empty()))
        w.frameSwapped.connect(look)
        try:
            for k in (Qt.Key_E, Qt.Key_E, Qt.Key_Q, Qt.Key_Q):
                chosen, before = t.selected, shown(env)[t.selected].width()
                key(env, k)
                QTest.qWait(400)
                card = shown(env)[chosen]
                assert card.property("away") == 0 and card.property("opacity") == 1 and card.width() != before
        finally:
            w.frameSwapped.disconnect(look)
        assert len(frames) > 4 and not any(frames), "no card without its picture, in any frame"
    finally:
        t.setSetting("card_width", 340)
        t.setSetting("view_mode", "list")
        w.resize(*size)
        env.hub.select("VISUAL", False)
    assert env.warnings == []


def test_photo_has_its_own_size_of_the_covers(env, grid):
    w, t = env.window, env.tracker
    slider = lambda: next(i for i in items(w.contentItem(), lambda i: i.metaObject().className().startswith("SizeSlider")) if i.isVisible())
    try:
        t.setSetting("card_width", 300)
        env.hub.select("PHOTO", False)
        t.setSetting("card_width", 500)
        QTest.qWait(60)
        assert t.cardWidth == slider().property("value") == 500
        wide = on_screen(env)[0][2][0].width()
        env.hub.select("VISUAL", False)
        QTest.qWait(60)
        assert t.cardWidth == slider().property("value") == 300 and on_screen(env)[0][2][0].width() < wide
        env.hub.select("PHOTO", True)           # both open: cards like the others, so their size
        assert not t.showCovers and t.cardWidth == 300
        kept = type(t.settings)()               # as after a restart
        assert (kept.get("card_width"), kept.get("photo_card_width")) == (300, 500)
        env.hub.select("PHOTO", False)          # its list is like any other
        t.setSetting("view_mode", "list")
        t.setSetting("list_scale", 110)
        env.hub.select("VISUAL", False)
        QTest.qWait(60)
        assert t.listScale == slider().property("value") == 110
    finally:
        env.hub.select("VISUAL", False)
        t.setSetting("list_scale", 100)
        t.settings.set("photo_card_width", 340)
    assert env.warnings == []


def test_photo_starts_with_the_size_it_had(env):
    from project_commands import TrackerSettings
    path = TrackerSettings().settings_path
    before = path.read_text(encoding="utf-8")
    try:
        path.write_text(json.dumps({"card_width": 420}), encoding="utf-8")      # from before Photo had its own
        settings = TrackerSettings()
        assert settings.get("photo_card_width") == 420
        settings.set("card_width", 280)             # the others move first: Photo stays
        assert TrackerSettings().get("photo_card_width") == 420
    finally:
        path.write_text(before, encoding="utf-8")


@pytest.mark.parametrize("place", ["VISUAL", "SANDBOX"])
def test_the_view_button_is_an_icon_that_switches(env, place):
    env.hub.select(place, False)
    QTest.qWait(60)
    view = env.tracker if place == "VISUAL" else env.hub.sandbox
    button = lambda: next(i for i in items(env.window.contentItem(), lambda i: i.objectName() == "viewButton") if i.isVisible())
    icons = set()
    try:
        for _ in range(2):
            grid = view.gridView
            assert button().property("text") == "" and button().property("icon") == ("list" if grid else "grid")
            mark = next(i for i in items(button(), lambda i: i.metaObject().className().startswith("Glyph")))
            assert button().width() == button().height() and abs(mark.x() + mark.width() / 2 - button().width() / 2) <= 0.5
            icons.add(button().property("icon"))
            click(env, button())
            QTest.qWait(60)
            assert view.gridView != grid
        assert icons == {"grid", "list"}
    finally:
        env.hub.select("VISUAL", False)
        env.hub.set_hint("")
    assert env.warnings == []
