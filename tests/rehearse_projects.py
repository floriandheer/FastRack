"""Rehearse the project store on a copy of a profile, with disposable folders in place of the real ones.

python -B tests/rehearse_projects.py [path-to-PipelineManager]
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "modules"))
sys.path.insert(0, str(ROOT / "tools/migrations"))


def rehearse(source=None, *, driver=__file__):
    import migrate_projects as migration
    with tempfile.TemporaryDirectory(prefix="fr-") as home:
        base = Path(home)
        profile = base / "profile"
        profile.mkdir()
        if source:
            original = source / "projects-sqlite/project_database.sqlite"
            if not original.exists():
                original = source / "project_database.json"
            raw = original.read_bytes()
            data = (migration.store.snapshot(original) if original.suffix == ".sqlite"
                    else migration.parse(raw))
            drives = json.loads((source / "rack_config.json").read_bytes())["drives"]
            for row in data["projects"]:
                key = "archive_base" if row["status"] == "archived" else "active_base"
                relative = Path(row["path"]).relative_to(drives[key])
                assert ".." not in relative.parts and relative.parts
                folder = base / key / relative
                assert base in folder.resolve().parents
                folder.mkdir(parents=True, exist_ok=True)
                row.update(path=str(folder), base_directory=str(folder.parent))
        else:
            data = dict(version="1.0.0", clients=[], projects=[], archive_history=[])
        for name in ("active_base", "archive_base", "active_base/_Sandbox"):
            (base / name).mkdir(exist_ok=True)
        config = dict(drives=dict(work=str(base/"active_base"), active_base=str(base/"active_base"),
                                  archive_base=str(base/"archive_base")),
                      software_sync=dict(mapped_software_path=str(base/"Software"),
                                         launchers_base_path=str(base/"Launchers")))
        (profile/"rack_config.json").write_text(json.dumps(config))
        (profile/"global_invoice").mkdir()
        (profile/"global_invoice/config.json").write_text(
            json.dumps(dict(companies=[dict(key="test", display_name="Test Studio")])))
        seed = profile / "project_database.json"
        payload = json.dumps(data).encode()
        seed.write_bytes(payload)
        migration.activate(profile, hashlib.sha256(payload).hexdigest())
        from activate_project_identities import rollout
        report = rollout(profile)
        assert rollout(profile, report["sha256"])["created"] == len(data["projects"])
        assert rollout(profile, report["sha256"])["created"] == 0
        env = dict(os.environ, USERPROFILE=home, HOME=home, APPDATA=home, LOCALAPPDATA=home,
                   FASTRACK_PIPELINE_LAYOUT=str(profile/"pipeline_layout.json"))
        for mode in ("create", "reopen"):
            subprocess.run([sys.executable, "-B", driver, "--child", mode, home],
                           env=env, check=True, timeout=100)
            assert seed.read_bytes() == payload
        if source:
            assert raw == original.read_bytes()
        print("Verified original rows:", len(data["projects"]), "clients:", len(data["clients"]))


def exercise(mode, home):
    """What the hub does with the projects, without its windows: read them, sync with the disk, and follow a folder that moves."""
    import shared_appdata
    profile = home / "profile"
    assert Path.home() == home and (profile / "projects-sqlite").is_dir()
    shared_appdata.get_appdata_path = lambda: profile
    import project_identity
    from project_importer import ProjectImporter
    from shared_project_db import ProjectDatabase
    db = ProjectDatabase()
    assert db.uses_identities and Path(db.db_path) == profile / "projects-sqlite/project_database.sqlite"
    seed = json.loads((profile/"project_database.json").read_bytes())["projects"]
    trial = home / "active_base/Photo/_Personal/2025-01-02_Trial_Shoot"
    rows = lambda: ProjectDatabase().get_all_projects("all")

    def sync(**expected):
        fresh = ProjectDatabase()
        done = ProjectImporter.apply_sync(fresh, ProjectImporter.plan_sync(fresh, ProjectImporter.snapshot(fresh)))
        assert {k: done[k] for k in ("added", "removed", "moved")} == {"added": 0, "removed": 0, "moved": 0, **expected}, done

    def verify():
        now = {p["id"]: p for p in rows()}
        assert all(now.get(p["id"]) == p for p in seed)
        assert len(now) == len(seed) + 1
        for p in now.values():
            assert home in Path(p["path"]).resolve().parents
            assert project_identity.read(Path(p["path"])) == p["id"]
        return next(p for p in now.values() if p["id"] not in {s["id"] for s in seed})

    if mode == "create":
        sync()
        trial.mkdir(parents=True)
        sync(added=1)
        saved = verify()
        archived = home / "archive_base/Photo/_Personal"
        archived.mkdir(parents=True, exist_ok=True)
        current = Path(saved["path"])
        for destination, status in ((trial.with_name("Manual rename"), "active"), (archived / "Moved and renamed", "archived"),
                                    (trial, "active")):
            current.rename(destination)
            sync(moved=1)
            updated = verify()
            assert (updated["id"], Path(updated["path"]), updated["status"]) == (saved["id"], destination, status)
            current = destination
        print("A manual rename, a move to the archive and back kept the project's identity", flush=True)
    assert Path(verify()["path"]) == trial
    sync()
    print(mode, "full project sync clean", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run the rehearsal with Python assertions enabled")
    if sys.argv[1:2] == ["--child"]:
        exercise(sys.argv[2], Path(sys.argv[3]))
    else:
        rehearse(Path(sys.argv[1]) if len(sys.argv)>1 else None)
