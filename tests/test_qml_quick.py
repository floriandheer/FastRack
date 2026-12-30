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
    env.hub.sandbox.setPlace("")
    env.hub.sandbox.setView("view_mode", "list")
    monkeypatch.setattr(sandbox, "open_path", lambda path: env.opened.append(str(path)) or True)
    yield env.hub.sandbox
    until(lambda: not env.hub.sandbox._looking)
    env.hub.sandbox._open.clear()
    env.hub.sandbox.setPlace("")
    for folder in ("_Sandbox", "Visual/_Sandbox", "Audio/_Sandbox"):
        for path in (env.work / folder).iterdir() if (env.work / folder).is_dir() else ():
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
    assert [b["text"] for b in box.details["usual"]] == ["Open folder", "Make it a project\u2026", "Move to\u2026", "Throw away\u2026"]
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


def test_the_plus_copies_a_folder_you_choose(env, box, tmp_path, monkeypatch):
    from tkinter import filedialog
    desk = tmp_path / "Poster"
    desk.mkdir()
    (desk / "a.af").write_text("a")
    asked, answers = [], ["", str(desk), str(desk), str(desk)]
    monkeypatch.setattr(filedialog, "askdirectory", lambda **options: asked.append(options["initialdir"]) or answers.pop(0))
    plus, field, sandbox = named(env, "pickFolder"), named(env, "newQuick"), env.work / "_Sandbox"
    click(env, plus)
    assert len(asked) == 1 and not box.rows.rows, "closed without a choice"
    click(env, plus)
    until(lambda: (sandbox / f"{TODAY}_Poster" / "a.af").is_file())
    field.setProperty("text", "Other")
    click(env, plus)                                      # the name that was typed
    until(lambda: (sandbox / f"{TODAY}_Other" / "a.af").is_file())
    assert asked[2] == str(tmp_path) and field.property("text") == "" and (desk / "a.af").is_file()
    env.window.property("page").setProperty("waiting", [str(desk / "a.af")])
    click(env, plus)                                      # next to files that wait for a name
    until(lambda: field.property("activeFocus"))
    assert "2 files" in field.property("placeholderText")
    env.window.property("page").setProperty("waiting", [])
    until(lambda: not box._looking)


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


# ----- the sandbox of a category

def test_from_a_category_to_its_own_sandbox(env, box):
    # From a page of no category: the one you were in before that, as your project comes along.
    for here, place in (("VISUAL", "VISUAL"), ("OVERVIEW", "VISUAL"), ("AUDIO", "AUDIO"), ("DATA", "AUDIO")):
        env.hub.select(here, False)
        env.hub.select("SANDBOX", False)
        assert box.place == place, here
    env.hub.select("VISUAL", False)
    env.hub.select("SANDBOX", False)
    assert box.create("Try out", [])
    assert Path(box.selected).parent == env.work / "Visual" / "_Sandbox"
    env.hub.openCategoryFolder()
    assert env.opened[-1] == str(env.work / "Visual" / "_Sandbox")
    env.hub.select("SANDBOX", False)            # a press on it again: the general one
    assert box.place == ""
    until(lambda: {p["key"]: p["count"] for p in box.places}["VISUAL"] == 1)
    QTest.qWait(50)
    click(env, named(env, "segment-VISUAL"))
    assert box.place == "VISUAL" and [r["name"] for r in box.rows.rows] == ["Try out"]


def test_move_to_the_sandbox_of_a_category_and_make_it_real_from_there(env, box):
    folder = quick_one(env, box)
    box.saveTags("gift")
    asked = []
    env.hub._forms.auto = lambda spec: asked.append(spec) or ("save", spec["values"])
    try:
        box.do("move")
        there = env.work / "Visual" / "_Sandbox" / folder.name
        until(lambda: box.place == "VISUAL" and box.selected == str(there))
        assert not folder.exists() and (there / "Poster_Foto.af").is_file() and box.details["tags"] == "gift"
        assert "GENERAL" not in [c["value"] for c in asked[0]["fields"][0]["choices"]], "it is there already"
        box.do("real")
        assert len(asked) == 1, "its sandbox says which category"
    finally:
        env.hub._forms.auto = None
    assert env.hub.creation.active and env.hub.creation.values["project"] == "Poster"


def test_a_move_is_followed_when_the_list_is_read_halfway(env, box, monkeypatch):
    import quick_projects
    folder, real, moved = quick_one(env, box), quick_projects.move_to, []

    def slow(*a):
        moved.append(real(*a))
        time.sleep(0.2)
        return moved[0]
    monkeypatch.setattr(quick_projects, "move_to", slow)
    env.hub._forms.auto = lambda spec: ("save", spec["values"])
    try:
        box.do("move")
    finally:
        env.hub._forms.auto = None
    until(lambda: moved)
    box.refresh()
    assert box.selected == "" and not folder.exists()
    until(lambda: box.place == "VISUAL" and box.selected == moved[0])


def test_moving_that_fails_leaves_it_there(env, box, monkeypatch):
    import quick_projects
    folder = quick_one(env, box)

    def refuse(*_a):
        raise PermissionError(13, "in use")
    monkeypatch.setattr(quick_projects.os, "rename", refuse)
    env.hub._forms.auto = lambda spec: ("save", spec["values"])
    try:
        box.do("move")
    finally:
        env.hub._forms.auto = None
    until(lambda: "still where it was" in env.hub.lastLine)
    assert folder.is_dir() and box.place == "" and box.selected == str(folder)


def test_a_real_project_in_a_sandbox(env, box):
    project = make(env, name="Try", sandbox=True)
    env.hub.select("SANDBOX", False)
    assert box.place == "VISUAL" and Path(box.selected).name == Path(project["path"]).name       # it was selected
    assert row(box, "Try")["part"] == "PROJECTS"
    assert "away" not in [b["command"] for b in box.details["more"]] and box.details["name"] == "Try"
    env.answers.next = [0, 0]
    box.do("promote")
    moved = env.tracker.db.get_project_by_id(project["id"])
    assert "_Sandbox" not in moved["path"] and Path(moved["path"]).is_dir() and env.hub.view == "projects"
    env.tracker.db.remove_synced_projects([project["id"]])
