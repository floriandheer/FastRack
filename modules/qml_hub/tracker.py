"""The project list and the Selected Project panel.

What happens to projects is ProjectTrackerApp's own code (see _BORROWED); this class holds the state those methods
expect and turns it into models for Projects.qml and Details.qml.
"""
import inspect
import os
import threading

from PySide6.QtCore import Property, QObject, Signal, Slot

import fastrack_project_explorer as fpe
import project_focus
import project_listing
import project_workflow
from pipeline_categories import archive_category, category_color, category_emoji, kind_style, project_type_info
from project_reads import SelectionReader
from shared_logging import get_logger
from shared_project_db import ProjectDatabase
from ui_pipeline_categories import PIPELINE_CATEGORIES
from ui_project_details import ProjectDetailsMixin, ensure_project_details, project_details_exists
from ui_session_state import CHANGE_SCOPES

from . import bridge
from .runtime import RowsModel, Var

logger = get_logger("project_tracker")

_BORROWED = (
    # the project you were on
    "_memory_key", "_remember_project", "_save_remembered", "_session_project", "focus_project", "_stay_on",
    # filters
    "_get_active_statuses", "_statuses_show", "_status_key", "_is_personal_project", "_show_view_of", "_VIEW_LABELS",
    "set_scopes", "_on_filter_changed",
    # folders and tools
    "_rack_settings", "_folder_candidates", "_resolve_project_folder", "_matching_actions", "_run_project_action_for",
    "_run_project_action", "_open_folder", "_open_project_folder", "_open_in_file_manager", "_find_project_script",
    "_open_path_in_explorer", "_get_path_for_type", "_copy_path_to_clipboard", "_can_invoice_project",
    # changes to a project
    "toggle_star", "_rename_project", "archive_project", "_archive_project", "_unarchive_project", "_promote_project",
    "_log_to_category_notes", "_open_website", "_edit_website_url", "_open_document", "_open_project_details",
    "_fetch_and_open_document", "_open_order_details", "_invoice_clicked", "_open_invoice",
    # workflow
    "_assess_workflow", "_set_step_ticked", "_run_workflow_step", "_run_next_step", "_recheck_step_for_launch",
    "_workflow_signature", "_has_next_step", "refresh_and_import", "sync_projects",
)


def _borrow(cls):
    for name in _BORROWED:
        setattr(cls, name, inspect.getattr_static(fpe.ProjectTrackerApp, name))
    return cls


class _Shown:
    """details_sections as refresh_progress() asks it: always there."""
    @staticmethod
    def winfo_manager():
        return "qml"


STEP_LOOK = ProjectDetailsMixin._STEP_LOOK


def card(project):
    """What a project's card and list row show (the rules of ui_project_grid)."""
    info = project_type_info(project.get("project_type", ""))
    style = info
    if info.get("category") == "Physical":
        style = kind_style("Physical", project_listing.physical_kind(project)) or info
    location = (project.get("metadata") or {}).get("location", "")
    client = project.get("client_name") or ""
    photo = project.get("project_type") == "Photo"
    return {"pid": project["id"], "name": project.get("project_name") or "-", "client": client,
            "sub": (f"\U0001F4CD {location}" if location else "") if photo else client,
            "date": project.get("date_created") or "", "tint": style.get("color", "#8b949e"),
            "badge": (style.get("badge") or "").upper(), "archived": project.get("status") == "archived",
            "sandbox": project_focus.is_sandbox(project), "starred": project_focus.is_starred(project),
            "variant": ""}


def step_row(step):
    glyph, color, name_color = STEP_LOOK[step.state]
    note = step.reason or step.note or ""
    waiting = step.state in (project_workflow.NEXT, project_workflow.TODO)
    if step.optional and waiting:
        note = f"Optional \u00b7 {note}" if note else "Optional"
    return {"key": step.key, "mark": glyph or "\u25cb", "color": color, "name": step.name, "nameColor": name_color,
            "note": note, "next": step.state == project_workflow.NEXT, "ticked": step.ticked,
            "tickable": bool(step.allow_tick and (step.ticked or waiting))}


@_borrow
class Tracker(QObject):
    listChanged = Signal()
    selectionChanged = Signal()
    detailsChanged = Signal()
    settingsChanged = Signal()
    deckRequested = Signal(str)
    _variantsRead = Signal(int, object)

    PROJECT_ROLES = ("pid", "name", "sub", "client", "date", "tint", "badge", "archived", "sandbox", "starred", "variant")

    def __init__(self, root, session, status, hint):
        super().__init__()
        self.root, self.session = root, session
        self.status_callback, self.hint_callback = status, hint
        self.db, self.settings = ProjectDatabase(), fpe.TrackerSettings()
        self.creation = None                        # set by the hub
        self.on_star_changed = self.open_invoice_manager = self.on_show_project = None
        self._statusbar = status
        self.selected_project, self.selected_ids, self._anchor = None, [], None
        self.selected_categories = set()
        remembered = self.settings.get("remembered_projects", {})
        self._remembered_projects = dict(remembered) if isinstance(remembered, dict) else {}
        self._remember_job = self._keep_visible_id = self._details_shown_for = None
        self._sync_running = False
        saved = self.settings.get("filter_statuses") or []
        self.filter_toggles = {k: Var(value=k in saved) for k in ("active", "sandbox", "archived")}
        self.filter_scopes = set(session.scopes)
        self.filter_physical_subtype = Var(value="all")
        self._search = ""
        self.sort_column, self.sort_reverse = "date", True
        self.listed = []
        self._variants, self._variant_token = {}, 0
        self._workflow = self._detail_data = None
        self._current_active_path = self._current_raw_path = None
        self.details_sections = _Shown()
        self._reader = SelectionReader(root, fpe._read_project_details, self._accept_details)
        self._projects = RowsModel(self.PROJECT_ROLES, self)
        self._variantsRead.connect(self._accept_variants)
        session.add_listener(self._session_changed)

    # ----- what the borrowed methods call back

    def _update_status(self, message, kind="info"):
        if message:
            logger.info(message)
            self._statusbar(message, kind)

    def _update_filter_button_styles(self):
        self.listChanged.emit()

    def _session_changed(self, change):
        if change == CHANGE_SCOPES:
            self.filter_scopes = set(self.session.scopes)
            if "client" not in self.filter_scopes:
                self.filter_physical_subtype.set("all")
            self.refresh_project_list()

    def _selected_projects(self):
        by_id = {p["id"]: p for p in self.listed}
        return [by_id[i] for i in self.selected_ids if i in by_id] or (
            [self.selected_project] if self.selected_project else [])

    def _redraw_list_names(self, _ids):
        self._fill()

    def _populate_grid(self):
        pass

    def _show_star(self, _project):
        self.detailsChanged.emit()

    @property
    def view_mode(self):
        return Var(value=self.settings.get("view_mode", "list"))

    @property
    def grid_selected_indices(self):
        return set()

    def select_project_by_id(self, pid):
        if not any(p["id"] == pid for p in self.listed):
            return False
        self.choose(pid, "")
        return True

    def _select_project_by_path(self, path):
        target = os.path.normcase(self.db.normalize_path(path)) if path else None
        match = next((p for p in self.listed if os.path.normcase(p.get("path", "")) == target), None)
        if match:
            self.choose(match["id"], "")

    def _clear_details(self):
        """After a rename: show the project again under its new name."""
        pid = (self.selected_project or {}).get("id")
        self._details_shown_for = None
        if not (pid and self.select_project_by_id(pid)):
            self._show(None)

    def _display_project_details(self, project):
        self._show(project)

    def _invalidate_details(self):
        self._reader.cancel()

    def _show_workflow(self, _project, state=None):
        self._workflow = state
        self.detailsChanged.emit()

    def _populate_actions_section(self, _project, *, actions=None):
        self.detailsChanged.emit()

    def _notify_details_changed(self):
        self.detailsChanged.emit()

    def _request_details(self, project):
        self._reader.request(project, self._folder_candidates(project))

    @Slot()
    def refresh_progress(self):
        if self.selected_project:
            self._request_details(self.selected_project)

    # ----- the list

    def set_categories(self, names):
        self.selected_categories = {n for n in names if n}
        if self.selected_categories != {"Physical"}:
            self.filter_physical_subtype.set("all")
        self.refresh_project_list()

    def refresh_project_list(self):
        enabled = self._get_active_statuses()
        if self._search:
            source = self.db.search_projects(self._search, include_archived=bool(enabled & {"archived", "sandbox"}))
        else:
            source = self.db.get_all_projects(status="all")
        self.listed, _ = project_listing.visible_projects(
            source, statuses=enabled, scopes=self.filter_scopes, selected=self.selected_categories,
            subtype=self.filter_physical_subtype.get(), column=self.sort_column, reverse=self.sort_reverse,
            keep_id=self._keep_visible_id)
        self._fill()
        ids = {p["id"]: p for p in self.listed}
        kept = [i for i in self.selected_ids if i in ids]
        wanted = (self.selected_project or {}).get("id")
        if wanted not in ids:
            wanted = self._remembered_projects.get(self._memory_key())
        if wanted in ids:
            self.selected_ids = kept if wanted in kept else [wanted]
            if ids[wanted] is not self._details_shown_for:
                self._show(ids[wanted])
        else:
            self.selected_ids = []
            self._show(None)
        self.selectionChanged.emit()
        self.listChanged.emit()

    def _fill(self):
        rows = [card(p) for p in self.listed]
        web = {}
        for row, project in zip(rows, self.listed):
            if archive_category(project.get("project_type", "")) == "Web":
                paths = self._folder_candidates(project)
                row["variant"] = self._variants.get(paths, "")
                web[row["pid"]] = paths
        self._projects.set_rows(rows)
        self._variant_token += 1
        if web:
            token = self._variant_token

            def work():
                found = {}
                for paths in web.values():
                    if token != self._variant_token:
                        return
                    try:
                        found[paths] = "WordPress" if fpe.ProjectTrackerApp._check_wordpress(paths) else "Static"
                    except Exception as exc:
                        logger.debug(f"No website type for {paths}: {exc}")
                self._variantsRead.emit(token, found)

            threading.Thread(target=work, daemon=True).start()

    @Slot(int, object)
    def _accept_variants(self, token, found):
        self._variants.update(found)
        if token == self._variant_token:
            rows = [dict(r) for r in self._projects.rows]
            for row, project in zip(rows, self.listed):
                row["variant"] = found.get(self._folder_candidates(project), row["variant"])
            self._projects.set_rows(rows)

    @Slot(str, str)
    def choose(self, pid, modifier):
        """Select a listed project; modifier "ctrl" toggles it, "shift" extends from the last plain click."""
        ids = [p["id"] for p in self.listed]
        if pid not in ids:
            return
        if modifier == "ctrl":
            if pid in self.selected_ids and len(self.selected_ids) > 1:
                self.selected_ids = [i for i in self.selected_ids if i != pid]
                pid = self.selected_ids[-1]
            else:
                self.selected_ids = [i for i in self.selected_ids if i != pid] + [pid]
            self._anchor = pid
        elif modifier == "shift" and self._anchor in ids:
            a, b = sorted((ids.index(self._anchor), ids.index(pid)))
            self.selected_ids = [i for i in ids[a:b + 1] if i != pid] + [pid]
        else:
            self.selected_ids, self._anchor = [pid], pid
        project = self.listed[ids.index(pid)]
        if project is not self.selected_project or project is not self._details_shown_for:
            self._show(project)
        self.selectionChanged.emit()

    @Slot(str)
    def setSearch(self, text):
        self._search = text.strip()
        self.refresh_project_list()

    @Slot(str)
    def toggleStatus(self, name):
        self.filter_toggles[name].set(not self.filter_toggles[name].get())
        self._on_filter_changed()

    @Slot(str)
    def setSubtype(self, name):
        self.filter_physical_subtype.set(name)
        self.refresh_project_list()

    @Slot(str)
    def sortBy(self, column):
        self.sort_reverse = not self.sort_reverse if column == self.sort_column else column == "date"
        self.sort_column = column
        self.refresh_project_list()

    @Slot(str, "QVariant")
    def setSetting(self, key, value):
        if key in ("view_mode", "grid_scale", "list_scale", "details_collapsed") and self.settings.get(key) != value:
            self.settings.set(key, value)
            self.settingsChanged.emit()

    # ----- the Selected Project panel

    def _show(self, project):
        self.selected_project = self._details_shown_for = project
        self._detail_data = self._workflow = None
        self._current_active_path = self._current_raw_path = None
        if project is None:
            self._reader.cancel()
        else:
            self._request_details(project)
            self._remember_project(project)
            stored = self._current_raw_path = project.get("path", "")
            if project.get("status", "active") == "active":
                self._current_active_path = stored
                try:
                    settings = self._rack_settings()
                    self._current_active_path = settings.convert_to_work_drive_path(stored)
                    drive = settings.get_work_drive()
                    if stored.upper().startswith(drive.upper()):
                        self._current_raw_path = settings.get_active_base() + stored[len(drive):]
                except Exception:
                    logger.debug("Could not translate project paths", exc_info=True)
        self.detailsChanged.emit()

    def _accept_details(self, snapshot, details):
        if self.selected_project and snapshot["id"] == self.selected_project["id"]:
            self._detail_data, self._workflow = details, details.workflow
            self.detailsChanged.emit()

    @Property("QVariantMap", notify=detailsChanged)
    def details(self):
        p, data, state = self.selected_project, self._detail_data, self._workflow
        if not p:
            return {}
        meta = p.get("metadata") or {}
        info = project_type_info(p.get("project_type", ""))
        physical, web = info.get("category") == "Physical", info.get("category") == "Web"
        order = meta.get("woo_order_number", "")
        facts = [("Type", f"Physical - {project_listing.physical_kind(p)}" if physical else info["name"]),
                 ("Date", p.get("date_created", "")), ("Status", (p.get("status") or "").capitalize()),
                 ("Location", meta.get("location", "")), ("Order", f"#{order}" if order else "")]
        active = p.get("status", "active") == "active"
        step = state.next_step if state else None
        return {
            "pid": p["id"], "name": p.get("project_name") or "-", "client": p.get("client_name") or "",
            "facts": [{"label": k, "value": str(v)} for k, v in facts if v], "notes": p.get("notes") or "",
            "activePath": self._current_active_path or "", "rawPath": self._current_raw_path or "",
            "web": web, "website": (data.website if data else "") or "", "starred": project_focus.is_starred(p),
            "active": active, "archived": p.get("status") == "archived",
            "sandbox": project_focus.is_sandbox(p), "order": bool(order),
            "hasDetails": data.has_details if data else True, "canInvoice": bool(order or (data and data.can_invoice)),
            "steps": [step_row(s) for s in state.steps] if state else [], "complete": bool(state and state.complete),
            "done": state.done_count if state else 0, "required": state.required_count if state else 0,
            "nextStep": step.name if step else "", "nextConfirm": bool(step and step.action == "confirm"),
            "nextTickable": bool(step and step.allow_tick),
            "actions": self.action_rows(p, data.actions if data else [])}

    @staticmethod
    def action_rows(_project, actions):
        return [{"name": s.get("name", key), "icon": s.get("icon", ""), "key": key,
                 "color": category_color(cat.capitalize()) or "#238636"} for cat, key, _sub, s in actions]

    @Slot(str)
    def do(self, command):
        """A button of the panel, by name. Everything here asks before it moves or renames anything."""
        project = self.selected_project
        if project is None:
            self._update_status("Select a project first")
            return
        commands = {
            "open": self._open_folder, "rename": self._rename_project, "archive": self._archive_project,
            "restore": self._unarchive_project, "promote": self._promote_project, "log": self._log_to_category_notes,
            "website": self._open_website, "editWebsite": self._edit_website_url, "document": self._open_project_details,
            "order": self._open_order_details, "invoice": self._invoice_clicked, "nextStep": self._run_next_step,
            "record": self.open_project_record, "print": lambda: self._window("print", project["id"]),
            "deck": lambda: self.deckRequested.emit(project["id"]), "star": self.toggle_star,
            "openActive": lambda: self._open_path_in_explorer("active"),
            "openRaw": lambda: self._open_path_in_explorer("raw"),
            "copyActive": lambda: self._copy_path_to_clipboard("active"),
            "copyRaw": lambda: self._copy_path_to_clipboard("raw"),
        }
        commands[command]()

    @Slot()
    def star(self):
        self.toggle_star()

    @Slot(str, bool)
    def tick(self, key, ticked):
        self._set_step_ticked(key, ticked)

    @Slot(str, str)
    def runAction(self, pid, key):
        project = self.db.get_project_by_id(pid)
        script = self._find_project_script(project, key) if project else None
        if script:
            self._run_project_action_for(project, script)

    @Slot(str, result="QVariantMap")
    def deck(self, pid):
        """A small window with one project's folder and tools."""
        project = self.db.get_project_by_id(pid)
        if project is None:
            return {}
        folder = self._resolve_project_folder(project)
        return {"pid": pid, "name": project.get("project_name") or "-", "client": project.get("client_name") or "",
                "icon": category_emoji(archive_category(project.get("project_type", "")) or "") or "",
                "date": project.get("date_created") or "",
                "actions": self.action_rows(project, self._matching_actions(project, folder, {}))}

    @Slot(str)
    def openFolderOf(self, pid):
        project = self.db.get_project_by_id(pid)
        if project:
            self._open_project_folder(project)

    # ----- windows still drawn by Tk, in a process of their own

    def _window(self, name, *args):
        bridge.open_window(self.root, name, *args, status=self._update_status, done=self.reload)

    @Slot(str)
    def openRecord(self, pid):
        self.open_project_record(pid)

    def open_project_record(self, project_id=None):
        project_id = project_id or (self.selected_project or {}).get("id")
        if project_id:
            self._window("record", project_id)
        else:
            self._update_status("Select a project first")

    def _open_project_invoice(self, project, state=None, after=None):
        if not project or not self._can_invoice_project(project):
            return False
        project_focus.note_activity(project, "Invoiced")
        self._window("invoice", project["id"])
        return True

    def reload(self):
        """Another process may have saved projects: read the store again."""
        self.db.reload()
        self.settings.settings = self.settings._load()
        self.refresh_project_list()
        if callable(self.on_star_changed):
            self.on_star_changed()

    # ----- after the New project form

    def register_created(self, data):
        """Save a project the form made. Its folder exists already."""
        from tkinter import messagebox
        try:
            pid = self.db.register_project(data)
        except Exception as exc:
            logger.error(f"Failed to register project in database: {exc}")
            messagebox.showerror("Project registration failed", "The folder was created, but the project could not be "
                                 f"saved.\n{data.get('path')}\n\n{exc}")
            self.db.reload()
            return False
        project_focus.note_activity({"id": pid}, "Created")
        self._update_status(f"Created project: {data.get('project_name')}", "success")
        query = self._search.lower()
        if query and not any(query in data.get(k, "").lower() for k in ("project_name", "client_name")):
            self._search = ""
        self.filter_physical_subtype.set("all")
        self.focus_project(pid)
        self._show_view_of(self.db.get_project_by_id(pid) or data)
        self._keep_visible_id = None        # listed by the filters, not only because it is new
        return True

    # ----- properties

    projects = Property(QObject, lambda s: s._projects, constant=True)
    selectedIds = Property("QVariantList", lambda s: s.selected_ids, notify=selectionChanged)
    selected = Property(str, lambda s: (s.selected_project or {}).get("id") or "", notify=selectionChanged)
    statuses = Property("QVariantList", lambda s: sorted(s._get_active_statuses()), notify=listChanged)
    search = Property(str, lambda s: s._search, notify=listChanged)
    subtype = Property(str, lambda s: s.filter_physical_subtype.get(), notify=listChanged)
    showSubtypes = Property(bool, lambda s: s.selected_categories == {"Physical"} and "client" in s.filter_scopes,
                            notify=listChanged)
    sortColumn = Property(str, lambda s: s.sort_column, notify=listChanged)
    sortReverse = Property(bool, lambda s: s.sort_reverse, notify=listChanged)
    canCreate = Property(bool, lambda s: len(s.selected_categories) == 1, notify=listChanged)
    gridView = Property(bool, lambda s: s.settings.get("view_mode", "list") == "grid", notify=settingsChanged)
    gridScale = Property(int, lambda s: int(s.settings.get("grid_scale", 100)), notify=settingsChanged)
    listScale = Property(int, lambda s: int(s.settings.get("list_scale", 100)), notify=settingsChanged)
    detailsCollapsed = Property(bool, lambda s: bool(s.settings.get("details_collapsed", False)), notify=settingsChanged)
