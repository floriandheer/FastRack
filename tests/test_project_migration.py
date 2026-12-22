"""Exercise offline migration and the opt-in backend using only temporary files."""
import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "modules"), str(ROOT / "tools/migrations")]
import migrate_projects as migration
import shared_project_db
from shared_project_db import ProjectDatabase
from project_sqlite import WriteConflict


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setattr(shared_project_db, "get_appdata_path", lambda: tmp_path)
    settings = SimpleNamespace(get_work_drive=lambda: "I:", get_active_base=lambda: "D:/Active")
    monkeypatch.setattr(shared_project_db, "get_rack_settings", lambda: settings)
    legacy = ProjectDatabase()
    for prefix in ("Active", "Archive"):
        legacy.register_project(dict(
            path=f"D:/{prefix}/Web/Same", base_directory=f"D:/{prefix}/Web",
            project_name="Same", project_type="Web", client_name="Café",
            notes="First line\nSecond line", status="active" if prefix == "Active" else "archived",
            metadata={"workflow_done": ["one"], "custom": [None, 42, False]}))
    legacy.data["extra"] = "preserve"
    legacy.data["projects"][0]["extension"] = {"x": True}
    legacy.data["archive_history"].append({"project_id": "former", "action": "archived"})
    legacy.save()
    return legacy.db_path


def stage(source):
    report = migration.migrate(source, source.parent)
    return Path(report["directory"]) / "project_database.sqlite"


def test_full_roundtrip_and_isolation(source):
    raw = source.read_bytes()
    assert migration.migrate(source)["all_fields_match"]
    assert list(source.parent.iterdir()) == [source]
    path = stage(source)
    assert path != stage(source)
    report = json.loads((path.parent / "report.json").read_text())
    assert report["repeated_folder_names"] == 1
    assert report["source_sha256"] == hashlib.sha256(raw).hexdigest()
    assert (path.parent / "project_database.json.bak").read_bytes() == raw
    assert ProjectDatabase().db_path == source
    assert ProjectDatabase(path).data == json.loads(raw)
    out = path.parent / "legacy.json"
    migration.export(path, out)
    assert json.loads(out.read_bytes()) == json.loads(raw)
    with pytest.raises(FileExistsError):
        migration.export(path, source)
    assert source.read_bytes() == raw


def test_batch_and_archive(source):
    path = stage(source)
    db = ProjectDatabase(path)
    first, second = db.get_all_projects("all")
    uid = first["id"]
    original_path = second["path"]
    db.rename_project(uid, "Merged", new_path=original_path, date_created="2026-01-02",
                      auto_save=False)
    db.update_project_metadata(uid, {"linked_order_id": second["id"]}, auto_save=False)
    assert ProjectDatabase(path).data == json.loads(source.read_bytes())
    db.archive_project(second["id"], "D:/Holding/Merged")
    db.unarchive_project(second["id"], "D:/Restored/Order")
    fresh = ProjectDatabase(path)
    record = fresh.get_project_by_id(uid)
    assert record["date_created"] == "2026-01-02"
    assert record["metadata"]["linked_order_id"] == second["id"]
    assert record["path"] == original_path
    assert len(fresh.get_archive_history(second["id"])) == 2
    assert fresh.search_projects("Merged") == [record]


def test_two_writers_and_rollback_export(source):
    path = stage(source)
    a, b = ProjectDatabase(path), ProjectDatabase(path)
    uid = a.get_all_projects()[0]["id"]
    a.update_project_metadata(uid, {"woo_order_id": 45})
    b.update_project_metadata(uid, {"workflow_done": ["two"]})
    a.update_project_notes(uid, "winner")
    b.update_project_metadata(uid, {"pending": 123}, auto_save=False)
    with pytest.raises(WriteConflict):
        b.update_project_notes(uid, "loser")
    b.reload()
    record = b.get_project_by_id(uid)
    assert record["notes"] == "winner"
    assert record["metadata"]["woo_order_id"] == 45
    assert record["metadata"]["workflow_done"] == ["two"]
    assert "pending" not in record["metadata"]
    out = path.parent / "export.json"
    migration.export(path, out)
    assert ProjectDatabase(out).data == b.data


def test_concurrent_registrations_and_metadata_conflict(source):
    path = stage(source)
    a, b = ProjectDatabase(path), ProjectDatabase(path)
    for db, suffix in ((a, "one"), (b, "two")):
        db.register_project({"client_name": "Café", "path": f"D:/Active/{suffix}"})
    a.reload()
    assert len(a.get_all_projects("all")) == a.get_all_clients()[0]["project_count"] == 4
    selected = a.get_all_projects()[0]
    uid = selected["id"]
    a.update_project_metadata(uid, {"custom": [None, 42, 0]})
    assert selected["metadata"]["custom"][-1] is not False
    with pytest.raises(WriteConflict):
        b.update_project_metadata(uid, {"custom": ["conflict"]})
    fresh = ProjectDatabase(path).get_project_by_id(uid)
    assert type(fresh["metadata"]["custom"][-1]) is int


@pytest.mark.parametrize("failure", ["duplicate", "orphan", "interrupted", "changed"])
def test_failed_import_never_publishes(source, monkeypatch, failure):
    data = json.loads(source.read_bytes())
    if failure == "duplicate":
        data["projects"].append(data["projects"][0])
    elif failure == "orphan":
        data["projects"][1]["client_id"] = "missing"
    elif failure == "interrupted":
        def interrupt(db):
            raise InterruptedError()
        monkeypatch.setattr(migration.store, "verify", interrupt)
    else:
        snapshot = migration.store.snapshot
        def change(path):
            source.write_bytes(b"changed by another writer")
            return snapshot(path)
        monkeypatch.setattr(migration.store, "snapshot", change)
    raw = json.dumps(data).encode()
    source.write_bytes(raw)
    with pytest.raises((sqlite3.IntegrityError, InterruptedError, ValueError)):
        stage(source)
    assert not list(source.parent.rglob("*.sqlite"))
    assert next(source.parent.rglob("*.bak")).read_bytes() == raw
    if failure != "changed":
        assert source.read_bytes() == raw
        with sqlite3.connect(next(source.parent.rglob("*.tmp"))) as db:
            assert not db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()


def test_refuse_unknown_or_missing_store(tmp_path):
    with pytest.raises(ValueError):
        migration.parse(b'{"version":"1.0.0","clients":[],"clients":[]}')
    with pytest.raises(sqlite3.Error):
        ProjectDatabase(tmp_path / "missing.sqlite")
    assert not list(tmp_path.iterdir())


def test_activation_is_explicit_and_fails_closed(source):
    raw = source.read_bytes()
    old = ProjectDatabase()
    digest = hashlib.sha256(raw).hexdigest()
    with pytest.raises(ValueError):
        migration.activate(source.parent, "different")
    assert ProjectDatabase().db_path == source
    result = migration.activate(source.parent, digest)
    active = ProjectDatabase()
    assert active.db_path == Path(result["active_database"])
    assert active.data == old.data
    with pytest.raises(RuntimeError):
        old.save()
    active.update_project_notes(active.get_all_projects()[0]["id"], "new notes")
    assert ProjectDatabase().get_all_projects()[0]["notes"] == "new notes"
    assert ProjectDatabase(Path(result["directory"]) / "project_database.sqlite").data == old.data
    with pytest.raises(FileExistsError):
        migration.activate(source.parent, digest)
    active.db_path.rename(active.db_path.with_suffix(".offline"))
    with pytest.raises(sqlite3.Error):
        ProjectDatabase()
    assert source.read_bytes() == raw
