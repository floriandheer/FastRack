"""Per-version notes: sidecar naming, hiding, and finding a document by its note."""

import sys
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

import sandbox_notes as notes  # noqa: E402
from sandbox_listing import SandboxListing  # noqa: E402


def _touch(path: Path, text: str = "x") -> str:
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_note_sits_next_to_the_document_with_a_note_suffix(tmp_path):
    doc = str(tmp_path / "report_v002.docx")
    assert Path(notes.note_path(doc)).name == "report_v002.note.txt"
    assert Path(notes.note_path(str(tmp_path / "essay.odt"))).name == "essay.note.txt"
    assert notes.is_note_file("report_v002.note.txt") and not notes.is_note_file("report.txt")


def test_write_read_and_remove_when_emptied(tmp_path):
    doc = _touch(tmp_path / "a.docx")
    assert notes.read_note(doc) == "" and not notes.has_note(doc)
    assert notes.write_note(doc, "second draft\nfix intro\n\n") is True
    assert notes.has_note(doc) and notes.read_note(doc) == "second draft\nfix intro\n"
    assert (tmp_path / "a.note.txt").exists()
    assert notes.write_note(doc, "   \n") is False
    assert not (tmp_path / "a.note.txt").exists()
    assert notes.write_note(doc, "") is False        # nothing to remove is fine


def test_each_version_has_its_own_note(tmp_path):
    v1, v2 = _touch(tmp_path / "a.docx"), _touch(tmp_path / "a_v002.docx")
    notes.write_note(v1, "first")
    notes.write_note(v2, "second")
    assert notes.read_note(v1) == "first\n" and notes.read_note(v2) == "second\n"


def test_hide_notes_keeps_documents_and_orphans(tmp_path):
    doc = _touch(tmp_path / "a.docx")
    txt = _touch(tmp_path / "plain.txt")
    own = _touch(tmp_path / "a.note.txt")
    orphan = _touch(tmp_path / "gone.note.txt")        # its document was deleted
    assert notes.hide_notes([doc, txt, own, orphan]) == [doc, txt, orphan]


def test_a_txt_document_and_its_note_do_not_get_confused(tmp_path):
    doc = _touch(tmp_path / "log.txt")
    note = _touch(tmp_path / "log.note.txt")
    assert notes.hide_notes([doc, note]) == [doc]


# ---- finding them in the Sandbox -------------------------------------------------------------------------------------------------

def _found(root, text):
    box = SandboxListing()
    box.root_path, box.tag_store = str(root), SimpleNamespace(get_tags=lambda _path: [])
    return [Path(path).name for path, _depth in box._find_matches(text)]


def test_filter_finds_a_document_by_its_note_text(tmp_path):
    notes.write_note(_touch(tmp_path / "essay_v002.odt"), "sent to the publisher")
    _touch(tmp_path / "other.odt")
    assert _found(tmp_path, "publisher") == ["essay_v002.odt"]


def test_filter_finds_a_name_with_an_accent_as_a_keyboard_types_it(tmp_path):
    _touch(tmp_path / "Cafe\u0301.odt")       # as Finder and Syncthing write it on a Mac
    assert _found(tmp_path, "caf\u00e9") == ["Cafe\u0301.odt"]
