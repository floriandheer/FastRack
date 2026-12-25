"""Exercise project operations directly, with no GUI or user profile."""
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

MODULES = Path(__file__).resolve().parents[1] / "modules"
sys.path.insert(0, str(MODULES))
import project_operations as ops
from project_paths import project_directory


def test_project_services_load_without_tk_or_site_packages():
    subprocess.run([sys.executable, "-ISB", "-c", """
import sys
sys.path.insert(0, sys.argv[1])
from project_importer import ProjectImporter
import project_operations
assert 'tkinter' not in sys.modules
assert ProjectImporter._parse_folder_name('2025-03-01_Acme_Track', 'Audio')['project'] == 'Track'
""", str(MODULES)], check=True)


@pytest.fixture
def work(tmp_path):
    settings = SimpleNamespace(
        get_work_path=lambda category: str(tmp_path / "Active" / category),
        get_archive_path=lambda category: str(tmp_path / "Archive" / category),
        convert_to_work_drive_path=lambda path: path,
    )
    source = tmp_path / "Active/Photo/2025-03-01_Acme_Shoot"
    source.mkdir(parents=True)
    (source / "photo.txt").write_text("original")
    project = dict(id="p", project_type="Photo", path=str(source), project_name="Shoot",
                   client_name="Acme", status="active", metadata={})
    return SimpleNamespace(settings=settings, source=source, project=project,
                           archive=tmp_path / "Archive/Photo" / source.name,
                           db=Mock(uses_identities=False))


def test_archive_cancel_and_protected_conflict_leave_both_folders(work):
    work.archive.mkdir(parents=True)
    other = work.archive / "other.txt"
    other.write_text("existing")
    assert ops.archive(work.project, work.db, work.settings, confirm_overwrite=lambda path: False) is None
    work.db.uses_identities = True
    import project_identity
    import uuid
    work.project["id"] = str(uuid.uuid4())
    project_identity.ensure(work.source, work.project["id"])
    with pytest.raises(ops.DestinationConflict):
        ops.archive(work.project, work.db, work.settings, confirm_overwrite=lambda path: pytest.fail())
    assert other.read_text() == "existing"
    assert (work.source / "photo.txt").read_text() == "original"
    work.db.archive_project.assert_not_called()


def test_restore_occupied_destination_needs_consent(work):
    work.archive.mkdir(parents=True)
    work.project.update(path=str(work.archive), status="archived")
    assert ops.restore(work.project, work.db, work.settings) is None
    assert work.archive.is_dir()
    target = ops.restore(work.project, work.db, work.settings, confirm_rename=lambda p: p == work.source)
    assert target.name == work.source.name + "_restored_1"
    assert target.is_dir() and (work.source / "photo.txt").is_file()
    work.db.unarchive_project.assert_called_once_with("p", str(target))


@pytest.mark.parametrize("operation", ["archive", "rename", "promote"])
def test_failed_save_returns_the_folder_to_its_original_location(work, operation):
    error = OSError("save failed")
    with pytest.raises(OSError, match="save failed"):
        if operation == "archive":
            work.db.archive_project.side_effect = error
            ops.archive(work.project, work.db, work.settings)
        elif operation == "rename":
            work.db.rename_project.side_effect = error
            ops.rename(work.project, "Retitled", work.db, lambda: work.settings)
        else:
            work.project["metadata"]["is_sandbox"] = True
            work.db.save.side_effect = error
            ops.promote(work.project, work.db, work.settings, work.source.parent / "other")
    assert (work.source / "photo.txt").read_text() == "original"


def test_rename_keeps_order_suffix_and_sanitizes_display_name(work):
    work.project.update(date_created="2025-03-01", metadata=dict(physical_subtype="Order", woo_order_number=42))
    target = ops.rename(work.project, "New:Name", work.db, lambda: work.settings)
    assert target.name == "2025-03-01_Acme_New_Name_42"
    assert (target / "photo.txt").is_file()
    work.db.rename_project.assert_called_once_with("p", "New:Name", new_path=str(target), new_base_directory=None)


@pytest.mark.parametrize("on_disk, listed, new", [
    ("Logo", "Logo", "logo"), ("Cafe\u0301", "Caf\u00e9", "Terrasse"), ("Cafe\u0301", "Cafe\u0301", "Caf\u00e9 2")])
def test_rename_only_the_capitals_or_a_name_with_an_accent(work, on_disk, listed, new):
    source = work.source.rename(work.source.with_name(f"2025-03-01_Acme_{on_disk}"))
    work.project.update(path=str(source), project_name=listed)
    target = ops.rename(work.project, new, work.db, lambda: work.settings)
    assert [f.name for f in target.parent.iterdir()] == [f"2025-03-01_Acme_{new}"]
    work.db.rename_project.assert_called_once_with("p", new, new_path=str(target), new_base_directory=None)


def test_promotion_preserves_project_identity_and_clears_the_flag(work):
    work.project["metadata"]["is_sandbox"] = True
    directory = work.source.parent / "_Personal"
    target = ops.promote(work.project, work.db, work.settings, directory)
    assert (target / "photo.txt").is_file()
    work.db.sync_location.assert_called_once_with("p", str(target), str(directory), "active", False)
    work.db.save.assert_called_once()


@pytest.mark.parametrize("archived", [True, False])
def test_same_routing_for_both_roots(work, archived):
    def folder(personal, sandbox):
        return project_directory(work.settings, "Physical", personal,
                                 dict(is_sandbox=sandbox, physical_subtype="Order"), archived=archived)

    assert folder(True, True).name == "_Sandbox"
    assert folder(True, False).name == "_Personal"
    assert folder(False, False).name == "Order"


def test_deleted_is_not_the_same_as_out_of_reach(work):
    deleted = lambda: ops.is_deleted(work.project, lambda: work.settings)
    assert not deleted()
    work.source.rename(work.source.parent / "elsewhere")
    assert deleted()
    drive = work.source.parents[1]
    drive.rename(drive.parent / "off")          # as when the drive isn't connected
    assert not deleted()


def test_a_folder_on_either_path_is_not_deleted(work, tmp_path):
    work.settings.convert_to_work_drive_path = lambda path: str(tmp_path / "Active/Photo/on the work drive")
    assert not ops.is_deleted(work.project, lambda: work.settings)
