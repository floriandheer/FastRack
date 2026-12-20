"""Disposable filesystem tests for backup publication, recovery and identity."""
from pathlib import Path
import sys
import uuid
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))
import backup_manager as store
import project_identity
import web_backups


def test_catalog_follows_rename_rejects_reuse_and_handles_new_sites(tmp_path):
    root = tmp_path / "_Backups"
    site = tmp_path / "_Personal/first"
    site.mkdir(parents=True)
    pid = str(uuid.uuid4())
    project_identity.ensure(site, pid)
    original = root / "_Personal/first"
    original.mkdir(parents=True)
    row = dict(id=pid, project_type="Web", status="active", path=str(site))
    check = web_backups.connect_existing([row], tmp_path, root)
    assert not (tmp_path / "backup_collections.sqlite").exists()
    web_backups.connect_existing([row], tmp_path, root, check["sha256"])
    catalog = store.Catalog(tmp_path, root)
    moved = site.rename(site.with_name("second"))
    assert catalog.locate("second", True, project_identity.read(moved)) == original
    with pytest.raises(ValueError):
        catalog.locate("first", True, str(uuid.uuid4()))
    new_id = str(uuid.uuid4())
    assert catalog.locate("fresh", False, new_id) == root / "fresh"
    assert catalog.locate("renamed", True, new_id) == root / "fresh"
    orphan = root / "standalone"
    orphan.mkdir()
    (orphan / "important.zip").touch()
    with pytest.raises(ValueError):
        catalog.locate("standalone", False, str(uuid.uuid4()))


def test_verification_failure_never_rotates(tmp_path, monkeypatch):
    folder = tmp_path / "demo"
    folder.mkdir()
    old = folder / "pub_demo_2025-01-01_120000.zip"
    old.write_bytes(b"keep")
    new = folder / "pub_demo_2026-01-01_120000.zip"
    def corrupt(path, kind):
        path.write_bytes(b"broken")
        raise zipfile.BadZipFile("invalid")
    monkeypatch.setattr(store, "verify", corrupt)
    with pytest.raises(zipfile.BadZipFile):
        with store.verified_zip(new, "pub", 1) as z:
            z.writestr("index.html", "page")
    assert old.read_bytes() == b"keep" and list(folder.iterdir()) == [old]


def test_empty_incomplete_and_duplicate_zip_rejected(tmp_path):
    path = tmp_path / "test.zip"
    with pytest.raises(ValueError):
        with store.verified_zip(path, "dev"):
            pass
    with pytest.raises(ValueError):
        with store.verified_zip(path, "wordpress") as z:
            z.writestr("files/wp-config.php", "data")
            z.writestr(store.SQL_ARCNAME, b"")
    assert not path.exists()
    with store.verified_zip(path, "pub") as z:
        z.writestr("index.html", "original")
    with pytest.raises(FileExistsError):
        with store.verified_zip(path, "pub") as z:
            z.writestr("index.html", "replacement")
    dest = store.restore_copy(path, tmp_path)
    assert (dest / "index.html").read_text() == "original"


def test_failed_read_keeps_previous_zip_and_unrelated_files(tmp_path):
    old = tmp_path / "pub_demo_2024-01-01_100000.zip"
    old.write_bytes(b"original")
    with pytest.raises(PermissionError):
        with store.verified_zip(tmp_path / "next.zip", "pub", 1) as z:
            z.writestr("partial.txt", "partial")
            raise PermissionError("locked source")
    assert list(tmp_path.iterdir()) == [old]


def test_bad_crc_and_unsafe_paths_refused(tmp_path):
    path = tmp_path / "bad.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("sample", "hello")
    path.write_bytes(path.read_bytes().replace(b"hello", b"other"))
    with pytest.raises((ValueError, zipfile.BadZipFile)):
        store.restore_copy(path, tmp_path)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("../escape", "bad")
    with pytest.raises(ValueError):
        store.restore_copy(path, tmp_path)
