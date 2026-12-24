"""Exercise the actual Web backup workflows without FTP, MySQL or real projects."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "modules"), str(ROOT / "tools/migrations")]
import relocate_web_backups as move
import PipelineScript_Web_DevBackup as dev
import PipelineScript_Web_PublishStatic as publish
import project_commands
from rack_settings import RackSettings


@pytest.fixture
def web(tmp_path, monkeypatch):
    active = tmp_path / "Active/Web"
    archive = tmp_path / "Archive/Web"
    (tmp_path / "project_backups").mkdir()
    (tmp_path / "rack_config.json").write_text(json.dumps(dict(drives=dict(
        active_base=str(active.parent), archive_base=str(archive.parent)))))
    (tmp_path / "web_devbackup_config.json").write_text(json.dumps(dict(
        backup_root=str(archive), laragon_path=str(tmp_path / "laragon"))))
    for item in ("_Personal/hobi/03_Publish", "_Personal/hobi/02_Development", "client/03_Publish"):
        (active / item).mkdir(parents=True)
        (active / item / "index.html").write_text("test data")
    (archive / "_OLD").mkdir(parents=True)
    (archive / "_env").mkdir()
    (archive / "_Personal/hobi").mkdir(parents=True)
    for name in ("_env/env_laragon_2025-03-01_000000.zip",
                 "_Personal/hobi/pub_hobi_2025-03-01_000000.zip"):
        with zipfile.ZipFile(archive / name, "w") as z:
            z.writestr("original", "test")
    settings = SimpleNamespace(
        get_active_base=lambda: str(active.parent), get_archive_base=lambda: str(archive.parent),
        get_work_drive=lambda: str(active.parent), get_work_path=lambda cat: str(active),
        get_active_path=lambda cat: str(active), get_archive_path=lambda cat: str(archive),
        convert_to_work_drive_path=lambda p: p)
    settings.get_web_backup_root = lambda: RackSettings.get_web_backup_root(settings)
    for mod in (dev, publish, project_commands):
        monkeypatch.setattr(mod, "get_rack_settings", lambda: settings)
        monkeypatch.setattr(mod, "get_appdata_path", lambda: tmp_path)
    return tmp_path, active, archive


def test_move_and_backup_tools(web):
    profile, active, archive = web
    expected = active / "_Backups"
    old = {f.relative_to(archive): f.read_bytes() for f in archive.rglob("*.zip")}
    move.relocate(profile, move.relocate(profile)["sha256"])
    assert all((expected / p).read_bytes() == contents for p, contents in old.items())
    assert list(archive.iterdir()) == [archive / "_OLD"]
    conf = dev.DevBackupConfig()
    pub = publish.WebPublishConfig()
    personal = expected / "_Personal/hobi"
    assert Path(conf.get_site_backup_dir("hobi")) == Path(pub.get_site_backup_dir("hobi")) == personal
    assert Path(pub.get_site_backup_dir("client")) == expected / "client"
    assert "_Backups" not in pub.get_site_keys()
    assert project_commands.ArchiveManager._get_archive_dir("Web", True) == archive / "_Personal"
    assert not any("_Backups" in item["path"] for item in project_commands.ProjectImporter.collect_folders()[0])

    pub.config["backup_max_per_project"] = 1
    worker = publish.PublishWorkflow(pub, None, "hobi", None, {})
    worker._output = lambda text: None
    assert worker._archive() and worker._archive_dev_static()
    assert len(list(personal.glob("pub_*.zip"))) == 1
    assert not (personal / "pub_hobi_2025-03-01_000000.zip").exists()
    assert len(dev.BackupManager.list_site_backups(str(personal), "hobi")) == 1

    laragon = Path(conf.get_laragon_path())
    (laragon / "etc").mkdir(parents=True)
    sample = laragon / "etc/test.ini"
    sample.write_text("before")
    env = conf.get_env_backup_dir()
    assert dev.BackupManager.backup_environment(str(laragon), env)[0]
    backups = dev.BackupManager.list_env_backups(env)
    assert len(backups) == 2
    sample.write_text("changed")
    assert dev.RestoreManager.restore_environment(str(laragon), max(backups))[0]
    assert sample.read_text() == "before"

    site = SimpleNamespace(name="client", path=str(active / "client"))
    def dump(site, path, **kwargs):
        Path(path).write_text("sample")
        return True, "ok"
    sql = SimpleNamespace(dump_database=dump, restore_database=lambda site, path, **kw:
                          (Path(path).read_text() == "sample", "ok"))
    folder = conf.get_site_backup_dir(site.name)
    assert dev.BackupManager.backup_site(site, folder, sql, [])[0]
    page = active / "client/03_Publish/index.html"
    page.write_text("changed")
    backup = dev.BackupManager.list_site_backups(folder, site.name)[0]
    assert dev.RestoreManager.restore_site(site, backup, sql)[0]
    assert page.read_text() == "test data"


def test_relocation_refuses_changed_inventory_and_rollback(web, monkeypatch):
    profile, active, archive = web
    digest = move.relocate(profile)["sha256"]
    (archive / "_Personal/new").mkdir()
    with pytest.raises(ValueError):
        move.relocate(profile, digest)
    original = Path.rename
    def locked(path, target):
        if path == archive / "_env":
            raise PermissionError("locked")
        return original(path, target)
    monkeypatch.setattr(Path, "rename", locked)
    with pytest.raises(PermissionError):
        move.relocate(profile, move.relocate(profile)["sha256"])
    assert len(list(archive.rglob("*.zip"))) == 2 and not (active / "_Backups").exists()


def test_missing_wordpress_never_replaces_database_backup(web):
    profile, active, archive = web
    from web_backups import create_development
    folder = active / "_Backups/_Personal/hobi"
    folder.mkdir(parents=True)
    old = folder / "dev_hobi_2025-01-01_000000.zip"
    old.write_bytes(b"keep")
    with pytest.raises(ValueError, match="WordPress"):
        create_development("hobi", active / "_Personal/hobi/02_Development",
                           folder, True, 1, lambda msg: None)
    assert old.read_bytes() == b"keep" and list(folder.iterdir()) == [old]
