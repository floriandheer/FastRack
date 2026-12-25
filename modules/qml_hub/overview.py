"""The Overview board: project_focus picks the projects, a worker reads their folders."""
import copy
import threading
import time

from PySide6.QtCore import Property, QObject, Signal, Slot

import project_focus
import project_workflow
import website_family
from pipeline_categories import category_display_name
from project_focus import ALL, FEW_CHOICES, RECENT_CHOICES, SCAN_MAX_AGE_S, SETTING_AUTO, SETTING_FEW, SETTING_RECENT
from project_paths import existing_folder
from shared_logging import get_logger

from . import cards
from .runtime import RowsModel

logger = get_logger("pipeline")


class Overview(QObject):
    boardChanged = Signal()
    selectionChanged = Signal()
    sitesChanged = Signal()
    _read = Signal(object)

    def __init__(self, tracker, categories):
        super().__init__()
        self.tracker, self._categories = tracker, categories
        self._families = []                 # your ongoing websites: always here, whatever the board shows
        tracker.sites.changed.connect(self._draw)
        s = tracker.settings
        self.auto = bool(s.get(SETTING_AUTO, True))
        self.recent_days = int(s.get(SETTING_RECENT, project_focus.DEFAULT_RECENT_DAYS))
        self.few = int(s.get(SETTING_FEW, project_focus.DEFAULT_FEW))
        self.category = ALL                 # each time you come home
        self.board, self.selected_id = None, ""
        self.shown = False                  # the board is in front (set by the hub)
        tracker.worked.connect(self._worked)
        self._states, self._fresh = {}, set()
        self._running, self._again = False, None
        self._rows = RowsModel(("pid", "name", "sub", "icon", "tint", "step", "stepColor", "starred"), self)
        self._read.connect(self._accept)

    def refresh(self, rescan=False, force_rows=False):
        """Show what is known at once, then read the folders whose last read is old."""
        self._draw(force_rows)
        self._start(rescan)
        self.tracker.sites.refresh()

    def _draw(self, force_rows=False):
        families = self.tracker.sites.rows() if "Web" in self._categories() else []
        if families != self._families:
            self._families = families
            self.sitesChanged.emit()
        projects = self._board_projects()
        log = project_focus.activity_log()
        self.board = project_focus.pick_board(projects, {p["id"]: log.get(p["id"]) for p in projects}, auto=self.auto,
                                              recent_days=self.recent_days, few=self.few, categories=self._categories())
        if self.category != ALL and self._column(self.category) is None:
            self.category = ALL
        picks = [p for c in self.board.columns if self.category in (ALL, c.category) for p in c.picks]
        picks.sort(key=lambda p: (not p.starred, -(p.when or 0), (p.project.get("project_name") or "").lower()))
        rows = []
        for pick in picks:
            p = pick.project
            parts = [p.get("client_name") or ""]
            if self.category == ALL:
                parts.append(category_display_name(project_focus.category_of(p) or ""))
            if project_focus.is_sandbox(p):
                parts.append("Sandbox")
            parts.append(cards.when_text(pick))
            step, color = cards.next_step_line(self._states.get(p["id"]), p)
            look = cards.card(p)            # the icon and colour it has in its own category
            rows.append({"pid": p["id"], "name": p.get("project_name") or "-", "step": step, "stepColor": color,
                         "icon": look["icon"], "tint": look["color"],
                         "sub": " \u00b7 ".join(x for x in parts if x), "starred": pick.starred})
        self._rows.set_rows(rows, force_rows)
        if self.selected_id not in [r["pid"] for r in rows] + self._site_ids():
            self.selected_id = ""
            if self.shown:
                self.tracker.show_alone(None)
        self.boardChanged.emit()
        self.selectionChanged.emit()

    def _board_projects(self):
        """All but the websites that have their own place below the board."""
        return [p for p in self.tracker.db.data["projects"] if not website_family.on_the_board(p)]

    def _site_ids(self):
        return [site["pid"] for family in self._families for site in family]

    def _column(self, category):
        return next((c for c in self.board.columns if c.category == category), None) if self.board else None

    def _start(self, force):
        if self._running:
            self._again = bool(self._again) or force
            return
        now, log = time.time(), project_focus.activity_log()
        projects = copy.deepcopy(self._board_projects())
        paths = {p["id"]: self.tracker._folder_candidates(p) for p in projects}
        activity = {p["id"]: log.get(p["id"]) for p in projects}
        stale = [p["id"] for p in project_focus.scan_candidates(projects)
                 if force or now - (activity[p["id"]].get("scanned") or 0) > SCAN_MAX_AGE_S]
        rules = {"auto": self.auto, "recent_days": self.recent_days, "few": self.few, "categories": self._categories()}
        self._fresh.clear()
        self._running = True
        self.boardChanged.emit()

        def work():
            result = {"scans": {}, "states": {}, "folders": {}, "when": now}
            try:
                for pid in stale:
                    folder = result["folders"][pid] = existing_folder(paths[pid])
                    result["scans"][pid] = project_focus.newest_change(folder)
                    activity[pid] = dict(activity[pid], folder=result["scans"][pid])
                for column in project_focus.pick_board(projects, activity, **rules).columns:
                    for pick in column.picks:
                        pid = pick.project["id"]
                        folder = result["folders"].setdefault(pid, existing_folder(paths[pid]))
                        try:
                            result["states"][pid] = project_workflow.assess(pick.project, folder)
                        except Exception as exc:
                            logger.debug(f"Overview: no workflow for {pid}: {exc}")
                            result["states"][pid] = None
            except Exception as exc:
                logger.exception("Overview: reading project folders failed")
                result["error"] = exc
            self._read.emit(result)

        threading.Thread(target=work, name="overview-scan", daemon=True).start()

    @Slot(object)
    def _accept(self, result):
        self._running = False
        if "error" in result:
            self.tracker._update_status("Overview: could not read the project folders", "error")
        else:
            if result["scans"]:
                project_focus.activity_log().record_scans(result["scans"], when=result["when"])
            # Something done meanwhile is newer than this read.
            self._states.update({k: v for k, v in result["states"].items() if k not in self._fresh})
            if self.shown and self.selected_id in result["states"]:
                self.tracker.refresh_progress()
        self._draw()
        again, self._again = self._again, None
        if again is not None:
            self._start(again)

    def _project(self):
        return self.tracker.db.get_project_by_id(self.selected_id) if self.selected_id else None

    @Slot(str)
    def _worked(self, pid):
        """Something was done in the panel: its row may say another step now, or it may be off the board."""
        project = self.tracker.db.get_project_by_id(pid)
        if self.shown:
            if project:         # else it was removed
                self._fresh.add(pid)
                self._states[pid] = self.tracker._assess_workflow(project)
            self.refresh()

    def open(self):
        """The board comes to the front, on the project you were on if that is on it."""
        self.selected_id = (self.tracker.session.project or {}).get("id") or ""
        self.refresh()
        if self.selected_id:
            self.select(self.selected_id)

    @Slot(str)
    def select(self, pid):
        """The one selected project, for the panel and its keys (see Tracker.show_alone)."""
        self.selected_id = pid
        project = self._project()
        if project:
            self._states[pid] = self.tracker._assess_workflow(project)
        self.tracker.show_alone(project, self._states.get(pid))
        self.selectionChanged.emit()

    @Slot(int, int, result=bool)
    def stepSite(self, dx, dy):
        """An arrow key. Left and Right go through the websites, Down from the end of the board goes to them, Up goes back."""
        ids, rows = self._site_ids(), [r["pid"] for r in self._rows.rows]
        if self.selected_id not in ids:
            if not ids or dy <= 0 or rows and self.selected_id != rows[-1]:
                return False
            self.select(ids[0])
        elif dx:
            self.select(ids[max(0, min(len(ids) - 1, ids.index(self.selected_id) + dx))])
        elif dy < 0 and rows:
            self.select(rows[-1])
        return True

    @Slot(str)
    def setCategory(self, category):
        self.category = category or ALL
        self._draw()

    @Slot(int)
    def stepCategory(self, delta):
        keys = [f["key"] for f in self.filters]
        self.setCategory(keys[(keys.index(self.category) + delta) % len(keys)])

    @Slot(str, "QVariant")
    def setRule(self, name, value):
        key = {"auto": SETTING_AUTO, "recent_days": SETTING_RECENT, "few": SETTING_FEW}[name]
        value = bool(value) if name == "auto" else int(value)
        setattr(self, name, value)
        self.tracker.settings.set(key, value)
        self.refresh()

    @Property("QVariantList", notify=boardChanged)
    def filters(self):
        """The categories, and All last, as in the filters over the projects."""
        columns = self.board.columns if self.board else []
        return [{"key": c.category, "name": category_display_name(c.category), "count": len(c.picks)} for c in columns] + [
            {"key": ALL, "name": "All", "count": self.board.count if self.board else 0}]

    sites = Property("QVariantList", lambda s: s._families, notify=sitesChanged)
    rows = Property(QObject, lambda s: s._rows, constant=True)
    filter = Property(str, lambda s: s.category, notify=boardChanged)
    busy = Property(bool, lambda s: s._running, notify=boardChanged)
    selected = Property(str, lambda s: s.selected_id, notify=selectionChanged)
    rules = Property("QVariantMap", lambda s: {"auto": s.auto, "recent_days": s.recent_days, "few": s.few},
                     notify=boardChanged)
    recentChoices = Property("QVariantList", lambda s: list(RECENT_CHOICES), constant=True)
    fewChoices = Property("QVariantList", lambda s: list(FEW_CHOICES), constant=True)
