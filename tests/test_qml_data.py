"""The Data and Software pages of the Data Manager: dates, Back up what is due, Set up, and notes in the panel."""
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from test_qml_hub import clean, env, until  # noqa: F401 (fixtures)
from test_qml_hub_more import click, named

import data_dates as dates
import shared_data_map as dm

DAY = 86400


@pytest.fixture
def page(env, tmp_path, monkeypatch):
    data, before, started, said = env.hub.dataMap, dm.load(), [], []
    monkeypatch.setattr(data, "start_job", lambda ref, order: started.append((ref[2], order)))
    monkeypatch.setattr(data, "back_up_profile", lambda: started.append(("profile", {})))
    monkeypatch.setattr(data, "_status", lambda text, *_a: said.append(text))
    monkeypatch.setattr(data, "_copiers", lambda ds: {"musicbee": {dates.CLOUD: "Sync to Cloud"}, "resolume": {dates.RESOLUME: "Resolume Sync"}}.get(ds["key"], {}))
    env.hub.placeList.show_data("collections")
    now = time.time()

    def facts(cloud=1, resolume=1, profile=1):
        data._facts = {"runs": {dates.CLOUD: now - cloud * DAY}, "resolume": now - resolume * DAY, "profile": {"when": now - profile * DAY, "off": ""}, "websites": [],
                       "software": {}, "syncthing": {"now": "same"}}
        data.datesChanged.emit()
        QTest.qWait(60)
    facts()
    yield type("Page", (), dict(data=data, started=started, said=said, facts=staticmethod(facts)))
    env.hub.placeList.turn_to("home")
    data._facts = {}
    dm.save(before)
    data.reload()
    env.hub.select("OVERVIEW", False)
    assert env.warnings == []


def row(page, key):
    return next(r for r in page.data.dataRows if r.get("key") == key)


def test_a_row_says_when_and_the_button_counts_what_is_late(env, page):
    assert row(page, "musicbee")["tone"] == "good" and page.data.due == 0 and named(env, "backUpDue") is None
    page.facts(cloud=9)
    assert row(page, "musicbee")["tone"] == "warning" and "9 days" in row(page, "musicbee")["state"] and named(env, "backUpDue").property("text").endswith("(1)")


def test_back_up_what_is_due_asks_first(env, page, monkeypatch):
    page.facts(cloud=9, resolume=9, profile=9)
    monkeypatch.setattr(page.data, "_ready_for_resolume", lambda: ("3 files to the NAS, 1 deleted there", ""))
    env.answers.next = [1]
    click(env, named(env, "backUpDue"))
    until(lambda: env.answers.asked)
    title, text = env.answers.asked[0]
    assert title == "Back up 3 things?" and "3 files to the NAS, 1 deleted there" in text and "MusicBee" in text and "FastRack itself" in text
    QTest.qWait(50)
    assert page.started == [], "Cancel starts nothing"
    env.answers.next = [0]
    page.data.backUpDue()
    until(lambda: page.started)
    assert sorted(name for name, _o in page.started) == sorted([dates.CLOUD, dates.RESOLUME, "profile"])
    assert dict(page.started)[dates.RESOLUME] == {"side": "push"}


def test_what_cannot_run_now_is_left_out(env, page, monkeypatch):
    monkeypatch.setattr(page.data, "_ready_for_resolume", lambda: ("", "Resolume is open. Close it first"))
    page.facts(resolume=9)
    page.data.backUpDue()
    until(lambda: any("Nothing is backed up" in s for s in page.said))
    assert env.answers.asked == [] and page.started == []
    page.facts(cloud=9, resolume=9)
    env.answers.next = [0]
    page.data.backUpDue()
    until(lambda: page.started)
    assert env.answers.asked[0][0] == "Back up 1 thing?" and "Not now:" in env.answers.asked[0][1]
    assert [n for n, _o in page.started] == [dates.CLOUD]


def test_settings_of_programs_go_together(env, page):
    copies = [{"name": "a"}, {"name": "b"}]
    page.data.data["datasets"].append(dm.normalize({"version": dm.MAP_VERSION, "datasets": [{"key": "blender", "name": "Blender"}]})["datasets"][0] | {"group": "software"})
    page.facts()
    page.data._facts["software"] = {"blender": {"label": "Blender", "copies": copies, "kept": None}}
    page.data.datesChanged.emit()
    assert page.data.due == 1
    env.answers.next = [0]
    page.data.backUpDue()
    until(lambda: page.started)
    assert page.started == [(dates.SOFTWARE, {"side": "out", "copies": copies})]


def test_resolume_is_looked_at_before_it_goes(env, page, tmp_path, monkeypatch):
    import PipelineScript_RealTime_ResolumeSync as resolume
    here, nas = tmp_path / "here", tmp_path / "nas"
    here.mkdir()
    (here / "a.avc").write_text("x")
    monkeypatch.setattr(resolume, "ResolumeSyncConfig", lambda: {"local_path": str(here), "nas_path": str(nas)})
    running = []
    monkeypatch.setattr(resolume.ResolumeSyncEngine, "running_resolume_processes", staticmethod(lambda: running))
    assert "Is the NAS on?" in page.data._ready_for_resolume()[1]
    nas.mkdir()
    assert page.data._ready_for_resolume() == ("1 file to the NAS", "")
    for i in range(30):
        (nas / f"{i}.avc").write_text("x")
    assert "would delete 30 files" in page.data._ready_for_resolume()[1]
    running.append("Arena.exe")
    assert "Close it first" in page.data._ready_for_resolume()[1]


def test_a_note_is_typed_in_the_panel(env, page):
    page.data.select("musicbee")
    QTest.qWait(60)
    QTest.keyClick(env.window, "n")
    QTest.qWait(40)
    for letter in "abc":
        QTest.keyClick(env.window, letter)
    page.data.step(1)      # another row: it is saved first
    QTest.qWait(40)
    assert dm.find(dm.load()["datasets"], "musicbee")["notes"].endswith("abc")
    assert page.data.selectedKey != "musicbee"


def test_a_note_is_not_written_over_a_map_that_cannot_be_read(env, page):
    page.data.data["_load_error"] = "broken"
    try:
        assert page.data.saveNote("musicbee", "new", "") is False and "Could not save" in page.said[-1]
    finally:
        del page.data.data["_load_error"]


def test_set_up_is_beside_the_title_of_every_page(env, page):
    places = env.hub.placeList
    for where, title in (("home", "glanceTitle"), ("collections", "dataTitle"), ("software", "dataTitle"), ("hardware", "hardwareTitle")):
        places.show_data(where)
        QTest.qWait(80)
        click(env, named(env, "settingsButton"))
        QTest.qWait(80)
        assert places.dataPage == "setup" and named(env, "setupTitle")
        QTest.keyClick(env.window, Qt.Key_Escape)
        QTest.qWait(80)
        assert places.dataPage == where and named(env, title), "back to where you were"


def test_software_has_its_own_page_with_the_same_panel(env, page):
    click(env, named(env, "place-software"))
    QTest.qWait(80)
    assert env.hub.placeList.dataPage == env.hub.placeList.active == "software" and named(env, "dataTitle").property("text") == "Software"
    assert page.data.selectedKey in [r["key"] for r in page.data.softwareRows] and named(env, "data-resolume") and named(env, "data-musicbee") is None
    assert named(env, "dataNote")


def test_the_data_icon_opens_a_dashboard(env, page):
    page.facts(cloud=9)
    click(env, named(env, "place_DATA"))
    QTest.qWait(80)
    assert env.hub.placeList.dataPage == "home" and named(env, "glanceTitle").property("text") == "Data"
    late = [r["key"] for r in page.data.glance["late"]]
    assert "musicbee" in late and named(env, "glanceSays").property("text").startswith(f"{len(late)} thing") and named(env, "late-musicbee")
    click(env, named(env, "late-musicbee"))
    assert page.data.details["name"] == "MusicBee", "the panel has its green button"
    for key_ in ("collections", "software", "hardware"):
        click(env, named(env, "glance-" + key_))
        QTest.qWait(80)
        assert env.hub.placeList.dataPage == env.hub.placeList.active == key_
        env.hub.placeList.press("DATA")
        QTest.qWait(80)


def test_the_dashboard_says_when_nothing_is_late(env, page, monkeypatch):
    monkeypatch.setattr(page.data, "state", lambda _ds: {"text": "Today", "tone": "ok", "hint": "", "does": ""})
    page.data._around = {"nas": "off", "drives": [{"name": "Work", "path": "/", "text": "50 GB free", "part": 0.95, "low": True}]}
    env.hub.placeList.press("DATA")
    page.data.glanceChanged.emit()
    QTest.qWait(80)
    now = page.data.glance
    assert (now["says"], now["late"], [c["says"] for c in now["pages"]][:2]) == ("Nothing is late", [], ["Nothing late", "Nothing late"])
    assert now["around"] == [{"text": "NAS", "says": "Doesn't answer", "tone": "muted"}, {"text": "Syncthing", "says": "In sync now", "tone": "good"}]
    assert page.data.selectedKey == "" and page.data.details == {}
    page.data._around = {}


def test_the_dashboard_looks_around_by_itself(env, page, monkeypatch):
    from qml_hub import datamap
    monkeypatch.setattr(datamap.data_glance, "around", lambda _settings, _nas: {"nas": "on", "drives": []})
    page.data.look_around()
    until(lambda: page.data.glance["around"] and page.data.glance["around"][0] == {"text": "NAS", "says": "On", "tone": "good"})
    page.data._around = {}
