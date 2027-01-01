"""The pages of the Traktor tools (qml_hub/music_tools.py): playlists out of the music library, between computers, and their stems."""
import shutil
import subprocess
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from test_qml_frames import files, finish, fresh, script, words  # noqa: F401 (fresh: a fixture)
from test_qml_hub import Program, clean, env, key, until  # noqa: F401 (fixtures)
from test_qml_hub_more import named
from test_traktor_tags import _xml

needs_ffmpeg = pytest.mark.skipif(not all(shutil.which(t) for t in ("ffmpeg", "ffprobe", "metaflac")), reason="needs ffmpeg and metaflac")


@pytest.fixture
def page(env, monkeypatch):
    """page(key): a tool, opened as its gear in the Tools list does."""
    from qml_hub import music_tools
    monkeypatch.setattr(music_tools.playlist_sync, "removable_drive_roots", lambda: [])
    monkeypatch.setattr(music_tools.playlist_sync, "running_traktor_processes", lambda: [])

    def ready(frame):
        until(lambda: not frame.busy)
        QTest.qWait(50)

    def open_(tool):
        env.hub.select("AUDIO", False)
        env.hub.refreshTools()
        env.hub.runTool(next(i for i, t in enumerate(env.hub.tools) if t["key"] == tool), True)
        ready(env.hub.frames.current)
        return env.hub.frames.current
    open_.ready = ready
    yield open_
    for path in (music_tools.music_config.CONFIG_FILE, music_tools.playlist_sync.CONFIG_FILE, music_tools.stems.CONFIG_FILE):
        Path(path).unlink(missing_ok=True)


def answer(monkeypatch, *said):
    """What the questions get for an answer. Returns the questions."""
    from tkinter import messagebox
    asked, said = [], list(said)
    monkeypatch.setattr(messagebox, "askyesno", lambda title, text, **_k: (asked.append((title, text)), said.pop(0))[1])
    return asked


def on(frame):
    return [r["name"] for r in frame.rows.rows if r["on"]]


# ----- Traktor Music Sync

@pytest.fixture
def library(tmp_path):
    from traktor_sync_config import ConfigManager
    music = tmp_path / "Music"
    files(music, a_dot_flac=10, b_dot_flac=20, c_dot_flac=30)
    _xml(tmp_path / "iTunes.xml", {i: (music / f"{n}.flac", n.upper(), "House") for i, n in enumerate("abc", 1)},
         {"Library": [1, 2, 3], "1 Warm-up": [1, 2], "2 Peak": [2, 3], "Old": [1]})
    ConfigManager().update_settings(itunes_xml_path=str(tmp_path / "iTunes.xml"), dj_library_path_local=str(tmp_path / "DJ Library"),
                                    export_xml_path_local=str(tmp_path / "DJ Library.xml"), last_mode="export", mode_locked=False,
                                    protect_traktor_referenced=False, playlist_doctor_enabled=False)
    return tmp_path


def songs(folder):
    for path in Path(folder, "Music").iterdir():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=d=0.2:r=48000", "-metadata", f"title={path.stem.upper()}", str(path)], check=True)


@needs_ffmpeg
def test_playlists_to_the_dj_library(env, page, library):
    songs(library)
    frame = page("sync_playlists")
    assert words(env, "toolTitle") == "Traktor Music Sync" and words(env, "toolGo") == "Export 2 playlists"
    assert on(frame) == ["1 Warm-up", "2 Peak"] and words(env, "toolSays") == "3 songs in 2 playlists"
    frame.tick("2 Peak")
    assert words(env, "toolGo") == "Export 1 playlist" and words(env, "toolSays") == "2 songs in 1 playlist"
    key(env, Qt.Key_R)
    code, told, err = script(Program.started[0])
    assert code == 0 and told["result"].startswith("2 copied"), err
    assert sorted(p.name for p in (library / "DJ Library").glob("*.flac")) == ["A.flac", "B.flac"]
    assert "1 Warm-up" in (library / "DJ Library.xml").read_text(encoding="utf-8")
    finish(frame, told)
    assert frame.now["preset"] == "As last time" and on(frame) == ["1 Warm-up"], "one click on its name does the same"
    frame.put("preset", "Default (Auto)")
    page.ready(frame)
    assert on(frame) == ["1 Warm-up", "2 Peak"]
    frame.put("what", "xml")
    page.ready(frame)
    assert words(env, "toolGo") == "Export the XML of 2 playlists" and "only the XML" in words(env, "toolSettled")
    frame.go()
    code, _told, err = script(Program.started[1])
    assert code == 0 and "2 Peak" in (library / "DJ Library.xml").read_text(encoding="utf-8"), err
    assert not (library / "DJ Library/C.flac").exists() and env.warnings == []


def test_it_asks_before_most_of_the_dj_library_goes(env, page, library, monkeypatch):
    files(library / "DJ Library", **{f"s{i}_dot_flac": 1 for i in range(60)})
    asked = answer(monkeypatch, False, True)
    frame = page("sync_playlists")
    frame.go()
    assert "60 songs, and about 57 of them" in asked[0][1] and Program.started == []
    frame.put("what", "xml")                                            # takes nothing out
    page.ready(frame)
    frame.go()
    assert len(asked) == 1 and len(Program.started) == 1


def test_a_dj_library_from_elsewhere(env, page, library):
    files(library / "drive/DJ Library", A_dot_flac=5, New_dot_flac=7)
    (library / "drive/DJ Library.xml").write_text("<plist/>")
    files(library / "DJ Library", A_dot_flac=1)
    frame = page("sync_playlists")
    key(env, Qt.Key_Right)
    page.ready(frame)
    assert "Choose the folder" in words(env, "toolEmpty") and not frame.can and named(env, "toolAll") is None
    frame.put("source", str(library / "drive"))
    page.ready(frame)
    assert [r["name"] for r in frame.rows.rows] == ["New.flac"] and words(env, "toolGo") == "Import 1 song"
    frame.go()
    code, told, err = script(Program.started[0])
    assert code == 0 and told["result"] == "1 copied, 1 unchanged", err
    assert (library / "DJ Library.xml").read_text() == "<plist/>"
    finish(frame, told)
    assert words(env, "toolGo") == "Import the playlists" and frame.can


def test_for_this_computer_and_for_another_one(env, page, library):
    frame = page("sync_playlists")
    before = len(frame.options)
    frame.put("target", "External")
    page.ready(frame)
    assert frame.now["dj_library"] != str(library / "DJ Library") and len(frame.options) == before + 1
    frame.put("dj_library", str(library / "stick"))
    page.ready(frame)
    frame.put("target", "Local")
    page.ready(frame)
    assert frame.now["dj_library"] == str(library / "DJ Library") and len(frame.options) == before
    assert frame.saved.dj_library_path_external == str(library / "stick")


# ----- Traktor Playlist Sync

def nml(path, volume, folder, tracks, playlists):
    """A collection.nml: tracks are file names, playlists {name: [files]}."""
    entries = "".join(f'<ENTRY TITLE="{t}" ARTIST="X"><LOCATION DIR="{folder}" FILE="{t}" VOLUME="{volume}"></LOCATION><INFO FLAGS="12" FILESIZE="1"></INFO></ENTRY>' for t in tracks)
    lists = "".join(f'<NODE TYPE="PLAYLIST" NAME="{n}"><PLAYLIST ENTRIES="{len(ts)}" TYPE="LIST" UUID="u">' + "".join(
        f'<ENTRY><PRIMARYKEY TYPE="TRACK" KEY="{volume}{folder}{t}"></PRIMARYKEY></ENTRY>' for t in ts) + "</PLAYLIST></NODE>" for n, ts in playlists.items())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n<NML VERSION="19"><HEAD COMPANY="NI" PROGRAM="Traktor"></HEAD>'
                    f'<COLLECTION ENTRIES="{len(tracks)}">{entries}</COLLECTION><PLAYLISTS><NODE TYPE="FOLDER" NAME="$ROOT"><SUBNODES COUNT="{len(playlists)}">{lists}</SUBNODES></NODE></PLAYLISTS></NML>',
                    encoding="utf-8")
    return path


def test_playlists_to_another_computer(env, page, tmp_path, monkeypatch):
    from qml_hub.music_tools import playlist_sync
    pc = nml(tmp_path / "pc/collection.nml", "C:", "/:Music/:DJ/:", ["a", "b", "c"], {"Peak": ["a", "b"], "Same": ["c"], "Fresh": ["a"], "Left out": ["b"]})
    mac = nml(tmp_path / "mac/collection.nml", "HD", "/:Users/:me/:DJ/:", ["a", "c"], {"Peak": ["a"], "Same": ["c"]})
    playlist_sync.ConfigManager().update_settings(collection_nml_path=str(pc), last_mode="export", mode_locked=False)
    frame = page("traktor_playlist_sync")
    assert words(env, "toolGo") == "Export 4 playlists" and [r["detail"] for r in frame.rows.rows] == ["2 songs", "1 song", "1 song", "1 song"]
    frame.tick("Left out")
    frame.go()
    code, told, err = script(Program.started[0])
    assert code == 0 and told["result"] == "3 playlists exported, 4 tracks", err
    finish(frame, told)
    [made] = (tmp_path / "pc/PlaylistSync").glob("*.nml")

    playlist_sync.ConfigManager().update_settings(collection_nml_path=str(mac), this_machine={}, import_source_dir=str(tmp_path / "pc"), last_mode="import")
    env.hub.frames.leave()
    frame = page("traktor_playlist_sync")
    assert [(r["name"], r["about"], r["on"]) for r in frame.rows.rows] == [("Peak", "1 song more", True), ("Same", "the same here", False), ("Fresh", "new", True)]
    assert words(env, "toolGo") == "Import 2 playlists, replace 1" and str(made) in words(env, "toolSettled")
    frame.put("import_keep_both", True)
    page.ready(frame)
    assert words(env, "toolGo") == "Import 2 playlists"
    monkeypatch.setattr(playlist_sync, "running_traktor_processes", lambda: ["Traktor"])
    frame.refresh()
    page.ready(frame)
    assert "Traktor is open" in words(env, "toolEmpty") and not frame.can
    monkeypatch.setattr(playlist_sync, "running_traktor_processes", lambda: [])
    frame.refresh()
    page.ready(frame)
    frame.go()
    code, told, err = script(Program.started[1])
    assert code == 0 and told["result"] == "Playlists: 2 added", err
    text = mac.read_text(encoding="utf-8")
    assert "Peak (from " in text and "HD/:Users/:me/:DJ/:b" in text and "C:/:Music" not in text and len(list(mac.parent.glob("*.bak-*"))) == 1


# ----- On to the drive

def done(frame, page, **said):
    Program.started[-1].say(**{"result": "2 copied", "attention": False, **said})
    Program.started[-1].finish()
    until(lambda: not frame.running)
    page.ready(frame)


@pytest.fixture
def drive(env, library):
    """Traktor Drive Sync, last used to import, for the same DJ Library."""
    from qml_hub.music_tools import drive_sync
    files(library / "DJ Library", A_dot_flac=1000, B_dot_flac=1000)
    (library / "DJ Library.xml").write_text("<plist/>")
    (library / "drive").mkdir()
    settings = lambda **new: drive_sync.ConfigManager().update_settings(**new)      # noqa: E731
    settings(last_mode="import", mode_locked=False, export_library=str(library / "DJ Library"), export_xml=str(library / "DJ Library.xml"),
             export_bundle=str(library / "drive/DJ Transfer"), export_playlists=True, export_prune=False)
    yield settings
    Path(drive_sync.CONFIG_FILE).unlink(missing_ok=True)


def test_after_the_songs_on_to_the_drive(env, page, drive, library):
    frame = page("sync_playlists")
    buttons = lambda: [a[1] for a in frame.also]        # noqa: E731
    assert words(env, "toolGo") == "Export 2 playlists"
    frame.go()
    done(frame, page, attention=True)
    assert words(env, "toolGo") == "Export 2 playlists", "something went wrong: look at that first"
    frame.go()
    assert words(env, "toolGo") == "Stop"
    done(frame, page)
    assert words(env, "toolGo") == "Sync to drive" and buttons() == ["Export 2 playlists", "Save as preset\u2026"]
    frame.tick("2 Peak")
    assert words(env, "toolGo") == "Export 1 playlist" and buttons() == ["Save as preset\u2026"], "another choice, so that comes first"
    frame.go()
    done(frame, page)
    count = len(Program.started)
    frame.pressAlso("repeat")
    assert len(Program.started) == count + 1 and frame.running and "Export 1 playlist" not in buttons()
    done(frame, page)
    key(env, Qt.Key_R)
    assert len(Program.started) == count + 2 and "DriveSync" in " ".join(Program.started[-1].command), "it starts at once"
    assert env.hub.frames.current is frame and words(env, "toolGo") == "Export 1 playlist", "and you stay where you are"
    assert [j.title for j in env.hub.jobs.shown] == ["Traktor Drive Sync"] and env.hub.jobs.shown[0].state_ == "running"
    code, told, err = script(Program.started[-1])
    assert code == 0 and told["result"].startswith("2 copied"), err
    assert sorted(p.name for p in (library / "drive/DJ Transfer/DJ Library").iterdir()) == ["A.flac", "B.flac"], "out, though its last time was in"
    Program.started[-1].finish()
    until(lambda: not env.hub.jobs.running)
    assert env.warnings == []


def test_on_to_the_drive_with_a_doubt(env, page, drive, library):
    """Nobody saw what it will do, so it starts only when nothing is odd."""
    from qml_hub.music_tools import DRIVE_SYNC, MusicSync
    after = MusicSync.next_("export")
    there = library / "drive/DJ Transfer/DJ Library"
    files(there, **{f"old{i}_dot_flac": 1 for i in range(40)})
    drive(export_prune=True)
    env.hub.frames.follow(after)
    code, told, _err = script(Program.started[-1])
    assert code == 1 and "most of the drive" in told["why"] and len(list(there.iterdir())) == 40, "nothing is deleted"
    Program.started[-1].say(window=told["window"], why=told["why"])
    Program.started[-1].finish()
    until(lambda: env.hub.frames.current is not None)
    frame = env.hub.frames.current
    page.ready(frame)
    assert frame.ref == DRIVE_SYNC and frame.now["side"] == "export" and "most of the drive" in frame.says and frame.warns
    assert words(env, "toolGo") == "Export 2 songs, delete 40", "here you can go on"
    env.hub.frames.leave()

    drive(export_prune=False, export_bundle=str(library / "unplugged/DJ Transfer"))
    env.hub.frames.follow(after)
    code, told, _err = script(Program.started[-1])
    assert code == 1 and "Connect the drive" in told["problem"] and not (library / "unplugged").exists()
    Program.started[-1].say(problem=told["problem"])
    Program.started[-1].code = 1
    Program.started[-1]._came()
    until(lambda: not env.hub.jobs.running)
    [job] = [j for j in env.hub.jobs.shown if j.title == "Traktor Drive Sync"]
    assert job.state_ == "failed" and env.hub.frames.current is None
    count = len(Program.started)
    env.hub.jobs.again(job.id)
    assert len(Program.started) == count + 1 and env.hub.frames.current is None, "once it's connected"
    Program.started[-1].finish()
    until(lambda: not env.hub.jobs.running)
    assert env.warnings == []


def test_no_drive_after_an_export_it_does_not_take(env, page, drive, library):
    frame = page("sync_playlists")
    drive(export_library=str(library / "Elsewhere"))
    frame.go()
    done(frame, page)
    assert words(env, "toolGo") == "Export 2 playlists"


def test_after_the_playlists_on_to_the_drive(env, page, drive, tmp_path):
    from qml_hub.music_tools import playlist_sync
    pc = nml(tmp_path / "pc/collection.nml", "C:", "/:Music/:DJ/:", ["a"], {"Peak": ["a"]})
    playlist_sync.ConfigManager().update_settings(collection_nml_path=str(pc), last_mode="export", mode_locked=False)
    drive(export_playlists=False)
    frame = page("traktor_playlist_sync")
    frame.go()
    done(frame, page)
    assert words(env, "toolGo") == "Export 1 playlist", "the drive is set to go without them"
    drive(export_playlists=True)
    frame.popOut()
    frame.go()
    done(frame, page)
    assert frame.green == "Sync to drive"
    frame.go()
    assert "DriveSync" in " ".join(Program.started[-1].command) and env.hub.frames.open_ones == [frame] and env.warnings == []
    Program.started[-1].finish()
    until(lambda: not env.hub.jobs.running)


def test_one_click_offers_the_drive_in_the_bar(env, page, drive, monkeypatch):
    from qml_hub.music_tools import music_config
    from test_qml_hub_more import click
    drop = lambda: [env.hub.jobs.remove(j.id) for j in env.hub.jobs.shown]      # noqa: E731
    monkeypatch.setattr(env.hub.jobs, "STAYS", 30)
    button = lambda: named(env, "jobNext")      # noqa: E731

    def one_click(**said):
        env.hub.frames.leave()
        env.hub.select("AUDIO", False)
        env.hub.refreshTools()
        env.hub.runTool(next(i for i, t in enumerate(env.hub.tools) if t["key"] == "sync_playlists"), False)
        Program.started[-1].say(**{"result": "2 copied", "attention": False, **said})
        Program.started[-1].finish()
        until(lambda: not env.hub.jobs.running)
        QTest.qWait(120)
    drop()
    one_click(attention=True)
    assert button() is None and len(env.hub.jobs.shown) == 1
    music_config.ConfigManager().update_settings(last_mode="import")
    one_click()
    assert button() is None and env.hub.jobs.shown == [], "an import has nothing for the drive"
    music_config.ConfigManager().update_settings(last_mode="export")
    one_click()
    assert button() is not None and env.hub.frames.current is None, "it stays, longer than another success"
    env.hub.select("PHOTO", False)
    count = len(Program.started)
    click(env, button())
    assert len(Program.started) == count + 1 and "DriveSync" in " ".join(Program.started[-1].command) and env.hub.frames.current is None
    assert button() is None and [j.title for j in env.hub.jobs.shown] == ["Traktor Drive Sync"] and env.warnings == []
    Program.started[-1].say(done=3, total=10, text="")
    assert env.hub.jobs.shown[0].words == "3 of 10"
    Program.started[-1].finish()
    until(lambda: not env.hub.jobs.running)
    one_click()
    assert button() is not None
    env.hub.runTool(next(i for i, t in enumerate(env.hub.tools) if t["key"] == "traktor_drive_sync"), False)
    QTest.qWait(50)
    assert button() is None, "it runs already"
    Program.started[-1].finish()
    until(lambda: not env.hub.jobs.running)


# ----- Traktor Stems

@pytest.fixture
def stems(tmp_path, monkeypatch):
    from qml_hub import music_tools
    docs = tmp_path / "Native Instruments" / "Traktor 4.0"
    collection = nml(docs / "collection.nml", "V", "/:M/:", ["Linked", "Broken", "Plain"], {"Set": ["Linked", "Broken", "Plain"], "Other": ["Plain"]})
    text = collection.read_text(encoding="utf-8")
    for title in ("Linked", "Broken"):
        text = text.replace(f'FILE="{title}" VOLUME="V"></LOCATION><INFO FLAGS="12"', f'FILE="{title}" VOLUME="V"></LOCATION><INFO FLAGS="76"')
    collection.write_text(text, encoding="utf-8")
    stem = tmp_path / "Stems/001/AAA.stem.mp4"
    stem.parent.mkdir(parents=True)
    stem.write_bytes(b"x" * 2000)
    monkeypatch.setattr(music_tools, "find_collection_nml", lambda: str(collection))
    monkeypatch.setattr(music_tools.stems, "running_traktor", lambda: [])
    monkeypatch.setattr(music_tools.stems, "stems_for", lambda _c: {"Linked": [str(stem)]})
    import shared_traktor_stemfiles as files_
    monkeypatch.setattr(files_, "surviving_stems", lambda _d: {"Linked": [str(stem)]})
    monkeypatch.setattr(files_, "default_stem_roots", lambda _d: [(str(tmp_path / "Stems"), 2)])
    monkeypatch.setattr(music_tools.stems, "default_stem_roots", lambda _d: [(str(tmp_path / "Stems"), 2)])
    music_tools.stems.shared_job.stopping.clear()
    return music_tools.stems, collection, stem


def test_stems_are_cleaned_up(env, page, stems, monkeypatch):
    tool, collection, stem = stems
    frame = page("traktor_stems")
    assert frame.now["side"] == "clean" and [(r["key"], r["detail"], r["on"]) for r in frame.rows.rows] == [
        ("broken", "1 track", True), ("everything", "1 file, 2.0 KB", False)]
    assert words(env, "toolGo") == "Remove 1 link"
    order, said = frame.order(frame.chosen), []
    monkeypatch.setattr(tool.shared_job, "result", lambda text, attention=False: said.append(text))
    monkeypatch.setattr(tool.shared_job, "problem", said.append)
    assert tool.run_order(order) == 0 and said == ["1 link removed"]
    frame.tick("everything")
    asked = answer(monkeypatch, False)
    assert words(env, "toolGo") == "Delete 1 stem file" and frame.removes
    frame.go()
    assert "Go on?" in asked[0][1] and Program.started == []
    monkeypatch.setattr(tool, "delete_stem_files", lambda found, log: tool.DeleteResult(removed=len(found)))
    assert tool.run_order(frame.order(["everything"])) == 0 and said[-1].startswith("1 link removed, 1 stem file moved to the ")
    assert 'FLAGS="76"' not in collection.read_text(encoding="utf-8")
    monkeypatch.setattr(tool, "running_traktor", lambda: ["Traktor"])
    assert tool.run_order(order) == 1 and "Close Traktor first" in said[-1]
    monkeypatch.setattr(tool, "running_traktor", lambda: [])
    frame.put("side", "relink")
    page.ready(frame)
    assert words(env, "toolGo") == "Link 1 track" and [r["detail"] for r in frame.rows.rows] == ["Linked"]
    assert tool.run_order(frame.order(frame.chosen)) == 0 and said[-1] == "1 track linked to its stems again"


def test_stems_of_one_playlist_at_a_time(env, page, stems, monkeypatch):
    from qml_hub import music_tools
    tool, collection, _stem = stems
    monkeypatch.setattr(music_tools.sys, "platform", "darwin")
    log = Path(tool.log_for(str(collection)))
    log.parent.mkdir()
    log.write_text("")
    frame = page("traktor_stems")
    assert frame.now["side"] == "create" and frame.warns and "Open Traktor first" in words(env, "toolSays") and not frame.can
    monkeypatch.setattr(tool, "running_traktor", lambda: ["Traktor"])
    frame.refresh()
    page.ready(frame)
    assert frame.picked == 0 and not frame.can and words(env, "toolGo") == "Create"
    frame.tick("Set")
    assert words(env, "toolGo") == "Create stems for 1 track" and frame.can
    frame.tick("Other")
    assert on(frame) == ["Other"]
    asked = answer(monkeypatch, True)
    frame.go()
    assert "Click the first track" in asked[0][1] and frame.running and frame.saved["playlist"] == "Other"
    Program.started[-1].finish(1)


# ----- Sync to PowerAmp

@pytest.fixture
def phone(library, monkeypatch):
    """The library of Traktor Music Sync above, and a phone. .files: what is on it."""
    from types import SimpleNamespace
    from qml_hub.music_tools import poweramp
    it = SimpleNamespace(files={"/sd/Music/A/old.opus", "/sd/Music/Playlists/1 Warm-up.m3u"}, devices=[("X1", "device")], library=library)
    monkeypatch.setattr(poweramp.AdbPhone, "_find_adb", lambda self: setattr(self, "adb_path", "adb"))
    monkeypatch.setattr(poweramp.AdbPhone, "_list_adb_devices", lambda self: it.devices)
    monkeypatch.setattr(poweramp.AdbPhone, "_get_adb_device_name", lambda self, device: f"Pixel {device}")
    monkeypatch.setattr(poweramp.AdbPhone, "_adb_list_files", lambda self, folder: [f[len(folder) + 1:] for f in it.files if f.startswith(folder + "/")])
    it.config = lambda **new: poweramp.ConfigManager().update_settings(**new) or poweramp.ConfigManager().settings
    it.config(itunes_xml_path=str(library / "iTunes.xml"), source_music_prefix=str(library / "Music") + "/", sync_target="adb", adb_music_path="/sd/Music/",
              adb_playlist_path="/sd/Music/Playlists/", convert_to_opus=True, playlist_doctor_enabled=False)
    yield it
    Path(poweramp.CONFIG_FILE).unlink(missing_ok=True)


def test_music_to_the_phone(env, page, phone, monkeypatch):
    phone.devices = []
    frame = page("poweramp_sync")
    assert "Connect your phone" in words(env, "toolEmpty") and words(env, "toolGo") == "Sync" and not frame.can and not frame.warns
    phone.devices = [("X1", "unauthorized")]
    frame.refresh()
    page.ready(frame)
    assert "allow USB debugging" in words(env, "toolEmpty") and frame.warns
    phone.devices = [("X1", "device")]
    frame._look_out()
    until(lambda: frame.rows.count)
    QTest.qWait(50)
    assert on(frame) == ["1 Warm-up", "2 Peak"] and "To Pixel X1" in words(env, "toolSettled")
    assert words(env, "toolGo") == "Sync 3 songs, remove 1"
    assert words(env, "toolSays") == "3 songs, 3 to copy. 1 song on the phone is in none of them"
    frame.put("remove", False)
    page.ready(frame)
    assert words(env, "toolGo") == "Sync 3 songs" and frame.order(frame.chosen)["may_remove"] == -1
    frame.put("remove", True)
    page.ready(frame)
    phone.files |= {f"/sd/Music/B/{i}.opus" for i in range(60)}
    frame.refresh()
    page.ready(frame)
    asked = answer(monkeypatch, False, True)
    frame.go()
    assert asked[0][1].startswith("61 songs of the 62 files on the phone get removed") and Program.started == []
    frame.go()
    assert frame.running and len(asked) == 2
    Program.started[-1].finish(1)
    until(lambda: not frame.running and not frame.busy)
    assert frame.order(frame.chosen) == {"side": "music", "chosen": ["1 Warm-up", "2 Peak"], "only_playlists": False, "may_remove": 61}
    phone.devices = [("X1", "device"), ("X2", "device")]
    frame.refresh()
    page.ready(frame)
    assert "Choose one" in words(env, "toolEmpty") and any(o["name"] == "device" for o in frame.options)
    assert env.warnings == []


def test_the_ticked_playlists_as_a_preset(env, page, phone, monkeypatch):
    from tkinter import messagebox, simpledialog
    names, errors = [], []
    monkeypatch.setattr(simpledialog, "askstring", lambda *_a, **_k: names.pop(0))
    monkeypatch.setattr(messagebox, "showerror", lambda _title, text, **_k: errors.append(text))
    frame = page("poweramp_sync")
    presets = lambda: next(o for o in frame.options if o["name"] == "preset")["choices"]        # noqa: E731
    before = presets()
    frame.tick("2 Peak")
    names[:] = [None, "  ", "As last time"]
    for _ in range(3):
        frame.pressAlso("preset")
    assert presets() == before and len(errors) == 1 and not phone.config().playlist_presets
    names[:] = [" Car "]
    frame.pressAlso("preset")
    page.ready(frame)
    assert presets() == [*before, "Car"] and frame.now["preset"] == "Car" and frame.result == "Saved as Car"
    assert on(frame) == ["1 Warm-up"] == phone.config().playlist_presets["Car"]["playlists"] and phone.config().active_preset == "Car"
    frame.tick("2 Peak")
    asked, names[:] = answer(monkeypatch, False, True), ["Car", "Car"]
    frame.pressAlso("preset")
    assert phone.config().playlist_presets["Car"]["playlists"] == ["1 Warm-up"]
    frame.pressAlso("preset")
    page.ready(frame)
    assert phone.config().playlist_presets["Car"]["playlists"] == ["1 Warm-up", "2 Peak"] == on(frame) and len(asked) == 2
    frame.put("preset", before[0])
    page.ready(frame)
    frame.put("preset", "Car")
    page.ready(frame)
    assert on(frame) == ["1 Warm-up", "2 Peak"]
    frame.put("side", "podcasts")
    page.ready(frame)
    assert frame.also == [] and env.warnings == []


def test_presets_of_the_traktor_tools(env, page, library, tmp_path, monkeypatch):
    from tkinter import simpledialog
    from qml_hub.music_tools import music_config, playlist_sync
    monkeypatch.setattr(simpledialog, "askstring", lambda *_a, **_k: "Hyphen-V")
    pc = nml(tmp_path / "pc/collection.nml", "C:", "/:Music/:DJ/:", ["a", "b"], {"1 Warm-up": ["a"], "2 Peak": ["b"]})
    playlist_sync.ConfigManager().update_settings(collection_nml_path=str(pc), last_mode="export", mode_locked=False)
    for tool, config in (("sync_playlists", music_config), ("traktor_playlist_sync", playlist_sync)):
        saved = lambda: config.ConfigManager().settings.playlist_presets["Hyphen-V"]["playlists"]       # noqa: E731, B023
        frame = page(tool)
        buttons = lambda: [a[1] for a in frame.also]        # noqa: E731, B023
        frame.tick("2 Peak")
        assert buttons() == ["Save as preset\u2026"], "the built-in one can't be updated"
        frame.pressAlso("preset")
        page.ready(frame)
        assert saved() == ["1 Warm-up"] == on(frame) and frame.now["preset"] == "Hyphen-V" and frame.result == "Saved as Hyphen-V"
        assert "Hyphen-V" in next(o for o in frame.options if o["name"] == "preset")["choices"]
        assert buttons() == ["Save as preset\u2026"], "nothing to update"
        frame.tick("2 Peak")
        assert words(env, "toolAlso-update") == "Update Hyphen-V"
        frame.pressAlso("update")
        page.ready(frame)
        assert saved() == ["1 Warm-up", "2 Peak"] == on(frame) and frame.result == "Updated Hyphen-V" and len(buttons()) == 1
        frame.put("side", "import")
        page.ready(frame)
        assert frame.also == []
        env.hub.frames.leave()
    assert env.warnings == []


def test_music_into_a_folder(env, page, phone):
    out = phone.library / "out"
    phone.config(sync_target="local", music_destination_path=str(out), destination_path=str(out / "Playlists"), convert_to_opus=False)
    files(out, a_dot_flac=1)
    frame = page("poweramp_sync")
    frame.tick("2 Peak")
    assert words(env, "toolGo") == "Sync 1 song"
    frame.go()
    code, told, err = script(Program.started[0])
    assert code == 0 and told["result"] == "1 copied, 1 unchanged \u00b7 1 playlist", err
    assert (out / "b.flac").exists() and not (out / "c.flac").exists() and (out / "Playlists/1 Warm-up.m3u").exists()
    finish(frame, told)
    assert words(env, "toolGo") == "Sync 1 playlist" and frame.now["preset"] == "As last time"


def test_audiobooks_and_podcasts(env, page, phone):
    source, out = phone.library / "books", phone.library / "out"
    files(source, Homer__Odyssey__1_dot_mp3=10, Homer__Iliad__1_dot_mp3=20)
    files(out, Homer__Iliad__1_dot_mp3=20)
    files(phone.library / "casts", Show__one_dot_mp3=5)
    phone.config(sync_target="local", audiobooks_source_path=str(source), audiobooks_dest_path=str(out), audiobooks_mirror=True,
                 podcasts_source_path=str(phone.library / "casts"), podcasts_dest_path=str(phone.library / "casts-out"), podcasts_mirror=False)
    frame = page("poweramp_sync")
    key(env, Qt.Key_Right)
    page.ready(frame)
    assert [(r["name"], r["about"]) for r in frame.rows.rows] == [("Iliad", "Homer, there already"), ("Odyssey", "Homer")] and words(env, "toolGo") == "Sync 2 books"
    frame.tick("Homer/Iliad")
    assert words(env, "toolGo") == "Sync 1 book, remove 1"
    frame.put("audiobooks_mirror", False)
    page.ready(frame)
    frame.go()
    code, told, err = script(Program.started[0])
    assert code == 0 and told["result"] == "1 copied" and (out / "Homer/Odyssey/1.mp3").exists(), err
    assert phone.config().audiobooks_selected == ["Homer/Odyssey"]
    finish(frame, told)
    frame.put("side", "podcasts")
    page.ready(frame)
    assert words(env, "toolGo") == "Sync 1 episode" and not frame.chooses
    frame.go()
    code, told, err = script(Program.started[1])
    assert code == 0 and (phone.library / "casts-out/Show/one.mp3").exists(), err
    finish(frame, told)
    assert "there already" in words(env, "toolEmpty") and env.warnings == []
