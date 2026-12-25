"""The one-click run of Sync to PowerAmp (--auto-run), on a made-up phone: no adb and no ffmpeg is started."""
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import PipelineScript_Audio_PowerAmpSync as pa  # noqa: E402
from test_traktor_tags import _xml  # noqa: E402

MUSIC = "/storage/emulated/0/Music"


@pytest.fixture
def phone(tmp_path, monkeypatch, tk_window, _tk_session_root):
    """.files is what is on it, .run() is one click. .said has what the hub's bar hears."""
    music = tmp_path / "Music"
    music.mkdir()
    tracks = {}
    for i in range(1, 4):
        (music / f"{i}.mp3").write_bytes(b"x")
        tracks[i] = (music / f"{i}.mp3", f"Track {i}", "House")
    _xml(tmp_path / "iTunes.xml", tracks, {"1 Mix": [1, 2], "2 Other/Mix": [2, 3], "Not this one": [1]})
    config = tmp_path / "config.json"                                     # never the real settings file
    monkeypatch.setattr(pa.ConfigManager.__init__, "__defaults__", (str(config),))
    pa.ConfigManager().update_settings(
        itunes_xml_path=str(tmp_path / "iTunes.xml"), source_music_prefix=f"{music}\\", sync_target="adb",
        audiobooks_source_path=str(tmp_path / "no books"), playlist_doctor_enabled=False)
    phone = SimpleNamespace(files={}, devices=[("PHONE", "device")], said=[], pushes=[], broken=False, stop_at=None, config=config)

    def push(app, local, remote):
        assert app.adb_device_id == "PHONE"
        phone.pushes.append(remote)
        if phone.stop_at == len(phone.pushes):
            pa.shared_job.stopping.set()                                  # what on_stop does in a job
            app.syncing = False
        if phone.broken:
            return False, "no space left"
        phone.files[remote] = Path(local).read_bytes()
        return True, ""

    App = pa.PowerAmpSyncApp
    monkeypatch.setattr(App, "_find_adb", lambda self: setattr(self, "adb_path", "no such adb"))
    monkeypatch.setattr(App, "_list_adb_devices", lambda self: list(phone.devices))
    monkeypatch.setattr(App, "_get_adb_device_name", lambda self, device: "Pixel")
    monkeypatch.setattr(App, "_adb_push", push)
    monkeypatch.setattr(App, "_adb_list_files", lambda self, folder, matching="": [
        f[len(folder.rstrip("/")) + 1:] for f, data in phone.files.items()
        if not matching or f.endswith("/cover.jpg") and len(data) > pa.COVER_MAX_BYTES])
    monkeypatch.setattr(App, "_adb_delete", lambda self, path: phone.files.pop(path, None) is not None)
    monkeypatch.setattr(App, "_adb_rmdir_empty", lambda self, path: True)
    monkeypatch.setattr(App, "_check_ffmpeg", lambda self: True)
    monkeypatch.setattr(App, "_convert_to_opus", lambda self, source, dest: bool(Path(dest).write_bytes(b"opus")))
    monkeypatch.setattr(App, "_ensure_cover_art_adb", lambda self, *a: False)
    for name in ("showinfo", "showerror", "showwarning", "askyesno"):     # run_headless replaces some: put back afterwards
        monkeypatch.setattr(pa.messagebox, name, lambda *a, _n=name, **k: pytest.fail(f"{_n}: {a}"))
    for name in ("result", "problem", "needs_window"):
        monkeypatch.setattr(pa.shared_job, name, lambda *a, _n=name, **k: phone.said.append((_n, a[0], *k.values())))

    def root():
        """One Tk per run (conftest.py): a window of it, with its main loop."""
        window = pa.tk.Toplevel(tk_window)
        window.mainloop, window.quit = _tk_session_root.mainloop, _tk_session_root.quit
        return window
    monkeypatch.setattr(pa.tk, "Tk", root)
    pa.shared_job.stopping.clear()

    def run():
        phone.said.clear()
        phone.pushes.clear()
        return pa.run_headless()
    phone.run = run
    yield phone
    pa.shared_job.stopping.clear()


def test_one_click_syncs_the_music_and_the_playlists(phone):
    assert phone.run() is True
    assert phone.said == [("result", "3 copied \u00b7 2 playlists", False)]
    assert sorted(phone.files) == [f"{MUSIC}/{f}" for f in ("1.opus", "2.opus", "3.opus", "Playlists/1 Mix.m3u", "Playlists/2 Other_Mix.m3u")]
    assert f"{MUSIC}/1.opus" in phone.files[f"{MUSIC}/Playlists/1 Mix.m3u"].decode("utf-8-sig")
    phone.files[f"{MUSIC}/gone.opus"] = b""
    phone.files[f"{MUSIC}/Playlists/gone.m3u"] = b""
    assert phone.run() is True
    assert phone.said == [("result", "3 unchanged, 2 removed \u00b7 2 playlists", False)]
    assert not any("gone" in f for f in phone.files)


def test_it_syncs_the_playlists_of_the_last_preset(phone):
    pa.ConfigManager().update_settings(active_preset="Phone", playlist_presets={"Phone": {"playlists": ["Not this one"], "mode": "include"}})
    assert phone.run() is True
    assert phone.said == [("result", "1 copied \u00b7 1 playlist", False)]


def test_a_cover_that_is_fine_is_left_alone(phone, monkeypatch):
    """Sizes are asked in bytes: in blocks, the find of a new Android (toybox) says yes to every file."""
    asked, large = [], []
    there = pa.PowerAmpSyncApp._adb_list_files
    monkeypatch.setattr(pa.PowerAmpSyncApp, "_adb_list_files", lambda self, folder, matching="": asked.append(matching) or there(self, folder, matching))
    monkeypatch.setattr(pa.PowerAmpSyncApp, "_ensure_cover_art_adb", lambda self, *a: large.append(a[-1]) or False)
    phone.files.update({f"{MUSIC}/cover.jpg": b"x", f"{MUSIC}/Big/cover.jpg": b"x" * (pa.COVER_MAX_BYTES + 1)})
    assert phone.run() is True
    assert asked == ["", f"-name cover.jpg -size +{pa.COVER_MAX_BYTES}c"] and large[0] == {"big/cover.jpg"}


def test_other_capitals_on_the_phone_are_the_same_song(phone, monkeypatch):
    """It was copied again, and then deleted: Android has one folder for both."""
    assert phone.run() is True
    monkeypatch.setattr(pa.PowerAmpSyncApp, "_get_relative_path", lambda self, path: f"Charli XCX/{Path(path).name}")
    for i in (1, 2, 3):
        phone.files[f"{MUSIC}/Charli xcx/{i}.opus"] = phone.files.pop(f"{MUSIC}/{i}.opus")
    phone.files[f"{MUSIC}/Charli xcx/cover.jpg"] = phone.files[f"{MUSIC}/Charli xcx/gone.opus"] = b"x"
    assert phone.run() is True
    assert phone.said == [("result", "3 unchanged, 1 removed \u00b7 2 playlists", False)]
    assert sorted(f for f in phone.files if "Charli" in f) == [f"{MUSIC}/Charli xcx/{f}" for f in ("1.opus", "2.opus", "3.opus", "cover.jpg")]


def test_the_playlists_stay_when_it_is_stopped_after_the_clean_up(phone, monkeypatch):
    assert phone.run() is True
    before = dict(phone.files)
    phone.files[f"{MUSIC}/gone.opus"] = b""

    def stop_now(app, path):
        app.syncing = False
        pa.shared_job.stopping.set()
        return phone.files.pop(path, None) is not None
    monkeypatch.setattr(pa.PowerAmpSyncApp, "_adb_delete", stop_now)
    assert phone.run() is False
    assert phone.files == before and phone.said == []


def test_stop_ends_after_the_file_it_is_on(phone):
    phone.stop_at = 1
    phone.files[f"{MUSIC}/gone.opus"] = b""
    assert phone.run() is False
    assert len(phone.pushes) == 1 and f"{MUSIC}/gone.opus" in phone.files and phone.said == []


def test_stop_before_it_began(phone, monkeypatch):
    monkeypatch.setattr(pa, "run_doctor_preflight", lambda *a, **k: pa.shared_job.stopping.set() or {})
    assert phone.run() is False
    assert phone.pushes == [] and phone.said == []


def test_what_went_wrong_asks_for_attention(phone, tmp_path):
    (tmp_path / "Music" / "3.mp3").unlink()
    assert phone.run() is True
    assert phone.said == [("result", "2 copied, 1 failed \u00b7 2 playlists", True)]
    phone.files.update({f"{MUSIC}/old {i}.opus": b"" for i in range(40)})
    phone.run()
    assert phone.said == [("result", "2 unchanged, 1 failed \u00b7 2 playlists \u00b7 40 extra files not removed, that is a lot: open its window to choose", True)]


@pytest.mark.parametrize("devices, says", [
    ([], "No Android device connected. Plug in the phone and enable USB debugging."),
    ([("PHONE", "unauthorized")], "accept the USB-debugging prompt on the phone"),
])
def test_without_a_phone_it_says_what_to_do(phone, devices, says):
    phone.devices = devices
    assert phone.run() is False
    [(kind, text)] = phone.said
    assert kind == "problem" and says in text and "\n" not in text and phone.pushes == []


def test_what_is_not_filled_in_opens_the_window(phone, tmp_path):
    pa.ConfigManager().update_settings(active_preset="Empty", playlist_presets={"Empty": {"playlists": [], "mode": "include"}})
    assert phone.run() is False
    assert [kind for kind, _text in phone.said] == ["needs_window"] and phone.pushes == []


def test_a_phone_that_is_unplugged_ends_the_sync(phone, monkeypatch):
    """Not a line per track, each after its conversion."""
    monkeypatch.undo()                                                    # the real _adb_push, on a made-up adb
    app = SimpleNamespace(adb_device_id="PHONE", adb_path="no such adb", _require_adb_device=lambda: (True, ""), _adb_cmd=lambda *a: list(a))
    monkeypatch.setattr(pa.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stderr=b"device 'PHONE' not found"))
    app._list_adb_devices = lambda: [("PHONE", "device")]
    assert pa.PowerAmpSyncApp._adb_push(app, "a", "/b/a") == (False, "device 'PHONE' not found")
    app._list_adb_devices = lambda: []
    with pytest.raises(pa.PhoneGone):
        pa.PowerAmpSyncApp._adb_push(app, "a", "/b/a")


def test_an_error_during_the_sync_ends_it(phone, monkeypatch):
    def gone(*_):
        raise pa.PhoneGone
    monkeypatch.setattr(pa.PowerAmpSyncApp, "_adb_push", gone)
    assert phone.run() is False
    [(kind, text)] = phone.said
    assert kind == "problem" and text.startswith("The phone is no longer connected.")


def test_a_sync_in_the_window_is_remembered_for_the_next_click(phone, tk_window, monkeypatch):
    shown = []
    for name in ("showinfo", "askyesno"):
        monkeypatch.setattr(pa.messagebox, name, lambda *a, **k: shown.append(a[0]) or True)
    # Its thread runs here: Tk wants a main loop for a real one.
    monkeypatch.setattr(pa, "threading", SimpleNamespace(Thread=lambda target, daemon: SimpleNamespace(start=lambda: None, work=target)))
    app = pa.PowerAmpSyncApp(tk_window)
    app._load_playlists()
    app.bitrate_var.set("96k")
    app._start_sync()
    app.worker.work()
    tk_window.update()
    assert shown == ["Confirm Sync", "Sync Complete"] and pa.ConfigManager().settings.opus_bitrate == "96k"
    app.bitrate_var.set("64k")
    app._start_sync()
    app._cancel_sync()
    app.worker.work()
    tk_window.update()
    assert shown[2:] == ["Confirm Sync", "Sync Cancelled"] and pa.ConfigManager().settings.opus_bitrate == "96k"


@pytest.fixture
def window(phone, tk_window, monkeypatch):
    """.sync() is Start Sync in its window; .said is what it asked, .answers what the user says to that."""
    window = SimpleNamespace(said=[], answers={"askyesno": True, "askyesnocancel": None})
    for name in ("showinfo", "askyesno", "askyesnocancel"):
        monkeypatch.setattr(pa.messagebox, name, lambda title, text, _n=name, **k: window.said.append((title, text)) or window.answers.get(_n))
    monkeypatch.setattr(pa, "threading", SimpleNamespace(Thread=lambda target, daemon: SimpleNamespace(start=lambda: None, work=target)))
    app = pa.PowerAmpSyncApp(tk_window)
    app._load_playlists()

    def sync():
        window.said.clear()
        app.worker = None
        app._start_sync()
        if app.worker is not None:
            app.worker.work()
            tk_window.update()
    window.sync = sync
    return window


def test_the_window_says_how_many_songs_it_will_remove(phone, window):
    window.sync()
    assert "Nothing on the phone will be removed" in window.said[0][1]
    phone.files.update({f"{MUSIC}/gone {i}.opus": b"" for i in range(2)} | {f"{MUSIC}/Playlists/gone.m3u": b"", f"{MUSIC}/cover.jpg": b""})
    window.answers["askyesno"] = False
    window.sync()
    assert [t for t, _ in window.said] == ["Confirm Sync"] and "2 songs and 1 other file on the phone will be removed" in window.said[0][1]
    assert f"{MUSIC}/gone 1.opus" in phone.files, "not without a yes"
    window.answers["askyesno"] = True
    window.sync()
    assert not any("gone" in f for f in phone.files)


@pytest.mark.parametrize("answer, titles, gone, synced", [
    (None, ["Remove This Many?"], False, False),
    (False, ["Remove This Many?", "Confirm Sync", "Sync Complete"], False, True),
    (True, ["Remove This Many?", "Confirm Sync", "Sync Complete"], True, True),
])
def test_the_window_asks_before_it_removes_a_lot(phone, window, answer, titles, gone, synced):
    old = {f"{MUSIC}/old {i}.opus": b"" for i in range(40)}
    phone.files.update(old)
    window.answers["askyesnocancel"] = answer
    window.sync()
    assert [t for t, _ in window.said] == titles and "40 songs of the 40 files on the phone" in window.said[0][1]
    assert (not old.keys() & phone.files.keys()) is gone and (old.keys() <= phone.files.keys()) is not gone
    assert (f"{MUSIC}/1.opus" in phone.files) is synced


def test_what_is_a_lot():
    app = object.__new__(pa.PowerAmpSyncApp)
    assert [app._is_a_lot(*n) for n in ((25, 30), (3, 10), (30, 2000), (200, 2000), (201, 2000), (0, 0))] == [True, False, False, False, True, False]


@pytest.mark.parametrize("folder, root, inside", [
    (f"{MUSIC}/Playlists", MUSIC, "Playlists"), ("D:/Poweramp/Playlist", "D:\\Poweramp\\", "Playlist"), (MUSIC, MUSIC, ""),
    ("D:/Poweramp Lists", "D:/Poweramp", None), ("/storage/emulated/0/Playlists", MUSIC, None),
])
def test_playlists_in_the_music_folder(folder, root, inside):
    assert pa.PowerAmpSyncApp._path_inside(folder, root) == inside


@pytest.mark.skipif(sys.platform == "win32", reason="only a Mac's paths start with /")
@pytest.mark.parametrize("prefix", ["/Users/me/Music/", "Users/me/Music/"])
def test_a_macs_paths_keep_their_first_slash(prefix):
    app = pa.Plan(pa.SyncSettings(source_music_prefix=prefix))
    tracks = "".join(f"<key>{i}</key><dict><key>Location</key><string>{where}</string></dict>" for i, where in enumerate(
        ("file:///Users/me/Music/House/A%20b.mp3", "file://localhost/Users/me/Music/House/A%20b.mp3", "file://localhost/M:/House/c.mp3")))
    app._build_tracks_dict(pa.ET.fromstring(f"<dict><key>Tracks</key><dict>{tracks}</dict></dict>"))
    assert [t["location"] for t in app.tracks_dict.values()] == ["/Users/me/Music/House/A b.mp3"] * 2 + ["M:/House/c.mp3"]
    assert app._get_relative_path("/Users/me/Music/House/A b.mp3") == "House/A b.mp3"


def test_a_cover_stays_when_all_songs_in_its_folder_are_new(phone, monkeypatch):
    """They were renamed: the old ones go, and the clean-up took the cover with them."""
    phone.files.update({f"{MUSIC}/old name.opus": b"", f"{MUSIC}/Gone/a.opus": b"", f"{MUSIC}/Gone/cover.jpg": b"x"})
    monkeypatch.setattr(pa.PowerAmpSyncApp, "_wanted_files", lambda self, *a: {"Album/new name.opus"})
    phone.files.update({f"{MUSIC}/Album/old name.opus": b"", f"{MUSIC}/Album/cover.jpg": b"x"})
    assert phone.run() is True
    assert f"{MUSIC}/Album/old name.opus" not in phone.files and f"{MUSIC}/Album/cover.jpg" in phone.files
    assert not any("/Gone/" in f for f in phone.files)


@pytest.fixture
def album(tmp_path):
    """An album's folder, and an app that says what it pushed (in .pushed, by path on the phone) and wrote in its log."""
    folder = tmp_path / "Album 100%d"
    folder.mkdir()
    app = object.__new__(pa.PowerAmpSyncApp)
    app.pushed, app.log = {}, []
    app._append_sync_text = app.log.append
    app._adb_push = lambda local, remote: app.pushed.update({remote: Path(local).read_bytes()}) or (True, "")
    return SimpleNamespace(folder=folder, song=folder / "song.mp3", app=app)


def _ffmpeg(*args):
    pa.subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def _image(path, color, size):
    _ffmpeg("-f", "lavfi", "-i", f"color={color}:s={size}x{size}", "-frames:v", 1, "-update", 1, path)


def _pixel_and_size(data, tmp_path):
    """The strongest of red, green and blue in it, and how wide it is."""
    image_lib = pytest.importorskip("PIL.Image")
    (tmp_path / "pushed.jpg").write_bytes(data)
    with image_lib.open(tmp_path / "pushed.jpg") as image:
        assert image.format == "JPEG"
        pixel = image.convert("RGB").getpixel((5, 5))
        return "red green blue".split()[pixel.index(max(pixel))], image.width


needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")


@needs_ffmpeg
@pytest.mark.parametrize("on_phone, too_large, pushes", [(set(), set(), True), ({"a/cover.jpg"}, set(), False), ({"a/cover.jpg"}, {"a/cover.jpg"}, True)])
def test_a_large_cover_in_a_song_gets_to_the_phone_small(album, tmp_path, on_phone, too_large, pushes):
    _image(tmp_path / "in it.png", "red", 3000)
    _ffmpeg("-f", "lavfi", "-i", "sine=d=0.2", "-i", tmp_path / "in it.png", "-map", 0, "-map", 1, "-c:v", "copy", "-disposition:v", "attached_pic", album.song)
    assert album.app._ensure_cover_art_adb(str(album.song), "/M/A", "A/song.opus", on_phone, set(), too_large) is pushes
    assert [_pixel_and_size(d, tmp_path) for d in album.app.pushed.values()] == [("red", pa.COVER_PIXELS)] * pushes


@needs_ffmpeg
def test_which_image_is_the_cover(album, tmp_path):
    album.song.write_bytes(b"no picture")
    dest = tmp_path / "Phone 50%d" / "A"

    def cover():
        (dest / "cover.jpg").unlink(missing_ok=True)
        added = album.app._ensure_cover_art(str(album.song), str(dest), set())
        return added and _pixel_and_size((dest / "cover.jpg").read_bytes(), tmp_path)
    assert cover() is False and "No cover found" in album.app.log[-1]
    _image(album.folder / "back.jpg", "blue", 300)
    assert cover() == ("blue", 300)
    _image(album.folder / "Folder.png", "red", 300)
    assert cover() == ("red", 300)
    (album.folder / "cover.jpg").write_bytes(b"not an image")
    assert cover() == ("red", 300), "the next one when it can't be read"
    assert album.app._ensure_cover_art(str(album.song), str(dest), set()) is False, "there already"


@pytest.mark.skipif(sys.platform == "win32", reason="runs what the phone's shell would")
def test_names_with_quotes_on_the_phone(tmp_path, monkeypatch):
    app = pa.PowerAmpSyncApp.__new__(pa.PowerAmpSyncApp)
    app.adb_path, app.adb_device_id = "adb", "PHONE"
    app._adb_cmd = lambda what, *args: ["sh", "-c", *args] if what == "shell" else ["cp", *args]
    song = tmp_path / "It's $HOME" / "Baby, We're \"on\" `it`.opus"
    (tmp_path / "local.opus").write_bytes(b"x")
    assert app._adb_push(str(tmp_path / "local.opus"), str(song)) == (True, "")
    assert app._adb_exists(str(song)) and app._adb_list_files(str(song.parent)) == [song.name]
    assert app._adb_delete(str(song)) is True and not song.exists()
    assert app._adb_rmdir_empty(str(song.parent)) is True and not song.parent.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="runs what the phone's shell would")
def test_one_look_at_the_phone_says_which_covers_are_too_large(tmp_path):
    app = object.__new__(pa.PowerAmpSyncApp)
    app.adb_path, app.adb_device_id, looks = "adb", "PHONE", []
    app._adb_cmd = lambda _what, command: looks.append(command) or ["sh", "-c", command]
    for name, length in {"It's 5 o'clock/cover.jpg": 5, "Big/cover.jpg": pa.COVER_MAX_BYTES + 1, "Big/1 a.opus": pa.COVER_MAX_BYTES + 1}.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_bytes(b"x" * length)
    files, large = app._adb_scan(f"{tmp_path}/")
    assert sorted(files) == ["Big/1 a.opus", "Big/cover.jpg", "It's 5 o'clock/cover.jpg"] and large == ["Big/cover.jpg"] and len(looks) == 1
    old = app._adb_cmd                                                    # a find without -printf
    app._adb_cmd = lambda what, command: ["false"] if "-printf" in command else old(what, command)
    assert (sorted(app._adb_scan(str(tmp_path))[0]), app._adb_scan(str(tmp_path))[1]) == (sorted(files), large)


def test_songs_are_converted_ahead():
    begun, hold = [], pa.threading.Event()

    def convert(source, dest):
        begun.append(source)
        assert source == "0" or hold.wait(10)
        Path(dest).write_text(source)
        return source != "2"
    ahead = pa.Ahead(convert, [str(i) for i in range(9)], workers=2)
    try:
        assert Path(ahead.take("0")).read_text() == "0"
        assert len(ahead._made) == 2, "not all of them at once: they are large"
        hold.set()
        made = [ahead.take(str(i)) for i in range(1, 7)]
        assert [m and Path(m).read_text() for m in made] == ["1", None, "3", "4", "5", "6"]
        assert Path(ahead.take("not in the list")).exists() and len(begun) == len(set(begun))
    finally:
        folder = Path(ahead._folder)
        ahead.close()
    assert not folder.exists()
