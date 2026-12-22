"""Copying a live SQLite database safely."""

import sqlite3
import time
from contextlib import closing
from pathlib import Path


LOCK_TIMEOUT = 30.0     # seconds to wait for another connection's lock
_LOCKED = (5, 6)         # SQLITE_BUSY, SQLITE_LOCKED (named in sqlite3 only from Python 3.11)


def check_integrity(conn: sqlite3.Connection, name: str) -> None:
    """Raise sqlite3.DatabaseError when the database is damaged."""
    result = conn.execute("PRAGMA integrity_check").fetchall()
    if result != [("ok",)]:
        raise sqlite3.DatabaseError(f"{name} failed its integrity check: {result[:3]}")


def copy_database(source: Path, target: Path) -> None:
    """A consistent copy of a live SQLite database, checked for integrity.

    Uses SQLite's backup API, so writes by other connections during the copy
    are either wholly in it or wholly absent, and what is still in the
    write-ahead log is included. An existing `target` database is replaced in
    one transaction, so it may be live too. Raises sqlite3.Error when the copy
    cannot be made or is damaged.
    """
    uri = Path(source).resolve().as_uri()
    try:
        src = sqlite3.connect(uri + "?mode=rw", uri=True, timeout=30)   # never creates a file
    except sqlite3.OperationalError:
        src = sqlite3.connect(uri + "?mode=ro", uri=True, timeout=30)
    deadline = time.monotonic() + LOCK_TIMEOUT

    def give_up(status, _remaining, _total):
        # backup() itself retries a locked database for ever.
        if status in _LOCKED and time.monotonic() > deadline:
            raise sqlite3.OperationalError("database is locked")

    with closing(src), closing(sqlite3.connect(target, timeout=1)) as dst:
        src.backup(dst, progress=give_up)
    with closing(sqlite3.connect(target)) as dst:
        check_integrity(dst, "The copy")
