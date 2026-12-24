"""The programs FastRack starts on a Mac: those from Homebrew, and a Terminal window for what asks something or runs until it
is stopped. With stand-ins, so on any system; nothing is started."""
import json
import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT), str(ROOT / "modules")) if p not in sys.path]

import PipelineScript_Audio_Backup as backup  # noqa: E402  (here, as the system it is: the tests below pretend)
import PipelineScript_Web_DevServer as dev  # noqa: E402


@pytest.fixture
def mac(monkeypatch, tmp_path):     # tmp_path: pytest has to make that folder before this pretends, or it fails on Windows
    """As on a Mac. mac.terminals: the scripts that got a Terminal window."""
    terminals = []

    def popen(argv, **_options):
        assert argv[0] == "open" and argv[1].endswith(".command")
        script = Path(argv[1])
        terminals.append(script.read_text(encoding="utf-8"))
        script.unlink()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "Popen", popen)
    return SimpleNamespace(terminals=terminals)


def test_programs_from_homebrew_are_found_from_the_dock_too(mac, monkeypatch):
    from shared_tool_command import find_homebrew
    given = ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]      # all a program gets that wasn't started from a terminal
    monkeypatch.setenv("PATH", os.pathsep.join(given))
    find_homebrew()
    find_homebrew()
    assert os.environ["PATH"].split(os.pathsep) == given + ["/opt/homebrew/bin", "/usr/local/bin"], "after its own, and once"
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("PATH", "as it was")
    find_homebrew()
    assert os.environ["PATH"] == "as it was"


WHICH_APP = """
import ctypes, json, os, sys
cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
P, name = ctypes.c_void_p, ctypes.create_string_buffer(2048)
cf.CFBundleGetMainBundle.restype = P
cf.CFBundleCopyBundleURL.restype, cf.CFBundleCopyBundleURL.argtypes = P, [P]
cf.CFURLGetFileSystemRepresentation.argtypes = [P, ctypes.c_bool, ctypes.c_char_p, ctypes.c_long]
cf.CFURLGetFileSystemRepresentation(cf.CFBundleCopyBundleURL(cf.CFBundleGetMainBundle()), True, name, 2048)
print(json.dumps([os.path.realpath(name.value.decode()), sys.prefix, os.getcwd(), sys.argv[1:],
                  os.path.samefile(sys.executable, sys.argv[1]), "__PYVENV_LAUNCHER__" in os.environ]))
"""


@pytest.mark.skipif(not os.path.exists(os.path.join(sys.base_prefix, "Resources/Python.app")), reason="a Mac's Python only")
def test_fastrack_is_the_app_in_the_dock_and_not_python(tmp_path, monkeypatch):
    """A Mac knows a running program by the app it was started in. As "Python" it got a second icon in the Dock."""
    import make_shortcut
    folder = Path(os.path.realpath(tmp_path)) / "My FastRack"
    folder.mkdir()
    app, hub = folder / "Fastrack.app", folder / "hub.py"
    hub.write_text(WHICH_APP, encoding="utf-8")
    for name, value in (("APP_BUNDLE_PATH", app), ("SCRIPT_DIR", folder), ("TARGET_SCRIPT", hub)):
        monkeypatch.setattr(make_shortcut, name, str(value))
    make_shortcut.build_mac_app()
    make_shortcut.build_mac_app()       # again, over the one that is there

    def start():
        done = subprocess.run([app / "Contents/MacOS/Fastrack", sys.executable, "--copy"], capture_output=True, text=True, timeout=30)
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout)
    rest = [sys.prefix, str(folder), [sys.executable, "--copy"], True, False]
    assert start() == [str(app), *rest]
    link = app / "Contents/MacOS/Python"
    link.unlink()
    link.symlink_to(folder / "a Python that was removed")
    assert start() == [os.path.realpath(os.path.join(sys.base_prefix, "Resources/Python.app")), *rest], "with two icons, but it starts"


@pytest.mark.skipif(sys.platform == "win32", reason="there Windows opens it itself")
def test_a_folder_opens_whatever_its_name_is(tmp_path, monkeypatch):
    """A name is a name, also with characters that mean something to a shell."""
    import project_commands
    from ui_project_details import ProjectDetailsMixin
    given = tmp_path / "given"
    for name in ("open", "xdg-open"):
        (tmp_path / name).write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" >> "{given}"\n')
        (tmp_path / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    folder = tmp_path / "2026-01-02_Caf\u00e9 $HOME `date` 'x' & co"
    folder.mkdir()
    tracker = SimpleNamespace(settings={}, _get_path_for_type=lambda _kind: str(folder), _update_status=lambda *_a: None)
    project_commands.ProjectCommands._open_in_file_manager(tracker, folder)
    project_commands.ProjectCommands._open_document(tracker, folder)
    ProjectDetailsMixin._open_path_in_explorer(tracker, "active")
    assert given.read_text(encoding="utf-8").splitlines() == [str(folder)] * 3


def test_rclone_asks_its_questions_in_a_terminal_window(mac):
    tool = backup.MusicBeeBackupApp.__new__(backup.MusicBeeBackupApp)
    tool.rclone = SimpleNamespace(rclone_path="/opt/homebrew/bin/rclone")
    tool.dest_var = SimpleNamespace(get=lambda: "my drive:_Music")
    tool._log = tool._update_status = lambda *_a: None
    tool._configure_rclone()
    tool._reconnect_rclone()
    assert [t.splitlines()[2] for t in mac.terminals] == ["/opt/homebrew/bin/rclone config",
                                                          "/opt/homebrew/bin/rclone config reconnect 'my drive:'"]


def test_the_dev_server_runs_in_a_terminal_window_and_the_site_opens(mac, monkeypatch, tmp_path):
    folder = tmp_path / "My Docs/02_Development"
    folder.mkdir(parents=True)
    (folder / "package.json").write_text('{"scripts": {"docs:dev": "vitepress dev"}}')
    opened, wait = [], time.sleep
    monkeypatch.setattr(webbrowser, "open", opened.append)
    monkeypatch.setattr(time, "sleep", lambda _seconds: wait(0.1))
    monkeypatch.setattr(dev, "setup_shared_logging", lambda *_a: None)
    monkeypatch.setattr(dev.shutil, "which", lambda name: f"/opt/homebrew/bin/{name}")
    monkeypatch.setattr(sys, "argv", ["tool", str(tmp_path / "My Docs")])
    dev.main()
    assert opened == [dev.VITEPRESS_DEFAULT_URL], "before main() is done: the process ends then"
    script, = mac.terminals
    assert f"cd '{folder}'\n/opt/homebrew/bin/npm run docs:dev\n" in script
