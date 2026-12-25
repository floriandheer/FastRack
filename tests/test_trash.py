"""Files that are deleted go where they can be put back (shared_trash.py)."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import shared_trash as trash  # noqa: E402


@pytest.fixture
def bin_(monkeypatch):
    """What was moved, in groups. What is in .stuck stays."""
    groups = []
    stuck = set()

    def move(paths):
        groups.append(list(paths))
        for path in paths:
            if path not in stuck:
                os.remove(path)
    monkeypatch.setattr(trash.sys, "platform", "win32")
    monkeypatch.setattr(trash, "recycle_on_windows", move)
    return type("Bin", (), dict(groups=groups, stuck=stuck))


def test_in_groups_and_it_says_what_stayed(tmp_path, bin_):
    files = [str(tmp_path / f"{i}.NEF") for i in range(trash.AT_ONCE + 5)]
    for file in files:
        Path(file).write_text("x")
    bin_.stuck.add(files[3])
    seen = []
    failed = trash.to_trash([*files, str(tmp_path / "gone already")], lambda done, total: seen.append((done, total)))
    assert [f for f, _why in failed] == [files[3]] and [len(g) for g in bin_.groups] == [trash.AT_ONCE, 5]
    assert seen[-1] == (len(files) + 1, len(files) + 1) and os.listdir(tmp_path) == ["3.NEF"]


def test_stop_between_two_groups(tmp_path, bin_):
    files = [str(tmp_path / f"{i}.NEF") for i in range(trash.AT_ONCE * 2)]
    for file in files:
        Path(file).write_text("x")

    def stop(done, _total):
        if done:
            raise KeyError("stop")
    with pytest.raises(KeyError):
        trash.to_trash(files, stop)
    assert len(os.listdir(tmp_path)) == trash.AT_ONCE


def test_nothing_is_deleted_for_good_where_there_is_no_bin(tmp_path, monkeypatch):
    monkeypatch.setattr(trash.sys, "platform", "linux")
    file = tmp_path / "A.NEF"
    file.write_text("x")
    with pytest.raises(trash.TrashError):
        trash.to_trash([str(file)])
    assert file.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="the real Recycle Bin of Windows")
def test_the_real_recycle_bin(tmp_path):
    files = [tmp_path / "FastRack test 1.txt", tmp_path / "FastRack test \u00fc.txt"]
    for file in files:
        file.write_text("made by tests/test_trash.py", encoding="utf-8")
    assert trash.to_trash([str(f) for f in files]) == [] and not any(f.exists() for f in files)
