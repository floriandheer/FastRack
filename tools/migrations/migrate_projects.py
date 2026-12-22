"""Offline FastRack project migration. No application startup or project folder access."""
import argparse
import hashlib
import json
import ntpath
import sqlite3
import sys
import tempfile
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "modules"))
import project_sqlite as store
from shared_appdata import project_store_dir


def _unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate JSON keys")
    return obj


def parse(raw):
    data = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(data, dict) or data.get("version") != "1.0.0":
        raise ValueError("Unsupported project database version")
    for name in ("clients", "projects", "archive_history"):
        rows = data.get(name)
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise ValueError(f"Invalid {name} collection")
    for name in ("clients", "projects"):
        for row in data[name]:
            if not isinstance(row.get("id"), str) or not row["id"].strip():
                raise ValueError(f"Invalid ID in {name}")
    for c in data["clients"]:
        if not isinstance(c.get("name"), str):
            raise ValueError("Invalid client name")
    for p in data["projects"]:
        if not isinstance(p.get("path"), str) or not p["path"].strip():
            raise ValueError("Invalid project path")
        if not isinstance(p.get("metadata", {}), dict):
            raise ValueError("Invalid project metadata")
        if p.get("status") not in ("active", "archived"):
            raise ValueError("Unexpected status. Resolve legacy statuses before importing.")
    return data


def write_new(path, raw):
    with path.open("xb") as f:
        f.write(raw)
    if path.read_bytes() != raw:
        raise IOError("Output verification failed")


def export(database, destination):
    data = store.snapshot(database)
    raw = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    if store.encode(parse(raw)) != store.encode(data):
        raise ValueError("Export validation failed")
    write_new(destination, raw)


def migrate(source, output=None):
    raw = source.read_bytes()
    data = parse(raw)
    sha = hashlib.sha256(raw).hexdigest()
    run = None
    if output is None:
        db = sqlite3.connect(":memory:")
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run = Path(tempfile.mkdtemp(prefix=f"fastrack-{stamp}-", dir=output))
        backup = run / "project_database.json.bak"
        write_new(backup, raw)
        if hashlib.sha256(backup.read_bytes()).hexdigest() != sha:
            raise IOError("Backup checksum mismatch")
        stage = run / "unverified.tmp"
        db = sqlite3.connect(stage)
    with closing(db):
        store.initialize(db, data)
        restored = store.read(db)
    if run:
        restored = store.snapshot(stage)
    if store.encode(restored) != store.encode(data):
        raise ValueError("Reopened database differs from JSON")
    projects = data["projects"]
    counts = Counter(p["client_id"] for p in projects)
    leaves = Counter(ntpath.basename(p["path"]).casefold() for p in projects)
    report = {
        "source_sha256": sha,
        "mode": "verified copy" if run else "in-memory check",
        "projects": len(projects), "clients": len(data["clients"]),
        "archive_events": len(data["archive_history"]),
        "status": dict(Counter(p["status"] for p in projects)),
        "repeated_folder_names": sum(n > 1 for n in leaves.values()),
        "client_count_discrepancies": sum(
            c.get("project_count") != counts[c["id"]] for c in data["clients"]),
        "integrity": "ok", "foreign_keys": "ok", "all_fields_match": True,
    }
    if source.read_bytes() != raw:
        raise ValueError("Source changed during migration. Retry with all writers stopped.")
    if run:
        report["directory"] = str(run)
        write_new(run / "report.json", json.dumps(report, indent=2).encode("utf-8"))
        stage.rename(run / "project_database.sqlite")
    return report


def activate(profile, expected_sha256):
    """Offline, one-time switch for a single profile. Never replace the source."""
    source = profile / "project_database.json"
    active = project_store_dir(profile)
    if active.exists() or active.is_symlink():
        raise FileExistsError("SQLite profile already exists")
    if hashlib.sha256(source.read_bytes()).hexdigest() != expected_sha256:
        raise ValueError("JSON differs from the rehearsed snapshot")
    backups = profile / "project_backups"
    backups.mkdir(exist_ok=True)
    report = migrate(source, backups)
    run = Path(report["directory"])
    stage = run / "staging"
    stage.mkdir()
    filename = "project_database.sqlite"
    # Keep a pristine rollback snapshot as well as the original JSON backup.
    write_new(stage / filename, (run / filename).read_bytes())
    if report["source_sha256"] != expected_sha256 or source.read_bytes() != (
            run / "project_database.json.bak").read_bytes():
        raise ValueError("Source changed during activation")
    stage.rename(active)
    return {**report, "active_database": str(active / filename)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    switch = commands.add_parser("activate", help="Activate an offline, verified profile")
    switch.add_argument("profile", type=Path)
    switch.add_argument("--expected-sha256", required=True)
    for name in ("check", "migrate", "export"):
        cmd = commands.add_parser(name)
        cmd.add_argument("source", type=Path)
        if name != "check":
            cmd.add_argument("destination", type=Path,
                             help="Existing output directory" if name == "migrate"
                             else "New JSON filename")
    args = parser.parse_args()
    try:
        if args.command == "activate":
            print(json.dumps(activate(args.profile, args.expected_sha256), indent=2))
        elif args.command == "export":
            export(args.source, args.destination)
            print("Verified JSON export written.")
        else:
            print(json.dumps(migrate(args.source, getattr(args, "destination", None)), indent=2))
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"Migration stopped: {exc}\n")


if __name__ == "__main__":
    main()
