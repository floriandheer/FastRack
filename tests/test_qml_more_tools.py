"""The pages of the tools around music and pictures (qml_hub/audio_tools.py, visual_tools.py)."""
import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from test_qml_frames import files, finish, fresh, windows_tool, words  # noqa: F401 (fresh: a fixture)
from test_qml_hub import Program, clean, env, key, until  # noqa: F401 (fixtures)
from test_qml_hub_more import click, named


def shown(env, ref):
    env.hub.frames.open(ref)
    frame = env.hub.frames.current
    settled(frame)
    return frame


def settled(frame):
    until(lambda: not frame.busy)
    QTest.qWait(50)


# ----- Import Recording

@pytest.fixture
def audio(tmp_path, monkeypatch):
    from qml_hub import audio_tools
    root = tmp_path / "Audio"
    files(root / "_REC", **{"DJSet__2025-12-23_21h59m25s_dot_mp3".replace("__", "-"): 10, "Master_dot_wav": 30})
    os.utime(root / "_REC/Master.wav", (1e9, 1e9))
    monkeypatch.setattr(audio_tools.recording, "audio_root", lambda: root)
    monkeypatch.setattr(audio_tools.recording, "dj_projects", lambda projects=None: {})
    return root


def test_a_set_into_a_new_project(env, audio, monkeypatch):
    frame = shown(env, ("AUDIO", "DJ", "import_recording"))
    assert words(env, "toolTitle") == "Import Recording" and words(env, "toolGo") == "Import and publish"
    assert [r["on"] for r in frame.rows.rows] == [True, False] and "2025-12-23_DJ_DJSet" in words(env, "toolSettled")
    assert named(env, "tool-name") is not None          # its settings are open: the name is chosen each time
    frame.put("name", "New year")
    settled(frame)
    assert "2025-12-23_DJ_NewYear" in words(env, "toolSays")
    frame.put("date", "23 dec")
    settled(frame)
    assert "has to look like" in words(env, "toolSays") and not frame.can and words(env, "toolGo") == "Import"
    frame.put("date", "")
    settled(frame)
    key(env, Qt.Key_Down)
    key(env, Qt.Key_Space)
    assert words(env, "toolGo") == "Import recording" and "02_Recordings" in words(env, "toolSays")
    click(env, named(env, "toolGo"))
    import PipelineScript_Audio_ImportRecording as tool
    from shared_job import ORDER
    monkeypatch.setattr(sys, "argv", ["tool", *Program.started[-1].command[-2:]])
    assert sys.argv[1] == ORDER and tool.main() == 0
    assert (audio / "2001-09-09_DJ_NewYear/02_Recordings/2001-09-09/Master.wav").exists() and not (audio / "_REC/Master.wav").exists()
    finish(frame, {"result": "Master.wav is in 2001-09-09_DJ_NewYear", "attention": False})
    assert frame.rows.count == 1
    frame.put("date", "2001-09-09")
    settled(frame)
    assert "is there already" in words(env, "toolSays") and not frame.can


# ----- MusicBee Cleanup

def test_playlists_of_musicbee_are_put_right(env, tmp_path, monkeypatch):
    import shared_musicbee_playlists as mb
    from qml_hub import audio_tools
    from test_traktor_tags import _xml
    music, lists = tmp_path / "Music", tmp_path / "Playlists"
    files(music, a_dot_flac=1, b_dot_flac=1)
    lists.mkdir()
    a, b, gone = str(music / "a.flac"), str(music / "b.flac"), str(tmp_path / "old" / "Unknown thing.flac")
    _xml(tmp_path / "it.xml", {1: (Path(a), "A", "House"), 2: (Path(b), "B", "House"), 3: (music / "c.flac", "C", "House")}, {"Mix": [1, 2]})
    (lists / "Mix.mbp").write_bytes(mb.Mbp([a, a, b, gone]).to_bytes())
    state = {"open": True}

    def scan(xml, folder, roots):           # what it finds needs the paths of Windows
        left = mb.Mbp.from_bytes((lists / "Mix.mbp").read_bytes()).entries
        dupes = [mb.DuplicateIssue("Mix", str(lists / "Mix.mbp"), "exact", "A - A", [a], 1)] if left.count(a) > 1 else []
        issues = [mb.Issue("Mix", str(lists / "Mix.mbp"), gone, "dead", None, 0)] if gone in left else []
        track = mb.LibraryTrack("3", str(music / "c.flac"), "House", "C")
        return mb.FullScan(folder, 0, 0, mb.ScanReport(issues, 1, []), dupes, [], [track], [])
    monkeypatch.setattr(mb, "full_scan", scan)
    monkeypatch.setattr(mb, "musicbee_running", lambda: state["open"])
    monkeypatch.setattr(mb, "close_musicbee", lambda: state.update(open=False) or True)
    monkeypatch.setattr(mb, "default_staging_roots", lambda: [])
    audio_tools.cleanup.Settings(str(tmp_path / "it.xml"), str(lists), []).save()
    try:
        frame = shown(env, ("DATA", None, "musicbee_cleanup"))
        assert "MusicBee is open" in words(env, "toolSays") and not frame.can and words(env, "toolGo") == "Fix"
        click(env, named(env, "toolAlso-close"))
        settled(frame)
        assert [(r["name"], r["on"]) for r in frame.rows.rows] == [("Unknown thing.flac", False), ("A - A", True)]
        assert words(env, "toolGo") == "Fix 1 problem" and named(env, "toolAlso-close") is None
        frame.tickAll()
        assert words(env, "toolGo") == "Fix 2 problems"
        click(env, named(env, "toolGo"))
        rows = frame.order(frame.chosen)["rows"]
        assert audio_tools.cleanup.run_order(rows) == 0 and mb.Mbp.from_bytes((lists / "Mix.mbp").read_bytes()).entries == [a, b]
        finish(frame, {"result": "1 playlists changed", "attention": False})
        assert "Nothing wrong in 1 playlist" in words(env, "toolEmpty")
        frame.put("side", "missing")
        settled(frame)
        assert [r["name"] for r in frame.rows.rows] == ["House - C"] and named(env, "toolGo") is None and not frame.chooses
    finally:
        Path(audio_tools.cleanup.CONFIG_FILE).unlink(missing_ok=True)


def test_one_copy_of_a_song_has_to_stay(env, monkeypatch):
    import shared_musicbee_playlists as mb
    from qml_hub.audio_tools import MusicBeeCleanup
    fixes = {str(i): mb.FixRow("Mix", "Mix.mbp", "", "", "", "remove", group="g", label="A - Song") for i in range(2)}

    class Page:
        found = type("F", (), {"facts": {"fixes": fixes}})
    assert MusicBeeCleanup._gone(Page, ["0", "1"]) == "A - Song" and MusicBeeCleanup._gone(Page, ["1"]) == ""


# ----- Add Text to Image Metadata

def test_texts_into_pictures(env, tmp_path, monkeypatch):
    Image = pytest.importorskip("PIL.Image")
    pytest.importorskip("pyexiv2")
    from qml_hub import visual_tools
    monkeypatch.setattr(visual_tools.AddText, "_last", {})
    art = tmp_path / "art"
    art.mkdir()
    for name in ("chair.jpg", "lamp.png", "chair2.png", "plain.jpg"):
        Image.new("RGB", (20, 20), "#336699").save(art / name)
    Image.new("RGB", (20, 20), "#336699").save(art / "chair2.jpg")
    for name in ("chair", "lamp"):
        (art / f"{name}.txt").write_text(f"A {name}", encoding="utf-8")
    frame = shown(env, ("VISUAL", None, "add_txt_to_metadata"))
    assert "Choose the folder" in words(env, "toolEmpty") and words(env, "toolGo") == "Add text"
    frame.put("folder", str(art))
    settled(frame)
    assert [(r["name"], r["about"]) for r in frame.rows.rows] == [
        ("chair.jpg", "gets its text"), ("chair2.png", "has no text, becomes a JPG"), ("lamp.png", "gets its text, becomes a JPG")]
    assert words(env, "toolGo") == "Add text to 2 pictures"
    click(env, named(env, "toolGo"))
    import PipelineScript_Visual_AddTxtToMetadata as tool
    gone, told = [], {}
    monkeypatch.setattr(tool, "to_trash", lambda paths: gone.extend(paths) or [])
    monkeypatch.setattr(tool.shared_job, "result", lambda text, attention=False: told.update(text=text, attention=attention))
    before = (art / "chair2.jpg").read_bytes()
    assert tool.run_order(**frame.order(frame.chosen)) == 0
    assert told == {"text": "2 with their text, 1 failed", "attention": True}           # chair2.jpg is a picture of its own
    assert (art / "chair2.jpg").read_bytes() == before and sorted(gone) == [str(art / "chair.txt"), str(art / "lamp.txt")]
    assert [Image.open(art / n).getexif().get(270) for n in ("chair.jpg", "lamp.jpg")] == ["A chair", "A lamp"]


# ----- Resolume Sync

def test_resolume_to_the_nas(env, tmp_path, monkeypatch):
    from qml_hub import visual_tools
    here, nas = tmp_path / "Resolume", tmp_path / "nas" / "Resolume"
    files(here, Compositions__Show_dot_avc=10, Cache__x_dot_bin=5, Same_dot_avc=3)
    files(nas, Old__Gone_dot_avc=4, Same_dot_avc=3)
    os.utime(nas / "Same.avc", (os.stat(here / "Same.avc").st_mtime,) * 2)
    config = visual_tools.resolume.ResolumeSyncConfig()
    config.set("local_path", str(here))
    config.set("nas_path", str(nas))
    is_open = ["Arena.exe"]
    monkeypatch.setattr(visual_tools.resolume.ResolumeSyncEngine, "running_resolume_processes", staticmethod(lambda: is_open))
    frame = shown(env, windows_tool(monkeypatch, "resolume_sync"))
    assert "Resolume is open" in words(env, "toolEmpty") and not frame.can
    is_open.clear()
    frame.refresh()
    settled(frame)
    assert [(r["name"], r["about"].split(",")[0]) for r in frame.rows.rows] == [("Old/Gone.avc", "deleted"), ("Compositions/Show.avc", "new")]
    assert words(env, "toolGo") == "Copy 1 file, delete 1" and "1 the same" in words(env, "toolSays") and not frame.chooses
    import shared_mirror
    monkeypatch.setattr(shared_mirror, "to_trash", lambda paths, progress=None: [None for p in paths if os.remove(p)])
    assert visual_tools.resolume.run_order("push") == 0
    assert (nas / "Compositions/Show.avc").exists() and not (nas / "Old").exists() and not (nas / "Cache").exists()
    frame.refresh()
    settled(frame)
    assert "Both are the same: 2 files" in words(env, "toolEmpty")
    (nas / "Same.avc").write_text("newer there")
    frame.put("side", "pull")
    settled(frame)
    assert words(env, "toolGo") == "Copy 1 file"
    assert visual_tools.resolume.run_order("pull") == 0 and (here / "Same.avc").read_text() == "newer there" and (here / "Cache/x.bin").exists()
    config.config_file.unlink()


def test_a_folder_that_cannot_be_read_stops_the_mirror(tmp_path, monkeypatch):
    import shared_mirror
    files(tmp_path / "a", x=1)
    files(tmp_path / "b", x=1, y=1)

    def walk(folder, onerror):
        onerror(PermissionError("no"))
    monkeypatch.setattr(shared_mirror.os, "walk", walk)
    with pytest.raises(PermissionError):
        shared_mirror.compare(str(tmp_path / "a"), str(tmp_path / "b"))
