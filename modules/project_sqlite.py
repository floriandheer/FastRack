"""Opt-in SQLite store for the legacy project API. No filesystem discovery.

Each row retains its full JSON payload (including keys added by extensions).
Generated columns expose relationships without a second writable copy.
"""
import json
import sqlite3
from contextlib import closing
from pathlib import Path


class WriteConflict(RuntimeError):
    """The caller must reload and reconcile a concurrent edit."""


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def connect(path, *, readonly=False):
    mode = "ro" if readonly else "rw"
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=" + mode,
                         uri=True, timeout=10)
    db.execute("PRAGMA foreign_keys=ON")
    return db


_SCHEMA = """
CREATE TABLE manifest (
    version INTEGER PRIMARY KEY CHECK(version=1),
    header TEXT NOT NULL CHECK(json_valid(header))
);
CREATE TABLE clients (
    seq INTEGER PRIMARY KEY,
    payload TEXT NOT NULL CHECK(json_valid(payload)),
    id TEXT GENERATED ALWAYS AS (json_extract(payload,'$.id')) STORED UNIQUE NOT NULL
);
CREATE TABLE projects (
    seq INTEGER PRIMARY KEY,
    payload TEXT NOT NULL CHECK(json_valid(payload)),
    id TEXT GENERATED ALWAYS AS (json_extract(payload,'$.id')) STORED UNIQUE NOT NULL,
    client_id TEXT GENERATED ALWAYS AS (json_extract(payload,'$.client_id')) STORED
        NOT NULL REFERENCES clients(id),
    path TEXT GENERATED ALWAYS AS (json_extract(payload,'$.path')) STORED NOT NULL,
    status TEXT GENERATED ALWAYS AS (json_extract(payload,'$.status')) STORED NOT NULL
);
CREATE INDEX projects_client ON projects(client_id);
CREATE INDEX projects_path ON projects(path);
CREATE TABLE archive_history (
    seq INTEGER PRIMARY KEY,
    payload TEXT NOT NULL CHECK(json_valid(payload))
);
"""
_TABLES = ("clients", "projects", "archive_history")


def read(db):
    header = db.execute("SELECT header FROM manifest WHERE version=1").fetchone()
    if not header:
        raise ValueError("Missing or unsupported FastRack database version")
    data = json.loads(header[0])
    for table in _TABLES:
        data[table] = [json.loads(row[0]) for row in db.execute(
            f"SELECT payload FROM {table} ORDER BY seq")]
    return data


def _check_paths(db):
    # Merging an order can transfer its path to another project within a batch.
    if db.execute("SELECT 1 FROM projects GROUP BY path HAVING count(*) > 1 LIMIT 1").fetchone():
        raise ValueError("Duplicate project path")


def verify(db):
    _check_paths(db)
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite integrity check failed")
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("SQLite foreign key check failed")


def initialize(db, data):
    """Import once, verifying every field before committing schema and records."""
    header = {k: v for k, v in data.items() if k not in _TABLES}
    with db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript("BEGIN IMMEDIATE;\n" + _SCHEMA)
        db.execute("INSERT INTO manifest VALUES (1,?)", (encode(header),))
        for table in _TABLES:
            db.executemany(f"INSERT INTO {table}(payload) VALUES (?)",
                           ((encode(row),) for row in data[table]))
        verify(db)
        if encode(read(db)) != encode(data):
            raise ValueError("SQLite round trip differs from source")


def snapshot(path):
    with closing(connect(path, readonly=True)) as db:
        db.execute("BEGIN")
        verify(db)
        return read(db)


_MISSING = object()


def _same(a, b):
    # Python equates True with 1 even inside nested dicts. JSON distinguishes them.
    return a is b or (a is not _MISSING and b is not _MISSING and encode(a) == encode(b))


def _merge(base, local, current, *, table, metadata=False):
    """Apply local changes only. Independent metadata keys can be merged."""
    result = current.copy()
    for key in base.keys() | local.keys():
        old, new, remote = (row.get(key, _MISSING) for row in (base, local, current))
        if _same(old, new):
            continue
        if not metadata and key == "metadata" and all(
                isinstance(value, dict) for value in (old, new, remote)):
            new = _merge(old, new, remote, table=table, metadata=True)
        elif _same(remote, old):
            pass
        elif not metadata and table == "clients" and key == "project_count":
            new = remote + (new - old)
        elif not metadata and key == "updated_at":
            new = max(remote, new)
        elif not _same(remote, new):
            raise WriteConflict(f"Concurrent edit to {table}.{key}. Reload before retrying.")
        if new is _MISSING:
            result.pop(key, None)
        else:
            result[key] = new
    return result


def commit(path, base, local):
    """Flush one legacy save batch under a writer lock. Never rewrite a stale snapshot."""
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = read(db)
        for table in ("clients", "projects"):
            before, after, latest = [
                {r["id"]: r for r in state[table]} for state in (base, local, current)]
            for uid in before.keys() - after.keys():
                if not _same(latest.get(uid), before[uid]):
                    raise WriteConflict("Changed record cannot be removed")
                db.execute(f"DELETE FROM {table} WHERE id=?", (uid,))
            for uid, row in after.items():
                if uid not in before:
                    if table == "clients" and any(
                            r["name"].lower() == row["name"].lower() for r in latest.values()):
                        raise WriteConflict("Client was added concurrently. Reload before retrying.")
                    db.execute(f"INSERT INTO {table}(payload) VALUES (?)", (encode(row),))
                elif not _same(before[uid], row):
                    if uid not in latest:
                        raise WriteConflict("Record no longer exists")
                    merged = _merge(before[uid], row, latest[uid], table=table)
                    db.execute(f"UPDATE {table} SET payload=? WHERE id=?", (encode(merged), uid))
        n = len(base["archive_history"])
        if local["archive_history"][:n] != base["archive_history"]:
            raise ValueError("Archive history is append-only")
        db.executemany("INSERT INTO archive_history(payload) VALUES (?)",
                       ((encode(r),) for r in local["archive_history"][n:]))
        _check_paths(db)
        return read(db)
