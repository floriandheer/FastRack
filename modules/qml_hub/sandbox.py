"""The Sandbox: quick projects (quick_projects.py) and loose files under <work drive>/_Sandbox, with tags, versions and notes."""
import os
import threading
from tkinter import filedialog

from PySide6.QtCore import Property, QObject, QStandardPaths, QUrl, Signal, Slot

import quick_projects as quick
import sandbox_notes as notes
import sandbox_versioning as versioning
import shared_notes
from project_paths import composed, path_key
from sandbox_listing import GRID_MAX_CARDS, SandboxListing, SandboxViewSettings, kind_style
from sandbox_tag_store import SandboxTagStore
from shared_open_path import open_path, reveal_path
from shared_logging import get_logger
from shared_trash import BIN, TrashError, to_trash

from .panel import button
from .runtime import RowsModel

logger = get_logger("pipeline")
QUICK, REAL, LOOSE = "QUICK PROJECTS", "PROJECTS", "FILES AND FOLDERS"       # the headings of the list
GENERAL = ""             # the sandbox that is of no category


def same(a, b):
    return os.path.normcase(a) == os.path.normcase(b)


class Sandbox(SandboxListing, QObject):
    changed = Signal()          # list, folder or view
    selectionChanged = Signal()
    brought = Signal()          # the files of a quick project are in its real one
    _found = Signal(int, object)
    nameAsked = Signal()        # a new quick project: the page gives its field the keys
    _looked = Signal(object)
    _finished = Signal(object)

    def __init__(self, places, projects, status, loop):
        """places(): [(category key or GENERAL, name, folder)], the general one first. projects(): {folder: project} of the projects
        in a sandbox, by path_of()."""
        super().__init__()
        self._places, self._projects, self._notify, self._loop = places, projects, status, loop
        self._place, self._real, self._counts = GENERAL, {}, {}
        self.root_path = root_path = places()[0][2]
        self.tag_store, self.view = SandboxTagStore(), SandboxViewSettings()
        self._rows = RowsModel(("path", "name", "folder", "depth", "open", "version", "tags", "sub", "icon", "tint",
                                "note", "quick", "about", "doing", "old", "part"), self, id_key="path")
        self._dir, self._open, self._filter, self._matches = root_path, set(), "", None
        self._total, self._token, self._job, self._selected = 0, 0, None, ""
        self.copy_text = lambda _text: None     # set by the hub
        self.flush_notes = lambda: None         # this too: saves the note that is being typed
        self._target = ""       # the version whose note is open
        self._found.connect(self._accept)
        self._infos, self._looking, self._look_again = {}, False, False     # {quick project: quick.Info}
        self.asking = False                             # the page isn't there yet: it asks for this when it opens
        self._picked_in = ""                            # where the last folder was chosen
        # Set by the hub: a question, the form of a real project, to which sandbox, and a project in its category.
        self.ask = self.make_real = self.ask_where = self.show_project = None
        self._looked.connect(self._know)
        self._finished.connect(lambda then: then())

    # ----- rows

    def _row(self, path, is_dir, count=1, depth=0, sub="", part=""):
        project = self._project_of(path) if is_dir and not depth else None
        info = self._infos.get(path, quick.Info()) if project or is_dir and self._is_quick(path) else None
        icon, tint = kind_style(path, is_dir) if info is None or not info.newest else kind_style(info.work_file or info.newest, False)
        number = versioning.split_version(os.path.basename(path))[1] if not is_dir else 0
        return {"path": path, "name": project.get("project_name") or quick.title(path) if project else os.path.basename(path) if info is None else quick.title(path), "folder": is_dir, "depth": depth,
                "open": path in self._open, "version": f"v{number:03d}" if count > 1 else "",
                "tags": ", ".join(self.tag_store.get_tags(path)), "sub": sub, "icon": icon, "tint": tint,
                "note": not is_dir and notes.has_note(path), "part": part, **self._about(info, project)}

    @staticmethod
    def _about(info, project=None):
        """What a quick project says besides its name, or a real one that is in this sandbox."""
        if info is None:
            return {"quick": False, "about": "", "doing": "", "old": False}
        files = "empty" if not info.files else f"{info.files}{'+' if info.more else ''} file{'' if info.files == 1 else 's'}"
        if project:
            files = project.get("client_name") or files
        old = not project and quick.is_old(info)
        return {"quick": True, "old": old, "about": f"{files} \u00b7 {quick.when_text(info.changed)}" if info.changed else "",
                "doing": "Not touched for a month: throw it away?" if old else os.path.basename(info.work_file)}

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

    def _quick(self):
        """The quick projects, the one you worked on last first."""
        return self._last_first(self._is_quick)

    def _in_store(self):
        """The real projects in this sandbox, in the same order."""
        return self._last_first(self._project_of)

    def _last_first(self, wanted):
        found = [p for p in self._entries(self.root_path)[0] if wanted(p)]
        return sorted(found, key=lambda p: (-self._changed(p), quick.title(p).lower()))

    def _changed(self, path):
        """Of one that hasn't been read yet: the day in its name."""
        return self._infos[path].changed if path in self._infos else quick.made(path)

    def _branch(self, path, depth, part):
        yield self._row(path, True, depth=depth, part=part)
        if path in self._open:
            yield from self._tree(path, depth + 1, part)

    def _tree(self, folder, depth=0, part=LOOSE):
        dirs, files = self._entries(folder)
        for path in dirs:
            if depth or not (self._is_quick(path) or self._project_of(path)):
                yield from self._branch(path, depth, part)
        for path, count in files:
            yield self._row(path, False, count, depth, part=part)

    def refresh(self, force=False, look=True):
        self._real = self._projects()
        if self._filter:
            wanted = composed(self._filter).lower()
            rows = [self._row(p, True) for p in self._quick() + self._in_store() if wanted in composed(os.path.basename(p)).lower()
                    or any(wanted in t.lower() for t in self.tag_store.get_tags(p))]
            rows += [self._row(p, False, n, sub="" if same(os.path.dirname(p), self.root_path)
                              else os.path.relpath(os.path.dirname(p), self.root_path)) for p, n in self._matches or []]
        elif self.view.get("view_mode") == "grid":
            if not os.path.isdir(self._dir) or not self._is_inside_root(self._dir):
                self._dir = self.root_path
            dirs, files = self._entries(self._dir)
            if same(self._dir, self.root_path):
                first = self._quick() + self._in_store()
                dirs = first + [p for p in dirs if p not in first]
            rows = [self._row(p, True) for p in dirs] + [self._row(p, False, n) for p, n in files]
        else:
            rows = [row for part, paths in ((QUICK, self._quick()), (REAL, self._in_store())) for path in paths for row in self._branch(path, 0, part)]
            rows += self._tree(self.root_path)
        self._total = len(rows)
        if self.view.get("view_mode") == "grid":
            rows = rows[:GRID_MAX_CARDS]
        self._rows.set_rows(rows, force)
        if self._selected and (not os.path.exists(self._selected)
                               or (self._filter and self._rows.find(self._selected) < 0)):
            self.select("")
        self.changed.emit()
        self.selectionChanged.emit()
        if look:
            self._look()

    def _look(self):
        """Read what is in the quick projects, on a thread."""
        if self._looking:
            self._look_again = True
            return
        paths, places, self._looking, self._look_again = self._quick() + self._in_store(), self._places(), True, False

        def work():
            found, counts = {}, {}
            try:
                for key, _name, folder in places:
                    counts[key] = quick.count(folder)
                for path in paths:
                    found[path] = quick.look(path)
            except Exception:
                logger.exception("Sandbox: could not read the quick projects")
            self._looked.emit((found, counts))

        threading.Thread(target=work, daemon=True).start()

    @Slot(object)
    def _know(self, seen):
        infos, counts = seen
        self._looking, old, self._infos = False, (self._infos, self._counts), {**self._infos, **infos}
        self._counts = counts
        if (self._infos, counts) != old:
            self.refresh(look=False)
        if self._look_again:
            self._look()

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
        if os.path.isdir(path) and (self._is_quick(path) or self._project_of(path)):
            self._open_folder(path)
        elif os.path.isdir(path):
            if self.view.get("view_mode") == "grid":
                self.enter(path)
            else:
                self.fold(path, path not in self._open)
        elif open_path(path):
            self._notify(f"Opened: {os.path.basename(path)}")
        else:
            self._notify(f"Failed to open {path}", "error")

    def _open_folder(self, path):
        if open_path(path):
            self._notify(f"Opened: {quick.title(path)}")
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

    # ----- the general sandbox and those of the categories

    def _is_quick(self, path):
        return (quick.is_quick(self.root_path, path) and not self._project_of(path)
                and (self._place == GENERAL or quick.has_only_a_name(os.path.basename(path))))

    @staticmethod
    def path_of(path):
        return path_key(os.path.normcase(os.path.abspath(path)))

    def _project_of(self, path):
        return self._real.get(self.path_of(path))

    @Slot(str)
    def setPlace(self, key):
        """The sandbox of this category, or the general one."""
        found = next((p for p in self._places() if p[0] == key), None)
        if found is None or key == self._place and same(found[2], self.root_path):
            return
        self._place, self.root_path = key, found[2]
        self._dir = self.root_path
        self.select("")
        self._search() if self._filter else self.refresh(force=True)

    def show_in(self, key, project=None):
        """From a page: that sandbox, on this project if it is in there."""
        self.setPlace(key)
        self._real = self._projects()
        path = next((p for p in self._in_store() if self._project_of(p)["id"] == project["id"]), "") if project else ""
        if path:
            self.select(path)

    def _move_to(self, path):
        key = self.ask_where(path, self._place, self._infos.get(path) or quick.look(path))
        place = next((p for p in self._places() if p[0] == key), None)
        if place is None or key == self._place:
            return
        name, start = quick.title(path), self._place

        def done(result):
            moved, why = result
            if not moved:
                self._notify(f"{name} is still where it was: {why}", "error")
                self.refresh()
                return
            self.tag_store.moved(path, moved)
            self._infos.pop(path, None)
            self._open.discard(path)
            # Unless you went on with something else. Nothing is selected when the list was read just after the move.
            if self._place == start and (not self._selected or same(self._selected, path)):
                self.setPlace(key)
                self._show(moved)
            else:
                self.refresh()
            self._notify(f"{name} is in the {place[1]} sandbox", "success")
        self._work(lambda: self._try(lambda: quick.move_to(path, place[2])), done)

    @staticmethod
    def _try(move):
        """(where it is now, "") or ("", why it isn't)."""
        try:
            return move(), ""
        except OSError as exc:
            return "", f"{exc.strerror or exc}. Is one of its files open?"

    # ----- quick projects

    def new_quick(self):
        """The field for its name, also when the page still has to open."""
        self.asking = True
        self.nameAsked.emit()

    @Slot(result=bool)
    def wasAsked(self):
        asked, self.asking = self.asking, False
        return asked

    @Slot(str, "QVariantList", result=bool)
    def create(self, name, files):
        """A new one, with copies of the files dropped on the page. False: the name has to be another."""
        if not quick.clean(name):
            self._notify("Give the quick project a name", "error")
            return False
        path = quick.folder_for(self.root_path, name)
        if os.path.isdir(path) and not files:
            self._show(path)
            self._notify(f"{quick.title(path)} is there already")
            return True
        path = quick.free(path)
        try:
            os.makedirs(path)
        except OSError as exc:
            self._notify(f"Could not make the folder: {exc}", "error")
            return False
        self._show(path)
        self._notify(f"Quick project: {quick.title(path)}", "success")
        if files:
            self._copy(files, path)
        return True

    def _show(self, path):
        """In the list, whatever was in front, and selected."""
        self._dir = self.root_path
        self.select(path)
        self.refresh(force=True)

    def _copy(self, files, folder):
        self._notify(f"Copying {len(files)} to {quick.title(folder)}\u2026")

        def done(failed):
            for path, why in failed:
                self._notify(f"Not copied: {os.path.basename(path)}: {why}", "error")
            if not failed:
                self._notify(f"Copied to {quick.title(folder)}. The originals are where they were", "success")
            self.refresh()
        self._work(lambda: quick.copy_in(files, folder), done)

    def _work(self, job, done):
        """The job on a thread, then done(what it gave back) here."""
        def work():
            try:
                result = job()
            except Exception as exc:
                logger.exception("Sandbox: work on a quick project failed")
                message = str(exc)
                self._finished.emit(lambda: (self._notify(f"That didn't work: {message}", "error"), self.refresh()))
                return
            self._finished.emit(lambda: done(result))
        threading.Thread(target=work, daemon=True).start()

    @Slot("QVariantList", result="QVariantList")
    def dropped(self, urls):
        """The files and folders among what was dropped."""
        return [p for p in (QUrl(u).toLocalFile() for u in urls) if p and os.path.exists(p)]

    @Slot(result=str)
    def pickFolder(self):
        """A folder chosen in the window of the system, or nothing. It opens where the last one was, the first time on the desktop."""
        start = self._picked_in or QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
        folder = filedialog.askdirectory(title="Choose a folder to copy into the Sandbox", initialdir=start if os.path.isdir(start) else "")
        if not folder:
            return ""
        folder = os.path.normpath(folder)
        self._picked_in = os.path.dirname(folder)
        return folder

    @Slot("QVariantList", result=str)
    def nameFor(self, files):
        """One folder: its own name. Else you give one."""
        name = os.path.basename(os.path.normpath(files[0])) if len(files) == 1 and os.path.isdir(files[0]) else ""
        return quick.title(name)

    def _throw_away(self, path):
        info, name = quick.look(path), quick.title(path)
        what = f"{info.files}{' or more' if info.more else ''} file{'' if info.files == 1 else 's'}"
        if self.ask("message", f"Throw away {name}?", f"The folder goes to the {BIN}, with {what} in it. You can put it back from there.",
                    buttons=("Throw away", "Cancel"), level="warning") != 0:
            return

        def done(result):
            failed, impossible = result
            if impossible or failed:
                self._notify(f"{name} is still there: {impossible or failed[0][1]}", "error")
            else:
                self._forget(path)
                self._notify(f"{name} is in the {BIN}", "success")
            self.refresh()

        def work():
            try:
                return to_trash([path]), ""
            except TrashError as exc:
                return [], str(exc)
        self._work(work, done)

    def bring(self, path, project):
        """The real project is made: what is in the quick one goes into its folder."""
        name = quick.title(path)

        def done(result):
            moved, why = result
            if moved:
                self._forget(path)
                self._notify(f"{name} is a project now. Its files are in {quick.KEPT_IN}", "success")
            else:
                self._notify(f"The project is made, but the files of {name} are still in the Sandbox: {why}", "error")
            self.refresh()
            self.brought.emit()
        self._work(lambda: self._try(lambda: quick.move_into(path, project["path"])), done)

    def _forget(self, path):
        if self.tag_store.get_tags(path):
            self.tag_store.set_tags(path, [])
        self._infos.pop(path, None)
        self._open.discard(path)
        if self._selected and (same(self._selected, path) or os.path.normcase(self._selected).startswith(os.path.normcase(path) + os.sep)):
            self.select("")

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
        self.flush_notes()          # it may move the folder
        if path:
            if command == "green":
                command = self.details["green"]["command"]
            {"open": lambda: self.activate(path), "continue": self._continue, "real": lambda: self.make_real(path, self._place, self._infos.get(path) or quick.look(path)),
             "move": lambda: self._move_to(path), "show": lambda: self.show_project(self._project_of(path)["id"], ""),
             "promote": lambda: self.show_project(self._project_of(path)["id"], "promote"),
             "away": lambda: self._throw_away(path), "folder": lambda: self.reveal(path),
             "version": self.versionUp, "copy": lambda: self.copy_text(path)}[command]()

    def _continue(self):
        info = self._infos.get(self._selected)
        if info and info.work_file:
            if open_path(info.work_file):
                self._notify(f"Opened: {os.path.basename(info.work_file)}")
            else:
                self._notify(f"Failed to open {info.work_file}", "error")

    def _buttons_of(self, path):
        """Of a quick project, or of a real one in this sandbox."""
        work = self._infos.get(path, quick.Info()).work_file
        folder = button("open", "Open folder", "\U0001f4c2", "Open its folder (Enter)")
        first = button("continue", f"Continue {os.path.basename(work)}", "\u25b6", f"The work file saved last: {work}") if work else folder
        copy, head = button("copy", "Copy path", "\U0001f4cb", "", apart=True), [first] + ([folder] if work else [])
        if self._project_of(path):
            rest = [button("show", "Show project", "\u27a1", "With its client and steps, in its category", apart=True),
                    button("promote", "Promote\u2026", "\U0001f4e6", "From the sandbox to the active projects")]
            return {"green": first, "usual": [{**b, "icon": "", "apart": False} for b in head[1:] + rest], "more": [*head, *rest, copy]}
        move = button("move", "Move to\u2026", "\u27a1", "The sandbox of a category, or the general one")
        real = button("real", "Make it a project\u2026", "\u2795", "With a client and steps, in a category. Its files go along", apart=True)
        away = button("away", "Throw away\u2026", "\U0001f5d1\ufe0f", f"Its folder goes to the {BIN}")
        return {"green": first, "usual": [{**b, "icon": "", "apart": False} for b in head[1:] + [real, move, away]],
                "more": [*head, real, move, away, copy]}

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
        is_dir = os.path.isdir(path)
        project = self._project_of(path)
        small = is_dir and bool(project or self._is_quick(path))
        about = self._about(self._infos.get(path, quick.Info()), project)["about"] if small else ""
        return {**(self._buttons_of(path) if small else self._buttons(is_dir, following)), "path": path, "folder": is_dir,
                "name": (project or {}).get("project_name") or quick.title(path) if small else os.path.basename(path), "about": about, "quick": small,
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
            out.insert(0, {"name": quick.title(here) if self._is_quick(here) else os.path.basename(here), "path": here})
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
    root = Property(str, lambda s: s.root_path, notify=changed)
    place = Property(str, lambda s: s._place, notify=changed)
    placeName = Property(str, lambda s: "" if s._place == GENERAL else next((p[1] for p in s._places() if p[0] == s._place), ""), notify=changed)
    places = Property("QVariantList", lambda s: [{"key": k, "name": n, "count": s._counts.get(k, 0)} for k, n, _folder in s._places()], notify=changed)
    gridView = Property(bool, lambda s: s.view.get("view_mode") == "grid", notify=changed)
    gridScale = Property(int, lambda s: int(s.view.get("grid_scale")), notify=changed)
    listScale = Property(int, lambda s: int(s.view.get("list_scale")), notify=changed)
