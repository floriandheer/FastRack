"""Whole Traktor Sync runs in the real window, on real audio in a temporary DJ Library:
Export XML then Start Sync, Cancel, and file names of tracks that share a title."""
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "modules"), str(Path(__file__).resolve().parent)]
import PipelineScript_Audio_TraktorSync as ts  # noqa: E402
import traktor_sync_names as names_mod  # noqa: E402
from test_traktor_tags import _xml  # noqa: E402

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or not all(shutil.which(t) for t in ("ffmpeg", "ffprobe", "metaflac")),
    reason="needs Windows path semantics, ffmpeg and metaflac")


def _song(path, title, pitch):
    """A short tone; the pitch tells tracks with the same title apart."""
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=f={pitch}:d=0.2:r=48000",
                    "-metadata", f"title={title}", str(path)], check=True)
    os.utime(path, (1_000_000, 1_000_000))
    return path


def _pitch(path):
    """Zero crossings per second / 2: survives conversion."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-ac", "1", "-ar", "8000",
                          "-f", "s8", "-"], capture_output=True, check=True).stdout
    signs = [b < 128 for b in raw if b]
    return round(sum(a != b for a, b in zip(signs, signs[1:])) / (len(raw) / 8000) / 2, -2)


@pytest.fixture
def app(tk_window, tmp_path, monkeypatch):
    shown = []
    for name in ("showinfo", "showerror", "showwarning"):
        monkeypatch.setattr(ts.messagebox, name, lambda title, text="", _n=name, **k: shown.append((_n, title, text)))
    monkeypatch.setattr(ts, "run_doctor_preflight", lambda *a, **k: {})
    # Only this module's threads: subprocess needs the real ones.
    monkeypatch.setattr(ts, "threading", SimpleNamespace(
        Thread=lambda target, args=(), daemon=None: SimpleNamespace(start=lambda: target(*args))))
    window = ts.PlaylistSyncUI(tk_window)
    window.config_manager.settings.protect_traktor_referenced = False
    window.shown, window.music, window.library = shown, tmp_path / "Music", tmp_path / "DJ Library"
    window.export = tmp_path / "DJ Library.xml"

    def load(tracks, playlists):
        _xml(tmp_path / "iTunes.xml", tracks, playlists)
        window._loaded_xml_path = window.itunes_root = None
        window.itunes_xml_var.set(str(tmp_path / "iTunes.xml"))
        window.dj_library_var.set(str(window.library))
        window.export_xml_var.set(str(window.export))
        window.load_playlists(silent=True)
        window.select_all_playlists()

    def press(button):
        shown.clear()
        button.invoke()
        tk_window.update()
        return window.sync_text.get("1.0", "end")

    def files():
        return {p.name: _pitch(p) for p in window.library.iterdir() if p.is_file()}

    def exported():
        """{track id: pitch of the file the export XML points to}"""
        text = window.export.read_text(encoding="utf-8")
        found = re.findall(r"<key>Track ID</key>\s*<integer>(\d+)</integer>.*?<key>Location</key>\s*<string>(.*?)</string>",
                           text, re.S)
        return {int(i): _pitch(window.library / urllib.parse.unquote(loc).rsplit("/", 1)[1]) for i, loc in found}

    window.load, window.press, window.files, window.exported = load, press, files, exported
    return window


def test_start_sync_copies_files_after_export_xml(app):
    app.load({1: (_song(app.music / "a.flac", "One", 400), "One", "House")}, {"A": [1]})
    app.press(app.export_xml_btn)
    assert app.export.exists() and app.files() == {}
    app.press(app.sync_btn)
    assert app.files() == {"One.flac": 400}
    app.press(app.export_xml_btn)                       # and Export XML still copies nothing
    assert "Export XML Only Mode" in app.sync_text.get("1.0", "end")


def _cancel_after_first_copy(app, monkeypatch):
    copy = app.copy_with_album_art
    monkeypatch.setattr(app, "copy_with_album_art", lambda *a: (copy(*a), app.cancel_btn.invoke())[0])


def test_cancel_stops_copying_and_leaves_xml_and_library_alone(app, monkeypatch):
    songs = {i: (_song(app.music / f"{i}.flac", f"T{i}", 400), f"T{i}", "House") for i in (1, 2, 3)}
    app.load({1: songs[1]}, {"A": [1]})
    app.press(app.sync_btn)
    old_xml = app.export.read_bytes()

    app.load({2: songs[2], 3: songs[3]}, {"A": [2, 3]})       # T1 is no longer wanted
    _cancel_after_first_copy(app, monkeypatch)
    app.press(app.sync_btn)
    names = set(app.files())
    assert "T1.flac" in names and len(names) == 2             # one copied, nothing removed
    assert app.export.read_bytes() == old_xml
    assert app.shown[-1][1] == "Sync Cancelled"
    assert not app.syncing and str(app.sync_btn["state"]) == "normal" and str(app.cancel_btn["state"]) == "disabled"

    monkeypatch.undo()


def test_a_cancelled_run_keeps_the_window_busy_until_it_has_stopped(app):
    app.syncing = True
    app._cancel_sync()
    assert app.syncing                                        # so no import or sync can start meanwhile


def _same_title(app, order=(1, 2, 3)):
    songs = {1: ("c.flac", 400), 2: ("a.mp3", 800), 3: ("b.flac", 1200)}
    return {i: (_song(app.music / songs[i][0], "Intro", songs[i][1]), "Intro", "House") for i in order}


@pytest.fixture
def ordered(app, monkeypatch):
    """Lets a test choose the order tracks reach the copy step (it used to change per run)."""
    def use(key):
        analyze = type(app).analyze_library
        monkeypatch.setattr(app, "analyze_library", lambda *a: (
            lambda r: (r[0], sorted(r[1], key=key), r[2], r[3]))(analyze(app, *a)))
    return use


def test_shared_titles_keep_their_files_whatever_the_order(app, ordered):
    tracks = _same_title(app)
    app.load(tracks, {"A": [1, 2, 3]})
    ordered(lambda p: p)
    app.press(app.sync_btn)
    first = app.files()
    assert sorted(first) == ["Intro -01.flac", "Intro -02.flac", "Intro -03.flac"]
    assert app.exported() == {1: 400, 2: 800, 3: 1200}
    ordered(lambda p: [-ord(c) for c in p])
    log = app.press(app.sync_btn)
    assert app.files() == first and app.exported() == {1: 400, 2: 800, 3: 1200}
    assert "Files copied: 0" in log


def test_a_new_track_with_a_known_title_does_not_take_over_a_file(app):
    tracks = _same_title(app)
    app.load({1: tracks[1]}, {"A": [1]})
    app.press(app.sync_btn)
    assert app.files() == {"Intro.flac": 400}
    app.load({1: tracks[1], 2: tracks[2]}, {"A": [1, 2]})     # sorts before track 1
    app.press(app.sync_btn)
    assert app.files() == {"Intro.flac": 400, "Intro -02.flac": 800}
    assert app.exported() == {1: 400, 2: 800}
    app.load({2: tracks[2]}, {"A": [2]})                      # track 1 goes, track 2 keeps its name
    app.press(app.sync_btn)
    assert app.files() == {"Intro -02.flac": 800} and app.exported() == {2: 800}
    app.load({3: tracks[3]}, {"A": [3]})                      # another track replaces it altogether
    app.press(app.sync_btn)
    assert app.exported() == {3: 1200}


def test_calculate_new_tracks_uses_the_same_names(app):
    tracks = _same_title(app)
    app.load({1: tracks[1], 2: tracks[2]}, {"A": [1, 2]})
    app.press(app.sync_btn)
    app.load(tracks, {"A": [1, 2, 3]})
    app.calculate_new_tracks_for_selected()
    text = app.analysis_text.get("1.0", "end")
    assert "Will be saved as: Intro -03.flac" in text and "  New tracks: 1" in text
    assert "No orphaned tracks found" in text                 # the numbered files are not reported as removed


def test_a_library_from_before_the_name_record_is_recognised_by_its_audio(app):
    tracks = _same_title(app)
    app.load(tracks, {"A": [1, 2, 3]})
    app.press(app.sync_btn)
    before = app.files()
    (app.library / "Intro -01.flac").rename(app.library / "x")      # swap two files, forget the record
    (app.library / "Intro -03.flac").rename(app.library / "Intro -01.flac")
    (app.library / "x").rename(app.library / "Intro -03.flac")
    names_mod.forget_names(str(app.library))
    swapped = app.files()
    assert swapped != before
    log = app.press(app.sync_btn)
    assert app.files() == swapped and app.exported() == {1: 400, 2: 800, 3: 1200}
    assert "Files copied: 0" in log
