"""Starts one tool the way the QML hub does, but walled in: test_qml_tools.py runs this in a process of its own.

    python qml_tool_driver.py <script> <steps.py or -> <report.json> [the tool's args...]

It may write only below the temporary folder, and may start no program and reach no other computer. steps.py runs once the
tool's window is up, with `root` (its tkqt window), `find(text)`, `app(class name)`, `click(widget)`, `pop(open, name)`,
`shot(name)`, `wait(ms)`, `until(check, what)`, `programs(answer)`, `folder` (its own) and `report` (a dict).
"""
import ctypes
import gc
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMP = [os.path.normcase(os.path.realpath(p)) for p in (tempfile.gettempdir(),)]
TERMINATE = ctypes.WinDLL("kernel32").TerminateProcess if os.name == "nt" else None       # now: pretend_mac() takes WinDLL away
blocked = []


def inside(path):
    path = os.path.normcase(os.path.realpath(os.fsdecode(path)))
    return any(path.startswith(t + os.sep) or path == t for t in TEMP)


def harmless(command):
    """A copy or a link from Windows itself, within the temporary folder."""
    command = command if isinstance(command, str) else subprocess.list2cmdline(command or ())
    paths = [a or b for a, b in re.findall(r'"([A-Za-z]:[^"]*)"|(?<!\S)([A-Za-z]:\S+)', command)]
    return command.startswith(("robocopy ", "cmd /c mklink /J ")) and len(paths) == 2 and all(map(inside, paths))


def wall(event, args):
    def stop(error, what):
        blocked.append(f"{event}: {what}")
        raise error(f"The test does not allow this: {event} {what}")
    if event == "open":
        path, mode, flags = args
        writes = any(c in mode for c in "wax+") if isinstance(mode, str) else (flags or 0) & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)
        if writes and not isinstance(path, int) and os.fsdecode(path).lower() not in ("nul", "conout$") and not inside(path):
            stop(PermissionError, path)
    elif event in ("os.remove", "os.mkdir", "os.rmdir", "os.truncate", "shutil.rmtree"):
        if not inside(args[0]):
            stop(PermissionError, args[0])
    elif event in ("os.rename", "os.link", "os.symlink", "shutil.move", "shutil.copyfile"):
        if not inside(args[1]) or (event in ("os.rename", "shutil.move") and not inside(args[0])):
            stop(PermissionError, args[:2])
    elif event == "sqlite3.connect":
        if args[0] != ":memory:" and not str(args[0]).startswith("file:") and not inside(args[0]):
            stop(PermissionError, args[0])
    elif event == "subprocess.Popen":
        if not harmless(args[1]):
            stop(FileNotFoundError, args[1])
    elif event in ("os.startfile", "os.system"):
        stop(FileNotFoundError, args[0])
    elif event in ("socket.connect", "socket.getaddrinfo"):
        stop(ConnectionRefusedError, args[-1] if event == "socket.connect" else args[0])


def catch_open(opened, put=setattr):
    """What FastRack opens (a folder, a picture) goes to this list instead. On a Mac it does that with the command `open`, on Linux with `xdg-open`."""
    start, shell = subprocess.Popen, os.system

    class Popen(start):
        def __init__(self, args, *rest, **options):
            if isinstance(args, str) or args[0] not in ("open", "xdg-open"):
                super().__init__(args, *rest, **options)
                return
            opened.append(str(args[-1]))
            self.args, self.pid, self.returncode = args, 0, 0
            self.stdin = self.stdout = self.stderr = None

    def system(command):
        if not command.startswith(("open ", "xdg-open ")):
            return shell(command)
        opened.append(shlex.split(command)[-1])
        return 0
    put(os, "startfile", lambda path, *_a: opened.append(str(path)))
    put(os, "system", system)
    put(subprocess, "Popen", Popen)


def pretend_mac():
    """From here on FastRack's code sees what it sees on a Mac, as far as that goes on Windows: another sys.platform, and
    nothing that only Windows has. os.name and the paths stay Windows'."""
    import asyncio, ctypes, multiprocessing, shutil, socket, subprocess, urllib.request, webbrowser     # noqa: E401, F401
    import PIL.Image, requests          # noqa: E401, F401  these and the ones above chose Windows when they were imported
    from PySide6 import QtGui
    for name in ("msvcrt", "winreg", "winsound", "_winapi", "win32api", "win32com", "win32com.client", "win32gui", "win32print", "pythoncom"):
        sys.modules[name] = None        # importing it fails
    for owner, names in ((ctypes, ("windll", "oledll", "WinDLL", "OleDLL", "WinError", "WINFUNCTYPE", "FormatError", "GetLastError")),
                         (os, ("startfile",)),
                         (subprocess, [n for n in dir(subprocess) if n.startswith(("CREATE_", "STARTUPINFO", "STARTF_", "SW_", "DETACHED_"))])):
        for name in names:
            if hasattr(owner, name):
                delattr(owner, name)
    for name in ("APPDATA", "LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "SYSTEMDRIVE", "WINDIR"):
        os.environ.pop(name, None)

    def refuse(_self, args, *_rest, creationflags=0, startupinfo=None, **_options):
        if creationflags or startupinfo is not None:
            raise ValueError("creationflags is only supported on Windows platforms")
        blocked.append(f"subprocess.Popen: {args}")
        raise FileNotFoundError(f"The test does not allow this: {args}")
    subprocess.Popen.__init__ = refuse
    QtGui.QFontDatabase.systemFont = staticmethod(lambda _which: QtGui.QFont("Verdana"))     # any font but Windows' own
    sys.platform = "darwin"
    from qml_hub import system
    system.call_it = lambda _name: None         # only a real Mac has a Dock to tell it


def still_there():
    """The engine and windows Qt still has at the end. What it deletes while the process ends can crash it."""
    if "PySide6.QtQml" not in sys.modules:
        return []
    from PySide6.QtGui import QGuiApplication
    from shiboken6 import isValid
    return ["engine" for o in gc.get_objects() if type(o).__name__ == "QQmlApplicationEngine" and isValid(o)] \
        + [f"window {w.objectName() or w.title()}" for w in QGuiApplication.allWindows()]


def leave(code=0):
    """Ends this process at once. After os._exit() Windows still closes every DLL, and Qt then waits forever for the timer of an
    animation that was running: one start in fifty on the Data Manager's page."""
    sys.stdout.flush()
    if TERMINATE:
        TERMINATE(ctypes.c_void_p(-1), code)        # -1 is this process
    os._exit(code)


def main():
    script, steps, out, *args = sys.argv[1:]
    assert inside(os.environ["FASTRACK_APPDATA"]), "this needs the temporary profile of conftest.py"
    assert inside(Path.home()), "this needs a temporary home folder"
    report = {"shots": {}, "error": None, "blocked": blocked}
    sys.path[:0] = [str(ROOT), str(ROOT / "modules")]
    sys.dont_write_bytecode = True
    from PySide6.QtCore import QPoint, QPointF, Qt, QTimer, qInstallMessageHandler
    from PySide6.QtTest import QTest
    if os.environ.get("PRETEND_MAC"):
        pretend_mac()
    from qml_hub import tool        # not tkqt: the tool's own "import tkinter" has to bring it in
    warnings = report["warnings"] = []
    qInstallMessageHandler(lambda _kind, _context, text: warnings.append(text))
    sys.addaudithook(wall)

    def every(widget):
        yield widget
        for kid in widget.winfo_children():
            yield from every(kid)

    def find(text, kind=None):
        """The first widget with this text, in any open window."""
        for top in reversed(tkqt._shown):
            for w in every(top):
                if (kind is None or type(w).__name__ == kind) and text in str(w._text() if hasattr(w, "_text") else ""):
                    return w
        raise LookupError(text)

    def cut(widget, window):
        """Is this a button or a field that can't be seen whole? What scrolls doesn't count."""
        if not isinstance(widget, (tkqt.Button, tkqt.Entry, tkqt.Checkbutton)) or not widget._item.isVisible():
            return False
        over = widget.master
        while over is not None:
            if isinstance(over, tkqt.Canvas):
                return False
            over = over.master
        at = widget._item.mapToScene(QPointF(0, 0))
        w, h = widget._rect[2:]
        return at.x() + w > window.width() + 1 or at.y() + h > window.height() + 1 \
            or isinstance(widget, tkqt.Button) and widget.cget("text") and w < widget._own()[0] - 8

    def shot(name="window", window=None):
        QTest.qWait(150)
        path = str(Path(out).with_name(f"{Path(out).stem}-{name}.png"))
        window = window or tkqt.front()
        window.grabWindow().save(path)
        report["shots"][name] = path
        report["cut"] = [w._text() for top in tkqt._shown if top._popup is window for w in every(top) if cut(w, window)]

    def app(name):
        """The tool's own object."""
        return next(o for o in gc.get_objects() if type(o).__name__ == name)

    def click(widget, x=None, y=None, double=False):
        """With the mouse, in the middle or at a place in the widget."""
        item, (w, h) = widget._item, widget._rect[2:]
        at = item.mapToScene(QPointF(w / 2 if x is None else x, h / 2 if y is None else y)).toPoint()
        (QTest.mouseDClick if double else QTest.mouseClick)(item.window(), Qt.LeftButton, Qt.NoModifier, QPoint(at))
        QTest.qWait(60)

    def pop(press, name, check=None):
        """press() opens a window and waits for it: a picture, check(window), and it closes."""
        failed = []

        def look():
            top = tkqt._shown[-1]
            try:
                assert top is not tkqt._shown[0], "no window opened"
                shot(name)
                if check is not None:
                    check(top)
            except BaseException as exc:
                failed.append(exc)
            finally:
                if top is not tkqt._shown[0]:
                    top.destroy()
        QTimer.singleShot(300, look)
        press()
        QTest.qWait(400)
        if failed:
            raise failed[0]

    def until(check, what, seconds=10):
        end = time.monotonic() + seconds
        while not check():
            assert time.monotonic() < end, f"waited {seconds} s for: {what}"
            QTest.qWait(15)
            time.sleep(0.005)       # the tool's threads want Python too

    def programs(answer):
        """From here on no program starts: answer(its arguments) is what it says and its exit code, None if there's no such program."""
        class Program:
            def __init__(self, args, stdout=None, text=None, encoding=None, universal_newlines=None, **_options):
                self.args = [args] if isinstance(args, str) else [str(a) for a in args]
                said = answer(self.args)
                if said is None:
                    raise FileNotFoundError(self.args[0])
                report.setdefault("ran", []).append(self.args)
                said, self.returncode = said
                if hasattr(stdout, "write"):
                    stdout.write(said.encode())
                kind = io.StringIO if text or encoding or universal_newlines else lambda s="": io.BytesIO(s.encode())
                self.stdin, self.stdout, self.stderr = io.BytesIO(), kind(said), kind()

            def communicate(self, *_a, **_o):
                return self.stdout.read(), self.stderr.read()

            def poll(self, *_a, **_o):
                return self.returncode

            wait = poll
            kill = terminate = lambda self: None
            __enter__, __exit__ = lambda self: self, lambda self, *_a: None
        subprocess.Popen = Program

    def drive(root):
        names = dict(root=root, tkqt=tkqt, QTest=QTest, wait=QTest.qWait, find=find, every=every, shot=shot, report=report,
                     app=app, click=click, pop=pop, Qt=Qt, QTimer=QTimer, until=until, programs=programs, folder=Path.cwd(), Path=Path,
                     host=tool.host, dialogs=tool.host.dialogs)
        try:
            QTest.qWait(400)
            exec(compile(Path(steps).read_text(encoding="utf-8") if steps != "-" else "shot()", steps, "exec"), names)
        except BaseException:
            report["error"] = traceback.format_exc()
        finally:
            tkqt.close_all()
            root.destroy()

    begin = tool.begin

    def begun():
        nonlocal tkqt
        begin()
        from qml_hub import tkqt
        loop = tkqt.Main.mainloop

        def mainloop(self, *a):
            if self.winfo_viewable():
                QTimer.singleShot(0, lambda: drive(self))
            loop(self)
        tkqt.Main.mainloop = mainloop

        def alone():
            """A tool that only asks something: a picture of the question, and its first answer."""
            if tool.host.dialogs._stack and not any(t.winfo_viewable() for t in tkqt._shown):
                over = next((w for w in tool.host.app.topLevelWindows() if w.objectName() == "questionWindow"), None)
                if over is not None and over.isVisible():
                    report["question"] = dict(tool.host.dialogs.current)
                    shot("question", over)
                    tool.host.dialogs.answer(0, "")
        started = tool.host.start

        def start():
            fresh = tool.host.app is None
            started()
            if fresh:
                report["called"] = tool.host.app.applicationName()
                report["timer"] = timer = QTimer(tool.host)
                timer.timeout.connect(alone)
                timer.start(200)
        tool.host.start = start
    tkqt, tool.begin = None, begun
    code = 1
    try:
        code = tool.run(script, args)
    except SystemExit as exc:
        code = exc.code or 0
    except BaseException:
        report["error"] = traceback.format_exc()
    report["code"] = code
    report["still_there"] = still_there()
    report.pop("timer", None)
    Path(out).write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    leave(0 if not report["error"] else 1)


if __name__ == "__main__":
    main()
