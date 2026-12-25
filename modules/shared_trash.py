"""Deleting files the way Explorer and Finder do: to the Recycle Bin or the Trash, where they can be put back.

    from shared_trash import to_trash
    failed = to_trash(paths)        # [(path, why), ...]

A drive without a Recycle Bin (most network drives) can't keep them: Windows then asks before it deletes them for good.
"""
import ctypes
import os
import subprocess
import sys
from typing import Callable, List, Optional, Tuple

BIN = "Trash" if sys.platform == "darwin" else "Recycle Bin"
AT_ONCE = 40


class TrashError(Exception):
    """It can't be done at all, with what to do about it."""


def trash_with_finder(paths: List[str], chunk: int = AT_ONCE,
                      run: Callable[..., "subprocess.CompletedProcess"] = subprocess.run) -> None:
    """Move files to the Trash through Finder (keeps 'Put Back'). Raises TrashError; files already moved stay moved."""
    for start in range(0, len(paths), chunk):
        items = ", ".join('POSIX file "%s"' % p.replace("\\", "\\\\").replace('"', '\\"') for p in paths[start:start + chunk])
        done = run(["osascript", "-e", f'tell application "Finder" to delete {{{items}}}'],
                   capture_output=True, text=True, timeout=300)
        if done.returncode != 0:
            err = done.stderr.strip()
            if "-1743" in err or "not authorized" in err.lower():
                raise TrashError("macOS blocked control of Finder. Allow it under System Settings > Privacy & Security "
                                 f"> Automation, then try again. ({start} of {len(paths)} files were moved before this.)")
            raise TrashError(f"Finder could not move the files to the Trash: {err or 'unknown error'} "
                             f"({start} of {len(paths)} files were moved before this.)")


def recycle_on_windows(paths: List[str]) -> None:
    """One call of the shell for all of them. It says little about what went wrong: look at what is still there."""
    from ctypes import wintypes

    class Operation(ctypes.Structure):          # SHFILEOPSTRUCTW
        _fields_ = [("window", wintypes.HWND), ("what", wintypes.UINT), ("source", ctypes.c_void_p), ("target", ctypes.c_void_p),
                    ("flags", ctypes.c_ushort), ("aborted", wintypes.BOOL), ("names", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]
    delete, allow_undo, no_confirmation, silent, warn_if_for_good = 3, 0x40, 0x10, 0x4, 0x4000
    names = ctypes.create_unicode_buffer("\0".join(paths) + "\0")       # a list ends with two zeros; the buffer adds the last one
    operation = Operation(what=delete, source=ctypes.addressof(names), flags=allow_undo | no_confirmation | silent | warn_if_for_good)
    move = ctypes.WinDLL("shell32").SHFileOperationW
    move.argtypes, move.restype = [ctypes.POINTER(Operation)], ctypes.c_int
    move(ctypes.byref(operation))


def to_trash(paths: List[str], progress: Optional[Callable[[int, int], None]] = None) -> List[Tuple[str, str]]:
    """Move these files there. Returns the ones that are still where they were, with why. progress(done, total) may raise to stop
    between two groups of files."""
    if sys.platform == "win32":
        move = recycle_on_windows
    elif sys.platform == "darwin":
        move = trash_with_finder
    else:
        raise TrashError("Moving files to the Recycle Bin only works on Windows and on a Mac.")
    paths, failed = [os.path.abspath(p) for p in paths], []
    for start in range(0, len(paths), AT_ONCE):
        if progress:
            progress(start, len(paths))
        group = [p for p in paths[start:start + AT_ONCE] if os.path.lexists(p)]
        if group:
            move(group)
        failed += [(p, f"it could not be moved to the {BIN}. Is it open in another program?") for p in group if os.path.lexists(p)]
    if progress:
        progress(len(paths), len(paths))
    return failed
