"""The fonts of the hub and its tools, on Windows and on a Mac."""
import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase

MAC = sys.platform == "darwin"
TEXT, MONO, EMOJI = "Segoe UI", "Consolas", "Segoe UI Emoji"


def setup(app):
    """Before the first window."""
    global TEXT, MONO, EMOJI
    signs = "Segoe UI Symbol"
    if MAC:
        # It only has coloured emoji of its own. And Tab stops at buttons too, as everywhere else.
        QFontDatabase.addApplicationFont(str(Path(__file__).parents[2] / "assets" / "NotoEmoji.ttf"))
        TEXT, MONO, EMOJI = QFontDatabase.systemFont(QFontDatabase.GeneralFont).family(), "Menlo", "Noto Emoji"
        signs = EMOJI
        app.styleHints().setTabFocusBehavior(Qt.TabFocusAllControls)
    font = QFont(TEXT)
    font.setPixelSize(12)       # a point isn't the same size on both
    app.setFont(font)
    os.environ["QT_DISABLE_EMOJI_SEGMENTER"] = "1"      # signs in a text are flat and in its colour:
    QFont.insertSubstitution(TEXT, signs)               # they come from this font, not the coloured one


def family(name):
    """The font for a window that asks for this one."""
    if name == "Consolas":
        return MONO
    if MAC:
        return EMOJI if "Emoji" in name or "Symbol" in name else TEXT
    return TEXT if name in ("Arial", "Helvetica", "TkDefaultFont", "") else name

