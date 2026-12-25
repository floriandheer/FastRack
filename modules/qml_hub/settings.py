"""Settings: one page with search, that saves each change at once (SettingsPage.qml). What is on it is in settings_pages.py.

It is open in the hub in place of a tool's page, over it if one is open: Back shows that again as it was. A change is written the
moment it is made, and Undo takes it back as long as the page is open. What the rest of FastRack has to know is told when it closes.
"""
import copy
import os
import threading
from difflib import SequenceMatcher

from PySide6.QtCore import Property, QModelIndex, QObject, Signal, Slot

from shared_logging import get_logger

from .finder import words
from .runtime import RowsModel
from .settings_pages import ICONS, pages, row

logger = get_logger("pipeline")


class Lines(RowsModel):
    """The lines on the page. A line that comes or goes leaves the others, and so the scroll and the keyboard, where they are."""

    def set_rows(self, rows):
        old, new = [r["id"] for r in self.rows], [r["id"] for r in rows]
        for what, i, j, a, b in reversed(SequenceMatcher(None, old, new, autojunk=False).get_opcodes()):
            if what in ("delete", "replace"):
                self.beginRemoveRows(QModelIndex(), i, j - 1)
                del self.rows[i:j]
                self.endRemoveRows()
            if what in ("insert", "replace"):
                self.beginInsertRows(QModelIndex(), i, i + b - a - 1)
                self.rows[i:i] = rows[a:b]
                self.endInsertRows()
        if len(old) != len(new):
            self.countChanged.emit()
        super().set_rows(rows)


class Settings(QObject):
    """The page. Frames (frames.py) shows it in place of a tool's."""
    changed = Signal()                  # the text at the top, the section
    leaving = Signal()                  # another section, or a search: other lines come,
    placed = Signal()                   # and now they are there
    closed = Signal()

    MOST = 50                           # changes that Undo knows

    def __init__(self, hub):
        super().__init__(hub)
        self.hub, self.settings = hub, hub.settings
        self.key, self.gone, self.dirty = "settings", False, False
        self._said, self._undo, self._draft, self.find_ = ("", ""), [], None, ""
        self._known, self.console_until = {}, 0.0      # until when something started in a console may still be busy
        self.rows_ = Lines(("id", "kind", "label", "mark", "color", "cells", "buttons", "hint", "note", "tone"), self, id_key="id")
        self.pages = [p for p in (make(self) for make in pages()) if p.there()]
        self.page = self.pages[0]
        self.draw()

    # ----- for the sections

    def say(self, text, tone="good"):
        self._said = (text, tone)
        self.changed.emit()

    def run(self, work, done):
        """work() on a thread, then done(its result, or what went wrong) here, unless the page is closed by then."""
        def here(result):
            if not self.gone:
                done(result)
                self.draw()

        def there():
            try:
                result = work()
            except Exception as why:
                logger.warning(f"Settings: {why}")
                result = why
            self.hub.root.after(0, here, result)
        threading.Thread(target=there, name="settings-look", daemon=True).start()

    def known(self, key, work):
        """What work() says, looked up on a thread and kept: a drive that is off can take seconds. None as long as it isn't there."""
        if key not in self._known:
            self._known[key] = None
            self.run(work, lambda result: self._known.update({key: result}))
        return self._known[key]

    @staticmethod
    def programs():
        """[(app, where it is, is it installed)] of the catalog. Reads the registry: only for known()."""
        import workstation_apps
        workstation_apps.invalidate_program_cache()
        return [(app, *workstation_apps.probe_app(app)) for app in workstation_apps.load_apps()]

    def forget(self, *names):
        """Look these up again: the first part of their key. None: all."""
        self._known = {k: v for k, v in self._known.items() if names and k[0] not in names}

    def draw(self):
        typed = words(self.find_)
        rows = [] if typed else self.page.shown()
        if typed:
            for page in self.pages:
                found = self._fitting(page, typed)
                if found:
                    rows += [{**row(f"{page.key}/", page.title), "kind": "page"}, *found]
        self.rows_.set_rows(rows)
        self.changed.emit()

    @staticmethod
    def _fitting(page, typed):
        """Its rows with every word, in their own text or in that of the group they are in; with a word of the page's name too."""
        out, head, whole, waiting = [], [], False, None
        name = words(page.title)
        for r in page.shown(True):
            own = words(" ".join((r["label"], r["hint"], r["words"], *(str(c["value"]) for c in r["cells"] if c["kind"] not in ("secret", "check")))))
            if r["kind"] == "head":
                head, waiting = own, r
                whole = all(any(w.startswith(t) for w in head) for t in typed)
                continue
            if whole or all(any(w.startswith(t) for w in own + head + name) for t in typed) and (
                    any(any(w.startswith(t) for w in own + head) for t in typed) or all(any(w.startswith(t) for w in name) for t in typed)):
                if waiting:
                    out.append(waiting)
                    waiting = None
                out.append(r)
        return out

    # ----- what the page does

    def _of(self, id):
        key, _, name = id.partition("/")
        return next(p for p in self.pages if p.key == key), name

    def _change(self, page, what, do):
        """do() changes something of this section: write down how to go back."""
        before = copy.deepcopy(page.state())
        try:
            said = do()
        except (OSError, ValueError) as why:
            page.restore(before, page.state(), save=False)
            self.say(f"Not saved: {why}", "error")
            self.draw()
            return
        if page.state() != before:
            self.dirty = True
            self._undo = [*self._undo[1 - self.MOST:], (what, page, before, copy.deepcopy(page.state()))]
            self.say(f"Saved: {what}")
        elif said:
            self.say(*said) if isinstance(said, tuple) else self.say(said)
        self.draw()

    @Slot(str, str, "QVariant")
    def put(self, id, name, value):
        """This was filled in or chosen."""
        self._draft = None
        page, key = self._of(id)
        row = next((r for r in page.shown(True) if r["id"] == id), None)
        cell = next((c for c in row["cells"] if c["name"] == name), None) if row else None
        if cell is None or cell["value"] == value:
            return
        self._change(page, cell["called"] or row["label"], lambda: page.put(key, name, value))

    @Slot(str, str, str)
    def typed(self, id, name, text):
        """This is being filled in. If the page closes now, it is what you wanted."""
        self._draft = (id, name, text) if id else None

    def _finish(self):
        if self._draft:
            self.put(*self._draft)

    @Slot(str, str)
    def press(self, id, name):
        self._finish()
        page, key = self._of(id)
        row = next((r for r in page.shown(True) if r["id"] == id), None)
        button = next((b for b in row["buttons"] if b["name"] == name), None) if row else None
        if button:
            self._change(page, button["does"] or f"{row['label']}: {button['text'].rstrip(chr(0x2026))}", lambda: page.press(key, name))

    @Slot(str, str)
    def browse(self, id, name):
        from tkinter import filedialog
        self._finish()
        page, _key = self._of(id)
        cell = next(c for r in page.shown(True) if r["id"] == id for c in r["cells"] if c["name"] == name)
        now = cell["value"] or cell["hint"]
        title = cell["called"] or "Choose"
        if cell["kind"] == "color":
            from tkinter import colorchooser
            picked = colorchooser.askcolor(color=cell["value"], title="Choose colour")[1]
            if picked and not self.gone:
                self.put(id, name, picked)
            return
        if cell["kind"] == "folder":
            picked = filedialog.askdirectory(title=title, initialdir=now if os.path.isdir(now) else "")
        else:
            folder = os.path.dirname(now)
            picked = filedialog.askopenfilename(title=title, initialdir=folder if os.path.isdir(folder) else "", filetypes=cell["types"])
        if picked and not self.gone:
            self.put(id, name, os.path.normpath(picked))

    @Slot()
    def undo(self):
        self._draft = None
        if not self._undo:
            return
        what, page, before, after = self._undo.pop()
        try:
            page.restore(before, after)
            self.say(f"Back as it was: {what}")
        except (OSError, ValueError) as why:
            self.say(f"Not saved: {why}", "error")
        self.draw()

    @Slot(str)
    def go_to(self, key):
        self._finish()
        self._turn_to(next((p for p in self.pages if key in (p.key, p.title)), self.page), "")

    def _turn_to(self, page, text):
        self.leaving.emit()
        self.page, self.find_ = page, text
        self.draw()
        self.placed.emit()

    @Slot(str)
    def search(self, text):
        if text != self.find_:
            self._finish()
            self._turn_to(self.page, text)

    @Slot()
    def close(self):
        self.hub.frames.close(self)

    @Slot()
    def more(self):
        self.close()
        self.hub.openSettingsWindow("")

    @Slot()
    def go(self):
        """R does the green button of a tool. Here is none."""

    popOut = go

    # ----- what Frames does with a page

    def refresh(self, quiet=False):
        """You come back to FastRack: what was started from here in a console may be done."""
        if not quiet:
            self.forget()
        for page in self.pages:
            page.look(quiet)
        self.draw()

    def reread(self):
        self._finish()
        self.refresh()
        self.say("Read again", "")

    def shut(self):
        """It closes, however that happens."""
        self._finish()
        self.leaving.emit()             # the list still makes lines below the edge: Qt complains when it goes while it does
        self.gone = True
        for page in self.pages:
            page.leave()
        if self.dirty:
            self.hub.root.after(0, self.hub.settingsChanged)

    file = Property(str, lambda s: "SettingsPage.qml", constant=True)
    rows = Property(QObject, lambda s: s.rows_, constant=True)
    sections = Property("QVariantList", lambda s: [{"key": p.key, "title": p.title, "icon": p.icon} for p in s.pages], constant=True)
    section = Property(str, lambda s: "" if words(s.find_) else s.page.key, notify=changed)
    about = Property(str, lambda s: "" if words(s.find_) else s.page.about, notify=changed)
    finding = Property(str, lambda s: s.find_, notify=changed)
    result = Property(str, lambda s: s._said[0], notify=changed)
    tone = Property(str, lambda s: s._said[1], notify=changed)
    undoes = Property(str, lambda s: s._undo[-1][0] if s._undo else "", notify=changed)
    icons = Property("QVariantList", lambda s: ICONS, constant=True)

