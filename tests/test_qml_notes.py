"""The box for notes at the bottom of the panel (NoteBox.qml), for a project and for a sandbox file."""
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtTest import QTest

from test_qml_hub import clean, env, key, make, until          # noqa: F401 (fixtures; puts modules/ on the path)
from test_qml_hub_more import click, named
import shared_notes


def area(env, box="projectNote"):
    env.window.grabWindow()
    return env.window.findChild(QObject, box).findChild(QObject, "noteArea")


def ready(env, box="projectNote"):
    note = lambda: env.window.findChild(QObject, box)
    until(lambda: note() and note().property("shown") and note().property("shown") == note().property("target"))
    return area(env, box)


@pytest.fixture(autouse=True)
def keys_back(env):
    yield
    env.window.metaObject().invokeMethod(env.window, "home")       # as every click outside the box does


def write(env, words):
    for letter in words:
        QTest.keyClick(env.window, Qt.Key_Return if letter == "\n" else letter)
    QTest.qWait(30)


def file_of(project):
    return shared_notes.project_note_path(project["path"])


def test_typed_with_the_keys_and_saved_in_the_projects_folder(env):
    project = make(env, name="Noted")
    box = ready(env)
    key(env, Qt.Key_N)
    assert box.property("activeFocus")
    write(env, "call ")
    QTest.keyClick(env.window, Qt.Key_B, Qt.ControlModifier)
    write(env, "today")
    assert box.property("text") == "call **today**"
    until(lambda: file_of(project).is_file())
    assert file_of(project).read_text() == "call **today**\n"
    write(env, "!")
    QTest.keyClick(env.window, Qt.Key_Escape)                   # leaving the box saves, and the keys work again
    assert not box.property("activeFocus") and file_of(project).read_text() == "call **today!**\n"
    assert env.tracker.details["noteFile"] == str(file_of(project))
    assert "log" not in [r["command"] for r in env.tracker.details["more"]]


def test_each_project_has_its_own(env):
    first = make(env, name="First")
    second = make(env, name="Second")
    env.tracker.choose(first["id"], "")
    ready(env)
    key(env, Qt.Key_N)
    write(env, "of the first")
    env.tracker.choose(second["id"], "")                        # before it was saved
    QTest.qWait(50)
    assert ready(env).property("text") == ""
    assert file_of(first).read_text() == "of the first\n" and not file_of(second).exists()
    env.tracker.choose(first["id"], "")
    until(lambda: area(env).property("text") == "of the first")


def test_what_was_filled_in_with_the_form_shows_and_another_program_can_write(env):
    project = make(env, name="Made with notes")
    row = env.tracker.db.get_project_by_id(project["id"])
    row["notes"] = "from the form"
    env.tracker._show(row)
    until(lambda: area(env).property("text") == "from the form")
    assert not file_of(project).exists() and env.tracker.details["noteFile"] == ""
    file_of(project).write_text("from Notepad\n")
    env.tracker.refresh_progress()
    until(lambda: area(env).property("text") == "from Notepad")


def test_a_note_goes_along_when_a_project_moves(env):
    project = dict(make(env, name="Moving"))
    ready(env)
    key(env, Qt.Key_N)
    write(env, "keep me")
    env.answers.next = [0, 0]
    env.tracker.do("archive")
    moved = env.tracker.db.get_project_by_id(project["id"])
    assert moved["path"] != project["path"] and file_of(moved).read_text() == "keep me\n" and not Path(project["path"]).exists()


def test_the_buttons_and_the_boxes_to_tick(env):
    make(env, name="Buttons")
    box = ready(env)
    click(env, named(env, "note-task"))
    write(env, "one\ntwo\n\n")
    assert box.property("text") == "- [ ] one\n- [ ] two\n"
    at = box.mapToScene(box.positionToRectangle(3).center())
    QTest.mouseClick(env.window, Qt.LeftButton, Qt.NoModifier, QPoint(int(at.x()), int(at.y())))
    assert box.property("text").startswith("- [x] one")
    QTest.keyClick(env.window, Qt.Key_Z, Qt.ControlModifier)
    assert box.property("text").startswith("- [ ] one")
    until(lambda: named(env, "note-task").property("on"))


def press_at(env, x, y):
    QTest.mouseClick(env.window, Qt.LeftButton, Qt.NoModifier, QPoint(int(x), int(y)))
    QTest.qWait(30)


def test_a_click_on_a_link_opens_it(env, monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", lambda address: opened.append(address) or True)
    project = make(env, name="Linked")
    text = "see www.a.be\n[the site](https://b.com/long/way/to/it) too\n- [ ] me@x.com"
    file_of(project).write_text(text + "\n")
    env.tracker.refresh_progress()
    until(lambda: area(env).property("text") == text)
    box = ready(env)

    def place(word, along=2):
        rect = box.positionToRectangle(text.index(word) + along)
        return box.mapToScene(rect.center())

    for word, address in (("www", "https://www.a.be"), ("the site", "https://b.com/long/way/to/it"), ("me@", "mailto:me@x.com")):
        at = place(word)
        press_at(env, at.x() + 1, at.y())
        assert opened.pop() == address and not opened, word
    env.window.metaObject().invokeMethod(env.window, "home")
    QTest.qWait(30)
    for at in (place("see", 1), place("too", 1), place("www.a.be", 8) + QPoint(40, 0)):        # the words around it, and right of the line
        press_at(env, at.x(), at.y())
    assert opened == [] and box.property("activeFocus") and box.property("text") == text
    at = place("[ ]", 1)
    press_at(env, at.x(), at.y())
    assert opened == [] and box.property("text").endswith("- [x] me@x.com")
    at = place("www")
    QTest.mouseMove(env.window, QPoint(int(at.x()) + 1, int(at.y())))
    until(lambda: env.hub.hint == "https://www.a.be")
    QTest.mouseMove(env.window, QPoint(5, 5))
    until(lambda: env.hub.hint == "")


def test_a_click_on_a_folder_opens_it(env, monkeypatch, tmp_path):
    import qml_hub.notes as there
    opened = []
    monkeypatch.setattr(there, "open_path", lambda path: opened.append(("open", path)) or True)
    monkeypatch.setattr(there, "reveal_path", lambda path: opened.append(("show", path)) or True)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    (tmp_path / "My rig").mkdir()
    (tmp_path / "My rig" / "run.bat").write_text("")
    project = make(env, name="Foldered")
    text = "~/My rig is where it is\n~/My rig/run.bat\n~/gone"
    file_of(project).write_text(text + "\n")
    env.tracker.refresh_progress()
    until(lambda: area(env).property("text") == text)
    box = ready(env)
    for at, expected in ((3, ("open", "My rig")), (28, ("show", "My rig/run.bat"))):
        spot = box.mapToScene(box.positionToRectangle(at).center())
        press_at(env, spot.x() + 1, spot.y())
        until(lambda: opened)
        how, path = opened.pop()
        assert (how, Path(path)) == (expected[0], tmp_path / expected[1])
    assert there.find_folder("~/gone") == ("", "~/gone")
    monkeypatch.setattr(there.shared_nas, "_answers", lambda host, port: False)
    assert there.find_folder(r"\\NAS\music") == ("", r"\\NAS\music")
    monkeypatch.setattr(there.shared_nas, "_answers", lambda host, port: True)
    assert there.find_folder(r"\\NAS")[0] == "nas"


def test_a_click_next_to_the_box_leaves_it(env):
    project = make(env, name="Left")
    box, note = ready(env), env.window.findChild(QObject, "projectNote")
    corner = note.mapToScene(note.boundingRect().topLeft())
    search = env.window.findChild(QObject, "search")
    at = search.mapToScene(search.boundingRect().center())
    places = {"the panel": (corner.x() + 100, corner.y() - 40), "the page": (corner.x() - 300, corner.y()),
              "the header": (250, 24), "the bar at the bottom": (700, env.window.height() - 5), "a field": (at.x(), at.y())}
    for name, (x, y) in places.items():
        key(env, Qt.Key_N)
        assert box.property("activeFocus"), name
        write(env, "x")
        press_at(env, x, y)
        assert not box.property("activeFocus"), name
        assert file_of(project).read_text().strip() == box.property("text"), name       # and it is saved
    assert search.property("activeFocus")                       # what was clicked gets the keys
    QTest.keyClick(env.window, Qt.Key_Escape)
    key(env, Qt.Key_N)
    click(env, named(env, "note-bold"))                         # its own buttons don't
    assert box.property("activeFocus")
    middle = box.mapToScene(box.boundingRect().center())
    press_at(env, middle.x(), middle.y())
    assert box.property("activeFocus")


def test_a_sandbox_file_has_the_same_box(env):
    file = env.work / "_Sandbox" / "idea.txt"
    file.write_text("one")
    env.hub.select("SANDBOX", False)
    env.hub.sandbox.reload()
    env.hub.sandbox.select(str(file))
    box = ready(env, "sandboxNote")
    key(env, Qt.Key_N)
    write(env, "later")
    QTest.keyClick(env.window, Qt.Key_S, Qt.ControlModifier)
    assert (file.parent / "idea.note.txt").read_text() == "later\n" and box.property("activeFocus")
    press_at(env, 700, 500)
    assert not box.property("activeFocus")
    env.hub.sandbox.select("")


def test_a_sandbox_note_goes_along_with_its_quick_project(env):
    folder = env.work / "_Sandbox" / "2026-12-29_Trip"
    folder.mkdir()
    (folder / "plan.txt").write_text("one")
    env.hub.select("SANDBOX", False)
    box = env.hub.sandbox
    box.reload()
    box.select(str(folder / "plan.txt"))
    ready(env, "sandboxNote")
    key(env, Qt.Key_N)
    write(env, "bring a coat")
    box.do("copy")                              # any button saves first, so that a move takes the note along
    assert (folder / "plan.note.txt").read_text() == "bring a coat\n"
    box.select("")


def test_nothing_was_said_by_qt(env):
    assert env.warnings == []
