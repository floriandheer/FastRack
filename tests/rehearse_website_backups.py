"""Read the source DB and names only. Every write and Tk action uses temporary data."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))
import project_sqlite
import project_identity


def exercise(source, home):
    data = project_sqlite.snapshot(source / "projects-sqlite/project_database.sqlite")
    config = json.loads((source / "rack_config.json").read_bytes())
    original = Path(config["drives"]["active_base"]) / "Web/_Backups"
    os.environ.update(USERPROFILE=str(home), HOME=str(home), LOCALAPPDATA=str(home), APPDATA=str(home))
    import shared_appdata
    profile = home / "profile"
    profile.mkdir()
    shared_appdata.get_appdata_path = lambda: profile
    active = home / "Active"
    root = active / "Web/_Backups"
    (profile / "rack_config.json").write_text(json.dumps(dict(drives=dict(
        active_base=str(active), work=str(active), archive_base=str(home / "Archive")))))
    (profile / "web_devbackup_config.json").write_text(json.dumps(
        dict(laragon_path=str(home / "Laragon"), backup_root=str(root), backup_max_per_site=100)))
    (profile / "web_publish_config.json").write_text(json.dumps(dict(backup_max_per_project=100)))
    count = 0
    for f in original.rglob("*.zip"):
        target = root / f.relative_to(original)
        assert home in target.resolve().parents
        target.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(target, "x") as z:
            z.writestr("index.html", "test page")
        count += 1
    sites = [p for p in data["projects"] if p["project_type"] == "Web" and p["status"] == "active"]
    for row in sites:
        rel = Path(row["path"]).relative_to(config["drives"]["active_base"])
        folder = active / rel
        assert home in folder.resolve().parents
        for sub in ("02_Development", "03_Publish"):
            (folder / sub).mkdir(parents=True)
            (folder / sub / "index.html").write_text("safe sample")
        row.update(path=str(folder), base_directory=str(folder.parent))
        project_identity.ensure(folder, row["id"])
    import web_backups
    import backup_manager as store
    import PipelineScript_Web_Backups as ui
    import PipelineScript_Web_DevBackup as wp
    import PipelineScript_Web_PublishStatic as pub
    import fastrack_project_explorer as explorer
    assert Path(wp.DevBackupConfig().get_backup_root()) == root
    report = web_backups.connect_existing(sites, profile, root)
    web_backups.connect_existing(sites, profile, root, report["sha256"])
    def error(*args, **kwargs):
        raise AssertionError(str(args))
    ui.messagebox.showerror = error
    windows = []
    main = ui.tk.Tk()
    main.withdraw()
    main.report_callback_exception = lambda typ, val, tb: windows.append(val)
    for row in sites:
        folder = Path(row["path"])
        location = root / folder.relative_to(active / "Web")
        assert web_backups.collection(row) == location
        assert Path(pub.WebPublishConfig().get_site_backup_dir(folder.name)) == location
        assert Path(wp.DevBackupConfig().get_site_backup_dir(folder.name)) == location
        tracker = object.__new__(explorer.ProjectTrackerApp)
        actions = tracker._project_actions(row)
        assert any(key == "website_backups" for _, key, _, _ in actions)
        window = ui.tk.Toplevel(main)
        window.withdraw()
        print(folder.name, flush=True)
        panel = ui.BackupWindow(window, row)
        def wait():
            until = time.monotonic() + 15
            while panel.busy and time.monotonic() < until:
                window.update()
                time.sleep(.01)
            assert not panel.busy and not windows, windows
        initial = len(panel.rows)
        for kind in ("dev", "pub"):
            panel.create(kind)
            wait()
        assert len(panel.rows) == initial + 2
        item = next(iter(panel.rows))
        panel.tree.selection_set(item)
        panel.verify()
        wait()
        assert panel.tree.set(item, "check") == "Verified"
        ui.filedialog.askdirectory = lambda **kwargs: str(home)
        panel.extract()
        wait()
        panel.close()
        renamed = folder.rename(folder.with_name(folder.name + "-renamed"))
        row["path"] = str(renamed)
        assert web_backups.collection(row) == location
        assert Path(wp.DevBackupConfig().get_site_backup_dir(renamed.name)) == location
        assert Path(pub.WebPublishConfig().get_site_backup_dir(renamed.name)) == location
        assert len(store.history(location, "dev")) + len(store.history(location, "pub")) == initial + 2
    main.destroy()
    print(f"Passed for {len(sites)} websites, {count} simulated ZIPs, creation, verification, extraction and rename")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    with tempfile.TemporaryDirectory() as temp:
        exercise(Path(sys.argv[1]), Path(temp))
