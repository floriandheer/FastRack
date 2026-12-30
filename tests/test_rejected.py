"""The photos you rejected in darktable, and deleting them (shared_rejected.py, PipelineScript_Photo_DeleteRejected.py)."""
import logging
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import PipelineScript_Photo_DeleteRejected as tool  # noqa: E402
from shared_rejected import find_rejected  # noqa: E402

XMP = """<?xml version="1.0" encoding="UTF-8"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><rdf:Description rdf:about=""
    xmlns:xmp="http://ns.adobe.com/xap/1.0/"
   xmp:Rating="%d"
   darktable:xmp_version="5"/></rdf:RDF></x:xmpmeta>"""


def shoot(folder, *names, **stars):
    """Pictures, and stars given in darktable: RAW__A_dot_NEF=-1."""
    for name in (*names, *(n.replace("__", "/").replace("_dot_", ".") for n in stars)):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("x")
    for name, given in stars.items():
        Path(folder / (name.replace("__", "/").replace("_dot_", ".") + ".xmp")).write_text(XMP % given)


def there(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


@pytest.fixture
def bin_(monkeypatch):
    """What can't be moved is in here."""
    stuck = set()

    def to_trash(paths, progress=None):
        for path in paths:
            if os.path.basename(path) not in stuck:
                os.remove(path)
        return [(p, "open") for p in paths if os.path.exists(p)]
    monkeypatch.setattr(tool, "to_trash", to_trash)
    return stuck


@pytest.fixture
def said(monkeypatch):
    told = []
    monkeypatch.setattr(tool.shared_job, "result", lambda text, attention=False: told.append((text, attention)))
    return told


def test_both_files_and_their_sidecars_go(tmp_path, bin_, said):
    shoot(tmp_path, "B.JPG", "B.tif", "C.JPG", "_export/A.jpg", "_export/B.jpg", "B.aff",
          A_dot_JPG=-1, A_dot_RW2=-1, RAW__B_dot_NEF=-1, RAW__C_dot_NEF=1, D_dot_JPG=0, Birds__E_dot_NEF=-1)
    assert [os.path.basename(s.key) for s in find_rejected(str(tmp_path))] == ["e", "a", "b"]
    assert tool.run_order({"folder": str(tmp_path), "shots": None}) == 0
    assert there(tmp_path) == ["B.aff", "C.JPG", "D.JPG", "D.JPG.xmp", "RAW/C.NEF", "RAW/C.NEF.xmp", "_export/A.jpg", "_export/B.jpg"]
    assert said == [(f"3 rejected photos moved to the {tool.BIN}", False)]


def test_what_you_may_want_to_keep_is_left_alone(tmp_path, bin_, said):
    shoot(tmp_path, A_dot_JPG=-1, A_dot_NEF=4, B_dot_JPG=-1, B_dot_NEF=-1, C_dot_JPG=-1, C_dot_NEF=1)
    (tmp_path / "B_01.NEF.xmp").write_text(XMP % 3)             # a duplicate in darktable
    keep = {os.path.basename(s.key): s.keep for s in find_rejected(str(tmp_path))}
    assert "4 stars" in keep["a"] and keep["b"] and keep["c"] == ""
    assert tool.run_order({"folder": str(tmp_path), "shots": None}) == 0
    assert "A.NEF" in there(tmp_path) and "B.JPG" in there(tmp_path) and "C.NEF" not in there(tmp_path)
    assert "2 left alone" in said[0][0] and said[0][1]


def test_names_that_look_like_duplicates(tmp_path):
    shoot(tmp_path, IMG_1_dot_NEF=1, IMG_1_01_dot_NEF=-1)       # two photos, not one with a duplicate
    assert [(os.path.basename(s.key), s.keep) for s in find_rejected(str(tmp_path))] == [("img_1_01", "")]


def test_a_changed_mind_and_an_unreadable_folder(tmp_path, bin_, said):
    shoot(tmp_path, A_dot_NEF=-1, B_dot_NEF=-1)
    chosen = [s.key for s in find_rejected(str(tmp_path))]
    (tmp_path / "A.NEF.xmp").write_text(XMP % 5 + "\n")
    assert tool.run_order({"folder": str(tmp_path), "shots": chosen}) == 0
    assert there(tmp_path) == ["A.NEF", "A.NEF.xmp"] and "1 left alone" in said[0][0]
    assert tool.run_order({"folder": str(tmp_path / "gone"), "shots": None}) == 1


def test_one_that_is_open_is_still_rejected_next_time(tmp_path, bin_):
    shoot(tmp_path, "A.JPG", RAW__A_dot_NEF=-1)
    bin_.add("A.JPG")
    left = tool.delete(find_rejected(str(tmp_path)), logging.getLogger("test"))
    assert len(left) == 1 and there(tmp_path) == ["A.JPG", "RAW/A.NEF", "RAW/A.NEF.xmp"]
    bin_.clear()
    assert tool.delete(find_rejected(str(tmp_path)), logging.getLogger("test")) == {} and there(tmp_path) == []
