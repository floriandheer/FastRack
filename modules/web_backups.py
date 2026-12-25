"""Website adapter for the shared backup store. No FTP or publishing side effects."""
from pathlib import Path
import hashlib
import json

import backup_manager as storage
import project_identity
from shared_appdata import get_appdata_path
from shared_wordpress import find_wp_config
from PipelineScript_Web_DevBackup import BackupManager, DevBackupConfig, MysqlManager, SiteDiscovery

EXCLUDE = {"node_modules", ".cache", "dist", ".temp", "__pycache__", ".git", ".claude"}


def connect_existing(projects, profile, root, expected=None):
    """Review existing associations before writing a separate, local catalog."""
    catalog = storage.Catalog(profile, root)
    links = {}
    seen = set()
    for row in projects:
        if row["project_type"] != "Web" or row["status"] != "active":
            continue
        source = project_identity.folder_path(row["path"])
        pid = row["id"]
        if project_identity.read(source) != pid:
            raise ValueError(f"Unverified project identity: {source}")
        relative = Path("_Personal" if source.parent.name == "_Personal" else "") / source.name
        if str(relative).casefold() in seen:
            raise ValueError("Ambiguous website names")
        seen.add(str(relative).casefold())
        links[pid] = relative.as_posix()
    payload = json.dumps([catalog.key, links], sort_keys=True).encode()
    digest = hashlib.sha256(payload).hexdigest()
    if expected is not None:
        if digest != expected:
            raise ValueError("Web project mapping changed")
        with catalog.transaction() as db:
            for pid, relative in links.items():
                catalog.bind(db, pid, Path(relative))
    return dict(sha256=digest, links=links)


def collection(project):
    source = project_identity.folder_path(project["path"])
    if project_identity.read(source) != project["id"]:
        raise ValueError("The website moved or its identity changed. Sync projects first.")
    config = DevBackupConfig()
    return storage.Catalog(get_appdata_path(), config.get_backup_root()).locate(
        source.name, source.parent.name == "_Personal", project["id"])


def create_development(name, source, folder, wordpress, keep, log):
    config = DevBackupConfig()
    wp_path = Path(config.get_www_path()) / name
    if (Path(folder).name.casefold() != name.casefold()
            and (wp_path.parent / Path(folder).name / "wp-config.php").exists()
            and not (wp_path / "wp-config.php").exists()):
        raise ValueError("Update the Laragon link to match the renamed website before backing up")
    if wordpress or (wp_path / "wp-config.php").is_file():
        sites = SiteDiscovery.discover(config.get_www_path())
        site = next((s for s in sites if s.name.casefold() == name.casefold()), None)
        if not site:
            raise ValueError(f"Cannot find a configured WordPress site for {name}. Check Laragon.")
        ok, message = BackupManager.backup_site(
            site, str(folder), MysqlManager(config.get_laragon_path()), config.get_exclude_dirs(),
            on_output=log, keep=keep)
        if not ok:
            raise ValueError(message)
        return message
    if not source or find_wp_config(str(Path(source).parent)):
        raise ValueError("Check the development folder and WordPress link before backing up")
    return str(storage.snapshot_tree(source, folder, "dev", keep, EXCLUDE, log))


def create(project, kind, log=lambda message: None):
    from PipelineScript_Web_PublishStatic import WebPublishConfig
    if project["project_type"] != "Web" or project["status"] != "active":
        raise ValueError("Only active websites can create new backups")
    base = project_identity.folder_path(project["path"])
    folder = collection(project)
    pub = WebPublishConfig()
    cfg = pub.get_site_config(base.name)
    if kind == "pub":
        export = cfg.get("export_dir")
        if not export or not Path(export).resolve().is_relative_to(base.resolve()):
            raise ValueError("Check the publish folder in the settings of Publish")
        return str(storage.snapshot_tree(export, folder, "pub", pub.get_max_backups(), log=log))
    if kind != "dev":
        raise ValueError("Unknown backup type")
    source = next((d for d in base.iterdir() if d.name.lower() == "02_development"), None)
    wp = cfg.get("is_wordpress", False) or bool(find_wp_config(str(base)))
    return create_development(base.name, source, folder, wp,
                              DevBackupConfig().get_max_per_site(), log)
