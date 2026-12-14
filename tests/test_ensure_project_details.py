"""Project details can be added at any moment: ensure_project_details opens the
existing file, or writes a fresh one (same header as project creation) where
project documents belong — never creating _LIBRARY or the project folder."""

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))

from invoice_manager.order_project_linker import (  # noqa: E402
    ensure_project_details, project_details_exists,
)

DETAILS = "Project_Details.txt"


def _row(folder, **extra):
    # Not "active": the folder is used as stored, no work-drive mapping.
    return {"path": str(folder), "status": "archived", "project_name": "Thing",
            "client_name": "Client", "date_created": "2026-12-14", **extra}


def test_creates_in_root_without_library(tmp_path):
    project = tmp_path / "2026-12-14_Client_Thing"
    project.mkdir()
    row = _row(project)
    assert not project_details_exists(row)

    path = ensure_project_details(row)

    assert path == project / DETAILS
    text = path.read_text(encoding="utf-8")
    assert text.startswith("PROJECT DETAILS")
    assert "Project: Thing" in text and "Client: Client" in text and "Date: 2026-12-14" in text
    assert "NOTES" in text
    assert not (project / "_LIBRARY").exists()
    assert project_details_exists(row)


def test_creates_in_library_when_present(tmp_path):
    project = tmp_path / "2026-12-14_Client_Thing"
    (project / "_LIBRARY").mkdir(parents=True)
    assert ensure_project_details(_row(project)) == project / "_LIBRARY" / DETAILS


def test_keeps_an_existing_file(tmp_path):
    project = tmp_path / "2026-12-14_Client_Thing"
    project.mkdir()
    existing = project / DETAILS
    existing.write_text("PROJECT DETAILS\nhand-written\n", encoding="utf-8")

    assert ensure_project_details(_row(project)) == existing
    assert existing.read_text(encoding="utf-8") == "PROJECT DETAILS\nhand-written\n"


def test_missing_project_folder_is_not_created(tmp_path):
    project = tmp_path / "gone"
    with pytest.raises(FileNotFoundError):
        ensure_project_details(_row(project))
    assert not project.exists()
