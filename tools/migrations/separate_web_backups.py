"""Offline one-time cleanup of misidentified Web backup collections.

Default is a read-only report. Applying requires the reviewed plan's digest.
"""
import argparse
from contextlib import closing
import copy
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "modules"))
import project_identity as identity
import project_sqlite as store
import web_archive


def inspect(profile, data):
    config = json.loads((profile / "rack_config.json").read_bytes())
    drives = config["drives"]
    web = config.get("categories", {}).get("Web", {})
    archive = Path(drives["archive_base"]) / web.get("archive_subpath", "Web")
    active = Path(drives["active_base"]) / web.get("work_subpath", "Web")
    rows = data["projects"]
    paths = {Path(p["path"]): p for p in rows}
    collections = []
    for row in rows:
        folder = Path(row["path"])
        if row["project_type"] != "Web" or row["status"] != "archived":
            continue
        if folder.parent not in (archive, archive / "_Personal"):
            continue
        files = web_archive.backup_files(folder)
        if files is None:
            continue
        peer = paths.get(active / folder.relative_to(archive))
        if not files and not peer:
            continue  # no positive evidence that an empty folder is a backup
        pid = row["id"]
        if (folder.resolve(strict=True) != folder or identity.read(folder) != pid
                or not identity.hidden(folder / identity.NAME)
                or row.get("notes") or row.get("archived_from") or row.get("archived_date")
                or any(v for k, v in row["metadata"].items() if k != "is_personal")
                or store.encode(data).count(pid) != 1):
            raise ValueError(f"Review linked or modified record: {folder}")
        if peer and (peer["status"] != "active" or peer["project_type"] != "Web"
                     or peer["client_id"] != row["client_id"]
                     or identity.read(Path(peer["path"])) != peer["id"]):
            raise ValueError(f"Active project mismatch: {folder}")
        collections.append(dict(path=str(folder), former_id=pid,
                                project_id=peer["id"] if peer else None,
                                files=[(f.name, f.stat().st_size, f.stat().st_mtime_ns) for f in files]))
    return collections


def plan(profile, data):
    collections = inspect(profile, data)
    digest = hashlib.sha256(store.encode([data, collections]).encode()).hexdigest()
    return dict(sha256=digest, collections=collections)


def cleanup(profile, expected=None):
    path = profile / "projects-sqlite/project_database.sqlite"
    if not identity.activation(path).is_file():
        raise ValueError("Requires an identity-enabled database")
    before = store.snapshot(path)
    report = plan(profile, before)
    if expected is None:
        return report
    if report["sha256"] != expected:
        raise ValueError("The reviewed plan changed")
    items = report["collections"]
    if not items:
        return report
    removed = {item["former_id"] for item in items}
    after = copy.deepcopy(before)
    after["projects"] = [p for p in before["projects"] if p["id"] not in removed]
    affected = {p["client_id"] for p in before["projects"] if p["id"] in removed}
    for client in after["clients"]:
        if client["id"] in affected:
            client["project_count"] = sum(p["client_id"] == client["id"] for p in after["projects"])

    backups = profile / "project_backups"
    backups.mkdir(exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="web-collections-", dir=backups))
    snapshot = run / path.name
    with closing(store.connect(path, readonly=True)) as src, closing(sqlite3.connect(snapshot)) as dst:
        src.backup(dst)
    if store.snapshot(snapshot) != before:
        raise ValueError("Snapshot changed")
    (run / "collections.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    markers = {}
    for item in items:
        marker = Path(item["path"]) / identity.NAME
        backup = run / (item["former_id"] + ".json")
        backup.write_bytes(marker.read_bytes())
        if backup.read_bytes() != marker.read_bytes():
            raise ValueError("Identity backup failed")
        markers[marker] = backup

    detached = []
    try:
        with closing(store.connect(path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if plan(profile, store.read(db)) != report:
                raise ValueError("Profile changed during cleanup")
            for pid in removed:
                db.execute("DELETE FROM projects WHERE id=?", (pid,))
            for client in after["clients"]:
                if client["id"] in affected:
                    db.execute("UPDATE clients SET payload=? WHERE id=?", (store.encode(client), client["id"]))
            store.verify(db)
            if store.read(db) != after:
                raise ValueError("Unexpected database changes")
            for marker, backup in markers.items():
                if marker.read_bytes() != backup.read_bytes():
                    raise ValueError("Identity changed")
                marker.unlink()
                detached.append(marker)
    except Exception:
        for marker in detached:
            identity.ensure(marker.parent, markers[marker].stem)
        raise
    if store.snapshot(path) != after:
        raise ValueError(f"Check database against recovery copy at {run}")
    return dict(recovery=str(run), reclassified=len(items), remaining=len(after["projects"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("--apply", metavar="REVIEWED_SHA256")
    args = parser.parse_args()
    print(json.dumps(cleanup(args.profile, args.apply), indent=2))
