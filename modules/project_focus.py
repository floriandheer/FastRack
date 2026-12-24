"""What you are working on now, across categories: the Overview board.

A project is on the board when

* it is **starred**: a mark you set and clear by hand (★); or, with
  automatic picking on (the default),
* it was **worked on recently**: something done to it in FastRack (its
  folder opened, an action or a workflow step run, invoiced) or a file in its
  folder written or added, within ``recent_days``; or
* its **category is cleaned up**: the category has at most ``few`` open
  projects, so every one of them is something you are working on.

Open means active, not a sandbox and not a webshop product (products stay
active for as long as they are for sale, so they would keep a category from
ever counting as cleaned up). Archived projects are never on the board,
starred or not; the star is kept, so restoring a project brings it back.

The star lives in the project's metadata (``starred``, ``starred_at``). What
FastRack did to a project, and the newest change found in its folder, live in
a small activity file in the app data folder: a log of use, not project data,
so recording it never rewrites the project store.
"""

import json
import os
import tempfile
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from pipeline_categories import archive_category, creative_categories
from shared_logging import get_logger

logger = get_logger(__name__)

STARRED_KEY = "starred"
STARRED_AT_KEY = "starred_at"

# Defaults for the automatic rules (the board lets you change them).
DEFAULT_RECENT_DAYS = 14
DEFAULT_FEW = 5
# What it offers instead, and where that is kept (tracker_settings.json).
RECENT_CHOICES = (3, 7, 14, 30, 60, 90)
FEW_CHOICES = (0, 3, 5, 8, 10, 15)
SETTING_AUTO = "overview_auto"
SETTING_RECENT = "overview_recent_days"
SETTING_FEW = "overview_few"

ALL = "*"                       # the board's "All categories" filter
SCAN_MAX_AGE_S = 10 * 60        # how long the last read of a project's folder stays good

# Why a project is on the board.
STARRED, RECENT, SETTLED = "starred", "recent", "settled"

# The folder scan reads at most this many entries, this deep, per project, so
# a project with a huge tree (a photo library, node_modules) can't stall it.
MAX_SCAN_ENTRIES = 5000
MAX_SCAN_DEPTH = 4

# Files FastRack itself writes into project folders, and system clutter: a
# change to these is not work on the project.
IGNORED_FILES = {
    ".fastrack.json",          # the project's identity (project_identity)
    ".fastrack_posted.json",   # Social posts marked posted (Channels)
    "desktop.ini", "thumbs.db", ".ds_store", "icon\r",
}
IGNORED_DIRS = {
    ".git", ".svn", ".hg", "node_modules", "__pycache__", ".venv", "venv",
    "$recycle.bin", "system volume information", ".cache", ".pytest_cache",
    ".stfolder", ".stversions",   # Syncthing's own bookkeeping
}
# A file dated further ahead than this (a camera with its clock wrong) is
# not taken as a change: it would keep the project "recent" for years.
FUTURE_SLACK_S = 24 * 3600


# ---------------------------------------------------------------------------
# The star
# ---------------------------------------------------------------------------

def is_starred(project: Optional[Dict]) -> bool:
    return bool(((project or {}).get("metadata") or {}).get(STARRED_KEY))


def set_starred(db, project_id: str, starred: bool) -> bool:
    """Star or unstar a project in the project store. Returns the new state;
    raises KeyError for an unknown project."""
    project = db.get_project_by_id(project_id)
    if project is None:
        raise KeyError(project_id)
    if is_starred(project) == bool(starred):
        return bool(starred)
    db.update_project_metadata(project_id, {
        STARRED_KEY: bool(starred),
        STARRED_AT_KEY: datetime.now().isoformat(timespec="seconds") if starred else None,
    })
    return bool(starred)


def toggle_star(db, project_id: str) -> bool:
    project = db.get_project_by_id(project_id)
    if project is None:
        raise KeyError(project_id)
    return set_starred(db, project_id, not is_starred(project))


# ---------------------------------------------------------------------------
# Activity: what FastRack did to a project, and its folder's newest change
# ---------------------------------------------------------------------------

def activity_path() -> Path:
    """FASTRACK_ACTIVITY overrides it (tests point it at a temporary file)."""
    override = os.environ.get("FASTRACK_ACTIVITY")
    if override:
        return Path(override)
    from shared_appdata import get_appdata_path
    return get_appdata_path() / "project_activity.json"


class ActivityLog:
    """``{"version": 1, "projects": {id: {...}}}`` where an entry holds

    touched   when FastRack last did something to the project (epoch s)
    what      what that was ("Opened its folder", "Ran Export")
    folder    the newest change found in its folder (epoch s, or None)
    scanned   when the folder was last read (epoch s)
    """

    VERSION = 1

    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else activity_path()
        self._projects: Dict[str, Dict] = {}
        self.reload()

    def reload(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError) as exc:
            logger.warning(f"Unreadable project activity file {self.path}: {exc}")
            data = {}
        projects = data.get("projects") if isinstance(data, dict) else None
        self._projects = {k: dict(v) for k, v in (projects or {}).items()
                          if isinstance(k, str) and isinstance(v, dict)}

    def get(self, project_id: Optional[str]) -> Dict:
        return dict(self._projects.get(project_id or "", {}))

    def touch(self, project_id: Optional[str], what: str, when: Optional[float] = None) -> None:
        """FastRack did something to the project: note it, and save."""
        if not project_id:
            return
        entry = self._projects.setdefault(project_id, {})
        entry["touched"] = float(when if when is not None else time.time())
        entry["what"] = what
        self.save()

    def record_scans(self, results: Dict[str, Optional[float]], when: Optional[float] = None) -> None:
        """Folder scan results ``{id: newest change or None}``, saved once."""
        if not results:
            return
        when = float(when if when is not None else time.time())
        for pid, newest in results.items():
            entry = self._projects.setdefault(pid, {})
            entry["folder"] = newest
            entry["scanned"] = when
        self.save()

    def forget(self, keep_ids: Iterable[str]) -> None:
        """Drop entries of projects that are gone (not saved by itself)."""
        keep = set(keep_ids)
        for pid in [p for p in self._projects if p not in keep]:
            del self._projects[pid]

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".activity-", suffix=".json", dir=self.path.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    json.dump({"version": self.VERSION, "projects": self._projects}, stream,
                              indent=1, ensure_ascii=False)
                os.replace(tmp, self.path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        except OSError as exc:
            logger.warning(f"Could not save project activity to {self.path}: {exc}")


_shared_log: Optional[ActivityLog] = None


def activity_log() -> ActivityLog:
    """The process-wide log (re-created when FASTRACK_ACTIVITY changes)."""
    global _shared_log
    path = activity_path()
    if _shared_log is None or _shared_log.path != path:
        _shared_log = ActivityLog(path)
    return _shared_log


def note_activity(project: Optional[Dict], what: str) -> None:
    """Record that FastRack did something to a project. Never raises: this
    is bookkeeping beside the real action."""
    try:
        activity_log().touch((project or {}).get("id"), what)
    except Exception as exc:  # pragma: no cover - bookkeeping must not break actions
        logger.warning(f"Could not record activity for {project and project.get('id')}: {exc}")


def _stat_times(stat_result, is_dir: bool) -> Tuple[float, ...]:
    """The times that say a file was worked on: written (mtime) or added
    (creation; a copy keeps the original's mtime but gets a new creation time
    on Windows and macOS). A folder counts only when it was made: its mtime
    also changes when FastRack writes its identity file into it."""
    birth = getattr(stat_result, "st_birthtime", None)
    if birth is None and os.name == "nt":
        birth = stat_result.st_ctime   # creation time on Windows before 3.12
    if is_dir:
        return (birth,) if birth else ()
    return (stat_result.st_mtime, birth) if birth else (stat_result.st_mtime,)


def newest_change(folder, *, max_entries: int = MAX_SCAN_ENTRIES, max_depth: int = MAX_SCAN_DEPTH,
                  now: Optional[float] = None) -> Optional[float]:
    """The newest change below ``folder`` (epoch seconds), reading at most
    ``max_entries`` entries breadth-first down to ``max_depth``; None when
    the folder is missing or holds nothing that counts."""
    if not folder:
        return None
    limit = (now if now is not None else time.time()) + FUTURE_SLACK_S
    newest: Optional[float] = None
    budget = max_entries
    level = [str(folder)]
    for depth in range(max_depth + 1):
        below = []
        for directory in level:
            try:
                with os.scandir(directory) as it:
                    for entry in it:
                        if budget <= 0:
                            return newest
                        budget -= 1
                        name = entry.name.lower()
                        try:
                            is_dir = entry.is_dir(follow_symlinks=False)
                        except OSError:
                            continue
                        if is_dir and name in IGNORED_DIRS:
                            continue
                        if not is_dir and name in IGNORED_FILES:
                            continue
                        try:
                            st = entry.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        for t in _stat_times(st, is_dir):
                            if t and t <= limit and (newest is None or t > newest):
                                newest = t
                        if is_dir and depth < max_depth:
                            below.append(entry.path)
            except OSError:
                continue
        if not below:
            break
        level = below
    return newest


# ---------------------------------------------------------------------------
# Picking the board
# ---------------------------------------------------------------------------

def is_product(project: Dict) -> bool:
    meta = project.get("metadata") or {}
    return meta.get("physical_subtype") == "Product" or bool(meta.get("is_product"))


def is_sandbox(project: Dict) -> bool:
    return bool((project.get("metadata") or {}).get("is_sandbox"))


def is_open(project: Dict) -> bool:
    """Active work: active, not a sandbox, not a webshop product."""
    return project.get("status") == "active" and not is_sandbox(project) and not is_product(project)


def category_of(project: Dict) -> Optional[str]:
    return archive_category(project.get("project_type", ""))


def _date_ts(text: str) -> Optional[float]:
    try:
        d = date.fromisoformat((text or "")[:10])
    except ValueError:
        return None
    return datetime(d.year, d.month, d.day).timestamp()


def last_activity(project: Dict, entry: Optional[Dict], now: Optional[float] = None
                  ) -> Tuple[Optional[float], str]:
    """(when, what) of the newest sign of work on a project: something done
    in FastRack, a change in its folder, or its own date (a shoot from three
    days ago is likely still being worked on)."""
    now = now if now is not None else time.time()
    entry = entry or {}
    candidates = []
    if entry.get("touched"):
        candidates.append((entry["touched"], entry.get("what") or "Worked on in FastRack"))
    if entry.get("folder"):
        candidates.append((entry["folder"], "Folder changed"))
    day = _date_ts(project.get("date_created", ""))
    if day is not None and day <= now:
        candidates.append((day, "Project date"))
    if not candidates:
        return None, ""
    return max(candidates, key=lambda c: c[0])


@dataclass
class Pick:
    project: Dict
    reasons: List[str]
    when: Optional[float]
    what: str

    @property
    def starred(self) -> bool:
        return STARRED in self.reasons


@dataclass
class Column:
    category: str
    picks: List[Pick] = field(default_factory=list)
    open_count: int = 0
    settled: bool = False     # the whole category shows (few open projects)


@dataclass
class Board:
    columns: List[Column]
    auto: bool
    recent_days: int
    few: int

    @property
    def count(self) -> int:
        return sum(len(c.picks) for c in self.columns)

    def find(self, project_id: str) -> Optional[Pick]:
        for column in self.columns:
            for pick in column.picks:
                if pick.project.get("id") == project_id:
                    return pick
        return None


def pick_board(projects: Iterable[Dict], activity: Dict[str, Dict], *, auto: bool = True,
               recent_days: int = DEFAULT_RECENT_DAYS, few: int = DEFAULT_FEW,
               categories: Optional[List[str]] = None, now: Optional[float] = None) -> Board:
    """Sort the projects onto the board, one column per category in
    ``categories`` (default: every project category), each column starred
    projects first, then the most recently worked on."""
    now = now if now is not None else time.time()
    order = list(categories) if categories is not None else creative_categories()
    columns = {name: Column(name) for name in order}
    by_category: Dict[str, List[Dict]] = {name: [] for name in order}
    for project in projects:
        cat = category_of(project)
        if cat in by_category and project.get("status") != "archived":
            by_category[cat].append(project)

    cutoff = now - max(0, int(recent_days)) * 86400
    for cat, members in by_category.items():
        column = columns[cat]
        open_projects = [p for p in members if is_open(p)]
        column.open_count = len(open_projects)
        column.settled = auto and 0 < column.open_count <= max(0, int(few))
        for project in members:
            reasons = []
            if is_starred(project):
                reasons.append(STARRED)
            when, what = last_activity(project, activity.get(project.get("id"), {}), now)
            if auto and not is_sandbox(project) and project.get("status") == "active":
                if when is not None and when >= cutoff:
                    reasons.append(RECENT)
                if column.settled and is_open(project):
                    reasons.append(SETTLED)
            if reasons:
                column.picks.append(Pick(project, reasons, when, what))
        column.picks.sort(key=lambda p: (not p.starred, -(p.when or 0),
                                         (p.project.get("project_name") or "").lower()))
    return Board([columns[name] for name in order], auto, int(recent_days), int(few))


def scan_candidates(projects: Iterable[Dict]) -> List[Dict]:
    """The projects whose folders are worth reading for the automatic rule:
    active and not a sandbox (starred ones too, for their 'worked on' line)."""
    return [p for p in projects
            if p.get("status") == "active" and (not is_sandbox(p) or is_starred(p))]


def describe_when(when: Optional[float], now: Optional[float] = None) -> str:
    """'just now', '3 h ago', 'yesterday', '5 days ago', '3 weeks ago',
    '2025-06-01'."""
    if when is None:
        return ""
    now = now if now is not None else time.time()
    seconds = max(0, now - when)
    if seconds < 3600:
        return "just now"
    if seconds < 86400:
        return f"{int(seconds // 3600)} h ago"
    days = int(seconds // 86400)
    if days == 1:
        return "yesterday"
    if days < 14:
        return f"{days} days ago"
    if days < 60:
        return f"{days // 7} weeks ago"
    return datetime.fromtimestamp(when).strftime("%Y-%m-%d")
