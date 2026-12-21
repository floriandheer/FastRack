"""
Profile backup: a daily snapshot of the FastRack profile in the synced work folder.

The profile (%LOCALAPPDATA%\\PipelineManager, see shared_appdata) holds what
exists nowhere else: the invoice registry, the project database, contacts,
stars, workflow ticks and every setting. It sits on the local disk, outside the
Synology work folder. A snapshot copies all of it except the logs into one zip
in <folder>/<computer name>/, so a lost disk costs at most a day.

- Databases are copied with SQLite's backup API, which gives a consistent copy
  while FastRack (or its WooCommerce poll) is writing, including what is still
  in the write-ahead log. Each copy must pass an integrity check.
- The zip is written under a temporary name, read back and checked against its
  manifest.json (every file with its size and SHA-256), and only then renamed,
  so the folder only ever holds whole snapshots.
- Each computer has its own subfolder: the PC and the Mac never replace or
  prune each other's snapshots.
- The newest `keep` snapshots of this computer stay; older ones are deleted.
  Only files named by this module are ever deleted.

To restore: close FastRack, unzip a snapshot into the profile folder (leave out
manifest.json), start FastRack.
"""

import hashlib
import json
import os
import platform
import re
import sqlite3
import tempfile
import threading
import zipfile
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from shared_appdata import get_appdata_path
from shared_logging import get_logger

logger = get_logger(__name__)

PREFIX = "FastRack-profile-"
SUFFIX = ".zip"
PARTIAL = ".partial"
STAMP = "%Y%m%dT%H%M%SZ"
MANIFEST = "manifest.json"
FORMAT_VERSION = 1
_SNAPSHOT_NAME = re.compile(r"^FastRack-profile-(\d{8}T\d{6}Z)\.zip$")

INTERVAL = timedelta(hours=24)
SKIP_DIRS = ("logs",)                 # top-level profile folders left out
SQLITE_HEADER = b"SQLite format 3\x00"
SQLITE_SIDECARS = ("-wal", "-shm", "-journal")


class BackupError(RuntimeError):
    """The snapshot could not be made; nothing was left in the backup folder."""


@dataclass
class Snapshot:
    path: Path
    files: int
    size: int                                   # bytes of the zip
    skipped: List[str] = field(default_factory=list)   # unreadable files, left out


# ---------------------------------------------------------------------------
# Where snapshots go
# ---------------------------------------------------------------------------

def computer_name() -> str:
    """This computer's name, safe as a folder name on every platform."""
    name = (platform.node() or "").split(".")[0]
    name = re.sub(r'[<>:"/\\|?*\s]+', "_", name).strip("._")
    return name or "computer"


def default_root(active_base: str) -> Path:
    """<work folder>/_PIPELINE/_Backup/FastRack: in the shared pipeline folder
    next to Active, which the work folder's sync carries off this computer."""
    return Path(active_base).parent / "_PIPELINE" / "_Backup" / "FastRack"


def resolve_root(folder: str, active_base: str) -> Tuple[Optional[Path], str]:
    """The backup folder for these settings, or None and why there is none.

    A folder that was chosen is created when needed. The default one is only
    used when the _PIPELINE folder it lives in exists: a computer without the
    pipeline layout gets no folders made up for it.
    """
    if folder:
        return Path(folder), ""
    root = default_root(active_base)
    pipeline = root.parent.parent
    if not pipeline.is_dir():
        return None, (f"No {pipeline} on this computer, so the profile is not "
                      f"backed up. Choose a backup folder in Settings > General.")
    return root, ""


def machine_folder(root: Path) -> Path:
    """This computer's own subfolder of a backup folder."""
    return Path(root) / computer_name()


# ---------------------------------------------------------------------------
# Existing snapshots
# ---------------------------------------------------------------------------

def snapshots(folder: Path) -> List[Path]:
    """This computer's snapshots in `folder`, oldest first."""
    try:
        found = [p for p in Path(folder).iterdir()
                 if _SNAPSHOT_NAME.match(p.name) and p.is_file()]
    except (FileNotFoundError, NotADirectoryError):
        return []
    return sorted(found, key=lambda p: p.name)


def created_at(path: Path) -> datetime:
    stamp = _SNAPSHOT_NAME.match(Path(path).name).group(1)
    return datetime.strptime(stamp, STAMP).replace(tzinfo=timezone.utc)


def latest(folder: Path) -> Optional[datetime]:
    found = snapshots(folder)
    return created_at(found[-1]) if found else None


def is_due(folder: Path, now: Optional[datetime] = None, interval: timedelta = INTERVAL) -> bool:
    """True when the newest snapshot is older than `interval`, or there is none.
    A snapshot dated in the future (the clock was changed) does not count."""
    now = now or datetime.now(timezone.utc)
    last = latest(folder)
    return last is None or not (now - interval < last <= now)


def prune(folder: Path, keep: int) -> List[Path]:
    """Delete all but the newest `keep` snapshots (at least one stays), and
    temporary files a crashed backup left more than a day ago."""
    keep = max(1, int(keep))
    removed = []
    for path in snapshots(folder)[:-keep]:
        try:
            path.unlink()
            removed.append(path)
        except OSError as exc:
            logger.warning(f"Could not remove old profile backup {path}: {exc}")
    cutoff = datetime.now().timestamp() - 86400
    try:
        leftovers = [p for p in Path(folder).iterdir()
                     if p.name.endswith(SUFFIX + PARTIAL) and p.name.startswith(PREFIX)]
    except OSError:
        leftovers = []
    for path in leftovers:
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                removed.append(path)
        except OSError:
            pass
    return removed


# ---------------------------------------------------------------------------
# Making a snapshot
# ---------------------------------------------------------------------------

def _is_inside(path: Path, parent: Path) -> bool:
    path, parent = Path(os.path.abspath(path)), Path(os.path.abspath(parent))
    return path == parent or parent in path.parents


def _profile_files(profile: Path) -> List[Path]:
    """Every file to back up, in a stable order: all but the logs, and no
    SQLite sidecars (the backup API copies what the -wal file holds)."""
    files = []
    for dirpath, dirnames, filenames in os.walk(profile):
        here = Path(dirpath)
        if here == profile:
            dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS]
        dirnames.sort()
        names = set(filenames)
        for name in sorted(filenames):
            if any(name.endswith(s) and name[:-len(s)] in names for s in SQLITE_SIDECARS):
                continue
            files.append(here / name)
    return files


def _is_sqlite(path: Path) -> bool:
    try:
        with open(path, "rb") as stream:
            return stream.read(len(SQLITE_HEADER)) == SQLITE_HEADER
    except OSError:
        return False


def _copy_database(source: Path, target: Path) -> None:
    """A consistent copy of a live SQLite database, checked for integrity."""
    uri = source.resolve().as_uri()
    try:
        src = sqlite3.connect(uri + "?mode=rw", uri=True, timeout=30)   # never creates a file
    except sqlite3.OperationalError:
        src = sqlite3.connect(uri + "?mode=ro", uri=True, timeout=30)
    with closing(src), closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
    with closing(sqlite3.connect(target)) as dst:
        result = dst.execute("PRAGMA integrity_check").fetchall()
    if result != [("ok",)]:
        raise BackupError(f"{source.name} failed its integrity check: {result[:3]}")


def _manifest(profile: Path, now: datetime, entries: List[dict], skipped: List[dict]) -> dict:
    try:
        from ui_pipeline_categories import APP_VERSION
    except Exception:          # noqa: BLE001 - the version is only informative
        APP_VERSION = ""
    return {
        "format": FORMAT_VERSION,
        "created": now.isoformat(timespec="seconds"),
        "computer": computer_name(),
        "fastrack_version": APP_VERSION,
        "profile": str(profile),
        "files": entries,
        "skipped": skipped,
    }


def _verify(archive_path: Path, entries: List[dict]) -> None:
    """Read the zip back: every member intact and equal to what was recorded."""
    with zipfile.ZipFile(archive_path) as archive:
        bad = archive.testzip()
        if bad is not None:
            raise BackupError(f"{bad} is damaged in the new backup")
        for entry in entries:
            digest = hashlib.sha256(archive.read(entry["path"])).hexdigest()
            if digest != entry["sha256"]:
                raise BackupError(f"{entry['path']} differs in the new backup")


def create(profile: Path, folder: Path, now: Optional[datetime] = None) -> Snapshot:
    """Snapshot `profile` into `folder` (this computer's folder). Raises
    BackupError, leaving nothing behind, when it cannot be made whole."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    profile, folder = Path(profile), Path(folder)
    if not profile.is_dir():
        raise BackupError(f"There is no profile folder at {profile}")
    if _is_inside(folder, profile):
        raise BackupError("The backup folder is inside the profile it backs up")
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / f"{PREFIX}{now.strftime(STAMP)}{SUFFIX}"
    if final.exists():
        raise BackupError(f"{final} already exists")
    partial = final.with_name(final.name + PARTIAL)

    entries, skipped = [], []
    try:
        with tempfile.TemporaryDirectory(prefix="fastrack-profile-") as scratch, \
                zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in _profile_files(profile):
                name = path.relative_to(profile).as_posix()
                database = _is_sqlite(path)
                try:
                    if database:
                        source = Path(scratch) / f"{len(entries)}.sqlite"
                        _copy_database(path, source)
                    else:
                        source = path
                    # Read once: the bytes hashed are the bytes stored, even if
                    # FastRack rewrites the file meanwhile.
                    info = zipfile.ZipInfo.from_file(source, name, strict_timestamps=False)
                    info.compress_type = zipfile.ZIP_DEFLATED
                    data = source.read_bytes()
                except (OSError, sqlite3.Error) as exc:
                    if database:
                        raise BackupError(f"Could not copy the database {name}: {exc}") from exc
                    logger.warning(f"Profile backup left out {name}: {exc}")
                    skipped.append({"path": name, "error": str(exc)})
                    continue
                archive.writestr(info, data)
                entries.append({"path": name, "bytes": len(data), "database": database,
                                "sha256": hashlib.sha256(data).hexdigest()})
            archive.writestr(MANIFEST, json.dumps(
                _manifest(profile, now, entries, skipped), indent=1, ensure_ascii=False))
        _verify(partial, entries)
        os.replace(partial, final)
    except BaseException:
        try:
            partial.unlink()
        except OSError:
            pass
        raise
    snapshot = Snapshot(final, len(entries), final.stat().st_size,
                        [s["path"] for s in skipped])
    logger.info(f"Profile backed up to {final} ({snapshot.files} files, {snapshot.size} bytes)")
    return snapshot


# ---------------------------------------------------------------------------
# What the hub and the Settings dialog call
# ---------------------------------------------------------------------------

def back_up(root: Path, keep: int, profile: Optional[Path] = None,
            now: Optional[datetime] = None) -> Snapshot:
    """Make a snapshot now in this computer's folder of `root`, then prune."""
    folder = machine_folder(root)
    snapshot = create(Path(profile) if profile else get_appdata_path(), folder, now)
    prune(folder, keep)
    return snapshot


def run_if_due(settings=None, profile: Optional[Path] = None,
               now: Optional[datetime] = None) -> Optional[Snapshot]:
    """Back up when it is on, has a folder and the last snapshot is a day old.
    Returns the new snapshot, or None when nothing was due."""
    if settings is None:
        from rack_settings import get_rack_settings
        settings = get_rack_settings()
    if not settings.get_profile_backup_enabled():
        return None
    root, why_not = resolve_root(settings.get_profile_backup_folder(), settings.get_active_base())
    if root is None:
        logger.info(why_not)
        return None
    if not is_due(machine_folder(root), now):
        return None
    return back_up(root, settings.get_profile_backup_keep(), profile, now)


class AutoBackup:
    """Checks a minute after FastRack starts, then every hour, on a worker
    thread, so a hub left open for days still backs up daily. Reports a new
    snapshot once, and the same failure only once until it changes."""

    FIRST_CHECK_MS = 60_000
    CHECK_EVERY_MS = 3_600_000

    def __init__(self, root, report: Callable[[str, str], None],
                 run: Callable[[], Optional[Snapshot]] = run_if_due):
        self.root = root
        self.report = report
        self._run = run
        self._busy = threading.Lock()
        self._last_error = None

    def start(self) -> None:
        self.root.after(self.FIRST_CHECK_MS, self._tick)

    def _tick(self) -> None:
        if self._busy.acquire(blocking=False):
            threading.Thread(target=self._work, daemon=True, name="profile-backup").start()
        self.root.after(self.CHECK_EVERY_MS, self._tick)

    def _work(self) -> None:
        try:
            snapshot = self._run()
        except Exception as exc:     # noqa: BLE001 - reported in the status log
            message = f"Profile backup failed: {exc}"
            logger.exception(message)
            if message != self._last_error:
                self._last_error = message
                self.report(message, "error")
        else:
            self._last_error = None
            if snapshot is not None:
                size = snapshot.size / (1024 * 1024)
                note = f", left out {len(snapshot.skipped)} unreadable" if snapshot.skipped else ""
                self.report(f"Profile backed up: {snapshot.path.name} "
                            f"({snapshot.files} files, {size:.1f} MB{note})",
                            "warning" if snapshot.skipped else "success")
        finally:
            self._busy.release()
