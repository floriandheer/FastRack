"""The rules of docs/UI.md that can be read in the QML files: colours and sizes from Theme.qml and the page, and the words.

Not for Tk*.qml, which draw what tkqt.py says for the windows that are still the old ones.
"""
import re
from pathlib import Path

import pytest

QML = Path(__file__).resolve().parents[1] / "modules" / "qml_hub" / "qml"
FILES = sorted(QML.glob("*.qml"))
OWN = [f for f in FILES if not f.name.startswith("Tk")]

SIZES = {11, 12, 13, 18, 22}        # hints, what belongs to the text, text, the title of a panel or form, the title of a page
OTHER_SIZES = {"Main.qml": {20}, "MonitorSign.qml": {72}}     # the name in the header, and what you read from your chair. One that `unit` makes larger follows a slider: not counted
NAMED = "white|black|red|green|blue|gr[ae]y|yellow|orange|purple|pink|brown"
NOT_THESE = {"Rescan": "Refresh", "Reload": "Refresh", "Show in Folder": "Open folder", "Local Folder": "Open folder",
             "Configure": "Settings", "Options": "Settings", "Save Settings": "Save", "Apply": "Save", "Exit": "Close",
             "Abort": "Stop", "Run": "what it does", "Start": "what it does", "Execute": "what it does", "Process": "what it does"}
FULLSCREEN_EXIT = ("Main.qml", "Exit")      # it closes all of FastRack, where the window has no X


def code(file):
    """Its lines, without comments, with their numbers."""
    for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
        yield number, re.sub(r"(?<!:)//.*", "", line)


@pytest.mark.parametrize("file", FILES, ids=lambda f: f.name)
def test_colours_come_from_the_theme(file):
    if file.name == "Theme.qml":
        return
    wrong = [f"{file.name}:{n}: {found}" for n, line in code(file)
             for found in re.findall(rf'"#[0-9a-fA-F]{{3,8}}"|\b\w*(?:[cC]olor|ink|Ink|base): [^;]*"(?:{NAMED})"|Qt\.(?:rgba|hsla|hsva)\(', line)]
    assert not wrong, f"write these in Theme.qml, for dark and light mode: {wrong}"


@pytest.mark.parametrize("file", OWN, ids=lambda f: f.name)
def test_text_has_one_of_the_sizes(file):
    allowed = SIZES | OTHER_SIZES.get(file.name, set())
    wrong = [f"{file.name}:{n}: {size}" for n, line in code(file)
             for size, scaled in re.findall(r"pixelSize: ?([\d.]+)( \* )?", line) if not scaled and float(size) not in allowed]
    assert not wrong, f"text is {sorted(allowed)}: {wrong}"


@pytest.mark.parametrize("file", OWN, ids=lambda f: f.name)
def test_buttons_use_the_words(file):
    wrong = []
    for n, line in code(file):
        for text in re.findall(r'\btext: "((?:[^"\\]|\\.)*)"', line):
            if text in NOT_THESE and (file.name, text) != FULLSCREEN_EXIT:
                wrong.append(f"{file.name}:{n}: {text!r}, say {NOT_THESE[text]!r}")
            if text.endswith("..."):
                wrong.append(f"{file.name}:{n}: {text!r} ends with three dots, not with \\u2026")
    assert not wrong, wrong


def test_the_green_button_is_the_panels():
    """Green is one thing to do. What a page has besides its panel is grey, except the last button of a form or question."""
    may = {"PanelButtons.qml", "NewProject.qml", "FormDialog.qml", "Question.qml", "JobPanel.qml", "ToolFrame.qml", "GlancePage.qml", "Theme.qml"}
    assert [f.name for f in OWN if f.name not in may and any("Theme.green" in line for _n, line in code(f))] == []
