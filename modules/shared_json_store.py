"""
JSON files that survive a crash: how FastRack reads and writes its settings
and stores.

write_json replaces a file atomically. The new content goes to a temporary
file in the same folder, is flushed to disk, and then takes the old file's
place in a single rename. A crash, a full disk or a reader at the wrong moment
(a tool starting, a sync client) sees the old file or the new one, never half
of one.

read_json never lets a damaged or unreadable file be lost:

- missing: the default, or FileNotFoundError without one
- damaged (not JSON, not UTF-8, or rejected by `valid`): the file is moved
  aside as <name>.corrupt-<time>, kept and never overwritten, and the default
  is returned (CorruptJSON without one). The next save starts a clean file.
- unreadable (locked, no permission): UnreadableJSON is raised, and
  write_json refuses to replace that file for the rest of this session. A
  store that falls back to its defaults can then not save them over the real
  file. protect() does the same for a file a caller could read but not use.

Stdlib only, so every module and standalone tool can use it.
"""

import copy
import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from shared_logging import get_logger

logger = get_logger(__name__)

_MISSING = object()
_protected = set()           # files write_json must not replace in this session

# Windows refuses to replace a file another process has open (a tool reading
# its settings as it starts). That lasts milliseconds: wait and retry.
_REPLACE_ATTEMPTS = 20
_REPLACE_WAIT = 0.05


class CorruptJSON(ValueError):
    """The file was damaged. It has been moved aside to `kept`."""

    def __init__(self, path: Path, kept: Path, reason: str):
        where = "it was left in place" if kept == path else f"it was kept as {kept.name}"
        super().__init__(f"{path} is damaged ({reason}); {where}")
        self.path, self.kept = path, kept


class UnreadableJSON(OSError):
    """The file exists but could not be read (or used). It will not be replaced."""


@contextmanager
def locked(path, wait: float = 10.0):
    """One program at a time reads `path`, changes it and writes it back. Not to be nested for one file.

    For a file that several of FastRack's programs change: write_json alone keeps it whole, but the last to write
    would undo what another changed since it was read. Free again when a program ends, however it ends. After `wait`
    seconds it goes on without: a save is worth more than the order."""
    path = Path(path)
    file, end = None, time.monotonic() + wait
    try:
        (path.parent / "logs").mkdir(parents=True, exist_ok=True)
        file = open(path.parent / "logs" / f"{path.name}.lock", "ab")
        while not _lock(file):
            if time.monotonic() > end:
                logger.warning(f"{path.name} stayed in use for {wait:.0f} s; going on without waiting")
                break
            time.sleep(_REPLACE_WAIT)
    except OSError as exc:
        logger.warning(f"Could not lock {path.name}: {exc}")
    try:
        yield
    finally:
        if file is not None:
            file.close()            # frees it too


def _lock(file) -> bool:
    try:
        if sys.platform == "win32":
            import msvcrt
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _key(path: Path) -> str:
    return os.path.normcase(os.path.abspath(path))


def protect(path, reason: str = "") -> None:
    """Keep write_json from replacing `path` for the rest of this session."""
    _protected.add(_key(Path(path)))
    logger.error(f"{path} will not be overwritten in this session"
                 + (f": {reason}" if reason else ""))


def is_protected(path) -> bool:
    return _key(Path(path)) in _protected


def _default(default):
    return default() if callable(default) else copy.deepcopy(default)


def _set_aside(path: Path, reason: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    kept = path.with_name(f"{path.name}.corrupt-{stamp}")
    counter = 1
    while kept.exists():
        counter += 1
        kept = path.with_name(f"{path.name}.corrupt-{stamp}-{counter}")
    try:
        os.rename(path, kept)
    except OSError as exc:
        protect(path, f"damaged ({reason}) and could not be moved aside: {exc}")
        raise UnreadableJSON(f"{path} is damaged ({reason}) and could not be moved aside: {exc}") from exc
    logger.error(f"{path} was damaged ({reason}); kept it as {kept} and starting afresh")
    return kept


def read_json(path, default: Any = _MISSING, valid: Optional[Callable[[Any], bool]] = None,
              set_aside: bool = True) -> Any:
    """Load JSON from `path`. `default` is a value or a zero-argument callable
    (dict, a factory); `valid` rejects well-formed JSON of the wrong shape.

    set_aside=False is for a file where starting afresh does harm (the list
    of orders already handled): a damaged file then stays where it is, is
    protected, and CorruptJSON is raised whatever the default."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        if default is _MISSING:
            raise
        return _default(default)
    except OSError as exc:
        protect(path, f"could not be read: {exc}")
        raise UnreadableJSON(f"{path} could not be read: {exc}") from exc

    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        reason = f"not valid JSON: {exc}"
    else:
        try:
            reason = None if valid is None or valid(data) else "unexpected content"
        except Exception:          # noqa: BLE001 - a check that breaks rejects it
            reason = "unexpected content"
    if reason is None:
        _protected.discard(_key(path))
        return data

    if not set_aside:
        protect(path, f"damaged ({reason})")
        raise CorruptJSON(path, path, reason)
    kept = _set_aside(path, reason)
    if default is _MISSING:
        raise CorruptJSON(path, kept, reason)
    return _default(default)


def write_json(path, data: Any, **dump_kwargs) -> None:
    """Replace `path` with `data` as JSON (UTF-8) in one step. `dump_kwargs`
    go to json.dump (indent, ensure_ascii, sort_keys, ...). Raises
    UnreadableJSON for a file read_json could not read in this session."""
    path = Path(path)
    if is_protected(path):
        if path.exists():
            raise UnreadableJSON(
                f"{path} could not be read when it was loaded, so it is not replaced. "
                f"Close FastRack, check the file, then start FastRack again.")
        _protected.discard(_key(path))        # gone: a fresh file loses nothing
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, **dump_kwargs)
            stream.flush()
            os.fsync(stream.fileno())
        for attempt in range(_REPLACE_ATTEMPTS):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if sys.platform != "win32" or attempt == _REPLACE_ATTEMPTS - 1:
                    raise
                time.sleep(_REPLACE_WAIT)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
