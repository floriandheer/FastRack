"""Starts one tool the way the QML hub does, but walled in: test_qml_tools.py runs this in a process of its own.

    python qml_tool_driver.py <script> <steps.py or -> <report.json> [the tool's args...]

It may write only below the temporary folder, and may start no program and reach no other computer. steps.py runs once the
tool's window is up, with `root` (its tkqt window), `find(text)`, `app(class name)`, `click(widget)`, `pop(open, name)`,
`shot(name)`, `wait(ms)` and `report` (a dict).
"""
import gc
import json
import os
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMP = [os.path.normcase(os.path.realpath(p)) for p in (tempfile.gettempdir(),)]
blocked = []


def inside(path):
    path = os.path.normcase(os.path.realpath(os.fsdecode(path)))
    return any(path.startswith(t + os.sep) or path == t for t in TEMP)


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
    elif event in ("subprocess.Popen", "os.startfile", "os.system"):
        stop(FileNotFoundError, args[0])
    elif event in ("socket.connect", "socket.getaddrinfo"):
        stop(ConnectionRefusedError, args[-1] if event == "socket.connect" else args[0])


def main():
    script, steps, out, *args = sys.argv[1:]
    assert inside(os.environ["FASTRACK_APPDATA"]), "this needs the temporary profile of conftest.py"
    assert inside(Path.home()), "this needs a temporary home folder"
    report = {"shots": {}, "error": None, "blocked": blocked}
    sys.path[:0] = [str(ROOT), str(ROOT / "modules")]
    sys.dont_write_bytecode = True
    from PySide6.QtCore import QPoint, QPointF, Qt, QTimer, qInstallMessageHandler
    from PySide6.QtTest import QTest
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

    def drive(root):
        names = dict(root=root, tkqt=tkqt, QTest=QTest, wait=QTest.qWait, find=find, every=every, shot=shot, report=report,
                     app=app, click=click, pop=pop, Qt=Qt, QTimer=QTimer,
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
    report.pop("timer", None)
    Path(out).write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    sys.stdout.flush()
    os._exit(0 if not report["error"] else 1)


if __name__ == "__main__":
    main()
