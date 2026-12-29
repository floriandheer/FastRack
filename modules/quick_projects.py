"""Quick projects: small things that need a folder, and no client, category or steps. Without widgets.

One is a folder right in a sandbox whose name starts with a date, "2026-12-26_Poster". The name is all there is to it: nothing is
kept in the project store, so one looks the same on every computer that has the folder. It can be in the general sandbox or in that of a
category, where real projects can be too (the Sandbox box in the form of a new project).
"""
import errno
import os
import re
import shutil
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, List, Optional, Tuple

from project_continue import newest_work_file
from project_focus import FUTURE_SLACK_S, IGNORED_DIRS

NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})[_ ](.+)$")
NOT_IN_NAMES = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
NOT_COPIED = {"desktop.ini", "thumbs.db", ".ds_store"}
OLD_AFTER_DAYS = 30
MOST_ENTRIES = 5000             # looked at in one quick project
KEPT_IN = "From_Sandbox"        # the folder it becomes in a real project


@dataclass(frozen=True)
class Info:
    """What the list says about one."""
    files: int = 0
    more: bool = False          # there are more files than were counted
    changed: float = 0.0
    work_file: str = ""         # the one to go on with
    newest: str = ""            # the file saved last, of any kind


def is_quick(root: str, path: str) -> bool:
    same = os.path.normcase(os.path.abspath(os.path.dirname(path))) == os.path.normcase(os.path.abspath(root))
    return same and _date(os.path.basename(path)) is not None


def has_only_a_name(folder_name: str) -> bool:
    """A real project has more parts: its kind, client or place. That is how the sandbox of a category tells them apart."""
    return _date(folder_name) is not None and "_" not in NAME.match(folder_name).group(2)


def _date(folder_name: str) -> Optional[datetime]:
    found = NAME.match(folder_name)
    try:
        return datetime.strptime(found.group(1), "%Y-%m-%d") if found else None
    except ValueError:
        return None


def made(path: str) -> float:
    date = _date(os.path.basename(path))
    return date.timestamp() if date else 0.0


def title(path: str) -> str:
    """Its name without the date."""
    return NAME.sub(r"\2", os.path.basename(path))


def clean(name: str) -> str:
    """The name as a folder can have it, without the _ that stands between the parts of a real project's name."""
    return re.sub(r"[_\s]+", " ", NOT_IN_NAMES.sub("-", name)).strip(" .-")[:80].rstrip(" .")


def folder_for(root: str, name: str, today: Optional[datetime] = None) -> str:
    return os.path.join(root, f"{today or datetime.now():%Y-%m-%d}_{clean(name)}")


def free(path: str) -> str:
    """This path, or with a number behind it when it is taken."""
    stem, extension = (path, "") if os.path.isdir(path) else os.path.splitext(path)
    number, out = 2, path
    while os.path.lexists(out):
        out, number = f"{stem} {number}{extension}", number + 1
    return out


def count(sandbox: str) -> int:
    """How many projects are in it, quick or real."""
    try:
        with os.scandir(sandbox) as found:
            return sum(_date(e.name) is not None and e.is_dir(follow_symlinks=False) for e in found)
    except OSError:
        return 0


def look(path: str) -> Info:
    """Reads the names and dates in its folder, never what is in a file."""
    files, changed, newest, saved, left = 0, 0.0, "", 0.0, MOST_ENTRIES
    limit = time.time() + FUTURE_SLACK_S
    try:
        changed = min(os.path.getmtime(path), limit)
    except OSError:
        pass
    made = _date(os.path.basename(path))
    changed = max(changed, min(made.timestamp(), limit)) if made else changed
    folders = [path]
    while folders and left > 0:
        try:
            with os.scandir(folders.pop(0)) as found:
                for entry in found:
                    left -= 1
                    if left <= 0:
                        break
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name.lower() not in IGNORED_DIRS:
                            folders.append(entry.path)
                    elif entry.name.lower() not in NOT_COPIED:
                        files += 1
                        when = entry.stat(follow_symlinks=False).st_mtime
                        if saved < when <= limit:
                            newest, saved = entry.path, when
        except OSError:
            continue
    return Info(files, left <= 0, max(changed, saved), newest_work_file(path), newest)


def is_old(info: Info, now: Optional[float] = None) -> bool:
    return bool(info.changed) and (time.time() if now is None else now) - info.changed > OLD_AFTER_DAYS * 86400


def when_text(changed: float, now: Optional[datetime] = None) -> str:
    days = ((now or datetime.now()).date() - datetime.fromtimestamp(changed).date()).days
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 14:
        return f"{days} days ago"
    return f"{days // 7} weeks ago" if days < 70 else f"{days // 30} months ago"


def copy_in(sources: Iterable[str], folder: str) -> List[Tuple[str, str]]:
    """Copies files and folders into it, next to what is there. Returns the ones that failed, with why. One folder alone gives
    what is in it, not another folder inside this one."""
    sources, failed = [os.path.abspath(s) for s in sources], []
    if len(sources) == 1 and os.path.isdir(sources[0]):
        try:
            inside = sorted(os.path.join(sources[0], n) for n in os.listdir(sources[0]))
        except OSError as exc:
            return [(sources[0], str(exc))]
        if _holds(sources[0], folder):
            return [(sources[0], "the Sandbox is inside it")]
        sources = [p for p in inside if os.path.basename(p).lower() not in NOT_COPIED]
    for source in sources:
        target = free(os.path.join(folder, os.path.basename(source)))
        try:
            if _holds(source, folder):
                raise OSError("the Sandbox is inside it")
            shutil.copytree(source, target) if os.path.isdir(source) else shutil.copy2(source, target)
        except (OSError, shutil.Error) as exc:
            failed.append((source, str(exc)))
    return failed


def _holds(source: str, folder: str) -> bool:
    source, folder = (os.path.normcase(os.path.realpath(p)) for p in (source, folder))
    return folder == source or folder.startswith(source.rstrip(os.sep) + os.sep)


def move_into(path: str, project_folder: str) -> str:
    """The quick project becomes a folder of a real project. Returns where it is. Raises OSError, and it is still where it was."""
    return _move(path, free(os.path.join(project_folder, KEPT_IN)))


def move_to(path: str, sandbox: str) -> str:
    """To another sandbox, with the same date. Returns where it is. Raises OSError, and it is still where it was."""
    os.makedirs(sandbox, exist_ok=True)
    return _move(path, free(os.path.join(sandbox, f"{os.path.basename(path)[:10]}_{clean(title(path))}")))


def _move(path: str, target: str) -> str:
    try:
        os.rename(path, target)
    except OSError as exc:
        if exc.errno != errno.EXDEV:        # not another drive: a file in it is open, for instance
            raise
        try:
            shutil.copytree(path, target)
        except OSError:
            shutil.rmtree(target, ignore_errors=True)
            raise
        shutil.rmtree(path, ignore_errors=True)
    return target


def category_of(info: Info) -> str:
    """The category it most likely belongs to, by the kind of its files."""
    extension = os.path.splitext(info.work_file or info.newest)[1].lower()
    for category, extensions in (("Audio", {".als", ".rpp", ".flp", ".wav", ".mp3", ".flac"}),
                                 ("RealTime", {".avc", ".toe", ".godot"}),
                                 ("Physical", {".f3d", ".fcstd", ".scad", ".3dm", ".skp", ".dwg", ".3mf", ".stl"}),
                                 ("Web", {".html", ".css", ".js", ".ts"})):
        if extension in extensions:
            return category
    return "Visual"
