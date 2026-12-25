"""One FastRack at a time: starting it while it is open brings that one to the front.

Needs nothing but Python, as main() asks first() before it loads anything else: a second start takes a moment and shows nothing.
It is about one profile (the file is in its logs folder), so the tests never meet the FastRack you work in.
"""
import ctypes
import os
import sys
import time

from shared_appdata import get_appdata_path

WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
FAR = 1 << 30               # the byte that is locked: far behind the text, as nobody else can read a locked one
_file = None


def first(wait=30):
    """True: from here on this is the one. False: there is one already, and it is in front now."""
    end = time.monotonic() + wait           # that one may still be starting
    while not _take():
        if _show():
            return False
        if time.monotonic() > end:          # it is stuck without a window: better a second one than none
            return True
        time.sleep(0.1)
    return True


def here(window):
    """The window of this one is there: the number that Windows knows it by."""
    if _file is not None:
        _file.truncate(0)
        _file.write(f"{os.getpid()} {window}".encode())


def done():
    """This one has closed. What it still finishes keeps nobody waiting."""
    global _file
    if _file is not None:
        _file.truncate(0)
        _file.close()
        _file = None


def _path():
    return get_appdata_path() / "logs" / "open.lock"


def _take():
    """False while another one has the file. It is free again when that program ends, however it ends."""
    global _file
    try:
        _path().parent.mkdir(parents=True, exist_ok=True)
        file = open(_path(), "ab+", buffering=0)
    except OSError:
        return True                         # then nobody can tell: just start
    try:
        if WINDOWS:
            import msvcrt
            file.seek(FAR)
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        file.close()
        return False
    file.truncate(0)
    _file = file
    return True


def _show():
    """The other one's window to the front. False while it has none."""
    try:
        process, window = map(int, _path().read_bytes().split())
    except (OSError, ValueError):
        return False
    if MAC:
        from shared_mac import objc
        app = objc(b"NSRunningApplication", b"runningApplicationWithProcessIdentifier:", process)
        objc(app, b"activateWithOptions:", 3)       # with all its windows, over what is in front now
        return True
    return not WINDOWS or _show_window(process, window)


def _show_window(process, window):
    user, whose = ctypes.WinDLL("user32"), ctypes.c_ulong()
    handle = ctypes.c_void_p
    user.GetForegroundWindow.restype = user.GetLastActivePopup.restype = handle
    for name in ("IsWindowVisible", "IsIconic", "SetForegroundWindow", "GetLastActivePopup"):
        getattr(user, name).argtypes = [handle]
    user.GetWindowThreadProcessId.argtypes = [handle, handle]
    user.ShowWindowAsync.argtypes = [handle, ctypes.c_int]
    user.GetWindowThreadProcessId(window, ctypes.byref(whose))
    if whose.value != process or not user.IsWindowVisible(window):
        return False
    if user.IsIconic(window):
        user.ShowWindowAsync(window, 9)                 # SW_RESTORE: maximized again if it was
    window = user.GetLastActivePopup(window)            # a window of it that is open over it has the keys
    # Windows lets a program do this that was started from the one in front, and an icon is. If it doesn't, then as part of
    # the one in front.
    if not user.SetForegroundWindow(window):
        me, front = ctypes.WinDLL("kernel32").GetCurrentThreadId(), user.GetWindowThreadProcessId(user.GetForegroundWindow(), None)
        if front and user.AttachThreadInput(me, front, True):
            user.SetForegroundWindow(window)
            user.AttachThreadInput(me, front, False)
    return True

