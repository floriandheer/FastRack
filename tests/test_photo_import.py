"""Tests for modules/shared_photo_import.py (camera card -> photo project)."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

import shared_photo_import as spi  # noqa: E402


def _card(tmp_path, files):
    folder = tmp_path / "card" / "DCIM" / "100NZ7_2"
    folder.mkdir(parents=True)
    for name, data in files.items():
        (folder / name).write_bytes(data)
    return tmp_path / "card" / "DCIM"


def test_jpg_in_root_nef_in_raw_and_card_files_skipped(tmp_path):
    card = _card(tmp_path, {
        "DSC_0051.JPG": b"j1", "DSC_0051.NEF": b"n1",
        "DSC_0052.JPG": b"j2", "DSC_0052.NEF": b"n2",
        "NC_FLLST.DAT": b"x",
    })
    project = tmp_path / "project"
    project.mkdir()

    plan = spi.plan_import(str(card), str(project))
    assert plan.root_count == 2 and plan.raw_count == 2
    assert [Path(p).name for p in plan.ignored] == ["NC_FLLST.DAT"]
    assert spi.run_import(plan).errors == []

    assert sorted(p.name for p in project.glob("*.JPG")) == ["DSC_0051.JPG", "DSC_0052.JPG"]
    assert sorted(p.name for p in (project / "RAW").iterdir()) == ["DSC_0051.NEF", "DSC_0052.NEF"]
    assert not list(project.rglob("*.part"))


def test_reimport_skips_shots_already_in_project(tmp_path):
    card = _card(tmp_path, {"DSC_0051.JPG": b"j1", "DSC_0051.NEF": b"n1"})
    project = tmp_path / "project"
    project.mkdir()
    spi.run_import(spi.plan_import(str(card), str(project)))

    (card / "100NZ7_2" / "DSC_0052.JPG").write_bytes(b"j2")
    (card / "100NZ7_2" / "DSC_0052.NEF").write_bytes(b"n2")
    plan = spi.plan_import(str(card), str(project))
    assert plan.already_imported == 2
    assert [Path(d).name for _, d in plan.copies] == ["DSC_0052.JPG", "DSC_0052.NEF"]


def test_name_clash_suffixes_jpg_and_raw_together(tmp_path):
    card = _card(tmp_path, {"DSC_0051.JPG": b"new-jpg", "DSC_0051.NEF": b"new-nef"})
    project = tmp_path / "project"
    (project / "RAW").mkdir(parents=True)
    (project / "DSC_0051.JPG").write_bytes(b"older shot")  # different file, same name

    plan = spi.plan_import(str(card), str(project))
    assert sorted(Path(d).name for _, d in plan.copies) == ["DSC_0051_1.JPG", "DSC_0051_1.NEF"]
    assert Path(plan.copies[0][1]).parent in (project, project / "RAW")


def test_run_import_keeps_card_by_default(tmp_path):
    card = _card(tmp_path, {"DSC_0051.JPG": b"j1", "DSC_0051.NEF": b"n1"})
    project = tmp_path / "project"
    project.mkdir()

    result = spi.run_import(spi.plan_import(str(card), str(project)))
    assert result.copied == 2 and result.deleted == 0
    assert len(list(card.rglob("DSC_*"))) == 2


def test_delete_from_card_removes_copied_and_already_imported_files(tmp_path):
    card = _card(tmp_path, {"DSC_0051.JPG": b"j1", "DSC_0051.NEF": b"n1", "NC_FLLST.DAT": b"x"})
    project = tmp_path / "project"
    project.mkdir()
    spi.run_import(spi.plan_import(str(card), str(project)))  # earlier import, card kept

    (card / "100NZ7_2" / "DSC_0052.JPG").write_bytes(b"j2")
    plan = spi.plan_import(str(card), str(project))
    result = spi.run_import(plan, delete_from_card=True)

    assert result.errors == []
    assert result.copied == 1 and result.deleted == 3
    assert [p.name for p in card.rglob("*") if p.is_file()] == ["NC_FLLST.DAT"]
    assert (project / "DSC_0052.JPG").read_bytes() == b"j2"
    assert (project / "RAW" / "DSC_0051.NEF").read_bytes() == b"n1"


def test_delete_from_card_keeps_protected_and_failed_files(tmp_path, monkeypatch):
    import os
    import stat

    card = _card(tmp_path, {"DSC_0051.JPG": b"j1", "DSC_0052.JPG": b"j2", "DSC_0053.JPG": b"j3"})
    protected = card / "100NZ7_2" / "DSC_0052.JPG"
    os.chmod(protected, stat.S_IREAD)
    project = tmp_path / "project"
    project.mkdir()
    plan = spi.plan_import(str(card), str(project))

    real_copy = spi.shutil.copy2

    def flaky_copy(src, dst):
        if src.endswith("DSC_0053.JPG"):
            raise OSError("card read error")
        return real_copy(src, dst)

    monkeypatch.setattr(spi.shutil, "copy2", flaky_copy)
    try:
        result = spi.run_import(plan, delete_from_card=True)
    finally:
        os.chmod(protected, stat.S_IREAD | stat.S_IWRITE)

    assert result.deleted == 1 and result.protected == 1 and len(result.errors) == 1
    assert sorted(p.name for p in card.rglob("*.JPG")) == ["DSC_0052.JPG", "DSC_0053.JPG"]


def test_write_locked_card_stops_deleting_but_keeps_copying(tmp_path, monkeypatch):
    card = _card(tmp_path, {"DSC_0051.JPG": b"j1", "DSC_0052.JPG": b"j2"})
    project = tmp_path / "project"
    project.mkdir()

    def locked(path):
        e = OSError("The media is write protected")
        e.winerror = spi.ERROR_WRITE_PROTECT
        raise e

    monkeypatch.setattr(spi.os, "remove", locked)
    result = spi.run_import(spi.plan_import(str(card), str(project)), delete_from_card=True)
    assert result.copied == 2 and result.deleted == 0
    assert result.write_protected and result.errors == []
