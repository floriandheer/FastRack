"""The project list and the Selected Project panel, which the Overview has too.

What happens to projects is in project_commands.py; this class holds the state those methods expect and turns it into
models for Projects.qml and Details.qml.
"""
import os
import threading
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

import project_focus
import project_listing
import project_workflow
import shared_receipt_printer as receipt_printer
from invoice_manager.order_project_linker import get_website_url, resolve_or_migrate_project_details
from pipeline_categories import archive_category, category_color, category_display_name, category_emoji, project_type_info
from project_commands import ProjectCommands, TrackerSettings, _read_project_details
from project_paths import existing_folder
from project_reads import SelectionReader
from shared_logging import get_logger
from shared_project_db import ProjectDatabase
from shared_tool_command import tool_command
from ui_pipeline_categories import PIPELINE_CATEGORIES, all_tool_refs, resolve_tool_ref
from ui_script_runner import console_python
from ui_session_state import CHANGE_SCOPES

from . import cards, covers, tkqt
from .runtime import RowsModel, Var

logger = get_logger("project_tracker")


class _Shown:
    """details_sections as refresh_progress() asks it: always there."""
    @staticmethod
    def winfo_manager():
        return "qml"


CHANGING = {"rename", "archive", "restore", "promote", "nextStep"}      # what the Overview's rows also show


def step_row(step):
    glyph, color, name_color = cards.STEP_LOOK[step.state]
    note = step.reason or step.note or ""
    waiting = step.state in (project_workflow.NEXT, project_workflow.TODO)
    if step.optional and waiting:
        note = f"Optional \u00b7 {note}" if note else "Optional"
    return {"key": step.key, "mark": glyph or "\u25cb", "color": color, "name": step.name, "nameColor": name_color,
            "note": note, "next": step.state == project_workflow.NEXT, "ticked": step.ticked,
            "tickable": bool(step.allow_tick and (step.ticked or waiting))}


class Tracker(ProjectCommands, QObject):
    listChanged = Signal()
    selectionChanged = Signal()
    detailsChanged = Signal()
    settingsChanged = Signal()
    deckRequested = Signal(str)
    worked = Signal(str)                            # one of CHANGING, or a ticked step, was done to this project
    reveal = Signal(bool)                           # scroll to the selected project; True: this is another list
    _found = Signal(int, object)

    def __init__(self, root, session, status, hint):
        super().__init__()
        self.root, self.session = root, session
        self.status_callback, self.hint_callback = status, hint
        self.db, self.settings = ProjectDatabase(), TrackerSettings()
        self.creation = self.jobs = self.recents = None     # set by the hub
        self.on_star_changed = self.open_invoice_manager = self.on_show_project = None
        self._record_windows, self._receipt = {}, None
        self._statusbar = status
        self.selected_project, self.selected_ids, self._anchor = None, [], None
        self.listing = True                         # the list is in front. Elsewhere it doesn't say what is selected
        self.selected_categories = set()
        remembered = self.settings.get("remembered_projects", {})
        self._remembered_projects = dict(remembered) if isinstance(remembered, dict) else {}
        self._remember_job = self._keep_visible_id = self._details_shown_for = None
        self._sync_running = False
        saved = self.settings.get("filter_statuses") or ["active"]
        # One status or all of them. The Tk hub can also save two: then all, so that nothing you saw there is hidden.
        self.filter_toggles = {k: Var(value=len(saved) > 1 or k in saved) for k in ("active", "sandbox", "archived")}
        self.filter_scopes = set(session.scopes)
        self.filter_physical_subtype = Var(value="all")
        self._search = ""
        self.sort_column, self.sort_reverse = "date", True
        self.listed = []
        self.rows, self._columns, self._column = [], 1, None
        self._extras, self._look = {}, 0            # what looking in the projects' folders found, by project
        self._workflow = self._detail_data = self._go_on = None
        self.details_sections = _Shown()
        self._reader = SelectionReader(root, _read_project_details, self._accept_details)
        self._views = {name: RowsModel(("heading", "count", "cells"), self, id_key=None) for name in ("grid", "list")}
        self._found.connect(self._accept_found)
        self._look_soon = QTimer(self, singleShot=True, interval=150)       # not while the list is being drawn
        self._look_soon.timeout.connect(self._start_looking)
        session.add_listener(self._session_changed)

    # ----- what ProjectCommands calls back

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
        self.reveal.emit(False)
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
        if not self.listing:
            self._show(self.db.get_project_by_id(pid) if pid else None)
        elif not (pid and self.select_project_by_id(pid)):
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
        enabled, before = self._get_active_statuses(), (self.selected_ids, [p["id"] for p in self.listed])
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
        if self.listing and wanted not in ids:
            wanted = self._remembered_projects.get(self._memory_key())
        if not self.listing:            # the Overview's project, or the one Business is about, stays selected
            project = self.db.get_project_by_id(wanted) if wanted else None
            self.selected_ids = [wanted] if project else []
            if project is not self._details_shown_for:
                self._show(project)
        elif wanted in ids:
            self.selected_ids = kept if wanted in kept else [wanted]
            if ids[wanted] is not self._details_shown_for:
                self._show(ids[wanted])
            elif self._remembered_projects.get(self._memory_key()) != wanted:
                self._remember_project(ids[wanted])     # it was selected on the Overview
        else:
            self.selected_ids = []
            self._show(None)
        self.selectionChanged.emit()
        self.listChanged.emit()
        if before != (self.selected_ids, list(ids)):
            self.reveal.emit(True)

    def _fill(self):
        self._draw()
        self._look += 1
        self._look_soon.start()

    def _start_looking(self):
        kinds = {p["id"]: archive_category(p.get("project_type", "")) for p in self.listed}
        wanted = [(dict(p), self._folder_candidates(p)) for p in self.listed if kinds[p["id"]] in ("Web", "Photo")]
        if wanted:
            threading.Thread(target=self._look_in_folders, args=(self._look, wanted), daemon=True).start()

    def _draw(self):
        self.rows = [cards.card(p, self.sort_column, self._extras.get(p["id"])) for p in self.listed]
        self._views["list" if self.gridView else "grid"].set_rows([])
        self._lines.set_rows(cards.lines(self.rows, self._columns if self.gridView else 1))

    @property
    def _lines(self):
        """The lines of the view that shows. Each view has its own, so that switching doesn't make either one anew."""
        return self._views["grid" if self.gridView else "list"]

    def _look_in_folders(self, look, wanted):
        """On a thread: the kind of each website, and a cover for each photo project."""
        found, told = {}, time.monotonic()
        for project, paths in wanted:
            if look != self._look:
                return
            try:
                if archive_category(project["project_type"]) == "Web":
                    found[project["id"]] = {"about": "WordPress" if self._check_wordpress(paths) else "Static"}
                else:
                    found[project["id"]] = {"picture": covers.find(project, existing_folder(paths))}
            except Exception as exc:
                logger.debug(f"Could not look in {paths}: {exc}")
            if time.monotonic() - told > 0.2:       # a first cover takes a while: show them as they come
                self._found.emit(look, found)
                found, told = {}, time.monotonic()
        self._found.emit(look, found)

    @Slot(int, object)
    def _accept_found(self, look, found):
        new = {pid: extra for pid, extra in found.items() if self._extras.get(pid) != extra}
        self._extras.update(new)
        if new and look == self._look:
            self._draw()

    @Slot(int)
    def setColumns(self, columns):
        """How many projects fit on a line of the grid."""
        if columns != self._columns:
            self._columns = columns
            if self.gridView:
                self._draw()
                self.reveal.emit(False)

    @Slot(result=int)
    def selectedLine(self):
        """The line the selected project is on, -1 when it isn't listed."""
        return self._place(self.selected)[0]

    def _place(self, pid):
        for i, line in enumerate(self._lines.rows):
            for j, row in enumerate(line["cells"]):
                if row["pid"] == pid:
                    return i, j
        return -1, -1

    @Slot(int, int, bool)
    def step(self, dx, dy, extend):
        """An arrow key. Up and down keep to their column, also past a shorter line."""
        if not self.rows:
            return
        order, (line, column) = [r["pid"] for r in self.rows], self._place(self.selected)
        if line < 0:
            pid, keep = order[0], None
        elif dy:
            keep = column if self._column is None else self._column
            if not 0 <= line + dy < len(self._lines.rows):
                return
            cells = self._lines.rows[line + dy]["cells"]
            pid = cells[min(keep, len(cells) - 1)]["pid"]
        else:
            at, keep = order.index(self.selected) + dx, None
            if not self.gridView or not 0 <= at < len(order):
                return
            pid = order[at]
        self.choose(pid, "shift" if extend else "")
        self._column = keep
        self.reveal.emit(False)

    @Slot(bool)
    def edge(self, last):
        if self.rows:
            self.choose(self.rows[-1 if last else 0]["pid"], "")
            self.reveal.emit(False)

    @Slot(str, str)
    def choose(self, pid, modifier):
        """Select a listed project; modifier "ctrl" toggles it, "shift" extends from the last plain click."""
        ids = [p["id"] for p in self.listed]
        if pid not in ids:
            return
        self._column = None
        if pid != self._keep_visible_id:
            self._keep_visible_id = None        # see _stay_on: until another project is selected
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
    def setStatus(self, name):
        """List only the active, sandbox or archived projects, or "all"."""
        for key, var in self.filter_toggles.items():
            var.set(name in (key, "all"))
        self._keep_visible_id = None        # only what the filter says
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
        if key in ("view_mode", "card_width", "list_scale", "details_collapsed") and self.settings.get(key) != value:
            self.settings.set(key, value)
            if key == "view_mode":
                self._draw()
            self.settingsChanged.emit()

    # ----- the Selected Project panel

    def show_alone(self, project, state=None):
        """Select a project that needn't be in the list, one of the Overview's, or none. `state`: its workflow, if known."""
        self._keep_visible_id = None
        self.selected_ids = [project["id"]] if project else []
        self._show(project, state)
        self.selectionChanged.emit()

    def _show(self, project, state=None):
        self.selected_project = self._details_shown_for = project
        self._detail_data, self._workflow, self._go_on = None, state, None
        if project is None:
            self._reader.cancel()
        else:
            self._request_details(project)
            if self.listing:
                self._remember_project(project)
            else:                       # the current project, but not the one you were on in this category
                self.session.set_project(self._session_project(project))
        self.detailsChanged.emit()

    def _accept_details(self, snapshot, details):
        if self.selected_project and snapshot["id"] == self.selected_project["id"]:
            self._detail_data, self._workflow = details, details.workflow
            self.detailsChanged.emit()
            if self._go_on == snapshot["id"]:
                self._go_on = None
                self.next()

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
            "category": category_display_name(archive_category(p.get("project_type", "")) or ""),
            "facts": [{"label": k, "value": str(v)} for k, v in facts if v], "notes": p.get("notes") or "",
            "web": web, "website": (data.website if data else "") or "", "starred": project_focus.is_starred(p),
            "active": active, "archived": p.get("status") == "archived",
            "sandbox": project_focus.is_sandbox(p), "order": bool(order),
            "hasDetails": data.has_details if data else True, "canInvoice": bool(order or (data and data.can_invoice)),
            "steps": [step_row(s) for s in state.steps] if state else [], "complete": bool(state and state.complete),
            "ready": bool(active and state and state.steps and state.complete and step is None),    # to archive
            "done": state.done_count if state else 0, "required": state.required_count if state else 0,
            "nextStep": step.name if step else "", "nextConfirm": bool(step and step.action == "confirm"),
            "nextTickable": bool(step and step.allow_tick),
            "actions": self.action_rows(p, data.actions if data else [])}

    def action_rows(self, project, actions):
        def hint(script):
            return script.get("description", "") + ("  \u00b7  Right-click: its window" if script.get("job") == "window" else "")
        return [{"name": s.get("name", key), "icon": s.get("icon", ""), "key": key, "hint": hint(s),
                 "running": self.jobs is not None and self.jobs.find(self._job_key(project, key)) is not None,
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
            "record": self.open_project_record, "print": self._print_project_details,
            "deck": lambda: self.deckRequested.emit(project["id"]), "star": self.toggle_star,
        }
        commands[command]()
        if command in CHANGING:
            self.worked.emit(project["id"])

    @Slot()
    def next(self):
        """R: the green button. The next step, or to the archive when every step is done."""
        project, state = self.selected_project, self._workflow
        if project is None:
            self._update_status("Select a project first")
            return
        if state is None and self._detail_data is None:
            self._go_on = project["id"]         # its folder is still being read: then
            return
        name, details = project.get("project_name") or "This project", self.details
        if details["nextStep"]:
            step = self._run_next_step()
            if step is None:
                self._update_status(f"{name}: look at its progress, the next step is another one now", "warning")
            elif step.action == "confirm":
                self._update_status(f"{name}: {step.name}, done", "success")
            self.worked.emit(project["id"])
        elif details["ready"]:
            self.do("archive")
        elif details["archived"]:
            self._update_status(f"{name} is in the archive")
        else:
            stuck = [s for s in (state.steps if state else []) if s.state in (project_workflow.BLOCKED, project_workflow.UNKNOWN)]
            self._update_status(f"{name}: {stuck[0].name}: {stuck[0].reason}" if stuck else f"{name} has no next step", "warning" if stuck else "info")

    @Slot()
    def star(self):
        self.toggle_star()

    @Slot(str, bool)
    def tick(self, key, ticked):
        if self._set_step_ticked(key, ticked):
            self.worked.emit(self.selected_project["id"])

    @Slot(str, str)
    def runAction(self, pid, key):
        project = self.db.get_project_by_id(pid)
        script = self._find_project_script(project, key) if project else None
        if script:
            self._run_project_action_for(project, script)

    @Slot(str, str)
    def openAction(self, pid, key):
        """The window of a tool that runs without one."""
        project = self.db.get_project_by_id(pid)
        script = self._find_project_script(project, key) if project else None
        if script and script.get("job") == "window":
            self._run_project_action_for(project, script, ())

    @staticmethod
    def _job_key(project, key):
        return f"{project['id']}/{key}"

    def _run_project_action_for(self, project, script, window=None):
        """In the bar at the bottom if it can do without a window. window: arguments to open the window it also has."""
        ref = next(ref for ref, _label in all_tool_refs() if resolve_tool_ref(ref)[3] is script)
        self.recents.note(ref, project["id"], window=window is not None)
        category = PIPELINE_CATEGORIES[ref[0]]["category_key"]
        args = list(script.get("script_args") or [])
        if not script.get("job") or window is not None:
            super()._run_project_action_for(project, {**script, "script_args": args + (["--window", *window] if window is not None else [])})
            return
        self.jobs.start(self._job_key(project, ref[2]), script["name"],
                        tool_command(script["path"], self._resolve_project_folder(project), *args, python=console_python()),
                        about=project.get("project_name") or "", icon=script["icon"], color=category_color(category),
                        project=project["id"], again=lambda: self.runAction(project["id"], ref[2]),
                        window=(lambda extra: self._run_project_action_for(project, script, extra)) if script["job"] == "window" else None)
        project_focus.note_activity(project, f"Ran {script['name']}")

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

    # ----- windows, drawn through tkqt

    @Slot(str)
    def openRecord(self, pid):
        self.open_project_record(pid)

    def open_project_record(self, project_id=None):
        tkqt.load("ui_project_record")
        tkqt.load("ui_contact_roles")       # its Contacts button
        return super().open_project_record(project_id)

    def _open_project_invoice(self, project, state=None, after=None):
        tkqt.load("ui_contact_roles")
        return super()._open_project_invoice(project, state, after)

    def _print_project_details(self):
        """The selected project as a receipt, to look at and print: what the panel says about it, its document and its notes."""
        project, shown = self.selected_project, {f["label"]: f["value"] for f in self.details["facts"]}
        text = ""
        try:
            path = resolve_or_migrate_project_details(project)
            if path:
                text = Path(path).read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            logger.warning(f"Could not read project details for printing: {exc}")
        active, stored = self._project_paths(project)
        facts = [(label, shown.get(label, "")) for label in ("Type", "Date", "Status", "Order", "Location")]
        facts += [("Website", get_website_url(project)), ("Path", active or stored)]
        if self._receipt is not None and self._receipt.winfo_exists():
            self._receipt.destroy()             # one at a time, and this one is up to date
        self._receipt = tkqt.load("ui_receipt_preview").ReceiptPrintDialog(
            tkqt.desk(), lambda columns: receipt_printer.project_receipt(project, text, columns, facts),
            title=f"Print - {project.get('project_name', 'Project')}")

    def reload(self):
        """Another process may have saved projects: read the store again."""
        self.db.reload()
        self.settings.settings = self.settings._load()
        self.refresh_project_list()
        self.settingsChanged.emit()         # it may have switched to the other view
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

    gridLines = Property(QObject, lambda s: s._views["grid"], constant=True)
    listLines = Property(QObject, lambda s: s._views["list"], constant=True)
    count = Property(int, lambda s: len(s.listed), notify=listChanged)
    selectedIds = Property("QVariantList", lambda s: s.selected_ids, notify=selectionChanged)
    selected = Property(str, lambda s: (s.selected_project or {}).get("id") or "", notify=selectionChanged)
    status = Property(str, lambda s: "all" if len(on := s._get_active_statuses()) > 1 else next(iter(on), ""), notify=listChanged)
    search = Property(str, lambda s: s._search, notify=listChanged)
    subtype = Property(str, lambda s: s.filter_physical_subtype.get(), notify=listChanged)
    showSubtypes = Property(bool, lambda s: s.selected_categories == {"Physical"} and "client" in s.filter_scopes,
                            notify=listChanged)
    sortColumn = Property(str, lambda s: s.sort_column, notify=listChanged)
    sortReverse = Property(bool, lambda s: s.sort_reverse, notify=listChanged)
    canCreate = Property(bool, lambda s: len(s.selected_categories) == 1, notify=listChanged)
    gridView = Property(bool, lambda s: s.settings.get("view_mode", "list") == "grid", notify=settingsChanged)
    showCovers = Property(bool, lambda s: s.selected_categories == {"Photo"}, notify=listChanged)
    cardWidth = Property(int, lambda s: int(s.settings.get("card_width", 340)), notify=settingsChanged)     # at least
    listScale = Property(int, lambda s: int(s.settings.get("list_scale", 100)), notify=settingsChanged)
    detailsCollapsed = Property(bool, lambda s: bool(s.settings.get("details_collapsed", False)), notify=settingsChanged)
