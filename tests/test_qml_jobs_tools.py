"""The tools that run in the bar at the bottom of the hub, really run there: on made-up projects and music in a temporary folder."""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import wave
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "modules")]
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ftp_stand_in import Server
from test_traktor_tags import _xml

WINSCP = next((p for p in (Path(r"C:\Program Files (x86)\WinSCP\winscp.com"), Path(r"C:\Program Files\WinSCP\winscp.com")) if p.is_file()), None)
PROFILE = Path(os.environ["FASTRACK_APPDATA"])


def until(check, job=None, seconds=20):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, ("timed out", job and (job.state_, job.words, lines(job)[-15:]))
        QTest.qWait(5)
        time.sleep(0.01)


@pytest.fixture
def bar(tmp_path, monkeypatch):
    """Starts a tool as a job, the way the hub does: bar(script, folder or option...)."""
    app = QApplication.instance() or QApplication([])
    import rack_settings
    from qml_hub import jobs
    from shared_tool_command import ENV, tool_command
    from ui_script_runner import console_python
    monkeypatch.setenv(ENV, "qml")
    settings = rack_settings.get_rack_settings()
    old = dict(settings.config["drives"])
    for name in ("Active/Web", "Archive"):
        (tmp_path / name).mkdir(parents=True)
    settings.config["drives"].update(work=str(tmp_path / "Active"), active_base=str(tmp_path / "Active"), archive_base=str(tmp_path / "Archive"))
    settings.save()
    opened, windows = [], []
    monkeypatch.setattr(jobs.webbrowser, "open", opened.append)
    bar = jobs.Jobs(lambda *_: None, lambda *a: windows.append(a))

    def start(script, *args):
        job = bar.start(script, script, tool_command(ROOT / "modules" / f"PipelineScript_{script}.py", *map(str, args), python=console_python()),
                        window=lambda extra: windows.append(extra))
        job.seen = []
        job.changed.connect(lambda: job.seen.append(job.words))
        return job

    def run(script, *args):
        job = start(script, *args)
        until(lambda: not job.running, job)
        return job
    yield type("Bar", (), dict(start=staticmethod(start), run=staticmethod(run), stop=staticmethod(lambda job: bar.stop(job.id)),
                               opened=opened, windows=windows))
    for job in bar._all:
        if job.running:
            job.program.end(now=True)
    settings.config["drives"].update(old)
    settings.save()
    assert app is not None


def lines(job):
    return [r["line"] for r in job.log_.rows]


# ----- websites

@pytest.fixture
def site(tmp_path):
    folder = tmp_path / "Active" / "Web" / "my site"
    dev, export = folder / "02_Development", folder / "03_Publish" / "site"
    (dev / "node_modules").mkdir(parents=True)
    export.mkdir(parents=True)
    (dev / "package.json").write_text(json.dumps({"name": "x", "version": "1.0.0", "scripts": {"docs:dev": "node server.js", "docs:build": "node build.js"}}))
    (dev / "server.js").write_text("const s = require('http').createServer((q, r) => r.end('hi'));\ns.listen(0, () => console.log("
                                   "'  \\u001b[32m➜\\u001b[39m  Local:   http://localhost:\\u001b[1m' + s.address().port + '\\u001b[22m/docs/'));", encoding="utf-8")
    (dev / "build.js").write_text("if (require('fs').existsSync('broken')) { console.error('build error:'); "
                                  "console.error('[vitepress] 2 dead link(s) found.'); process.exit(1); }\nconsole.log('build complete');")
    return type("Site", (), dict(folder=folder, dev=dev, export=export))


@pytest.mark.skipif(not (shutil.which("node") and shutil.which("npm")), reason="needs Node.js")
def test_dev_server_and_build(bar, site):
    server = bar.start("Web_DevServer", site.folder)
    until(lambda: server.address_)
    assert server.address_.endswith("/docs/") and bar.opened == [server.address_]       # on the port it says, whichever that is
    assert urllib.request.urlopen(server.address_).read() == b"hi"
    address = server.address_
    bar.stop(server)
    until(lambda: not server.running)
    with pytest.raises(OSError):
        urllib.request.urlopen(address, timeout=2)
    build = bar.run("Web_DevServer", site.folder, "--build")
    assert build.state_ == "done" and build.words.startswith("Built in ") and "build complete" in lines(build)
    (site.dev / "broken").write_text("")
    build = bar.run("Web_DevServer", site.folder, "--build")
    assert (build.state_, build.words) == ("failed", "[vitepress] 2 dead link(s) found.")
    (site.dev / "node_modules").rmdir()
    assert "npm install" in bar.run("Web_DevServer", site.folder, "--build").words


@pytest.mark.skipif(not (shutil.which("node") and shutil.which("npm")), reason="needs Node.js")
def test_closing_fastrack_stops_what_it_runs(site, tmp_path):
    """The whole program, from its start to its end."""
    script = tmp_path / "close.py"
    script.write_text(f"""import sys, time
sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / "modules")!r}, {str(ROOT / "tests")!r}]
import fastrack_hub, qml_tool_driver
from PySide6.QtCore import QTimer
create, seen = fastrack_hub.create, {{}}

def watched(live=True):
    from qml_hub import jobs
    from shared_tool_command import tool_command
    from ui_script_runner import console_python
    jobs.webbrowser.open = lambda address: None
    made = create(live=False)
    window, hub = made[2:]

    def look():
        if job.address_:
            seen["address"] = job.address_
            window.close()
        else:
            QTimer.singleShot(20, look)
    job = hub.jobs.start("dev", "Dev Server", tool_command({str(ROOT / "modules" / "PipelineScript_Web_DevServer.py")!r}, {str(site.folder)!r}, python=console_python()))
    look()
    return made
fastrack_hub.create = watched
sys.argv = ["fastrack_hub.py"]
code = fastrack_hub.main()
print(code, seen["address"], flush=True)
qml_tool_driver.leave(code)
""", encoding="utf-8")
    done = subprocess.run([sys.executable, "-X", "utf8", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    last = done.stdout.splitlines()[-1].split()         # before it the log
    assert last[0] == "0" and last[1].startswith("http://localhost:"), done.stdout + done.stderr
    with pytest.raises(OSError):
        urllib.request.urlopen(last[1], timeout=2)


@pytest.mark.skipif(WINSCP is None, reason="needs WinSCP")
def test_publish(bar, site, tmp_path):
    """With the real WinSCP, to a stand-in server on this computer."""
    assert bar.run("Web_PublishStatic", tmp_path / "another folder").state_ == "stopped"
    assert bar.run("Web_PublishStatic", site.folder).state_ == "stopped"
    assert bar.windows == [[], ["--settings"]]          # no such site, no login: its window says so

    remote, config = tmp_path / "remote", PROFILE / "web_publish_config.json"
    remote.mkdir()
    server = Server(remote)
    big = os.urandom(3_000_000)
    for name, content in {"index.html": b"hello", "\u00c1\u00e9 \u00fcber.html": b"accents", "big.bin": big}.items():
        (site.export / name).write_bytes(content)
    before = time.time() - 60
    for path in site.export.iterdir():                  # built a minute ago, after the last change
        os.utime(path, (before, before))
    for path in site.dev.rglob("*"):
        os.utime(path, (before - 60, before - 60))

    def publish(run=bar.run):
        settings = json.loads(config.read_text(encoding="utf-8"))
        settings["sites"]["my site"]["ftp"] = {"protocol": "ftp", "host": "127.0.0.1", "port": server.port, "username": "someone",
                                               "password": "made up", "remote_path": "/"}
        config.write_text(json.dumps(settings), encoding="utf-8")
        time.sleep(1 - time.time() % 1)                 # the backups are named after the second they are made in
        return run("Web_PublishStatic", site.folder)
    (remote / "old.html").write_text("x")
    server.slow = 0.05
    first = publish(bar.start)
    until(lambda: (remote / "big.bin").exists() and (remote / "big.bin").stat().st_size > 100_000)
    bar.stop(first)
    until(lambda: not first.running)
    assert (first.state_, first.words) == ("stopped", "Stopped during the upload: publish again to finish")
    until(lambda: "big.bin" in server.stored)
    assert (remote / "big.bin").stat().st_size < len(big)

    server.slow = 0
    job = publish()
    assert job.state_ == "done", lines(job)
    assert {p.name: p.read_bytes() for p in remote.iterdir()} == {p.name: p.read_bytes() for p in site.export.iterdir()}
    assert any(w.startswith("Step 3 of 5: FTP Upload") for w in job.seen)
    assert any(line.startswith("\u00c1\u00e9 \u00fcber.html ") for line in lines(first) + lines(job))
    assert "made up" not in "\n".join(lines(job))
    assert publish().words == "Published, nothing had changed"
    (site.export / "index.html").write_text("hello again")
    os.utime(site.export / "index.html", (before + 30, before + 30))
    (site.export / "big.bin").unlink()
    assert publish().words == "Published, 1 file uploaded, 1 file removed"
    assert len(list((tmp_path / "Active" / "Web" / "_Backups" / "my site").glob("pub_*.zip"))) >= 1
    import tempfile
    assert not list(Path(tempfile.gettempdir()).glob("fastrack_winscp_*"))      # they have the password in them


@pytest.mark.skipif(not WINSCP, reason="needs WinSCP")
def test_publishing_a_site_leaves_the_ones_in_its_folder_alone(bar, site, tmp_path):
    """With the real WinSCP: it removes what is gone from this site, and nothing of the site that is uploaded below it."""
    remote, config = tmp_path / "remote", PROFILE / "web_publish_config.json"
    for name in ("www/hobi/pages/a.html", "www/hobi/index.html", "www/gone/old.html"):
        (remote / name).parent.mkdir(parents=True, exist_ok=True)
        (remote / name).write_text("x")
    (tmp_path / "Active" / "Web" / "hobi" / "03_Publish").mkdir(parents=True)
    (site.export / "index.html").write_text("hello")
    (site.dev / "package.json").unlink()                # nothing to build
    server = Server(remote)
    login = {"protocol": "ftp", "host": "127.0.0.1", "port": server.port, "username": "someone", "password": "made up"}
    config.write_text(json.dumps({"winscp_path": str(WINSCP), "sites": {
        "my site": {"ftp": {**login, "remote_path": "/www"}}, "hobi": {"ftp": {**login, "remote_path": "/www/hobi"}}}}), encoding="utf-8")
    job = bar.run("Web_PublishStatic", site.folder)
    assert job.state_ == "done", lines(job)
    left = {p.relative_to(remote).as_posix() for p in remote.rglob("*") if p.is_file()}
    assert left == {"www/index.html", "www/hobi/index.html", "www/hobi/pages/a.html"}


# ----- music

def test_traktor_drive_sync(bar, tmp_path):
    library, drive = tmp_path / "DJ Library", tmp_path / "drive" / "DJ Transfer"
    library.mkdir()
    (tmp_path / "DJ Library.xml").write_text("<plist/>")
    for i in range(12):
        (library / f"{i}.flac").write_text("x")
    settings = PROFILE / "traktor_drive_sync_config.json"
    settings.write_text(json.dumps({"last_mode": "export", "export_library": str(library), "export_xml": str(tmp_path / "DJ Library.xml"),
                                    "export_bundle": str(drive), "export_playlists": False, "export_prune": True}))
    try:
        assert bar.run("Audio_TraktorDriveSync", "--auto-run").words == "12 copied"
        assert "traktor_drive_sync" in json.loads((PROFILE / "data_runs.json").read_text())
        (library / "0.flac").unlink()
        (library / "new.flac").write_text("y")
        assert bar.run("Audio_TraktorDriveSync", "--auto-run").words == "1 copied, 11 unchanged, 1 removed"
        for i in range(3000):
            (library / f"more {i}.flac").write_text("x")
        manifest = (drive / "bundle.json").read_bytes()
        job = bar.start("Audio_TraktorDriveSync", "--auto-run")
        until(lambda: job.part_ > 0)
        bar.stop(job)
        until(lambda: not job.running)
        assert job.state_ == "stopped" and job.words.startswith("Stopped at ") and job.words.endswith(" of 3012")
        assert (drive / "bundle.json").read_bytes() == manifest         # the other computer still finds a whole one
    finally:
        settings.unlink()


def test_traktor_music_sync(bar, tmp_path):
    music, library, settings = tmp_path / "Music", tmp_path / "DJ Library", PROFILE / "traktor_sync_config.json"
    music.mkdir()

    def song(name):
        with wave.open(str(music / name), "wb") as file:
            file.setparams((1, 2, 8000, 0, "NONE", ""))
            file.writeframes(b"\0\1" * 800)
        return music / name

    def collection(n):
        tracks = {i: (song(f"track {i}.wav"), f"Track {i}", "House") for i in range(1, n + 1)}
        _xml(tmp_path / "iTunes.xml", tracks, {"1 Set": list(tracks)})
    collection(3)
    settings.write_text(json.dumps({"itunes_xml_path": str(tmp_path / "iTunes.xml"), "dj_library_path_local": str(library),
                                    "export_xml_path_local": str(tmp_path / "DJ Library.xml"), "selected_playlists": ["1 Set"],
                                    "playlist_doctor_enabled": False, "protect_traktor_referenced": False}))
    try:
        job = bar.run("Audio_TraktorSync", "--auto-run")
        assert (job.state_, job.words) == ("done", "3 copied"), lines(job)
        assert len(list(library.glob("*.*"))) >= 3 and "Reading the iTunes library" in job.seen
        assert bar.run("Audio_TraktorSync", "--auto-run").words == "3 unchanged"
        collection(40)
        exported = (tmp_path / "DJ Library.xml").read_bytes()
        job = bar.start("Audio_TraktorSync", "--auto-run")
        until(lambda: job.part_ > 0, job)
        bar.stop(job)
        until(lambda: not job.running, job)
        assert job.state_ == "stopped" and "was not changed" in job.words and any(w.startswith("Checking file names: ") for w in job.seen)
        assert (tmp_path / "DJ Library.xml").read_bytes() == exported
    finally:
        settings.unlink()


def test_poweramp_sync(bar, tmp_path):
    """To a folder: a phone would need adb, see test_poweramp_sync.py."""
    music, phone, settings = tmp_path / "Music", tmp_path / "phone", PROFILE / "poweramp_sync_config.json"

    def collection(n):
        (music / "Album").mkdir(parents=True, exist_ok=True)
        (music / "Album" / "cover.jpg").write_bytes(b"\xff\xd8\xff")       # without one it looks in every track, with ffprobe
        tracks = {i: (music / "Album" / f"{i}.mp3", f"Track {i}", "House") for i in range(1, n + 1)}
        for path, _title, _genre in tracks.values():
            path.write_bytes(b"x")
        _xml(tmp_path / "iTunes.xml", tracks, {"1 Set": list(tracks)})
    collection(12)
    settings.write_text(json.dumps({"itunes_xml_path": str(tmp_path / "iTunes.xml"), "source_music_prefix": f"{music}\\",
                                    "sync_target": "local", "music_destination_path": str(phone), "destination_path": str(phone / "Playlists"),
                                    "convert_to_opus": False, "playlist_doctor_enabled": False, "audiobooks_source_path": str(tmp_path / "none")}))
    try:
        job = bar.run("Audio_PowerAmpSync", "--auto-run")
        assert (job.state_, job.words) == ("done", "12 copied \u00b7 1 playlist"), lines(job)
        assert (phone / "Playlists" / "1 Set.m3u").is_file()
        collection(11)
        gone = "1 failed" if sys.platform == "linux" else "1 removed"       # there is no Recycle Bin: it says so
        assert bar.run("Audio_PowerAmpSync", "--auto-run").words == f"11 unchanged, {gone} \u00b7 1 playlist"
        assert (phone / "Album" / "cover.jpg").exists(), "the other songs in the folder keep their cover"
        collection(3000)
        job = bar.start("Audio_PowerAmpSync", "--auto-run")
        until(lambda: job.part_ > 0, job)
        bar.stop(job)
        until(lambda: not job.running, job)
        assert job.state_ == "stopped" and job.words.startswith("Stopped at ") and job.words.endswith(" of 3000")
        assert (phone / "Playlists" / "1 Set.m3u").read_text(encoding="utf-8-sig").count("#EXTINF") == 11
        settings.write_text(json.dumps({**json.loads(settings.read_text()), "music_destination_path": ""}))
        assert bar.run("Audio_PowerAmpSync", "--auto-run").state_ == "stopped" and bar.windows == [[]]
    finally:
        settings.unlink()


def test_a_tool_that_is_not_set_up_opens_its_window(bar):
    """Never do this with Music Sync: without a library in its settings it looks for one in the usual places, also on M:, and
    would find that of whoever runs the tests."""
    assert bar.run("Audio_TraktorPlaylistSync", "--auto-run").state_ == "stopped"
    assert bar.windows == [[]]
