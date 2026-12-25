"""What you can do with a project: open it, run its tools and next step, rename, archive, restore, promote, star, invoice.

ProjectCommands is a mixin without widgets, used by the hub (qml_hub/tracker.py). The class it is mixed into has the project store (`db`), `settings`,
`session`, `root` (for after()), `selected_project`, and the methods that show things: refresh_project_list(),
select_project_by_id(), _display_project_details(), _show_workflow(), _update_status() and so on.
Questions go through tkinter's messagebox and simpledialog; the hub puts its own in their place (qml_hub/runtime.py).
"""
import os
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, simpledialog
from typing import Dict, List, Optional

import project_focus
import project_importer
import project_listing
import project_operations as operations
import project_workflow
from invoice_manager.order_project_linker import (
    ensure_project_details, get_website_url, project_details_exists,
    resolve_or_fetch_invoice, resolve_or_fetch_order_details, set_website_url,
)
from pipeline_categories import archive_category as archive_category_for
from project_paths import existing_folder as _existing_folder, folder_candidates, project_directory
from rack_settings import get_rack_settings
from shared_appdata import get_appdata_path
from shared_json_store import read_json, write_json
from shared_logging import get_logger
from shared_wordpress import is_wordpress_project
from ui_pipeline_categories import PIPELINE_CATEGORIES

logger = get_logger("project_tracker")

SCRIPT_DIR = Path(__file__).resolve().parent.parent     # FastRack's own folder: the category notes are in it


# Predicate registry for the `applies_when` script field (see
# pipeline_categories.py). Each predicate receives (project_dict, folder_path)
# and returns True iff the corresponding action button should be shown.
def _has_vitepress_dev_script(folder: str, *, wordpress=None) -> bool:
    """True iff <folder>/02_Development/package.json declares a docs:dev
    script and the project isn't a WordPress install. Used to surface
    Dev Server / Build buttons under VitePress-style projects (wiki, hobi)."""
    import json as _json
    if not folder or (is_wordpress_project(folder) if wordpress is None else wordpress):
        return False
    for sub in ("02_Development", "02_development"):
        pkg = Path(folder) / sub / "package.json"
        if not pkg.is_file():
            continue
        try:
            with open(pkg, "r", encoding="utf-8") as f:
                data = _json.load(f)
            if "docs:dev" in (data.get("scripts") or {}):
                return True
        except Exception:
            continue
    return False


PROJECT_ACTION_PREDICATES = {
    "wordpress": lambda project, folder: is_wordpress_project(folder),
    "vitepress": lambda project, folder: _has_vitepress_dev_script(folder),
    "physical_product": lambda project, folder: (
        project.get("metadata", {}).get("physical_subtype", "") == "Product"
        or bool(project.get("metadata", {}).get("is_product"))
    ),
}


def action_fits(project, script, holds):
    """Is this tool one for this project (of its category)? holds(name): does that applies_when predicate hold for it?"""
    allowed, predicate = script.get("project_types") or [], script.get("applies_when")
    return (script.get("context") == "project" and (not allowed or project.get("project_type", "") in allowed)
            and (not predicate or holds(predicate)))


class TrackerSettings:
    """Manages UI settings persistence for Project Tracker."""

    DEFAULT_SETTINGS = {
        "view_mode": "list",
        "list_scale": 100,
        "card_width": 340,
        "grid_scale": 100,
        "filter_statuses": ["active"],
        "file_manager": "",  # Empty = system default, or path like "C:\\Program Files\\fman\\fman.exe"
    }

    def __init__(self):
        self.settings_path = get_appdata_path() / "tracker_settings.json"
        self.settings = self._load()

    def _load(self) -> Dict:
        """Load settings from file or return defaults (a damaged file is kept
        aside; one that cannot be read is not saved over)."""
        try:
            loaded = read_json(self.settings_path, default=dict, valid=lambda d: isinstance(d, dict))
            # Merge with defaults to handle new settings
            settings = {**self.DEFAULT_SETTINGS, **loaded}
            for key in ("card_width", "list_scale"):        # Photo's own sizes start as the ones it had
                settings.setdefault(f"photo_{key}", settings[key])
            return settings
        except Exception as e:
            logger.warning(f"Failed to load tracker settings: {e}")
        return self.DEFAULT_SETTINGS.copy()

    def save(self):
        """Save settings to file."""
        try:
            write_json(self.settings_path, self.settings, indent=2)
            logger.debug("Tracker settings saved")
        except Exception as e:
            logger.warning(f"Failed to save tracker settings: {e}")

    def get(self, key: str, default=None):
        """Get a setting value."""
        return self.settings.get(key, default)

    def set(self, key: str, value):
        """Set a setting value and save."""
        self.settings[key] = value
        self.save()


class ArchiveManager:
    """Explorer dialogs for archive and restore operations."""

    @staticmethod
    def _get_archive_dir(project_type, is_personal, metadata=None):
        return project_directory(get_rack_settings(), project_type, is_personal, metadata, archived=True)

    @staticmethod
    def _get_active_dir(project_type, is_personal, metadata=None):
        return project_directory(get_rack_settings(), project_type, is_personal, metadata)

    @staticmethod
    def archive_project(project, db):
        def confirm(path):
            return messagebox.askyesno(
                "Archive Conflict",
                f"Archive location already exists:\n{path}\n\nDo you want to overwrite it?")

        try:
            path = operations.archive(project, db, get_rack_settings(), confirm_overwrite=confirm)
        except operations.MissingFolder as exc:
            messagebox.showerror("Folder Not Found", f"Project folder does not exist:\n{exc}")
        except operations.DestinationConflict as exc:
            messagebox.showerror("Archive conflict", f"Rename one folder before archiving to {exc}")
        except Exception as exc:
            logger.error(f"Failed to archive project: {exc}")
            messagebox.showerror("Archive Failed", f"Failed to archive project:\n{exc}")
        else:
            if path is not None:
                messagebox.showinfo("Success", f"Project archived successfully to:\n{path}")
                return True
        return False

    @staticmethod
    def unarchive_project(project, db):
        def confirm(path):
            return messagebox.askyesnocancel(
                "Path Conflict",
                f"Active location is occupied:\n{path}\n\nYes: Rename and restore\nNo: Cancel")

        try:
            path = operations.restore(project, db, get_rack_settings(), confirm_rename=confirm)
        except operations.MissingFolder as exc:
            messagebox.showerror("Folder Not Found", f"Archived folder does not exist:\n{exc}")
        except Exception as exc:
            logger.error(f"Failed to unarchive project: {exc}")
            messagebox.showerror("Unarchive Failed", f"Failed to unarchive project:\n{exc}")
        else:
            if path is not None:
                messagebox.showinfo("Success", f"Project restored successfully to:\n{path}")
                return True
        return False


class RenameManager:
    """Keep the Explorer preview and the actual rename on the same rules."""

    is_order_linked = staticmethod(operations.is_order_linked)
    build_new_folder_name = staticmethod(operations.build_new_folder_name)

    @staticmethod
    def _resolve_folder(project):
        return Path(_existing_folder(folder_candidates(project, get_rack_settings)))

    @staticmethod
    def rename_project(project, new_display_name, db):
        try:
            operations.rename(project, new_display_name, db, get_rack_settings)
            return True
        except operations.MissingFolder as exc:
            messagebox.showerror("Folder Not Found", f"Project folder does not exist:\n{exc}")
        except operations.DestinationConflict as exc:
            messagebox.showerror("Rename Conflict",
                                 f"A folder already exists at:\n{exc}\n\nChoose a different name.")
        except ValueError as exc:
            messagebox.showerror("Rename Failed", str(exc))
        except Exception as exc:
            logger.error(f"Failed to rename project: {exc}")
            messagebox.showerror("Rename Failed", f"Failed to rename project:\n{exc}")
        return False


class ProjectImporter(project_importer.ProjectImporter):
    """Use the same settings provider as the rest of the Explorer."""

    @staticmethod
    def settings_provider():
        return get_rack_settings()


@dataclass(frozen=True)
class ProjectDetails:
    """What a worker read from disk for the selected project (the tracker's
    read function returns one; _apply_details shows it)."""
    has_details: bool
    can_invoice: bool
    website: str
    wordpress: Optional[bool]
    workflow: Optional[project_workflow.WorkflowState]
    actions: list


def _read_project_details(project, paths):
    """Disk reads for a selection. No widgets or live database rows here."""
    def probe(read, *args, default=None, **kwargs):
        # An inaccessible document should not suppress unrelated tools.
        try:
            return read(*args, **kwargs)
        except Exception as exc:
            logger.warning(f"Could not read {read.__name__} for {project.get('id')}: {exc}")
            return default

    folder = _existing_folder(paths)
    predicates = {}
    website = ""
    if archive_category_for(project.get("project_type", "")) == "Web":
        predicates["wordpress"] = probe(is_wordpress_project, folder, default=False)
        predicates["vitepress"] = probe(_has_vitepress_dev_script, folder,
                                        wordpress=predicates["wordpress"], default=False)
        website = probe(get_website_url, project, default="")
    workflow = probe(project_workflow.assess, project, folder)
    has_order = bool(project.get("metadata", {}).get("woo_order_number"))
    return ProjectDetails(
        probe(project_details_exists, project, default=True),
        has_order or probe(ProjectCommands._can_invoice_project, project, default=False),
        website, predicates.get("wordpress"), workflow,
        ProjectCommands._matching_actions(project, folder, predicates),
    )


class ProjectCommands:
    """Mixed into the project list of the hub: see the top of this file."""

    # ----- the project you were on

    def _memory_key(self) -> str:
        return "+".join(sorted(self.selected_categories)) or "*"

    def _remember_project(self, project: Dict) -> None:
        """Note the selected project for this category selection (and its
        own category) and make it the session's current project."""
        pid = project.get("id")
        if not pid:
            return
        if self._keep_visible_id and self._keep_visible_id != pid:
            self._keep_visible_id = None
        keys = {self._memory_key()}
        own = archive_category_for(project.get("project_type", ""))
        if own:
            keys.add(own)
        self._remember_as(keys, pid)
        if self.session is not None and hasattr(self.session, "set_project"):
            self.session.set_project(self._session_project(project))

    def _remember_as(self, keys, pid) -> None:
        """Saved a little later: the arrows can pass many projects."""
        if any(self._remembered_projects.get(k) != pid for k in keys):
            for k in keys:
                self._remembered_projects[k] = pid
            if self._remember_job is not None:
                try:
                    self.root.after_cancel(self._remember_job)
                except tk.TclError:
                    pass
            self._remember_job = self.root.after(800, self._save_remembered)

    def _save_remembered(self):
        self._remember_job = None
        self.settings.set("remembered_projects", dict(self._remembered_projects))

    def save_now(self):
        """The window closes: later is too late."""
        if self._remember_job is not None:
            self._save_remembered()

    @staticmethod
    def _session_project(project: Dict) -> Dict:
        return {
            "id": project.get("id"),
            "name": project.get("project_name", ""),
            "client": project.get("client_name", ""),
            "category": archive_category_for(project.get("project_type", "")) or "",
            "project_type": project.get("project_type", ""),
            "status": project.get("status", "active"),
            "client_work": project_workflow.client_work(project_workflow.ProjectProbe(project, None)),
            "order": project_workflow.physical_order(project_workflow.ProjectProbe(project, None)),
        }

    def focus_project(self, project_id: str) -> bool:
        """Make a project the selected one again, e.g. coming back from
        Business: listed even when the status filter would hide it, and
        remembered for its category. Selected now when its category is
        showing, otherwise the next time it is (on_show_project switches)."""
        project = self.db.get_project_by_id(project_id)
        if project is None:
            return False
        self._show_view_of(project)
        self._keep_visible_id = project_id
        self.selected_project = project
        own = archive_category_for(project.get("project_type", ""))
        self._remember_as({self._memory_key(), own or self._memory_key()}, project_id)
        if not self.selected_categories or own in self.selected_categories:
            self.refresh_project_list()
            self.select_project_by_id(project_id)
        return True

    def _stay_on(self, project: Dict):
        """Keep a project whose status just changed listed and selected,
        showing its new state, until another project is selected."""
        pid = project.get("id")
        self._keep_visible_id = pid
        self._details_shown_for = None  # its status changed: show it again
        fresh = self.db.get_project_by_id(pid) or project
        self.selected_project = fresh
        self.refresh_project_list()
        if not (self.select_project_by_id(pid) and self.view_mode.get() == "grid"):
            self._display_project_details(fresh)

    # ----- filters: going to a project shows it, whatever they were

    _is_personal_project = staticmethod(project_listing.is_personal)

    def _get_active_statuses(self) -> set:
        """Get the set of currently enabled status filters."""
        return {k for k, v in self.filter_toggles.items() if v.get()}

    def _on_filter_changed(self, event=None):
        """Handle filter status change."""
        # Save filter preference
        self.settings.set("filter_statuses", list(self._get_active_statuses()))
        # Update button styles
        self._update_filter_button_styles()
        self.refresh_project_list()

    def set_scopes(self, scopes):
        """Set the scope filter set (called from external UI like pipeline).

        When wired to a session, writes through the session (which then
        notifies the listener and updates our cached filter_scopes). Without
        a session, updates the cache directly.
        """
        new_scopes = {s for s in scopes if s in ("personal", "client")}
        if self.session is not None:
            self.session.set_scopes(new_scopes)
        else:
            self.filter_scopes = new_scopes
            self._on_scope_changed()

    @staticmethod
    def _status_key(project: Dict) -> str:
        """The status toggle that is the project's own: sandbox (a flag, any
        status), else active or archived."""
        if (project.get("metadata") or {}).get("is_sandbox"):
            return "sandbox"
        return "archived" if project.get("status") == "archived" else "active"

    def _statuses_show(self, project: Dict) -> bool:
        """Do the status toggles list this project (as refresh_project_list)?"""
        enabled = self._get_active_statuses()
        if (project.get("metadata") or {}).get("is_sandbox") and "sandbox" in enabled:
            return True
        if project.get("status") == "archived":
            return "archived" in enabled
        return self._status_key(project) in enabled

    _VIEW_LABELS = {"personal": "Personal", "client": "Work", "active": "Active",
                    "sandbox": "Sandbox", "archived": "Archive"}

    def _show_view_of(self, project: Dict) -> List[str]:
        """Going to a project (from the Overview, or back from Business): when
        the filters hide it, switch them to the project's own: Personal or
        Work, and Active, Sandbox or Archive. Filters that already show it
        stay as they are. Returns the labels switched to."""
        switched = []
        scope = "personal" if self._is_personal_project(project) else "client"
        if scope not in self.filter_scopes:
            self.set_scopes({scope})
            switched.append(self._VIEW_LABELS[scope])
        if not self._statuses_show(project):
            status = self._status_key(project)
            for key, var in self.filter_toggles.items():
                var.set(key == status)
            self._on_filter_changed()
            switched.append(self._VIEW_LABELS[status])
        if switched:
            self._update_status(f"Showing {' '.join(switched)} projects")
        return switched

    # ----- its folder and tools

    @staticmethod
    def _rack_settings():
        return get_rack_settings()

    @staticmethod
    def _check_wordpress(paths):
        return is_wordpress_project(_existing_folder(paths))

    @staticmethod
    def _folder_candidates(project):
        return folder_candidates(project, get_rack_settings)

    def _resolve_project_folder(self, project: Dict) -> str:
        return _existing_folder(self._folder_candidates(project))

    @staticmethod
    def _matching_actions(project, folder, predicate_cache):
        if not project:
            return []
        project_type = project.get("project_type", "")
        archive_cat = archive_category_for(project_type)
        if not archive_cat:
            return []
        cat_key = archive_cat.upper()
        cat_data = PIPELINE_CATEGORIES.get(cat_key, {})

        def _check_applies_when(name: str) -> bool:
            if name not in predicate_cache:
                fn = PROJECT_ACTION_PREDICATES.get(name)
                if fn is None:
                    logger.warning(f"Unknown applies_when predicate: {name!r}")
                    predicate_cache[name] = True  # fail-open: show the button
                else:
                    try:
                        predicate_cache[name] = bool(fn(project, folder))
                    except Exception as e:
                        logger.warning(f"applies_when {name!r} raised: {e}")
                        predicate_cache[name] = True
            return predicate_cache[name]

        actions = []
        for script_key, script_data in cat_data.get("scripts", {}).items():
            if action_fits(project, script_data, _check_applies_when):
                actions.append((cat_key, script_key, None, script_data))
        for subcat_key, subcat_data in cat_data.get("subcategories", {}).items():
            for script_key, script_data in subcat_data.get("scripts", {}).items():
                if action_fits(project, script_data, _check_applies_when):
                    actions.append((cat_key, script_key, subcat_key, script_data))
        return actions

    def _find_project_script(self, project: Dict, script_key: str) -> Optional[Dict]:
        """The script entry `script_key` of the project's category (also when
        its applies_when would hide it from Actions), or None."""
        cat = archive_category_for(project.get("project_type", ""))
        cat_data = PIPELINE_CATEGORIES.get((cat or "").upper(), {})
        if script_key in cat_data.get("scripts", {}):
            return cat_data["scripts"][script_key]
        for subcat_data in cat_data.get("subcategories", {}).values():
            if script_key in subcat_data.get("scripts", {}):
                return subcat_data["scripts"][script_key]
        return None

    def _project_paths(self, project: Dict):
        """(its folder on the work drive, where that really is on disk). An archived project has no first one."""
        stored = project.get("path", "")
        if project.get("status", "active") != "active":
            return None, stored
        active = raw = stored
        try:
            settings = self._rack_settings()
            active = settings.convert_to_work_drive_path(stored)
            work_drive = settings.get_work_drive()
            if stored.upper().startswith(work_drive.upper()):
                raw = settings.get_active_base() + stored[len(work_drive):]
        except Exception:
            logger.debug("Could not translate project paths", exc_info=True)
        return active, raw

    def _run_project_action_for(self, project: Dict, script_data: Dict):
        """Run a project-context script, passing the given project's folder
        as the first positional argument."""
        script_path = script_data.get("path")
        if not script_path:
            logger.warning(f"Project action has no path: {script_data.get('name')}")
            return

        import subprocess
        from shared_tool_command import tool_command
        folder = self._resolve_project_folder(project)
        extra = script_data.get("script_args") or []
        args = tool_command(script_path, folder, *extra)
        try:
            subprocess.Popen(args)
            logger.info(f"Launched {script_data.get('name')} for {folder}")
            self._update_status(f"Launched: {script_data.get('name')}")
            project_focus.note_activity(project, f"Ran {script_data.get('name', 'a tool')}")
        except Exception as e:
            logger.error(f"Failed to launch {script_data.get('name')}: {e}")
            messagebox.showerror("Action failed", f"Could not start tool:\n{e}")

    def _open_folder(self):
        """Open project folder in file explorer."""
        if not self.selected_project:
            return
        self._open_project_folder(self.selected_project)

    def _open_project_folder(self, project: Dict):
        """Open the given project's folder in file explorer."""
        # Get path from project
        stored_path = project["path"]
        status = project.get("status", "active")

        # For active projects, convert to configured work drive path
        if status == "active":
            try:
                settings = get_rack_settings()
                open_path = settings.convert_to_work_drive_path(stored_path)
                path = Path(open_path)

                # If converted path doesn't exist, fall back to stored path
                if not path.exists():
                    logger.debug(f"Work drive path not found, using stored path: {stored_path}")
                    path = Path(stored_path)
            except Exception as e:
                logger.warning(f"Path conversion failed, using stored path: {e}")
                path = Path(stored_path)
        else:
            # Archived projects use stored path directly
            path = Path(stored_path)

        if not path.exists():
            self._ask_about_missing_folder(project, path)
            return

        self._open_in_file_manager(path)
        project_focus.note_activity(project, "Opened its folder")

    def _folder_is_missing(self, project: Dict) -> bool:
        """Before something is done to a project's folder. Says so when it isn't there."""
        folder = Path(self._resolve_project_folder(project))
        if folder.exists():
            return False
        self._ask_about_missing_folder(project, folder)
        return True

    def _ask_about_missing_folder(self, project: Dict, path) -> None:
        """The only way to remove a project from FastRack: its folder was deleted outside it first."""
        title = "Folder Not Found"
        if not operations.is_deleted(project, get_rack_settings):
            messagebox.showerror(title, f"{path}\n\nThe folder this project was in can't be reached either. "
                                        "Check that its drive is connected, then try again.")
            return
        name = project.get("project_name") or "this project"
        answer = self.dialogs.ask(
            "message", title,
            f"{path}\n\nIf you deleted this folder, you can remove {name} from FastRack too. "
            "Its notes and progress in FastRack are lost then.\n\n"
            "If you moved the folder, or it still has to sync to this computer, choose Close. Refresh (F5) looks for a moved folder.",
            buttons=("Close", "Remove from FastRack"), level="error")
        if answer != 1:
            return
        if not operations.is_deleted(project, get_rack_settings):
            self._update_status(f"{name}: its folder is back, so it was not removed", "warning")
            return
        self._remove_project(project)

    def _remove_project(self, project: Dict) -> None:
        pid, name = project["id"], project.get("project_name") or "Project"
        try:
            self.db.reload()        # pick up what other windows saved
            self.db.remove_project(pid)
        except Exception as exc:
            logger.error(f"Failed to remove project {pid}: {exc}")
            messagebox.showerror("Remove Failed", f"{name} could not be removed from FastRack:\n{exc}")
            self.refresh_project_list()
            return
        if self._keep_visible_id == pid:
            self._keep_visible_id = None
        if self.session is not None and (self.session.project or {}).get("id") == pid:
            self.session.set_project(None)
        self.refresh_project_list()
        self._project_removed(pid)
        self._update_status(f"Removed from FastRack: {name}", "success")

    def _open_in_file_manager(self, path: Path):
        """Open a folder in the file manager (the custom one when set)."""
        try:
            # Check for custom file manager setting
            custom_file_manager = self.settings.get("file_manager", "")

            if custom_file_manager:
                # Use custom file manager
                open_path = str(path)

                # If running in WSL with a Windows file manager, convert path to Windows format
                if sys.platform != "win32" and custom_file_manager.lower().endswith(".exe"):
                    # Convert /mnt/d/... to D:\...
                    if open_path.startswith("/mnt/"):
                        parts = open_path.split("/")
                        if len(parts) >= 3:
                            drive_letter = parts[2].upper()
                            rest = "/".join(parts[3:])
                            open_path = f"{drive_letter}:\\{rest}".replace("/", "\\")

                subprocess.Popen([custom_file_manager, open_path])
            elif sys.platform == "win32":
                os.startfile(path)
            else:
                subprocess.call(["open" if sys.platform == "darwin" else "xdg-open", str(path)])

            logger.info(f"Opened folder: {path}")

        except Exception as e:
            logger.error(f"Failed to open folder: {e}")
            messagebox.showerror("Error", f"Failed to open folder:\n{str(e)}")

    # ----- changes to a project

    def toggle_star(self, project_ids: Optional[List[str]] = None) -> Optional[bool]:
        """Star the selected projects, or unstar them when they all are
        starred already (F, or Star in the side panel). Returns the new
        state, None when nothing was selected."""
        if project_ids is None:
            project_ids = [p.get("id") for p in self._selected_projects() if p.get("id")]
        rows = [self.db.get_project_by_id(pid) for pid in project_ids]
        rows = [r for r in rows if r is not None]
        if not rows:
            self._update_status("Select a project to star")
            return None
        starred = not all(project_focus.is_starred(r) for r in rows)
        try:
            for row in rows:
                project_focus.set_starred(self.db, row["id"], starred)
        except Exception as e:
            logger.error(f"Could not save the star: {e}")
            messagebox.showerror("Star", f"Could not save:\n{e}")
            return None
        ids = {r["id"] for r in rows}
        # The rows shown are the store's own dicts: redraw what shows a star.
        self._redraw_list_names(ids)
        if self.view_mode.get() == "grid":
            self._populate_grid()
        if self.selected_project and self.selected_project.get("id") in ids:
            self._show_star(self.selected_project)
        names = ", ".join(r.get("project_name", "") for r in rows[:3])
        if len(rows) > 3:
            names += f" and {len(rows) - 3} more"
        self._update_status(f"{'Starred' if starred else 'Unstarred'}: {names}")
        if callable(self.on_star_changed):
            try:
                self.on_star_changed()
            except Exception:
                logger.exception("on_star_changed failed")
        return starred

    def _rename_project(self):
        """Rename the selected project's display name and, on disk, its folder."""
        if not self.selected_project:
            return

        project = self.selected_project
        if self._folder_is_missing(project):
            return
        current_name = project.get("project_name", "")
        order_number = RenameManager.is_order_linked(project)

        new_name = simpledialog.askstring(
            "Rename Project",
            "New project name:",
            initialvalue=current_name,
            parent=self.root,
        )
        if new_name is None:
            return
        new_name = new_name.strip()
        if not new_name or new_name == current_name:
            return

        # For WooCommerce-order-linked projects, show the computed folder
        # name (with the order number appended) before doing anything, so
        # the order number's presence is never a silent side effect.
        if order_number:
            try:
                folder = RenameManager._resolve_folder(project)
                new_folder_name = RenameManager.build_new_folder_name(
                    project, new_name, folder.name
                )
            except ValueError as e:
                messagebox.showerror("Rename Failed", str(e))
                return
            response = messagebox.askyesno(
                "Confirm Rename",
                f"This project is linked to WooCommerce order #{order_number}.\n\n"
                f"The folder will be renamed to:\n{new_folder_name}\n\n"
                "The order number stays in the folder name so future "
                "WooCommerce syncs still recognize it. Continue?"
            )
            if not response:
                return

        self._update_status("Renaming project...")
        success = RenameManager.rename_project(project, new_name, self.db)

        if success:
            self._update_status("Project renamed successfully")
            self.refresh_project_list()
            self._clear_details()
        else:
            self._update_status("Rename failed")

    def _archive_project(self):
        """Archive the selected project."""
        project = self.selected_project
        if project and self.archive_project(project):
            self._update_status("Project archived - it stays here until you select another one")
            self._stay_on(project)

    def archive_project(self, project: Dict) -> bool:
        """Ask, then archive a project (move its folder to the archive).
        True when archived. Also used by the Overview."""
        if self._folder_is_missing(project):
            return False
        response = messagebox.askyesno(
            "Confirm Archive",
            f"Archive this project?\n\n"
            f"Client: {project.get('client_name')}\n"
            f"Project: {project.get('project_name')}\n\n"
            f"The folder will be moved to {get_rack_settings().get_archive_base()}"
        )
        if not response:
            return False
        self._update_status("Archiving project...")
        if ArchiveManager.archive_project(project, self.db):
            self._update_status(f"Archived: {project.get('project_name', '')}")
            return True
        self._update_status("Archive failed")
        return False

    def _unarchive_project(self):
        """Un-archive the selected project."""
        if not self.selected_project:
            return
        if self._folder_is_missing(self.selected_project):
            return

        # Confirm
        response = messagebox.askyesno(
            "Confirm Un-Archive",
            f"Restore this project from archive?\n\n"
            f"Client: {self.selected_project.get('client_name')}\n"
            f"Project: {self.selected_project.get('project_name')}\n\n"
            f"The folder will be moved back to its original location."
        )

        if not response:
            return

        # Un-archive
        self._update_status("Un-archiving project...")
        project = self.selected_project
        success = ArchiveManager.unarchive_project(project, self.db)

        if success:
            self._update_status("Project restored successfully")
            self._stay_on(project)
        else:
            self._update_status("Un-archive failed")

    def _promote_project(self):
        """Promote a sandbox project to non-sandbox active.

        Sandbox is now a metadata flag (not a status), so promotion means
        clearing metadata.is_sandbox and moving the folder out of _Sandbox.
        Only offered for active projects that currently carry the flag.
        """
        if not self.selected_project:
            return

        project = self.selected_project
        metadata = project.get("metadata", {})
        if project.get("status") != "active" or not metadata.get("is_sandbox", False):
            return
        if self._folder_is_missing(project):
            return

        project_type = project.get("project_type", "")
        is_personal = metadata.get("is_personal", False)

        # Build the active directory (without _Sandbox)
        promote_metadata = {**metadata, "is_sandbox": False}
        active_dir = ArchiveManager._get_active_dir(project_type, is_personal, promote_metadata)

        response = messagebox.askyesno(
            "Promote to Active",
            f"Move this sandbox project to active?\n\n"
            f"Client: {project.get('client_name')}\n"
            f"Project: {project.get('project_name')}\n\n"
            f"The folder will be moved to:\n{active_dir}"
        )

        if not response:
            return

        def confirm(path):
            return messagebox.askyesno(
                "Path Conflict",
                f"Active location already exists:\n{path}\n\nDo you want to overwrite it?")

        try:
            active_path = operations.promote(
                project, self.db, get_rack_settings(), active_dir, confirm_overwrite=confirm,
                on_move=lambda: self._update_status("Promoting to active..."))
            if active_path is None:
                return

            messagebox.showinfo(
                "Success",
                f"Project promoted to active:\n{active_path}"
            )

            logger.info(f"Successfully promoted project: {project['id']}")
            self._update_status("Project promoted to active")
            self.refresh_project_list()
            self._clear_details()

        except operations.MissingFolder as exc:
            messagebox.showerror("Folder Not Found", f"Sandbox folder does not exist:\n{exc}")
        except operations.DestinationConflict as exc:
            messagebox.showerror("Promotion conflict", f"Rename one folder before promoting to {exc}")
        except Exception as e:
            logger.error(f"Failed to promote project: {e}")
            messagebox.showerror(
                "Promote Failed",
                f"Failed to promote project:\n{str(e)}"
            )
            self._update_status("Promote failed")

    def _log_to_category_notes(self):
        """Append a timestamped, project-tagged line to the category notes
        scratchpad (notes/<category>_notes.txt). Per-project notes in the DB
        remain canonical; this is for cheap running-log entries on the
        category, e.g. "tried X on ProjectY today"."""
        if not self.selected_project:
            return

        project_type = self.selected_project.get("project_type", "")
        archive_cat = archive_category_for(project_type) or "Global"
        notes_dir = SCRIPT_DIR / "notes"
        notes_dir.mkdir(parents=True, exist_ok=True)
        note_path = notes_dir / f"{archive_cat.lower()}_notes.txt"

        client = self.selected_project.get("client_name", "?")
        project_name = self.selected_project.get("project_name", "?")
        prompt = (
            f"Append a note to {note_path.name}\n"
            f"Project: {client} / {project_name}"
        )
        text = simpledialog.askstring("Log to category notes", prompt, parent=self.root)
        if text is None:
            return
        text = text.strip()
        if not text:
            return

        ts = datetime.now().strftime("%Y-%m-%d %H:%M")
        header = f"# Notes for {archive_cat}\n\n"
        line = f"[{ts}] {client} / {project_name} — {text}\n"
        try:
            new_file = not note_path.exists()
            with open(note_path, "a", encoding="utf-8") as f:
                if new_file:
                    f.write(header)
                f.write(line)
            self._update_status(f"Logged to {note_path.name}")
            logger.info(f"Appended to {note_path}: {line.rstrip()}")
        except Exception as e:
            logger.error(f"Failed to log to {note_path}: {e}")
            messagebox.showerror("Log failed", f"Could not write note:\n{e}")

    # ----- its website, documents, order and invoice

    def _open_website(self):
        """Open the selected project's live website URL in the default
        browser, or prompt to set one if it hasn't been set yet. The URL
        lives in the project's own Project_Details.txt (a "Website: <url>"
        line) — normally filled in at project creation, but this is the
        fallback for projects that don't have one yet."""
        if not self.selected_project:
            return
        url = get_website_url(self.selected_project)
        if url:
            webbrowser.open(url)
            self._update_status(f"Opened: {url}")
        else:
            self._edit_website_url()

    def _edit_website_url(self):
        """Set, change, or clear the selected project's live website URL by
        rewriting the "Website: <url>" line in Project_Details.txt — that
        file is the single source of truth for this field, so hand-editing
        it there also works and is picked up the next time it's read."""
        if not self.selected_project:
            return
        project = self.selected_project
        current = get_website_url(project)
        new_url = simpledialog.askstring(
            "Website URL",
            "Live website URL (leave blank to clear):",
            initialvalue=current,
            parent=self.root,
        )
        if new_url is None:
            return
        new_url = new_url.strip()
        if new_url == current:
            return
        set_website_url(project, new_url)
        self._display_project_details(project)

    def _open_document(self, path: Path):
        """Open a single file with the OS-default application."""
        try:
            if sys.platform == "win32":
                os.startfile(str(path))
            else:
                subprocess.call(["open" if sys.platform == "darwin" else "xdg-open", str(path)])
            logger.info(f"Opened document: {path}")
        except Exception as e:
            logger.error(f"Failed to open document {path}: {e}")
            messagebox.showerror("Error", f"Failed to open file:\n{str(e)}")

    def _open_project_details(self):
        """Open the selected project's own details file, creating it first
        when the project has none yet (ensure_project_details), migrating
        one from an older location if found. Works for any category — pure
        local file I/O, no network."""
        project = self.selected_project
        if not project:
            return
        existed = project_details_exists(project)
        try:
            path = ensure_project_details(project)
        except Exception as e:
            logger.error(f"Failed to resolve project details: {e}")
            messagebox.showerror("Project Details", f"Could not open project details:\n{str(e)}")
            return
        if not existed:
            self._update_status(f"Created project details: {path}")
            self._display_project_details(project)
        self._open_document(path)

    def _fetch_and_open_document(self, fetch_fn, title: str, not_found_message: str,
                                 project: Optional[Dict] = None):
        """Run fetch_fn(project) — may hit the network — in a background
        thread, then open the resulting path on the main thread. Shared by
        Order Details and Invoice, which both fetch from WooCommerce."""
        project = project or self.selected_project
        if not project:
            return

        def on_done(path=None, error=None):
            self._update_status("")
            if error is not None:
                messagebox.showerror(title, f"Could not open {title.lower()}:\n{error}")
            elif not path:
                messagebox.showinfo(title, not_found_message)
            else:
                self._open_document(path)

        def go():
            try:
                path = fetch_fn(project, db=self.db)
            except Exception as e:
                logger.error(f"Failed to resolve {title.lower()}: {e}")
                self.root.after(0, lambda e=e: on_done(error=str(e)))
                return
            self.root.after(0, lambda: on_done(path=path))

        threading.Thread(target=go, daemon=True).start()

    def _open_order_details(self):
        """Open the selected project's linked WooCommerce order details,
        fetching them in the background if not already cached locally."""
        self._update_status("Fetching order details...")
        self._fetch_and_open_document(
            resolve_or_fetch_order_details, "Order Details",
            "No order details available for this project (order not "
            "reachable, or WooCommerce credentials aren't configured)."
        )

    def _invoice_clicked(self):
        """The Invoice button: a WooCommerce order's invoice, else a draft
        invoice tied to the project."""
        project = self.selected_project
        if not project:
            return
        if project.get("metadata", {}).get("woo_order_number"):
            self._open_invoice()
        else:
            self._open_project_invoice(project)

    def _open_invoice(self, project: Optional[Dict] = None):
        """Open the linked WooCommerce invoice of the selected project (or
        `project`), downloading and caching it in the background if not
        already local."""
        from invoice_manager.core import debug_mode
        self._update_status("Fetching invoice...")
        self._fetch_and_open_document(
            resolve_or_fetch_invoice, "Invoice",
            debug_mode.SHOP_BLOCKED if debug_mode.is_on() else "No invoice available for this project yet (not generated "
            "on WooCommerce, or credentials aren't configured).",
            project=project,
        )

    @staticmethod
    def _can_invoice_project(project: Dict) -> bool:
        """Client work (not personal, not a webshop product) can get a draft
        invoice tied to it, when the contact roles integration is on."""
        from contact_roles import enabled as roles_enabled
        return bool(project) and roles_enabled() and project_workflow.client_work(
            project_workflow.ProjectProbe(project, None))

    def _open_project_invoice(self, project: Dict, state=None, after=None) -> bool:
        """Open a draft invoice for the project (or its saved draft), filled
        in from its client and contacts, over the tracker. Generating it links
        it to the project (ticking its Invoice step) and closes the window,
        leaving the project selected; closing it keeps a draft. after() runs
        either way. False when this project can't be invoiced here."""
        if not project or not self._can_invoice_project(project):
            return False
        from ui_contact_roles import open_project_invoice
        project_id, path = project["id"], project.get("path", "")

        def client_changed():
            # The client was saved on the project by another database handle.
            self.db.reload()
            self.refresh_project_list()
            self._select_project_by_path(path)

        def finished(message):
            if self.selected_project and self.selected_project.get("id") == project_id:
                self.refresh_progress()
            for window in list(self._record_windows.values()):
                if window.winfo_exists() and window.project_id == project_id:
                    window.refresh()
            if message:
                self._update_status(message)
            if after:
                after()

        project_focus.note_activity(project, "Invoiced")
        open_project_invoice(self.root, project_id, state=state,
                             on_done=lambda _pdf: finished("Invoice generated and linked to the project"),
                             on_close=lambda: finished(""),
                             on_client_changed=client_changed)
        return True

    def open_project_record(self, project_id: Optional[str] = None):
        """Open (or bring forward) the record of a project: the selected
        one, else the session's current project."""
        if project_id is None:
            project_id = (self.selected_project or {}).get("id") or \
                ((self.session.project or {}).get("id") if self.session is not None else None)
        if not project_id or self.db.get_project_by_id(project_id) is None:
            self._update_status("Select a project first")
            return None
        window = self._record_windows.get(project_id)
        if window is not None and window.winfo_exists():
            window.show()
            return window
        from ui_project_record import ProjectRecordWindow
        window = ProjectRecordWindow(self.root, project_id, tracker=self,
                                     on_close=lambda: self._record_windows.pop(project_id, None))
        self._record_windows[project_id] = window
        return window

    # ----- workflow

    def _assess_workflow(self, project: Optional[Dict], folder=None):
        """project_workflow.assess for the project's folder on disk, or None
        (no project, a type without a workflow, or the probe failed)."""
        if not project:
            return None
        try:
            return project_workflow.assess(project, folder if folder is not None else self._resolve_project_folder(project))
        except Exception as e:
            logger.warning(f"Could not read the workflow of {project.get('path')}: {e}")
            return None

    def _has_next_step(self) -> bool:
        state = getattr(self, "_workflow", None)
        return bool(state and state.next_step)

    @staticmethod
    def _workflow_signature(state):
        if state is None:
            return None
        return tuple((s.key, s.state, s.note, s.reason, s.ticked, s.optional) for s in state.steps)

    def _recheck_step_for_launch(self, project):
        # A click must validate the exact step before running a tool.
        state = self._assess_workflow(project)
        if self._workflow_signature(state) == self._workflow_signature(self._workflow):
            return
        self._invalidate_details()
        had_next = self._has_next_step()
        self._show_workflow(project, state)
        if had_next != self._has_next_step():
            self._populate_actions_section(project)  # primary <-> secondary
        self._notify_details_changed()

    def _set_step_ticked(self, key: str, ticked: bool, project: Optional[Dict] = None) -> bool:
        """Tick (or untick) a workflow step by hand, for the selected project
        or `project` (the Overview's); saved in its metadata, so it sticks.
        True when saved."""
        project = project or self.selected_project
        if not project:
            return False
        shown_here = (self.selected_project or {}).get("id") == project.get("id")
        state = self._assess_workflow(project)
        step = next((s for s in state.steps if s.key == key), None) if state else None
        if not step or not step.allow_tick or (ticked and step.state not in (
                project_workflow.NEXT, project_workflow.TODO)) or (not ticked and not step.ticked):
            if shown_here:
                self.refresh_progress()
            return False
        keys = project_workflow.with_tick(project, key, ticked)
        try:
            self.db.update_project_metadata(project["id"], {project_workflow.TICKED_KEY: keys})
        except Exception as e:
            logger.error(f"Could not save the step tick: {e}")
            messagebox.showerror("Progress", f"Could not save:\n{e}")
            return False
        project.setdefault("metadata", {})[project_workflow.TICKED_KEY] = keys
        if ticked:
            project_focus.note_activity(project, f"Ticked {step.name}")
        if self.hint_callback:
            self.hint_callback("")
        if shown_here:
            self._invalidate_details()
            self._show_workflow(self.selected_project, self._assess_workflow(self.selected_project))
            self._populate_actions_section(self.selected_project)
            self._notify_details_changed()
        return True

    def _run_next_step(self):
        """The step it did. None when there was none, or when the files say meanwhile that it is another one."""
        step = self._workflow.next_step if self._workflow else None
        if step is not None and self.selected_project:
            self._recheck_step_for_launch(self.selected_project)
            current = self._workflow.next_step if self._workflow else None
            if current is not None and current.key == step.key:
                self._run_workflow_step(self.selected_project, current)
                return current
        return None

    def _run_workflow_step(self, project: Dict, step):
        """Do what a workflow step's action says (see project_workflow)."""
        # Work on the project (the action may note something more precise).
        project_focus.note_activity(project, step.name)
        action = step.action
        if action == "confirm":
            self._set_step_ticked(step.key, True, project=project)
        elif action == "invoice":
            if project.get("metadata", {}).get("woo_order_number"):
                self._open_invoice(project)
            elif self._open_project_invoice(project):
                pass
            elif callable(getattr(self, "open_invoice_manager", None)):
                self.open_invoice_manager()
            else:
                messagebox.showinfo(
                    "Invoice",
                    "Make the invoice in the Invoice Manager, then put it (or a "
                    "shortcut to it) in the project's _LIBRARY folder - or tick "
                    "the step with \u2713 once it's sent.")
        elif action == "open_folder":
            folder = self._resolve_project_folder(project)
            target = None
            if step.folder:
                target = project_workflow.ProjectProbe(project, folder).find_folder(step.folder)
            if target is None:
                self._open_project_folder(project)
            else:
                self._open_in_file_manager(target)
        else:
            script = self._find_project_script(project, action)
            if script is None:
                logger.warning(f"Workflow step {step.key!r}: no script {action!r}")
                messagebox.showerror("Next step", f"No tool called {action!r} in this category.")
                return
            self._run_project_action_for(project, script)

    # ----- the project folders on disk

    def refresh_and_import(self, silent: bool = False):
        """Sync the database with the project folders (F5 / Import).

        Non-destructive: new folders are added, moved ones (archived,
        restored, moved in Explorer) keep their row, and only projects whose
        folder is really gone are removed. Notes and links are kept.

        Args:
            silent: If True, skip the result dialog (used for F5 refresh)
        """
        self._update_status("Syncing projects...")

        def done(stats):
            if stats is None:
                if not silent:
                    messagebox.showerror("Sync Failed", "Could not scan the project folders.\nSee the log for details.")
                return
            if not silent:
                messagebox.showinfo(
                    "Projects Synced",
                    f"Added: {stats['added']}\nMoved: {stats['moved']}\nRemoved: {stats['removed']}"
                )

        self.sync_projects(on_done=done, report=True, force_refresh=True)

    def sync_projects(self, on_done=None, report: bool = False, force_refresh: bool = False):
        """Scan the project folders on a worker thread, then apply the changes
        here. The list is redrawn only when something changed (or force_refresh).
        A sync already running makes this call a no-op."""
        if getattr(self, "_sync_running", False):
            return False
        self._sync_running = True
        snapshot = ProjectImporter.snapshot(self.db)
        result = {}

        def work():
            try:
                result["plan"] = ProjectImporter.plan_sync(self.db, snapshot)
            except Exception as e:
                result["error"] = e
            result["done"] = True

        # Tk is only touched from this thread: poll for the worker's result.
        def poll():
            if not result.get("done"):
                try:
                    self.root.after(30, poll)
                except tk.TclError:
                    self._sync_running = False  # window closed meanwhile
                return
            finish()

        def finish():
            self._sync_running = False
            stats = None
            if "error" in result:
                logger.error(f"Project sync failed: {result['error']}")
                self._update_status("Project sync failed", "error")
            else:
                plan = result["plan"]
                stats = {"added": 0, "moved": 0, "removed": 0}
                if any(plan.values()):
                    try:
                        self.db.reload()  # pick up rows other windows saved
                        stats = ProjectImporter.apply_sync(self.db, plan)
                    except Exception as e:
                        logger.error(f"Applying project sync failed: {e}")
                        stats = None
                changed = bool(stats) and any(stats.values())
                if changed:
                    logger.info(f"Project sync: {stats}")
                if changed or force_refresh:
                    self.refresh_project_list()
                if stats is not None and (report or changed):
                    parts = [f"{label} {stats[k]}" for k, label in
                             (("added", "added"), ("moved", "moved"), ("removed", "removed"),
                              ("personal", "made personal")) if stats.get(k)]
                    if stats.get("review"):
                        parts.append(f"{stats['review']} paths need identity review (see log)")
                    self._update_status("Projects: " + (", ".join(parts) if parts else "up to date"),
                                        "error" if stats.get("review") else "success")
            if on_done:
                on_done(stats)

        threading.Thread(target=work, name="project-sync", daemon=True).start()
        self.root.after(30, poll)
        return True
