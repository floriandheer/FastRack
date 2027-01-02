"""The pages of the tools that look after the computer (qml_hub/computer_tools.py)."""
import os
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from test_qml_frames import files, fresh, windows_tool, words  # noqa: F401 (fresh: a fixture)
from test_qml_hub import Program, clean, env  # noqa: F401 (fixtures)
from test_qml_hub_more import click, named
from test_qml_more_tools import settled, shown

import data_dates


@pytest.fixture
def bar(monkeypatch):
    """What a tool tells the bar when it is run in this process."""
    import shared_job
    told = {}
    monkeypatch.setattr(shared_job, "result", lambda text, attention=False: told.update(text=text, attention=attention))
    monkeypatch.setattr(shared_job, "problem", lambda text: told.update(problem=text))
    return told


def names(folder):
    return sorted(Path(p).relative_to(folder).as_posix() for p in Path(folder).rglob("*"))


# ----- Global Cleanup

@pytest.fixture
def cleaner(env, tmp_path, monkeypatch):
    from qml_hub import computer_tools
    monkeypatch.setattr(computer_tools.GlobalCleanup, "_last", {})
    monkeypatch.setattr(computer_tools.cleanup, "to_trash", lambda paths, progress=None: [None for p in paths if os.remove(p)])
    monkeypatch.setattr(computer_tools.cleanup, "default_temp_dir", lambda: str(tmp_path / "tmp"))
    return computer_tools.cleanup


def test_empty_folders_go_but_not_those_of_git(env, cleaner, tmp_path, bar):
    mess = tmp_path / "mess"
    files(mess, keep__note_dot_txt=1)
    for folder in ("empty/inside/deeper", "keep/also", ".git/refs/tags", "keep/linked"):
        (mess / folder).mkdir(parents=True)
    frame = shown(env, ("DATA", None, "global_cleanup"))
    assert words(env, "toolTitle") == "Global Cleanup" and "Drop one or more folders here" in words(env, "toolEmpty")
    frame.take([str(mess)])
    settled(frame)
    assert [r["name"].replace(os.sep, "/") for r in frame.rows.rows] == ["empty", "keep/also", "keep/linked"]
    frame.tick(str(mess / "keep/linked"))
    assert words(env, "toolGo") == "Delete 2 empty folders" and frame.removes
    (mess / "empty/inside/new.txt").write_text("since you looked")
    assert cleaner.run_order(**frame.order(frame.chosen)) == 0
    assert bar["text"] == "1 empty folder deleted" and (mess / "empty/inside/new.txt").exists() and (mess / "keep/linked").exists() and not (mess / "keep/also").exists()


def test_folders_in_folders(env, cleaner, tmp_path, bar):
    mess = tmp_path / "mess"
    files(mess, a__x__y__x__deep_dot_txt=1, b__one__fine_dot_txt=1, c__p__q__r__s_dot_txt=1)
    frame = shown(env, ("DATA", None, "global_cleanup"))
    frame.take([str(mess)])
    settled(frame)
    assert "There are no empty folders" in words(env, "toolEmpty")
    frame.put("side", "nested")
    settled(frame)
    assert [r["name"] for r in frame.rows.rows] == ["a", "c"] and words(env, "toolGo") == "Make 2 folders flatter"
    assert cleaner.run_order(**frame.order(frame.chosen)) == 0 and bar["text"] == "2 folders made flatter"
    assert names(mess) == ["a", "a/x", "a/x/deep.txt", "b", "b/one", "b/one/fine.txt", "c", "c/r", "c/r/s.txt"]


def test_leftovers_and_old_temporary_files(env, cleaner, tmp_path, bar):
    mess, tmp = tmp_path / "mess", tmp_path / "tmp"
    files(mess, Thumbs_dot_db=1, sub__old_dot_bak=1, sub__good_dot_txt=1)
    (mess / ".DS_Store").write_text("x")
    files(tmp, app__a_dot_tmp=10, app__b_dot_tmp=10, new_dot_tmp=1, one_dot_log=5)
    for name in ("app/a.tmp", "app/b.tmp", "one.log"):
        os.utime(tmp / name, (1e9, 1e9))
    frame = shown(env, ("DATA", None, "global_cleanup"))
    frame.take([str(mess)])
    frame.put("side", "files")
    settled(frame)
    assert words(env, "toolGo") == "Delete 2 files"
    frame.put("extensions", "bak")
    settled(frame)
    assert words(env, "toolGo") == "Delete 3 files"
    assert cleaner.run_order(**frame.order(frame.chosen)) == 0 and names(mess) == ["sub", "sub/good.txt"]
    frame.put("side", "temp")
    settled(frame)
    assert [(r["name"], r["about"], r["detail"]) for r in frame.rows.rows] == [("app", "2 files", "20 bytes"), ("one.log", "", "5 bytes")]
    assert words(env, "toolGo") == "Delete the old files" and words(env, "toolSettled") == str(tmp)
    assert named(env, "tool-days") is not None and named(env, "toolSettings") is None
    frame.tick("one.log")
    assert cleaner.run_order(**frame.order(frame.chosen)) == 0 and bar["text"] == "2 files deleted" and names(tmp) == ["new.tmp", "one.log"]


def dragged(env, *paths, let_go=True):
    """Paths from Explorer or Finder, over the middle of the window."""
    from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDropEvent
    from PySide6.QtWidgets import QApplication
    mime, at = QMimeData(), QPoint(env.window.width() * 2 // 3, env.window.height() // 2)
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    enter = QDragEnterEvent(at, Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(env.window, enter)
    if let_go:
        QApplication.sendEvent(env.window, QDropEvent(QPointF(at), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    return mime


def test_folders_dropped_on_the_page(env, cleaner, tmp_path, bar):
    one, two, more = tmp_path / "one", tmp_path / "two; too", tmp_path / "more" / "one"
    files(one, Thumbs_dot_db=1, sub__Thumbs_dot_db=1)
    files(two, Thumbs_dot_db=1)
    for folder in (one / "bare", two / "bare", more / "bare", tmp_path / "tmp"):
        folder.mkdir(parents=True)
    frame = shown(env, ("DATA", None, "global_cleanup"))

    def listed():
        settled(frame)
        return [r["name"].replace(os.sep, "/") for r in frame.rows.rows]
    dragged(env, one / "Thumbs.db")
    assert frame.values["folders"] == []                     # a file is not a folder
    dragged(env, one, two, one / "sub", one / "Thumbs.db")
    assert listed() == ["one/bare", "two; too/bare"] and [l[1] for l in frame.labels] == ["one", "two; too"]
    click(env, named(env, "toolLabelOff"))                  # of the last one
    assert listed() == ["bare"] and [l[1] for l in frame.labels] == ["one"] and two.exists()
    dragged(env, one, two)
    settled(frame)
    frame.put("side", "files")
    assert listed() == ["one/Thumbs.db", "one/sub/Thumbs.db", "two; too/Thumbs.db"]        # what is in "sub" only once
    assert cleaner.run_order(**frame.order(frame.chosen)) == 0 and bar["text"] == "3 files deleted"
    frame.put("side", "temp")
    settled(frame)
    assert frame.labels == []                                # they are not what it cleans on this side
    dragged(env, one, more)
    assert frame.values["side"] == "empty"
    assert [Path(name) for name in listed()] == [one / "bare", one / "sub", more / "bare"]   # the same name twice: in full
    dragged(env, two)
    assert listed() == ["bare"] and frame.chosen == [str(two / "bare")]
    assert cleaner.run_order(**frame.order(frame.chosen)) == 0 and not (two / "bare").exists() and (one / "bare").exists()
    dragged(env, two)
    assert listed() == [] and two.exists()


# ----- Sync to Cloud

RCLONE = '''
import sys
args = sys.argv[1:]
print("ran", args, file=open({log!r}, "a"))
if args[0] == "version":
    print("rclone v1.68.0")
elif "--dry-run" in args:
    print("2026/01/01 10:00:00 NOTICE: New song.flac: Skipped copy as --dry-run is set (size 30Mi)")
    if args[0] == "sync":
        print("2026/01/01 10:00:00 NOTICE: Old.flac: Skipped delete as --dry-run is set (size 9Mi)")
else:
    print("2026/01/01 10:00:00 INFO  : New song.flac: Copied (new)")
    if args[0] == "sync":
        print("2026/01/01 10:00:00 INFO  : Old.flac: Deleted")
    print("Transferred:            1 / 1, 100%")
'''


@pytest.mark.skipif(sys.platform == "win32", reason="the made-up rclone is a script")
def test_music_to_the_cloud(env, tmp_path, monkeypatch, bar):
    from qml_hub import computer_tools
    log, program = tmp_path / "log", tmp_path / "rclone"
    (tmp_path / "code.py").write_text(RCLONE.format(log=str(log)))
    program.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{tmp_path / "code.py"}" "$@"\n')
    program.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    files(tmp_path / "Music", a_dot_flac=1)
    computer_tools.cloud.ConfigManager().update_settings(source_path=str(tmp_path / "Music"), dest_remote="onedrive:_Music", delete_excluded=False)
    try:
        frame = shown(env, ("DATA", None, "backup_musicbee"))
        assert words(env, "toolTitle") == "Sync to Cloud" and words(env, "toolGo") == "Back up" and frame.can and "deletes nothing" in words(env, "toolSettled")
        assert "dry-run" not in log.read_text()
        click(env, named(env, "toolAlso-look"))
        settled(frame)
        assert [(r["name"], r["about"], r["detail"]) for r in frame.rows.rows] == [("New song.flac", "copied", "30Mi")] and words(env, "toolGo") == "Back up 1 file"
        assert computer_tools.cloud.run_order() == 0 and bar["text"] == "1 copied" and "'copy'" in log.read_text().splitlines()[-1]
        assert time.time() - data_dates.runs()[data_dates.CLOUD] < 60, "the Data Manager shows when"
        frame.put("delete_excluded", True)
        settled(frame)
        click(env, named(env, "toolAlso-look"))
        settled(frame)
        assert words(env, "toolGo") == "Back up 1 file, delete 1"
        assert computer_tools.cloud.run_order() == 0 and bar["text"] == "1 copied, 1 deleted"
        click(env, named(env, "toolGo"))
        assert Program.started
    finally:
        Path(computer_tools.cloud.CONFIG_FILE).unlink(missing_ok=True)


# ----- Software Config Sync, Software Launcher

def test_settings_of_programs(env, tmp_path, monkeypatch, bar):
    from qml_hub import computer_tools
    here, nas = tmp_path / "here", tmp_path / "nas"
    files(here, **{"4_dot_3__config__a_dot_json": 1, "4_dot_3__scripts__s_dot_py": 1, "4_dot_4__x": 1})
    files(nas, **{"Blender__4_dot_3__scripts__s_dot_py": 1})
    os.utime(nas / "Blender/4.3/scripts/s.py", (2e9, 2e9))
    program = {"label": "Blender", "version_pattern": r"^(\d+\.\d+)$", "config_dir": f"{here}/{{version}}", "config_scan": {"path": str(here)}, "profiles": [
        {"name": name, "source": f"{{config_dir}}/{name}", "mapped": f"{nas}/Blender/{{version}}/{name}"} for name in ("config", "scripts")]}
    monkeypatch.setattr(computer_tools.software, "load_programs", lambda settings: {"blender": program})
    monkeypatch.setattr(type(computer_tools.get_rack_settings()), "get_mapped_software_path", lambda self: str(nas))
    frame = shown(env, windows_tool(monkeypatch, "software_sync"))

    def rows():
        return [(r["name"], r["about"], r["on"]) for r in frame.rows.rows]
    assert rows() == [("Blender 4.3", "config, not on the NAS yet", True), ("Blender 4.3", "scripts, newer on the NAS", False)] and words(env, "toolGo") == "Back up 1 folder"
    assert computer_tools.software.run_order(**frame.order(frame.chosen)) == 0 and (nas / "Blender/4.3/config/a.json").exists()
    assert bar["text"] == "1 folder with settings copied, 1 file" and "software_sync/blender" in data_dates.runs()
    frame.put("side", "in")
    settled(frame)
    assert rows() == [("Blender 4.3", "config, the same", False), ("Blender 4.3", "scripts, newer on the NAS", True)] and words(env, "toolGo") == "Restore 1 folder"
    frame.put("side", "up")
    settled(frame)
    assert rows() == [("Blender 4.4", "config, as in version 4.3", True), ("Blender 4.4", "scripts, as in version 4.3", True)]
    assert computer_tools.software.run_order(**frame.order(frame.chosen)) == 0
    assert (here / "4.4/scripts/s.py").exists() and (nas / "Blender/4.4/config/a.json").exists()


def test_a_program_from_github(env, tmp_path, monkeypatch):
    from qml_hub import computer_tools
    tool, opened = computer_tools.launcher, []
    cfg = {"label": "Blender Launcher", "install_dir": str(tmp_path / "BL"), "executable": "bl.exe", "library_path": str(tmp_path)}
    monkeypatch.setattr(tool, "load_programs", lambda settings: {"bl": cfg})
    monkeypatch.setattr(tool, "get_latest_release", lambda cfg: ("v2", "https://github.com/x.zip"))
    monkeypatch.setattr(computer_tools, "open_path", lambda path: opened.append(path) or True)
    frame = shown(env, windows_tool(monkeypatch, "software_launcher"))
    assert words(env, "toolGo") == "Install Blender Launcher" and frame.order(frame.chosen) == {"key": "bl", "url": "https://github.com/x.zip", "tag": "v2"}
    files(tmp_path / "BL", bl_dot_exe=1)
    (tmp_path / "BL/_version.txt").write_text("v1")
    frame.refresh()
    settled(frame)
    assert words(env, "toolGo") == "Update Blender Launcher" and named(env, "toolAlso-start") is not None
    (tmp_path / "BL/_version.txt").write_text("v2")
    frame.refresh()
    settled(frame)
    click(env, named(env, "toolGo"))
    assert words(env, "toolGo") == "Start Blender Launcher" and opened == [str(tmp_path / "BL/bl.exe")] and not Program.started
