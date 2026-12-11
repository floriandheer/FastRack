"""Project sync: F5 and the automatic sync bring the database in step with the
project folders without wiping it. New folders are added, a folder that moved
(archived in Explorer, say) keeps its row with notes and links, and a project is
only removed when its folder is really gone from a folder that was scanned.
Everything lives in tmp_path; nothing touches the real config or database.
"""

import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))

import fastrack_project_explorer as fpe  # noqa: E402
import shared_project_db  # noqa: E402
from shared_project_db import ProjectDatabase  # noqa: E402


@pytest.fixture
def work(tmp_path, monkeypatch):
    active, archive = tmp_path / "_work" / "Active", tmp_path / "_work" / "Archive"
    for folder in ("Visual/2024-05-02_Acme_Poster",
                   "Visual/2024-06-01_Beta_Flyer",
                   "Photo/_Personal/2025-10-19_Zele_Walk"):
        (active / folder).mkdir(parents=True)
    (archive / "Visual").mkdir(parents=True)
    settings = SimpleNamespace(
        get_active_base=lambda: str(active), get_archive_base=lambda: str(archive),
        get_work_drive=lambda: str(active), convert_to_work_drive_path=lambda path: path,
    )
    monkeypatch.setattr(fpe, "get_rack_settings", lambda: settings)
    monkeypatch.setattr(shared_project_db, "get_rack_settings", lambda: settings)
    db = ProjectDatabase(db_path=str(tmp_path / "db.json"))
    fpe.ProjectImporter.scan_and_import(db)
    return SimpleNamespace(active=active, archive=archive, db=db)


def snapshot(db):
    return [{"id": p["id"], "path": p["path"], "base_directory": p["base_directory"]}
            for p in db.data["projects"]]


def sync(db):
    return fpe.ProjectImporter.apply_sync(db, fpe.ProjectImporter.plan_sync(db, snapshot(db)))


def by_name(db, name):
    return next(p for p in db.data["projects"] if p["project_name"] == name)


def test_nothing_changes_when_the_folders_are_unchanged(work):
    plan = fpe.ProjectImporter.plan_sync(work.db, snapshot(work.db))
    assert plan == {"add": [], "move": [], "remove": []}
    assert sync(work.db) == {"added": 0, "moved": 0, "removed": 0}


def test_a_new_folder_is_added(work):
    (work.active / "Visual" / "2025-01-01_Gamma_Logo").mkdir()
    assert sync(work.db)["added"] == 1
    assert by_name(work.db, "Logo")["status"] == "active"


def test_an_archived_folder_keeps_its_row_notes_and_links(work):
    row = by_name(work.db, "Poster")
    work.db.update_project_notes(row["id"], "keep me")
    work.db.update_project_metadata(row["id"], {"woo_order_id": 42})
    shutil.move(str(work.active / "Visual" / "2024-05-02_Acme_Poster"),
                str(work.archive / "Visual" / "2024-05-02_Acme_Poster"))

    assert sync(work.db) == {"added": 0, "moved": 1, "removed": 0}
    moved = by_name(work.db, "Poster")
    assert moved["id"] == row["id"]
    assert moved["status"] == "archived" and moved["archived_date"]
    assert moved["path"] == str(work.archive / "Visual" / "2024-05-02_Acme_Poster")
    assert moved["notes"] == "keep me" and moved["metadata"]["woo_order_id"] == 42


def test_a_deleted_folder_is_removed(work):
    shutil.rmtree(work.active / "Visual" / "2024-06-01_Beta_Flyer")
    assert sync(work.db)["removed"] == 1
    assert all(p["project_name"] != "Flyer" for p in work.db.data["projects"])


def test_projects_under_a_missing_root_are_kept(work):
    # A scan root that can't be read (drive not mounted, NAS asleep) is not
    # "empty": its projects must survive.
    count = len(work.db.data["projects"])
    shutil.rmtree(work.active / "Photo")
    assert sync(work.db)["removed"] == 0
    assert len(work.db.data["projects"]) == count


def test_a_folder_the_scan_does_not_parse_is_kept_while_it_exists(work):
    odd = work.active / "Visual" / "NoDatePrefix"
    odd.mkdir()
    work.db.register_project({"client_name": "X", "project_name": "Odd", "project_type": "GD",
                              "path": str(odd), "base_directory": str(work.active / "Visual")})
    assert sync(work.db)["removed"] == 0


def test_the_sync_saves_and_survives_a_reload(work, tmp_path):
    (work.active / "Visual" / "2025-02-02_Delta_Sign").mkdir()
    sync(work.db)
    again = ProjectDatabase(db_path=str(tmp_path / "db.json"))
    assert any(p["project_name"] == "Sign" for p in again.data["projects"])
