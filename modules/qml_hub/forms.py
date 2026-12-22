"""Edit forms: a description of the fields goes to FormDialog.qml, the edited values come back.

ask() has the calling convention of the Tk editors' Dialog(...).show(): it returns when the form closes.
"""
import json
import os
from tkinter import filedialog

from PySide6.QtCore import Property, QEventLoop, QObject, Signal, Slot


class Forms(QObject):
    changed = Signal()
    _closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._spec, self._result = {}, None
        self.auto = None        # tests: fn(spec) -> (action, values or items)

    def ask(self, spec):
        """(action, data): action is "save", "delete" or "" (cancelled). data: the values, or the items of a list."""
        if self.auto is not None:
            return self.auto(spec)
        self._spec, self._result = spec, ("", None)
        self.changed.emit()
        loop = QEventLoop()
        self._closed.connect(loop.quit)
        loop.exec()
        self._spec = {}
        self.changed.emit()
        return self._result

    @Slot(str, str)
    def finish(self, action, data):
        self._result = (action, json.loads(data) if data else None)
        self._closed.emit()

    @Slot(str, bool, result=str)
    def browse(self, current, pick_file):
        start = os.path.expandvars(current)
        if not os.path.isdir(start):
            start = os.path.dirname(start)
        options = {"initialdir": start} if os.path.isdir(start) else {}
        chosen = filedialog.askopenfilename(**options) if pick_file else filedialog.askdirectory(**options)
        return os.path.normpath(chosen) if chosen else ""

    spec = Property("QVariantMap", lambda s: s._spec, notify=changed)


def choices(pairs):
    return [{"value": v, "label": label} for v, label in pairs]
