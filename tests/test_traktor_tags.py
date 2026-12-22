"""Traktor Sync's Update Tags button, on real FLAC files in a temporary DJ Library."""
import os
import shutil
import subprocess
import sys
import urllib.parse
from pathlib import Path
from types import SimpleNamespace
from xml.sax.saxutils import escape

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))
import PipelineScript_Audio_TraktorSync as ts  # noqa: E402
import traktor_sync_tags as tags  # noqa: E402

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or not all(shutil.which(t) for t in ("ffmpeg", "ffprobe", "metaflac")),
    reason="needs Windows path semantics, ffmpeg and metaflac")


def _flac(path, title, *extra, seconds=0.1):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"anullsrc=d={seconds}",
                    "-metadata", f"title={title}", str(path)], check=True)
    if extra:
        subprocess.run(["metaflac", *(f"--set-tag={t}" for t in extra), str(path)], check=True)
    os.utime(path, (1_000_000, 1_000_000))
    return path


def _xml(path, tracks, playlists):
    """tracks: {id: (file, title, genre)}, playlists: {name: [ids]}"""
    rows = "".join(
        f"<key>{i}</key><dict><key>Track ID</key><integer>{i}</integer><key>Name</key><string>{escape(t)}</string>"
        f"<key>Genre</key><string>{escape(g)}</string><key>Location</key><string>file://localhost/"
        f"{urllib.parse.quote(str(f).replace(chr(92), '/'))}</string></dict>" for i, (f, t, g) in tracks.items())
    lists = "".join(
        f"<dict><key>Name</key><string>{escape(n)}</string><key>Playlist ID</key><integer>{k}</integer>"
        "<key>Playlist Items</key><array>"
        + "".join(f"<dict><key>Track ID</key><integer>{i}</integer></dict>" for i in ids)
        + "</array></dict>" for k, (n, ids) in enumerate(playlists.items(), 1))
    path.write_text(f"<plist><dict><key>Tracks</key><dict>{rows}</dict><key>Playlists</key>"
                    f"<array>{lists}</array></dict></plist>", encoding="utf-8")


@pytest.fixture
def window(tk_window, tmp_path, monkeypatch):
    """The real window with the worker run in place; .shown collects the message boxes."""
    shown = []
    for name in ("showinfo", "showerror", "showwarning"):
        monkeypatch.setattr(tags.messagebox, name, lambda title, text="", _n=name, **k: shown.append((_n, title, text)))
    monkeypatch.setattr(tags, "run_doctor_preflight", lambda *a, **k: {})
    # Only this module's threads: subprocess needs the real ones.
    monkeypatch.setattr(tags, "threading", SimpleNamespace(
        Thread=lambda target, args=(), daemon=None: SimpleNamespace(start=lambda: target(*args))))
    app = ts.PlaylistSyncUI(tk_window)
    app.config_manager.settings.protect_traktor_referenced = False
    app.shown, app.music, app.library = shown, tmp_path / "Music", tmp_path / "DJ Library"
    app.library.mkdir()
    app.xml = tmp_path / "iTunes.xml"

    def click(tracks, playlists):
        _xml(app.xml, tracks, playlists)
        app.itunes_xml_var.set(str(app.xml))
        app.dj_library_var.set(str(app.library))
        app.load_playlists(silent=True)
        app.select_all_playlists()
        shown.clear()
        app.update_tags_btn.invoke()
        tk_window.update()
        return app.sync_text.get("1.0", "end")

    app.click = click
    return app


def test_button_updates_playlists_and_genre_once(window):
    src = _flac(window.music / "a.flac", "Sirāt")
    out = _flac(window.library / "Sirāt.flac", "Sirāt", "COMMENT=Old", "GENRE=Pop")
    tracks, lists = {1: (src, "Sirāt", "Électro")}, {"Été": [1], "Warm-up": [1]}
    source_bytes = src.read_bytes()
    log = window.click(tracks, lists)
    assert window.read_flac_tags(str(out)) == {"COMMENT": ["Été, Warm-up"], "GENRE": ["Électro"]}
    assert "Updated: 1" in log and window.shown[-1][:2] == ("showinfo", "Tags Updated")
    assert src.read_bytes() == source_bytes
    assert sorted(p.name for p in window.library.iterdir()) == ["Sirāt.flac"]      # nothing left behind
    assert str(window.update_tags_btn["state"]) == "normal" and not window.syncing

    written = out.stat().st_mtime_ns
    assert "Already up to date: 1" in window.click(tracks, lists)
    assert out.stat().st_mtime_ns == written


def test_tracks_that_share_a_title_get_their_own_tags(window):
    """The numbered files are told apart by their audio."""
    one, two = _flac(window.music / "1.flac", "Intro", seconds=0.1), _flac(window.music / "2.flac", "Intro", seconds=0.3)
    outs = {n: window.library / f"Intro -0{n}.flac" for n in (1, 2, 3)}
    shutil.copy2(two, outs[1])
    shutil.copy2(one, outs[2])
    unknown = _flac(outs[3], "Intro", "COMMENT=Keep", seconds=0.5).read_bytes()
    log = window.click({1: (one, "Intro", "House"), 2: (two, "Intro", "Techno")}, {"A": [1], "B": [2]})
    assert window.read_flac_tags(str(outs[1])) == {"COMMENT": ["B"], "GENRE": ["Techno"]}
    assert window.read_flac_tags(str(outs[2])) == {"COMMENT": ["A"], "GENRE": ["House"]}
    assert outs[3].read_bytes() == unknown and "Updated: 2" in log


def test_a_replaced_source_still_reaches_the_library_on_the_next_sync(window):
    src = _flac(window.music / "a.flac", "Track")
    out = _flac(window.library / "Track.flac", "Track")
    os.utime(src, (1_000_500, 1_000_500))
    log = window.click({1: (src, "Track", "House")}, {"A": [1]})
    assert "Waiting for the next sync (source changed): 1" in log
    assert window.find_changed_sources({str(src): str(out)})               # still seen as changed
    assert window.read_flac_tags(str(out)) == {"COMMENT": [], "GENRE": []}


def test_several_genre_tags_are_kept_and_unreadable_files_are_not_written(window):
    src, bad_src = _flac(window.music / "a.flac", "Multi"), _flac(window.music / "b.flac", "Bad")
    out = _flac(window.library / "Multi.flac", "Multi", "COMMENT=A", "GENRE=House", "GENRE=Techno")
    bad = window.library / "Bad.flac"
    bad.write_bytes(b"not a flac")
    log = window.click({1: (src, "Multi", "House; Techno"), 2: (bad_src, "Bad", "Pop")}, {"A": [1, 2]})
    assert window.read_flac_tags(str(out))["GENRE"] == ["House", "Techno"]
    assert bad.read_bytes() == b"not a flac"
    assert "Already up to date: 1" in log and "Errors: 1" in log


def test_cancel_stops_before_the_next_file(window):
    files = {i: (_flac(window.music / f"{i}.flac", f"T{i}"), f"T{i}", "House") for i in (1, 2, 3)}
    for i in files:
        _flac(window.library / f"T{i}.flac", f"T{i}")
    write = window.write_flac_genre_metadata
    window.write_flac_genre_metadata = lambda *a: (write(*a), window._cancel_sync())[0]
    log = window.click(files, {"A": [1, 2, 3]})
    assert "Updated: 1" in log and "Cancelled." in log
    assert window.shown[-1][1] == "Tag Update Cancelled"


def test_missing_tools_are_reported(window, monkeypatch):
    src = _flac(window.music / "a.flac", "A")
    monkeypatch.setattr(tags.shutil, "which", lambda name: None)
    window.click({1: (src, "A", "House")}, {"A": [1]})
    assert window.shown[-1][0] == "showerror" and "metaflac and ffprobe" in window.shown[-1][2]
    assert not window.syncing
