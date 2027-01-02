"""The one window every tool gets (ToolFrame.qml): its name, its settings in one line, a list to choose from, and one button.

A Frame is one tool that is open, inside the hub or popped out. It looks at the disk on a thread and never changes anything itself:
its button starts the tool's own script as a job (jobs.py), with what was chosen in a file (shared_job.write_order). So a long job
can't freeze the hub, goes on when the page closes, and shows in the bar at the bottom like every other one.

A tool gets a page by a class in photo_tools.py (or a file like it) that is listed in FRAMES, by the name of its script. Such a class
says in look() what there is, in verb() what the button says and in order() what the script has to do. Only that: the rest is here.
"""
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot

import project_focus
import shared_job
from pipeline_categories import category_color
from shared_job import size  # noqa: F401  for the tools
from shared_logging import get_logger
from shared_open_path import open_path
from ui_pipeline_categories import PIPELINE_CATEGORIES
from ui_script_runner import console_python

from .runtime import RowsModel

logger = get_logger("pipeline")
FRAMES = {}                 # {name of the script: its Frame class}


def frame_for(*scripts):
    def add(cls):
        FRAMES.update(dict.fromkeys(scripts, cls))
        return cls
    return add


def has_frame(script):
    return Path(script.get("path") or "").stem in FRAMES


def seen(path, read, _cache={}):
    """What read(path) says about this file, as long as the file doesn't change: a library of thousands of songs takes a second."""
    stat = os.stat(path)
    stamp = (stat.st_mtime_ns, stat.st_size)
    if _cache.get(path, (None,))[0] != stamp:
        _cache[path] = (stamp, read(path))
    return _cache[path][1]


def row(key, name, about="", detail="", path="", on=True):
    """One line of the list. path: what Enter opens. on: chosen, until you say otherwise."""
    return {"key": key, "name": name, "about": about, "detail": detail, "path": path, "on": on}


def option(name, kind, label, hint="", types=(), choices=()):
    """One setting. kind: "folder", "file" (one that is there), "save" (one that needn't be), "text", "check", "choice" (a few, side
    by side: choices are (key, name, hint)) or "pick" (many, in a list: choices are what it says)."""
    return {"name": name, "kind": kind, "label": label, "hint": hint, "types": list(types),
            "choices": [list(c) if isinstance(c, tuple) else c for c in choices]}


@dataclass
class Found:
    """What look() saw. rows: to choose from. says: one line about it, empty: in place of the list. warn: that line is a warning.
    off: nothing is chosen yet, because all of it at once is unlikely to be meant. done: no rows because all is well, so WATCH can rest.
    facts: for verb() and order()."""
    rows: list = field(default_factory=list)
    says: str = ""
    empty: str = ""
    warn: bool = False
    off: bool = False
    done: bool = False
    facts: dict = field(default_factory=dict)


def key_of(ref, project):
    """Of its page and its job: one per tool, or per tool and project."""
    return f"{project['id']}/{ref[2]}" if project else "/".join(filter(None, ref))


def color_of(ref):
    return category_color(PIPELINE_CATEGORIES[ref[0]]["category_key"])


class Frame(QObject):
    changed = Signal()
    sheeted = Signal()                  # sheet_() may be different
    turned = Signal()                   # to its other side: other settings
    held = Signal()                     # labels_() may be different
    front = Signal()                    # it was opened again: its window to the front
    closed = Signal()
    signed = Signal()                   # signs on the monitors: see unsign()
    _looked = Signal(int, object)

    OPTIONS = ()                        # option()s
    SIDES = ()                          # (key, name, hint) of each: what it does, when that is one of two ways. In values["side"]
    CHOOSE = True                       # False: the list says what will happen, and it's all or nothing
    ONE = False                         # True: it works on one row at a time
    FIND = False                        # True: a box to search the list, for a long one
    FOLDS = True                        # False: its settings are always in sight, for a few short ones: no button to fold them out
    UNFOLDED = False                    # True: the settings are open, because they are chosen each time
    DROPS = ""                          # what the page says while you drag folders over it, for a tool with a take(). "": it takes none
    MORE = ""                           # what its own window has that this page hasn't: a button opens it
    LOOK_AGAIN = True                   # False: when you come back to FastRack it doesn't look again by itself, because that takes long
    WATCH = 0                           # ms: look again this often as long as there is nothing (a card that is put in)
    TOO_SOON = 0.7                      # seconds: a second press was meant for what the button said before

    def __init__(self, frames, ref, script, project, folder):
        super().__init__(frames)
        self._frames, self.ref, self.script = frames, ref, script
        self.project, self.folder = project, folder
        self.key = key_of(ref, project)
        self.values = self.begin()
        self.found, self.busy, self.popped_, self._at_it = Found(), True, False, False
        self._off, self._known, self._turn, self._said, self._turned = set(), set(), 0, ("", ""), 0.0
        self.find_ = ""
        self._signs = []
        self._went = None               # the job that just ended, as long as its next_() is what the button says
        self.job = frames.jobs.find(self.key)
        self.rows_ = RowsModel(("key", "name", "about", "detail", "path", "on"), self, id_key="key")
        self._looked.connect(self._accept)
        self._watch = QTimer(self, interval=self.WATCH or 1000)
        self._watch.timeout.connect(self._look_out)
        if self.WATCH:
            self._watch.start()
        if self.job is not None:
            self.job.changed.connect(self.changed)

    # ----- what a tool says about itself

    def begin(self):
        """The values of its settings when it opens."""
        return {}

    def options_(self):
        return self.OPTIONS

    def keep(self, name):
        """This setting was changed by hand. For a tool that remembers it at once, and not when it starts."""

    def settled(self):
        """The settings in one line."""
        return ""

    def look(self, values):
        """What there is: a Found. On a thread, so it uses only what it gets and what never changes."""
        raise NotImplementedError

    def chooses_(self):
        """Can rows be left out? For a tool where that differs per side."""
        return self.CHOOSE

    def tell(self, chosen):
        """The line above the list, for these rows."""
        return self.found.says

    def sheet_(self, chosen):
        """What these rows come out as, beside the list: lines(). None: no sheet."""
        return None

    def also_(self):
        """Smaller buttons beside the big one, for what goes before it: (key, label, hint) of each. See press()."""
        return ()

    def labels_(self):
        """What it works on, as labels above the list, each with a cross: (key, name, hint) of each. See unlabel()."""
        return ()

    def unlabel(self, key):
        """The cross of one of labels_() was pressed."""

    def menu_(self):
        """What is rarely needed, under More: (key, label, hint) of each. See press()."""
        return ()

    def tiles_(self):
        """The few things it works on, one at a time, side by side above the settings: {key, name, about, file, says, tone, on} of each.
        The chosen one is in values["display"]."""
        return ()

    def press(self, key):
        """One of also_() or menu_() was pressed."""

    def take(self, folders):
        """These folders were dropped on the page. For a tool with DROPS."""

    @classmethod
    def side_now(cls):
        """The side that one click on its name does. For a tool with a next_()."""
        return None

    @classmethod
    def next_(cls, side):
        """What usually comes after a job of this side that went well: (what the button says, ref of the tool, its order), or None.
        The button starts that tool as a job, without its page; the bar at the bottom has it too. What the button said before is a
        smaller one beside it, and choosing something else brings it back."""
        return None

    def ask(self, chosen):
        """(title, question) to answer with Yes before it starts, when these rows are more than you may have meant. None: no question."""
        return None

    def verb(self, chosen):
        """What the button says for this many rows. "" when there is nothing to do."""
        raise NotImplementedError

    def idle(self):
        """What the button says when it can't do anything now. "": then there is no button."""
        return self.verb(1).split(" ")[0]

    def order(self, chosen):
        """For the script: what it has to do, with these rows. Remember the settings here."""
        raise NotImplementedError

    # ----- looking

    @Slot()
    def refresh(self, quiet=False):
        """quiet: nobody asked, so what there is stays in use until the new one is known. The script looks for itself anyway."""
        self._turn += 1
        turn, values, self._at_it = self._turn, dict(self.values), True
        if not quiet:
            self.busy = True
            self.changed.emit()

        def work():
            try:
                found = self.look(values)
            except Exception as why:
                logger.exception(f"{self.script['name']} could not look at what there is")
                found = Found(empty=f"This can't be read: {why}", warn=True)
            try:
                self._looked.emit(turn, found)
            except RuntimeError:        # the page is gone
                pass
        threading.Thread(target=work, name="tool-look", daemon=True).start()

    @Slot()
    def reread(self):
        """F5."""
        self._went = None
        self.refresh()

    @Slot(int, object)
    def _accept(self, turn, found):
        if turn != self._turn:
            return                      # a setting changed since: another look is under way
        before, had = self.options_(), bool(self.chosen)
        self.found, self.busy, self._at_it = found, False, False
        there = {r["key"] for r in found.rows}
        # What you chose stays; only what wasn't there before gets the usual answer.
        self._off = (self._off & there) | {r["key"] for r in found.rows if r["key"] not in self._known and (found.off or not r["on"])}
        self._known = there
        if self.ONE and had and there and there <= self._off:
            self._off.discard(found.rows[0]["key"])         # what was chosen is done
        self._draw()
        if self.options_() != before:
            self.turned.emit()

    def forget(self):
        """What was chosen by hand: every row gets the usual answer again."""
        self._off, self._known = set(), set()

    def _look_out(self):
        if not self._at_it and not self.found.rows and not self.found.done and not self.running_:
            self.refresh(quiet=True)

    def _shown(self):
        """The rows that have every word you search for."""
        words = self.find_.lower().split()
        return [r for r in self.found.rows if all(word in f"{r['name']} {r['about']}".lower() for word in words)]

    def _draw(self):
        self.rows_.set_rows([{**r, "on": r["key"] not in self._off} for r in self._shown()])
        self.sheeted.emit()
        self.changed.emit()

    @property
    def chosen(self):
        return [r["key"] for r in self.found.rows if r["key"] not in self._off]

    # ----- what the page does

    @Slot(str, "QVariant")
    def put(self, name, value):
        """A setting changed."""
        if self.running_ or self.values.get(name) == value:
            return
        self.values[name], self._said, self._went = value, ("", ""), None
        self.keep(name)
        self.held.emit()
        if name == "side":
            self.forget()
            self.found = Found()        # what was there for the other side
            self._draw()
            self.turned.emit()
        self.refresh()

    @Slot()
    def turn(self):
        """To its other side."""
        if self.SIDES:
            keys = [side[0] for side in self.SIDES]
            self.put("side", keys[(keys.index(self.values["side"]) + 1) % len(keys)])

    @Slot(int)
    def nextTile(self, step):
        keys = [t["key"] for t in self.tiles_()]
        if self.values.get("display") in keys:
            self.put("display", keys[(keys.index(self.values["display"]) + step) % len(keys)])

    @Slot()
    def unsign(self):
        """The signs on the monitors go."""
        self._signs = []
        self.signed.emit()

    @Slot(str)
    def browse(self, name):
        from tkinter import filedialog
        this, now = next(o for o in self.options_() if o["name"] == name), self.values.get(name) or ""
        if this["kind"] == "folder":
            picked = filedialog.askdirectory(title=this["label"], initialdir=now)
        else:
            ask = filedialog.askopenfilename if this["kind"] == "file" else filedialog.asksaveasfilename
            picked = ask(title=this["label"], initialdir=os.path.dirname(now), initialfile=os.path.basename(now), filetypes=this["types"])
        if picked:
            self.put(name, os.path.normpath(picked))

    @Slot("QVariantList")
    def drop(self, urls):
        """Something was dropped on the page. Files among it are left out."""
        self._frames.stay()
        folders = [os.path.normpath(p) for p in (QUrl(u).toLocalFile() for u in urls) if p and os.path.isdir(p)]
        if self.running_ or not self.DROPS:
            return
        if folders:
            self.take(folders)
        else:
            self._frames.status("Drop a folder here, not a file", "warning")

    @Slot(str)
    def pressLabel(self, key):
        if not self.running_:
            self.unlabel(key)

    @Slot(str)
    def tick(self, key):
        if not self.running_ and self.chooses_():
            self._off, self._went = self._known - {key} if self.ONE else self._off ^ {key}, None
            self._draw()

    @Slot()
    def tickAll(self):
        if not self.running_ and self.chooses_() and not self.ONE:
            shown = {r["key"] for r in self._shown()}
            self._off, self._went = self._off - shown if self._off & shown else self._off | shown, None
            self._draw()

    @Slot(str)
    def search(self, text):
        if text != self.find_:
            self.find_ = text
            self._draw()

    @Slot(str)
    def pressAlso(self, key):
        if self.running_ or self.busy:
            return
        if key == "repeat":
            self._went = None
            self.changed.emit()
            self.go()
        else:
            self.press(key)

    @Slot(int)
    def openRow(self, index):
        path = self.rows_.get(index).get("path")
        if path and not open_path(path):
            self._frames.status(f"Could not open {os.path.basename(path)}", "error")

    @Slot()
    def go(self):
        """Its button: do it, or Stop."""
        if time.monotonic() - self._turned < self.TOO_SOON:
            return
        if self.running_:
            self._frames.jobs.stop(self.job.id)
            return
        if self._next:
            self._turned = time.monotonic()         # the button says something else at once
            self._frames.follow(self._next)
            return
        chosen = self.chosen
        if self.busy or not self.verb(len(chosen)):
            return
        question = self.ask(chosen)
        if question:
            from tkinter import messagebox
            if not messagebox.askyesno(*question, icon="warning", default="no") or self.running_:
                return
        self.launch(self.order(chosen))

    def launch(self, order):
        """Starts the script with this order. For press() too, when a smaller button is a job."""
        self._turned, self._said, self._went = time.monotonic(), ("", ""), None
        self.job = self._frames.run(self.ref, self.project, order)
        self.job.changed.connect(self.changed)
        self.changed.emit()

    def ended(self, job):
        """Its job has: say how it went, and look what there is now."""
        self._turned, self.job = time.monotonic(), None
        self._said = (job.words, {"failed": "error", "attention": "warning", "stopped": "warning"}.get(job.state_, "good"))
        self._went = job
        self.refresh()

    @Slot()
    def more(self):
        """Its own window, for what is rarely needed."""
        self._frames.open_tool(self.script["path"], [self.folder] if self.project else [])

    @Slot()
    def close(self):
        self._frames.close(self)

    @Slot()
    def popOut(self):
        """In a window of its own, or back into the hub."""
        self._frames.move(self)

    # ----- what the page shows

    @property
    def running_(self):
        return self.job is not None and self.job.running

    @property
    def about_(self):
        return (self.project.get("project_name") or "") if self.project else ""

    @property
    def color_(self):
        return color_of(self.ref)

    @property
    def button(self):
        if self.running_:
            return "Stopping\u2026" if self.job.state_ == "stopping" else "Stop"
        return self._next[0] if self._next else self.verb(len(self.chosen)) or self.idle()

    @property
    def _next(self):
        return self._went.next_ if self._went is not None else None

    @property
    def beside(self):
        """The smaller buttons. What the big one said before it said what comes next is the first."""
        again = self.verb(len(self.chosen)) if self._next and not self.running_ else ""
        return [*([["repeat", again, "Do this once more"]] if again else []), *(list(a) for a in self.also_())]

    file = Property(str, lambda s: "ToolFrame.qml", constant=True)
    title = Property(str, lambda s: s.script["name"], constant=True)
    icon = Property(str, lambda s: s.script["icon"], constant=True)
    color = Property(str, lambda s: s.color_, constant=True)
    about = Property(str, lambda s: s.about_, constant=True)
    hint = Property(str, lambda s: s.script.get("description", ""), constant=True)
    removes = Property(bool, lambda s: s.button.startswith("Delete"), notify=changed)       # red
    options = Property("QVariantList", lambda s: list(s.options_()), notify=turned)
    sides = Property("QVariantList", lambda s: [list(side) for side in s.SIDES], constant=True)
    chooses = Property(bool, lambda s: s.chooses_(), notify=changed)
    one = Property(bool, lambda s: s.ONE, notify=changed)
    finds = Property(bool, lambda s: s.FIND, constant=True)
    finding = Property(str, lambda s: s.find_, notify=changed)
    opensUnfolded = Property(bool, lambda s: s.UNFOLDED or not s.FOLDS, constant=True)
    folds = Property(bool, lambda s: s.FOLDS, constant=True)
    hasSheet = Property(bool, lambda s: s.sheet_([]) is not None, constant=True)
    sheet = Property("QVariantList", lambda s: s.sheet_(s.chosen) or [], notify=sheeted)
    also = Property("QVariantList", lambda s: s.beside, notify=changed)
    labels = Property("QVariantList", lambda s: [list(one) for one in s.labels_()], notify=held)
    drops = Property(str, lambda s: s.DROPS, constant=True)
    menu = Property("QVariantList", lambda s: [{"command": k, "text": t, "hint": h, "icon": "", "other": ""} for k, t, h in s.menu_()], notify=changed)
    tiles = Property("QVariantList", lambda s: list(s.tiles_()), notify=changed)
    signs = Property("QVariantList", lambda s: s._signs, notify=signed)
    moreHint = Property(str, lambda s: s.MORE, constant=True)
    rows = Property(QObject, lambda s: s.rows_, constant=True)
    popped = Property(bool, lambda s: s.popped_, notify=changed)
    now = Property("QVariantMap", lambda s: dict(s.values), notify=changed)
    summary = Property(str, lambda s: s.settled(), notify=changed)
    reading = Property(bool, lambda s: s.busy, notify=changed)
    says = Property(str, lambda s: s.tell(s.chosen), notify=changed)
    empty = Property(str, lambda s: "Looking\u2026" if s.busy else s.found.empty, notify=changed)
    warns = Property(bool, lambda s: s.found.warn, notify=changed)
    picked = Property(int, lambda s: len(s.chosen), notify=changed)
    green = Property(str, lambda s: s.button, notify=changed)
    can = Property(bool, lambda s: s.running_ and s.job.state_ == "running" or not s.running_ and bool(s._next or not s.busy and s.verb(len(s.chosen))), notify=changed)
    running = Property(bool, lambda s: s.running_, notify=changed)
    progress = Property(str, lambda s: s.job.words if s.running_ else "", notify=changed)
    part = Property(float, lambda s: s.job.part_ if s.running_ else -1.0, notify=changed)
    result = Property(str, lambda s: s._said[0], notify=changed)
    tone = Property(str, lambda s: s._said[1], notify=changed)


class Frames(QObject):
    """The tools that are open: at most one inside the hub, and any number popped out."""
    changed = Signal()
    popAsked = Signal(QObject)          # give this one a window
    kept = Signal()                     # a tool remembered a setting that shows elsewhere too

    def __init__(self, jobs, status, folder_of, open_tool, parent=None):
        """folder_of(project): where it is on the disk. open_tool(script, args): opens the window it has by itself."""
        super().__init__(parent)
        from . import audio_tools, channel_tools, computer_tools, display_tools, music_tools, paper_tools, photo_tools, visual_tools, web_tools      # noqa: F401  they fill FRAMES
        self.jobs, self.status, self._folder_of, self.open_tool = jobs, status, folder_of, open_tool
        self._inside, self._under, self._popped = None, None, []
        self._glanced = None            # shown because the keyboard passes its name in the list. You are not in it yet: see glance()
        jobs.ended.connect(self._ended)
        jobs.followAsked.connect(self.follow)

    @property
    def open_ones(self):
        return [f for f in (self._inside, self._under, *self._popped) if f is not None and f.key != "settings"]

    def opener(self, ref, project):
        return lambda: self.open(ref, project)

    def run(self, ref, project, order, again=None, window=None):
        """Starts the script of this tool as a job, with this order. Its page doesn't have to be open.
        again(): "Run again", in place of opening its page. window(args): when it can't go on by itself."""
        from ui_pipeline_categories import resolve_tool_ref
        script = resolve_tool_ref(ref)[3]
        command = [console_python(), script["path"], *([self._folder_of(project)] if project else []), *shared_job.write_order(**order)]
        job = self.jobs.start(key_of(ref, project), script["name"], command, about=(project.get("project_name") or "") if project else "",
                              icon=script["icon"], color=color_of(ref), project=project["id"] if project else "", again=again or self.opener(ref, project), window=window)
        if job.side is None:
            job.side = order.get("side")
        if project:
            project_focus.note_activity(project, f"Ran {script['name']}")
        return job

    def glance(self, ref):
        """The page of this tool because the keyboard is at its name: nothing runs, and it goes when the keyboard goes elsewhere,
        unless you go into it (stay). False when it is in a window of its own, which stays where it is."""
        key = key_of(ref, None)
        if any(f.key == key for f in self._popped):
            return False
        if self._inside is None or self._inside.key != key:
            self.open(ref, glance=True)
        return True

    @Slot()
    def stay(self):
        if self._glanced is not None:
            self._glanced = None
            self.changed.emit()

    def open(self, ref, project=None, glance=False):
        """The page of this tool, for this project if it works on one. An open one comes to the front."""
        from ui_pipeline_categories import resolve_tool_ref
        script = resolve_tool_ref(ref)[3]
        key = key_of(ref, project)
        if self.settings:
            self.close(self.settings)
        there = next((f for f in self.open_ones if f.key == key), None)
        if there is None:
            self.leave()
            there = self._inside = FRAMES[Path(script["path"]).stem](self, ref, script, project, self._folder_of(project) if project else "")
            there.refresh()
        self._glanced = there if glance else None
        there.front.emit()
        self.changed.emit()
        return there

    def cover(self, page):
        """Settings: over the tool that is open, which is there again when it closes."""
        self._inside, self._under, self._glanced = page, self._inside, None
        self.changed.emit()

    @property
    def settings(self):
        """The Settings page, if that is open."""
        return self._inside if self._inside is not None and self._inside.key == "settings" else None

    @Slot()
    def leave(self):
        """You go somewhere else in the hub. Its job goes on in the bar."""
        for page in (self._under, self._inside):
            if page is not None:
                self.close(page)

    def close(self, frame):
        if frame is self.settings:
            frame.shut()
            self._inside, self._under = self._under, None
            self.changed.emit()
            frame.closed.emit()
            frame.deleteLater()
            return
        if frame not in self.open_ones:
            return
        if frame is self._inside:
            self._inside = None
        elif frame is self._under:
            self._under = None
        else:
            self._popped.remove(frame)
        frame._turn += 1                # what it still reads is not for anyone
        frame._watch.stop()
        self.changed.emit()
        frame.closed.emit()
        frame.deleteLater()

    def move(self, frame):
        if frame is self._inside:
            self._inside, frame.popped_ = None, True
            self._popped.append(frame)
            frame.changed.emit()
            self.changed.emit()
            self.popAsked.emit(frame)
        elif frame in self._popped:
            self.leave()
            self._popped.remove(frame)
            self._inside, frame.popped_ = frame, False
            frame.changed.emit()
            self.changed.emit()

    @Slot()
    def refresh(self):
        if self._inside is not None:
            self._inside.reread()

    def join(self, job):
        """This job was started by one click on its name: its page, if that is open, shows it too."""
        if job.side is None:
            tool = self._tool_of(job)
            job.side = tool.side_now() if tool else None
        for frame in self.open_ones:
            if frame.key == job.key and frame.job is None:
                frame.job = job
                job.changed.connect(frame.changed)
                frame.changed.emit()

    def turn(self, ref, side):
        """The switch in the Tools list was used."""
        for frame in self.open_ones:
            if frame.ref == ref and frame.SIDES:
                frame.put("side", side)

    def look_again(self):
        """You come back to FastRack: files may have changed."""
        if self.settings:
            self.settings.refresh(quiet=True)
        for frame in self.open_ones:
            if frame.LOOK_AGAIN and not frame.running_ and not frame._at_it:
                frame.refresh(quiet=True)

    @staticmethod
    def _tool_of(job):
        """The Frame class of its tool, if that has a page."""
        from ui_pipeline_categories import resolve_tool_ref
        found = resolve_tool_ref(tuple(job.key.split("/"))) if job.key.count("/") == 2 else None
        return FRAMES.get(Path(found[3]["path"]).stem) if found else None

    def follow(self, after):
        """Starts the tool that comes next, in the bar: see Frame.next_(). Its page opens only when it has a doubt."""
        _label, ref, order = after

        def show(_args):
            self.open(ref).put("side", order["side"])
        self.join(self.run(ref, None, order, again=lambda: self.follow(after), window=show))

    def _ended(self, job):
        tool = self._tool_of(job) if job.state_ == "done" else None
        if tool:
            job.offer(tool.next_(job.side))
        for frame in self.open_ones:
            if frame.key == job.key:
                frame.ended(job)

    current = Property(QObject, lambda s: s._inside, notify=changed)
    glanced = Property(bool, lambda s: s._inside is not None and s._glanced is s._inside, notify=changed)
