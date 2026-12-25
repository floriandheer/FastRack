"""Continue: the newest work file of a project, the one to go on with.

A work file is the file of a program you make things in (a Blender scene, a Live set), not what came out of it. Backups,
autosaves and the folders with deliveries, renders and a client's own files don't count.
"""
import os
import re
import time
from collections import deque
from typing import Optional

from project_focus import FUTURE_SLACK_S, IGNORED_DIRS

WORK_EXTENSIONS = {
    ".blend", ".hip", ".hiplc", ".hipnc", ".c4d", ".ma", ".mb", ".max", ".spp", ".rcproj",          # 3D
    ".aep", ".prproj", ".drp", ".comp", ".nk",                                                      # video
    ".af", ".afdesign", ".afphoto", ".afpub", ".psd", ".psb", ".ai", ".xcf",                        # pictures and layouts
    ".avc", ".toe", ".godot",                                                                       # realtime
    ".als", ".rpp", ".flp",                                                                         # sound
    ".f3d", ".fcstd", ".scad", ".3dm", ".skp", ".dwg", ".3mf",                                      # things to make
}
# Folder names without their number: "03_Outgoing" is "outgoing".
NOT_WORK = {"backup", "backups", "autosave", "auto-save", "incoming", "outgoing", "export", "exports", "delivery", "render",
            "renders", "preview", "library"}
BACKUP_NAME = re.compile(r"([_-]bak\d*|[ _.-]autosave\d*|\.recovered)$", re.IGNORECASE)
MAX_ENTRIES, MAX_DEPTH = 8000, 7


def _bare(name: str) -> str:
    return re.sub(r"^[\d_\s.-]+", "", name).lower()


def is_work_file(name: str) -> bool:
    stem, extension = os.path.splitext(name)
    return extension.lower() in WORK_EXTENSIONS and not name.startswith(("~", ".")) and not BACKUP_NAME.search(stem)


def newest_work_file(folder: Optional[str], *, max_entries: int = MAX_ENTRIES, now: Optional[float] = None) -> str:
    """The path of the work file saved last below `folder`, or "". Reads at most `max_entries` entries, the upper folders
    first, and never opens a file, so one that is only in the cloud stays there."""
    if not folder:
        return ""
    limit = (time.time() if now is None else now) + FUTURE_SLACK_S
    best, saved, left = "", 0.0, max_entries
    folders = deque([(str(folder), 0)])
    while folders:
        path, depth = folders.popleft()
        try:
            with os.scandir(path) as found:
                for entry in found:
                    left -= 1
                    if left < 0:
                        return best
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            name = entry.name.lower()
                            if depth < MAX_DEPTH and name not in IGNORED_DIRS and _bare(name) not in NOT_WORK:
                                folders.append((entry.path, depth + 1))
                        elif is_work_file(entry.name):
                            when = entry.stat(follow_symlinks=False).st_mtime
                            if saved < when <= limit:
                                best, saved = entry.path, when
                    except OSError:
                        continue
        except OSError:
            continue
    return best
