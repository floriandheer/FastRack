"""Notes: where they are, saving them without losing anything, and what the buttons of the box change (shared_notes.py)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import shared_notes as notes  # noqa: E402


def test_a_projects_note_is_next_to_its_details(tmp_path):
    assert notes.project_note_path(tmp_path) == tmp_path / "Project_Notes.txt"
    (tmp_path / "_LIBRARY").mkdir()
    assert notes.project_note_path(tmp_path) == tmp_path / "_LIBRARY" / "Project_Notes.txt"
    (tmp_path / "Project_Notes.txt").write_text("it was here already")
    assert notes.project_note_path(tmp_path) == tmp_path / "Project_Notes.txt"


def test_save_read_and_empty(tmp_path):
    path = tmp_path / "Project_Notes.txt"
    assert notes.read(path) is None
    assert notes.save(path, "one \U0001f600\ntwo\n\n", "") is None
    assert notes.read(path) == "one \U0001f600\ntwo\n"
    assert [p.name for p in tmp_path.iterdir()] == [path.name]
    notes.save(path, " \n", "one \U0001f600\ntwo")
    assert not path.exists()
    notes.save(path, "", "", keep_empty=True)
    assert notes.read(path) == ""
    path.write_bytes("caf\u00e9\r\nx".encode("cp1252"))
    assert notes.read(path) == "caf\u00e9\nx"


def test_what_another_program_wrote_is_kept(tmp_path):
    path = tmp_path / "Project_Notes.txt"
    path.write_text("from the Mac\n")
    aside = notes.save(path, "from the PC", "older")
    assert aside.read_text() == "from the Mac\n" and notes.read(path) == "from the PC\n"
    assert notes.is_project_note(aside.name) and not notes.is_project_note("Project_Details.txt")
    assert notes.save(path, "on", "from the PC") is None


def pressed(text, start, end, kind):
    edits, start, end = notes.toggle(text, start, end, kind)
    text = notes.units(text)
    for at, gone, new in sorted(edits, reverse=True):
        text = text[:at] + new + text[at + gone:]
    return text[:start] + "<" + text[start:end] + ">" + text[end:]


@pytest.mark.parametrize("text, start, end, kind, after", [
    ("a word here", 4, 4, "bold", "a **wo<>rd** here"),                 # the word you are in
    ("a **word** here", 6, 6, "bold", "a wo<>rd here"),
    ("a word here", 2, 6, "italic", "a *<word>* here"),
    ("a **word** here", 4, 8, "italic", "a ***<word>*** here"),
    ("a ***word*** here", 5, 9, "bold", "a *<word>* here"),
    ("a **word** here", 0, 15, "bold", "**<a word here>**"),
    ("**a** b **c**", 2, 11, "bold", "**<a b c>**"),
    ("", 0, 0, "strike", "~~<>~~"),
    ("- one\n- two", 0, 11, "bold", "<- **one**\n- **two>**"),
    ("- one\n- two", 0, 11, "task", "<- [ ] one\n- [ ] two>"),
    ("- [ ] one\n- [x] two", 0, 19, "task", "<one\ntwo>"),
    ("- one", 5, 5, "heading", "# one<>"),
])
def test_the_buttons(text, start, end, kind, after):
    assert pressed(text, start, end, kind) == after


def test_an_emoji_counts_as_two_as_in_qt():
    text = "\U0001f600 word"
    edits, start, end = notes.toggle(text, 3, 7, "bold")
    assert sorted(edits) == [(3, 0, "**"), (7, 0, "**")] and (start, end) == (5, 9)


@pytest.mark.parametrize("line", ["my_file_name_v2", "2*3*4", "** no **", "`**code**`", "a * b * c"])
def test_not_everything_is_a_mark(line):
    assert [s for s in notes.spans(line) if s.kind != "code"] == []


def test_lists_go_on_and_boxes_tick():
    assert notes.enter("- [x] a", 7) == [(7, 0, "\n- [ ] ")]
    assert notes.enter("3. a", 4) == [(4, 0, "\n4. ")]
    assert notes.enter("- a\n- ", 6) == [(4, 2, "")]
    assert notes.enter("abc", 3) is None
    assert notes.tick("- [ ] a", 3) == [(3, 1, "x")] and notes.tick("- [x] a", 2) == [(3, 1, " ")] and notes.tick("- [ ] a", 6) == []


def test_a_note_is_not_a_change_of_the_site(tmp_path):
    import website_family
    (tmp_path / "index.md").write_text("x")
    notes.save(tmp_path / "Project_Notes.txt", "call them")
    assert website_family.newest_source_change(str(tmp_path))[1].endswith("index.md")


def test_a_note_is_not_published(tmp_path):
    from PipelineScript_Web_PublishStatic import WinSCPManager
    manager, login = WinSCPManager.__new__(WinSCPManager), {}
    manager._build_open_command = lambda _cfg: "open"
    assert "Project_Notes" not in manager.build_upload_script(login, str(tmp_path), "/site")
    notes.save(tmp_path / "Project_Notes.txt", "call them")
    assert '-filemask="|Project_Notes*.txt"' in manager.build_upload_script(login, str(tmp_path), "/site")
