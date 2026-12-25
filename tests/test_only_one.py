"""One FastRack at a time (modules/only_one.py): a second start brings the first to the front."""
import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT), str(ROOT / "modules")) if p not in sys.path]


@pytest.fixture
def start(monkeypatch, tmp_path):
    """What a start of FastRack sees: a module of its own each time, as each is a program of its own."""
    monkeypatch.setenv("FASTRACK_APPDATA", str(tmp_path))
    made = []

    def make(shows=False):
        spec = importlib.util.spec_from_file_location(f"only_one_{len(made)}", ROOT / "modules" / "only_one.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.shown = []
        module._show = lambda: (module.shown.append(True), shows)[1]
        made.append(module)
        return module
    yield make
    for module in made:
        module.done()


def test_the_second_shows_the_first(start, tmp_path):
    one, two = start(), start(shows=True)
    assert one.first() and not one.shown
    one.here(1234)
    assert (tmp_path / "logs" / "open.lock").read_text() == f"{os.getpid()} 1234", "the lock keeps nobody from reading it"
    assert not two.first() and two.shown


def test_it_waits_for_one_that_is_still_starting(start):
    one, two = start(), start()
    assert one.first()
    began = time.monotonic()
    assert two.first(wait=0.3) and len(two.shown) > 1 and time.monotonic() - began >= 0.3, "stuck: then a second one after all"


def test_closing_frees_the_place_at_once(start, tmp_path):
    one, two = start(), start()
    assert one.first()
    one.here(1)
    one.done()
    assert two.first() and not two.shown
    one.done()                                          # once more, as main() does in the end
    assert not start(shows=True).first()


def test_a_crash_frees_it_too(start, tmp_path):
    script = tmp_path / "one.py"
    script.write_text(f"""import sys, time
sys.path.insert(0, {str(ROOT / "modules")!r})
import only_one
only_one.first()
only_one.here(5)
print("in", flush=True)
time.sleep(60)
""", encoding="utf-8")
    other = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE, text=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert other.stdout.readline().strip() == "in"
    assert not start(shows=True).first()
    other.kill()
    other.wait()
    assert start().first() and (tmp_path / "logs" / "open.lock").read_text() == "", "nothing left of the one from before"


def test_no_place_for_the_file_is_no_reason_not_to_start(start, tmp_path):
    (tmp_path / "logs").write_text("a file where the folder should be")
    assert start().first()


@pytest.mark.skipif(sys.platform != "win32", reason="a window of Windows")
def test_a_window_that_is_not_there_is_not_shown(monkeypatch, tmp_path):
    import only_one
    monkeypatch.setenv("FASTRACK_APPDATA", str(tmp_path))
    file = tmp_path / "logs" / "open.lock"
    file.parent.mkdir()
    assert not only_one._show()                         # no file yet
    for text in ("", "12", f"{os.getpid()} 0", f"{os.getpid()} 99999999", "0 65552"):
        file.write_text(text)
        assert not only_one._show(), text


def test_main_ends_when_there_is_one(monkeypatch, capsys):
    import fastrack_hub
    import only_one
    monkeypatch.setattr(only_one, "first", lambda: False)
    monkeypatch.setattr(sys, "argv", ["fastrack_hub.py"])
    monkeypatch.setattr(fastrack_hub, "run", lambda copy: pytest.fail("it started"))
    assert fastrack_hub.main() == 0 and "already" in capsys.readouterr().out
    ran = []
    monkeypatch.setattr(sys, "argv", ["fastrack_hub.py", "--copy"])
    monkeypatch.setattr(fastrack_hub, "run", lambda copy: ran.append(copy) or 3)
    assert fastrack_hub.main() == 3 and ran == [True], "--copy stands next to the one that is open"


@pytest.mark.skipif(sys.platform != "win32", reason="a shortcut of Windows")
def test_the_shortcut_and_the_window_are_one_button_on_the_taskbar(monkeypatch, tmp_path):
    """Both carry the same id. Windows can only read it from the shortcut when it is written the way it expects."""
    import make_shortcut
    made = tmp_path / "Déjà vu.lnk"
    monkeypatch.setattr(make_shortcut, "SHORTCUT_PATH", str(made))
    make_shortcut.build_shortcut(sys.executable)
    assert make_shortcut.APP_USER_MODEL_ID.encode("utf-16-le") in made.read_bytes()
    assert f'SetCurrentProcessExplicitAppUserModelID("{make_shortcut.APP_USER_MODEL_ID}")' in (ROOT / "fastrack_hub.py").read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform != "win32", reason="a shortcut of Windows")
def test_the_shortcut_is_made_while_a_sync_program_has_it_open(monkeypatch, tmp_path):
    """Synology Drive opens a file as soon as it changes. The button then said "Unable to remove the file to be replaced"."""
    import _winapi
    import threading

    import make_shortcut
    made = tmp_path / "Fastrack.lnk"
    monkeypatch.setattr(make_shortcut, "SHORTCUT_PATH", str(made))
    app_id = make_shortcut.APP_USER_MODEL_ID.encode("utf-16-le")
    made.write_bytes(b"the old one")
    with made.open("rb"):                       # it reads, others may write
        make_shortcut.build_shortcut(sys.executable)
    assert app_id in made.read_bytes()
    made.write_bytes(b"the old one")
    alone = _winapi.CreateFile(str(made), _winapi.GENERIC_READ, 0, 0, _winapi.OPEN_EXISTING, 0, 0)
    threading.Timer(0.5, _winapi.CloseHandle, [alone]).start()      # it has the file to itself, for a moment
    make_shortcut.build_shortcut(sys.executable)
    assert app_id in made.read_bytes()
