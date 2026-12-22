"""What the QML window shows, from FastRack's own Tk-free project logic."""
import copy
import json
import threading

from PySide6.QtCore import (Property, QAbstractListModel, QByteArray, QModelIndex, QObject, Qt, QUrl,
                            Signal, Slot)
from PySide6.QtGui import QDesktopServices

import pipeline_layout
import project_focus
import project_listing
import project_workflow
from pipeline_categories import (CATEGORIES, archive_category, category_display_name, kind_style,
                                 project_type_info)
from project_paths import existing_folder, folder_candidates
from rack_settings import get_rack_settings
from shared_appdata import get_appdata_path
from shared_project_db import ProjectDatabase
from ui_pipeline_categories import APP_VERSION, CREATIVE_CATEGORIES, PIPELINE_CATEGORIES

ALL = "*"
ACCENT, SUCCESS, WARNING, MUTED = "#58a6ff", "#3fb950", "#d29922", "#a5b1c2"


def next_step_line(state, project):
    """(text, colour) of the NEXT STEP column. Same rules as ui_project_overview.next_step_line,
    which can't be imported without Tk."""
    if state is None or not state.steps:
        return "", MUTED
    step = state.next_step
    if step is not None:
        note = (step.note or "").lower()
        if step.action == "invoice" and "draft" in note:
            return "Invoice: draft saved", SUCCESS
        if "needs repair" in note or "broken link" in note:
            return "Repair link", WARNING
        return step.name, ACCENT
    if state.complete:
        return ("Ready to archive", ACCENT) if project.get("status") == "active" else ("All steps done", SUCCESS)
    stuck = next((s for s in state.steps
                  if s.state in (project_workflow.BLOCKED, project_workflow.UNKNOWN)), None)
    if stuck is not None:
        why = stuck.reason or stuck.note
        return (f"{stuck.name}: {why}" if why else stuck.name), WARNING
    return "", MUTED


def tracker_settings():
    """The settings the Tk hub saved (the Overview's rules and category)."""
    try:
        return json.loads((get_appdata_path() / "tracker_settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class RowsModel(QAbstractListModel):
    """A list of dicts, one role per key."""

    def __init__(self, keys, parent=None):
        super().__init__(parent)
        self._roles = {Qt.UserRole + 1 + i: QByteArray(k.encode()) for i, k in enumerate(keys)}
        self._keys = {Qt.UserRole + 1 + i: k for i, k in enumerate(keys)}
        self.rows = []

    def roleNames(self):
        return self._roles

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=Qt.DisplayRole):
        key = self._keys.get(role)
        return self.rows[index.row()][key] if key and index.isValid() else None

    def set_rows(self, rows, force=False):
        """Update in place while the ids and their order stay the same, so the view keeps its items."""
        if not force and [r["pid"] for r in rows] == [r["pid"] for r in self.rows]:
            for i, (old, new) in enumerate(zip(self.rows, rows)):
                if old != new:
                    self.rows[i] = new
                    self.dataChanged.emit(self.index(i), self.index(i))
            return
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()


class Backend(QObject):
    categoryChanged = Signal()
    projectsChanged = Signal()
    boardChanged = Signal()
    detailsChanged = Signal()
    statusChanged = Signal()
    _boardRead = Signal(object)
    _detailsRead = Signal(int, object, object)

    def __init__(self):
        super().__init__()
        self.db = ProjectDatabase()
        self._category = "OVERVIEW"
        self._statuses, self._scopes = {"active"}, {"personal", "client"}
        self._search = ""
        self._selected = None
        self._details = {}
        self._status = ""
        self._generation = 0
        self._reading = self._read_again = False
        self._states, self._folders = {}, {}
        self._board = None
        saved = tracker_settings()
        self._board_rules = {"auto": saved.get("overview_auto", True),
                             "recent_days": saved.get("overview_recent_days", project_focus.DEFAULT_RECENT_DAYS),
                             "few": saved.get("overview_few", project_focus.DEFAULT_FEW)}
        self._board_filter = saved.get("overview_category") or ALL
        self._board_filters = []
        self._sidebar = self._build_sidebar()
        self._tools = {}
        self._projects = RowsModel(("pid", "name", "sub", "client", "date", "tint", "badge", "archived",
                                    "sandbox", "starred"), self)
        self._rows = RowsModel(("pid", "name", "sub", "step", "stepColor", "starred"), self)
        self._boardRead.connect(self._accept_board)
        self._detailsRead.connect(self._accept_details)
        self._apply_category()

    # ----- sidebar

    def _build_sidebar(self):
        layout = pipeline_layout.current_layout()
        out = []
        for key in ("categories", "operations"):
            items = []
            for name in pipeline_layout.section_items(layout, key):
                entry = PIPELINE_CATEGORIES.get(name.upper())
                if entry:
                    items.append({"key": name.upper(), "name": entry["name"], "icon": entry["icon"],
                                  "color": CATEGORIES[name]["color"],
                                  "banner": pipeline_layout.item_style(layout, name)
                                  == pipeline_layout.STYLE_BANNER})
            out.append({"title": pipeline_layout.section_title(layout, key), "items": items})
        return out

    def _tools_for(self, key):
        if key not in self._tools:
            data = PIPELINE_CATEGORIES[key]
            groups = [{"title": "", "scripts": data["scripts"]}] + [
                {"title": s["name"], "scripts": s["scripts"]} for s in data["subcategories"].values()]
            self._tools[key] = [
                {"title": g["title"], "tools": [
                    {"name": s["name"], "icon": s["icon"], "hint": s["description"]}
                    for s in g["scripts"].values() if s.get("show_in_tools", True)]} for g in groups]
            self._tools[key] = [g for g in self._tools[key] if g["tools"]]
        return self._tools[key]

    # ----- category and project list

    @Slot(str)
    def setCategory(self, key):
        if key != self._category and key in PIPELINE_CATEGORIES:
            self._category = key
            self._apply_category()

    @Slot(int)
    def stepCategory(self, delta):
        keys = [i["key"] for s in self._sidebar for i in s["items"]]
        self.setCategory(keys[(keys.index(self._category) + delta) % len(keys)])

    def _apply_category(self):
        if self.view == "projects":
            self._fill_projects()
        elif self.view == "overview":
            self.refreshBoard()
        self.categoryChanged.emit()

    def _fill_projects(self, force=False):
        source = (self.db.search_projects(self._search, include_archived=True) if self._search
                  else self.db.get_all_projects(status="all"))
        rows, _ = project_listing.visible_projects(
            source, statuses=self._statuses, scopes=self._scopes,
            selected={PIPELINE_CATEGORIES[self._category]["category_key"]}, subtype="all",
            column="date", reverse=True, keep_id=None)
        self._projects.set_rows([self._card(p) for p in rows], force)
        self.projectsChanged.emit()
        ids = [p["id"] for p in rows]
        if self._selected not in ids:
            self.select(ids[0] if ids else "")

    @staticmethod
    def _card(p):
        info = project_type_info(p.get("project_type", ""))
        style = kind_style("Physical", project_listing.physical_kind(p)) if info.get("category") == "Physical" else None
        style = style or {"badge": info.get("badge", ""), "color": info.get("color", MUTED)}
        meta = p.get("metadata") or {}
        location = meta.get("location", "")
        photo = p.get("project_type") == "Photo"
        return {"pid": p["id"], "name": p.get("project_name") or "-", "client": p.get("client_name") or "",
                "sub": (f"\U0001F4CD {location}" if location else "") if photo else p.get("client_name") or "",
                "date": p.get("date_created") or "", "tint": style["color"],
                "badge": (style["badge"] or "").upper(), "archived": p.get("status") == "archived",
                "sandbox": project_focus.is_sandbox(p), "starred": project_focus.is_starred(p)}

    @Slot(str)
    def setSearch(self, text):
        self._search = text.strip()
        if self.view == "projects":
            self._fill_projects()

    @Slot(str)
    def toggleStatus(self, name):
        self._statuses ^= {name}
        self._fill_projects() if self.view == "projects" else self.projectsChanged.emit()

    @Slot(str)
    def toggleScope(self, name):
        self._scopes = (self._scopes ^ {name}) or {name}
        self._fill_projects() if self.view == "projects" else self.projectsChanged.emit()

    # ----- Overview board

    def _compute_board(self):
        log = project_focus.activity_log()
        projects = self.db.data["projects"]
        settings = {"categories": [CREATIVE_CATEGORIES[i["key"]]["category_key"]
                                   for s in self._sidebar for i in s["items"] if i["key"] in CREATIVE_CATEGORIES]}
        return project_focus.pick_board(projects, {p["id"]: log.get(p["id"]) for p in projects},
                                        **settings, **self._board_rules)

    @Slot()
    def refreshBoard(self, force=False, read=True):
        self._board = self._compute_board()
        self._fill_board(force)
        if read:
            self._read_board()

    def _fill_board(self, force=False):
        columns = self._board.columns
        self._board_filters = [{"key": ALL, "name": "All projects", "count": self._board.count,
                                "color": ACCENT}] + [
            {"key": c.category, "name": category_display_name(c.category), "count": len(c.picks),
             "color": CATEGORIES[c.category]["color"]} for c in columns]
        picks = [p for c in columns if self._board_filter in (ALL, c.category) for p in c.picks]
        picks.sort(key=lambda p: (not p.starred, -(p.when or 0), (p.project.get("project_name") or "").lower()))
        rows = []
        for pick in picks:
            p = pick.project
            parts = [p.get("client_name") or ""]
            if self._board_filter == ALL:
                parts.append(category_display_name(project_focus.category_of(p) or ""))
            if pick.when is not None:
                when = project_focus.describe_when(pick.when)
                parts.append(f"dated {when}" if pick.what == "Project date" else f"{pick.what} {when}")
            step, color = next_step_line(self._states.get(p["id"]), p)
            rows.append({"pid": p["id"], "name": p.get("project_name") or "-", "step": step, "stepColor": color,
                         "sub": " \u00b7 ".join(x for x in parts if x), "starred": pick.starred})
        self._rows.set_rows(rows, force)
        self.boardChanged.emit()
        ids = [r["pid"] for r in rows]
        if self.view == "overview" and self._selected not in ids:
            self.select(ids[0] if ids else "")

    def _read_board(self):
        """Read the board's project folders on a thread; the result comes back as a signal."""
        if self._reading:
            self._read_again = True
            return
        self._reading = True
        picks = [copy.deepcopy(p.project) for c in self._board.columns for p in c.picks]
        paths = {p["id"]: folder_candidates(p, get_rack_settings) for p in picks}

        def work():
            states, folders = {}, {}
            for p in picks:
                try:
                    folders[p["id"]] = existing_folder(paths[p["id"]])
                    states[p["id"]] = project_workflow.assess(p, folders[p["id"]])
                except Exception as exc:
                    print(f"Could not read {p['id']}: {exc}")
                    states[p["id"]] = None
            self._boardRead.emit((states, folders))

        threading.Thread(target=work, daemon=True).start()

    @Slot(object)
    def _accept_board(self, result):
        self._reading = False
        self._states.update(result[0])
        self._folders.update(result[1])
        self._fill_board()
        if self._read_again:
            self._read_again = False
            self._read_board()

    @Slot(str)
    def setBoardFilter(self, key):
        self._board_filter = key
        self._fill_board()

    # ----- selected project

    @Slot(str)
    def select(self, pid):
        if pid == self._selected and self._details:
            return
        self._selected = pid
        self._generation += 1
        project = self.db.get_project_by_id(pid) if pid else None
        self._details = self._describe(project, self._states.get(pid)) if project else {}
        self.detailsChanged.emit()
        if project:
            row, paths, generation = copy.deepcopy(project), folder_candidates(project, get_rack_settings), self._generation

            def work():
                folder, state = existing_folder(paths), None
                try:
                    state = project_workflow.assess(row, folder)
                except Exception as exc:
                    print(f"Could not read {pid}: {exc}")
                self._detailsRead.emit(generation, folder, state)

            threading.Thread(target=work, daemon=True).start()

    @Slot(int, object, object)
    def _accept_details(self, generation, folder, state):
        if generation != self._generation:
            return      # another project was selected meanwhile
        self._folders[self._selected] = folder
        self._states[self._selected] = state
        details = self._describe(self.db.get_project_by_id(self._selected), state)
        if details != self._details:
            self._details = details
            self.detailsChanged.emit()

    def _describe(self, p, state):
        look = {project_workflow.DONE: ("\u2713", SUCCESS), project_workflow.NEXT: ("\u25cf", ACCENT),
                project_workflow.SKIPPED: ("\u2013", MUTED), project_workflow.BLOCKED: ("!", WARNING),
                project_workflow.UNKNOWN: ("?", WARNING)}
        steps = [{"name": s.name, "note": s.reason or s.note or "", "next": s.state == project_workflow.NEXT,
                  "mark": look.get(s.state, ("\u25cb", MUTED))[0], "color": look.get(s.state, ("", MUTED))[1]}
                 for s in (state.steps if state else [])]
        return {"pid": p["id"], "name": p.get("project_name") or "-", "client": p.get("client_name") or "",
                "category": category_display_name(archive_category(p.get("project_type", "")) or ""),
                "date": p.get("date_created") or "", "status": p.get("status") or "",
                "starred": project_focus.is_starred(p), "notes": p.get("notes") or "", "steps": steps,
                "done": state.done_count if state else 0, "required": state.required_count if state else 0,
                "folder": self._folders.get(p["id"]) or p.get("path") or ""}

    @Slot()
    def toggleStar(self):
        if not self._selected:
            return
        on = project_focus.toggle_star(self.db, self._selected)
        self._details = dict(self._details, starred=on)
        self.detailsChanged.emit()
        self.refreshBoard(read=False)
        if self.view == "projects":
            self._fill_projects()
        self.say(("Starred" if on else "Star removed") + " in the prototype's copy only")

    @Slot()
    def openFolder(self):
        folder = self._details.get("folder")
        if folder:
            opened = QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
            self.say(f"Opened {folder}" if opened else f"Could not open {folder}")

    @Slot(str)
    def runTool(self, name):
        self.say(f"{name}: tools don't run from the prototype")

    @Slot(str)
    def say(self, text):
        self._status = text
        self.statusChanged.emit()

    @Slot(str, result=int)
    def projectIndex(self, pid):
        return next((i for i, r in enumerate(self._projects.rows) if r["pid"] == pid), -1)

    @Slot(str, result=int)
    def boardIndex(self, pid):
        return next((i for i, r in enumerate(self._rows.rows) if r["pid"] == pid), -1)

    # ----- properties

    @Property(str, notify=categoryChanged)
    def view(self):
        return ("overview" if self._category == "OVERVIEW"
                else "projects" if self._category in CREATIVE_CATEGORIES else "other")

    category = Property(str, lambda s: s._category, notify=categoryChanged)
    categoryName = Property(str, lambda s: PIPELINE_CATEGORIES[s._category]["name"], notify=categoryChanged)
    tools = Property("QVariantList", lambda s: s._tools_for(s._category), notify=categoryChanged)
    sidebar = Property("QVariantList", lambda s: s._sidebar, constant=True)
    version = Property(str, lambda s: APP_VERSION, constant=True)
    projects = Property(QObject, lambda s: s._projects, constant=True)
    board = Property(QObject, lambda s: s._rows, constant=True)
    projectCount = Property(int, lambda s: len(s._projects.rows), notify=projectsChanged)
    statuses = Property("QVariantList", lambda s: sorted(s._statuses), notify=projectsChanged)
    scopes = Property("QVariantList", lambda s: sorted(s._scopes), notify=projectsChanged)
    boardFilters = Property("QVariantList", lambda s: s._board_filters, notify=boardChanged)
    boardFilter = Property(str, lambda s: s._board_filter, notify=boardChanged)
    details = Property("QVariantMap", lambda s: s._details, notify=detailsChanged)
    selected = Property(str, lambda s: s._selected or "", notify=detailsChanged)
    status = Property(str, lambda s: s._status, notify=statusChanged)
