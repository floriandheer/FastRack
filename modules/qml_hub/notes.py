"""The box for notes (NoteBox.qml): fat and cursive while you type, and what its buttons do. The marks are in shared_notes.py."""
import os
import sys
import threading
import webbrowser

from PySide6.QtCore import QObject, QPointF, Qt, Signal, Slot
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PySide6.QtQuick import QQuickTextDocument
from PySide6.QtWidgets import QApplication

import shared_nas
import shared_notes
from shared_open_path import open_path, reveal_path


class NoteStyle(QSyntaxHighlighter):
    """Draws the marks of one box. They only show on the line you are in, as in Obsidian; the text itself keeps them."""

    def __init__(self, document):
        super().__init__(document)
        self._line, self._size = -1, 13
        self._faint, self._accent = QColor(), QColor()

    @Slot("QColor", "QColor", int)
    def paint(self, faint, accent, size):
        self._faint, self._accent, self._size = faint, accent, size
        self.rehighlight()

    @Slot(int)
    def lineOf(self, position):
        """The cursor is there; -1: not in the box."""
        block = self.document().findBlock(position) if position >= 0 else None
        line = block.blockNumber() if block is not None and block.isValid() else -1
        if line == self._line:
            return
        before, self._line = self._line, line
        for number in (before, line):
            block = self.document().findBlockByNumber(number)
            if number >= 0 and block.isValid():
                self.rehighlightBlock(block)

    def highlightBlock(self, text):
        line = shared_notes.units(text)
        looks = [set() for _ in line]
        for span in shared_notes.spans(line):
            for i in range(span.start, span.end):
                looks[i].add(span.kind if span.inner <= i < span.inner_end else "mark")
        prefix, kind = shared_notes.PREFIX.match(line), shared_notes.line_kind(line)
        for i in range(prefix.end(1), prefix.end()):
            looks[i] = {"mark"} if kind == "heading" else {"point"}
        for i in range(prefix.end(), len(line)):
            if kind in ("heading", "done"):
                looks[i].add(kind)
        start = 0
        for i in range(1, len(line) + 1):
            if i == len(line) or looks[i] != looks[start]:
                if looks[start]:
                    self.setFormat(start, i - start, self._format(looks[start], line[start:i]))
                start = i

    def _format(self, look, text):
        out, font = QTextCharFormat(), QFont(self.document().defaultFont())
        if "mark" in look:
            out.setForeground(self._faint)
            if self.currentBlock().blockNumber() != self._line:
                font.setPixelSize(1)            # and no wider than nothing: the address of a link is long
                font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -QFontMetricsF(font).horizontalAdvance(text) / len(text))
                out.setForeground(QColor(0, 0, 0, 0))
                out.setFont(font)
                return out
        font.setPixelSize(self._size + 3 if "heading" in look else self._size)
        font.setBold(bool(look & {"bold", "heading", "point"}))
        font.setItalic("italic" in look)
        font.setStrikeOut(bool(look & {"strike", "done"}))
        font.setUnderline("link" in look)
        out.setFont(font)
        if "done" in look:
            out.setForeground(self._faint)
        elif look & {"point", "code", "link"}:
            out.setForeground(self._accent)
        return out

    # ----- what you do. Each gives [start, end] of the new selection, or [] when nothing changed

    def _do(self, edits):
        cursor = QTextCursor(self.document())
        cursor.beginEditBlock()             # one step for undo
        for at, gone, new in sorted(edits, reverse=True):
            cursor.setPosition(at)
            cursor.setPosition(at + gone, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(new)
        cursor.endEditBlock()

    @Slot(str, int, int, result="QVariantList")
    def toggle(self, kind, start, end):
        edits, start, end = shared_notes.toggle(self.document().toPlainText(), start, end, kind)
        self._do(edits)
        return [start, end]

    @Slot(int, result="QVariantList")
    def enter(self, position):
        edits = shared_notes.enter(self.document().toPlainText(), position)
        if edits is None:
            return []
        self._do(edits)
        at, gone, new = edits[0]
        return [at + len(new)] * 2

    @Slot(int, result=bool)
    def tick(self, position):
        edits = shared_notes.tick(self.document().toPlainText(), position)
        self._do(edits)
        return bool(edits)

    @Slot(float, float, result="QVariantList")
    def linkAt(self, x, y):
        """The link drawn there, for openLink(), or []. Next to a line's last word is not on it."""
        document = self.document()          # PySide drops the layout when nothing holds its document
        position = document.documentLayout().hitTest(QPointF(x, y), Qt.HitTestAccuracy.ExactHit)
        return shared_notes.link_at(document.toPlainText(), position) if position >= 0 else []

    @Slot(int, int, result="QVariantList")
    def at(self, start, end):
        return shared_notes.at(self.document().toPlainText(), start, end)


def find_folder(address, tail=""):
    """(how to open it, what): "folder", "file", "nas", or "" when it isn't there. Can take seconds when a drive is off."""
    if address.startswith("\\\\"):
        host = address[2:].split("\\")[0]
        try:
            there = shared_nas.find_folder(host)            # with a short limit, which looking for the folder itself has not
            if there is None:
                return "", address
            if sys.platform != "win32":
                return "nas", shared_nas.find_folder(address)
        except ValueError:
            return "", address
        if not address[2 + len(host):].strip("\\"):
            return "nas", there
    for path in shared_notes.paths(address, tail):
        path = os.path.expanduser(path)
        if os.path.isdir(path):
            return "folder", path
        if os.path.exists(path):
            return "file", path
    return "", address


class Notes(QObject):
    flush = Signal()            # save what is being typed now: something is about to happen to its file
    asked = Signal()            # put the keyboard in the box
    _found = Signal(str, str)   # from the thread that looked for a folder

    def __init__(self, status, parent=None):
        super().__init__(parent)
        self._status = status
        self._found.connect(self._open_folder)

    @Slot(QQuickTextDocument, result=QObject)
    def style(self, document):
        return NoteStyle(document.textDocument())

    @Slot(str, str)
    def openLink(self, address, tail):
        """In the browser, the mail program, or Explorer or Finder."""
        if shared_notes.is_folder(address):
            threading.Thread(target=lambda: self._found.emit(*find_folder(address, tail)), name="note-folder", daemon=True).start()
            return
        try:
            opened = webbrowser.open(address)
        except (webbrowser.Error, OSError):
            opened = False
        if not opened:
            self._status(f"Could not open {address}", "error")

    @Slot(str, str)
    def _open_folder(self, how, path):
        """A file is only shown in its folder: a click in a note never starts a program."""
        if how == "nas":
            shared_nas.open_folder(path)
        elif not how or not (open_path if how == "folder" else reveal_path)(path):
            self._status(f"{path} can't be reached from this computer", "error")

    @Slot(str)
    def rescue(self, text):
        """It could not be saved, and the box goes on to something else."""
        QApplication.clipboard().setText(text)
        self._status("That note could not be saved. Its text is on the clipboard: paste it somewhere safe", "error")
