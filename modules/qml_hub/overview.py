"""The Overview board: project_focus picks the projects, a worker reads their folders."""
import copy
import threading
import time

from PySide6.QtCore import Property, QObject, Signal, Slot

import project_focus
import project_workflow
import ui_project_overview as tk_overview
from pipeline_categories import CATEGORIES, category_display_name
from project_paths import existing_folder
from shared_logging import get_logger

from .runtime import RowsModel
from .tracker import step_row

logger = get_logger("pipeline")
ALL = tk_overview.ALL
# How long a folder's last read stays good; the Tk board's own rule.
MAX_AGE = tk_overview.ProjectOverviewPanel.SCAN_MAX_AGE_S


class Overview(QObject):
    boardChanged = Signal()
    detailsChanged = Signal()
    _read = Signal(object)

    def __init__(self, tracker, categories):
        super().__init__()
        self.tracker, self._categories = tracker, categories
        s = tracker.settings
        self.auto = bool(s.get(tk_overview.SETTING_AUTO, True))
        self.recent_days = int(s.get(tk_overview.SETTING_RECENT, project_focus.DEFAULT_RECENT_DAYS))
        self.few = int(s.get(tk_overview.SETTING_FEW, project_focus.DEFAULT_FEW))
        self.category = s.get(tk_overview.SETTING_FILTER, ALL) or ALL
        self.board, self.selected_id = None, ""
        self._states, self._folders, self._fresh = {}, {}, set()
        self._running, self._again = False, None
        self._rows = RowsModel(("pid", "name", "sub", "step", "stepColor", "starred"), self)
        self._read.connect(self._accept)

    def refresh(self, rescan=False, force_rows=False):
        """Show what is known at once, then read the folders whose last read is old."""
        self._draw(force_rows)
        self._start(rescan)

    def _draw(self, force_rows=False):
        projects = self.tracker.db.data["projects"]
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
            parts.append(tk_overview.ProjectOverviewPanel._when_text(pick))
            step, color = tk_overview.next_step_line(self._states.get(p["id"]), p)
            rows.append({"pid": p["id"], "name": p.get("project_name") or "-", "step": step, "stepColor": color,
                         "sub": " \u00b7 ".join(x for x in parts if x), "starred": pick.starred})
        self._rows.set_rows(rows, force_rows)
        if self.selected_id not in [r["pid"] for r in rows]:
            self.selected_id = ""
        self.boardChanged.emit()
        self.detailsChanged.emit()

    def _column(self, category):
        return next((c for c in self.board.columns if c.category == category), None) if self.board else None

    def _start(self, force):
        if self._running:
            self._again = bool(self._again) or force
            return
        now, log = time.time(), project_focus.activity_log()
        projects = copy.deepcopy(self.tracker.db.data["projects"])
        paths = {p["id"]: self.tracker._folder_candidates(p) for p in projects}
        activity = {p["id"]: log.get(p["id"]) for p in projects}
        stale = [p["id"] for p in project_focus.scan_candidates(projects)
                 if force or now - (activity[p["id"]].get("scanned") or 0) > MAX_AGE]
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
            self._folders.update(result["folders"])
        self._draw()
        again, self._again = self._again, None
        if again is not None:
            self._start(again)

    def _project(self):
        return self.tracker.db.get_project_by_id(self.selected_id) if self.selected_id else None

    def _after_work(self, project):
        self._fresh.add(project["id"])
        self._states[project["id"]] = self.tracker._assess_workflow(project)
        self.refresh()

    @Slot(str)
    def select(self, pid):
        self.selected_id = pid
        project = self._project()
        if project:
            self._states[pid] = self.tracker._assess_workflow(project)
            self.tracker.session.set_project(self.tracker._session_project(project))
        self.detailsChanged.emit()

    @Slot(str)
    def setCategory(self, category):
        self.category = category or ALL
        self.tracker.settings.set(tk_overview.SETTING_FILTER, self.category)
        self._draw()

    @Slot(int)
    def stepCategory(self, delta):
        keys = [f["key"] for f in self.filters]
        self.setCategory(keys[(keys.index(self.category) + delta) % len(keys)])

    @Slot(str, "QVariant")
    def setRule(self, name, value):
        key = {"auto": tk_overview.SETTING_AUTO, "recent_days": tk_overview.SETTING_RECENT,
               "few": tk_overview.SETTING_FEW}[name]
        value = bool(value) if name == "auto" else int(value)
        setattr(self, name, value)
        self.tracker.settings.set(key, value)
        self.refresh()

    @Slot(str)
    def do(self, command):
        project = self._project()
        if project is None:
            self.tracker._update_status("Select a project first")
            return
        if command == "star":
            self.tracker.toggle_star([project["id"]])
        elif command == "open":
            self.tracker._open_project_folder(project)
        elif command == "deck":
            self.tracker.deckRequested.emit(project["id"])
        elif command == "record":
            self.tracker.open_project_record(project["id"])
        elif command == "archive":
            if self.tracker.archive_project(project):
                self.selected_id = ""
                self.tracker.refresh_project_list()
                self.refresh()
        elif command == "nextStep":
            state = self.tracker._assess_workflow(project)
            step = state.next_step if state else None
            if step is not None:
                self.tracker._run_workflow_step(project, step)
            self._after_work(project)

    @Slot(str, bool)
    def tick(self, key, ticked):
        project = self._project()
        if project and self.tracker._set_step_ticked(key, ticked, project=project):
            self._after_work(project)

    @Property("QVariantList", notify=boardChanged)
    def filters(self):
        if self.board is None:
            return [{"key": ALL, "name": "All projects", "count": 0, "color": "#58a6ff"}]
        return [{"key": ALL, "name": "All projects", "count": self.board.count, "color": "#58a6ff"}] + [
            {"key": c.category, "name": category_display_name(c.category), "count": len(c.picks),
             "color": CATEGORIES[c.category]["color"]} for c in self.board.columns]

    @Property("QVariantMap", notify=detailsChanged)
    def details(self):
        p = self._project()
        if p is None:
            return {}
        state = self._states.get(p["id"])
        step = state.next_step if state else None
        ready = bool(state and state.steps and state.complete and p.get("status") == "active" and step is None)
        return {"pid": p["id"], "name": p.get("project_name") or "-", "client": p.get("client_name") or "",
                "category": category_display_name(project_focus.category_of(p) or ""),
                "date": p.get("date_created") or "", "starred": project_focus.is_starred(p), "notes": p.get("notes") or "",
                "steps": [step_row(s) for s in state.steps] if state else [], "done": state.done_count if state else 0,
                "required": state.required_count if state else 0, "nextStep": step.name if step else "",
                "nextConfirm": bool(step and step.action == "confirm"), "nextTickable": bool(step and step.allow_tick),
                "ready": ready, "folder": self._folders.get(p["id"]) or p.get("path") or ""}

    rows = Property(QObject, lambda s: s._rows, constant=True)
    filter = Property(str, lambda s: s.category, notify=boardChanged)
    busy = Property(bool, lambda s: s._running, notify=boardChanged)
    selected = Property(str, lambda s: s.selected_id, notify=detailsChanged)
    rules = Property("QVariantMap", lambda s: {"auto": s.auto, "recent_days": s.recent_days, "few": s.few},
                     notify=boardChanged)
    recentChoices = Property("QVariantList", lambda s: list(tk_overview.RECENT_CHOICES), constant=True)
    fewChoices = Property("QVariantList", lambda s: list(tk_overview.FEW_CHOICES), constant=True)
