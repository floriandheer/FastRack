"""What the first page of the Data Manager shows beside the dates (data_glance.py)."""
import sys
from collections import namedtuple
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import data_dates as dates  # noqa: E402
import data_glance as glance  # noqa: E402

NOW, DAY, Size = 1_800_000_000, 86400, namedtuple("Size", "total used free")


def test_folders_on_one_drive_are_one_row(tmp_path, monkeypatch):
    monkeypatch.setattr(glance.shutil, "disk_usage", lambda _p: Size(1000 * glance.GB, 950 * glance.GB, 50 * glance.GB))
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
    rows = glance.drives((("Work", str(tmp_path / "a")), ("Archive", str(tmp_path / "gone")), ("Software", str(tmp_path / "b")), ("Unset", "")))
    assert [(r["name"], r["text"], r["low"]) for r in rows] == [("Work, software", "50 GB free", True), ("Archive", "Not there", False)] and rows[0]["part"] == 0.95
    assert glance.room(2500 * glance.GB) == "2.5 TB free" and glance.room(3.24 * glance.GB) == "3.2 GB free"


def test_the_nas_is_on_off_or_not_filled_in(tmp_path, monkeypatch):
    settings = type("Settings", (), {n: lambda _s: str(tmp_path) for n in ("get_active_base", "get_archive_base", "get_mapped_software_path")})()
    answers = {"here": "smb://here", "away": None}
    monkeypatch.setattr(glance.shared_nas, "find_folder", lambda address: answers[address])
    assert [glance.around(settings, a)["nas"] for a in ("here", "away", "")] == ["on", "off", ""]
    assert [d["name"] for d in glance.around(settings)["drives"]] == ["Work, archive, software"]


def test_the_last_copies_newest_first():
    facts = {"runs": {dates.CLOUD: NOW - 9 * DAY, "software_sync/blender": NOW - 2 * DAY, "unknown": NOW}, "resolume": None, "profile": {"when": NOW - DAY},
             "websites": [{"name": "Wiki", "when": NOW - 3 * DAY}, {"name": "Hobi", "when": None}], "software": {"blender": {"label": "Blender"}}}
    names = {dates.CLOUD: "Sync to Cloud", dates.RESOLUME: "Resolume Sync"}
    assert [r["text"] for r in glance.recent(facts, names, NOW)] == ["FastRack itself", "Blender settings", "Wiki website", "Sync to Cloud"]
    assert len(glance.recent(facts, names, NOW, most=2)) == 2 and glance.recent({}, names) == []
