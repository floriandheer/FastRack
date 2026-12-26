"""Quick projects of the Sandbox, without a window (modules/quick_projects.py)."""
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))
import quick_projects as quick

DAY = 86400


def fill(folder, *names, age=0):
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_text(name)
        os.utime(folder / name, (time.time() - age * DAY,) * 2)
    os.utime(folder, (time.time() - age * DAY,) * 2)
    return folder


def test_only_dated_folders_right_in_the_sandbox_are_quick_projects(tmp_path):
    root = str(tmp_path)
    path = quick.folder_for(root, "Poster", datetime(2026, 12, 26))
    assert os.path.basename(path) == "2026-12-26_Poster" and quick.title(path) == "Poster"
    assert quick.is_quick(root, path)
    for other in ("Write", "2026-13-45_Nonsense", "2026-12-26"):
        assert not quick.is_quick(root, os.path.join(root, other))
    assert not quick.is_quick(root, os.path.join(path, "2026-12-26_Inside"))


@pytest.mark.parametrize("typed, name", [("  Poster ", "Poster"), ('a/b: "c"?', "a-b- -c"), ("..", ""), ("x" * 200, "x" * 80), ("Café 3", "Café 3"), ("Poster_Final_2", "Poster Final 2")])
def test_a_name_a_folder_can_have(typed, name):
    assert quick.clean(typed) == name


def test_what_the_list_says(tmp_path):
    folder = fill(tmp_path / f"{datetime.now():%Y-%m-%d}_Poster", "photo.heic", "Poster_Foto.af", "Thumbs.db")
    info = quick.look(str(folder))
    assert info.files == 2 and os.path.basename(info.work_file) == "Poster_Foto.af" and not quick.is_old(info)
    assert quick.when_text(info.changed) == "today"


def test_old_photos_in_a_new_quick_project_do_not_make_it_old(tmp_path):
    new = fill(tmp_path / f"{datetime.now():%Y-%m-%d}_New", "holiday.jpg", age=400)
    old = fill(tmp_path / "2020-01-01_Old", "poster.af", age=45)
    assert not quick.is_old(quick.look(str(new)))
    assert quick.is_old(quick.look(str(old)))


def test_copying_leaves_the_originals_and_replaces_nothing(tmp_path):
    source, folder = fill(tmp_path / "Desktop" / "Poster", "a.af", "b.png"), fill(tmp_path / "Sandbox" / "2026-12-26_Poster", "a.af")
    (folder / "a.af").write_text("mine")
    fill(source / "deep", "c.txt")
    assert quick.copy_in([str(source)], str(folder)) == []
    assert sorted(p.name for p in folder.iterdir()) == ["a 2.af", "a.af", "b.png", "deep"]
    assert (folder / "a.af").read_text() == "mine" and (source / "a.af").is_file()
    assert quick.copy_in([str(source / "b.png"), str(source / "gone.png")], str(folder))[0][0].endswith("gone.png")
    assert quick.copy_in([str(tmp_path)], str(folder)), "a folder that holds the Sandbox can't go into it"


def test_into_a_real_project(tmp_path):
    folder, project = fill(tmp_path / "2026-12-26_Poster", "a.af"), fill(tmp_path / "Real")
    moved = Path(quick.move_into(str(folder), str(project)))
    assert moved == project / quick.KEPT_IN and (moved / "a.af").is_file() and not folder.exists()


def test_to_another_sandbox_and_never_over_another(tmp_path):
    folder = fill(tmp_path / "_Sandbox" / "2026-12-20_Poster_Final", "a.af")
    fill(tmp_path / "Visual" / "_Sandbox" / "2026-12-20_Poster Final", "b.af")
    moved = Path(quick.move_to(str(folder), str(tmp_path / "Visual" / "_Sandbox")))
    assert moved.name == "2026-12-20_Poster Final 2" and (moved / "a.af").is_file() and not folder.exists()
    assert quick.count(str(moved.parent)) == 2 and quick.count(str(tmp_path / "gone")) == 0


def test_a_real_project_has_more_than_a_name():
    assert quick.has_only_a_name("2026-12-26_Poster 2")
    assert not quick.has_only_a_name("2026-12-26_Acme_Poster") and not quick.has_only_a_name("Poster")


def test_a_file_that_is_open_keeps_everything_in_place(tmp_path, monkeypatch):
    folder, project = fill(tmp_path / "2026-12-26_Poster", "a.af"), fill(tmp_path / "Real")

    def refuse(*_a):
        raise PermissionError(13, "in use")
    monkeypatch.setattr(quick.os, "rename", refuse)
    with pytest.raises(OSError):
        quick.move_into(str(folder), str(project))
    assert (folder / "a.af").is_file() and not list(project.iterdir())


@pytest.mark.parametrize("name, category", [("a.af", "Visual"), ("a.als", "Audio"), ("a.3mf", "Physical"), ("a.txt", "Visual")])
def test_the_category_it_most_likely_is(tmp_path, name, category):
    assert quick.category_of(quick.look(str(fill(tmp_path / "2026-12-26_X", name)))) == category
