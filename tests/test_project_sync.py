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


@pytest.fixture(params=["json", "sqlite"])
def work(tmp_path, monkeypatch, request):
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
    path = tmp_path / "db.json"
    if request.param == "sqlite":
        from migrate_projects import migrate
        ProjectDatabase(path).save()
        path = Path(migrate(path, tmp_path)["directory"]) / "project_database.sqlite"
    db = ProjectDatabase(db_path=str(path))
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
    again = ProjectDatabase(db_path=work.db.db_path)
    assert any(p["project_name"] == "Sign" for p in again.data["projects"])


@pytest.fixture
def marked(work):
    import project_identity as identity
    if not work.db._sqlite:
        # Keep legacy coverage above and exercise identity mode on SQLite only.
        from migrate_projects import migrate
        path = Path(migrate(work.db.db_path, work.db.db_path.parent)["directory"])
        work.db = ProjectDatabase(path / "project_database.sqlite")
    for p in work.db.data["projects"]:
        identity.ensure(Path(p["path"]), p["id"])
    identity.activation(work.db.db_path).touch()
    work.folder = Path(by_name(work.db, "Poster")["path"])
    work.marker = work.folder / identity.NAME
    return work


def test_manual_move_outside_scan_and_return(marked):
    db = marked.db
    before = by_name(db, "Poster").copy()
    elsewhere = marked.folder.rename(marked.active.parent / "Elsewhere")
    assert sync(db)["review"] == 1
    assert by_name(db, "Poster") == before
    target = elsewhere.rename(marked.archive / "Visual" / "Completely different")
    assert sync(db) == {"added": 0, "moved": 1, "removed": 0}
    again = ProjectDatabase(db.db_path).get_project_by_id(before["id"])
    assert again["path"] == str(target) and again["status"] == "archived"


def test_duplicate_identity_never_guesses(marked):
    duplicate = marked.folder.with_name("2026-01-02_Other_Copy")
    shutil.copytree(marked.folder, duplicate)
    assert sync(marked.db)["review"] == 2
    marked.folder.rename(marked.folder.with_name("Renamed"))
    assert sync(marked.db)["review"] == 2
    assert len(marked.db.data["projects"]) == 3
    assert by_name(marked.db, "Poster")["path"] == str(marked.folder)


def test_missing_or_invalid_identity_is_not_overwritten(marked):
    import project_identity as identity
    marked.marker.unlink()
    assert sync(marked.db)["review"] and not marked.marker.exists()
    marked.marker.write_text("invalid")
    with pytest.raises(ValueError):
        identity.ensure(marked.folder, by_name(marked.db, "Poster")["id"])
    assert sync(marked.db)["review"] and marked.marker.read_text() == "invalid"


def test_stale_move_plan_is_ignored(marked):
    target = marked.folder.rename(marked.folder.with_name("Renamed"))
    db = marked.db
    plan = fpe.ProjectImporter.plan_sync(db, snapshot(db))
    assert len(plan["move"]) == 1
    target.rename(marked.folder)
    assert fpe.ProjectImporter.apply_sync(db, plan)["moved"] == 0
    assert by_name(db, "Poster")["path"] == str(marked.folder)


def test_new_import_gets_hidden_identity(marked):
    import project_identity as identity
    new = marked.folder.with_name("2026-01-01_Gamma_Logo")
    new.mkdir()
    assert sync(marked.db)["added"] == 1
    assert identity.read(new) == by_name(marked.db, "Logo")["id"]
    assert identity.hidden(new / identity.NAME)
    assert sync(marked.db) == {"added": 0, "moved": 0, "removed": 0}
