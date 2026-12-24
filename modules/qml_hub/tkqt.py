"""Tk's widgets, drawn by Qt Quick, so windows written for Tk run unchanged inside the QML hub.

load("invoice_manager.app") imports a Tk module with this file in place of tkinter. Each widget owns a Qt Quick item
(qml/Tk*.qml); pack and grid are computed here the way Tk does it. It covers what FastRack's windows use, not all of Tk:
a missing method raises AttributeError rather than passing silently.
"""
import bisect
import contextlib
import functools
import importlib
import re
import sys
import threading
import tkinter as real_tk
import tkinter.constants as constants
import types
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, simpledialog

from PySide6.QtCore import (Q_ARG, Q_RETURN_ARG, QCoreApplication, QEvent, QEventLoop, QMetaObject, QObject, QPoint, QPointF, QRectF, QSize, Qt,
                            QUrl, Slot)
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QGuiApplication, QSyntaxHighlighter, QTextBlockFormat, QTextCharFormat,
                           QTextCursor, QTextLayout, QTextOption)
from PySide6.QtQml import QQmlComponent

import ui_theme
from shared_logging import get_logger

from . import system, tones
from .runtime import RowsModel

logger = get_logger("pipeline")
QML = Path(__file__).with_name("qml")
SCALE = 1.2             # Tk points -> the hub's text pixels
TOOL_SCALE = 1.3        # in a tool: the sizes it was laid out with, 13 pixels where it asks for nothing
ROW, HEADER, TABS, HEADING = 27, 28, 36, 56
TREE_ROWS = 6           # a list that can grow asks for no more than this, so what is packed below it stays visible

# The modules load() imports with these widgets; anything else they import stays shared with the hub.
WINDOWS = ("invoice_manager.app", "invoice_manager.sections", "invoice_manager.shell", "invoice_manager.widgets",
           "invoice_manager.theme", "invoice_manager.dialogs", "ui_contact_roles", "ui_project_record", "ui_receipt_preview",
           "ui_category_settings", "ui_settings_dialog", "ui_settings_general", "ui_settings_environment", "ui_settings_paths", "ui_settings_drives",
           "ui_settings_startup", "ui_settings_pipeline", "ui_settings_workstation")

_shown = []         # the open Toplevels, oldest first
_engine = _loop = _window = _desk = None
_components = {}
_tool = None        # toolhost.Host, in a process that runs one tool (tool.py)


def setup(engine, loop, window):
    """Once, when the hub's window exists."""
    global _engine, _loop, _window
    _engine, _loop, _window = engine, loop, window
    _components.clear()


def finish():
    """The last thing: Qt's engine goes now, and every window that was closed. deleteLater() alone waits for an event loop, and
    none comes any more: Qt would do it while the process ends, and sometimes crash."""
    global _engine, _window
    engine, _engine, _window = _engine, None, None
    _components.clear()
    engine.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete.value)


def take_over(host):
    """This process runs one tool: its Tk() is a window, and all there is."""
    global _tool, _loop, SCALE
    _tool, _loop, SCALE = host, host.loop, TOOL_SCALE
    tk.Tk = Main


def desk():
    """A root that is never shown, for windows opened by a panel that isn't made of these widgets."""
    global _desk
    if _desk is None:
        _desk = Tk()
    _desk._rect = (0, 0, _window.width(), _window.height())
    return _desk


def _host(widget=None):
    """The Qt window a widget is in. For what a page without widgets opens: the page in use, in the hub or in its own window."""
    top = widget.winfo_toplevel() if widget is not None else None
    if isinstance(top, Toplevel) and not top._tip and top._popup is not None:
        return top._popup
    if top is not None and top._item is not None and top._item.window() is not None:
        return top._item.window()
    used = QGuiApplication.focusWindow()
    return used if used is not None and used.property("isPage") else _window


def _screen(widget=None):
    """The part of the screen it is on that windows can use."""
    return _host(widget).screen().availableGeometry()


def _on_screen(x, y, w, h):
    """Where a window without a frame goes: its place was counted in the screens' own pixels, Qt's are scaled."""
    cx, cy = x + w / 2, y + h / 2
    for screen in QGuiApplication.screens():
        box, scale = screen.geometry(), screen.devicePixelRatio()
        if 0 <= cx - box.x() < box.width() * scale and 0 <= cy - box.y() < box.height() * scale:
            return int(box.x() + (cx - box.x()) / scale - w / 2), int(box.y() + (cy - box.y()) / scale - h / 2)
    return x, y


def main_window():
    return _window


def front():
    """The window in use: the last one opened of these, else the hub's."""
    return next((t._popup for t in reversed(_shown) if t._popup is not None and t._popup.isVisible()), _window)


def to_front(window):
    if window.windowStates() & Qt.WindowMinimized:
        window.setWindowStates(window.windowStates() & ~Qt.WindowMinimized)     # maximized again if it was
    window.raise_()
    window.requestActivate()


def close_all():
    """The hub closes: so do these, and whoever waits for one goes on."""
    for top in list(_shown):
        top.destroy()


def _create(kind, **properties):
    if kind not in _components:
        _components[kind] = QQmlComponent(_engine, QUrl.fromLocalFile(str(QML / f"Tk{kind}.qml")))
    component = _components[kind]
    item = component.createWithInitialProperties(properties)
    if item is None:
        raise RuntimeError(component.errorString())
    if "w" in properties:
        properties["w"].setParent(item)     # the item may still call it until it's gone itself
    return item


def _ask_item(item, function, *args):
    """The answer of a function of a QML item."""
    return QMetaObject.invokeMethod(item, function, Qt.DirectConnection, Q_RETURN_ARG("QVariant"),
                                    *(Q_ARG("QVariant", a) for a in args))


def _on_main():
    return threading.current_thread() is threading.main_thread()


def _ui(method):
    """Called by a worker thread, the UI thread does it, soon after."""
    @functools.wraps(method)
    def call(self, *args, **o):
        if _on_main():
            return method(self, *args, **o)
        _loop.after(0, lambda: method(self, *args, **o))
    return call


# ----- fonts

class _FontValue(tuple):
    """What cget("font") returns: the tuple, also equal to its text."""
    def __eq__(self, other):
        return str(tuple(self)) == other if isinstance(other, str) else tuple.__eq__(self, other)
    __hash__ = tuple.__hash__


def _font(value):
    """(family, pixel size, bold, italic, struck)"""
    family, size, style = "Segoe UI", 10, ""
    if isinstance(value, Font):
        value = (value.o["family"], value.o["size"], value.o["weight"], value.o["slant"])
    if isinstance(value, (tuple, list)) and value:
        family = value[0]
        size = value[1] if len(value) > 1 else size
        style = " ".join(str(v) for v in value[2:])
    size = abs(int(size)) or 10
    return system.family(family), round(size * SCALE), "bold" in style, "italic" in style, "overstrike" in style


_metrics = {}


def _qt_font(value):
    family, size, bold, italic, _struck = _font(value)
    font = QFont(family)
    font.setPixelSize(size)
    font.setBold(bold)
    font.setItalic(italic)
    return font


def _measure(value):
    key = _font(value)
    if key not in _metrics:
        _metrics[key] = QFontMetricsF(_qt_font(value))
    return _metrics[key]


def _folds(text):
    """A path is one long word. Let it break between its folders, but not after the letter of the drive."""
    return re.sub(r"(?<=[^\\])\\(?=[^\\\s])", "\\\\\u200b", text).replace(":\\", ":\u2060\\")


def _folded(value, text, width):
    """The room this text takes in TkLabel.qml, which breaks a word that is longer than a line anywhere."""
    box = _measure(value).boundingRect(QRectF(0, 0, width, 100000), int(Qt.TextWordWrap), text)
    if box.width() <= width:
        return box.width(), box.height()
    layout, option, w, h = QTextLayout(text.replace("\n", "\u2028"), _qt_font(value)), QTextOption(), 0, 0
    option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    layout.beginLayout()
    while (line := layout.createLine()).isValid():
        line.setLineWidth(width)
        w, h = max(w, line.naturalTextWidth()), h + line.height()
    layout.endLayout()
    return w, h


class Font:
    def __init__(self, root=None, font=None, **o):
        self.o = {"family": "Segoe UI", "size": 10, "weight": "normal", "slant": "roman", **o}
        if isinstance(font, (tuple, list)):
            self.o.update(family=font[0], size=font[1], weight="bold" if "bold" in font[2:] else "normal")

    def measure(self, text):
        return int(_measure(self).horizontalAdvance(text))

    def metrics(self, _name="linespace"):
        return int(_measure(self).height())

    def actual(self, key=None):
        return self.o[key] if key else dict(self.o)

    def configure(self, **o):
        self.o.update(o)

    cget = actual


# ----- variables

class Variable:
    _count = 0
    default = ""

    def __init__(self, master=None, value=None, name=None):
        Variable._count += 1
        self._name = name or f"PY_VAR{Variable._count}"
        self._watch, self._views = [], []
        self._value = self._cast(self.default if value is None else value)

    def _cast(self, value):
        return value

    def get(self):
        return self._value

    def set(self, value):
        if not _on_main():
            _loop.after(0, self.set, value)
            return
        self._value = self._cast(value)
        for view in list(self._views):
            view()
        for mode, fn in list(self._watch):
            if mode == "write":
                try:
                    fn(self._name, "", "write")
                except Exception:
                    logger.exception("A field's change handler failed")

    def trace_add(self, mode, fn):
        self._watch.append((mode if isinstance(mode, str) else mode[0], fn))
        return fn

    def trace_remove(self, mode, fn):
        self._watch = [w for w in self._watch if w[1] is not fn]

    def trace(self, mode, fn):
        return self.trace_add({"w": "write", "r": "read", "u": "unset"}.get(mode, mode), fn)


class StringVar(Variable):
    def _cast(self, value):
        return "" if value is None else str(value)


class BooleanVar(Variable):
    default = False

    def _cast(self, value):
        return value.lower() in ("1", "true", "yes", "on") if isinstance(value, str) else bool(value)


class IntVar(Variable):
    default = 0

    def get(self):
        try:
            return int(float(self._value))
        except (TypeError, ValueError):
            raise real_tk.TclError(f'expected floating-point number but got "{self._value}"') from None


class DoubleVar(IntVar):
    default = 0.0

    def get(self):
        try:
            return float(self._value)
        except (TypeError, ValueError):
            raise real_tk.TclError(f'expected floating-point number but got "{self._value}"') from None


class Event:
    def __init__(self, widget, **o):
        self.widget, self.x, self.y, self.x_root, self.y_root = widget, 0, 0, 0, 0
        self.width = self.height = self.delta = self.state = self.num = 0
        self.keysym = self.char = ""
        self.__dict__.update(o)


class Port(QObject):
    """What a widget's QML item talks to."""

    def __init__(self, widget):
        super().__init__()
        self.widget = widget

    @Slot(str, result=bool)
    @Slot(str, float, float, result=bool)
    def event_(self, name, x=0, y=0):
        return self.widget._fire(name, x=int(x), y=int(y))

    @Slot(str, result=bool)
    def key(self, name):
        return self.widget._fire(f"<{name}>", keysym=name) or isinstance(self.widget, Main)     # Escape doesn't end a tool

    @Slot(int, int, result=bool)
    def pressed(self, key, modifiers):
        """Any key: True if the widget has a handler for it."""
        return self.widget._pressed(key, modifiers)

    @Slot(int, bool)
    def released(self, key, repeated):
        if not repeated:
            self.widget._fire(f"<KeyRelease-{_keysym(key, 0)}>", keysym=_keysym(key, 0))

    @Slot()
    def click(self):
        self.widget.invoke()

    @Slot()
    def relit(self):
        self.widget._relit()

    @Slot(str)
    def typed(self, text):
        self.widget._typed(text)

    @Slot(str)
    def chosen(self, text):
        self.widget._chosen(text)

    @Slot(int)
    def step(self, direction):
        self.widget._step(direction)

    @Slot(int, bool, bool, int)
    def row(self, index, ctrl, shift, column):
        self.widget._row_clicked(index, ctrl, shift, column)

    @Slot(int)
    @Slot(int, int)
    def rowOpen(self, index, column=0):
        self.widget._row_event("<Double-1>", index, column)

    @Slot(int)
    def rowMenu(self, index):
        self.widget._row_event("<Button-3>", index)

    @Slot(int)
    def rowToggle(self, index):
        self.widget._toggle(index)

    @Slot(int, bool)
    def rowMove(self, delta, shift):
        self.widget._move(delta, shift)

    @Slot(int)
    def header(self, index):
        self.widget._header(index)

    @Slot(int)
    def tab(self, index):
        self.widget.select(index)

    @Slot(int, int)
    def resized(self, w, h):
        self.widget._resized(w, h)

    @Slot()
    def opened(self):
        self.widget._focus_first()

    @Slot()
    def close(self):
        self.widget._close_asked()


_ALIAS = {"background": "bg", "foreground": "fg", "borderwidth": "bd"}
_KEYS = {"<Double-Button-1>": "<Double-1>", "<ButtonPress-1>": "<Button-1>", "<1>": "<Button-1>",
         "<ButtonRelease-1>": "<Button-1>", "<KP_Enter>": "<Return>", "<Control-A>": "<Control-a>",
         "<Key-Return>": "<Return>", "<Key-Escape>": "<Escape>", "<3>": "<Button-3>"}
_KEYSYMS = {Qt.Key_Return: "Return", Qt.Key_Enter: "Return", Qt.Key_Escape: "Escape", Qt.Key_Up: "Up", Qt.Key_Down: "Down",
            Qt.Key_Left: "Left", Qt.Key_Right: "Right", Qt.Key_Space: "space", Qt.Key_Delete: "Delete", Qt.Key_Backspace: "BackSpace",
            Qt.Key_Home: "Home", Qt.Key_End: "End", Qt.Key_PageUp: "Prior", Qt.Key_PageDown: "Next", Qt.Key_Tab: "Tab"}


def _keysym(key, modifiers):
    """Tk's name of a Qt key: Return, F5, p, or P with Shift."""
    if key in _KEYSYMS:
        return _KEYSYMS[key]
    if Qt.Key_F1 <= key <= Qt.Key_F12:
        return f"F{key - Qt.Key_F1 + 1}"
    if 0x20 < key < 0x7f:
        return chr(key) if modifiers & Qt.ShiftModifier.value else chr(key).lower()
    return ""


def _sequence(name):
    """One spelling for each event: <Key-r> is <r>, <1> is <Button-1>."""
    name = _KEYS.get(name, name)
    return re.sub(r"^<Key(Press)?-(?=.)", "<", name) if isinstance(name, str) else name


_LAYOUT = {"text", "font", "padx", "pady", "width", "height", "wraplength", "padding", "bd", "highlightthickness", "columns",
           "show", "textvariable", "values"}


def _pair(value):
    """A pad value as (before, after)."""
    if isinstance(value, str) and " " in value:
        value = value.split()
    if isinstance(value, (tuple, list)):
        return (int(value[0]), int(value[1])) if len(value) > 1 else (int(value[0]),) * 2
    return (int(value or 0),) * 2


def _tone(widget, look):
    """In a tool: the hub's colours for its own."""
    if "fill" in look:
        plain = "transparent" if not isinstance(widget, Text) else tones.PAGE
        look["fill"] = tones.button(look["fill"]) if isinstance(widget, Button) else tones.surface(look["fill"]) or plain
    if "ink" in look:
        look["ink"] = tones.ink(look["ink"], look.get("fill", ""))
    if "ringColor" in look:
        look["ringColor"] = tones.ring(look["ringColor"]) or "transparent"
    if widget._status_bar():
        look["fill"] = tones.RAISED
    return look


class Misc:
    kind = "Frame"
    defaults = {}

    def __init__(self, master=None, cnf=None, **o):
        if not _on_main():
            raise RuntimeError("Widgets can only be made on the UI thread")
        o = {_ALIAS.get(k, k): v for k, v in {**(cnf or {}), **o}.items()}
        o.pop("class_", None)
        self._name = o.pop("name", None) or f"w{id(self):x}"
        self.master, self._o = master, {**self.defaults, **o}
        self._kids, self._slaves, self._cols, self._rows = [], [], {}, {}
        self._geom, self._binds, self._alive, self._rect, self._sent = None, {}, True, (0, 0, 1, 1), {}
        self._propagate = True
        self.port = Port(self) if self.kind else None
        self._item = self._make_item() if self.kind else None
        if master is not None:
            master._kids.append(self)
            if self._item is not None and not isinstance(self, Window):
                self._item.setParentItem(master._slot())
        self._setup()
        self._watch_var()
        self._push()

    def _make_item(self):
        return _create(self.kind, w=self.port, visible=False)

    def _slot(self):
        """The item children are drawn in."""
        return self._item

    def _setup(self):
        pass

    # ----- options

    def _watch_var(self):
        var = self._o.get("textvariable")
        old = getattr(self, "_var", None)
        if var is old:
            return
        if old is not None and self._var_changed in old._views:
            old._views.remove(self._var_changed)
        self._var = var
        if isinstance(var, Variable):
            var._views.append(self._var_changed)

    def _var_changed(self):
        if self._alive:
            self._push()
            self._dirty()

    def configure(self, cnf=None, **o):
        if cnf is None and not o:
            return dict(self._o)
        if isinstance(cnf, str):
            return (cnf, cnf, cnf, "", self.cget(cnf))
        if not _on_main():
            _loop.after(0, lambda: self.configure(cnf, **o))
            return
        if not self._alive:
            raise real_tk.TclError(f'invalid command name "{self._name}"')
        o = {_ALIAS.get(k, k): v for k, v in {**(cnf or {}), **o}.items()}
        self._o.update(o)
        if "textvariable" in o:
            self._watch_var()
        self._push()
        if _LAYOUT & o.keys():
            self._dirty()

    config = configure

    def cget(self, key):
        key = _ALIAS.get(key, key)
        value = self._o.get(key, "normal" if key == "state" else "")
        if key == "font" and isinstance(value, tuple):
            return _FontValue(value)
        return value

    __getitem__ = cget

    def __setitem__(self, key, value):
        self.configure(**{key: value})

    def keys(self):
        return list(self._o)

    def __str__(self):
        return f"{self.master or ''}.{self._name}".replace("..", ".")

    # ----- to QML

    def _look(self):
        """The item's QML properties."""
        ring = int(self._o.get("highlightthickness") or 0)
        look = {"fill": self._o.get("bg") or "transparent", "ring": ring,
                "ringColor": self._o.get("highlightbackground") or "transparent",
                "hand": bool(self._o.get("cursor") in ("hand2", "pointinghand"))}
        if self.kind == "Frame":
            if self._heading():
                look.update(icon=_tool.icon[0], iconColor=_tool.icon[1])
            look["corner"] = 7 if any(c.__name__ == "Card" for c in type(self).__mro__) or any(
                c.__name__ == "Card" for c in type(self.master).__mro__) else 0
        return look

    def _heading(self):
        """Is this the bar with the tool's name? As high in every tool, with the name on the left."""
        return _tool is not None and self.kind == "Frame" and str(self._o.get("bg")).lower() in tones.HEADERS \
            and 40 <= int(self._o.get("height") or 0) <= 80

    def _status_bar(self):
        return _tool is not None and self._o.get("relief") == "sunken" and self.kind in ("Frame", "Label")

    def _text_look(self):
        family, size, bold, italic, struck = _font(self._o.get("font"))
        return {"family": family, "size": size, "bold": bold, "italic": italic}

    def _text(self):
        var = self._o.get("textvariable")
        return str(var.get()) if isinstance(var, Variable) else str(self._o.get("text") or "")

    @_ui
    def _push(self):
        if self._item is None:
            return
        look = self._look()
        for key, value in (look if _tool is None else _tone(self, look)).items():
            if key not in self._sent or self._sent[key] != value:
                self._sent[key] = value
                self._item.setProperty(key, value)

    # ----- events

    def bind(self, sequence=None, func=None, add=None):
        key = _sequence(sequence)
        if func is None:
            return self._binds.get(key)
        self._binds[key] = (self._binds.get(key, []) if add else []) + [func]
        if self._item is not None and key in ("<Button-1>", "<Double-1>", "<Button-3>", "<Enter>", "<Leave>") \
                and self.kind in ("Frame", "Label"):
            self._item.setProperty("live", True)
        return str(id(func))

    def unbind(self, sequence, _funcid=None):
        self._binds.pop(_sequence(sequence), None)

    def bind_all(self, sequence=None, func=None, add=None):
        self.winfo_toplevel().bind(sequence, func, add)

    def unbind_all(self, sequence):
        self.winfo_toplevel().unbind(sequence)

    def _fire(self, name, **o):
        handlers = self._binds.get(name) or []
        for fn in handlers:
            if not self._alive and name != "<Destroy>":
                break
            try:
                fn(Event(self, **o))
            except Exception:
                logger.exception("A %s handler failed", name)
        return bool(handlers)

    def _pressed(self, key, modifiers):
        name = _keysym(key, modifiers)
        if not name:
            return False
        held = "".join(text for flag, text in ((Qt.ControlModifier, "Control-"), (Qt.AltModifier, "Alt-"),
                                               (Qt.ShiftModifier, "Shift-" if len(name) > 1 else "")) if modifiers & flag.value)
        state = (4 if modifiers & Qt.ControlModifier.value else 0) | (1 if modifiers & Qt.ShiftModifier.value else 0)
        if self._fire(f"<{held}{name}>", keysym=name, state=state):
            return True
        # As in Tk, a handler for the key alone also gets it with a modifier. Not a letter: Ctrl+C is not C.
        return bool(held) and len(name) > 1 and self._fire(f"<{name}>", keysym=name, state=state)

    def event_generate(self, name, **_o):
        self._fire(name)

    # ----- scheduling, clipboard, focus

    def after(self, ms, fn=None, *args):
        """As in Tk, what a widget planned doesn't happen any more once it's gone."""
        return _loop.after(ms, lambda: self._alive and fn(*args)) if fn else None

    def after_idle(self, fn, *args):
        return _loop.after_idle(lambda: self._alive and fn(*args))

    def after_cancel(self, job):
        _loop.after_cancel(job)

    def clipboard_clear(self):
        _loop.clipboard_clear()

    def clipboard_append(self, text):
        _loop.clipboard_append(text)

    def clipboard_get(self, **_o):
        text = QGuiApplication.clipboard().text()
        if not text:
            raise real_tk.TclError("CLIPBOARD selection doesn't exist or form \"STRING\" not defined")
        return text

    @_ui
    def focus_set(self):
        if self._item is not None:
            self._item.forceActiveFocus()

    focus = focus_force = focus_set

    def focus_get(self):
        return None

    def update_idletasks(self):
        if not _on_main():              # the UI thread does it by itself
            return
        top = self.winfo_toplevel()
        if top._pending:
            top._layout()
        if _tool is not None:           # a tool may call this in a long loop, to show how far it is
            _tool.redraw()

    def update(self):
        self.update_idletasks()
        if _tool is not None and _on_main():
            _tool.app.processEvents()
            for _ in range(500):            # also what those events planned for now
                if not _loop.due():
                    break
                _tool.app.processEvents()

    def register(self, fn, *_a):
        return fn

    def nametowidget(self, name):
        return name

    def grab_set(self):
        pass

    grab_release = grab_set

    def lift(self, *_a):
        pass

    tkraise = lower = lift

    def option_add(self, *_a):
        pass

    def bell(self):
        pass

    # ----- winfo

    def winfo_toplevel(self):
        w = self
        while w.master is not None and not isinstance(w, Window):
            w = w.master
        return w

    def winfo_children(self):
        return list(self._kids)

    def winfo_exists(self):
        return self._alive

    def winfo_ismapped(self):
        return self._alive and self._geom is not None and (self.master is None or self.master.winfo_ismapped())

    winfo_viewable = winfo_ismapped

    def winfo_width(self):
        return self._rect[2]

    def winfo_height(self):
        return self._rect[3]

    def winfo_x(self):
        return self._rect[0]

    def winfo_y(self):
        return self._rect[1]

    def winfo_rootx(self):
        if self._item is not None:
            return int(self._item.mapToGlobal(QPointF(0, 0)).x())
        return self._rect[0] + (self.master.winfo_rootx() if self.master is not None else 0)

    def winfo_rooty(self):
        if self._item is not None:
            return int(self._item.mapToGlobal(QPointF(0, 0)).y())
        return self._rect[1] + (self.master.winfo_rooty() if self.master is not None else 0)

    def winfo_reqwidth(self):
        return self._req()[0]

    def winfo_reqheight(self):
        return self._req()[1]

    def winfo_screenwidth(self):
        return _screen(self).width()

    def winfo_screenheight(self):
        return _screen(self).height()

    def winfo_class(self):
        name = next(c.__name__ for c in type(self).__mro__ if c.__module__ == __name__)
        return f"T{name}" if isinstance(self, (_Themed, Combobox, Notebook, Progressbar, Separator)) else name

    def winfo_manager(self):
        return self._geom[0] if self._geom else ""

    @_ui
    def destroy(self):
        if not self._alive:
            return
        for kid in list(self._kids):
            kid.destroy()
        self._fire("<Destroy>")
        self._alive = False
        self._forget()
        var = getattr(self, "_var", None)
        if isinstance(var, Variable) and self._var_changed in var._views:
            var._views.remove(self._var_changed)
        if self.master is not None and self in self.master._kids:
            self.master._kids.remove(self)
        if self._item is not None:
            self._item.setVisible(False)
            self._item.deleteLater()
            self._item = None

    # ----- geometry managers

    @_ui
    def _forget(self):
        if self._geom:
            self._geom = None
            if self in self.master._slaves:
                self.master._slaves.remove(self)
            if self._item is not None:
                self._item.setVisible(False)
            self._dirty()

    @_ui
    def _manage(self, how, o, cnf=None):
        o = {**(cnf or {}), **o}
        o.pop("in_", None)
        before, after = o.pop("before", None), o.pop("after", None)
        old = self._geom[1] if self._geom and self._geom[0] == how else {}
        slaves = self.master._slaves
        if self in slaves and (before or after or not old):
            slaves.remove(self)
        self._geom = (how, {**old, **o})
        if self not in slaves:
            if before in slaves:
                slaves.insert(slaves.index(before), self)
            elif after in slaves:
                slaves.insert(slaves.index(after) + 1, self)
            else:
                slaves.append(self)
        self._dirty()

    def pack(self, cnf=None, **o):
        self._manage("pack", o, cnf)

    def grid(self, cnf=None, **o):
        if "row" not in o and not (self._geom and self._geom[0] == "grid"):
            o["row"] = max((s._geom[1].get("row", 0) + 1 for s in self.master._slaves if s._geom[0] == "grid"), default=0)
        self._manage("grid", o, cnf)

    def place(self, cnf=None, **o):
        self._manage("place", o, cnf)

    pack_configure, grid_configure, place_configure = pack, grid, place

    def pack_forget(self):
        self._forget()

    grid_forget = grid_remove = place_forget = forget = pack_forget

    def pack_info(self):
        if not self._geom:
            raise real_tk.TclError("window isn't packed")
        return dict(self._geom[1])

    grid_info = lambda self: dict(self._geom[1]) if self._geom else {}

    def pack_slaves(self):
        return list(self._slaves)

    def grid_slaves(self, row=None, column=None):
        return [s for s in self._slaves if (row is None or s._geom[1].get("row", 0) == row)
                and (column is None or s._geom[1].get("column", 0) == column)]

    def pack_propagate(self, flag=True):
        self._propagate = bool(flag)

    grid_propagate = propagate = pack_propagate

    def _track(self, table, index, o):
        for i in index if isinstance(index, (tuple, list)) else (index,):
            table.setdefault(i, {}).update(o)
        self._dirty()

    def columnconfigure(self, index, **o):
        self._track(self._cols, index, o)

    def rowconfigure(self, index, **o):
        self._track(self._rows, index, o)

    grid_columnconfigure, grid_rowconfigure = columnconfigure, rowconfigure

    def _dirty(self):
        top = self.winfo_toplevel()
        if isinstance(top, Window):
            top._schedule()

    def _inset(self):
        """(left, top, right, bottom) between the widget's edge and its slaves."""
        edge = int(self._o.get("bd") or 0) + int(self._o.get("highlightthickness") or 0)
        pad = self._o.get("padding")
        if pad:
            p = [int(v) for v in (pad if isinstance(pad, (tuple, list)) else str(pad).split())]
            left, top, right, bottom = (p * 4)[:4] if len(p) == 1 else (p + p)[:4] if len(p) == 2 else (p + [p[1]])[:4]
            return left + edge, top + edge, right + edge, bottom + edge
        x, y = _pair(self._o.get("padx")), _pair(self._o.get("pady"))
        if self._status_bar():
            return 16, 6, 16, 6
        if self._heading():
            return 46, 0, 20, 0         # after the icon
        return x[0] + edge, y[0] + edge, x[1] + edge, y[1] + edge

    def _own(self):
        """The size a widget without slaves asks for."""
        if self._heading():
            return 200, HEADING
        return int(self._o.get("width") or 0), int(self._o.get("height") or 0)

    def _req(self):
        top = self.winfo_toplevel()
        sizes = getattr(top, "_sizes", None)
        if sizes is None:
            return self._compute_req()
        if self not in sizes:
            sizes[self] = self._compute_req()
        return sizes[self]

    def _compute_req(self):
        if not self._slaves or not self._propagate:
            return self._own()
        left, top, right, bottom = self._inset()
        packed = [s for s in self._slaves if s._geom[0] == "pack"]
        gridded = [s for s in self._slaves if s._geom[0] == "grid"]
        w, h = _pack_size(packed) if packed else (0, 0)
        if gridded:
            cols, rows = self._grid_tracks(gridded)
            w, h = max(w, sum(cols)), max(h, sum(rows))
        return w + left + right, h + top + bottom

    def _arrange(self, x, y, w, h):
        w, h = max(1, int(w)), max(1, int(h))
        rect = (int(x), int(y), w, h)
        resized = rect[2:] != self._rect[2:]
        if self._item is not None:
            if rect != self._rect or not self._sent.get("placed"):
                self._sent["placed"] = True
                self._item.setPosition(QRectF(*rect).topLeft())
                self._item.setSize(QRectF(*rect).size())
            if not self._item.isVisible() or not self._sent.get("shown"):
                self._item.setVisible(True)
        self._rect = rect
        self._arrange_slaves()
        if resized and "<Configure>" in self._binds:
            _loop.after(0, lambda: self._alive and self._fire("<Configure>", width=w, height=h))

    def _arrange_slaves(self):
        if not self._slaves:
            return
        left, top, right, bottom = self._inset()
        w, h = self._rect[2] - left - right, self._rect[3] - top - bottom
        packed = [s for s in self._slaves if s._geom[0] == "pack"]
        gridded = [s for s in self._slaves if s._geom[0] == "grid"]
        if packed:
            _pack_place(packed, left, top, w, h)
        if gridded:
            self._grid_place(gridded, left, top, w, h)
        for s in self._slaves:
            if s._geom[0] == "place":
                o, (rw, rh) = s._geom[1], s._req()
                pw = int(o.get("width", rw) if "relwidth" not in o else float(o["relwidth"]) * w + int(o.get("width", 0)))
                ph = int(o.get("height", rh) if "relheight" not in o else float(o["relheight"]) * h + int(o.get("height", 0)))
                px, py = float(o.get("relx", 0)) * w + int(o.get("x", 0)), float(o.get("rely", 0)) * h + int(o.get("y", 0))
                anchor = o.get("anchor", "nw")
                if self._heading():
                    px, py = 12, h / 2 - ph / 2
                elif anchor == "center":
                    px, py = px - pw / 2, py - ph / 2
                else:
                    px -= pw if "e" in anchor else 0 if "w" in anchor else pw / 2
                    py -= ph if "s" in anchor else 0 if "n" in anchor else ph / 2
                s._arrange(left + px, top + py, pw, ph)

    # ----- grid

    def _grid_tracks(self, slaves):
        out = []
        for axis, (pos, span, pad, ipad, table) in enumerate((("column", "columnspan", "padx", "ipadx", self._cols),
                                                              ("row", "rowspan", "pady", "ipady", self._rows))):
            count = max([int(s._geom[1].get(pos, 0)) + int(s._geom[1].get(span, 1)) for s in slaves] + [i + 1 for i in table])
            size = [int(table.get(i, {}).get("minsize", 0)) for i in range(count)]
            for s in sorted(slaves, key=lambda s: int(s._geom[1].get(span, 1))):
                o = s._geom[1]
                need = s._req()[axis] + sum(_pair(o.get(pad))) + 2 * int(o.get(ipad, 0))
                first, n = int(o.get(pos, 0)), int(o.get(span, 1))
                cells = range(first, first + n)
                short = need - sum(size[i] for i in cells)
                if short > 0:
                    weighted = [i for i in cells if table.get(i, {}).get("weight")] or list(cells)
                    for k, i in enumerate(weighted):
                        size[i] += short // len(weighted) + (k < short % len(weighted))
            groups = {}
            for i in range(count):
                if table.get(i, {}).get("uniform"):
                    groups.setdefault(table[i]["uniform"], []).append(i)
            for members in groups.values():
                unit = max(size[i] / max(1, int(table[i].get("weight", 0) or 1)) for i in members)
                for i in members:
                    size[i] = int(unit * max(1, int(table[i].get("weight", 0) or 1)))
            out.append(size)
        return out

    def _grid_place(self, slaves, left, top, w, h):
        offsets = []
        for sizes, room, table in zip(self._grid_tracks(slaves), (w, h), (self._cols, self._rows)):
            weights = [int(table.get(i, {}).get("weight", 0) or 0) for i in range(len(sizes))]
            extra, total = room - sum(sizes), sum(weights)
            if total:
                for i, weight in enumerate(weights):
                    sizes[i] = max(int(table.get(i, {}).get("minsize", 0)), sizes[i] + extra * weight // total)
            edges = [0]
            for s in sizes:
                edges.append(edges[-1] + s)
            offsets.append(edges)
        xs, ys = offsets
        for s in slaves:
            o = s._geom[1]
            c, r = int(o.get("column", 0)), int(o.get("row", 0))
            x0, x1 = xs[c], xs[c + int(o.get("columnspan", 1))]
            y0, y1 = ys[r], ys[r + int(o.get("rowspan", 1))]
            px, py = _pair(o.get("padx")), _pair(o.get("pady"))
            sticky = "".join(o.get("sticky", "")) if not isinstance(o.get("sticky"), str) else o["sticky"]
            rw, rh = s._req()
            _put(s, x0 + px[0], y0 + py[0], x1 - x0 - sum(px), y1 - y0 - sum(py),
                 rw + 2 * int(o.get("ipadx", 0)), rh + 2 * int(o.get("ipady", 0)), sticky, left, top)


def _put(s, x, y, w, h, rw, rh, sticky, left, top):
    """Place s in a cell: filled where sticky holds both edges, else at that edge or the middle."""
    sw = w if "e" in sticky and "w" in sticky else min(rw, w)
    sh = h if "n" in sticky and "s" in sticky else min(rh, h)
    sx = x if "w" in sticky else x + w - sw if "e" in sticky else x + (w - sw) / 2
    sy = y if "n" in sticky else y + h - sh if "s" in sticky else y + (h - sh) / 2
    s._arrange(left + sx, top + sy, sw, sh)


def _pack_opts(s):
    o = s._geom[1]
    rw, rh = s._req()
    px, py = _pair(o.get("padx")), _pair(o.get("pady"))
    return (o.get("side", "top"), rw + 2 * int(o.get("ipadx", 0)), rh + 2 * int(o.get("ipady", 0)), px, py,
            bool(o.get("expand")) and o.get("expand") not in ("no", "0"))


def _pack_size(slaves):
    w = h = max_w = max_h = 0
    for s in slaves:
        side, rw, rh, px, py, _ = _pack_opts(s)
        if side in ("top", "bottom"):
            max_w = max(max_w, rw + sum(px) + w)
            h += rh + sum(py)
        else:
            max_h = max(max_h, rh + sum(py) + h)
            w += rw + sum(px)
    return max(max_w, w), max(max_h, h)


def _pack_share(opts, room, across):
    """Tk's XExpansion/YExpansion: how much of the free room the first of opts gets."""
    least, count = room, 0
    for side, rw, rh, px, py, expand in opts:
        size = rw + sum(px) if across else rh + sum(py)
        if (side in ("top", "bottom")) == across:
            if count:
                least = min(least, (room - size) // count)
        else:
            room -= size
            count += expand
    if count:
        least = min(least, room // count)
    return max(0, least)


def _pack_place(slaves, left, top, w, h):
    x = y = 0
    opts = [_pack_opts(s) for s in slaves]
    for i, s in enumerate(slaves):
        side, rw, rh, px, py, expand = opts[i]
        if side in ("top", "bottom"):
            fw, fh = w, rh + sum(py) + (_pack_share(opts[i:], h, False) if expand else 0)
            fh = min(fh, h)
            fx, fy = x, y if side == "top" else y + h - fh
            h -= fh
            y += fh if side == "top" else 0
        else:
            fh, fw = h, rw + sum(px) + (_pack_share(opts[i:], w, True) if expand else 0)
            fw = min(fw, w)
            fy, fx = y, x if side == "left" else x + w - fw
            w -= fw
            x += fw if side == "left" else 0
        o = s._geom[1]
        fill, anchor = o.get("fill", "none"), o.get("anchor", "center")
        anchor = "" if anchor == "center" else anchor
        sticky = ("ew" if fill in ("x", "both") else "".join(c for c in anchor if c in "ew")) + \
                 ("ns" if fill in ("y", "both") else "".join(c for c in anchor if c in "ns"))
        if fw <= 0 or fh <= 0:
            if s._item is not None:
                s._item.setVisible(False)
            continue
        _put(s, fx + px[0], fy + py[0], fw - sum(px), fh - sum(py), rw, rh, sticky, left, top)


# ----- windows

class Window(Misc):
    """A root (drawn in a page of the hub) or a Toplevel (a window of its own)."""

    def _setup(self):
        self._pending, self._sizes, self._title, self._size, self._min = False, None, "", None, (0, 0)
        self._protocols, self._hidden = {}, False

    def _schedule(self):
        if not self._pending and self._alive:
            self._pending = True
            _loop.after_idle(lambda: self._alive and self._pending and self._layout())

    def _layout(self):
        self._pending, self._sizes = False, {}
        try:
            self._arrange_window()
        finally:
            self._sizes = None

    def title(self, text=None):
        if text is None:
            return self._title
        self._title = str(text)
        self._push()

    def protocol(self, name, fn=None):
        self._protocols[name] = fn

    def geometry(self, spec=None):
        if spec is None:
            return "{2}x{3}+{0}+{1}".format(*self._rect)
        size = re.match(r"=?(\d+)x(\d+)", spec)
        if size:
            self._size = int(size[1]), int(size[2])
            self._schedule()

    def minsize(self, w=0, h=0):
        self._min = int(w or 0), int(h or 0)
        self._schedule()

    def _ignore(self, *_a, **_k):
        return ""

    maxsize = resizable = transient = attributes = iconbitmap = iconphoto = state = _ignore
    wm_attributes = wm_iconbitmap = wm_iconphoto = wm_transient = iconify = _ignore
    wm_title, wm_protocol, wm_geometry, wm_minsize = title, protocol, geometry, minsize

    def winfo_ismapped(self):
        return self._alive and not self._hidden

    winfo_viewable = winfo_ismapped

    def _corner(self):
        if self._item is not None and self._item.window() is not None:
            at = self._item.mapToGlobal(QPointF(0, 0))
            return int(at.x()), int(at.y())
        return _window.x(), _window.y()

    def winfo_rootx(self):
        return self._corner()[0]

    def winfo_rooty(self):
        return self._corner()[1]

    winfo_x, winfo_y = winfo_rootx, winfo_rooty

    def _close_asked(self):
        (self._protocols.get("WM_DELETE_WINDOW") or self.destroy)()

    def quit(self):
        pass


class Tk(Window):
    """The root of a page. resize() follows the page."""

    def _arrange_window(self):
        w, h = self._size or (1200, 800)
        self._arrange(0, 0, w, h)

    def resize(self, w, h):
        self._size = int(w), int(h)
        if self._kids:
            self._layout()

    def mainloop(self, *_a):
        pass


class Toplevel(Window):
    kind = "Window"
    paper = "#161b22"

    def __init__(self, master=None, **o):
        self._popup, self._tip, self._at = None, False, None
        self._user_size = self._given_size = None        # what the user dragged it to; what we made it
        self._from = None       # the window in use when it opened
        super().__init__(self._over(master), **o)
        _shown.append(self)
        self._schedule()

    def _over(self, master):
        return master if isinstance(master, Misc) else desk()

    def overrideredirect(self, flag=True):
        """Tooltips: no frame, at the place asked for, in the window of the widget they are about. A tool's may be anywhere."""
        if not flag or self._tip:
            return
        if _tool is not None:
            self._popup.setProperty("bare", True)
            return
        self._tip = True
        _shown.remove(self)
        old, self._popup = self._popup, None
        top = self.master.winfo_toplevel()._item
        host = top.window() if top is not None and top.window() is not None else _window
        self._popup = _create("Tip", w=self.port, parent=host.contentItem())
        self._item = self._popup.property("holder")
        for kid in self._kids:
            if kid._item is not None and not isinstance(kid, Window):
                kid._item.setParentItem(self._item)
        old.deleteLater()
        self._look()

    wm_overrideredirect = overrideredirect

    def geometry(self, spec=None):
        if spec is None:
            at = self._popup.framePosition() if not self._tip else None
            w, h = self._user_size or self._given_size or self._size or self._req()
            return f"{w}x{h}+{at.x() if at else 0}+{at.y() if at else 0}"
        at = re.search(r"\+(-?\d+)\+(-?\d+)$", spec)
        if at:
            self._at = int(at[1]), int(at[2])
            self._placed = False
            self._schedule()
        if re.match(r"=?\d+x\d+", spec):
            self._user_size = None
        return super().geometry(spec)

    wm_geometry = geometry

    def transient(self, master=None):
        """Stays above its master, and closes to it."""
        if isinstance(master, Misc) and not self._tip:
            self._popup.setTransientParent(_host(master))

    wm_transient = transient

    def resizable(self, width=True, height=True):
        self._popup.setProperty("fixed", not (width or height))

    def grab_set(self):
        """Only this window works until it closes."""
        if self._tip or self._popup.property("blocking"):
            return
        shown = self._popup.isVisible()
        if shown:                       # Qt takes a new modality only when a window is shown
            self._popup.setVisible(False)
        if self._popup.transientParent() is None:
            over = _host(self.master)
            if over is _window:
                over = front()
            self._popup.setTransientParent(over if over is not self._popup else _window)
        self._popup.setProperty("blocking", True)
        if shown:
            self._popup.setVisible(True)

    def lift(self, *_a):
        if not self._tip and self._popup.isVisible():
            to_front(self._popup)

    tkraise = lift

    def _make_item(self):
        self._popup = _create("Window", w=self.port)
        return self._popup.property("holder")

    def bind(self, sequence=None, func=None, add=None):
        if func is not None and not self._tip and _sequence(sequence) == "<Button-1>":
            self._popup.setProperty("live", True)
        return super().bind(sequence, func, add)

    def _look(self):
        if self._popup is not None:
            if not self._tip:
                self._popup.setTitle(self._title)
            fill = self._o.get("bg")
            self._popup.setProperty("fill", (fill if _tool is None else tones.surface(fill)) or self.paper)
        return {}

    def _resized(self, w, h):
        """By the user, or by Windows (maximised, snapped)."""
        if self._alive and (w, h) != self._given_size and (w, h) != self._user_size:
            self._user_size = w, h
            self._layout()

    _placed = False

    def _arrange_window(self):
        if self._hidden:
            return
        rw, rh = self._req()
        w, h = self._size or (rw, rh)
        if self._tip:
            at = self._popup.property("parent").mapFromGlobal(QPointF(*(self._at or (0, 0))))
            for name, value in (("x", at.x()), ("y", at.y()), ("innerWidth", w), ("innerHeight", h)):
                self._popup.setProperty(name, value)
            self._rect = (0, 0, w, h)
            self._arrange_slaves()
            self._popup.setProperty("visible", True)
            return
        over = self._popup.transientParent() or _host(self.master)
        room = over.screen().availableGeometry().adjusted(8, 40, -8, -8)
        fits = self._size is None or _tool is not None and self._popup.property("fixed")      # else nobody could make it bigger
        w, h = max(w, rw, self._min[0]), max(h, self._min[1], rh if fits else 0)
        w, h = self._user_size or (min(w, room.width()), min(h, room.height()))
        window = self._popup
        self._rect = (0, 0, w, h)
        self._arrange_slaves()
        if self._user_size:
            return
        self._given_size = w, h
        fixed = window.property("fixed")
        window.setMinimumSize(QSize(w, h) if fixed else QSize(min(self._min[0] or 200, w), min(self._min[1] or 100, h)))
        window.setMaximumSize(QSize(w, h) if fixed else QSize(16777215, 16777215))
        window.resize(w, h)
        if not self._placed:
            self._placed = True
            x, y = self._at or (over.x() + (over.width() - w) // 2, over.y() + (over.height() - h) // 2)
            if window.property("bare"):
                window.setPosition(*_on_screen(x, y, w, h))
                window.setVisible(True)
                return
            room = next((s.availableGeometry() for s in QGuiApplication.screens() if s.geometry().contains(x, y)), room)
            window.setFramePosition(QPoint(max(room.x(), min(x, room.right() - w)), max(room.y(), min(y, room.bottom() - h - 40))))
        if not window.isVisible():
            self._from = QGuiApplication.focusWindow()
            window.setVisible(True)
            window.requestActivate()

    def _next(self):
        """The windows that can have the keys when this one closes, if it has them."""
        if QGuiApplication.focusWindow() is not self._popup:
            return ()
        return self._from, self._popup.transientParent(), _host(self.master)

    def _focus_first(self):
        """The first field, when the window didn't choose one itself."""
        def walk(widget):
            for kid in widget.winfo_children():
                if isinstance(kid, (Entry, Treeview)) and kid._o.get("state") not in ("disabled", "readonly") \
                        and kid._item is not None and kid._item.isVisible():
                    return kid
                found = walk(kid)
                if found is not None:
                    return found
        first = walk(self) if self._alive else None
        if first is not None:
            first.focus_set()

    def attributes(self, *o):
        """Only "always on top"."""
        if len(o) > 1 and o[0] == "-topmost":
            self._popup.setProperty("above", bool(o[1]))
        return ""

    wm_attributes = attributes

    @_ui
    def withdraw(self):
        self._hidden = True
        after = self._next()
        self._popup.setProperty("visible", False)
        system.keys_to(*after)

    @_ui
    def deiconify(self):
        self._hidden = False
        self._schedule()
        self.lift()

    @_ui
    def destroy(self):
        if not self._alive:
            return
        after = self._next()
        popup, self._popup = self._popup, None
        if self in _shown:
            _shown.remove(self)
        self._fire_closed = getattr(self, "_fire_closed", [])
        super().destroy()
        popup.setProperty("visible", False)
        system.keys_to(*after)
        popup.deleteLater()
        for quit_loop in self._fire_closed:
            quit_loop()


class Main(Toplevel):
    """The Tk() of a tool in its own process."""
    paper = "#0d1117"

    def __init__(self, *_a, **_o):
        global _desk
        _tool.start()
        self._leaving = False
        super().__init__()
        _desk = self

    def _over(self, _master):
        return None

    def mainloop(self, *_a):
        self._leaving = False
        while self._alive and not self._leaving:
            loop = QEventLoop()
            self._fire_closed = [loop.quit]
            loop.exec()

    @_ui
    def destroy(self):
        if self._alive:
            super().destroy()
            _loop.forget()

    def quit(self):
        self._leaving = True
        for quit_loop in getattr(self, "_fire_closed", []):
            quit_loop()


def _wait_window(self, window=None):
    window = window or self
    if not window._alive:
        return
    if isinstance(window, Toplevel):
        window.grab_set()
    loop = QEventLoop()
    window._fire_closed = getattr(window, "_fire_closed", []) + [loop.quit]
    while window._alive:
        loop.exec()


Misc.wait_window = _wait_window


# ----- widgets

class Frame(Misc):
    pass


class LabelFrame(Frame):
    kind = "LabelFrame"

    def _look(self):
        look = {**super()._look(), **self._text_look(), "text": self._text(), "ink": self._o.get("fg") or "#f0f6fc"}
        if _tool is not None:
            look.update(bold=True, ink=tones.FG, fill=tones.surface(self._o.get("bg")) or self._card())
        return look

    def _card(self):
        """A box in a box has the other of the two card colours."""
        over, depth = self.master, 0
        while over is not None:
            depth, over = depth + isinstance(over, LabelFrame), over.master
        return tones.RAISED if depth % 2 else tones.CARD

    def _inset(self):
        left, top, right, bottom = super()._inset()
        return left + 6, top + _font(self._o.get("font"))[1] + 12, right + 6, bottom + 6


class PanedWindow(Frame):
    def add(self, child, weight=1, stretch="always", minsize=0, **_o):
        across = self._o.get("orient") == "horizontal"
        gap = int(self._o.get("sashwidth") or 0) if self._slaves else 0
        child.pack(side="left" if across else "top", fill="both", expand=bool(weight) and stretch != "never",
                   **{"padx" if across else "pady": (gap, 0)})


class Label(Misc):
    kind = "Label"

    def _setup(self):
        if _tool is not None and "bold" in str(self._o.get("font")) and (self.master._heading() or self.master.master and self.master.master._heading()):
            self._o["font"] = ("Segoe UI", 15, "bold")          # the tool's name

    def _look(self):
        o = self._o
        off = o.get("state") == "disabled"
        anchor = o.get("anchor") or ("w" if isinstance(self, _Themed) else "center")
        anchor = "" if anchor == "center" else anchor
        justify = o.get("justify") or "left"
        x, y = _pair(o.get("padx")), _pair(o.get("pady"))
        inset = self._inset() if o.get("padding") or self._status_bar() else (x[0], y[0], x[1], y[1])
        wrap, text = bool(int(o.get("wraplength") or 0)), self._text()
        return {**super()._look(), **self._text_look(), "text": _folds(text) if wrap else text, "justify": justify,
                "ink": (o.get("disabledforeground") or "#6e7681") if off else o.get("fg") or "#f0f6fc",
                "across": "left" if "w" in anchor else "right" if "e" in anchor else "center",
                "down": "top" if "n" in anchor else "bottom" if "s" in anchor else "center",
                "padL": inset[0], "padR": inset[2], "wrap": wrap, "many": "\n" in text,
                "icon": _font(o.get("font"))[0] == system.EMOJI}

    def _own(self):
        m, text = _measure(self._o.get("font")), self._text()
        wrap = int(self._o.get("wraplength") or 0)
        if wrap:
            w, h = _folded(self._o.get("font"), _folds(text), wrap)
        else:
            lines = text.split("\n")
            w, h = max(m.horizontalAdvance(line) for line in lines), m.height() * len(lines)
        if self._o.get("width"):
            w = abs(int(self._o["width"])) * m.horizontalAdvance("0") * 1.1
        if self._o.get("height"):
            h = int(self._o["height"]) * m.height()
        left, top, right, bottom = self._inset()
        return int(w) + 4 + left + right, int(h) + 3 + top + bottom


class Button(Misc):
    kind = "Button"

    def _look(self):
        o = self._o
        return {**self._text_look(), "text": self._text(), "ink": o.get("fg") or "#f0f6fc", "fill": o.get("bg") or "#262c36",
                "off": o.get("state") == "disabled"}

    def _own(self):
        m = _measure(self._o.get("font"))
        text = self._text()
        w = max(m.horizontalAdvance(line) for line in text.split("\n"))
        if self._o.get("width"):
            w = max(w, abs(int(self._o["width"])) * m.horizontalAdvance("0"))
        pad = sum(_pair(self._o.get("padx", 8)))
        return int(w) + max(16, pad) + 4, max(28, int(m.height() * (text.count("\n") + 1)) + sum(_pair(self._o.get("pady", 4))) + 2)

    def invoke(self):
        command = self._o.get("command")
        if self._o.get("state") != "disabled" and callable(command):
            try:
                return command()
            except Exception as exc:
                logger.exception("A button's command failed")
                messagebox.showerror("Error", str(exc))

    def _fire(self, name, **o):
        fill = self._o.get("bg")
        fired = super()._fire(name, **o)
        if fired and name == "<Enter>" and self._alive:
            self.configure(bg=fill)         # it lights up by itself, so not a second time by its handler
        return fired

    def flash(self):
        pass

    def state(self, spec=None):
        """ttk's: ["disabled"] or ["!disabled"]."""
        for s in spec or ():
            self.configure(state="normal" if s.startswith("!") else s)


class Checkbutton(Misc):
    kind = "Check"
    state = Button.state

    def _setup(self):
        self._flag = self._o.get("variable")
        if self._flag is None:
            self._flag = self._o["variable"] = BooleanVar()
        self._flag._views.append(self._flag_changed)

    def _flag_changed(self):
        if self._alive:
            self._push()

    def _on_value(self):
        return self._o.get("onvalue", True)

    def _look(self):
        return {"text": self._text(), "checked": self._is_on(), "off": self._o.get("state") == "disabled",
                "ink": self._o.get("fg") or "#f0f6fc"}

    def _is_on(self):
        return self._flag.get() == self._on_value()

    def _own(self):
        return int(_measure(("Segoe UI", 11)).horizontalAdvance(self._text())) + 32, 28

    def invoke(self):
        if self._o.get("state") == "disabled":
            return
        self._flag.set(self._o.get("offvalue", False) if self._is_on() else self._on_value())
        if callable(self._o.get("command")):
            self._o["command"]()

    def select(self):
        self._flag.set(self._on_value())

    def deselect(self):
        self._flag.set(self._o.get("offvalue", False))

    @_ui
    def destroy(self):
        if self._flag_changed in self._flag._views:
            self._flag._views.remove(self._flag_changed)
        super().destroy()


class Radiobutton(Checkbutton):
    def _on_value(self):
        return self._o.get("value")

    def _look(self):
        return {**super()._look(), "round": True}

    def invoke(self):
        if self._o.get("state") != "disabled":
            self._flag.set(self._on_value())
            if callable(self._o.get("command")):
                self._o["command"]()


class Entry(Misc):
    kind = "Entry"
    defaults = {"width": 20}

    def _setup(self):
        if not isinstance(self._o.get("textvariable"), Variable):
            self._o["textvariable"] = StringVar()

    def _look(self):
        return {"value": self._text(), "off": self._o.get("state") == "disabled",
                "locked": self._o.get("state") == "readonly", "secret": bool(self._o.get("show")),
                "family": _font(self._o.get("font"))[0]}

    def _own(self):
        return int(int(self._o.get("width") or 20) * 7.4) + 20, 30

    def _typed(self, text):
        if text != self._text():
            self._sent["value"] = text      # the field already shows it
            self._o["textvariable"].set(text)
            self._fire("<KeyRelease>")

    def get(self):
        return self._text()

    def set(self, text):
        self._o["textvariable"].set(text)

    def _index(self, i):
        return len(self.get()) if i in ("end", "insert") else int(i)

    def insert(self, index, text):
        old, i = self.get(), self._index(index)
        self.set(old[:i] + str(text) + old[i:])

    def delete(self, first, last=None):
        old, a = self.get(), self._index(first)
        self.set(old[:a] + old[self._index(last) if last is not None else a + 1:])

    def select_range(self, *_a):
        if self._item is not None:
            self._item.selectAll()

    selection_range = select_range

    def icursor(self, *_a):
        pass

    def xview_moveto(self, *_a):
        pass


class Spinbox(Entry):
    kind = "Spin"
    defaults = {"width": 8, "from_": 0, "to": 100, "increment": 1}

    def _own(self):
        w, h = super()._own()
        return w + 22, h

    def _step(self, direction):
        o = self._o
        values = o.get("values")
        if values:
            i = [str(v) for v in values].index(self.get()) if self.get() in [str(v) for v in values] else 0
            self.set(values[max(0, min(len(values) - 1, i + direction))])
        else:
            try:
                value = float(self.get().replace(",", ".")) + direction * float(o["increment"])
            except ValueError:
                value = float(o["from_"])
            value = max(float(o["from_"]), min(float(o["to"]), value))
            self.set(f"{value:g}")
        if callable(o.get("command")):
            o["command"]()


class Combobox(Entry):
    kind = "Combo"

    def _look(self):
        state = str(self._o.get("state") or "normal")
        return {"value": self._text(), "options": [str(v) for v in self._o.get("values") or ()], "typed": state == "normal",
                "off": state == "disabled"}

    def _own(self):
        w, h = super()._own()
        return w + 20, h

    def _chosen(self, text):
        self._sent["value"] = text
        self._o["textvariable"].set(text)
        self._fire("<<ComboboxSelected>>")

    def current(self, index=None):
        values = [str(v) for v in self._o.get("values") or ()]
        if index is None:
            return values.index(self.get()) if self.get() in values else -1
        self.set(values[index])

    def selection_clear(self):
        pass


class _Painter(QSyntaxHighlighter):
    """Draws the tags of a Text on the document that shows it."""

    def __init__(self, document, text):
        super().__init__(document)
        self.text = text

    def highlightBlock(self, line):
        start = self.currentBlock().position()
        end, spans = start + len(line), self.text._spans
        for a, b, tags in spans[bisect.bisect_right(spans, start, key=lambda span: span[1]):]:
            if a >= end:
                break
            a, b = max(a, start), min(b, end)
            self.setFormat(a - start, b - a, self.text._format(tags))


class Text(Misc):
    """The text is kept here and shown at most once per round of the event loop, so a long log stays quick."""
    kind = "Text"
    defaults = {"width": 40, "height": 10}

    def _setup(self):
        self._body, self._waiting, self._reveal = "", False, None
        self._spans = []            # (start, end, tags) of the text with tags, in order, not overlapping
        self._tags, self._formats, self._painter = {}, {}, None

    # ----- tags

    def tag_configure(self, tag, option=None, **o):
        self._tags.setdefault(tag, {}).update({_ALIAS.get(k, k): v for k, v in o.items()})
        self._relit()

    tag_config = tag_configure

    def _relit(self):
        """The tags changed, or the hub went to light or dark mode."""
        self._formats.clear()
        if self._spans:
            self._later(repaint=True)

    def _format(self, tags):
        if tags not in self._formats:
            look, paint = {}, QTextCharFormat()
            for tag in tags:
                look.update(self._tags.get(tag, {}))
            if look.get("fg"):
                paint.setForeground(_ask_item(self._item, "shade", QColor(self._sent_ink(look["fg"]))))
            if look.get("font"):
                family, size, bold, italic, _struck = _font(look["font"])
                paint.setFontFamilies([family])
                paint.setProperty(QTextCharFormat.FontPixelSize, size)
                paint.setFontWeight(QFont.Bold if bold else QFont.Normal)
                paint.setFontItalic(italic)
            self._formats[tags] = paint
        return self._formats[tags]

    def _sent_ink(self, color):
        return color if _tool is None else tones.ink(color, tones.surface(self._o.get("bg")))

    def _retag(self, at, added=0, removed=0, tags=()):
        """The spans, after text was added or removed at a place."""
        if removed:
            shift = lambda i: i if i <= at else max(at, i - removed)
            self._spans = [(shift(a), shift(b), t) for a, b, t in self._spans if shift(b) > shift(a)]
        if added:
            if self._spans and self._spans[-1][1] > at:
                out = []
                for a, b, t in self._spans:
                    if a < at < b:
                        out += [(a, at, t), (at + added, b + added, t)]
                    else:
                        out.append((a, b, t) if b <= at else (a + added, b + added, t))
                self._spans = out
            if tags:
                bisect.insort(self._spans, (at, at + added, tags))

    # ----- showing it

    def _later(self, repaint=False):
        self._repaint = repaint or getattr(self, "_repaint", False)
        if not self._waiting:
            self._waiting = True
            size = len(self._body)      # Qt lays all of it out again: a very long log is shown a few times a second
            if size < 50000:
                _loop.after_idle(self._show_body)
            else:
                _loop.after(min(300, size // 4000), self._show_body)

    def _show_body(self):
        self._waiting = False
        if not self._alive:
            return
        self._document = self._item.property("document")        # kept: Python would take the text along with it
        document = self._document.textDocument()
        if self._spans and self._painter is None:
            self._painter = _Painter(document, self)
        self._sent["value"] = self._body
        self._item.setProperty("value", self._body)
        if self._repaint and self._painter is not None:
            self._painter.rehighlight()
        self._repaint = False
        for a, _b, tags in self._spans:
            if any(self._tags.get(t, {}).get("justify") == "center" for t in tags):
                cursor, middle = QTextCursor(document), QTextBlockFormat()
                middle.setAlignment(Qt.AlignHCenter)
                cursor.setPosition(a)
                cursor.mergeBlockFormat(middle)
        if self._reveal is not None:
            _ask_item(self._item, "reveal", min(self._reveal, len(self._body)))
            self._reveal = None

    def see(self, index="end", *_a):
        self._reveal = self._index(index)
        self._later()

    def yview_moveto(self, fraction):
        self.see("1.0" if float(fraction) < 0.5 else "end")

    def _none(self, *_a, **_o):
        pass

    tag_add = tag_remove = mark_set = edit_reset = edit_modified = _none

    def yview(self, *index):
        if index and index[0] not in ("moveto", "scroll"):
            self.see(index[0])

    def _look(self):
        return {**self._text_look(), "off": self._o.get("state") == "disabled",
                "ink": self._o.get("fg") or "#f0f6fc", "fill": self._o.get("bg") or "#0d1117",
                "wrap": self._o.get("wrap", "char") != "none"}

    def _own(self):
        m = _measure(self._o.get("font"))
        return int(int(self._o["width"]) * m.horizontalAdvance("0")) + 20, int(int(self._o["height"]) * m.height()) + 14

    def _typed(self, text):
        self._body = self._sent["value"] = text
        self._fire("<KeyRelease>")

    def _index(self, index):
        index = str(index)
        back = re.search(r"-\s*(\d+)\s*c", index)
        base = re.split(r"[-+\s]", index)[0]
        if base in ("end", "insert"):
            at = len(self._body) + (1 if base == "end" else 0)
        else:
            line, _, col = base.partition(".")
            lines = self._body.split("\n")
            start = sum(len(x) + 1 for x in lines[:int(line) - 1])
            at = start + (len(lines[int(line) - 1]) if int(line) <= len(lines) else 0) if col == "end" else start + int(col or 0)
        return max(0, at - (int(back[1]) if back else 0))

    def get(self, first="1.0", last=None):
        a = self._index(first)
        return (self._body + "\n")[a:self._index(last) if last is not None else a + 1]

    def insert(self, index, text, *tags):
        if self._o.get("state") != "disabled":
            i, text = min(self._index(index), len(self._body)), str(text)
            self._body = self._body[:i] + text + self._body[i:]
            names = tags[0] if tags else ()
            self._retag(i, added=len(text), tags=(names,) if isinstance(names, str) and names else tuple(names or ()))
            self._later()

    def delete(self, first, last=None):
        if self._o.get("state") != "disabled":
            a = self._index(first)
            b = min(len(self._body), self._index(last) if last is not None else a + 1)
            self._body = self._body[:a] + self._body[b:]
            self._retag(a, removed=b - a)
            self._later()


class Progressbar(Misc):
    kind = "Bar"
    defaults = {"length": 100, "maximum": 100, "mode": "determinate", "value": 0}

    def _watch_var(self):
        self._o["textvariable"] = self._o.get("variable")
        self._var = getattr(self, "_var", None)
        super()._watch_var()

    def _look(self):
        value = self._var.get() if isinstance(self._var, Variable) else self._o["value"]
        return {"part": max(0.0, min(1.0, float(value or 0) / (float(self._o["maximum"] or 0) or 1))),
                "moving": self._o["mode"] == "indeterminate" and bool(self._o.get("running"))}

    def _own(self):
        return int(self._o["length"]), 10

    def start(self, *_a):
        self.configure(running=True)

    def stop(self):
        self.configure(running=False, value=0)

    def step(self, amount=1.0):
        self.configure(value=(float(self._o["value"]) + amount) % float(self._o["maximum"]))


class Scrollbar(Misc):
    """Lists and pages scroll by themselves here."""
    kind = None

    def set(self, *_a):
        pass


class Separator(Frame):
    defaults = {"bg": "#30363d", "width": 1, "height": 1}


class Canvas(Misc):
    """Used by FastRack to scroll a frame: create_window() is that frame. Of the drawing calls only a badge's work."""
    kind = "Canvas"

    def _setup(self):
        self._inner, self._ids, self._shapes = None, 0, []

    def _slot(self):
        return self._item.property("holder")

    def _new_id(self, *_a, **_o):
        self._ids += 1
        return self._ids

    create_rectangle = create_line = create_polygon = create_image = create_arc = _new_id

    def create_oval(self, x0, y0, x1, y1, fill="", **_o):
        self._shapes.append({"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0, "text": "",
                             "fill": fill if _tool is None else tones.badge(fill)})
        self._item.setProperty("shapes", self._shapes)
        return self._new_id()

    def create_text(self, x, y, text="", fill="", font=None, **_o):
        _family, size, bold, _italic, _struck = _font(font)
        self._shapes.append({"x": x, "y": y, "width": 0, "height": 0, "fill": fill, "text": text, "size": size, "bold": bold})
        self._item.setProperty("shapes", self._shapes)
        return self._new_id()

    def create_window(self, *_a, window=None, **_o):
        self._inner = window
        window._geom = ("canvas", {})
        self._dirty()
        return self._new_id()

    def _nothing(self, *_a, **_o):
        return None

    itemconfig = itemconfigure = coords = tag_bind = delete = xview = yview_scroll = xview_moveto = _nothing

    def yview(self, *to):
        """Which part shows, or what a scrollbar asks for (it has its own)."""
        if to or self._item is None:
            return None
        top, seen, whole = (self._item.property(p) for p in ("contentY", "height", "contentHeight"))
        return top / max(whole, seen, 1), min(1.0, (top + seen) / max(whole, seen, 1))

    def yview_moveto(self, fraction):
        if self._item is not None:
            self._item.setProperty("contentY", float(fraction) * self._item.property("contentHeight"))

    def bbox(self, *_a):
        return (0, 0, *(self._inner._rect[2:] if self._inner else (0, 0)))

    def canvasx(self, x):
        return x

    canvasy = canvasx

    def _own(self):
        w, h = super()._own()
        if self._inner is not None:
            w = w or self._inner._req()[0]
        return w or 380, h or 260

    def _arrange_slaves(self):
        if self._inner is not None and self._inner._alive:
            rw, rh = self._inner._req()
            w, h = max(rw, self._rect[2]), rh
            self._inner._arrange(0, 0, w, h)
            self._item.setProperty("contentWidth", w)
            self._item.setProperty("contentHeight", h)


class Notebook(Misc):
    kind = "Notebook"

    def _setup(self):
        self._tabs, self._current = [], 0

    def _look(self):
        return {"titles": [t.strip() for _c, t in self._tabs], "current": self._current}

    def add(self, child, text="", **_o):
        self._tabs.append((child, text))
        child._geom = ("tab", {})
        self._push()
        self._dirty()

    def _at(self, tab):
        if isinstance(tab, int):
            return tab
        return next(i for i, (c, _t) in enumerate(self._tabs) if c is tab or str(c) == str(tab))

    def select(self, tab=None):
        if tab is None:
            return str(self._tabs[self._current][0]) if self._tabs else ""
        self._current = self._at(tab)
        self._push()
        self._dirty()
        self._fire("<<NotebookTabChanged>>")

    def index(self, tab):
        return len(self._tabs) if tab == "end" else self._current if tab == "current" else self._at(tab)

    def tabs(self):
        return [str(c) for c, _t in self._tabs]

    def tab(self, tab, option=None, **o):
        i = self._at(tab)
        if "text" in o:
            self._tabs[i] = (self._tabs[i][0], o["text"])
            self._push()
        return self._tabs[i][1]

    def _compute_req(self):
        sizes = [c._req() for c, _t in self._tabs] or [(200, 100)]
        return max(s[0] for s in sizes), max(s[1] for s in sizes) + TABS

    def _arrange_slaves(self):
        for i, (child, _t) in enumerate(self._tabs):
            if i == self._current:
                child._arrange(0, TABS, self._rect[2], self._rect[3] - TABS)
            else:
                child._item.setVisible(False)


class Treeview(Misc):
    kind = "Tree"
    defaults = {"height": 10, "show": "tree headings", "selectmode": "extended"}

    def _setup(self):
        self._nodes = {"": {"kids": [], "parent": None}}
        self._heads, self._widths, self._tags = {}, {}, {}
        self._selected, self._anchor, self._ids, self._redraw = [], None, 0, False
        self._model = RowsModel(("iid", "depth", "cells", "ink", "strong", "slanted", "sel", "branch", "opened"), id_key="iid")
        self._item.setProperty("rows", self._model)

    def _columns(self):
        return [str(c) for c in self._o.get("columns") or ()]

    def _tree_shown(self):
        return "tree" in str(self._o.get("show"))

    def _look(self):
        cols = (["#0"] if self._tree_shown() else []) + self._columns()
        look = []
        for c in cols:
            o = {"width": 200, "minwidth": 20, "anchor": "w", "stretch": True, **self._widths.get(c, {})}
            head = self._heads.get(c, {})
            look.append({"text": str(head.get("text", "")), "width": int(int(o["width"]) * 1.05), "least": int(o["minwidth"]),
                         "stretch": bool(o["stretch"]), "sorts": callable(head.get("command")),
                         "side": "right" if "e" in o["anchor"] and o["anchor"] != "center" else
                                 "center" if o["anchor"] == "center" else "left"})
        return {"columns": look, "heads": "headings" in str(self._o.get("show")), "tree": self._tree_shown()}

    def _own(self):
        rows = int(self._o.get("height") or 10)
        if self._geom and self._geom[1].get("expand"):
            rows = min(rows, TREE_ROWS)
        cols = (["#0"] if self._tree_shown() else []) + self._columns()
        w = sum(int(self._widths.get(c, {}).get("minwidth", 20) if self._widths.get(c, {}).get("stretch", True)
                    and self._geom and self._geom[1].get("expand") else self._widths.get(c, {}).get("width", 200)) for c in cols)
        return max(w, 160), rows * ROW + (HEADER if "headings" in str(self._o.get("show")) else 0) + 2

    # ----- columns

    def heading(self, column, option=None, **o):
        self._heads.setdefault(self._column(column), {}).update(o)
        if not o:
            head = self._heads[self._column(column)]
            return head.get(option) if option else head
        self._push()

    def _column(self, column):
        if isinstance(column, int):
            return self._columns()[column]
        match = re.fullmatch(r"#(\d+)", str(column))
        return self._columns()[int(match[1]) - 1] if match and match[1] != "0" else str(column)

    def column(self, column, option=None, **o):
        entry = self._widths.setdefault(self._column(column), {})
        entry.update(o)
        if not o:
            return entry.get(option) if option else entry
        self._push()
        self._dirty()

    def tag_configure(self, tag, option=None, **o):
        self._tags.setdefault(tag, {}).update({_ALIAS.get(k, k): v for k, v in o.items()})
        self._draw()

    # ----- rows

    def _need(self, iid):
        if str(iid) not in self._nodes:
            raise real_tk.TclError(f"Item {iid} not found")
        return self._nodes[str(iid)]

    def insert(self, parent, index, iid=None, **o):
        if iid is None:
            self._ids += 1
            iid = f"I{self._ids:03X}"
        iid = str(iid)
        if iid in self._nodes:
            raise real_tk.TclError(f"Item {iid} already exists")
        kids = self._need(parent)["kids"]
        self._nodes[iid] = {"kids": [], "parent": str(parent), "text": str(o.get("text", "")),
                            "values": self._values(o.get("values")), "tags": self._tag_list(o.get("tags")),
                            "open": bool(o.get("open"))}
        kids.insert(len(kids) if index == "end" else int(index), iid)
        self._draw()
        return iid

    @staticmethod
    def _values(values):
        return [values] if isinstance(values, str) else list(values or ())

    @staticmethod
    def _tag_list(tags):
        return tuple(tags.split()) if isinstance(tags, str) else tuple(tags or ())

    def delete(self, *iids):
        for iid in [str(i) for one in iids for i in (one if isinstance(one, (tuple, list)) else (one,))]:
            node = self._need(iid)
            self.delete(*list(node["kids"]))
            self._nodes[node["parent"]]["kids"].remove(iid)
            del self._nodes[iid]
            if iid in self._selected:
                self._selected.remove(iid)
        self._draw()

    def get_children(self, item=""):
        return tuple(self._need(item or "")["kids"])

    def exists(self, iid):
        return str(iid) in self._nodes

    def parent(self, iid):
        return self._need(iid)["parent"]

    def index(self, iid):
        return self._nodes[self._need(iid)["parent"]]["kids"].index(str(iid))

    def next(self, iid):
        kids, i = self._nodes[self._need(iid)["parent"]]["kids"], self.index(iid)
        return kids[i + 1] if i + 1 < len(kids) else ""

    def prev(self, iid):
        kids, i = self._nodes[self._need(iid)["parent"]]["kids"], self.index(iid)
        return kids[i - 1] if i else ""

    def move(self, iid, parent, index):
        node = self._need(iid)
        self._nodes[node["parent"]]["kids"].remove(str(iid))
        kids = self._need(parent)["kids"]
        kids.insert(len(kids) if index == "end" else int(index), str(iid))
        node["parent"] = str(parent)
        self._draw()

    def item(self, iid, option=None, **o):
        node = self._need(iid)
        if not o:
            shown = {"text": node["text"], "values": tuple(node["values"]) or "", "tags": node["tags"], "open": node["open"]}
            return shown[option] if option else shown
        for key in ("text", "open"):
            if key in o:
                node[key] = o[key]
        if "values" in o:
            node["values"] = self._values(o["values"])
        if "tags" in o:
            node["tags"] = self._tag_list(o["tags"])
        self._draw()

    def set(self, iid, column=None, value=None):
        node, cols = self._need(iid), self._columns()
        values = node["values"] + [""] * (len(cols) - len(node["values"]))
        if column is None:
            return dict(zip(cols, values))
        i = cols.index(self._column(column))
        if value is None:
            return values[i]
        values[i] = value
        node["values"] = values
        self._draw()

    def _draw(self):
        if not self._redraw and self._alive:
            self._redraw = True
            _loop.after_idle(self._draw_now)

    def _shown(self):
        out = []

        def walk(iid, depth):
            for kid in self._nodes[iid]["kids"]:
                out.append((kid, depth))
                if self._nodes[kid]["open"]:
                    walk(kid, depth + 1)
        walk("", 0)
        return out

    def _draw_now(self):
        self._redraw = False
        if not self._alive:
            return
        cols, tree, rows, chosen = self._columns(), self._tree_shown(), [], set(self._selected)
        for iid, depth in self._shown():
            node, ink, font = self._nodes[iid], self._o.get("fg") or "#f0f6fc", None
            for tag in reversed(node["tags"]):
                ink, font = self._tags.get(tag, {}).get("fg", ink), self._tags.get(tag, {}).get("font", font)
            ink = ink if _tool is None else tones.ink(ink)
            _f, _s, bold, italic, _x = _font(font)
            cells = ([node["text"]] if tree else []) + [str(v) for v in node["values"]] + [""] * (len(cols) - len(node["values"]))
            rows.append({"iid": iid, "depth": depth, "cells": cells, "ink": ink, "strong": bold, "slanted": italic,
                         "sel": iid in chosen, "branch": bool(node["kids"]), "opened": node["open"]})
        self._model.set_rows(rows)

    # ----- selection

    def selection(self):
        order = {iid: i for i, (iid, _d) in enumerate(self._shown())} if len(self._selected) > 1 else {}
        return tuple(sorted(self._selected, key=lambda i: order.get(i, 0)))

    def _select(self, iids, later=True):
        iids = [str(i) for i in iids]
        if iids == self._selected:
            return
        self._selected = iids
        self._draw()
        if later:
            _loop.after(0, lambda: self._alive and self._fire("<<TreeviewSelect>>"))
        else:
            self._fire("<<TreeviewSelect>>")

    @staticmethod
    def _flat(iids):
        return [str(i) for one in iids for i in (one if isinstance(one, (tuple, list)) else (one,))]

    def selection_set(self, *iids):
        for iid in self._flat(iids):
            self._need(iid)
        self._select(self._flat(iids))

    def selection_add(self, *iids):
        self._select(self._selected + [i for i in self._flat(iids) if i not in self._selected])

    def selection_remove(self, *iids):
        gone = set(self._flat(iids))
        self._select([i for i in self._selected if i not in gone])

    def focus(self, iid=None):
        if iid is None:
            return self._anchor or ""
        self._anchor = str(iid)

    def see(self, iid):
        parent = self._need(iid)["parent"]
        while parent:
            self._nodes[parent]["open"] = True
            parent = self._nodes[parent]["parent"]
        self._draw()

        def show():
            row = self._model.find(str(iid)) if self._alive else -1
            if row >= 0:
                self._item.setProperty("shownRow", -1)
                self._item.setProperty("shownRow", row)
        _loop.after(0, show)

    def _row_clicked(self, index, ctrl, shift, column=0):
        if self._pick(index, ctrl, shift):
            self._fire("<Button-1>", x=column, y=index)

    def _pick(self, index, ctrl, shift):
        """Select a row the way a click with these keys does. False for a click that only makes the selection longer."""
        rows = [iid for iid, _d in self._shown()]
        if not 0 <= index < len(rows):
            return False
        iid = rows[index]
        self._last_row = iid
        many = self._o.get("selectmode") == "extended"
        if ctrl and many:
            self._select([i for i in self._selected if i != iid] if iid in self._selected else self._selected + [iid], False)
        elif shift and many and self._anchor in rows:
            a = rows.index(self._anchor)
            self._select(rows[min(a, index):max(a, index) + 1], False)
            return False
        elif self._o.get("selectmode") != "none":
            self._select([iid], False)
        self._anchor = iid
        return True

    def _row_event(self, name, index, column=0):
        rows = self._shown()
        if 0 <= index < len(rows):
            self._last_row = rows[index][0]
            if name == "<Button-3>" and self._last_row not in self._selected:
                self._select([self._last_row], False)
            self._fire(name, x=column, y=index)

    def _move(self, delta, shift):
        rows = [iid for iid, _d in self._shown()]
        if rows:
            at = rows.index(self._selected[-1]) if self._selected and self._selected[-1] in rows else (-1 if delta > 0 else 0)
            index = max(0, min(len(rows) - 1, at + delta))
            self._pick(index, False, shift)
            self.see(rows[index])

    def _toggle(self, index):
        rows = self._shown()
        if 0 <= index < len(rows):
            node = self._nodes[rows[index][0]]
            node["open"] = not node["open"]
            self._draw()
            self._fire("<<TreeviewOpen>>" if node["open"] else "<<TreeviewClose>>")

    def _header(self, index):
        cols = (["#0"] if self._tree_shown() else []) + self._columns()
        command = self._heads.get(cols[index], {}).get("command")
        if callable(command):
            command()

    # Mouse handlers get the numbers of the column and the row as event.x and event.y.
    def identify_row(self, y):
        rows = self._shown()
        return rows[y][0] if 0 <= y < len(rows) else ""

    def identify_column(self, x):
        return f"#{x if self._tree_shown() else x + 1}"

    def identify_region(self, _x, _y):
        return "cell"

    def identify_element(self, _x, _y):
        return "text"           # the arrow before a row handles its own clicks

    def identify(self, what, x, y):
        return {"region": self.identify_region, "element": self.identify_element}[what](x, y)

    def yview(self, *_a):
        pass

    xview = yview_moveto = yview

    def bbox(self, *_a):
        return ""



class Listbox(Treeview):
    """Tk's plain list: lines, found by their number."""
    defaults = {"height": 10, "show": "tree", "selectmode": "browse"}

    def _at(self, index):
        lines = self.get_children()
        return len(lines) if index == "end" else max(0, min(len(lines), int(index)))

    def insert(self, index, *texts):
        for i, text in enumerate(texts):
            super().insert("", self._at(index) + i if index != "end" else "end", text=str(text))

    def delete(self, first, last=None):
        super().delete(*self.get_children()[self._at(first):self._at(first if last is None else last) + 1])

    def get(self, first, last=None):
        texts = [self.item(i, "text") for i in self.get_children()]
        return texts[self._at(first)] if last is None else tuple(texts[self._at(first):self._at(last) + 1])

    def size(self):
        return len(self.get_children())

    def curselection(self):
        lines = self.get_children()
        return tuple(lines.index(i) for i in self.selection())

    def selection_set(self, first, last=None):
        self._select(list(self._selected) + [i for i in self.get_children()[self._at(first):self._at(first if last is None else last) + 1]
                                             if i not in self._selected])

    def selection_clear(self, *_a):
        self._select([])

    def see(self, index):
        lines = self.get_children()
        if lines:
            super().see(lines[min(self._at(index), len(lines) - 1)])


class _Themed:
    pass


def _themed(cls, **defaults):
    return type(cls.__name__, (cls, _Themed), {"defaults": {**cls.defaults, **defaults}})


class Style:
    def __init__(self, *_a):
        pass

    def _none(self, *_a, **_k):
        return ""

    configure = map = layout = lookup = theme_use = theme_names = element_create = _none


# ----- standing in for tkinter

def _module(name, **content):
    module = types.ModuleType(name)
    module.__dict__.update(content)
    return module


_widgets = {c.__name__: c for c in (Tk, Toplevel, Frame, LabelFrame, PanedWindow, Label, Button, Checkbutton, Radiobutton,
                                    Entry, Spinbox, Text, Scrollbar, Canvas, Listbox, Misc, Variable, StringVar, BooleanVar,
                                    IntVar, DoubleVar, Event)}
font = _module("tkinter.font", Font=Font, nametofont=lambda _name: Font(), BOLD="bold", NORMAL="normal")
ttk = _module("tkinter.ttk", Style=Style, Treeview=Treeview, Notebook=Notebook, Combobox=Combobox, Separator=Separator,
              Scrollbar=Scrollbar, Progressbar=Progressbar, Spinbox=Spinbox, Entry=Entry, Checkbutton=Checkbutton, Radiobutton=Radiobutton,
              PanedWindow=PanedWindow, Frame=_themed(Frame), LabelFrame=_themed(LabelFrame), Label=_themed(Label),
              Button=_themed(Button), Labelframe=_themed(LabelFrame), Widget=Misc)
tk = _module("tkinter", **{k: v for k, v in vars(constants).items() if not k.startswith("_")}, **_widgets,
             TclError=real_tk.TclError, Widget=Misc, Wm=Window, ttk=ttk, font=font, messagebox=messagebox,
             simpledialog=simpledialog, filedialog=filedialog, colorchooser=colorchooser, TkVersion=8.6)
tk.__path__ = []

# Helpers that wrap widgets, in their Qt version.
_make_button = lambda parent, text="", command=None, **o: Button(parent, text=text, command=command, **o)


def _flat_button(parent, text, command, bg, fg, font, hover_bg=None, hover_fg=None, disabled_fg="#6e7681", padx=1, pady=1,
                 state="normal", anchor=None, **o):
    return Button(parent, text=text, command=command, bg=bg, fg=fg, font=font, padx=padx, pady=pady, state=state, **o)


_FAKES = {
    "ui_theme": _module("ui_theme", **{k: v for k, v in vars(ui_theme).items() if not k.startswith("__")}),
    "tkinter": tk, "tkinter.ttk": ttk, "tkinter.font": font,
    "shared_color_button": _module("shared_color_button", make_button=_make_button, ColorButton=Button, POINTER_CURSOR="hand2"),
    "shared_scrollbar_style": _module("shared_scrollbar_style", CleanScrolledText=Text, apply_clean_scrollbars=lambda *_a: None,
                                      clean_scrollbar_style=lambda *_a, **_k: ""),
    "shared_window_icon": _module("shared_window_icon", apply_category_icon=lambda *_a, **_k: None),
    "shared_wheel_scroll": _module("shared_wheel_scroll", install_wheel_scrolling=lambda *_a, **_k: None),
}
_FAKES["ui_theme"].make_flat_button = _flat_button


@contextlib.contextmanager
def standing_in():
    kept = {name: sys.modules.get(name) for name in _FAKES}
    sys.modules.update(_FAKES)
    try:
        yield
    finally:
        for name, module in kept.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module


def load(name):
    """Import one of WINDOWS with these widgets, also when the hub had already imported it with Tk's."""
    for loaded in [m for m in sys.modules if any(m == f or m.startswith(f + ".") for f in WINDOWS)]:
        if not getattr(sys.modules[loaded], "_on_qt", False):
            del sys.modules[loaded]
    before = set(sys.modules)
    with standing_in():
        module = importlib.import_module(name)
    for loaded in set(sys.modules) - before:
        if any(loaded == f or loaded.startswith(f + ".") for f in WINDOWS):
            sys.modules[loaded]._on_qt = True
    return module
