"""What the Tk-era code needs from its window, provided by Qt.

FastRack's logic asks questions through tkinter.messagebox / simpledialog / filedialog and schedules work with
root.after(). install() points those functions at QML popups, and Loop is a stand-in for the root, so the QML hub
runs the same methods as the Tk hub without a Tk window.
"""
import contextlib
import threading
from tkinter import colorchooser, filedialog, messagebox, simpledialog

from PySide6.QtCore import (Property, QAbstractListModel, QByteArray, QEventLoop, QModelIndex, QObject, Qt, QTimer,
                            Signal, Slot)
from PySide6.QtGui import QGuiApplication

from shared_logging import get_logger

from . import system

logger = get_logger("pipeline")


class Loop(QObject):
    """The parts of a Tk root that non-UI code uses. after() may be called from any thread."""

    _posted = Signal(int, int, object, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._timers, self._next, self._lock = {}, 0, threading.Lock()
        self._held = None           # the jobs that wait for the end of idle_only()
        self._posted.connect(self._start)

    def after(self, ms, fn=None, *args):
        return self._plan(int(ms), lambda: fn(*args), False)

    def _plan(self, ms, fn, idle):
        with self._lock:
            self._next += 1
            job = self._next
            self._timers[job] = None
        self._posted.emit(job, ms, fn, idle)
        return job

    def after_idle(self, fn, *args):
        return self._plan(0, lambda: fn(*args), True)

    @Slot(int, int, object, bool)
    def _start(self, job, ms, fn, idle):
        if job not in self._timers:
            return      # cancelled before it started
        timer = QTimer(self)
        timer.setSingleShot(True)

        def fire():
            if self._held is not None and not idle:
                self._held.append(job)
            elif self._timers.pop(job, None) is not None:
                timer.deleteLater()
                try:
                    fn()
                except Exception:
                    logger.exception("A scheduled task failed")

        timer.timeout.connect(fire)
        self._timers[job] = timer
        timer.start(ms)

    @contextlib.contextmanager
    def idle_only(self):
        """Tk's update_idletasks(): what after_idle() planned goes on, the rest waits."""
        self._held = []
        try:
            yield
        finally:
            held, self._held = self._held, None
            for timer in filter(None, map(self._timers.get, held)):
                timer.start(0)

    @property
    def redrawing(self):
        return self._held is not None

    def due(self):
        """Is there something planned that should have happened by now?"""
        return any(timer is None or timer.remainingTime() == 0 for timer in list(self._timers.values()))

    def after_cancel(self, job):
        timer = self._timers.pop(job, None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()

    def forget(self):
        """Nothing that is planned happens any more, as when a Tk root is destroyed."""
        for job in list(self._timers):
            self.after_cancel(job)

    def clipboard_clear(self):
        QGuiApplication.clipboard().clear()

    def clipboard_append(self, text):
        QGuiApplication.clipboard().setText(text)

    def update_idletasks(self):
        pass

    update = update_idletasks


class Dialogs(QObject):
    """One question at a time, shown by Dialogs.qml. ask() waits for the answer in a nested event loop."""

    changed = Signal()
    _answered = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stack = []        # a question can come up while another one waits
        self.window = lambda: None      # the window a question belongs to, if not the hub's own
        self.auto = None        # tests: fn(kind, title, message, initial) -> answer

    def ask(self, kind, title, message, *, buttons=("OK",), initial=None, level="info"):
        """The index of the button clicked (-1: closed), or for kind "text" the text (None: cancelled)."""
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("Dialogs.ask() must run on the UI thread")
        if self.auto is not None:
            return self.auto(kind, title or "", str(message or ""), initial)
        entry = {"kind": kind, "title": title or "", "message": str(message or ""), "buttons": list(buttons),
                 "initial": initial or "", "level": level, "result": None if kind == "text" else -1, "done": False,
                 "over": self.window()}
        self._stack.append(entry)
        self.changed.emit()
        loop = QEventLoop()
        self._answered.connect(loop.quit)
        while not entry["done"]:
            loop.exec()
        self.changed.emit()
        if not self._stack:             # else the next one is up
            system.keys_to(entry["over"])
        return entry["result"]

    @Property("QVariantMap", notify=changed)
    def current(self):
        return {k: v for k, v in self._stack[-1].items() if k not in ("result", "done", "over")} if self._stack else {}

    @Property(QObject, notify=changed)
    def over(self):
        return self._stack[-1]["over"] if self._stack else None

    def cancel_all(self):
        """The hub closes: nobody will answer these any more."""
        for entry in self._stack:
            entry["done"] = True
        self._stack = []
        self._answered.emit()

    @Slot(int, str)
    def answer(self, button, text):
        if not self._stack:
            return
        entry = self._stack.pop()
        entry["result"] = (text if button == 0 else None) if entry["kind"] == "text" else button
        entry["done"] = True
        self._answered.emit()

    # ----- tkinter's functions

    def _info(self, level):
        def show(title=None, message=None, **_options):
            self.ask("message", title, message, level=level)
            return "ok"
        return show

    def _choice(self, buttons, values):
        def show(title=None, message=None, **_options):
            index = self.ask("message", title, message, buttons=buttons, level="question")
            return values[index] if 0 <= index < len(buttons) else values[-1]
        return show

    def _askstring(self, title, prompt, **options):
        return self.ask("text", title, prompt, buttons=("OK", "Cancel"), initial=options.get("initialvalue"))

    @staticmethod
    def _askcolor(color=None, title="", **_options):
        from PySide6.QtGui import QColor
        from PySide6.QtWidgets import QColorDialog
        with system.keys_back():
            picked = QColorDialog.getColor(QColor(color or "#ffffff"), None, title or "Choose colour")
        return (picked.getRgb()[:3], picked.name()) if picked.isValid() else (None, None)

    @staticmethod
    def _pick(mode, save=False, multiple=False):
        def show(**options):
            from PySide6.QtWidgets import QFileDialog
            title, start = options.get("title") or "", options.get("initialdir") or ""
            if options.get("initialfile"):
                start = f"{start}/{options['initialfile']}" if start else options["initialfile"]
            filters = ";;".join(f"{n} ({' '.join(p) if isinstance(p, (tuple, list)) else p})"
                                for n, p in options.get("filetypes") or ())
            with system.keys_back():
                if mode == "folder":
                    return QFileDialog.getExistingDirectory(None, title, start)
                if save:
                    return QFileDialog.getSaveFileName(None, title, start, filters)[0]
                if multiple:
                    return tuple(QFileDialog.getOpenFileNames(None, title, start, filters)[0])
                return QFileDialog.getOpenFileName(None, title, start, filters)[0]
        return show

    def install(self):
        messagebox.showinfo = self._info("info")
        messagebox.showwarning = self._info("warning")
        messagebox.showerror = self._info("error")
        messagebox.askyesno = self._choice(("Yes", "No"), (True, False))
        messagebox.askokcancel = self._choice(("OK", "Cancel"), (True, False))
        messagebox.askretrycancel = self._choice(("Retry", "Cancel"), (True, False))
        messagebox.askquestion = self._choice(("Yes", "No"), ("yes", "no"))
        messagebox.askyesnocancel = self._choice(("Yes", "No", "Cancel"), (True, False, None))
        simpledialog.askstring = self._askstring
        colorchooser.askcolor = self._askcolor
        filedialog.askdirectory = self._pick("folder")
        filedialog.askopenfilename = self._pick("file")
        filedialog.askopenfilenames = self._pick("file", multiple=True)
        filedialog.asksaveasfilename = self._pick("file", save=True)


class Var:
    """tk.StringVar / BooleanVar without Tk."""

    def __init__(self, *_args, value="", **_kw):
        self._value, self._watch = value, []

    def get(self):
        return self._value

    def set(self, value):
        if value != self._value:
            self._value = value
            for fn in list(self._watch):
                fn()

    def trace_add(self, _mode, fn):
        self._watch.append(fn)


class RowsModel(QAbstractListModel):
    """A list of dicts, one role per key. `id_key` says which rows are the same after an update."""

    countChanged = Signal()

    def __init__(self, keys, parent=None, id_key="pid"):
        """Without an id_key every change is made in place: the view then fills the items it has instead of making new ones."""
        super().__init__(parent)
        self._keys = {Qt.UserRole + 1 + i: k for i, k in enumerate(keys)}
        self._id = id_key
        self.rows = []

    def roleNames(self):
        return {role: QByteArray(k.encode()) for role, k in self._keys.items()}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=Qt.DisplayRole):
        key = self._keys.get(role)
        return self.rows[index.row()].get(key) if key and index.isValid() else None

    def set_rows(self, rows, force=False):
        """Update in place while the ids and their order stay the same, so the view keeps its items."""
        if self._id is None:
            self._resize(rows)
        if not force and (self._id is None or [r[self._id] for r in rows] == [r[self._id] for r in self.rows]):
            for i, (old, new) in enumerate(zip(self.rows, rows)):
                if old != new:
                    self.rows[i] = new
                    self.dataChanged.emit(self.index(i), self.index(i))
            return
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()
        self.countChanged.emit()

    def _resize(self, rows):
        have, want = len(self.rows), len(rows)
        if want < have:
            self.beginRemoveRows(QModelIndex(), want, have - 1)
            del self.rows[want:]
            self.endRemoveRows()
        elif want > have:
            self.beginInsertRows(QModelIndex(), have, want - 1)
            self.rows += rows[have:]
            self.endInsertRows()
        if want != have:
            self.countChanged.emit()

    @Slot(int, result="QVariantMap")
    def get(self, row):
        return self.rows[row] if 0 <= row < len(self.rows) else {}

    @Slot(str, result=int)
    def find(self, value):
        return next((i for i, r in enumerate(self.rows) if r[self._id] == value), -1)

    count = Property(int, lambda s: len(s.rows), notify=countChanged)


class LinesModel(RowsModel):
    """A log: new lines come at the end, and the oldest go when there are too many."""

    def __init__(self, most, parent=None):
        super().__init__(("time", "line", "kind"), parent, id_key=None)
        self._most = most

    def add(self, rows):
        rows = rows[-self._most:]
        over = len(self.rows) + len(rows) - self._most
        if over > self._most // 10 or over > 0 and over >= len(self.rows):      # not one at a time
            self.beginRemoveRows(QModelIndex(), 0, over - 1)
            del self.rows[:over]
            self.endRemoveRows()
        n = len(self.rows)
        self.beginInsertRows(QModelIndex(), n, n + len(rows) - 1)
        self.rows += rows
        self.endInsertRows()
        self.countChanged.emit()
