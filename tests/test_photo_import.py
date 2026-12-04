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
    assert spi.run_import(plan) == []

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
