"""profile_backup: daily, verified snapshots of the FastRack profile."""

import json
import sqlite3
import sys
import zipfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

import profile_backup as pb  # noqa: E402
from rack_settings import RackSettings  # noqa: E402

NOW = datetime(2026, 12, 21, 21, 30, tzinfo=timezone.utc)


@pytest.fixture
def profile(tmp_path):
    """A profile like the real one: settings, two databases, logs."""
    root = tmp_path / "PipelineManager"
    (root / "logs").mkdir(parents=True)
    (root / "logs" / "pipeline_2026-12-21.log").write_text("log line\n", encoding="utf-8")
    (root / "rack_config.json").write_text('{"version": "1.1.0"}', encoding="utf-8")
    (root / "projects-sqlite").mkdir()
    with closing(sqlite3.connect(root / "projects-sqlite" / "project_database.sqlite")) as db, db:
        db.execute("CREATE TABLE projects (id TEXT)")
        db.execute("INSERT INTO projects VALUES ('p1')")
    return root


@pytest.fixture
def live_invoices(profile):
    """An invoice registry in WAL mode, still open, its newest rows only in the -wal file."""
    (profile / "global_invoice").mkdir()
    path = profile / "global_invoice" / "invoices.sqlite"
    db = sqlite3.connect(path, isolation_level=None)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA wal_autocheckpoint=0")
    db.execute("CREATE TABLE invoices (sequence INTEGER)")
    db.executemany("INSERT INTO invoices VALUES (?)", [(n,) for n in range(1, 13)])
    assert Path(str(path) + "-wal").stat().st_size > 0
    yield path
    db.close()


def restore(snapshot, tmp_path):
    target = tmp_path / "restored"
    with zipfile.ZipFile(snapshot) as archive:
        archive.extractall(target)
    return target


def test_a_snapshot_holds_the_profile_but_not_its_logs(profile, live_invoices, tmp_path):
    snap = pb.create(profile, tmp_path / "backups", NOW)
    assert snap.path.name == "FastRack-profile-20261221T213000Z.zip"
    with zipfile.ZipFile(snap.path) as archive:
        names = set(archive.namelist())
    assert names == {"rack_config.json", "projects-sqlite/project_database.sqlite",
                     "global_invoice/invoices.sqlite", "manifest.json"}
    assert snap.files == 3 and snap.size == snap.path.stat().st_size


def test_rows_still_in_the_write_ahead_log_are_backed_up(profile, live_invoices, tmp_path):
    snap = pb.create(profile, tmp_path / "backups", NOW)
    restored = restore(snap.path, tmp_path) / "global_invoice" / "invoices.sqlite"
    with closing(sqlite3.connect(restored)) as db:
        assert db.execute("SELECT count(*), max(sequence) FROM invoices").fetchone() == (12, 12)
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)


def test_the_manifest_matches_every_file(profile, tmp_path):
    snap = pb.create(profile, tmp_path / "backups", NOW)
    with zipfile.ZipFile(snap.path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        for entry in manifest["files"]:
            assert len(archive.read(entry["path"])) == entry["bytes"]
    assert manifest["format"] == 1 and manifest["computer"] == pb.computer_name()
    assert {e["path"]: e["database"] for e in manifest["files"]} == {
        "rack_config.json": False, "projects-sqlite/project_database.sqlite": True}


def test_a_damaged_database_fails_the_backup_and_leaves_nothing(profile, tmp_path):
    (profile / "broken.sqlite").write_bytes(pb.SQLITE_HEADER + b"\x00" * 200)
    folder = tmp_path / "backups"
    with pytest.raises(pb.BackupError, match="broken.sqlite"):
        pb.create(profile, folder, NOW)
    assert list(folder.iterdir()) == []


def test_an_unreadable_settings_file_is_left_out_and_reported(profile, tmp_path, monkeypatch):
    locked = profile / "locked.json"
    locked.write_text("{}", encoding="utf-8")
    real = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda self: (
        (_ for _ in ()).throw(PermissionError("in use")) if self == locked else real(self)))
    snap = pb.create(profile, tmp_path / "backups", NOW)
    assert snap.skipped == ["locked.json"]
    with zipfile.ZipFile(snap.path) as archive:
        assert json.loads(archive.read("manifest.json"))["skipped"][0]["path"] == "locked.json"


def test_the_backup_folder_cannot_be_inside_the_profile(profile):
    with pytest.raises(pb.BackupError, match="inside the profile"):
        pb.create(profile, profile / "backups", NOW)


def test_a_backup_is_due_once_a_day(tmp_path):
    folder = tmp_path / "pc"
    assert pb.is_due(folder, NOW)                                   # none yet
    folder.mkdir()
    (folder / "FastRack-profile-20261221T090000Z.zip").write_bytes(b"")
    assert not pb.is_due(folder, NOW)                               # 12.5 hours ago
    assert pb.is_due(folder, NOW + timedelta(hours=12))             # a day old
    assert pb.is_due(folder, NOW - timedelta(days=2))               # dated in the future


def test_pruning_keeps_the_newest_and_touches_nothing_else(tmp_path):
    folder = tmp_path / "pc"
    folder.mkdir()
    for day in range(1, 6):
        (folder / f"FastRack-profile-202612{day:02d}T120000Z.zip").write_bytes(b"")
    (folder / "notes.txt").write_text("mine", encoding="utf-8")
    removed = pb.prune(folder, keep=2)
    assert [p.name[17:25] for p in removed] == ["20261201", "20261202", "20261203"]
    assert sorted(p.name for p in folder.iterdir()) == [
        "FastRack-profile-20261204T120000Z.zip", "FastRack-profile-20261205T120000Z.zip", "notes.txt"]
    assert pb.prune(folder, keep=0) == [folder / "FastRack-profile-20261204T120000Z.zip"]  # one always stays


def test_the_default_folder_is_in_the_pipeline_folder_beside_active(tmp_path):
    work = tmp_path / "_work"
    (work / "Active").mkdir(parents=True)
    root, why = pb.resolve_root("", str(work / "Active"))
    assert root is None and "Settings > General" in why             # no _PIPELINE: no made-up folders
    (work / "_PIPELINE").mkdir()
    assert pb.resolve_root("", str(work / "Active")) == (work / "_PIPELINE" / "_Backup" / "FastRack", "")
    assert pb.resolve_root(str(tmp_path / "mine"), str(work / "Active")) == (tmp_path / "mine", "")


def test_each_computer_has_its_own_folder(profile, tmp_path, monkeypatch):
    root = tmp_path / "backups"
    monkeypatch.setattr(pb.platform, "node", lambda: "STUDIO-PC")
    pb.back_up(root, keep=1, profile=profile, now=NOW)
    monkeypatch.setattr(pb.platform, "node", lambda: "Florians MacBook.local")
    pb.back_up(root, keep=1, profile=profile, now=NOW + timedelta(days=1))
    assert sorted(p.name for p in root.iterdir()) == ["Florians_MacBook", "STUDIO-PC"]
    assert len(pb.snapshots(root / "STUDIO-PC")) == 1               # the Mac pruned only its own


def settings(tmp_path, **backup):
    s = RackSettings(config_path=str(tmp_path / "rack_config.json"))
    s.config["drives"]["active_base"] = str(tmp_path / "_work" / "Active")
    if backup:
        s.set_profile_backup(**backup)
    return s


def test_run_if_due_backs_up_once_per_day(profile, tmp_path):
    s = settings(tmp_path, enabled=True, folder=str(tmp_path / "nas"), keep=30)
    assert pb.run_if_due(s, profile, NOW) is not None
    assert pb.run_if_due(s, profile, NOW + timedelta(hours=3)) is None
    assert pb.run_if_due(s, profile, NOW + timedelta(hours=25)) is not None
    assert len(pb.snapshots(pb.machine_folder(tmp_path / "nas"))) == 2


def test_run_if_due_does_nothing_when_off_or_without_a_folder(profile, tmp_path):
    assert pb.run_if_due(settings(tmp_path, enabled=False, folder=str(tmp_path / "nas"), keep=3),
                         profile, NOW) is None
    assert pb.run_if_due(settings(tmp_path), profile, NOW) is None      # default, no _PIPELINE here
    assert not (tmp_path / "nas").exists() and not (tmp_path / "_work").exists()


def test_the_settings_survive_a_restart(tmp_path):
    settings(tmp_path, enabled=False, folder=str(tmp_path / "nas"), keep="7")
    again = RackSettings(config_path=str(tmp_path / "rack_config.json"))
    assert (again.get_profile_backup_enabled(), again.get_profile_backup_folder(),
            again.get_profile_backup_keep()) == (False, str(tmp_path / "nas"), 7)
    fresh = RackSettings(config_path=str(tmp_path / "other.json"))
    assert (fresh.get_profile_backup_enabled(), fresh.get_profile_backup_folder(),
            fresh.get_profile_backup_keep()) == (True, "", 30)


@pytest.fixture
def scheduler(monkeypatch):
    """AutoBackup on a fake Tk root, its worker run in place."""
    monkeypatch.setattr(pb.threading, "Thread",
                        lambda target, daemon=None, name=None: SimpleNamespace(start=target))
    state = SimpleNamespace(after=[], reports=[], results=[])

    def run():
        result = state.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    root = SimpleNamespace(after=lambda ms, fn: state.after.append(ms))
    state.auto = pb.AutoBackup(root, lambda m, level: state.reports.append((m, level)), run=run)
    return state


def test_the_hub_checks_after_a_minute_then_hourly(scheduler):
    scheduler.auto.start()
    assert scheduler.after == [60_000]
    scheduler.results.append(None)
    scheduler.auto._tick()
    assert scheduler.after == [60_000, 3_600_000] and scheduler.reports == []   # nothing due: silent


def test_a_new_snapshot_is_reported_and_a_failure_only_once(scheduler, tmp_path):
    snap = pb.Snapshot(tmp_path / "FastRack-profile-20261221T213000Z.zip", 41, 3 * 1024 * 1024)
    scheduler.results += [snap, OSError("NAS offline"), OSError("NAS offline"), None,
                          OSError("NAS offline")]
    for _ in range(5):
        scheduler.auto._tick()
    assert scheduler.reports == [
        ("Profile backed up: FastRack-profile-20261221T213000Z.zip (41 files, 3.0 MB)", "success"),
        ("Profile backup failed: NAS offline", "error"),
        ("Profile backup failed: NAS offline", "error"),      # again after it had recovered
    ]


def bare_backup_section(window, settings_):
    """The Settings dialog's Profile Backup section on its own."""
    import queue
    import tkinter as tk
    from ui_settings_dialog import SettingsDialog
    dialog = SettingsDialog.__new__(SettingsDialog)
    dialog.dialog, dialog.settings = window, settings_
    dialog._async_q, dialog._async_pending = queue.Queue(), 0
    frame = tk.Frame(window)
    frame.pack()
    dialog._build_profile_backup_section(frame)
    return dialog


def pump(window, until, seconds=10):
    import time
    end = time.monotonic() + seconds
    while not until() and time.monotonic() < end:
        window.update()
        time.sleep(0.02)
    assert until()


def test_settings_back_up_now_and_show_the_newest(tk_window, tmp_path):
    s = settings(tmp_path, enabled=True, folder=str(tmp_path / "nas"), keep=5)
    dialog = bare_backup_section(tk_window, s)
    folder = pb.machine_folder(tmp_path / "nas")
    assert dialog.profile_backup_status.cget("text") == f"No backup yet in {folder}"

    dialog._profile_backup_now()
    pump(tk_window, lambda: str(dialog._profile_backup_button.cget("state")) == "normal")
    status = dialog.profile_backup_status.cget("text")
    assert status.startswith("Backed up ") and f"· 1 kept in {folder}" in status
    assert len(pb.snapshots(folder)) == 1                 # the suite's own profile, not the real one


def test_settings_explain_why_the_default_folder_is_not_used(tk_window, tmp_path):
    dialog = bare_backup_section(tk_window, settings(tmp_path))
    assert "Settings > General" in dialog.profile_backup_status.cget("text")
    dialog._profile_backup_now()
    assert "Settings > General" in dialog.profile_backup_status.cget("text")
    assert not (tmp_path / "_work").exists()
