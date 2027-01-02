"""The page every tool gets, inside the hub and in a window of its own (qml_hub/frames.py, ToolFrame.qml), and the tools that have it."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from test_qml_hub import ROOT, Program, clean, env, key, make, tap, until  # noqa: F401 (fixtures)
from test_qml_hub_more import click, items, named


@pytest.fixture(autouse=True)
def fresh(env, monkeypatch):
    from qml_hub import frames, music_tools, photo_tools
    monkeypatch.setattr(frames.Frame, "TOO_SOON", 0)
    monkeypatch.setattr(music_tools.drive_sync, "default_bundle_dir", lambda: "")       # not the real drives of this computer
    monkeypatch.setattr(music_tools.drive_sync, "locate_bundle", lambda saved: saved)
    monkeypatch.setattr(photo_tools, "find_card_dcim", lambda: None)
    yield
    for frame in env.hub.frames.open_ones:
        frame.close()
    QTest.qWait(30)


def files(folder, **what):
    for name, size in what.items():
        path = Path(folder) / name.replace("__", "/").replace("_dot_", ".")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)


def opened(env, tool, name="Shoot"):
    project = make(env, "PHOTO", location=name, activity="walk")
    before = env.hub.frames.current
    env.tracker.runAction(project["id"], tool)
    frame = env.hub.frames.current
    assert frame is not None and frame is not before
    until(lambda: not frame.busy)
    QTest.qWait(60)
    return project, frame


def windows_tool(monkeypatch, key):
    """The ref of a tool that only Windows has in its list, also here."""
    from pipeline_categories import CATEGORIES
    from ui_pipeline_categories import PIPELINE_CATEGORIES, _script_entry
    name, spec = next((name, spec) for name, category in CATEGORIES.items()
                      for scripts in (category["category_scripts"], *(s["scripts"] for s in category["subtypes"].values())) for spec in scripts if spec["key"] == key)
    monkeypatch.setitem(PIPELINE_CATEGORIES[name.upper()]["scripts"], key, _script_entry(spec))
    return (name.upper(), None, key)


def words(env, name):
    return named(env, name).property("text")


@pytest.fixture
def card(tmp_path):
    dcim = tmp_path / "card" / "DCIM"
    files(dcim, a__DSC_1_dot_JPG=10, a__DSC_1_dot_NEF=1000, a__DSC_2_dot_NEF=2000, a__NIKON_dot_DSC=5)
    return dcim


def script(frame_or_program):
    """What the page started, run for real: its lines for the bar."""
    env = {**os.environ, "FASTRACK_JOB": "1", "PYTHONPATH": str(ROOT / "modules")}
    orders, hub = os.pipe()             # stays open: it ends when FastRack is gone
    done = subprocess.run(frame_or_program.command, env=env, stdin=orders, capture_output=True, text=True, encoding="utf-8", timeout=60)
    os.close(orders)
    os.close(hub)
    told = {}
    for line in done.stdout.split("\n"):
        if "\x1e" in line:
            told.update(json.loads(line.split("\x1e")[1]))
    return done.returncode, told, done.stderr + done.stdout[-1500:]


def test_import_from_a_card(env, card):
    project, frame = opened(env, "import_from_card")
    assert "No camera card found" in words(env, "toolEmpty") and not frame.can and words(env, "toolGo") == "Import"
    from qml_hub import photo_tools
    photo_tools.find_card_dcim = lambda: str(card)                      # you put it in
    frame._look_out()
    until(lambda: frame.rows.count == 2)
    QTest.qWait(50)
    assert words(env, "toolTitle") == "Import from card" and words(env, "toolGo") == "Import 2 shots"
    assert [(r["name"], r["about"], r["detail"]) for r in frame.rows.rows] == [("DSC_1", "JPG + RAW", "1.0 KB"), ("DSC_2", "RAW", "2.0 KB")]
    assert "2 new shots" in words(env, "toolSays") and str(card) in words(env, "toolSettled") and "everything stays" in words(env, "toolSettled")
    key(env, Qt.Key_Down)
    key(env, Qt.Key_Space)
    assert words(env, "toolGo") == "Import 1 shot" and words(env, "toolAll") == "1 of 2"
    assert "R: Import 1 shot" in env.window.property("keysHere")
    key(env, Qt.Key_R)
    [program] = Program.started
    assert words(env, "toolGo") == "Stop" and frame.running
    program.say(done=1, total=2, text="")
    assert words(env, "toolProgress") == "1 of 2"
    code, told, err = script(program)
    assert code == 0, err
    assert told["result"] == "1 shot imported (2 files)" and told["attention"] is False
    folder = Path(project["path"])
    assert (folder / "DSC_1.JPG").exists() and (folder / "RAW/DSC_1.NEF").exists() and not (folder / "RAW/DSC_2.NEF").exists()
    program.say(result=told["result"], attention=False)
    program.finish()
    until(lambda: not frame.busy and frame.rows.count == 1)
    assert words(env, "toolResult").endswith("1 shot imported (2 files)") and frame.tone == "good"
    assert words(env, "toolGo") == "Import"                              # what you left out stays left out
    assert "1 shot is in the project already" in words(env, "toolSays")
    assert env.warnings == []


def test_deleting_from_the_card_is_remembered_and_only_after_the_copy(env, card, monkeypatch):
    from qml_hub import photo_tools
    from shared_photo_import import load_delete_from_card, save_delete_from_card
    monkeypatch.setattr(photo_tools, "find_card_dcim", lambda: str(card))
    project, frame = opened(env, "import_from_card", "Emptying")
    click(env, named(env, "toolSettings"))
    click(env, items(env.window.contentItem(), lambda i: i.objectName() == "tool-delete" and i.property("text"))[0])
    until(lambda: not frame.busy)
    assert "deleted from the card" in words(env, "toolSettled") and not load_delete_from_card()
    frame.tick(frame.rows.rows[1]["key"])
    frame.go()
    assert load_delete_from_card()
    code, told, err = script(Program.started[0])
    assert code == 0 and told["result"] == "1 shot imported (2 files). 2 files deleted from the card", err
    assert sorted(p.name for p in card.rglob("*.*")) == ["DSC_2.NEF", "NIKON.DSC"]
    save_delete_from_card(False)


def test_a_new_project_imports_its_card_in_the_bar(env, card):
    from shared_photo_import import load_delete_from_card
    env.hub.select("VISUAL", False)
    project = make(env, "PHOTO", location="Fresh", activity="walk", importCard=True, importPath=str(card), deleteCard=False)
    folder = Path(project["path"])
    assert "Fresh" in folder.name and not env.hub.creation.active and not list(folder.rglob("*.JPG"))      # the form is closed already
    [program] = Program.started
    [job] = env.hub.jobs.running
    assert job.project == project["id"] and job.title == "Import from card" and not load_delete_from_card()
    env.hub.select("VISUAL", False)                                     # on with something else
    program.say(done=1, total=3, text="")
    assert job.running and job.words == "1 of 3"
    env.tracker.runAction(project["id"], "import_from_card")            # its page shows the same job
    assert env.hub.frames.current.running and len(Program.started) == 1
    code, told, err = script(program)
    assert code == 0 and told["result"] == "2 shots imported (3 files)" and not told["attention"], err
    assert (folder / "DSC_1.JPG").exists() and len(list((folder / "RAW").glob("*.NEF"))) == 2
    program.say(result=told["result"], attention=False)
    program.finish()
    assert job.state_ == "done" and env.answers.asked == [] and env.warnings == []


def test_a_new_project_with_an_empty_card_a_missing_one_or_none(env, card, tmp_path):
    (tmp_path / "empty").mkdir()
    make(env, "PHOTO", location="Empty", activity="walk", importCard=True, importPath=str(tmp_path / "empty"))
    code, told, _err = script(Program.started[-1])
    assert code == 0 and "There are no pictures" in told["result"] and told["attention"]
    for path, says in ((str(tmp_path / "gone"), "There is no card at"), ("", "No camera card found")):
        make(env, "PHOTO", location=f"Missing {len(path)}", activity="walk", importCard=True, importPath=path)
        code, told, _err = script(Program.started[-1])
        assert code == 1 and told["problem"].startswith(says)
    make(env, "PHOTO", location="Without", activity="walk", importCard=False, importPath=str(card))
    assert len(Program.started) == 3 and env.answers.asked == []


def test_raw_files_go_to_the_recycle_bin(env, tmp_path, monkeypatch):
    project = make(env, "PHOTO", location="Sorted", activity="walk")
    files(project["path"], A_dot_jpg=1, RAW__A_dot_NEF=5, RAW__B_dot_NEF=6, RAW__C_dot_NEF=7)
    env.tracker.runAction(project["id"], "raw_cleanup")
    frame = env.hub.frames.current
    until(lambda: not frame.busy)
    QTest.qWait(40)
    assert [r["name"] for r in frame.rows.rows] == ["B.NEF", "C.NEF"] and words(env, "toolGo") == "Delete 2 RAW files" and frame.removes
    frame.tick(frame.rows.rows[1]["key"])
    order = frame.order(frame.chosen)
    import PipelineScript_Photo_RawCleanup as tool
    gone, said = [], []
    monkeypatch.setattr(tool, "to_trash", lambda paths, progress=None: gone.extend(paths) or [])
    monkeypatch.setattr(tool.shared_job, "result", lambda text, attention=False: said.append((text, attention)))
    files(project["path"], B_dot_jpg=1)                                 # it got its picture back since
    assert tool.run_order(order) == 0 and gone == [] and said[0][1] and "1 left alone" in said[0][0]
    (Path(project["path"]) / "B.jpg").unlink()
    assert tool.run_order(order) == 0
    assert [Path(p).name for p in gone] == ["B.NEF"] and said[1] == (f"1 RAW file moved to the {tool.BIN}", False)


def test_a_shoot_without_any_jpg_chooses_nothing(env):
    project = make(env, "PHOTO", location="Only raw", activity="walk")
    files(project["path"], RAW__A_dot_NEF=5, RAW__B_dot_NEF=6)
    env.tracker.runAction(project["id"], "raw_cleanup")
    frame = env.hub.frames.current
    until(lambda: not frame.busy)
    assert frame.rows.count == 2 and frame.picked == 0 and not frame.can and frame.warns
    frame.go()
    assert Program.started == []
    key(env, Qt.Key_A, Qt.ControlModifier)
    assert frame.picked == 2


def test_rejected_photos_with_one_click(env):
    project = make(env, "PHOTO", location="Culled", activity="walk")
    folder = Path(project["path"])
    files(folder, A_dot_JPG=1, RAW__A_dot_NEF=5, B_dot_JPG=1, RAW__B_dot_NEF=5, C_dot_JPG=1, RAW__C_dot_NEF=5)
    red = lambda: [b for b in env.tracker.details["usual"] if b.get("removes")]
    env.tracker.refresh_progress()
    QTest.qWait(200)
    assert red() == []
    for name, stars in (("A", -1), ("B", 1), ("C", -1)):
        (folder / f"RAW/{name}.NEF.xmp").write_text(f'<rdf:Description xmp:Rating="{stars}"/>')
    env.tracker.refresh_progress()                                      # as when you come back from Darktable
    until(lambda: [b["text"] for b in red()] == ["Delete 2 rejected photos"])
    assert env.tracker.details["usual"][-1] == red()[0]
    env.tracker.runAction(project["id"], "delete_rejected")             # its page shows them
    frame = env.hub.frames.current
    until(lambda: not frame.busy)
    QTest.qWait(40)
    assert [r["name"] for r in frame.rows.rows] == ["A", "C"] and frame.removes and words(env, "toolGo") == "Delete 2 rejected photos"
    env.tracker.do("deleteRejected")
    env.tracker.do("deleteRejected")                                    # twice by accident
    assert len(Program.started) == 1 and red() == [] and frame.running
    command = Program.started[0].command
    assert json.loads(Path(command[-1]).read_text(encoding="utf-8"))["shots"] is None
    for name in ("A", "C"):
        for path in (folder / f"{name}.JPG", folder / f"RAW/{name}.NEF", folder / f"RAW/{name}.NEF.xmp"):
            path.unlink()
    Program.started[0].say(result="2 rejected photos moved", attention=False)
    Program.started[0].finish()
    until(lambda: not frame.busy and not frame.running)
    QTest.qWait(200)
    assert red() == [] and frame.rows.count == 0 and env.answers.asked == [] and env.warnings == []


def test_stop_and_a_job_that_fails(env, card, monkeypatch):
    from qml_hub import frames, photo_tools
    monkeypatch.setattr(photo_tools, "find_card_dcim", lambda: str(card))
    _project, frame = opened(env, "import_from_card", "Stopped")
    monkeypatch.setattr(frames.Frame, "TOO_SOON", 60)
    key(env, Qt.Key_R)
    key(env, Qt.Key_R)                                                  # twice by accident: not Stop
    assert frame.running and frame.job.state_ == "running"
    monkeypatch.setattr(frames.Frame, "TOO_SOON", 0)
    click(env, named(env, "toolGo"))
    until(lambda: not frame.running and not frame.busy)
    assert frame.tone == "warning" and words(env, "toolGo") == "Import 2 shots"
    frame.go()
    Program.started[-1].say(problem="The card is gone")
    Program.started[-1].finish(1)
    until(lambda: not frame.running)
    assert frame.tone == "error" and words(env, "toolResult").endswith("The card is gone")


def test_leaving_keeps_the_job_and_coming_back_finds_it(env, card, monkeypatch):
    from qml_hub import photo_tools
    monkeypatch.setattr(photo_tools, "find_card_dcim", lambda: str(card))
    project, frame = opened(env, "import_from_card", "Left")
    frame.go()
    key(env, Qt.Key_Escape)
    assert env.hub.frames.current is None and env.window.property("panel") == "content"
    assert len(env.hub.jobs.running) == 1
    env.tracker.runAction(project["id"], "import_from_card")
    again = env.hub.frames.current
    assert again is not frame and again.running
    env.hub.select("PHOTO", False)                                      # the page it was opened from
    assert env.hub.frames.current is None
    env.tracker.runAction(project["id"], "import_from_card")
    key(env, Qt.Key_V, Qt.ShiftModifier)
    assert env.hub.frames.current is None and env.hub.primary == "VISUAL"
    assert env.warnings == []


def windows():
    return [w for w in QGuiApplication.topLevelWindows() if w.objectName() == "toolWindow" and w.isVisible()]


def test_pop_out_and_back(env, card, monkeypatch):
    from qml_hub import photo_tools
    monkeypatch.setattr(photo_tools, "find_card_dcim", lambda: str(card))
    project, frame = opened(env, "import_from_card", "Popped")
    frame.tick(frame.rows.rows[0]["key"])
    key(env, Qt.Key_D, Qt.ControlModifier)
    QTest.qWait(60)
    assert env.hub.frames.current is None and len(windows()) == 1 and frame.popped
    env.tracker.runAction(project["id"], "import_from_card")            # the same one comes to the front
    assert env.hub.frames.current is None and len(windows()) == 1
    own = windows()[0]
    own.requestActivate()
    QTest.qWait(60)
    tap(own, Qt.Key_R)
    assert frame.running and frame.picked == 1
    frame.popOut()
    QTest.qWait(80)
    assert env.hub.frames.current is frame and not windows() and words(env, "toolGo") == "Stop"
    frame.popOut()
    QTest.qWait(60)
    windows()[0].close()
    QTest.qWait(60)
    assert not windows() and env.hub.frames.open_ones == [] and len(env.hub.jobs.running) == 1
    assert env.warnings == []


def test_a_popped_out_tool_stays_when_qml_cleans_up(env, card, monkeypatch):
    from qml_hub import photo_tools
    monkeypatch.setattr(photo_tools, "find_card_dcim", lambda: str(card))
    project, frame = opened(env, "import_from_card", "Stays")
    frame.popOut()
    env.hub.openSettings("")
    for _ in range(2):
        env.engine.collectGarbage()                                     # what Settings set off sooner or later
        QTest.qWait(60)
    assert len(windows()) == 1 and frame.popped
    env.tracker.runAction(project["id"], "import_from_card")
    assert len(windows()) == 1 and env.hub.frames.open_ones == [frame]
    windows()[0].close()
    QTest.qWait(60)
    env.engine.collectGarbage()
    assert not windows() and env.hub.frames.open_ones == [] and env.warnings == []
    env.tracker.runAction(project["id"], "import_from_card")            # closed by you: it opens in the hub again
    assert env.hub.frames.current is not None


def test_keys_that_belong_to_the_page_behind_wait(env):
    project, _frame = opened(env, "import_from_card", "Behind")
    starred = env.tracker.details["starred"]
    for k in (Qt.Key_F, Qt.Key_T, Qt.Key_Slash):
        key(env, k)
    assert env.tracker.details["starred"] == starred and env.hub.frames.current is not None
    key(env, Qt.Key_A)
    assert env.window.property("panel") in ("categories", "tools")
    key(env, Qt.Key_D)
    assert env.window.property("panel") == "content" and named(env, "toolList").hasActiveFocus()


def test_a_tool_without_a_window_says_in_the_bar_what_is_wrong(tmp_path):
    (tmp_path / "Shoot").mkdir()
    command = [sys.executable, str(ROOT / "modules/PipelineScript_Photo_OpenRootDarktable.py"), str(tmp_path / "Shoot")]
    code, told, _err = script(type("P", (), {"command": command}))
    assert code == 0 and told["attention"] and told["result"].startswith("There are no pictures directly in the project folder")


# ----- Traktor Drive Sync

XML = """<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict><key>Music Folder</key><string>file://localhost/C:/DJ/</string><key>Tracks</key><dict><key>1</key><dict>
<key>Location</key><string>file://localhost/C:/DJ/One.flac</string></dict></dict></dict></plist>"""


@pytest.fixture
def dj(env, tmp_path):
    """A computer with music, and an empty drive. .page() opens the tool as its gear in the Tools list does."""
    from types import SimpleNamespace

    from qml_hub.music_tools import drive_sync
    files(tmp_path / "pc", One_dot_flac=3000, Two_dot_flac=2000)
    (tmp_path / "pc.xml").write_text(XML)
    (tmp_path / "drive").mkdir()
    drive = tmp_path / "drive" / "DJ Transfer"
    settings = lambda: drive_sync.ConfigManager().settings
    drive_sync.ConfigManager().update_settings(
        mode_locked=False, last_mode="export", export_library=str(tmp_path / "pc"), export_xml=str(tmp_path / "pc.xml"), export_bundle=str(drive),
        export_playlists=False, export_prune=False, import_bundle=str(drive), import_library=str(tmp_path / "laptop"),
        import_xml=str(tmp_path / "laptop.xml"), import_review=False)

    def tool():
        return next(i for i, t in enumerate(env.hub.tools) if t["key"] == "traktor_drive_sync")

    def page():
        env.hub.select("AUDIO", False)
        env.hub.refreshTools()
        env.hub.runTool(tool(), True)
        frame = env.hub.frames.current
        ready(frame)
        return frame

    def ready(frame):
        until(lambda: not frame.busy)
        QTest.qWait(50)
    yield SimpleNamespace(folder=tmp_path, drive=drive, settings=settings, tool=tool, page=page, ready=ready)
    Path(drive_sync.CONFIG_FILE).unlink(missing_ok=True)


def finish(frame, told):
    Program.started[-1].say(result=told["result"], attention=told["attention"])
    Program.started[-1].finish()
    until(lambda: not frame.running and not frame.busy)
    QTest.qWait(40)


def test_music_to_a_drive_and_onto_the_laptop(env, dj):
    frame = dj.page()
    assert words(env, "toolTitle") == "Traktor Drive Sync" and words(env, "toolGo") == "Export 2 songs"
    assert "2 songs to copy, 5.0 KB" in words(env, "toolSays") and str(dj.drive) in words(env, "toolSettled")
    assert named(env, "toolAll") is None and "Space" not in env.window.property("keysHere")
    key(env, Qt.Key_Space)
    key(env, Qt.Key_A, Qt.ControlModifier)
    assert frame.picked == 2, "it's all or nothing"
    key(env, Qt.Key_R)
    code, told, err = script(Program.started[0])
    assert code == 0 and told["result"] == "2 copied", err
    finish(frame, told)
    assert "All 2 songs are on the drive already" in words(env, "toolEmpty") and words(env, "toolGo") == "Export the playlists" and frame.can
    key(env, Qt.Key_Right)
    dj.ready(frame)
    assert dj.settings().last_mode == "import" and env.hub.tools[dj.tool()]["mode"] == "import", "one click on its name does the same"
    assert words(env, "toolGo") == "Import 2 songs" and words(env, "toolSays").startswith("From ")
    frame.go()
    code, told, err = script(Program.started[1])
    assert code == 0 and told["result"] == "2 copied", err
    assert (dj.folder / "laptop/One.flac").stat().st_size == 3000 and "/laptop/One.flac" in (dj.folder / "laptop.xml").read_text()
    finish(frame, told)
    assert words(env, "toolGo") == "Import the playlists" and env.warnings == []


def test_what_is_deleted_from_the_drive_is_in_the_list(env, dj):
    files(dj.drive / "DJ Library", One_dot_flac=3000, Gone_dot_flac=1)
    os.utime(dj.drive / "DJ Library/One.flac")
    frame = dj.page()
    assert words(env, "toolGo") == "Export 1 song" and [r["name"] for r in frame.rows.rows] == ["Two.flac"]
    frame.put("export_prune", True)
    dj.ready(frame)
    assert dj.settings().export_prune, "a setting is saved at once"
    assert [(r["name"], r["about"]) for r in frame.rows.rows] == [("Gone.flac", "deleted from the drive"), ("Two.flac", "new")]
    assert words(env, "toolGo") == "Export 1 song, delete 1"
    (dj.folder / "pc/Two.flac").unlink()
    frame.refresh()
    dj.ready(frame)
    assert words(env, "toolGo") == "Delete 1 song from the drive" and frame.removes
    (dj.folder / "pc/One.flac").unlink()                                # an empty library is a mistake, not a wish
    frame.go()
    code, told, _err = script(Program.started[0])
    assert code == 1 and len(list((dj.drive / "DJ Library").iterdir())) == 2


def test_the_switch_in_the_tools_list_and_the_page_are_one(env, dj):
    frame = dj.page()
    env.hub.setMode(dj.tool(), "import")
    dj.ready(frame)
    assert frame.now["side"] == "import" and "No music from another computer" in words(env, "toolEmpty") and not frame.can
    frame.put("mode_locked", True)
    dj.ready(frame)
    assert env.hub.tools[dj.tool()]["locked"]
    frame.put("side", "export")
    dj.ready(frame)
    assert frame.can and dj.settings().last_mode == "import", "locked: one click stays what it was"
    key(env, Qt.Key_R)
    assert script(Program.started[0])[1]["result"] == "2 copied"


def test_without_the_drive_it_waits(env, dj):
    (dj.folder / "drive").rename(dj.folder / "unplugged")
    frame = dj.page()
    assert "Connect the drive" in words(env, "toolEmpty") and not frame.can and words(env, "toolGo") == "Export"
    (dj.folder / "unplugged").rename(dj.folder / "drive")
    frame._look_out()
    until(lambda: frame.rows.count == 2)
    assert words(env, "toolGo") == "Export 2 songs"


def test_one_click_shows_on_its_open_page(env, dj):
    frame = dj.page()
    frame.popOut()
    env.hub.runTool(dj.tool(), False)
    assert len(Program.started) == 1 and Program.started[0].command[-1] == "--auto-run"
    assert frame.running and frame.green == "Stop"
    finish(frame, {"result": "2 copied", "attention": False})
    assert frame.result == "2 copied"
    assert env.warnings == []


SHARP = '''
import sys
import fastrack_hub
from PySide6.QtTest import QTest
from PySide6.QtGui import QImage
from qml_hub import glyphs
draw, asked = glyphs.Glyphs.requestImage, []
def request(self, name, size, requested):
    asked.append(requested.width())
    return draw(self, name, size, requested) if requested.width() < 1000 else QImage(1, 1, QImage.Format_ARGB32)
glyphs.Glyphs.requestImage = request
app, engine, window, hub = fastrack_hub.create(live=False)
window.show()
hub.frames.open(("DATA", None, "global_cleanup"))
QTest.qWait(400)
print("largest", max(asked), flush=True)
import os
os._exit(0)
'''


def test_the_icon_on_a_sharp_screen(tmp_path):
    """At 200% the layout and the icon kept asking each other for more, until the memory was full."""
    env = {**os.environ, "QT_SCALE_FACTOR": "2", "FASTRACK_APPDATA": str(tmp_path), "PYTHONPATH": os.pathsep.join([str(ROOT), str(ROOT / "modules")])}
    done = subprocess.run([sys.executable, "-X", "utf8", "-c", SHARP], env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert "largest" in done.stdout, done.stderr
    assert int(done.stdout.split("largest")[1]) < 200
