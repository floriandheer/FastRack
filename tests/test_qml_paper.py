"""The pages that print on the receipt printer (qml_hub/paper_tools.py)."""
import json
import os

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from test_qml_frames import finish, fresh, script, windows_tool, words  # noqa: F401 (fresh: a fixture)
from test_qml_hub import Program, clean, env, key, until  # noqa: F401 (fixtures)
from test_qml_hub_more import click, named


@pytest.fixture
def page(env, monkeypatch):
    from qml_hub import paper_tools
    monkeypatch.setattr(paper_tools.rp, "list_printers", lambda: ["Office", "EPSON TM-T70II"])
    monkeypatch.setattr(paper_tools.Paper, "TOO_SOON", 0)

    def open_(tool):
        env.hub.frames.open(windows_tool(monkeypatch, tool))
        frame = env.hub.frames.current
        until(lambda: not frame.busy)
        QTest.qWait(50)
        return frame
    yield open_
    paper_tools.rp.settings_path().unlink(missing_ok=True)


def paper(frame):
    return "\n".join(line["text"] for line in frame.sheet)


def test_notes_from_the_vault(env, page, tmp_path, monkeypatch):
    from qml_hub import paper_tools
    vault = tmp_path / "Vault"
    for i, (name, text) in enumerate({"Groceries": "- [ ] Milk\n- [x] Bread", "Lists/Studio": "- [ ] Cables", "Diary/Monday": "It rained."}.items()):
        path = vault / f"{name}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        os.utime(path, (1000 + i, 1000 + i))
    paper_tools.rp.save_settings({"vault": str(vault)})
    frame = page("print_notes")
    assert [(r["name"], r["about"], r["detail"]) for r in frame.rows.rows] == [("Monday", "Diary", ""), ("Studio", "Lists", "1 open to-do"), ("Groceries", "", "1 open to-do")]
    assert words(env, "toolGo") == "Print" and not frame.can and "Choose a note" in paper(frame) and "TM-T70II" in words(env, "toolSettled")
    key(env, Qt.Key_Slash)
    [key(env, k) for k in (Qt.Key_G, Qt.Key_R, Qt.Key_O, Qt.Key_C)]
    assert [r["name"] for r in frame.rows.rows] == ["Groceries"]
    key(env, Qt.Key_Return)
    key(env, Qt.Key_Space)
    assert words(env, "toolGo") == "Print 1 note" and words(env, "toolAll") == "1 chosen" and "Milk" in paper(frame) and "Bread" not in paper(frame)
    frame.search("")
    frame.tick(str(vault / "Lists/Studio.md"))
    assert words(env, "toolGo") == "Print 2 notes" and "Cables" in paper(frame)
    frame.put("hide_done", False)
    until(lambda: not frame.busy)
    assert "Bread" in paper(frame) and paper_tools.rp.load_settings()["hide_done"] is False
    click(env, named(env, "toolGo"))
    code, told, output = script(Program.started[-1])            # no printer on this computer
    assert code == 1 and "It didn't print" in told["problem"], output
    printed = []
    monkeypatch.setattr(paper_tools.rp, "send_raw", lambda printer, data, name: printed.append((printer, data)))
    import PipelineScript_Data_PrintNotes as tool
    assert tool.run_order([str(vault / "Groceries.md")], str(vault), "EPSON TM-T70II") == 0 and printed[0][0] == "EPSON TM-T70II" and b"Milk" in printed[0][1]


def test_what_you_see_is_the_receipt_that_is_printed(env, page, monkeypatch):
    import receipts
    from qml_hub import paper_tools
    count = []

    class Dice:
        @staticmethod
        def build(columns):
            count.append(1)
            return paper_tools.rp.Receipt("Dice", [paper_tools.rp.Line(f"You threw {len(count)}")] * (900 if len(count) == 3 else 1))
    made = [receipts.ReceiptScript("dice", "Dice", "", "A number", True, Dice), receipts.ReceiptScript("same", "Same", "", "Always one", False, Dice)]
    monkeypatch.setattr(receipts, "discover", lambda reload=False: (made, []))
    frame = page("receipts")
    assert words(env, "toolGo") == "Print 1 receipt" and paper(frame) == "You threw 1" and "cm of paper" in words(env, "toolSays")
    click(env, named(env, "toolAlso-again"))
    assert paper(frame) == "You threw 2"
    frame.put("upside_down", False)
    until(lambda: not frame.busy)
    assert paper(frame) == "You threw 2"
    click(env, named(env, "toolGo"))
    order = json.loads(open(Program.started[-1].command[-1], encoding="utf-8").read())
    assert order["lines"][0]["text"] == "You threw 2" and order["printer"] == "EPSON TM-T70II"
    finish(frame, {"result": "Dice sent to EPSON TM-T70II", "attention": False})
    assert "sent to" in words(env, "toolResult")
    asked = []
    from tkinter import messagebox
    monkeypatch.setattr(messagebox, "askyesno", lambda title, text, **_k: asked.append(text))
    click(env, named(env, "toolAlso-again"))
    before = len(Program.started)
    click(env, named(env, "toolGo"))
    assert "3.9 m" in asked[0] or "m of paper" in asked[0]
    assert len(Program.started) == before
    key(env, Qt.Key_Down)
    key(env, Qt.Key_Space)
    assert [r["on"] for r in frame.rows.rows] == [False, True] and named(env, "toolSheet") is not None
