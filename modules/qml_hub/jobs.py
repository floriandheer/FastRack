"""The jobs in the bar at the bottom: tools that run without a window, how far they are and how they ended.

A job is a tool in a process of its own (process.py). Everything it prints is kept with it; shared_job.py is how it says more than
that. The status log only hears that it started and how it ended. A success leaves the bar by itself, a failure stays until you
click it away.
"""
import itertools
import json
import os
import re
import time
import webbrowser
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

from shared_job import MARK, plain
from shared_logging import get_logger

from .process import Program
from .runtime import LinesModel

logger = get_logger("pipeline")
MODULES = Path(__file__).resolve().parents[1]
STAMP = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} \[(\w+)\] ")      # shared_logging.LOG_FORMAT
EXCEPTION = re.compile(r"[A-Za-z_][\w.]*(?:Error|Exception|Interrupt)\b.*")
KINDS = {"WARNING": "warning", "ERROR": "error", "CRITICAL": "error"}


class Job(QObject):
    """One of them. state: running, stopping, done, attention (it worked, but look at it), failed or stopped."""
    changed = Signal()
    LINES = 4000
    _numbers = itertools.count(1)

    def __init__(self, parent, key, title, about, icon, color, project, again, window):
        super().__init__(parent)
        self.key, self.title, self.about_, self.icon_, self.color_, self.project = key, title, about, icon, color, project
        self.run_again, self.open_window = again, window
        self.state_, self.words, self.part_ = "running", "", -1.0
        self.address_, self.opened, self.tidy, self.wants, self.opens = "", "", 0, None, []
        self.result = self.problem = self.error = self.reached = ""
        self.attention, self.in_bar, self.overdue = False, True, False
        self.side = self.next_ = None   # which way it went, and what usually comes after that: see Frame.next_()
        self.number, self.started_, self.took_ = next(self._numbers), time.time(), 0.0
        self.log_ = LinesModel(self.LINES, self)
        self.program = None

    @property
    def called(self):
        return f"{self.title} · {self.about_}" if self.about_ else self.title

    @property
    def running(self):
        return self.state_ in ("running", "stopping")

    def take(self):
        """What it printed since the last time. True when it has ended."""
        code, lines, rows = self.program.code, self.program.lines, []     # in this order: the code comes after the last line
        while lines:
            line = lines.popleft()
            at = line.find(MARK)
            if at >= 0:
                self._told(line[at + 1:])
                line = line[:at]
            if line.strip():
                rows.append(self._row(line))
        if rows:
            self.log_.add(rows)
        self.changed.emit()
        return code is not None

    def _row(self, line):
        line = plain(line).rstrip()
        stamp = STAMP.match(line)
        kind = KINDS.get(stamp.group(1), "info") if stamp else "info"
        text = line[stamp.end():] if stamp else line
        if kind == "error":
            self.error = text.strip()
        elif not stamp and EXCEPTION.match(text):       # the last line of a traceback
            self.error = f"{self.error}: {text}" if self.error and self.error not in text else text
            kind = "error"
        return {"time": time.strftime("%H:%M:%S"), "line": text, "kind": kind}

    def _told(self, facts):
        """A line from shared_job.py."""
        try:
            facts = json.loads(facts)
        except ValueError:
            return
        if "done" in facts:
            done, total = facts["done"], facts["total"]
            self.part_ = min(1.0, done / total) if total else -1.0
            self.reached = f"{done} of {total}" if total and not facts["text"] else ""
            self.words = facts["text"] or self.reached
        self.result, self.attention = facts.get("result", self.result), facts.get("attention", self.attention)
        self.problem, self.tidy = facts.get("problem", self.problem), facts.get("tidy", self.tidy)
        if "address" in facts:
            self.address_ = facts["address"]
            self.words = re.sub(r"^https?://|/$", "", self.address_)
        if "window" in facts:
            self.wants = (facts["why"], facts["window"])
        if "open" in facts:
            self.opens.append((facts["open"], facts["args"]))

    def ended(self, code):
        self.took_ = time.time() - self.started_
        if self.state_ == "stopping":
            self.state_, self.words = "stopped", self.result or "Stopped" + (f" at {self.reached}" if self.reached else "")
        elif code == 0:
            self.state_ = "attention" if self.attention else "done"
            self.words = self.result or "Finished"
        else:
            last = next((r["line"].strip() for r in reversed(self.log_.rows)), "")
            self.state_, self.words = "failed", self.problem or self.error or last or f"It ended with code {code}"
        self.address_ = ""
        self.changed.emit()

    def offer(self, after):
        self.next_ = after
        self.changed.emit()

    id = Property(str, lambda s: str(s.number), constant=True)
    name = Property(str, lambda s: s.title, constant=True)
    about = Property(str, lambda s: s.about_, constant=True)
    icon = Property(str, lambda s: s.icon_, constant=True)
    color = Property(str, lambda s: s.color_, constant=True)
    log = Property(QObject, lambda s: s.log_, constant=True)
    started = Property(float, lambda s: s.started_ * 1000, constant=True)
    hasWindow = Property(bool, lambda s: s.open_window is not None, constant=True)
    state = Property(str, lambda s: s.state_, notify=changed)
    text = Property(str, lambda s: s.words, notify=changed)
    part = Property(float, lambda s: s.part_, notify=changed)           # 0 to 1, -1: not known
    address = Property(str, lambda s: s.address_, notify=changed)
    next = Property(str, lambda s: s.next_[0] if s.next_ else "", notify=changed)       # a button, to the tool that comes after it
    took = Property(float, lambda s: s.took_, notify=changed)           # seconds
    lastLine = Property(str, lambda s: s.log_.rows[-1]["line"].strip() if s.log_.rows else "", notify=changed)


class Jobs(QObject):
    changed = Signal()          # which ones there are, or one started or ended
    currentChanged = Signal()   # the one the panel shows
    showAsked = Signal()        # open the panel
    ended = Signal(QObject)
    followAsked = Signal(object)        # open the tool that comes after it: what Frame.next_() gave
    _came = Signal()

    STAYS = 10_000              # ms that a success stays in the bar
    KEEP = 12                   # of the ended ones, that the panel can still show

    def __init__(self, status, open_tool, parent=None):
        """open_tool(script, args): opens the window of a tool that a job asked for."""
        super().__init__(parent)
        self._status, self._open_tool = status, open_tool
        self._all, self._current, self._looking = [], None, False
        self._soon = QTimer(self, singleShot=True, interval=60)     # together what comes shortly after each other
        self._soon.timeout.connect(self._take)
        self._came.connect(lambda: self._soon.isActive() or self._soon.start())
        self.changed.connect(self.currentChanged)       # its place among them

    def start(self, key, title, command, *, about="", icon="", color="", project="", env=None, again=None, window=None):
        """Run it. The same one twice at a time makes no sense: that shows the running one, or opens its server in the browser.

        about: the project's name, project: its id. again() runs it once more, window(args) opens the window it also has."""
        now = self.find(key)
        if now is not None:
            self.openAddress(now.id) if now.address_ else self.show(now.id)
            return now
        for old in self._all:
            old.in_bar = old.in_bar and old.key != key
        self._drop(key)
        job = Job(self, key, title, about, icon, color, project, again, window)
        self._all.append(job)
        self._forget()
        self._status(f"{job.called}: started")
        logger.info(f"Running as a job: {command}")
        try:
            job.program = Program(command, {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", **(env or {}),
                                            "FASTRACK_JOB": "1"}, self._came.emit)
        except OSError as why:
            job.problem = f"It could not start: {why}"
            self._end(job, 1)
        if self._current is None or not (self._looking and self._current.running):
            self._look_at(job)
        self.changed.emit()
        return job

    def find(self, key):
        """The one that is running, or None."""
        return next((j for j in self._all if j.key == key and j.running), None)

    @property
    def running(self):
        return [j for j in self._all if j.running]

    @property
    def unfinished(self):
        """The ones that lose something when FastRack closes. A server doesn't."""
        return [j for j in self._all if j.running and not j.address_]

    def _take(self):
        for job in [j for j in self._all if j.program is not None and j.running]:
            over = job.take()
            for script, args in job.opens:
                path = Path(script)
                if path.parent == MODULES and path.is_file():       # only FastRack's own
                    self._open_tool(str(path), args)
            job.opens = []
            if over:
                self._end(job, job.program.code)
            elif job.address_ != job.opened:
                job.opened = job.address_
                self._status(f"{job.called}: running at {job.address_}")
                self.changed.emit()         # a button that starts it opens it now
                self.openAddress(job.id)

    def _end(self, job, code):
        if job.wants is not None and job.state_ != "stopping":      # it can't do it without its window
            why, args = job.wants
            job.state_ = "stopped"
            self._all.remove(job)
            self._status(f"{job.called}: {why}", "warning")
            if self._current is job:
                self._look_at(self._all[-1] if self._all else None)
            if job.open_window is not None:
                job.open_window(args)
            job.deleteLater()
            self.changed.emit()
            return
        job.ended(code)
        kind = {"done": "success", "attention": "warning", "failed": "error"}.get(job.state_, "info")
        failed = " failed" if job.state_ == "failed" else ""
        self._status(f"{job.called}{failed}: {job.words}", kind)
        if job.state_ in ("done", "stopped"):
            QTimer.singleShot(self.STAYS, job, lambda: self._fade(job))
        self.changed.emit()
        self.ended.emit(job)

    def _fade(self, job):
        """Not while its panel is open, nor while it has a button for what comes next: you may not have been looking."""
        if job.next_:
            return
        job.overdue = True
        if not (self._looking and self._current is job):
            self.remove(job.id)

    def _forget(self):
        ended = [j for j in self._all if not j.running and not j.in_bar and j is not self._current]
        for job in ended[:-self.KEEP]:
            self._all.remove(job)
            job.deleteLater()

    def _by_id(self, job_id):
        return next((j for j in self._all if j.id == job_id), None)

    def _look_at(self, job):
        if job is not self._current:
            self._current = job
            self.currentChanged.emit()

    # ----- what the bar and the panel do

    @Slot(str)
    def show(self, job_id):
        self._look_at(self._by_id(job_id) or self._current)
        if self._current is not None:
            self.showAsked.emit()

    @Slot(int)
    def step(self, delta):
        """The one before or after the one in the panel, round and round."""
        if self._current in self._all:
            self._look_at(self._all[(self._all.index(self._current) + delta) % len(self._all)])

    @Slot(bool)
    def looking(self, on):
        """The panel opened or closed."""
        self._looking = on
        if not on and self._current is not None and self._current.overdue:
            self.remove(self._current.id)

    @Slot(str)
    def stop(self, job_id):
        job = self._by_id(job_id)
        if job is None or job.state_ != "running":
            return
        job.state_ = "stopping"
        if job.tidy:
            job.words = "stopping…"
            job.program.ask()
            QTimer.singleShot(int(job.tidy * 1000), job, job.program.end)
        else:
            job.program.end()
        job.changed.emit()
        self.changed.emit()

    @Slot(str)
    def remove(self, job_id):
        """Out of the bar. The panel can still show it."""
        job = self._by_id(job_id)
        if job is not None and not job.running and job.in_bar:
            job.in_bar = False
            self._forget()
            self.changed.emit()

    @Slot(str)
    def follow(self, job_id):
        """To the tool that comes after it."""
        job = self._by_id(job_id)
        if job is not None and job.next_:
            self.followAsked.emit(job.next_)

    def _drop(self, key):
        """You are at the tool with this key, so nothing in the bar has to offer it any more."""
        for job in self._all:
            if job.next_ and "/".join(job.next_[1]) == key:
                job.in_bar = False
                job.offer(None)

    def followed(self, ref):
        self._drop("/".join(ref))
        self._forget()
        self.changed.emit()

    @Slot(str)
    def again(self, job_id):
        job = self._by_id(job_id)
        if job is not None and not job.running and job.run_again is not None:
            job.run_again()

    @Slot(str)
    def openWindow(self, job_id):
        job = self._by_id(job_id)
        if job is not None and job.open_window is not None:
            job.open_window([])

    @Slot(str)
    def openAddress(self, job_id):
        job = self._by_id(job_id)
        if job is not None and job.address_:
            webbrowser.open(job.address_)

    @Slot(str)
    def copy(self, job_id):
        job = self._by_id(job_id)
        if job is not None:
            QGuiApplication.clipboard().setText("\n".join(r["line"] for r in job.log_.rows))
            self._status(f"{job.called}: its output is copied")

    def finish(self):
        """FastRack has closed: end what still runs, tidily if it can."""
        running = [j for j in self._all if j.running and j.program is not None]
        for job in running:
            if job.tidy and job.state_ != "stopping":
                job.program.ask()
            elif not job.tidy:
                job.program.end()
        end = time.monotonic() + max((j.tidy for j in running), default=0)
        for job in running:
            if not job.program.wait(max(0.5, end - time.monotonic())):
                job.program.end(now=True)

    shown = Property("QVariantList", lambda s: [j for j in s._all if j.in_bar], notify=changed)
    count = Property(int, lambda s: len(s._all), notify=changed)
    current = Property(QObject, lambda s: s._current, notify=currentChanged)
    place = Property(int, lambda s: s._all.index(s._current) + 1 if s._current in s._all else 0, notify=currentChanged)
