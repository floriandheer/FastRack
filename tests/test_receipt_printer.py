"""Receipt printing: markdown/project rendering and the ESC/POS bytes."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "modules"))

import shared_receipt_printer as rp  # noqa: E402

NOTE = """---
tags: [todo]
---
# Boodschappen
- [ ] Melk **halfvol**
- [x] Brood
	- [ ] child of done
- [ ] Bel [[Jan Peeters|Jan]] over [de offerte](https://example.com) 📅 2026-12-05
    - [ ] subtask
## Later
1. eerste
> [!note] Onthouden
> skiën
---
| a | b |
|---|---|
| 1 | 2 |
"""


def texts(lines):
    return [l.text for l in lines]


def test_tasks_and_inline_cleanup():
    out = texts(rp.render_markdown(NOTE, 48))
    assert "☐ Melk halfvol" in out
    assert "☑ Brood" in out
    assert "  ☐ child of done" in out
    assert "☐ Bel Jan over de offerte due 2026-12-05" in out
    assert "  ☐ subtask" in out
    assert "1. eerste" in out
    assert "| Onthouden" in out and "| skiën" in out
    assert "1 | 2" in out and not any("---|" in t for t in out)
    assert "tags: [todo]" not in out


def test_hide_done_drops_children_too():
    out = texts(rp.render_markdown(NOTE, 48, hide_done=True))
    assert "☑ Brood" not in out
    assert not any("child of done" in t for t in out)
    assert "☐ Melk halfvol" in out


def test_headings_styles_and_wrapping():
    lines = rp.render_markdown("# " + "word " * 12 + "\n- [ ] " + "long " * 15, 48)
    big = [l for l in lines if l.size == rp.BIG]
    assert big and all(len(l.text) <= 24 for l in big)
    task = [l.text for l in lines if l.size == rp.NORMAL and l.text]
    assert task[0].startswith("☐ ") and task[1].startswith("  ") and task[1][2] != " "
    assert all(len(t) <= 48 for t in task)


def test_count_tasks():
    assert rp.count_tasks(NOTE) == {"open": 4, "done": 1}


def test_printable_keeps_accents_drops_emoji():
    assert rp.printable("Skiën 🎿 café") == "Skiën café"


def test_escpos_job_structure():
    r1 = rp.note_receipt(Path("A.md"), text="- [ ] één", columns=48)
    r2 = rp.note_receipt(Path("B.md"), text="x", columns=48)
    data = rp.to_escpos([r1, r2], 48, cut_between=True)
    assert data.startswith(b"\x1b@\x1bt\x10")
    assert data.count(b"\x1dVB\x00") == 2
    assert b"\x1b%\x01A\x1b%\x00 " + "één".encode("cp1252") in data
    assert data.count(b"\x1b&\x03") == 1
    single_cut = rp.to_escpos([r1, r2], 48, cut_between=False)
    assert single_cut.count(b"\x1dVB\x00") == 1


def test_project_receipt():
    project = {"project_name": "Industrial", "client_name": "Klankfabriek", "notes": "- [ ] render"}
    details = "PROJECT SPECIFICATIONS\n======================\nClient: Klankfabriek\n"
    r = rp.project_receipt(project, details, 48, [("Type", "VJ"), ("Order", ""), ("Path", "D:\\x")])
    out = texts(r.lines)
    assert out[0] == "Industrial"
    assert any(t.startswith("Type:") for t in out) and not any(t.startswith("Order:") for t in out)
    heading = next(l for l in r.lines if l.text == "PROJECT SPECIFICATIONS")
    assert heading.bold
    assert "☐ render" in out


def test_settings_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(rp, "settings_path", lambda: tmp_path / "receipt_printer.json")
    assert rp.load_settings()["columns"] == 42
    rp.save_settings({**rp.load_settings(), "printer": "EPSON TM-T70II Receipt", "columns": 999})
    s = rp.load_settings()
    assert s["printer"] == "EPSON TM-T70II Receipt" and s["columns"] == 80


def test_guess_receipt_printer():
    assert rp.guess_receipt_printer(["Microsoft Print to PDF", "EPSON TM-T70II Receipt"]) == \
        "EPSON TM-T70II Receipt"


def test_upside_down_rotates_and_reverses_lines():
    receipt = rp.Receipt("t", [rp.Line("EERSTE"), rp.Line("TWEEDE")])
    normal = rp.to_escpos([receipt])
    flipped = rp.to_escpos([receipt], upside_down=True)
    assert b"\x1b{\x01" not in normal
    assert flipped.startswith(b"\x1b@\x1bt\x10\x1b&") and b"\x1b{\x01" in flipped
    assert flipped.endswith(b"\x1b{\x00")
    assert flipped.index(b"TWEEDE") < flipped.index(b"EERSTE")
    assert normal.index(b"EERSTE") < normal.index(b"TWEEDE")


LISTS = """1. een
1. twee
   - sub
     - subsub
       - deeper
   - [ ] taak
3. drie
   vervolg
10. tien

5. vijf
6) zes
- [-] geannuleerd
- [x] klaar
- los
  - genest

paragraaf
"""


def test_lists_render_like_a_viewer():
    out = texts(rp.render_markdown(LISTS, 42))
    assert out[:3] == ["1. een", "2. twee", "   ◦ sub"]
    assert "     ▪ subsub" in out and "       ▪ deeper" in out
    assert "   ☐ taak" in out
    assert "3. drie" in out and "   vervolg" in out
    assert "4. tien" in out and "5. vijf" in out
    assert "6) zes" in out
    assert "☒ geannuleerd" in out and "☑ klaar" in out
    assert "• los" in out and "  ◦ genest" in out
    assert "paragraaf" in out


def test_glyph_bitmaps_are_12_by_24():
    for ch, (top, art) in rp._GLYPH_ART.items():
        assert all(len(row) == 12 for row in art), ch
        assert top + len(art) <= 24
        assert len(rp._glyph_bitmap(top, art)) == 1 + 12 * 3


def test_print_notes_cli_preview(tmp_path, monkeypatch, capsys):
    """The headless --print path the Obsidian plugin calls."""
    import io
    import PipelineScript_Data_PrintNotes as pn

    monkeypatch.setattr(rp, "settings_path", lambda: tmp_path / "receipt_printer.json")
    vault = tmp_path / "vault"
    (vault / "Inbox").mkdir(parents=True)
    note = vault / "Inbox" / "Lijst.md"
    note.write_text("- [ ] Melk\n- [x] Brood\n", encoding="utf-8")

    assert pn.cli(["--print", str(note), "--vault", str(vault), "--preview", "--hide-done"]) == 0
    out = capsys.readouterr().out
    assert "Lijst" in out and "Inbox" in out and "Melk" in out and "Brood" not in out

    # --stdin prints the editor's text (unsaved edits) under the note's title.
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO("Café ☐\n".encode("utf-8"))))
    assert pn.cli(["--print", str(note), "--stdin", "--preview"]) == 0
    out = capsys.readouterr().out
    assert "Lijst" in out and "Café" in out and "Melk" not in out

    assert pn.cli(["--print", str(tmp_path / "missing.md"), "--preview"]) == 2
