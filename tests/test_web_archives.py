"""Offline Web archive separation and recovery tests."""
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "modules"), str(ROOT / "tools/migrations")]
import migrate_projects
import separate_web_backups as migration
import shared_project_db
import project_identity
import project_commands


@pytest.fixture
def profile(tmp_path, monkeypatch):
    active, archive = tmp_path / "Active", tmp_path / "Archive"
    settings = SimpleNamespace(
        get_active_base=lambda: str(active), get_archive_base=lambda: str(archive),
        get_work_drive=lambda: "I:", convert_to_work_drive_path=lambda path: path,
        get_work_path=lambda cat: str(active / cat), get_archive_path=lambda cat: str(archive / cat))
    monkeypatch.setattr(project_commands, "get_rack_settings", lambda: settings)
    monkeypatch.setattr(shared_project_db, "get_rack_settings", lambda: settings)
    monkeypatch.setattr(project_commands.messagebox, "showinfo", lambda *args: None)
    monkeypatch.setattr(project_commands.messagebox, "showerror", lambda *args: pytest.fail(str(args)))
    (tmp_path / "rack_config.json").write_text(json.dumps(
        dict(drives=dict(active_base=str(active), archive_base=str(archive)))))
    seed = tmp_path / "project_database.json"
    db = shared_project_db.ProjectDatabase(seed)
    for status, base, names in [("active", active, ["site", "empty"]),
                                ("archived", archive, ["site", "empty", "orphan", "legacy"])]:
        for name in names:
            folder = base / "Web/_Personal" / name
            folder.mkdir(parents=True)
            if status == "active" or name == "legacy":
                (folder / "02_Development").mkdir()
            elif name != "empty":
                with zipfile.ZipFile(folder / f"dev_{name.upper()}_2026-01-01_120000.zip", "w") as z:
                    z.writestr("source.txt", "original")
            pid = db.register_project(dict(project_name=name, client_name="Personal",
                path=str(folder), base_directory=str(folder.parent), status=status,
                project_type="Web", metadata={"is_personal": True}))
            project_identity.ensure(folder, pid)
    path = Path(migrate_projects.activate(tmp_path, hashlib.sha256(seed.read_bytes()).hexdigest())["active_database"])
    project_identity.activation(path).touch()
    return tmp_path, path, archive / "Web/_Personal"


def clean_scan(db):
    plan = project_commands.ProjectImporter.plan_sync(db, db.get_all_projects("all"))
    assert not any(plan.values()), plan


def test_separation_and_real_archive_roundtrip(profile):
    root, path, backups = profile
    original = migration.store.snapshot(path)
    zips = {p: p.read_bytes() for p in backups.rglob("*.zip")}
    report = migration.cleanup(root)
    assert len(report["collections"]) == 3
    assert sum(c["project_id"] is None for c in report["collections"]) == 1
    result = migration.cleanup(root, report["sha256"])
    assert migration.store.snapshot(Path(result["recovery"]) / path.name) == original
    assert not migration.cleanup(root)["collections"]
    db = shared_project_db.ProjectDatabase(path)
    assert len(db.get_all_projects("all")) == db.data["clients"][0]["project_count"] == 3
    assert db.get_project_by_path(str(backups / "legacy"))
    clean_scan(db)
    project = next(p for p in db.get_all_projects() if p["project_name"] == "site")
    pid, source = project["id"], project["path"]
    assert project_commands.ArchiveManager.archive_project(project, db)
    db.reload()
    archived = db.get_project_by_id(pid)
    assert Path(archived["path"]) == backups.parent / "_Projects/_Personal/site"
    clean_scan(db)
    assert project_commands.ArchiveManager.unarchive_project(archived, db)
    db.reload()
    assert db.get_project_by_id(pid)["path"] == source
    clean_scan(db)
    assert all(p.read_bytes() == raw for p, raw in zips.items())
    assert not (backups / "site" / project_identity.NAME).exists()


def test_stale_plan_and_mixed_content(profile):
    root, path, backups = profile
    before = migration.store.snapshot(path)
    report = migration.cleanup(root)
    (backups / "site/index.html").write_text("real project")
    with pytest.raises(ValueError):
        migration.cleanup(root, report["sha256"])
    assert len(migration.cleanup(root)["collections"]) == 2
    assert migration.store.snapshot(path) == before


def test_failed_cleanup_restores_markers(profile, monkeypatch):
    root, path, backups = profile
    before = migration.store.snapshot(path)
    original = Path.unlink
    def fail_second(marker, *a, **kw):
        if marker.parent == backups / "empty":
            raise PermissionError("locked")
        return original(marker, *a, **kw)
    monkeypatch.setattr(Path, "unlink", fail_second)
    digest = migration.cleanup(root)["sha256"]
    with pytest.raises(PermissionError):
        migration.cleanup(root, digest)
    assert migration.store.snapshot(path) == before
    assert migration.cleanup(root)["sha256"] == digest
