"""Project sync: F5 and the automatic sync bring the database in step with the
project folders without wiping it. New folders are added, a folder that moved
(archived in Explorer, say) keeps its row with notes and links, and a project is
only removed when its folder is really gone from a folder that was scanned.
Everything lives in tmp_path; nothing touches the real config or database.
"""

import shutil
import sys
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))
sys.path.insert(0, str(REPO_ROOT / "tools/migrations"))

import project_commands  # noqa: E402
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
    monkeypatch.setattr(project_commands, "get_rack_settings", lambda: settings)
    monkeypatch.setattr(shared_project_db, "get_rack_settings", lambda: settings)
    path = tmp_path / "db.json"
    if request.param == "sqlite":
        from migrate_projects import migrate
        ProjectDatabase(path).save()
        path = Path(migrate(path, tmp_path)["directory"]) / "project_database.sqlite"
    db = ProjectDatabase(db_path=str(path))
    project_commands.ProjectImporter.scan_and_import(db)
    return SimpleNamespace(active=active, archive=archive, db=db)


def snapshot(db):
    return [{"id": p["id"], "path": p["path"], "base_directory": p["base_directory"]}
            for p in db.data["projects"]]


def sync(db):
    return project_commands.ProjectImporter.apply_sync(db, project_commands.ProjectImporter.plan_sync(db, snapshot(db)))


def by_name(db, name):
    return next(p for p in db.data["projects"] if p["project_name"] == name)


def test_nothing_changes_when_the_folders_are_unchanged(work):
    plan = project_commands.ProjectImporter.plan_sync(work.db, snapshot(work.db))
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


def decomposed(folder):
    """The folder with é as two characters in its name, as Finder and Syncthing write it on a Mac."""
    folder.rename(folder.with_name("between"))
    return folder.with_name("between").rename(folder.with_name(unicodedata.normalize("NFD", folder.name)))


@pytest.mark.skipif(sys.platform != "darwin", reason="there these are two folders, on a Mac one")
@pytest.mark.parametrize("moved", [False, True])
def test_another_way_to_write_an_accent_is_the_same_project(work, moved):
    folder = work.active / "Visual" / "2025-01-01_Ren\u00e9_\u00c9t\u00e9"
    folder.mkdir()
    assert sync(work.db)["added"] == 1
    before = by_name(work.db, "\u00c9t\u00e9")
    folder = decomposed(folder)
    if moved:
        folder = Path(shutil.move(folder, work.archive / "Visual"))
    assert sync(work.db) == {"added": 0, "moved": int(moved), "removed": 0}
    after = by_name(work.db, "\u00c9t\u00e9")
    assert after["id"] == before["id"] and Path(after["path"]).samefile(folder)
    assert work.db.get_project_by_path(str(folder))["id"] == after["id"]


def test_a_name_with_an_accent_is_found_as_a_keyboard_types_it(work):
    decomposed(work.active / "Visual" / "2024-05-02_Acme_Poster").rename(
        work.active / "Visual" / unicodedata.normalize("NFD", "2024-05-02_Ren\u00e9_\u00c9t\u00e9"))
    sync(work.db)
    row = by_name(work.db, "\u00c9t\u00e9")
    assert row["client_name"] == "Ren\u00e9"
    row["client_name"] = unicodedata.normalize("NFD", "Ren\u00e9")       # listed before this was right
    assert work.db.search_projects("ren\u00e9") == work.db.search_projects("\u00e9t") == [row]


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
    plan = project_commands.ProjectImporter.plan_sync(db, snapshot(db))
    assert len(plan["move"]) == 1
    target.rename(marked.folder)
    assert project_commands.ProjectImporter.apply_sync(db, plan)["moved"] == 0
    assert by_name(db, "Poster")["path"] == str(marked.folder)


def test_new_import_gets_hidden_identity(marked):
    import project_identity as identity
    new = marked.folder.with_name("2026-01-01_Gamma_Logo")
    new.mkdir()
    assert sync(marked.db)["added"] == 1
    assert identity.read(new) == by_name(marked.db, "Logo")["id"]
    assert identity.hidden(new / identity.NAME)
    assert sync(marked.db) == {"added": 0, "moved": 0, "removed": 0}


# ---- a folder moved into _Personal makes the project personal ---------------

RUBEN = "2026-12-12_Meerskant_Ruben & Brax"


def _client_photo(db, active):
    (active / "Photo" / RUBEN).mkdir()
    project_commands.ProjectImporter.apply_sync(db, project_commands.ProjectImporter.plan_sync(db, snapshot(db)))
    row = by_name(db, "Ruben & Brax")
    assert row["client_name"] == "Photo" and not row["metadata"]["is_personal"]
    return row["id"]


def _move_to_personal(active):
    return Path(shutil.move(str(active / "Photo" / RUBEN), str(active / "Photo" / "_Personal" / RUBEN)))


def _assert_personal(db, project_id, folder):
    row = ProjectDatabase(db.db_path).get_project_by_id(project_id)  # as saved
    assert row["path"] == str(folder)
    assert row["metadata"]["is_personal"] is True
    assert row["client_name"] == "Personal"
    personal = next(c for c in ProjectDatabase(db.db_path).data["clients"] if c["id"] == row["client_id"])
    assert personal["name"] == "Personal"


def test_moving_a_client_project_into_personal_makes_it_personal(work):
    project_id = _client_photo(work.db, work.active)
    folder = _move_to_personal(work.active)
    assert sync(work.db) == {"added": 0, "moved": 1, "removed": 0}
    _assert_personal(work.db, project_id, folder)


def test_moving_into_personal_with_identities(marked):
    project_id = _client_photo(marked.db, marked.active)
    folder = _move_to_personal(marked.active)
    assert sync(marked.db) == {"added": 0, "moved": 1, "removed": 0}
    _assert_personal(marked.db, project_id, folder)


def test_a_project_already_moved_into_personal_is_fixed_by_the_next_sync(marked):
    # What happened before syncs marked moves: the location was updated, the
    # project stayed client work.
    db = marked.db
    project_id = _client_photo(db, marked.active)
    folder = _move_to_personal(marked.active)
    db.sync_location(project_id, str(folder), str(folder.parent), "active", False)
    db.save()
    full = lambda: project_commands.ProjectImporter.plan_sync(db, db.get_all_projects("all"))
    assert full() == {"add": [], "move": [], "remove": [], "personal": [project_id]}
    assert project_commands.ProjectImporter.apply_sync(db, full()) == {
        "added": 0, "moved": 0, "removed": 0, "personal": 1}
    _assert_personal(db, project_id, folder)
    assert full() == {"add": [], "move": [], "remove": []}


def test_moving_out_of_personal_leaves_a_project_personal(work):
    # Personal projects also live outside _Personal (DJ sets, sandboxes), so
    # leaving _Personal says nothing about who the project is for.
    walk = by_name(work.db, "Walk")
    assert walk["client_name"] == "Personal" and walk["metadata"]["is_personal"]
    shutil.move(str(work.active / "Photo" / "_Personal" / "2025-10-19_Zele_Walk"),
                str(work.active / "Photo" / "2025-10-19_Zele_Walk"))
    assert sync(work.db) == {"added": 0, "moved": 1, "removed": 0}
    walk = by_name(work.db, "Walk")
    assert walk["client_name"] == "Personal" and walk["metadata"]["is_personal"]


def test_a_quick_project_in_a_sandbox_is_not_imported(work):
    """Audio and Photo would take any name after a date for a project."""
    for category in ("Audio", "Photo", "Visual"):
        (work.active / category / "_Sandbox" / "2026-12-26_Poster").mkdir(parents=True)
    (work.active / "Audio" / "_Sandbox" / "2026-12-26_PR_Track").mkdir()
    folders, _roots = project_commands.ProjectImporter.collect_folders()
    assert [Path(f["path"]).name for f in folders if "_Sandbox" in f["path"]] == ["2026-12-26_PR_Track"]
