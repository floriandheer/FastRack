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
    from qml_hub import frames, photo_tools
    monkeypatch.setattr(frames.Frame, "TOO_SOON", 0)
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
