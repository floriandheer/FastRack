"""Putting PySide6 there for the Qt hub (modules/qt_setup.py). Installs nothing: pip is a stand-in, and no window opens."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "modules")]
import qt_setup as qt  # noqa: E402


def packages(folder, version="6.12.1", record="PySide6/__init__.py,,\n"):
    """A folder with a PySide6 in it, as pip leaves it. record="": pip was stopped before the end."""
    (folder / "PySide6").mkdir(parents=True)
    (folder / "PySide6/__init__.py").write_text("")
    info = folder / f"pyside6_essentials-{version}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: PySide6_Essentials\nVersion: {version}\n")
    if record:
        (info / "RECORD").write_text(record)
    return folder


def is_ready(folder):
    """ready() in a Python that has no packages but this folder's."""
    code = f"""import json, sys
sys.path[:0] = [{str(ROOT / "modules")!r}]
import qt_setup as qt
from pathlib import Path
qt.PACKAGES = Path({str(folder)!r})
print(json.dumps([qt.ready(), str(qt.PACKAGES) in sys.path, "PySide6" in sys.modules]))"""
    out = subprocess.run([sys.executable, "-S", "-c", code], capture_output=True, text=True, timeout=20)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_it_is_ready_when_all_of_it_is_there(tmp_path):
    assert is_ready(packages(tmp_path / "whole")) == [True, True, False], "found, without loading it"
    assert is_ready(tmp_path / "none") == [False, False, False]
    assert is_ready(packages(tmp_path / "half", record=""))[0] is False, "pip was stopped halfway"
    assert is_ready(packages(tmp_path / "old", "6.2.4"))[0] is False, "older than requirements-qml.txt asks"


class Pip:
    """Stands in for subprocess.Popen: what each command says, and its exit code."""

    def __init__(self, *runs):
        self.runs, self.asked = list(runs), []

    def __call__(self, command, **_options):
        self.asked.append(command)
        said, code = self.runs.pop(0)
        return type("Process", (), {"stdout": said.splitlines(True), "wait": lambda self: code})()


@pytest.fixture
def empty(monkeypatch, tmp_path):
    """No .venv-qml yet."""
    monkeypatch.setattr(qt, "VENV", tmp_path / "v")
    monkeypatch.setattr(qt, "PACKAGES", tmp_path / "v/packages")


def test_installing_says_how_far_it_is(monkeypatch, empty):
    monkeypatch.setattr(qt, "MAC", False)       # it does one thing more: the next test
    pip = Pip(("", 0), ("""Collecting PySide6-Essentials>=6.8
  Downloading pyside6_essentials-6.12.1-cp310-abi3-macosx_13_0_universal2.whl.metadata (4.1 kB)
  Downloading pyside6_essentials-6.12.1-cp310-abi3-macosx_13_0_universal2.whl (95.6 MB)
Progress 0 of 200
Progress 50 of 200
Installing collected packages: shiboken6, PySide6_Essentials
""", 0))
    monkeypatch.setattr(subprocess, "Popen", pip)
    monkeypatch.setattr(qt, "ready", lambda: True)
    said, ran = [], []
    qt.install(lambda *news: said.append(news), ran.append)
    big = "Downloading pyside6_essentials (95.6 MB)"
    assert said == [("Making a folder for it", None), ("Looking it up", None), (big, None), (big, 0), (big, 0.25), ("Unpacking it", None)]
    assert [c[1:4] for c in pip.asked] == [["-m", "venv", "--system-site-packages"], ["-m", "pip", "install"]] and len(ran) == 2
    assert pip.asked[1][-2:] == ["-r", str(ROOT / "requirements-qml.txt")]
    assert Path(pip.asked[1][0]).is_relative_to(qt.VENV), "into the folder, not into the system's Python"


def test_a_mac_uses_it_once_while_the_window_shows(monkeypatch, empty):
    """The first use takes long there, and nothing would show in between. If it fails, FastRack itself says why."""
    pip, said = Pip(("", 0), ("", 0), ("Traceback", 1)), []
    monkeypatch.setattr(subprocess, "Popen", pip)
    monkeypatch.setattr(qt, "ready", lambda: True)
    monkeypatch.setattr(qt, "MAC", True)
    qt.install(lambda *news: said.append(news))
    assert said[-1] == ("Opening it for the first time", None) and pip.asked[2][1:] == ["-c", qt.FIRST_USE]
    compile(qt.FIRST_USE, "first use", "exec")


OFFLINE = """WARNING: Retrying (Retry(total=0, connect=None, read=None, redirect=None, status=None)) after connection broken by \
'NewConnectionError('<HTTPSConnection object at 0x1>: Failed to establish a new connection: [Errno 8] nodename not known')': /simple/pyside6-essentials/
ERROR: Could not find a version that satisfies the requirement PySide6-Essentials>=6.8 (from versions: none)
ERROR: No matching distribution found for PySide6-Essentials>=6.8
"""


@pytest.mark.parametrize("said, says, detail", (
    (OFFLINE, "internet connection", "Failed to establish a new connection: [Errno 8] nodename not known"),
    (OFFLINE.partition("\n")[2], "There is no PySide6 for Python", "No matching distribution"),
    ("ERROR: Could not install packages due to an OSError: No space left on device\n", "could not be installed", "No space left"),
), ids=("offline", "no version", "disk full"))
def test_it_says_what_went_wrong(monkeypatch, empty, said, says, detail):
    monkeypatch.setattr(subprocess, "Popen", Pip(("", 0), (said, 1)))
    with pytest.raises(qt.Failed) as failed:
        qt.install(lambda *_news: None)
    assert says in failed.value.args[0] and detail in failed.value.args[1]


def test_a_mac_too_old_for_it_is_told_so(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert "macOS 13 or newer" in qt._why(OFFLINE.splitlines()[1:]).args[0]


def test_what_is_started_does_not_look_like_the_hub_that_starts_it(monkeypatch):
    out = []
    monkeypatch.setattr(qt.subprocess, "Popen", lambda command: out.append(command))
    monkeypatch.setattr(qt.os, "execv", lambda _python, command: out.append(command))
    monkeypatch.setenv("FASTRACK_UI", "qml")
    qt.start([qt.OLD_HUB])
    assert out == [[sys.executable, str(qt.OLD_HUB)]] and "FASTRACK_UI" not in os.environ, "or the old hub's tools are Qt windows"


@pytest.fixture
def started(monkeypatch):
    out = []
    monkeypatch.setattr(qt, "start", lambda args: out.append([str(a) for a in args]))
    return out


def test_the_window_gets_what_starts_fastrack_again(started):
    assert qt.show(["fastrack_hub.py", "--copy"]) == 0
    assert qt.show(["fastrack_hub.py"], "It broke") == 1
    hub = os.path.abspath("fastrack_hub.py")
    assert started == [[qt.__file__, hub, "--copy"], [qt.__file__, "--failed", "It broke", hub]]


def test_fastrack_opens_the_window_when_it_can_not_start(monkeypatch, started):
    import fastrack_hub
    monkeypatch.setattr(sys, "argv", ["fastrack_hub.py"])
    monkeypatch.setattr(qt, "ready", lambda: False)
    assert fastrack_hub.main() == 0 and len(started) == 1 and "--failed" not in started[0], "PySide6 isn't there yet"
    pytest.importorskip("PySide6")
    monkeypatch.setattr(qt, "ready", lambda: True)
    monkeypatch.setattr(fastrack_hub, "ROOT", ROOT / "tests")      # there is no Main.qml
    monkeypatch.setenv("FASTRACK_UI", "")
    before = sys.excepthook
    import faulthandler
    from PySide6.QtCore import qInstallMessageHandler
    try:
        assert fastrack_hub.main() == 1
    finally:
        faulthandler.disable()
        qInstallMessageHandler(None)
    assert sys.excepthook is before and started[1][:2] == [qt.__file__, "--failed"] and "Main.qml" in started[1][2]


@pytest.mark.skipif(sys.platform != "win32", reason="os.execv there")
def test_the_next_program_starts_beside_this_one(monkeypatch):
    commands = []
    monkeypatch.setattr(subprocess, "Popen", lambda command, **_o: commands.append(command))
    qt.start([Path("a b.py"), "--copy"])
    assert commands == [[sys.executable, "a b.py", "--copy"]]
