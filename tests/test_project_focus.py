"""What is on the Overview board (project_focus): the star, the activity log,
the folder scan and the rules that pick a project. Everything lives in
tmp_path; the real project store and activity file are never touched."""

import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))

import project_focus as pf  # noqa: E402
from shared_project_db import ProjectDatabase  # noqa: E402

NOW = datetime(2026, 12, 20, 12, 0).timestamp()
DAY = 86400


@pytest.fixture(autouse=True)
def activity_file(tmp_path, monkeypatch):
    path = tmp_path / "activity.json"
    monkeypatch.setenv("FASTRACK_ACTIVITY", str(path))
    return path


@pytest.fixture
def mtime_only(monkeypatch):
    """Only file write times count (creation times can't be set in a test:
    every file made here was created just now)."""
    monkeypatch.setattr(pf, "_stat_times",
                        lambda st, is_dir: () if is_dir else (st.st_mtime,))


_counter = 0


def project(name="P", category="Photo", status="active", date="2026-01-01", **meta):
    global _counter
    _counter += 1
    types = {"Photo": "Photo", "Visual": "Visual-Graphic Design", "Web": "Web",
             "Physical": "Physical", "Audio": "Audio"}
    return {"id": f"id-{name}-{_counter}", "project_name": name, "client_name": "Client",
            "project_type": types[category], "status": status, "date_created": date,
            "path": f"/projects/{name}", "metadata": dict(meta)}


# ---- the star ---------------------------------------------------------------

def test_a_star_is_saved_with_the_project(tmp_path):
    db = ProjectDatabase(str(tmp_path / "projects.json"))
    folder = tmp_path / "shoot"
    folder.mkdir()
    pid = db.register_project({"client_name": "Personal", "project_name": "Shoot",
                               "project_type": "Photo", "path": str(folder),
                               "base_directory": str(tmp_path)})
    assert not pf.is_starred(db.get_project_by_id(pid))

    assert pf.toggle_star(db, pid) is True
    again = ProjectDatabase(str(tmp_path / "projects.json"))
    row = again.get_project_by_id(pid)
    assert pf.is_starred(row) and row["metadata"][pf.STARRED_AT_KEY]

    assert pf.set_starred(again, pid, False) is False
    row = ProjectDatabase(str(tmp_path / "projects.json")).get_project_by_id(pid)
    assert not pf.is_starred(row) and row["metadata"][pf.STARRED_AT_KEY] is None
    with pytest.raises(KeyError):
        pf.toggle_star(again, "nope")


# ---- the activity log -------------------------------------------------------

def test_activity_is_kept_across_restarts(activity_file):
    log = pf.ActivityLog()
    log.touch("a", "Opened its folder", when=NOW)
    log.record_scans({"a": NOW - DAY, "b": None}, when=NOW)

    again = pf.ActivityLog()
    assert again.get("a") == {"touched": NOW, "what": "Opened its folder",
                              "folder": NOW - DAY, "scanned": NOW}
    assert again.get("b") == {"folder": None, "scanned": NOW}
    assert again.get("missing") == {}
    assert json.loads(activity_file.read_text(encoding="utf-8"))["version"] == 1


def test_an_unreadable_activity_file_reads_as_empty(activity_file):
    activity_file.write_text("{broken", encoding="utf-8")
    assert pf.ActivityLog().get("a") == {}


def test_note_activity_records_on_the_shared_log(activity_file):
    pf.note_activity({"id": "p1"}, "Ran Export")
    pf.note_activity(None, "ignored")        # nothing selected: nothing recorded
    entry = pf.ActivityLog().get("p1")
    assert entry["what"] == "Ran Export" and abs(entry["touched"] - time.time()) < 60


# ---- reading a folder -------------------------------------------------------

def _file(path, mtime):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x", encoding="utf-8")
    os.utime(path, (mtime, mtime))
    return path


def test_the_newest_file_change_counts(tmp_path, mtime_only):
    _file(tmp_path / "a.txt", NOW - 10 * DAY)
    _file(tmp_path / "sub" / "deeper" / "b.txt", NOW - 2 * DAY)
    assert pf.newest_change(tmp_path, now=NOW) == NOW - 2 * DAY


def test_fastracks_own_files_and_clutter_do_not_count(tmp_path, mtime_only):
    _file(tmp_path / "work.psd", NOW - 30 * DAY)
    _file(tmp_path / ".fastrack.json", NOW)                 # identity, rewritten by a sync
    _file(tmp_path / "Thumbs.db", NOW)
    _file(tmp_path / "node_modules" / "pkg" / "index.js", NOW)
    _file(tmp_path / ".git" / "index", NOW)
    assert pf.newest_change(tmp_path, now=NOW) == NOW - 30 * DAY


def test_a_file_dated_in_the_future_does_not_count(tmp_path, mtime_only):
    _file(tmp_path / "old.jpg", NOW - 5 * DAY)
    _file(tmp_path / "wrong_camera_clock.jpg", NOW + 400 * DAY)
    assert pf.newest_change(tmp_path, now=NOW) == NOW - 5 * DAY


def test_the_scan_has_limits(tmp_path, mtime_only):
    _file(tmp_path / "1" / "2" / "3" / "deep.txt", NOW)
    _file(tmp_path / "top.txt", NOW - 9 * DAY)
    assert pf.newest_change(tmp_path, now=NOW, max_depth=2) == NOW - 9 * DAY
    assert pf.newest_change(tmp_path, now=NOW, max_depth=3) == NOW
    assert pf.newest_change(tmp_path / "missing", now=NOW) is None
    assert pf.newest_change(None) is None
    many = tmp_path / "many"
    for i in range(30):
        _file(many / f"f{i:02d}.txt", NOW - (100 - i) * DAY)
    found = pf.newest_change(many, now=NOW, max_entries=5)
    assert found is not None and found < NOW - 70 * DAY   # stopped early


def test_files_count_when_written_or_added_folders_only_when_made():
    st = SimpleNamespace(st_mtime=100.0, st_ctime=50.0, st_birthtime=200.0)
    assert pf._stat_times(st, is_dir=False) == (100.0, 200.0)   # a copy keeps its mtime
    assert pf._stat_times(st, is_dir=True) == (200.0,)          # not its mtime


# ---- picking the board ------------------------------------------------------

def pick(projects, activity=None, **kw):
    kw.setdefault("now", NOW)
    kw.setdefault("categories", ["Visual", "Photo", "Web", "Physical"])
    return pf.pick_board(projects, activity or {}, **kw)


def names(board, category):
    column = next(c for c in board.columns if c.category == category)
    return [p.project["project_name"] for p in column.picks]


def column(board, category):
    return next(c for c in board.columns if c.category == category)


def test_starred_projects_are_on_the_board_and_archived_ones_never():
    projects = [project(f"Old{i}", "Photo") for i in range(8)]
    projects += [project("Star", "Photo", starred=True),
                 project("Done", "Photo", status="archived", starred=True),
                 project("Try", "Photo", is_sandbox=True, starred=True)]
    board = pick(projects, auto=False)
    assert names(board, "Photo") == ["Star", "Try"]       # starred sandbox shows too
    assert pick(projects, auto=True, few=5).count == 2    # 9 open: not cleaned up


def test_recent_work_puts_a_project_on_the_board():
    a, b, c, d = (project(n, "Visual") for n in "ABCD")
    sandbox = project("Sandbox", "Visual", is_sandbox=True)
    projects = [a, b, c, d, sandbox] + [project(f"x{i}", "Visual") for i in range(6)]
    activity = {
        a["id"]: {"touched": NOW - 2 * DAY, "what": "Opened its folder"},
        b["id"]: {"folder": NOW - 5 * DAY},
        c["id"]: {"folder": NOW - 40 * DAY},
        sandbox["id"]: {"touched": NOW},      # sandboxes are never picked by themselves
    }
    d["date_created"] = "2026-12-17"          # its own date: a shoot three days ago
    board = pick(projects, activity, recent_days=14, few=5)
    assert names(board, "Visual") == ["A", "D", "B"]       # most recent first
    a_pick = board.find(a["id"])
    assert a_pick.reasons == [pf.RECENT] and a_pick.what == "Opened its folder"
    assert board.find(d["id"]).what == "Project date"
    assert names(pick(projects, activity, recent_days=60, few=5), "Visual")[-1] == "C"


def test_a_cleaned_up_category_shows_all_its_open_projects():
    web = [project(f"site{i}", "Web") for i in range(3)]
    product = project("Lamp", "Physical", physical_subtype="Product")
    orders = [project(f"order{i}", "Physical", physical_subtype="Order") for i in range(2)]
    photos = [project(f"shoot{i}", "Photo") for i in range(9)]
    board = pick(web + [product] + orders + photos, few=5)

    assert column(board, "Web").settled and len(names(board, "Web")) == 3
    assert {p.reasons[0] for p in column(board, "Web").picks} == {pf.SETTLED}
    # Products are for sale, not work in progress: they don't count as open.
    physical = column(board, "Physical")
    assert physical.open_count == 2 and physical.settled
    assert sorted(names(board, "Physical")) == ["order0", "order1"]
    assert not column(board, "Photo").settled and names(board, "Photo") == []
    assert column(board, "Visual").open_count == 0 and not column(board, "Visual").settled

    assert not column(pick(web, few=0), "Web").settled     # 0 turns the rule off
    assert pick(web, auto=False).count == 0                # starred only


def test_starred_come_first_then_the_most_recent():
    old_star = project("OldStar", "Web", starred=True)
    fresh = project("Fresh", "Web")
    new_star = project("NewStar", "Web", starred=True)
    activity = {fresh["id"]: {"folder": NOW - DAY}, new_star["id"]: {"folder": NOW - 3 * DAY}}
    board = pick([old_star, fresh, new_star], activity, few=5)
    assert names(board, "Web") == ["NewStar", "OldStar", "Fresh"]
    assert board.find(new_star["id"]).reasons == [pf.STARRED, pf.RECENT, pf.SETTLED]


def test_last_activity_takes_the_newest_sign_of_work():
    p = project("P", date="2026-12-01")
    assert pf.last_activity(p, {"touched": NOW - DAY, "what": "Ran Export",
                                "folder": NOW - 3 * DAY}, NOW) == (NOW - DAY, "Ran Export")
    when, what = pf.last_activity(p, {"folder": NOW - 30 * DAY}, NOW)
    assert what == "Project date"
    p["date_created"] = "2027-03-01"                       # a planned shoot: not work yet
    assert pf.last_activity(p, {}, NOW) == (None, "")


def test_the_board_scans_active_projects_only():
    projects = [project("A"), project("B", status="archived"),
                project("C", is_sandbox=True), project("D", is_sandbox=True, starred=True)]
    assert [p["project_name"] for p in pf.scan_candidates(projects)] == ["A", "D"]


@pytest.mark.parametrize("ago, text", [
    (60, "just now"), (3 * 3600, "3 h ago"), (DAY + 10, "yesterday"),
    (5 * DAY, "5 days ago"), (21 * DAY, "3 weeks ago")])
def test_describe_when(ago, text):
    assert pf.describe_when(NOW - ago, NOW) == text


def test_describe_when_uses_the_date_for_long_ago():
    when = (datetime.fromtimestamp(NOW) - timedelta(days=200)).timestamp()
    assert pf.describe_when(when, NOW) == datetime.fromtimestamp(when).strftime("%Y-%m-%d")
    assert pf.describe_when(None) == ""
