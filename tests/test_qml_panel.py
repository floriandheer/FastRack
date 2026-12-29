"""The panel on the right, the same for a project, a dataset and a sandbox file, and its More menu (qml_hub/panel.py, InfoPanel.qml)."""
import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Q_ARG, QMetaObject, QObject, QPoint, QPointF, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from test_qml_hub import Program, clean, env, key, make, until          # noqa: F401 (fixtures)
from test_qml_hub_more import button, click, items, named


def menu(env):
    """The commands of the More menu that is open."""
    env.window.grabWindow()
    rows = items(env.window.contentItem().parentItem() or env.window.contentItem(), lambda i: i.objectName().startswith("more-"))
    return [r.objectName()[5:] for r in sorted(rows, key=lambda r: r.y())]


def opened_menu(env):
    return next((m for m in env.window.findChildren(QObject, "moreMenu") if m.property("opened")), None)


def right_click(env, item):
    at = item.mapToScene(item.boundingRect().center())
    QTest.mouseClick(env.window, Qt.RightButton, Qt.NoModifier, QPoint(int(at.x()), int(at.y())))
    QTest.qWait(60)


def text(env, words):
    env.window.grabWindow()
    return items(env.window.contentItem(), lambda i: i.property("text") == words)[0]


def enter(env, panel):
    env.window.metaObject().invokeMethod(env.window, "enter", Q_ARG("QVariant", panel))
    QTest.qWait(30)


def read(env):
    until(lambda: env.tracker.details["green"]["command"])
    return env.tracker.details


def work_file(project, name="02_Production/scene_v3.blend"):
    path = Path(project["path"]) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    return path


@pytest.fixture
def opens(monkeypatch):
    """The files Continue opens."""
    from qml_hub import tracker
    out = []
    monkeypatch.setattr(tracker, "open_path", lambda path: out.append(path) or True)
    return out


def test_continue_opens_the_newest_work_file(env, opens):
    project = make(env, name="Going on")
    assert read(env)["green"]["command"] == "open"
    assert [b["command"] for b in env.tracker.details["usual"]] == ["record"]       # not twice the same button
    file = work_file(project)
    env.hub.activated()                                                 # you come back from the other program
    until(lambda: env.tracker.details["green"]["command"] == "continue")
    assert named(env, "green").property("text") == "Continue scene_v3.blend"
    assert "R: Continue scene_v3.blend" in env.window.property("keysHere")
    assert env.tracker.details["usual"][0]["command"] == "open" and env.tracker.details["more"][0]["command"] == "continue"
    key(env, Qt.Key_R)
    click(env, named(env, "green"))
    assert opens == [str(file)] * 2
    import project_focus
    assert project_focus.activity_log().get(project["id"])["what"] == "Opened scene_v3.blend"


def test_a_step_is_ticked_at_its_sign_and_opened_by_its_name(env, monkeypatch):
    project = make(env, name="Stepping")
    read(env)
    ran = []
    monkeypatch.setattr(env.tracker, "_open_in_file_manager", lambda path: ran.append(Path(path).name))
    first, last = [s["key"] for s in env.tracker.details["steps"]]
    ticked = lambda: [s["key"] for s in env.tracker.details["steps"] if s["ticked"]]
    click(env, text(env, "Prepare design"))                             # nothing to open: the name ticks too
    assert ticked() == [first]
    env.tracker.openStep(last)
    assert ran and ran[0].endswith("Outgoing") and ticked() == [first]
    enter(env, "side")
    for _ in range(12):
        if env.window.property("side").property("cursor").property("modelData"):
            break
        key(env, Qt.Key_Down)
    key(env, Qt.Key_Return, Qt.ShiftModifier)
    assert ticked() == []
    env.tracker.openStep("no such step")
    enter(env, "content")
    assert len(ran) == 1 and project["id"] == env.tracker.selected


def test_more_by_mouse_and_by_key(env):
    make(env, name="First one")
    make(env, name="Other one")
    read(env)
    right_click(env, text(env, "First one"))
    assert env.tracker.details["name"] == "First one" and opened_menu(env)
    there = menu(env)
    assert {"open", "record", "deck", "star", "rename", "archive"} <= set(there) and "category" not in there
    key(env, Qt.Key_Escape)
    QTest.qWait(250)
    assert opened_menu(env) is None
    key(env, Qt.Key_Down)                                               # the list has the keys again
    assert env.window.property("panel") == "content"
    key(env, Qt.Key_Return, Qt.ShiftModifier)
    assert opened_menu(env)
    at = [r["command"] for r in env.tracker.details["more"]].index("star")
    for _ in range(at):
        key(env, Qt.Key_Down)
    key(env, Qt.Key_Return)
    assert env.tracker.details["starred"]
    click(env, named(env, "panelStar"))
    assert not env.tracker.details["starred"]
    QTest.qWait(250)
    click(env, named(env, "more"))
    assert opened_menu(env)
    key(env, Qt.Key_Escape)
    QTest.qWait(250)


def test_several_selected_only_offer_what_works_on_all(env):
    ids = [make(env, name=n)["id"] for n in ("Both A", "Both B")]
    env.tracker.choose(ids[0], "")
    env.tracker.choose(ids[1], "ctrl")
    right_click(env, text(env, "Both A"))                               # one of them: they stay selected
    assert set(env.tracker.selectedIds) == set(ids) and menu(env) == ["star"]
    key(env, Qt.Key_Escape)
    QTest.qWait(250)
    env.tracker.choose(ids[1], "")


def test_the_overview_has_the_same_menu(env):
    pid = make(env, name="On the board")["id"]
    env.tracker.star()
    env.hub.select("OVERVIEW", False)
    until(lambda: not env.hub.overview.busy)
    env.window.grabWindow()
    row = [i for i in items(env.window.contentItem(), lambda i: i.property("text") == "On the board")
           if i.mapToScene(i.boundingRect().center()).x() < 1100][0]
    right_click(env, row)
    assert env.tracker.selected == pid and "category" in menu(env)
    key(env, Qt.Key_Escape)
    QTest.qWait(250)
    env.tracker.toggle_star([pid])


def test_the_pop_out_has_the_green_button(env, opens):
    project = make(env, name="Popped")
    file = work_file(project)
    env.tracker.do("deck")
    deck = next(w for w in QGuiApplication.topLevelWindows() if w.title() == "Popped" and w is not env.window)
    make(env, name="Another")                                           # the pop-out isn't about the selected one
    shown = lambda: deck.property("project")
    shown = lambda p=shown: (p().toVariant() if hasattr(p(), "toVariant") else p())["green"]["command"]
    until(lambda: shown() == "continue")
    env.tracker.doOf(project["id"], "continue")
    assert opens == [str(file)]
    deck.close()
    QTest.qWait(40)


def test_a_website_has_dev_server_and_publish(env):
    """Not Build: Publish does that itself. It stays under More."""
    site = make(env, "WEB", name="Bakery")
    dev = Path(site["path"]) / "02_Development"
    dev.mkdir(exist_ok=True)
    (dev / "package.json").write_text('{"scripts": {"docs:dev": "x", "docs:build": "y"}}')
    env.tracker.refresh_progress()
    until(lambda: env.tracker.details["green"]["text"] == "Dev Server")
    details = env.tracker.details
    assert [b["text"] for b in details["usual"]] == ["Open folder", "Dev Server", "Publish"]     # also when it is green
    assert {"tool:vitepress_dev", "tool:publish_static", "tool:vitepress_build"} <= {b["command"] for b in details["more"]}


def test_a_photo_project_opens_its_export_in_irfanview(env):
    """Edit in Affinity stays under More, and takes the place on a Mac, which has no IrfanView."""
    from types import SimpleNamespace
    from pipeline_categories import CATEGORIES
    specs = CATEGORIES["Photo"]["category_scripts"]
    usual = lambda platform: [b["text"] for b in env.tracker._usual({"id": 1, "project_type": "Photo"}, SimpleNamespace(actions=[
        ("PHOTO", s["key"], None, s) for s in specs if platform in s.get("platforms", [platform])]), None)]
    assert usual("win32") == ["Open folder", "Open in Darktable", "Open export"]
    assert usual("darwin") == ["Open folder", "Open in Darktable", "Edit in Affinity"]


def test_datasets(env, monkeypatch):
    env.hub.select("DATA", False)
    data, ran, edited = env.hub.dataMap, [], []
    monkeypatch.setattr(data, "_run", lambda *a: ran.append(a))
    monkeypatch.setattr(data, "_edit_dataset", lambda ds, *_a: edited.append(ds["key"]))
    ds = next(d for d in data.data["datasets"] if d["tools"] and any(t for t in map(data._resolve_tool, d["tools"])))
    data.select(ds["key"])
    QTest.qWait(40)
    d = data.details
    assert d["green"]["command"] == "tool:0" and d["usual"][0]["command"] == "edit" and len(d["usual"]) <= 3
    assert named(env, "green").property("text") == d["green"]["text"] and "R: " + d["green"]["text"] in env.window.property("keysHere")
    enter(env, "content")
    key(env, Qt.Key_R)
    data.do("tool:0", True)
    assert [r[1] for r in ran] == [data._tools(ds)[0][1]] * 2 and ran[1][3] is False
    right_click(env, [i for i in items(env.window.contentItem(), lambda i: i.property("text") == ds["name"])
                      if i.mapToScene(i.boundingRect().center()).x() < 1100][0])
    assert menu(env)[0] == "edit"
    key(env, Qt.Key_Return)
    assert edited == [ds["key"]]
    bare = {**ds, "tools": [], "places": [], "app": ""}
    assert data._buttons(bare)["green"]["command"] == "edit"
    assert data._buttons({**bare, "app": "Calibre"})["green"]["text"] == "Open Calibre"


def test_sandbox_files(env, monkeypatch):
    folder = env.work / "_Sandbox"
    file = folder / "idea.blend"
    file.write_text("x")
    env.hub.select("SANDBOX", False)
    box = env.hub.sandbox
    box.setView("view_mode", "list")
    box.reload()
    box.select(str(file))
    QTest.qWait(40)
    from qml_hub import sandbox
    opened = []
    monkeypatch.setattr(sandbox, "open_path", lambda path: opened.append(path) or True)
    enter(env, "content")
    key(env, Qt.Key_R)
    assert opened == [str(file)]
    right_click(env, [i for i in items(env.window.contentItem(), lambda i: str(i.property("text")).startswith("idea.blend"))
                      if i.mapToScene(i.boundingRect().center()).x() < 1100][0])
    assert menu(env) == ["open", "folder", "version", "copy"]
    key(env, Qt.Key_Escape)
    QTest.qWait(250)
    button(env, "Version up \u2192 v002")
    box.do("version")
    assert Path(box.selected).name == "idea_v002.blend" and Path(box.selected).is_file()
    copied = []
    monkeypatch.setattr(box, "copy_text", copied.append)
    box.do("copy")
    assert copied == [box.selected]


# ----- New project on one page

def test_another_kind_keeps_what_you_typed(env):
    env.hub.select("AUDIO", False)
    env.hub.newProject()
    form = env.hub.creation
    first, second = [s["key"] for s in form.subtypes][:2]
    form.choose(first)
    QTest.qWait(60)
    for letter in "Nightfall":
        QTest.keyClick(env.window, letter)
    form.set("project", "Dawn")
    form.set("notes", "with strings")
    form.set("sandbox", True)
    key(env, Qt.Key_2, Qt.ControlModifier)
    assert form.subtype == second and named(env, "kinds").property("value") == second
    assert form.values["client"] == "Nightfall" and form.values["project"] == "Dawn" and form.values["sandbox"]
    assert form.notes == "with strings"
    form.set("personal", True)
    form.choose(first)
    assert form.values["personal"] and form.values["project"] == "Dawn"
    form.create()
    env.hub.newProject()
    assert form.subtype == first and form.values["project"] == "" and form.notes == ""     # the kind you made last


@pytest.mark.parametrize("category", ["VISUAL", "REALTIME", "AUDIO", "PHYSICAL", "PHOTO", "WEB"])
def test_typing_a_long_client_moves_nothing(env, category):
    env.hub.select(category, False)
    env.hub.newProject()
    QTest.qWait(60)
    places = lambda: [(name, f.mapToScene(QPointF(0, 0)), f.width()) for name in ("newClient", "newFolder", "newGo") for f in [named(env, name)]]
    before = places()
    for letter in "Averylongclientname" * 5:
        QTest.keyClick(env.window, letter)
    QTest.qWait(60)
    assert env.hub.creation.values["client"] == "Averylongclientname" * 5
    assert places() == before


def test_a_website_url_is_typed_in_a_field(env):
    env.hub.select("WEB", False)
    env.hub.newProject()
    QTest.qWait(60)
    named(env, "new-website").forceActiveFocus()
    for letter in "example.com":
        QTest.keyClick(env.window, letter)
    assert env.hub.creation.values["extra:website"] == "example.com"


@pytest.fixture
def contacts(env, monkeypatch, tmp_path):
    """Contacts as Business keeps them, in a registry of their own."""
    from invoice_manager.core import config, registry
    book = registry.InvoiceRegistry(tmp_path / "contacts.db")
    for name, short, shows in (("Walking the Dog", "WTD", []), ("Tijs Joos", "TJS", ["Web"]), ("Bakkerij Dogger", "", []), ("Only Photo", "", ["Photo"])):
        book.create_contact({"display_name": name, "abbreviation": short, "project_categories": shows})
    monkeypatch.setattr(config, "load_config", lambda *_a: type("C", (), {"resolve_db_path": lambda self: tmp_path / "contacts.db"})())
    yield book
    from invoice_manager import contacts_resolver
    contacts_resolver.invalidate_cache()


def offered_clients(env):
    names = env.window.findChild(QObject, "newClients").property("names")
    return list(names.toVariant() if hasattr(names, "toVariant") else names)


def typed(env, text):
    for letter in text:
        QTest.keyClick(env.window, letter)
    QTest.qWait(30)


def test_the_client_comes_from_your_contacts(env, contacts):
    env.hub.select("WEB", False)
    env.hub.newProject()
    QTest.qWait(60)
    form, offered = env.hub.creation, lambda: offered_clients(env)
    typed(env, "dog")
    assert offered() == ["Bakkerij Dogger", "Walking the Dog"]
    key(env, Qt.Key_Down)
    key(env, Qt.Key_Tab)
    assert form.values["client"] == "Walking the Dog" and offered() == []
    typed(env, "Shop")                          # Tab went on to the project
    assert form.values["project"] == "Shop" and "_WTD_Shop" in form.preview
    named(env, "newClient").forceActiveFocus()
    form.set("client", "")
    key(env, Qt.Key_Down)
    assert offered() == ["Bakkerij Dogger", "Tijs Joos", "Walking the Dog"], "not the one that only shows in Photo"
    key(env, Qt.Key_Down)
    key(env, Qt.Key_Return)
    assert form.values["client"] == "Tijs Joos" and form.active


def test_a_new_client_is_kept_as_typed(env, contacts):
    env.hub.select("WEB", False)
    env.hub.newProject()
    QTest.qWait(60)
    typed(env, "Dog")
    key(env, Qt.Key_Escape)
    assert env.hub.creation.active, "Esc only closes the list"
    key(env, Qt.Key_Tab)
    typed(env, "Site")
    assert env.hub.creation.values["client"] == "Dog" and env.hub.creation.values["project"] == "Site"


def test_a_contact_made_since_the_last_project_is_there(env, contacts):
    env.hub.select("WEB", False)
    env.hub.newProject()
    env.hub.creation.cancel()
    contacts.create_contact({"display_name": "Fresh Client", "abbreviation": "FRC"})
    env.hub.newProject()
    assert env.hub.creation.clients("fresh") == ["Fresh Client"]
    env.hub.creation.set("client", "Fresh Client")
    assert "_FRC" in env.hub.creation.preview


@pytest.mark.parametrize("category", ["WEB", "PHYSICAL", "PHOTO"])
def test_personal_gives_the_client_back(env, category):
    env.hub.select(category, False)
    env.hub.newProject()
    QTest.qWait(60)
    form = env.hub.creation
    typed(env, "Zed")
    base = form.values["base"]
    key(env, Qt.Key_Tab)
    key(env, Qt.Key_Backtab, Qt.ShiftModifier)          # Personal, next to the client
    key(env, Qt.Key_Space)
    assert form.values["personal"] and form.values["client"] == "Personal" and not named(env, "newClient").isEnabled()
    key(env, Qt.Key_Space)
    assert not form.values["personal"] and form.values["client"] == "Zed" and form.values["base"] == base


def test_personal_gives_back_what_a_physical_project_was_for(env):
    env.hub.select("PHYSICAL", False)
    env.hub.newProject()
    form = env.hub.creation
    form.set("client", "Before")
    form.set("order", True)
    form.set("client", "Zed")
    form.set("personal", True)
    assert not form.values["order"] and form.values["base"].endswith("/_Personal")
    form.set("personal", False)
    assert form.values["order"] and form.values["client"] == "Zed" and form.values["base"].endswith("/Order")


def test_no_warnings_from_any_of_this(env):
    ours = [w for w in env.warnings if "DelegateModel::cancel" not in w]        # Qt's own, of a list that gets shorter
    assert ours == []
