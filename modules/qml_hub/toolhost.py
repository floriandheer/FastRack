"""The Qt side of tool.py: what the hub's window gives tkqt.py, for a tool in a process of its own."""
import gc
import json
import os
import sys
import threading
import time

from PySide6.QtCore import Property, QAbstractEventDispatcher, QEventLoop, QObject, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QGuiApplication, QIcon

from pipeline_categories import CATEGORIES
from shared_appdata import get_appdata_path
from ui_pipeline_categories import PIPELINE_CATEGORIES, all_tool_refs, resolve_tool_ref

from . import system, tkqt
from .glyphs import Glyphs
from .runtime import Dialogs, Loop

HUB_EVERY = 1000        # ms between looks at whether the hub switched to light or dark mode, or left fullscreen
BUSY = 0.1              # seconds: a tool that keeps the UI thread longer gets its window redrawn when it asks for that


class ToolDialogs(Dialogs):
    """tkinter's message boxes; a worker thread may ask too, and waits for the answer."""

    def __init__(self, host):
        super().__init__(host)
        self.host = host

    def ask(self, *args, **options):
        if threading.current_thread() is threading.main_thread():
            self.host.start()
            return super().ask(*args, **options)
        out, done = {}, threading.Event()

        def on_main():
            try:
                out["answer"] = super(ToolDialogs, self).ask(*args, **options)
            finally:
                done.set()
        self.host.loop.after(0, on_main)
        while not done.wait(0.5) and not self.host.ended:       # nobody answers after the window is gone
            pass
        return out.get("answer")

    def _pick(self, *args, **options):
        show = Dialogs._pick(*args, **options)

        def pick(**o):
            self.host.start()
            return show(**o)
        return pick


class Host(QObject):
    lightChanged = Signal()

    def __init__(self, icons):
        super().__init__()
        self.app = self.engine = self.window = None
        self.ended = False
        self.icon, self.name = self._find()
        self._icons, self._config, self._stamp, self._light = icons, get_appdata_path() / "config.json", None, False
        self.loop = Loop(self)
        self._dialogs = ToolDialogs(self)
        self._dialogs.window = tkqt.front
        self._dialogs.install()             # before the script runs: it may put its own functions in their place

    @staticmethod
    def _find():
        """(icon, colour) and name of this tool in the hub's Tools list."""
        def fits(entry):        # a script can be in there more than once, with other arguments
            args = entry[1].get("script_args", [])
            return len(args) if args == sys.argv[1:1 + len(args)] else -1
        entries = [(category, tool) for category, _key, _sub, tool in (resolve_tool_ref(ref) for ref, _label in all_tool_refs())
                   if os.path.normcase(tool.get("path", "")) == os.path.normcase(sys.argv[0])]
        if not entries:
            return ("\U0001f527", "#8b949e"), "FastRack"
        category, tool = max(entries, key=fits)
        return (tool["icon"], CATEGORIES[PIPELINE_CATEGORIES[category]["category_key"]]["color"]), tool["name"]

    def start(self):
        """Once, for the first window or question."""
        if self.app is not None:
            return
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtQuickControls2 import QQuickStyle
        from PySide6.QtWidgets import QApplication      # QFileDialog needs it
        system.call_it(self.name)
        self.app = QApplication.instance() or QApplication(sys.argv[:1])
        self.app.setQuitOnLastWindowClosed(False)       # mainloop() ends when the root is destroyed
        system.setup(self.app)
        category = self._icons._detect_category()
        icon = category and self._icons.category_icon_path(category)
        if icon:
            self.app.setWindowIcon(QIcon(icon))
        QQuickStyle.setStyle("Basic")
        self._read_hub()
        self.engine = QQmlApplicationEngine()
        self.engine.addImageProvider("glyph", Glyphs())
        self.engine.setInitialProperties({"tool": self})
        self.engine.load(QUrl.fromLocalFile(str(tkqt.QML / "Tool.qml")))
        if not self.engine.rootObjects():
            raise RuntimeError("Tool.qml did not load")
        self.window = self.engine.rootObjects()[0]
        tkqt.setup(self.engine, self.loop, self.window)
        self._turn = time.monotonic()       # when the event loop last came round
        QAbstractEventDispatcher.instance().awake.connect(self._awake)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._read_hub)
        self._timer.start(HUB_EVERY)

    def _awake(self):
        self._turn = time.monotonic()

    def redraw(self):
        """update_idletasks() in the middle of long work: the window shows what changed. No clicks, no after()."""
        if self.app is None or time.monotonic() - self._turn < BUSY or self.loop.redrawing:
            return
        with self.loop.idle_only():
            for _ in range(3):      # the widgets, then what they changed on the screen
                self.app.processEvents(QEventLoop.ExcludeUserInputEvents)
        self._awake()

    def _read_hub(self):
        """Light or dark, and whether the hub is fullscreen; also when that changes while the tool is open."""
        try:
            stamp = os.stat(self._config).st_mtime_ns
            if stamp == self._stamp:
                return
            config = json.loads(self._config.read_text(encoding="utf-8"))
            light, fullscreen = bool(config.get("qml_light", False)), bool(config.get("qml_fullscreen", False))
        except Exception:       # no hub settings yet, or being written: next time
            return
        first, self._stamp = self._stamp is None, stamp
        if first or light != self._light:
            self._light = light
            QGuiApplication.styleHints().setColorScheme(Qt.ColorScheme.Light if light else Qt.ColorScheme.Dark)
            self.lightChanged.emit()
        if first or not fullscreen:         # not when the hub becomes fullscreen later: this window is on another desktop then
            system.dock_icon(not fullscreen)

    def end(self):
        """The script is done: Qt's objects go in the order that keeps it quiet."""
        self.ended = True
        if self.app is None:
            return
        tkqt.close_all()
        self._timer.stop()
        self.app.processEvents()
        self.window = self.engine = None
        tkqt.finish()
        gc.collect()

    light = Property(bool, lambda s: s._light, notify=lightChanged)
    mac = Property(bool, lambda s: system.MAC, constant=True)
    dialogs = Property(QObject, lambda s: s._dialogs, constant=True)
