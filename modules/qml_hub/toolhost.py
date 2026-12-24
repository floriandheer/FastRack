"""The Qt side of tool.py: what the hub's window gives tkqt.py, for a tool in a process of its own."""
import gc
import json
import os
import sys
import threading
import time

from PySide6.QtCore import Property, QAbstractEventDispatcher, QEventLoop, QObject, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QFont, QGuiApplication, QIcon

from pipeline_categories import CATEGORIES
from shared_appdata import get_appdata_path
from ui_pipeline_categories import PIPELINE_CATEGORIES, all_tool_refs, resolve_tool_ref

from . import tkqt
from .glyphs import Glyphs
from .runtime import Dialogs, Loop

LIGHT_EVERY = 1000      # ms between looks at whether the hub switched to light or dark mode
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
        self.icon = self._find_icon()
        self._icons, self._config, self._stamp, self._light = icons, get_appdata_path() / "config.json", None, False
        self.loop = Loop(self)
        self._dialogs = ToolDialogs(self)
        self._dialogs.window = tkqt.front
        self._dialogs.install()             # before the script runs: it may put its own functions in their place

    @staticmethod
    def _find_icon():
        """(icon, colour) of this tool in the hub's Tools list."""
        for ref, _label in all_tool_refs():
            category, _key, _sub, tool = resolve_tool_ref(ref)
            if os.path.normcase(tool.get("path", "")) == os.path.normcase(sys.argv[0]):
                return tool["icon"], CATEGORIES[PIPELINE_CATEGORIES[category]["category_key"]]["color"]
        return "\U0001f527", "#8b949e"

    def start(self):
        """Once, for the first window or question."""
        if self.app is not None:
            return
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtQuickControls2 import QQuickStyle
        from PySide6.QtWidgets import QApplication      # QFileDialog needs it
        os.environ["QT_DISABLE_EMOJI_SEGMENTER"] = "1"      # signs in a text are flat and in its colour, as in the hub:
        QFont.insertSubstitution("Segoe UI", "Segoe UI Symbol")     # they come from this font, not the coloured one
        self.app = QApplication.instance() or QApplication(sys.argv[:1])
        self.app.setQuitOnLastWindowClosed(False)       # mainloop() ends when the root is destroyed
        self.app.setFont(QFont("Segoe UI", 9))
        category = self._icons._detect_category()
        icon = category and self._icons.category_icon_path(category)
        if icon:
            self.app.setWindowIcon(QIcon(icon))
        QQuickStyle.setStyle("Basic")
        self._read_light()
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
        self._timer.timeout.connect(self._read_light)
        self._timer.start(LIGHT_EVERY)

    def _awake(self):
        self._turn = time.monotonic()

    def redraw(self):
        """update_idletasks() in the middle of long work: the window shows what changed. No clicks, no after()."""
        if self.app is None or time.monotonic() - self._turn < BUSY or self.loop.only_idle:
            return
        self.loop.only_idle = True
        try:
            for _ in range(3):      # the widgets, then what they changed on the screen
                self.app.processEvents(QEventLoop.ExcludeUserInputEvents)
        finally:
            self.loop.only_idle = False
            self._awake()

    def _read_light(self):
        """The mode of the hub, also when it changes while the tool is open."""
        try:
            stamp = os.stat(self._config).st_mtime_ns
            if stamp == self._stamp:
                return
            light = bool(json.loads(self._config.read_text(encoding="utf-8")).get("qml_light", False))
        except Exception:       # no hub settings yet, or being written: next time
            return
        first, self._stamp = self._stamp is None, stamp
        if first or light != self._light:
            self._light = light
            QGuiApplication.styleHints().setColorScheme(Qt.ColorScheme.Light if light else Qt.ColorScheme.Dark)
            self.lightChanged.emit()

    def end(self):
        """The script is done: Qt's objects go in the order that keeps it quiet."""
        self.ended = True
        if self.app is None:
            return
        tkqt.close_all()
        self._timer.stop()
        self.window = None
        self.engine.deleteLater()
        self.app.processEvents()
        self.engine = None
        gc.collect()

    light = Property(bool, lambda s: s._light, notify=lightChanged)
    dialogs = Property(QObject, lambda s: s._dialogs, constant=True)
