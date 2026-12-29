"""The Sandbox browser: loose files under <work drive>/_Sandbox with tags, versions and notes."""
import os
import threading

from PySide6.QtCore import Property, QObject, Signal, Slot

import sandbox_notes as notes
import sandbox_versioning as versioning
import shared_notes
from sandbox_listing import GRID_MAX_CARDS, SandboxListing, SandboxViewSettings, kind_style
from sandbox_tag_store import SandboxTagStore
from shared_open_path import open_path, reveal_path
from shared_logging import get_logger

from .panel import button
from .runtime import RowsModel

logger = get_logger("pipeline")


def same(a, b):
    return os.path.normcase(a) == os.path.normcase(b)


class Sandbox(SandboxListing, QObject):
    changed = Signal()          # list, folder or view
    selectionChanged = Signal()
    _found = Signal(int, object)

    def __init__(self, root_path, status, loop):
        super().__init__()
        self.root_path, self._notify, self._loop = root_path, status, loop
        self.tag_store, self.view = SandboxTagStore(), SandboxViewSettings()
        self._rows = RowsModel(("path", "name", "folder", "depth", "open", "version", "tags", "sub", "icon", "tint",
                                "note"), self, id_key="path")
        self._dir, self._open, self._filter, self._matches = root_path, set(), "", None
        self._total, self._token, self._job, self._selected = 0, 0, None, ""
        self.copy_text = lambda _text: None     # set by the hub
        self._target = ""       # the version whose note is open
        self._found.connect(self._accept)

    # ----- rows

    def _row(self, path, is_dir, count=1, depth=0, sub=""):
        icon, tint = kind_style(path, is_dir)
        number = versioning.split_version(os.path.basename(path))[1] if not is_dir else 0
        return {"path": path, "name": os.path.basename(path), "folder": is_dir, "depth": depth,
                "open": path in self._open, "version": f"v{number:03d}" if count > 1 else "",
                "tags": ", ".join(self.tag_store.get_tags(path)), "sub": sub, "icon": icon, "tint": tint,
                "note": not is_dir and notes.has_note(path)}

    @staticmethod
    def _entries(folder):
        """(folders, latest version of each document with its version count), without the note files."""
        try:
            with os.scandir(folder) as found:
                entries = sorted(found, key=lambda e: e.name.lower())
        except OSError:
            return [], []
        dirs = [e.path for e in entries if e.is_dir(follow_symlinks=False)]
        files = notes.hide_notes(e.path for e in entries if not e.is_dir(follow_symlinks=False))
        return dirs, versioning.collapse_to_latest(files)

    def _tree(self, folder, depth=0):
        dirs, files = self._entries(folder)
        for path in dirs:
            yield self._row(path, True, depth=depth)
            if path in self._open:
                yield from self._tree(path, depth + 1)
        for path, count in files:
            yield self._row(path, False, count, depth)

    def refresh(self, force=False):
        if self._filter:
            rows = [self._row(p, False, n, sub="" if same(os.path.dirname(p), self.root_path)
                              else os.path.relpath(os.path.dirname(p), self.root_path)) for p, n in self._matches or []]
        elif self.view.get("view_mode") == "grid":
            if not os.path.isdir(self._dir) or not self._is_inside_root(self._dir):
                self._dir = self.root_path
            dirs, files = self._entries(self._dir)
            rows = [self._row(p, True) for p in dirs] + [self._row(p, False, n) for p, n in files]
        else:
            rows = list(self._tree(self.root_path))
        self._total = len(rows)
        if self.view.get("view_mode") == "grid":
            rows = rows[:GRID_MAX_CARDS]
        self._rows.set_rows(rows, force)
        if self._selected and (not os.path.exists(self._selected)
                               or (self._filter and self._rows.find(self._selected) < 0)):
            self.select("")
        self.changed.emit()
        self.selectionChanged.emit()

    @Slot()
    def reload(self):
        """F5"""
        self._search() if self._filter else self.refresh(force=True)
        self._notify("Sandbox refreshed")

    @Slot(str)
    def setFilter(self, text):
        self._filter = text.strip()
        if self._job is not None:
            self._loop.after_cancel(self._job)
            self._job = None
        if self._filter:
            self._job = self._loop.after(300, self._search)
        else:
            self._token += 1
            self._matches = None
            self.refresh(force=True)

    def _search(self):
        self._job, self._token = None, self._token + 1
        token, needle = self._token, self._filter

        def work():
            try:
                found = self._find_matches(needle)
            except Exception:
                logger.exception("Sandbox search failed")
                found = []
            self._found.emit(token, found)

        threading.Thread(target=work, daemon=True).start()

    @Slot(int, object)
    def _accept(self, token, found):
        if token == self._token:
            self._matches = found
            self.refresh(force=True)

    # ----- moving around

    @Slot(str)
    def select(self, path):
        self._selected = path
        self._target = ""
        if path and os.path.isfile(path):
            versions = versioning.list_versions(path)
            self._target = next((v.path for v in versions if same(v.path, path)), versions[0].path if versions else path)
        self.selectionChanged.emit()

    @Slot(str)
    def activate(self, path):
        """Folder: go into it (grid) or fold it (list). File: open it."""
        if not path:
            return
        if os.path.isdir(path):
            if self.view.get("view_mode") == "grid":
                self.enter(path)
            else:
                self.fold(path, path not in self._open)
        elif open_path(path):
            self._notify(f"Opened: {os.path.basename(path)}")
        else:
            self._notify(f"Failed to open {path}", "error")

    @Slot(str, bool)
    def fold(self, path, is_open):
        (self._open.add if is_open else self._open.discard)(path)
        self.refresh()

    @Slot(str)
    def enter(self, folder):
        self._dir = folder
        self.select("")
        self.refresh(force=True)

    @Slot()
    def up(self):
        if self.view.get("view_mode") != "grid":
            parent = os.path.dirname(self._selected)
            if parent and self._is_inside_root(parent) and not same(parent, self.root_path):
                self.select(parent)
        elif not self._filter and not same(self._dir, self.root_path):
            left, self._dir = self._dir, os.path.dirname(self._dir)
            self.select(left)
            self.refresh(force=True)

    @Slot(str, "QVariant")
    def setView(self, key, value):
        self.view.set(key, value)
        if key == "view_mode":
            # Keep showing the same place in the other view.
            where = os.path.dirname(self._selected) if self._selected else self._dir
            if value == "grid":
                self._dir = where
            else:
                while self._is_inside_root(where) and not same(where, self.root_path):
                    self._open.add(where)
                    where = os.path.dirname(where)
            self.refresh(force=True)
        self.changed.emit()

    @Slot(str)
    def reveal(self, path):
        if path and not reveal_path(path):
            self._notify(f"Could not show {path} in file manager", "error")

    @Slot()
    def openRoot(self):
        if not open_path(self.root_path):
            self._notify("Failed to open file browser", "error")

    # ----- tags, versions, notes

    @Slot(str)
    def saveTags(self, text):
        path = self._selected
        if not path:
            return
        tags = [t.strip() for t in text.split(",")]
        # Tags belong to the document: every version gets the same list.
        targets = ([v.path for v in versioning.list_versions(path)] or [path]) if os.path.isfile(path) else [path]
        self.tag_store.set_tags_bulk(targets, tags)
        self.refresh()
        self._notify(f"Tags saved for {os.path.basename(path)}"
                     + (f" ({len(targets)} versions)" if len(targets) > 1 else ""))

    @Slot()
    def versionUp(self):
        path = self._selected
        if not path or not os.path.isfile(path):
            return
        latest = versioning.latest_version(path)
        try:
            new = versioning.version_up(path)
        except OSError as exc:
            self._notify(f"Version up failed: {exc}", "error")
            return
        tags = self.tag_store.get_tags(latest.path) if latest else []
        if tags:
            self.tag_store.set_tags(new, tags)
        self._search() if self._filter else self.refresh()
        self.select(new)
        self._notify(f"Created {os.path.basename(new)}")

    @Slot(str)
    def openNote(self, version_path):
        self._target = version_path
        self.selectionChanged.emit()

    @Slot(str, str, result=bool)
    @Slot(str, str, str, result=bool)
    def saveNote(self, version_path, text, base=None):
        """False: it could not be saved."""
        if not version_path:
            return False
        had = notes.has_note(version_path)
        try:
            aside = shared_notes.save(notes.note_path(version_path), text, base)
        except OSError as exc:
            self._notify(f"Could not save the note of {os.path.basename(version_path)}: {exc}", "error")
            return False
        if aside:
            self._notify(f"This note was changed somewhere else too. That version is kept as {aside.name}", "warning")
        if had != notes.has_note(version_path):
            self.refresh()              # its sign in the list
        else:
            self.selectionChanged.emit()
        return True

    @Slot(str)
    @Slot(str, bool)
    def do(self, command, _other=False):
        """A button of the panel, by name (see panel.py)."""
        path = self._selected
        if path:
            {"green": lambda: self.activate(path), "open": lambda: self.activate(path), "folder": lambda: self.reveal(path),
             "version": self.versionUp, "copy": lambda: self.copy_text(path)}[command]()

    @staticmethod
    def _buttons(is_dir, following):
        """green, usual and more: see panel.py."""
        first = button("open", "Open", "\u25b6", "Go into this folder" if is_dir else "Open it in its own program")
        folder = button("folder", "Open folder", "\U0001f4c2", "Show it in Explorer (Ctrl+E)")
        version = [] if is_dir else [button("version", f"Version up \u2192 {following}", "\u2795", "Copy it to the next number and go on with that one")]
        return {"green": first, "usual": [{**b, "icon": ""} for b in (folder, *version)],
                "more": [first, folder, *version, button("copy", "Copy path", "\U0001f4cb", "", apart=True)]}

    # ----- properties

    @Property("QVariantMap", notify=selectionChanged)
    def details(self):
        path = self._selected
        if not path:
            return {}
        versions = versioning.list_versions(path) if os.path.isfile(path) else []
        target, following = self._target, f"v{versions[0].number + 1 if versions else 2:03d}"
        return {**self._buttons(os.path.isdir(path), following), "path": path, "name": os.path.basename(path), "folder": os.path.isdir(path),
                "tags": ", ".join(self.tag_store.get_tags(path)),
                "versions": [{"path": v.path, "label": v.label + ("  (latest)" if v.is_latest else ""),
                              "when": v.modified.strftime("%Y-%m-%d %H:%M"), "size": self._fmt_size(v.size),
                              "note": notes.has_note(v.path), "current": same(v.path, target)} for v in versions],
                "target": target,
                "noteTitle": f"Note for v{versioning.split_version(os.path.basename(target))[1]:03d}" if target else "",
                "note": notes.read_note(target) if target else "",
                "noteFile": notes.note_path(target) if target and notes.has_note(target) else ""}

    @Property("QVariantList", notify=selectionChanged)
    def knownTags(self):
        counts = self.tag_store.all_tags(by_document=True)
        return [{"tag": t, "count": counts[t]} for t in sorted(counts, key=lambda t: (-counts[t], t.lower()))[:20]]

    @Property("QVariantList", notify=changed)
    def crumbs(self):
        out, here = [], self._dir
        while not same(here, self.root_path):
            out.insert(0, {"name": os.path.basename(here), "path": here})
            here = os.path.dirname(here)
        return [{"name": "Sandbox", "path": self.root_path}] + out

    @Property(str, notify=changed)
    def countText(self):
        n = self._total
        text = f"{n} match{'' if n == 1 else 'es'}" if self._filter else f"{n} item{'' if n == 1 else 's'}"
        if n > len(self._rows.rows):
            text = f"first {len(self._rows.rows)} of {text}: use the filter to narrow down"
        return text

    rows = Property(QObject, lambda s: s._rows, constant=True)
    selected = Property(str, lambda s: s._selected, notify=selectionChanged)
    filtering = Property(bool, lambda s: bool(s._filter), notify=changed)
    missing = Property(bool, lambda s: not os.path.isdir(s.root_path), notify=changed)
    root = Property(str, lambda s: s.root_path, constant=True)
    gridView = Property(bool, lambda s: s.view.get("view_mode") == "grid", notify=changed)
    gridScale = Property(int, lambda s: int(s.view.get("grid_scale")), notify=changed)
    listScale = Property(int, lambda s: int(s.view.get("list_scale")), notify=changed)
