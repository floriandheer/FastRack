"""Staying behind other windows in fullscreen (Settings > General), on Windows.

Windows brings a window to the front when it is clicked. The hub then becomes the active window where it is, so what is open
over it stays in sight. Alt+Tab and its taskbar button do bring it to the front: then you ask for the hub itself.

It isn't pushed down, only not lifted, and that matters: Windows hides the taskbar under a fullscreen window that has no other
program over it on that monitor. Pushed to the bottom at every click and key, as an earlier version did, it had the taskbar
over it all the time.
"""
import ctypes
import sys

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication
from PySide6.QtGui import QGuiApplication

WM_ACTIVATE, WM_MOUSEACTIVATE, WM_WINDOWPOSCHANGING, WM_POINTERACTIVATE = 0x006, 0x021, 0x046, 0x24B
SWP_NOZORDER, SWP_NOACTIVATE = 0x04, 0x10


class MSG(ctypes.Structure):
    _fields_ = [("hwnd", ctypes.c_void_p), ("message", ctypes.c_uint), ("wParam", ctypes.c_size_t), ("lParam", ctypes.c_ssize_t)]


class WINDOWPOS(ctypes.Structure):
    _fields_ = [("hwnd", ctypes.c_void_p), ("after", ctypes.c_void_p), ("x", ctypes.c_int), ("y", ctypes.c_int),
                ("cx", ctypes.c_int), ("cy", ctypes.c_int), ("flags", ctypes.c_uint)]


class StayBehind(QAbstractNativeEventFilter):
    def __init__(self):
        super().__init__()
        self._hwnd, self._clicked = None, False

    def set(self, on, window):
        """Only while it is on do the window's messages pass through here."""
        on = on and sys.platform == "win32" and QGuiApplication.platformName() == "windows"
        app = QCoreApplication.instance()
        if on and self._hwnd is None:
            app.installNativeEventFilter(self)
        elif not on and self._hwnd is not None:
            app.removeNativeEventFilter(self)
        self._hwnd, self._clicked = int(window.winId()) if on else None, False

    @property
    def on(self):
        return self._hwnd is not None

    def nativeEventFilter(self, _kind, message):
        msg = MSG.from_address(int(message))
        if msg.hwnd == self._hwnd:
            if msg.message in (WM_MOUSEACTIVATE, WM_POINTERACTIVATE):
                self._clicked = True
            elif msg.message == WM_ACTIVATE:
                self._clicked = False
            elif msg.message == WM_WINDOWPOSCHANGING:
                pos = WINDOWPOS.from_address(msg.lParam)
                if not pos.flags & SWP_NOZORDER and (self._clicked or pos.flags & SWP_NOACTIVATE or self._own_closed()):
                    pos.flags |= SWP_NOZORDER
        return False, 0

    @staticmethod
    def _own_closed():
        """One of the hub's own windows (the record, Settings) closes, and the hub gets the keys back."""
        window = QGuiApplication.focusWindow()
        return window is not None and not window.isVisible()
