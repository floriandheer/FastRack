"""Quick projects on the Sandbox page (qml_hub/sandbox.py, SandboxPage.qml), and the switch at the top of the sidebar."""
from datetime import datetime

from PySide6.QtCore import QUrl

from test_qml_hub import *          # noqa: F401,F403  (the env fixture and its helpers)
from test_qml_hub import clean, env, key, until  # noqa: F401
from test_qml_hub_more import click, items, named

for _name in [n for n in globals() if n.startswith("test_")]:       # only the ones below
    del globals()[_name]

TODAY = f"{datetime.now():%Y-%m-%d}"


@pytest.fixture
def box(env, monkeypatch):
    from qml_hub import sandbox
    env.hub.select("SANDBOX", False)
    env.hub.sandbox.setView("view_mode", "list")
    monkeypatch.setattr(sandbox, "open_path", lambda path: env.opened.append(str(path)) or True)
    yield env.hub.sandbox
    until(lambda: not env.hub.sandbox._looking)
    env.hub.sandbox._open.clear()
    for path in (env.work / "_Sandbox").iterdir():
        shutil.rmtree(path) if path.is_dir() else path.unlink()
    env.hub.sandbox.setView("view_mode", "list")
    env.hub.select("VISUAL", False)
    assert env.warnings == []


def row(box, name):
    return next(r for r in box.rows.rows if r["name"] == name)


def quick_one(env, box, name="Poster", files=("Poster_Foto.af", "photo.heic")):
    assert box.create(name, [])
    folder = Path(box.selected)
    for file in files:
        (folder / file).write_text("x")
    box.reload()
    until(lambda: row(box, name)["about"].startswith(f"{len(files)} file"))
    return folder


def test_ctrl_n_a_name_and_enter(env, box):
    key(env, Qt.Key_N, Qt.ControlModifier)
    field = named(env, "newQuick")
    until(lambda: field.property("activeFocus"))
    field.setProperty("text", "Poster")
    key(env, Qt.Key_Return)
    folder = env.work / "_Sandbox" / f"{TODAY}_Poster"
    assert folder.is_dir() and box.selected == str(folder) and field.property("text") == ""
    assert box.details["name"] == "Poster" and box.details["green"]["text"] == "Open folder"
    key(env, Qt.Key_R)
    assert env.opened == [str(folder)]
    assert not box.create(" / ", []), "a name without letters"


def test_the_green_button_goes_on_with_the_work_file(env, box):
    folder = quick_one(env, box)
    assert row(box, "Poster")["part"] == "QUICK PROJECTS" and row(box, "Poster")["doing"] == "Poster_Foto.af"
    assert box.details["green"]["text"] == "Continue Poster_Foto.af"
    assert [b["text"] for b in box.details["usual"]] == ["Open folder", "Make it a project\u2026", "Throw away\u2026"]
    box.do("green")
    assert env.opened == [str(folder / "Poster_Foto.af")]
    box.fold(str(folder), True)
    assert row(box, "photo.heic")["depth"] == 1


def test_other_folders_stay_folders(env, box):
    (env.work / "_Sandbox" / "Write").mkdir()
    quick_one(env, box)
    assert [(r["name"], r["part"]) for r in box.rows.rows] == [("Poster", "QUICK PROJECTS"), ("Write", "FILES AND FOLDERS")]
    box.select(str(env.work / "_Sandbox" / "Write"))
    assert [b["command"] for b in box.details["more"]] == ["open", "folder", "copy"]
    box.setView("view_mode", "grid")
    assert [r["name"] for r in box.rows.rows] == ["Poster", "Write"]


def test_dropped_files_wait_for_a_name_and_are_copied(env, box, tmp_path):
    desk = tmp_path / "Poster"
    desk.mkdir()
    (desk / "a.af").write_text("a")
    (desk / "b.jpg").write_text("b")
    page = env.window.property("page")
    page.take([QUrl.fromLocalFile(str(desk / "a.af")), QUrl.fromLocalFile(str(desk / "b.jpg"))])
    field = named(env, "newQuick")
    until(lambda: field.property("activeFocus"))
    assert "2 files" in field.property("placeholderText")
    field.setProperty("text", "Two")
    key(env, Qt.Key_Return)
    until(lambda: len(list((env.work / "_Sandbox" / f"{TODAY}_Two").iterdir())) == 2)
    page.take([QUrl.fromLocalFile(str(desk))])            # a folder has a name already
    until(lambda: (env.work / "_Sandbox" / f"{TODAY}_Poster" / "b.jpg").is_file())
    assert (desk / "a.af").is_file()
    until(lambda: row(box, "Poster")["about"].startswith("2 files"))


def test_throw_away_asks_first(env, box, monkeypatch):
    from qml_hub import sandbox
    gone = []
    monkeypatch.setattr(sandbox, "to_trash", lambda paths: [(gone.append(p), shutil.rmtree(p)) for p in paths] and [])
    folder = quick_one(env, box)
    env.answers.next = [1]
    box.do("away")
    assert folder.is_dir() and "2 files" in env.answers.asked[0][1]
    env.answers.next = [0]
    box.do("away")
    until(lambda: gone == [str(folder)] and box.selected == "" and not box.rows.rows)


def test_throw_away_that_fails_says_so(env, box, monkeypatch):
    from qml_hub import sandbox
    monkeypatch.setattr(sandbox, "to_trash", lambda paths: [(p, "it is open") for p in paths])
    folder = quick_one(env, box)
    env.answers.next = [0]
    box.do("away")
    until(lambda: "still there: it is open" in env.hub.lastLine)
    assert folder.is_dir() and box.selected == str(folder)


def test_make_it_a_project(env, box):
    folder = quick_one(env, box)
    asked = []
    env.hub._forms.auto = lambda spec: asked.append(spec) or ("save", spec["values"])
    try:
        box.do("real")
    finally:
        env.hub._forms.auto = None
    form = env.hub.creation
    assert asked[0]["values"] == {"category": "VISUAL"} and form.active and form.values["project"] == "Poster"
    form.set("client", "Acme")
    form.create()
    project = Path(env.tracker.selected_project["path"])
    until(lambda: (project / "From_Sandbox" / "Poster_Foto.af").is_file())
    assert not folder.exists() and env.hub.view == "projects"
    env.tracker.db.remove_synced_projects([env.tracker.selected_project["id"]])


def test_a_form_that_is_closed_leaves_it_alone(env, box):
    folder = quick_one(env, box)
    env.hub._forms.auto = lambda spec: ("save", spec["values"])
    try:
        box.do("real")
    finally:
        env.hub._forms.auto = None
    env.hub.creation.cancel()
    project = make(env, name="Other")
    QTest.qWait(150)
    assert folder.is_dir() and not (Path(project["path"]) / "From_Sandbox").exists()
    env.tracker.db.remove_synced_projects([project["id"]])


def test_ctrl_k_starts_one_from_anywhere(env, box):
    env.hub.select("AUDIO", False)
    find = env.hub.finder
    find.start()
    find.search("quick project")
    assert find.rows.rows[0]["name"] == "New quick project"
    find.run(0, False)
    assert env.hub.view == "sandbox"
    until(lambda: named(env, "newQuick").property("activeFocus"))


def test_the_filter_finds_them(env, box):
    quick_one(env, box)
    box.setFilter("poster")
    until(lambda: [r["name"] for r in box.rows.rows][:1] == ["Poster"])
    box.setFilter("")
