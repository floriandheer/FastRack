"""The fonts of the hub and its tools, on Windows and on a Mac, and what the Mac does with their windows."""
import contextlib
import ctypes
import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
from shiboken6 import isValid

MAC = sys.platform == "darwin"
TEXT, MONO, EMOJI = "Segoe UI", "Consolas", "Segoe UI Emoji"


def call_it(name):
    """The name in the Mac's Dock and menu bar, which is Python's otherwise. Before the QApplication: the Mac reads it then."""
    if not MAC:
        return
    mac, ref = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"), ctypes.c_void_p
    mac.CFBundleGetMainBundle.restype = mac.CFBundleGetInfoDictionary.restype = mac.CFStringCreateWithCString.restype = ref

    def text(words):
        return ref(mac.CFStringCreateWithCString(None, words.encode(), 0x08000100))     # that is UTF-8
    about = ref(mac.CFBundleGetInfoDictionary(ref(mac.CFBundleGetMainBundle())))
    mac.CFDictionarySetValue(about, text("CFBundleName"), text(name))


def _mac(to, what, *numbers):
    """Calls a function of the Mac's windows by its own name. to: an object, or the name of a class."""
    objc, ref = ctypes.CDLL("/usr/lib/libobjc.dylib"), ctypes.c_void_p
    objc.objc_getClass.restype = objc.sel_registerName.restype = ref
    call = ctypes.CFUNCTYPE(ref, ref, ref, *[ctypes.c_long] * len(numbers))(("objc_msgSend", objc))
    return call(objc.objc_getClass(to) if isinstance(to, bytes) else to, objc.sel_registerName(what), *numbers)


def dock_icon(on):
    """Whether this program has an icon in the Mac's Dock. While FastRack is fullscreen a tool has none: a Mac shows the windows
    of a program that has one on another desktop, and stays there when they close."""
    if MAC and QGuiApplication.platformName() == "cocoa":
        _mac(_mac(b"NSApplication", b"sharedApplication"), b"setActivationPolicy:", 0 if on else 1)


def keys_to(*windows):
    """A window has closed: the first of these that is still there gets the keys. Windows gives them to the window under it; a Mac
    chooses by itself, often the hub, and after a file picker no window at all."""
    if MAC:
        there = (w for w in windows if w is not None and isValid(w) and w.isVisible() and not w.windowStates() & Qt.WindowMinimized)
        window = next(there, None)
        if window is not None:
            window.requestActivate()


@contextlib.contextmanager
def keys_back():
    """Around a window that is the system's own, such as a file picker."""
    used = QGuiApplication.focusWindow()
    try:
        yield
    finally:
        keys_to(used)


def setup(app):
    """Before the first window."""
    global TEXT, MONO, EMOJI
    signs = "Segoe UI Symbol"
    if MAC:
        # It only has coloured emoji of its own. And Tab stops at buttons too, as everywhere else.
        QFontDatabase.addApplicationFont(str(Path(__file__).parents[2] / "assets" / "NotoEmoji.ttf"))
        # TitleFont, as GeneralFont is one a Mac doesn't have on the screen of the tests ("offscreen").
        TEXT, MONO, EMOJI = QFontDatabase.systemFont(QFontDatabase.TitleFont).family(), "Menlo", "Noto Emoji"
        signs = EMOJI
        app.styleHints().setTabFocusBehavior(Qt.TabFocusAllControls)
    font = QFont(TEXT)
    font.setPixelSize(12)       # a point isn't the same size on both
    app.setFont(font)
    os.environ["QT_DISABLE_EMOJI_SEGMENTER"] = "1"      # signs in a text are flat and in its colour:
    QFont.insertSubstitution(TEXT, signs)               # they come from this font, not the coloured one


def family(name):
    """The font for a window that asks for this one."""
    if name == "Consolas":
        return MONO
    if MAC:
        return EMOJI if "Emoji" in name or "Symbol" in name else TEXT
    return TEXT if name in ("Arial", "Helvetica", "TkDefaultFont", "") else name

