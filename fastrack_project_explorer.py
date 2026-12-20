#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project Tracker

Standalone GUI for managing active projects, clients, and archives.
Provides overview of all projects, search/filter, archive/unarchive, and import functionality.

Can be run standalone or embedded as a tab in FastRack.
"""

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext, simpledialog
import tkinter.font as tkfont
import os
import sys
import threading
from pathlib import Path
import re
import shutil
import json
import webbrowser
from datetime import datetime
from typing import List, Dict, Optional

# Add modules to path (modules folder is a subdirectory)
SCRIPT_DIR = Path(__file__).parent
MODULES_DIR = SCRIPT_DIR / "modules"
sys.path.insert(0, str(MODULES_DIR))

from shared_logging import get_logger, setup_logging
from shared_project_db import ProjectDatabase
import project_identity
import web_archive
from shared_wordpress import is_wordpress_project
from rack_settings import get_rack_settings
from shared_appdata import get_appdata_path
from shared_selection_style import (
    ITEM_BG, paint_canvas_card, style_treeview_selection,
)
from shared_side_panel import (
    SIDE_PANEL_BG, SIDE_PANEL_MIN_WIDTH, SIDE_PANEL_PAD, SIDE_PANEL_RAIL_WIDTH,
    ToggleBar, side_panel_width,
)
from shared_creator_registry import (
    CREATIVE_CATEGORIES,
    get_subtypes_for_category, get_subtype_display_name,
    has_multiple_subtypes, get_creator_class, is_creative_category
)
from pipeline_categories import (
    category_color, project_type_info, archive_category as archive_category_for,
    kind_style,
)
from ui_pipeline_categories import PIPELINE_CATEGORIES
from ui_theme import make_flat_button, make_icon_button, run_without_flicker
from ui_project_deck import ProjectDeckWindow
from ui_receipt_preview import ReceiptPrintDialog
import shared_receipt_printer as receipt_printer
from invoice_manager.wc_monitor import sanitize_filename
from invoice_manager.order_project_linker import (
    resolve_or_migrate_project_details, resolve_or_fetch_order_details, resolve_or_fetch_invoice,
    project_details_exists, ensure_project_details, get_website_url, set_website_url,
)
import project_workflow
from shared_color_button import make_toggle_button
from shared_scrollable_frame import ScrollableFrame
from shared_wheel_scroll import install_wheel_scrolling
from shared_scrollbar_style import apply_clean_scrollbars

# Module name for logging (must match setup_logging call)
MODULE_NAME = "project_tracker"

# Get logger reference (configured in main())
logger = get_logger(MODULE_NAME)


# Predicate registry for the `applies_when` script field (see
# pipeline_categories.py). Each predicate receives (project_dict, folder_path)
# and returns True iff the corresponding action button should be shown.
def _has_vitepress_dev_script(folder: str) -> bool:
    """True iff <folder>/02_Development/package.json declares a docs:dev
    script and the project isn't a WordPress install. Used to surface
    Dev Server / Build buttons under VitePress-style projects (wiki, hobi)."""
    import json as _json
    if not folder or is_wordpress_project(folder):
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


def event_has_shift(event) -> bool:
    """True if a Tk event has the Shift modifier held."""
    return bool(getattr(event, "state", 0) & 0x0001)

def _get_platform_path(windows_path: str) -> Path:
    """
    Convert Windows path to appropriate platform path.
    On WSL/Linux, converts 'D:\\folder' to '/mnt/d/folder'.
    A path without a drive letter (a native macOS/Linux path, possibly with
    Windows separators from a hard-coded subpath) gets forward slashes.
    On Windows, returns the path unchanged.
    """
    if sys.platform == "win32":
        return Path(windows_path)

    # WSL/Linux: convert Windows path to /mnt/ path
    # Handle both D:\folder and D:/folder formats
    path_str = windows_path.replace("\\", "/")

    # Check for drive letter pattern (e.g., "D:/", "I:/")
    if len(path_str) >= 2 and path_str[1] == ":":
        drive_letter = path_str[0].lower()
        rest_of_path = path_str[2:]  # Skip "D:"
        if rest_of_path.startswith("/"):
            rest_of_path = rest_of_path[1:]
        return Path(f"/mnt/{drive_letter}/{rest_of_path}")

    return Path(path_str)


def _resolve_top_segment(base: str, subpath: str) -> str:
    """Resolve `subpath`'s first path segment case-insensitively against
    what's actually on disk under `base` (e.g. code says "Realtime" but
    the real folder is cased differently, or vice versa) - any remaining
    segments are left untouched. Falls back to `subpath` unchanged when
    `base` doesn't exist yet or has no case-insensitive match, so scanning
    a not-yet-created category folder is still a harmless no-op."""
    head, sep, rest = subpath.partition("\\")
    try:
        target = head.lower()
        for entry in os.listdir(base):
            if entry.lower() == target:
                head = entry
                break
    except OSError:
        pass
    return head + sep + rest


# Category colors, project type info, and archive routing all live in
# pipeline_categories.py. Use category_color()/project_type_info()/
# archive_category_for() instead of inlining constants here.


class TrackerSettings:
    """Manages UI settings persistence for Project Tracker."""

    DEFAULT_SETTINGS = {
        "view_mode": "list",
        "list_scale": 100,
        "grid_scale": 100,
        "filter_statuses": ["active"],
        "file_manager": "",  # Empty = system default, or path like "C:\\Program Files\\fman\\fman.exe"
    }

    def __init__(self):
        self.settings_path = get_appdata_path() / "tracker_settings.json"
        self.settings = self._load()

    def _load(self) -> Dict:
        """Load settings from file or return defaults."""
        try:
            if self.settings_path.exists():
                with open(self.settings_path, 'r', encoding='utf-8') as f:
                    loaded = json.load(f)
                    # Merge with defaults to handle new settings
                    return {**self.DEFAULT_SETTINGS, **loaded}
        except Exception as e:
            logger.warning(f"Failed to load tracker settings: {e}")
        return self.DEFAULT_SETTINGS.copy()

    def save(self):
        """Save settings to file."""
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.settings_path, 'w', encoding='utf-8') as f:
                json.dump(self.settings, f, indent=2)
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
    """Handles archiving and unarchiving of project folders."""

    @staticmethod
    def _get_archive_dir(project_type: str, is_personal: bool, metadata: Dict = None) -> Path:
        """Get the archive directory for a project type."""
        settings = get_rack_settings()
        archive_category = archive_category_for(project_type) or "Other"
        archive_path_str = settings.get_archive_path(archive_category)
        archive_dir = _get_platform_path(archive_path_str)

        is_sandbox = metadata.get("is_sandbox", False) if metadata else False

        if is_sandbox:
            archive_dir = archive_dir / "_Sandbox"
        elif is_personal:
            archive_dir = archive_dir / "_Personal"
        elif project_type == "Physical" and metadata:
            # Preserve Physical subdirectory (Order, Product, Project)
            subtype = metadata.get("physical_subtype", "")
            if subtype:
                archive_dir = archive_dir / subtype

        return archive_dir

    @staticmethod
    def _get_active_dir(project_type: str, is_personal: bool, metadata: Dict = None) -> Path:
        """Get the active directory for a project type."""
        settings = get_rack_settings()
        archive_category = archive_category_for(project_type) or "Other"
        work_path_str = settings.get_work_path(archive_category)
        active_dir = _get_platform_path(work_path_str)

        is_sandbox = metadata.get("is_sandbox", False) if metadata else False

        if is_sandbox:
            active_dir = active_dir / "_Sandbox"
        elif is_personal:
            active_dir = active_dir / "_Personal"
        elif project_type == "Physical" and metadata:
            # Preserve Physical subdirectory (Order, Product, Project)
            subtype = metadata.get("physical_subtype", "")
            if subtype:
                active_dir = active_dir / subtype

        return active_dir

    @staticmethod
    def archive_project(project: Dict, db: ProjectDatabase) -> bool:
        """
        Archive a project by moving it to the archive directory.

        Args:
            project: Project dictionary
            db: ProjectDatabase instance

        Returns:
            True if successful, False otherwise
        """
        try:
            source_path = Path(project["path"])

            if not source_path.exists():
                messagebox.showerror(
                    "Folder Not Found",
                    f"Project folder does not exist:\n{source_path}"
                )
                return False

            project_identity.check_source(db, source_path, project["id"])
            # Determine archive category
            project_type = project.get("project_type", "")

            # Check if this is a personal project
            metadata = project.get("metadata", {})
            is_personal = metadata.get("is_personal", False)

            # Build archive path using RackSettings
            archive_dir = ArchiveManager._get_archive_dir(project_type, is_personal, metadata)
            archive_dir.mkdir(parents=True, exist_ok=True)

            archive_path = archive_dir / source_path.name
            if project_type == "Web" and archive_path.is_dir() and web_archive.backup_files(archive_path):
                # Profiles that still have snapshots in Archive must never overwrite them.
                fallback = archive_dir.parent / web_archive.PROJECTS / "_Personal" if is_personal else archive_dir / web_archive.PROJECTS
                fallback.mkdir(parents=True, exist_ok=True)
                archive_path = fallback / source_path.name

            # Check if archive path already exists
            if archive_path.exists():
                if project_type == "Web" or db.uses_identities:
                    messagebox.showerror("Archive conflict", f"Rename one folder before archiving to {archive_path}")
                    return False
                response = messagebox.askyesno(
                    "Archive Conflict",
                    f"Archive location already exists:\n{archive_path}\n\n"
                    "Do you want to overwrite it?"
                )
                if not response:
                    return False

                # Remove existing archive folder
                shutil.rmtree(archive_path)

            # Move folder to archive
            logger.info(f"Archiving: {source_path} -> {archive_path}")
            shutil.move(str(source_path), str(archive_path))

            # Update database
            db.archive_project(project["id"], str(archive_path))

            messagebox.showinfo(
                "Success",
                f"Project archived successfully to:\n{archive_path}"
            )

            logger.info(f"Successfully archived project: {project['id']}")
            return True

        except Exception as e:
            logger.error(f"Failed to archive project: {e}")
            messagebox.showerror(
                "Archive Failed",
                f"Failed to archive project:\n{str(e)}"
            )

            # Rollback: try to move folder back if it was moved
            try:
                if 'archive_path' in locals() and archive_path.exists() and not source_path.exists():
                    shutil.move(str(archive_path), str(source_path))
                    logger.info("Rolled back archive operation")
            except Exception as rollback_error:
                logger.error(f"Rollback failed: {rollback_error}")

            return False

    @staticmethod
    def unarchive_project(project: Dict, db: ProjectDatabase) -> bool:
        """
        Unarchive a project by moving it back to the active directory.

        The active path is computed from project type and personal status.

        Args:
            project: Project dictionary
            db: ProjectDatabase instance

        Returns:
            True if successful, False otherwise
        """
        try:
            source_path = Path(project["path"])

            if not source_path.exists():
                messagebox.showerror(
                    "Folder Not Found",
                    f"Archived folder does not exist:\n{source_path}"
                )
                return False

            project_identity.check_source(db, source_path, project["id"])
            # Compute the active path based on project type
            project_type = project.get("project_type", "")
            metadata = project.get("metadata", {})
            is_personal = metadata.get("is_personal", False)

            # Get the active directory for this project type
            active_dir = ArchiveManager._get_active_dir(project_type, is_personal, metadata)
            active_path = active_dir / source_path.name

            # Check if active path is already occupied
            if active_path.exists():
                response = messagebox.askyesnocancel(
                    "Path Conflict",
                    f"Active location is occupied:\n{active_path}\n\n"
                    "Yes: Rename and restore\n"
                    "No: Cancel"
                )

                if response is None or not response:
                    return False

                # Find available name with counter
                counter = 1
                base_name = active_path.name
                parent = active_path.parent

                while active_path.exists():
                    new_name = f"{base_name}_restored_{counter}"
                    active_path = parent / new_name
                    counter += 1

                logger.info(f"Using alternate path: {active_path}")

            # Ensure parent directory exists
            active_path.parent.mkdir(parents=True, exist_ok=True)

            # Move folder to active
            logger.info(f"Unarchiving: {source_path} -> {active_path}")
            shutil.move(str(source_path), str(active_path))

            # Update database — status goes back to "active"; the sandbox
            # flag (if any) lives in metadata and is preserved automatically.
            db.unarchive_project(project["id"], str(active_path))

            messagebox.showinfo(
                "Success",
                f"Project restored successfully to:\n{active_path}"
            )

            logger.info(f"Successfully unarchived project: {project['id']}")
            return True

        except Exception as e:
            logger.error(f"Failed to unarchive project: {e}")
            messagebox.showerror(
                "Unarchive Failed",
                f"Failed to unarchive project:\n{str(e)}"
            )

            # Rollback: try to move folder back if it was moved
            try:
                if 'active_path' in locals() and active_path.exists() and not source_path.exists():
                    shutil.move(str(active_path), str(source_path))
                    logger.info("Rolled back unarchive operation")
            except Exception as rollback_error:
                logger.error(f"Rollback failed: {rollback_error}")

            return False


class RenameManager:
    """Renames a project's display name and its on-disk folder.

    WooCommerce Order-type entries are special-cased: DocumentManager's
    folder-matching (wc_monitor.py's _find_by_order_number) only recognizes
    Order folders ending in "_<order_number>", so a renamed Order folder
    must keep that trailing suffix or the next poll would fail to find it
    and create a duplicate. Never overwrites an existing folder — if the
    computed target path already exists, the rename is refused.
    """

    @staticmethod
    def _resolve_folder(project: Dict) -> Path:
        """Return the on-disk folder Path for a project, preferring the
        work-drive path for active projects. Mirrors
        ProjectTrackerApp._resolve_project_folder."""
        stored_path = project.get("path", "")
        status = project.get("status", "active")
        if status != "active":
            return Path(stored_path)
        try:
            settings = get_rack_settings()
            folder = settings.convert_to_work_drive_path(stored_path)
            if not Path(folder).exists():
                folder = stored_path
            return Path(folder)
        except Exception:
            return Path(stored_path)

    @staticmethod
    def is_order_linked(project: Dict) -> Optional[str]:
        """Return the WooCommerce order number if this row's folder must
        keep a trailing _<order_number> suffix on rename, else None."""
        metadata = project.get("metadata", {}) or {}
        if metadata.get("physical_subtype") == "Order" and metadata.get("woo_order_number"):
            return str(metadata["woo_order_number"])
        return None

    @staticmethod
    def build_new_folder_name(project: Dict, new_display_name: str, current_folder_name: str) -> str:
        """Compute the new on-disk folder name for a rename.

        Never guesses: raises ValueError if it can't derive a safe rename
        from the data available, so the caller can surface the problem
        instead of silently producing a wrong or duplicate-prone name.
        """
        safe_name = sanitize_filename(new_display_name).strip()
        if not safe_name:
            raise ValueError("New name is empty after removing invalid characters.")

        order_number = RenameManager.is_order_linked(project)
        if order_number:
            # Rebuild from stable DB fields rather than string-slicing the
            # old "Order_<num>" name, which has no literal trace of a human
            # name in it to anchor a replace against.
            date = project.get("date_created") or datetime.now().strftime("%Y-%m-%d")
            client = project.get("client_name", "")
            parts = [p for p in (date, client, safe_name, order_number) if p]
            return "_".join(parts)

        # Generic case: replace the trailing project-name segment in place,
        # preserving whatever date/prefix/client segments already exist.
        old_display_name = project.get("project_name", "")
        if old_display_name and current_folder_name.endswith(old_display_name):
            prefix = current_folder_name[: -len(old_display_name)]
            return f"{prefix}{safe_name}"

        raise ValueError(
            f"Can't safely compute a new folder name: {old_display_name!r} "
            f"is not the trailing segment of {current_folder_name!r}.\n\n"
            "Rename the folder manually in Explorer, then refresh."
        )

    @staticmethod
    def rename_project(project: Dict, new_display_name: str, db: ProjectDatabase) -> bool:
        """
        Rename a project's folder on disk (if needed) and update the database.

        Args:
            project: Project dictionary
            new_display_name: New human-readable name
            db: ProjectDatabase instance

        Returns:
            True if successful, False otherwise
        """
        try:
            source_path = RenameManager._resolve_folder(project)

            if not source_path.exists():
                messagebox.showerror(
                    "Folder Not Found",
                    f"Project folder does not exist:\n{source_path}"
                )
                return False

            try:
                new_folder_name = RenameManager.build_new_folder_name(
                    project, new_display_name, source_path.name
                )
            except ValueError as e:
                messagebox.showerror("Rename Failed", str(e))
                return False

            if new_folder_name == source_path.name:
                # Only the display name changed — no disk move needed.
                db.rename_project(project["id"], new_display_name)
                logger.info(
                    f"Renamed project {project['id']} (label only, "
                    "folder name unchanged)"
                )
                return True

            target_path = source_path.parent / new_folder_name

            if target_path.exists():
                messagebox.showerror(
                    "Rename Conflict",
                    f"A folder already exists at:\n{target_path}\n\n"
                    "Choose a different name."
                )
                return False

            project_identity.check_source(db, source_path, project["id"])
            logger.info(f"Renaming: {source_path} -> {target_path}")
            source_path.rename(target_path)

            db.rename_project(
                project["id"], new_display_name,
                new_path=str(target_path),
                new_base_directory=project.get("base_directory"),
            )

            logger.info(f"Successfully renamed project: {project['id']}")
            return True

        except Exception as e:
            logger.error(f"Failed to rename project: {e}")
            messagebox.showerror("Rename Failed", f"Failed to rename project:\n{str(e)}")
            return False


class GridCard:
    """Handle to one project card drawn on the grid canvas."""

    __slots__ = ("bg_item", "x", "y", "size")

    def __init__(self, bg_item, x, y, size):
        self.bg_item, self.x, self.y, self.size = bg_item, x, y, size


_PHYSICAL_KIND_TAG = re.compile(r'^\d{4}-\d{2}-\d{2}_\s*(3DPrint|CNC|Technical|Arch)_')


def physical_kind(project: Dict) -> str:
    """Kind of a Physical project (3DPrint, CNC, Technical, Arch).

    Taken from the stored metadata, else from the tag in the folder name
    (projects imported before kinds existed), else 3DPrint -- orders and
    older folders carry no tag and are almost always prints.
    """
    kind = (project.get("metadata") or {}).get("physical_kind", "")
    if not kind:
        folder = os.path.basename(str(project.get("path", "")).replace("\\", "/").rstrip("/"))
        m = _PHYSICAL_KIND_TAG.match(folder)
        kind = m.group(1) if m else "3DPrint"
    return kind


def project_tag(project: Dict, type_info: Dict) -> Dict[str, str]:
    """{badge, color} shown on a project's card: its subtype tag and shade."""
    if type_info.get("category") == "Physical":
        style = kind_style("Physical", physical_kind(project))
        if style:
            return style
    return {"badge": type_info.get("badge", ""), "color": type_info.get("color", "#8b949e")}


class ProjectImporter:
    """Handles importing existing projects from filesystem."""

    # Regex patterns for parsing folder names
    PATTERNS = {
        "GD": r'^(\d{4}-\d{2}-\d{2})_([^_]+)_(.+)$',
        "FX": r'^(\d{4}-\d{2}-\d{2})_(?:FX|CG)_([^_]+)_(.+)$',
        "Physical": r'^(\d{4}-\d{2}-\d{2})_3DPrint_([^_]+)_(.+)$',
        "Godot": r'^(\d{4}-\d{2}-\d{2})_Godot_([^_]+)_(.+)$',
        "TD": r'^(\d{4}-\d{2}-\d{2})_TD_([^_]+)_(.+)$',
        "Resolume": r'^(\d{4}-\d{2}-\d{2})_RS_([^_]+)_(.+)$',
        "Audio": r'^(\d{4}-\d{2}-\d{2})_([^_]+)_(.+)$',
        "Photo": r'^(\d{4}-\d{2}-\d{2})_([^_]+)_(.+)$'
    }

    @classmethod
    def _build_scan_directories(cls):
        """Build scan directories from settings."""
        settings = get_rack_settings()
        active_base = settings.get_active_base()
        archive_base = settings.get_archive_base()

        def _p(base, subpath):
            """Build a scan path, tolerating a casing mismatch between the
            hardcoded category name below and the real on-disk folder."""
            return _get_platform_path(base + "\\" + _resolve_top_segment(base, subpath))

        active = {
            # Visual
            "Visual": _p(active_base, r"Visual"),
            "Visual_Personal": _p(active_base, r"Visual\_Personal"),
            "Visual_Sandbox": _p(active_base, r"Visual\_Sandbox"),
            # Audio
            "Audio": _p(active_base, r"Audio"),
            "Audio_Personal": _p(active_base, r"Audio\_Personal"),
            "Audio_Sandbox": _p(active_base, r"Audio\_Sandbox"),
            # Physical (scan each subdirectory separately)
            "Physical_Order": _p(active_base, r"Physical\Order"),
            "Physical_Product": _p(active_base, r"Physical\Product"),
            "Physical_Project": _p(active_base, r"Physical\Project"),
            "Physical_Personal": _p(active_base, r"Physical\_Personal"),
            # RealTime
            "RealTime": _p(active_base, r"Realtime"),
            "RealTime_Personal": _p(active_base, r"Realtime\_Personal"),
            "RealTime_Sandbox": _p(active_base, r"Realtime\_Sandbox"),
            # Photo
            "Photo": _p(active_base, r"Photo"),
            "Photo_Personal": _p(active_base, r"Photo\_Personal"),
            "Photo_Sandbox": _p(active_base, r"Photo\_Sandbox"),
            # Web
            "Web": _p(active_base, r"Web"),
            "Web_Personal": _p(active_base, r"Web\_Personal"),
        }

        archive = {
            # Visual
            "Visual": _p(archive_base, r"Visual"),
            "Visual_Personal": _p(archive_base, r"Visual\_Personal"),
            "Visual_Sandbox": _p(archive_base, r"Visual\_Sandbox"),
            # Audio
            "Audio": _p(archive_base, r"Audio"),
            "Audio_Personal": _p(archive_base, r"Audio\_Personal"),
            "Audio_Sandbox": _p(archive_base, r"Audio\_Sandbox"),
            # Physical (mirror active subdirectory structure)
            "Physical_Order": _p(archive_base, r"Physical\Order"),
            "Physical_Product": _p(archive_base, r"Physical\Product"),
            "Physical_Project": _p(archive_base, r"Physical\Project"),
            "Physical_Personal": _p(archive_base, r"Physical\_Personal"),
            # RealTime
            "RealTime": _p(archive_base, r"Realtime"),
            "RealTime_Personal": _p(archive_base, r"Realtime\_Personal"),
            "RealTime_Sandbox": _p(archive_base, r"Realtime\_Sandbox"),
            # Photo
            "Photo": _p(archive_base, r"Photo"),
            "Photo_Personal": _p(archive_base, r"Photo\_Personal"),
            "Photo_Sandbox": _p(archive_base, r"Photo\_Sandbox"),
            # Web
            "Web": _p(archive_base, r"Web"),
            "Web_Personal": _p(archive_base, r"Web\_Personal"),
            "Web_Projects": _p(archive_base, rf"Web\{web_archive.PROJECTS}"),
            "Web_Projects_Personal": _p(archive_base, rf"Web\{web_archive.PROJECTS}\_Personal"),
        }

        return active, archive

    @classmethod
    def collect_folders(cls, status_callback=None, identities=False):
        """Scan the active and archive project folders without touching the
        database (safe to run on a worker thread).

        Returns (folders, scanned_roots): every parseable project folder, and
        the scan roots that were listed completely. A root that is missing or
        could not be read (drive not mounted, NAS asleep) is not in
        scanned_roots, so a sync never removes the projects under it.
        """
        try:
            settings = get_rack_settings()
        except Exception:
            settings = None

        folders = []
        scanned_roots = []
        scan_dirs_active, scan_dirs_archive = cls._build_scan_directories()

        for status, scan_dirs in (("active", scan_dirs_active), ("archived", scan_dirs_archive)):
            for category, base_dir in scan_dirs.items():
                if not base_dir.exists():
                    continue
                is_sandbox_dir = "_Sandbox" in category
                if status_callback:
                    label = "archive" if status == "archived" else ("sandbox" if is_sandbox_dir else "active")
                    status_callback(f"Scanning {label} {category}...")
                found = []
                try:
                    for item in base_dir.iterdir():
                        if category == "Web" and item.name.casefold() == "_backups":
                            continue
                        if not item.is_dir():
                            continue
                        marker = None
                        if identities:
                            try:
                                marker = project_identity.read(item)
                            except (OSError, ValueError) as exc:
                                logger.warning(f"Cannot read identity in {item}: {exc}")
                                marker = "invalid"
                        if status == "archived" and category in ("Web", "Web_Personal"):
                            backups = web_archive.backup_files(item)
                            if backups or (backups == [] and marker is None):
                                continue
                        parsed = None
                        if marker is None and not item.name.startswith(('_', '.')):
                            parsed = cls._parse_folder_name(item.name, category.replace("Web_Projects", "Web"))
                        if not parsed and marker is None:
                            continue
                        stored_path = str(item)
                        stored_base = str(base_dir)
                        # Active projects are stored with the work drive path
                        if status == "active" and settings:
                            stored_path = settings.convert_to_work_drive_path(stored_path)
                            stored_base = settings.convert_to_work_drive_path(stored_base)
                        found.append({
                            "path": stored_path,
                            "base_dir": stored_base,
                            "scanned_path": str(item),  # original, for the duplicate check
                            "parsed": parsed,
                            "marker": marker,
                            "status": status,
                            "is_sandbox_origin": is_sandbox_dir,
                            "is_personal_origin": "_Personal" in category,
                        })
                except Exception:
                    folders.extend(found)  # keep what was read, but this root
                    continue               # wasn't scanned completely
                folders.extend(found)
                scanned_roots.append(str(base_dir))
                if status == "active" and settings:
                    scanned_roots.append(settings.convert_to_work_drive_path(str(base_dir)))

        return folders, scanned_roots

    @staticmethod
    def _register_folder(db: ProjectDatabase, folder_info: Dict) -> str:
        parsed = folder_info["parsed"]
        return db.register_project({
            "client_name": parsed["client"],
            "project_name": parsed["project"],
            "project_type": parsed["type"],
            "date_created": parsed["date"],
            "path": folder_info["path"],
            "base_directory": folder_info["base_dir"],
            "status": folder_info.get("status", "active"),
            "notes": "",
            "metadata": {
                "is_personal": parsed.get("is_personal", False),
                "is_sandbox": folder_info.get("is_sandbox_origin", False),
                "location": parsed.get("location", ""),
                "physical_subtype": parsed.get("physical_subtype", ""),
                "physical_kind": parsed.get("physical_kind", ""),
                "woo_order_number": parsed.get("woo_order_number", ""),
            }
        }, auto_save=False)

    @classmethod
    def scan_and_import(cls, db: ProjectDatabase, status_callback=None) -> Dict:
        """
        Scan filesystem and import new projects from both active and archive.
        Projects already in the database are left as they are.

        Returns:
            Dictionary with import statistics
        """
        stats = {"scanned": 0, "imported": 0, "skipped": 0, "errors": 0}
        folders, _roots = cls.collect_folders(status_callback, db.uses_identities)

        if status_callback:
            status_callback(f"Importing {len(folders)} projects...")

        for folder_info in folders:
            stats["scanned"] += 1
            try:
                stored_path = folder_info["path"]
                scanned_path = folder_info.get("scanned_path", stored_path)
                if folder_info.get("marker") or db.get_project_by_path(stored_path) or db.get_project_by_path(scanned_path):
                    stats["skipped"] += 1
                    continue
                cls._register_folder(db, folder_info)
                stats["imported"] += 1
            except Exception:
                stats["errors"] += 1

        if stats["imported"] > 0:
            db.save()

        return stats

    @staticmethod
    def _path_key(db: ProjectDatabase, path: str) -> str:
        return db.normalize_path(path or "").rstrip("\\/").casefold()

    @classmethod
    def plan_sync(cls, db: ProjectDatabase, snapshot: List[Dict], collected=None) -> Dict:
        """Work out what a sync would change, without changing anything.

        snapshot: copies of the database rows ({id, path, base_directory}).
        Safe to run on a worker thread when given a snapshot.

        Returns {"add": [folder_info], "move": [(project_id, folder_info)],
        "remove": [project_id]}:
          add    - folders on disk that are not in the database
          move   - a project whose folder vanished while a folder with the
                   same name appeared elsewhere (archived/restored/moved in
                   Explorer): the row keeps its id, notes and links
          remove - projects whose folder is gone from a root that was scanned
                   completely, and that no longer exist on disk
        """
        folders, roots = collected if collected is not None else cls.collect_folders(
            identities=db.uses_identities)
        plan = (cls._identity_plan(db, snapshot, folders) if db.uses_identities
                else cls._legacy_plan(db, snapshot, folders, roots))
        personal = cls._personal_fixes(db, snapshot, folders)
        if personal:
            plan["personal"] = personal
        return plan

    @staticmethod
    def _row_is_personal(row: Dict) -> Optional[bool]:
        """Whether a project row (or a sync snapshot entry) is fully personal:
        flagged and on the "Personal" client. None when the entry doesn't say."""
        if "personal" in row:
            return bool(row["personal"])
        if "metadata" not in row and "client_name" not in row:
            return None
        return (bool((row.get("metadata") or {}).get("is_personal"))
                and (row.get("client_name") or "").strip().lower() == "personal")

    @classmethod
    def _personal_fixes(cls, db, snapshot, folders) -> List[str]:
        """Projects already at a folder inside a _Personal folder that are not
        marked personal (moved there in Explorer before a sync knew to mark
        them). Only this direction: personal projects also live elsewhere."""
        rows = {cls._path_key(db, row.get("path")): row for row in snapshot}
        fixes = []
        for folder in folders:
            if not folder.get("is_personal_origin"):
                continue
            row = rows.get(cls._path_key(db, folder["path"])) or rows.get(
                cls._path_key(db, folder.get("scanned_path", folder["path"])))
            if row is not None and cls._row_is_personal(row) is False:
                fixes.append(row["id"])
        return fixes

    @classmethod
    def _legacy_plan(cls, db, snapshot, folders, roots) -> Dict:
        key = lambda p: cls._path_key(db, p)

        known = {key(row.get("path")) for row in snapshot}
        found_keys = set()
        new_folders = []
        for f in folders:
            k1, k2 = key(f["path"]), key(f.get("scanned_path", f["path"]))
            found_keys.update((k1, k2))
            if k1 not in known and k2 not in known:
                new_folders.append(f)

        root_keys = {key(r) for r in roots}
        gone = []
        for row in snapshot:
            if key(row.get("path")) in found_keys:
                continue
            if key(row.get("base_directory")) not in root_keys:
                continue  # not under a scanned root: leave it alone
            try:
                if _get_platform_path(row.get("path", "")).exists():
                    continue  # still there (e.g. a name the scan doesn't parse)
            except OSError:
                continue
            gone.append(row)

        # Pair a vanished project with a new folder of the same name
        def name_of(path):
            return re.split(r"[\\/]", (path or "").rstrip("\\/"))[-1].casefold()
        new_by_name = {}
        for f in new_folders:
            new_by_name.setdefault(name_of(f["path"]), []).append(f)
        gone_by_name = {}
        for row in gone:
            gone_by_name.setdefault(name_of(row.get("path")), []).append(row)

        moves = []
        for name, rows in gone_by_name.items():
            cands = new_by_name.get(name, [])
            if len(rows) == 1 and len(cands) == 1:
                moves.append((rows[0]["id"], cands[0]))
        moved_ids = {pid for pid, _f in moves}
        moved_folders = {id(f) for _pid, f in moves}

        return {
            "add": [f for f in new_folders if id(f) not in moved_folders],
            "move": moves,
            "remove": [row["id"] for row in gone if row["id"] not in moved_ids],
        }

    @classmethod
    def _identity_plan(cls, db, snapshot, folders):
        # A missing folder could be in transit or on a disconnected drive.
        # Never delete or pair by name when identity tracking is active.
        paths = {cls._path_key(db, p["path"]): p["id"] for p in snapshot}
        rows = {p["id"]: p for p in snapshot}
        plan = {"add": [], "move": [], "remove": []}
        claims = {}
        review = set()
        for folder in folders:
            pid = folder["marker"]
            owner = paths.get(cls._path_key(db, folder["path"]))
            if pid is None:
                if not owner:
                    plan["add"].append(folder)
                else:
                    review.add(folder["path"])
            elif pid not in rows:
                review.add(folder["path"])
            else:
                claims.setdefault(pid, []).append(folder)
        for pid, row in rows.items():
            matches = claims.get(pid, [])
            if len(matches) != 1:
                review.update(f["path"] for f in matches)
                if not matches:
                    review.add(row["path"])
                continue
            folder = matches[0]
            owner = paths.get(cls._path_key(db, folder["path"]))
            if owner == pid:
                continue
            if owner or not cls._old_location_gone(row["path"]):
                review.add(folder["path"])
                continue
            plan["move"].append((pid, dict(folder, previous_path=row["path"])))
        if review:
            plan["review"] = sorted(review)
        return plan

    @staticmethod
    def _old_location_gone(path):
        old = _get_platform_path(path)
        try:
            old.lstat()
        except FileNotFoundError:
            return old.parent.is_dir()
        except OSError:
            pass
        return False

    @classmethod
    def apply_sync(cls, db: ProjectDatabase, plan: Dict) -> Dict:
        """Apply a plan from plan_sync. Re-checks every change against the
        database as it is now, so a plan made from an older snapshot is safe."""
        stats = {"added": 0, "moved": 0, "removed": 0}
        review = set(plan.get("review", []))

        for folder_info in plan.get("add", []):
            if db.get_project_by_path(folder_info["path"]) or \
                    db.get_project_by_path(folder_info.get("scanned_path", folder_info["path"])):
                continue
            try:
                cls._register_folder(db, folder_info)
                stats["added"] += 1
            except Exception as e:
                logger.warning(f"Sync: could not add {folder_info.get('path')}: {e}")

        for project_id, folder_info in plan.get("move", []):
            row = db.get_project_by_id(project_id)
            if row is None or db.get_project_by_path(folder_info["path"]):
                continue
            if db.uses_identities:
                try:
                    if (row["path"] != folder_info.get("previous_path")
                            or not cls._old_location_gone(row["path"])
                            or project_identity.read(_get_platform_path(folder_info["path"])) != project_id):
                        review.add(folder_info["path"])
                        continue
                except (ValueError, OSError):
                    review.add(folder_info["path"])
                    continue
            db.sync_location(project_id, folder_info["path"], folder_info["base_dir"],
                             folder_info.get("status", row.get("status")),
                             folder_info.get("is_sandbox_origin", False),
                             folder_info.get("is_personal_origin", False))
            stats["moved"] += 1

        made_personal = 0
        for project_id in plan.get("personal", []):
            if db.get_project_by_id(project_id) is not None and db.mark_personal(project_id, auto_save=False):
                made_personal += 1
        if made_personal:
            stats["personal"] = made_personal

        remove = set(plan.get("remove", []))
        if remove and not db.uses_identities:
            stats["removed"] = db.remove_synced_projects(remove)

        if any(stats.values()):
            db.save()
        if review:
            stats["review"] = len(review)
            logger.warning(f"Review missing or conflicting project identities: {sorted(review)}")
        return stats

    @classmethod
    def _parse_audio_folder(cls, folder_name: str, is_personal: bool) -> Optional[Dict]:
        """Parse Audio folders.

        YYYY-MM-DD_PR_[Client_]Project   production
        YYYY-MM-DD_DJ_Name               DJ set / recording
        YYYY-MM-DD_[Client_]Project      older production folders without a tag
        """
        m = re.match(r'^(\d{4}-\d{2}-\d{2})_(.+)$', folder_name)
        if not m:
            return None
        date, rest = m.groups()

        ptype = "Audio-Production"
        tag = re.match(r'^(PR|DJ)_(.+)$', rest)
        if tag:
            ptype = "Audio-DJ" if tag.group(1) == "DJ" else "Audio-Production"
            rest = tag.group(2)

        if ptype == "Audio-DJ" or is_personal or "_" not in rest:
            client, project = "Personal", rest
        else:
            client, project = rest.split("_", 1)

        return {
            "date": date,
            "client": client,
            "project": project,
            "type": ptype,
            "is_personal": is_personal or client == "Personal",
        }

    @classmethod
    def _parse_folder_name(cls, folder_name: str, category: str) -> Optional[Dict]:
        """
        Parse folder name to extract project information.

        Args:
            folder_name: Folder name to parse
            category: Category from SCAN_DIRECTORIES

        Returns:
            Dictionary with date, client, project, type or None if not parseable
        """
        # Check if this is a personal or sandbox project
        is_personal = "_Personal" in category
        is_sandbox = "_Sandbox" in category

        # Extract physical subtype (Order, Product, Project) if present
        physical_subtype = ""
        if category.startswith("Physical_") and not is_personal:
            physical_subtype = category.split("_", 1)[1]  # "Order", "Product", "Project"

        base_category = category.replace("_Personal", "").replace("_Sandbox", "")
        # Normalize Physical subtypes back to "Physical" for pattern matching
        if base_category.startswith("Physical"):
            base_category = "Physical"

        # Visual: Try VJ pattern first, then VFX (CG_), then GD pattern
        if base_category == "Visual":
            # VJ pattern with client: YYYY-MM-DD_VJ_Client_Project
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_VJ_([^_]+)_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "VJ",
                    "is_personal": is_personal
                }
            # VJ pattern without client: YYYY-MM-DD_VJ_Project
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_VJ_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal",
                    "project": match.group(2),
                    "type": "VJ",
                    "is_personal": True
                }
            # FX pattern: YYYY-MM-DD_FX_Client_Project (also matches legacy _CG_)
            match = re.match(cls.PATTERNS["FX"], folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "FX",
                    "is_personal": is_personal
                }
            # FX/CG pattern without client: YYYY-MM-DD_FX_Project (for personal projects)
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_(?:FX|CG)_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal",
                    "project": match.group(2),
                    "type": "FX",
                    "is_personal": True
                }
            # PG pattern with client: YYYY-MM-DD_PG_Client_Project
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_PG_([^_]+)_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "PG",
                    "is_personal": is_personal
                }
            # PG pattern without client: YYYY-MM-DD_PG_Project
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_PG_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal",
                    "project": match.group(2),
                    "type": "PG",
                    "is_personal": True
                }
            # GD pattern with explicit prefix and client: YYYY-MM-DD_GD_Client_Project
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_GD_([^_]+)_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "GD",
                    "is_personal": is_personal
                }
            # GD pattern with explicit prefix, no client: YYYY-MM-DD_GD_Project
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_GD_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal",
                    "project": match.group(2),
                    "type": "GD",
                    "is_personal": True
                }
            # GD pattern (legacy, no type prefix): YYYY-MM-DD_Client_Project
            match = re.match(cls.PATTERNS["GD"], folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "GD",
                    "is_personal": is_personal
                }

        # Physical: 3DPrint, Order, or Technical pattern
        elif base_category == "Physical":
            # New WC order pattern: YYYY-MM-DD_ClientCamel_OrderNumber
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_([A-Za-z][A-Za-z0-9]*)_(\d+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": match.group(2),
                    "project": f"Order_{match.group(3)}",
                    "type": "Physical",
                    "is_personal": False,
                    "physical_subtype": physical_subtype or "Order",
                    "woo_order_number": match.group(3),
                }
            # Renamed WC order pattern (via the app's Rename action):
            # YYYY-MM-DD_ClientCamel_FriendlyName_OrderNumber. Must come
            # after the strict 3-segment pattern above so unrenamed
            # canonical folders keep matching that one first.
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_([A-Za-z][A-Za-z0-9]*)_(.+)_(\d+)$', folder_name)
            if match and physical_subtype in ("Order", ""):
                return {
                    "date": match.group(1),
                    "client": match.group(2),
                    "project": match.group(3),
                    "type": "Physical",
                    "is_personal": False,
                    "physical_subtype": physical_subtype or "Order",
                    "woo_order_number": match.group(4),
                }
            # Legacy WC order pattern: Order_{order_number}_{customer_name}
            match = re.match(r'^Order_(\d+)_(.+)$', folder_name)
            if match:
                return {
                    "date": "",
                    "client": match.group(2),
                    "project": f"Order_{match.group(1)}",
                    "type": "Physical",
                    "is_personal": False,
                    "physical_subtype": physical_subtype or "Order",
                    "woo_order_number": match.group(1),
                }
            # Tagged folders: YYYY-MM-DD_<3DPrint|CNC|Technical|Arch>_[Client_]Project
            # Product folders use "alles3d" as implicit client; personal folders
            # have no client, so everything after the tag is the project name.
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_\s*(3DPrint|CNC|Technical|Arch)_(.+)$', folder_name)
            if match:
                date, kind, rest = match.groups()
                if physical_subtype == "Product":
                    client, project, personal = "alles3d", rest, False
                elif is_personal or "_" not in rest:
                    client, project, personal = "Personal", rest, True
                else:
                    client, project = rest.split("_", 1)
                    personal = False
                return {
                    "date": date,
                    "client": client,
                    "project": project,
                    "type": "Physical",
                    "is_personal": personal,
                    "physical_subtype": physical_subtype,
                    "physical_kind": kind,
                }

        # RealTime: Try various patterns
        elif base_category == "RealTime":
            # Full FX/CG pattern: YYYY-MM-DD_FX_Client_Project (also matches legacy _CG_)
            match = re.match(cls.PATTERNS["FX"], folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "RealTime",
                    "is_personal": is_personal
                }
            # Simple FX/CG pattern: YYYY-MM-DD_FX_ProjectName (no client)
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_(?:FX|CG)_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal",
                    "project": match.group(2),
                    "type": "RealTime",
                    "is_personal": True
                }
            # Godot_ pattern
            match = re.match(cls.PATTERNS["Godot"], folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "Godot",
                    "is_personal": is_personal
                }
            # TD_ pattern
            match = re.match(cls.PATTERNS["TD"], folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "TD",
                    "is_personal": is_personal
                }
            # RS_ (Resolume) pattern
            match = re.match(cls.PATTERNS["Resolume"], folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "Resolume",
                    "is_personal": is_personal
                }
            # Simple: YYYY-MM-DD_ProjectName (no client)
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal",
                    "project": match.group(2),
                    "type": "RealTime",
                    "is_personal": True
                }

        # Audio: production (PR) and DJ projects
        elif base_category.startswith("Audio"):
            return cls._parse_audio_folder(folder_name, is_personal)

        # Photo: Date_Location_Activity
        elif base_category == "Photo":
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_([^_]+)_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else "Photo",
                    "project": match.group(3),
                    "location": match.group(2),
                    "type": "Photo",
                    "is_personal": is_personal
                }
            # Fallback: no location separator found
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else "Photo",
                    "project": match.group(2),
                    "location": "",
                    "type": "Photo",
                    "is_personal": is_personal
                }

        # Web: Date_Client_Project (client) or just ProjectName (personal)
        elif base_category == "Web":
            # Client project: YYYY-MM-DD_Client_Project
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_([^_]+)_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else match.group(2),
                    "project": match.group(3),
                    "type": "Web",
                    "is_personal": is_personal
                }
            # Date_Project (no client)
            match = re.match(r'^(\d{4}-\d{2}-\d{2})_(.+)$', folder_name)
            if match:
                return {
                    "date": match.group(1),
                    "client": "Personal" if is_personal else "Web",
                    "project": match.group(2),
                    "type": "Web",
                    "is_personal": is_personal
                }
            # No date - personal project (just folder name)
            if is_personal:
                from datetime import date
                return {
                    "date": date.today().isoformat(),
                    "client": "Personal",
                    "project": folder_name,
                    "type": "Web",
                    "is_personal": True
                }

        return None


class ProjectTrackerApp:
    """
    Project Tracker application.

    Can run as standalone window or be embedded in a parent frame.
    Use embedded=True when integrating into another application (like FastRack).
    """

    def __init__(self, root_or_frame, embedded=False, status_callback=None, hint_callback=None, creation_start_callback=None, creation_done_callback=None, creation_cancel_callback=None, session=None, defer_initial_refresh=False):
        """
        Initialize the Project Tracker.

        Args:
            root_or_frame: Either a Tk root window (standalone) or a Frame (embedded)
            embedded: If True, skip window configuration and header
            status_callback: Optional callback function for status messages (message, status_type)
            hint_callback: Optional callback function for showing keyboard hints (hint_text)
            creation_start_callback: Optional callback when project creation starts (FAB clicked)
            creation_done_callback: Optional callback when project creation completes successfully
            creation_cancel_callback: Optional callback when project creation is cancelled
        """
        self.embedded = embedded
        self.status_callback = status_callback
        self.hint_callback = hint_callback
        self.creation_start_callback = creation_start_callback
        self.creation_done_callback = creation_done_callback
        self.creation_cancel_callback = creation_cancel_callback
        # Shared session (supplied by the hub in embedded mode; owns the
        # authoritative scope filter). When None, the tracker falls back to
        # its own persisted settings for scopes.
        self.session = session

        if embedded:
            # Embedded mode: root_or_frame is the parent frame
            self.root = root_or_frame.winfo_toplevel()
            self.parent = root_or_frame
        else:
            # Standalone mode: root_or_frame is the Tk root
            self.root = root_or_frame
            self.parent = root_or_frame
            self.root.title("Project Tracker")
            self.root.geometry("1000x700")
            self.root.minsize(800, 600)

        # Initialize database
        self.db = ProjectDatabase()

        # Initialize settings
        self.settings = TrackerSettings()

        # Current selection
        self.selected_project = None
        # The project last selected per category selection ("Photo",
        # "Photo+Visual"), so coming back to a category, a refresh or a
        # sync brings you back to the project you were on.
        remembered = self.settings.get("remembered_projects", {})
        self._remembered_projects: Dict[str, str] = dict(remembered) if isinstance(remembered, dict) else {}
        self._remember_job = None
        # A project archived (or restored) here stays listed and selected
        # until another project is selected, even when its new status is
        # filtered out, so you can carry on with it (e.g. invoice it).
        self._keep_visible_id: Optional[str] = None
        self._details_shown_for = None  # the project dict the side panel shows
        self._pending_selection_id: Optional[str] = None
        self._record_windows: Dict[str, tk.Toplevel] = {}
        # Selected categories (set). Empty = no category filter (show all).
        self.selected_categories = set()
        self.tree_item_to_project = {}  # Map tree items to project data
        self._project_decks: Dict[str, "ProjectDeckWindow"] = {}  # Open decks, keyed by project id

        # Path tracking for clipboard copy
        self._current_active_path = None
        self._current_raw_path = None

        # Column sorting and ordering (load from settings)
        self.sort_column = self.settings.get("sort_column", "date")
        self.sort_reverse = self.settings.get("sort_reverse", True)  # True = descending (newest first)
        self.column_order = self.settings.get("column_order", ["date", "client", "project"])

        # Column drag state
        self._drag_column = None
        self._drag_start_x = None

        # Grid view selection tracking
        self.grid_selected_index = -1  # Last selected (for details panel + keyboard nav anchor)
        self.grid_selected_indices = set()  # All selected indices (for multi-select)
        self.grid_cards = []  # List of card frames for keyboard navigation
        self.grid_projects = []  # List of projects in grid order
        self.grid_cols = 1  # Current number of columns
        self._grid_scale_job = None  # pending after() that applies the size slider (see _on_grid_scale_changed)
        self._grid_populating = False  # a _populate_grid pass is running (see _populate_grid)
        self._grid_populate_again = False  # a rebuild was asked for while one was running
        self._refresh_job = None  # pending coalesced refresh_project_list (see _schedule_refresh)
        self._highlighted_indices = set()  # cards currently drawn as selected

        # Filter status (load from settings)
        # Status filter toggles — multiple can be active at once
        saved_statuses = self.settings.get("filter_statuses", None)
        # Backwards compat: old single "filter_status" setting
        if saved_statuses is None:
            old = self.settings.get("filter_status", "active")
            saved_statuses = ["active", "sandbox", "archived"] if old == "all" else [old]
        self.filter_toggles = {
            "active": tk.BooleanVar(value="active" in saved_statuses),
            "sandbox": tk.BooleanVar(value="sandbox" in saved_statuses),
            "archived": tk.BooleanVar(value="archived" in saved_statuses),
        }

        # Scope filter — set of enabled scopes (subset of {"personal", "client"}).
        # Empty set is allowed and means "show nothing for scope". Session
        # wins when present; otherwise load from the tracker's own settings.
        if self.session is not None:
            self.filter_scopes = set(self.session.scopes)
            self.session.add_listener(self._on_session_change)
        else:
            saved_scopes = self.settings.get("filter_scopes", None)
            if saved_scopes is None:
                # Backward compat with old single "filter_scope" string setting.
                old = self.settings.get("filter_scope", "all")
                saved_scopes = ["personal", "client"] if old == "all" else [old]
            self.filter_scopes = {s for s in saved_scopes if s in ("personal", "client")}
        self.scope_buttons = {}

        # Search query
        self.search_query = tk.StringVar()
        self.search_query.trace_add('write', self._on_search_changed)

        # Category buttons storage
        self.category_buttons = {}

        # Creation panel state management
        self.view_state = "PROJECT_LIST"  # "PROJECT_LIST", "SUBTYPE_SELECTION", "CREATION_FORM"
        self.creation_panel = None  # Frame for creation panel
        self.active_creator = None  # Current embedded creator instance
        self.fab_button = None  # Floating action button (green "+")

        # Subtype selection state (for keyboard navigation)
        self.subtype_buttons = []
        self.subtype_selected_index = 0
        self.subtype_category = None

        # Build UI
        self._build_ui()

        # Apply saved settings after UI is built
        self._apply_saved_settings()

        # Load projects. An embedding host that is about to apply its own
        # saved category selection passes defer_initial_refresh=True and calls
        # flush_initial_refresh() afterwards, so the (expensive) list is built
        # once with the right filter instead of built, destroyed and rebuilt.
        self._initial_refresh_pending = defer_initial_refresh
        if not defer_initial_refresh:
            self.refresh_project_list()

        logger.info("Project Tracker initialized")

    def _build_ui(self):
        """Build the user interface."""
        if not self.embedded:
            # Header (only for standalone mode)
            self._build_header()

        # Main content area
        main_frame = tk.Frame(self.parent, bg="#0d1117", highlightthickness=0, bd=0)
        main_frame.pack(fill=tk.BOTH, expand=True)

        # Left panel (project list)
        self._build_left_panel(main_frame)

        # Right panel (details)
        self._build_right_panel(main_frame)

    def _build_header(self):
        """Build header section."""
        header_frame = tk.Frame(self.root, bg="#2c3e50", height=60)
        header_frame.pack(fill=tk.X)
        header_frame.pack_propagate(False)

        title_label = tk.Label(
            header_frame,
            text="📊 Project Tracker",
            font=("Arial", 16, "bold"),
            fg="white",
            bg="#2c3e50"
        )
        title_label.pack(side=tk.LEFT, padx=20, pady=15)

    def _build_left_panel(self, parent):
        """Build left panel with category buttons (standalone mode only)."""
        # When embedded, skip entirely - categories handled by main pipeline UI
        if self.embedded:
            return

        # Full left panel with category buttons (standalone mode)
        left_frame = tk.Frame(parent, width=200, bg="#0d1117")
        left_frame.pack(side=tk.LEFT, fill=tk.Y, pady=5, padx=(5, 0))
        left_frame.pack_propagate(False)

        # Title - clickable to show all projects
        title_label = tk.Label(left_frame, text="Categories", bg="#0d1117", fg="white",
                              font=("Arial", 12, "bold"), cursor="hand2")
        title_label.pack(pady=(10, 15), padx=10)
        title_label.bind('<Button-1>', lambda e: self._clear_category_selection())

        # Category buttons frame
        buttons_frame = tk.Frame(left_frame, bg="#0d1117")
        buttons_frame.pack(fill=tk.BOTH, expand=True, padx=10)

        from pipeline_categories import creative_categories, category_emoji
        categories = [
            (name, category_emoji(name), category_color(name))
            for name in creative_categories()
        ]

        # Create category buttons in grid (2 columns)
        for idx, (name, icon, color) in enumerate(categories):
            row = idx // 2
            col = idx % 2

            # Use highlightthickness for selection border (doesn't shift layout)
            btn_frame = tk.Frame(buttons_frame, bg=color, relief=tk.FLAT, cursor="hand2",
                                highlightthickness=3, highlightbackground="#0d1117")
            btn_frame.grid(row=row, column=col, padx=2, pady=5, sticky="nsew")

            # Store reference
            self.category_buttons[name] = {"frame": btn_frame, "color": color}

            # Icon and name
            icon_label = tk.Label(btn_frame, text=icon, bg=color, fg="white", font=("Arial", 24))
            icon_label.pack(pady=(10, 2))

            name_label = tk.Label(btn_frame, text=name, bg=color, fg="white", font=("Arial", 9, "bold"))
            name_label.pack(pady=(0, 2))

            # Count label
            count_label = tk.Label(btn_frame, text="(0)", bg=color, fg="white", font=("Arial", 8))
            count_label.pack(pady=(0, 10))

            # Store count label
            self.category_buttons[name]["count_label"] = count_label

            # Click handler — Shift+click toggles in selection (multi-select).
            def make_click_handler(cat_name):
                return lambda e: self._select_category(
                    cat_name, additive=event_has_shift(e)
                )

            click_handler = make_click_handler(name)

            for widget in (btn_frame, icon_label, name_label, count_label):
                widget.bind('<Button-1>', click_handler)

        # Configure grid weights
        buttons_frame.columnconfigure(0, weight=1)
        buttons_frame.columnconfigure(1, weight=1)

        # Spacer
        tk.Frame(left_frame, bg="#0d1117", height=20).pack()

        # Bottom buttons
        import_btn = make_flat_button(
            left_frame, "📥 Import", self._import_projects,
            bg="#238636", fg="white", font=("Arial", 9, "bold"), pady=8,
        )
        import_btn.pack(fill=tk.X, padx=10, pady=5)

        refresh_btn = make_flat_button(
            left_frame, "🔄 Refresh", self.refresh_project_list,
            bg="#1c2128", fg="white", hover_bg="#262c36", font=("Arial", 9),
            pady=6,
        )
        refresh_btn.pack(fill=tk.X, padx=10, pady=5)

    def _build_right_panel(self, parent):
        """Build right panel with project list and details."""
        # Two columns: the project list (takes all spare width) and, to its
        # right, the collapsible Selected Project side panel.
        outer = tk.Frame(parent, bg="#0d1117", highlightthickness=0, bd=0)
        # Embedded in the hub, the hub already keeps the window margin; the
        # side panel then lines up edge-for-edge with the hub's sidebar.
        outer_pad = dict(padx=0, pady=0) if self.embedded else dict(padx=(0, 5), pady=5)
        outer.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, **outer_pad)
        self.tracker_outer = outer

        # The side panel is created (and packed) before the list column: pack
        # hands out space in packing order, so a fixed-width sibling packed
        # after the expand=True list column would be squeezed to nothing.
        self.details_frame = tk.Frame(outer, bg=SIDE_PANEL_BG, width=SIDE_PANEL_MIN_WIDTH,
                                      highlightthickness=0, bd=0)
        self.details_frame.pack_propagate(False)
        self.details_frame.pack(**self._details_pack())

        right_frame = tk.Frame(outer, bg="#0d1117", highlightthickness=0, bd=0)
        right_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Top: Search and filter
        controls_frame = tk.Frame(right_frame, bg="#0d1117")
        controls_frame.pack(fill=tk.X, padx=10, pady=10)

        # Search
        search_label = tk.Label(controls_frame, text="Search:", bg="#0d1117", fg="white", font=("Arial", 9))
        search_label.grid(row=0, column=0, sticky=tk.W, pady=5)

        self.search_entry = tk.Entry(controls_frame, textvariable=self.search_query, bg="#1c2128", fg="white",
                               insertbackground="white", font=("Arial", 10), width=30)
        self.search_entry.grid(row=0, column=1, sticky=tk.W, padx=(5, 15), pady=5)

        # Search hint on hover
        def on_search_enter(e):
            if self.hint_callback:
                self.hint_callback("Shortcut: Ctrl+F or /")

        def on_search_leave(e):
            if self.hint_callback:
                self.hint_callback("")

        search_label.bind("<Enter>", on_search_enter)
        search_label.bind("<Leave>", on_search_leave)
        self.search_entry.bind("<Enter>", on_search_enter)
        self.search_entry.bind("<Leave>", on_search_leave)

        # Scope toggle buttons (Personal / Work) — moved from the hub so the
        # project-filtering controls live next to the projects they affect.
        scope_frame = tk.Frame(controls_frame, bg="#0d1117")
        scope_frame.grid(row=0, column=2, sticky=tk.W, padx=(15, 0), pady=5)

        for idx, (value, text, shortcut) in enumerate(
            [("personal", "Personal", "1"), ("client", "Work", "2")]
        ):
            btn = tk.Label(
                scope_frame,
                text=text,
                font=("Arial", 9),
                fg="white",
                bg="#1c2128",
                padx=12,
                pady=4,
                cursor="hand2",
            )
            btn.pack(side=tk.LEFT, padx=(0, 2))

            def make_click(v):
                def on_click(e):
                    # Shift+click: toggle (multi-select).
                    # Plain click: select only this scope.
                    if self.session is not None:
                        self.session.toggle_scope(v, additive=event_has_shift(e))
                    else:
                        if event_has_shift(e):
                            new = set(self.filter_scopes)
                            if v in new:
                                new.discard(v)
                            else:
                                new.add(v)
                        else:
                            new = {v}
                        self.set_scopes(new)
                return on_click

            def make_enter(v, b, s):
                def on_enter(e):
                    if v not in self.filter_scopes:
                        b.configure(bg="#2d333b")
                    if self.hint_callback:
                        self.hint_callback(f"Shortcut: {s}")
                return on_enter

            def make_leave(v, b):
                def on_leave(e):
                    if v not in self.filter_scopes:
                        b.configure(bg="#1c2128")
                    if self.hint_callback:
                        self.hint_callback("")
                return on_leave

            btn.bind("<Button-1>", make_click(value))
            btn.bind("<Enter>", make_enter(value, btn, shortcut))
            btn.bind("<Leave>", make_leave(value, btn))

            self.scope_buttons[value] = btn

        self._update_scope_button_styles()

        # Filter buttons frame. Active/Archive are status toggles; Sandbox is
        # an orthogonal flag, so it sits in its own group separated by a thin
        # vertical divider to make the distinction visible at a glance.
        filter_frame = tk.Frame(controls_frame, bg="#0d1117")
        filter_frame.grid(row=0, column=3, sticky=tk.W, padx=(15, 0), pady=5)

        # Status group (Active, Archive)
        status_group = tk.Frame(filter_frame, bg="#0d1117")
        status_group.pack(side=tk.LEFT)

        # Store filter buttons for styling updates
        self.filter_buttons = {}

        # Sandbox uses an amber accent when selected to reinforce that it's
        # a distinct flag, not a status — matches the list-view sandbox tag.
        # Amber instead of purple so it doesn't clash with the Audio category
        # color.
        SANDBOX_SELECTED_BG = "#b45309"
        SANDBOX_SELECTED_FG = "#ffffff"
        SANDBOX_BASE_BG = "#1c2128"
        SANDBOX_HOVER_BG = "#3a2c14"

        def create_filter_toggle(parent, text, value, shortcut):
            """Create a filter toggle button (can be independently on/off)."""
            is_sandbox_btn = value == "sandbox"
            btn = tk.Label(
                parent,
                text=text,
                font=("Arial", 9),
                fg="white",
                bg=SANDBOX_BASE_BG,
                padx=12,
                pady=4,
                cursor="hand2"
            )
            btn.pack(side=tk.LEFT, padx=(0, 2))

            def on_click(e):
                # Sandbox is an extra modifier on top of the Active/Archive
                # status toggles, so it's always additive — clicking it just
                # flips its own state and leaves the rest alone. Shift+click
                # on any toggle is also additive (multi-select). A plain click
                # on Active/Archive collapses the *status* selection to that
                # one, but preserves Sandbox.
                if is_sandbox_btn or event_has_shift(e):
                    var = self.filter_toggles[value]
                    var.set(not var.get())
                else:
                    for k, v in self.filter_toggles.items():
                        if k == "sandbox":
                            continue
                        v.set(k == value)
                self._on_filter_changed()

            def on_enter(e):
                if not self.filter_toggles[value].get():
                    btn.configure(bg=SANDBOX_HOVER_BG if is_sandbox_btn else "#2d333b")
                # Show shortcut hint
                if self.hint_callback:
                    self.hint_callback(f"Toggle: {shortcut}")

            def on_leave(e):
                if not self.filter_toggles[value].get():
                    btn.configure(bg=SANDBOX_BASE_BG)
                # Clear shortcut hint
                if self.hint_callback:
                    self.hint_callback("")

            btn.bind("<Button-1>", on_click)
            btn.bind("<Enter>", on_enter)
            btn.bind("<Leave>", on_leave)

            self.filter_buttons[value] = btn
            return btn

        create_filter_toggle(status_group, "Active", "active", "4")
        create_filter_toggle(status_group, "Archive", "archived", "6")

        # Sandbox flag toggle — same row as the status toggles, with a small
        # gap (matching the gap between Work and Active) to visually group it
        # apart without a label or divider.
        tk.Frame(filter_frame, bg="#0d1117", width=15).pack(side=tk.LEFT)
        create_filter_toggle(filter_frame, "Sandbox", "sandbox", "5")

        # Update initial button styling
        self._update_filter_button_styles()

        # Spacer column that keeps the controls left-aligned (the project
        # count that used to fill it now lives under the project list).
        controls_frame.columnconfigure(4, weight=1)

        # Middle: Project list header ("Projects" ... size + view toggle).
        # Created here so the Physical pills below can live in it; packed
        # after the controls further down.
        list_header = tk.Frame(right_frame, bg="#0d1117")
        list_label = tk.Label(list_header, text="Projects", bg="#0d1117", fg="white",
                            font=("Arial", 10, "bold"))
        list_label.pack(side=tk.LEFT)
        self._projects_label = list_label

        # Physical subtype filter pills: next to the "Projects" label rather
        # than on an extra row, so the header keeps the same height in every
        # category (hidden unless Physical is selected).
        self.physical_subtype_frame = tk.Frame(list_header, bg="#0d1117")
        self.filter_physical_subtype = tk.StringVar(value="all")
        self.physical_subtype_buttons = {}

        subtype_label = tk.Label(
            self.physical_subtype_frame, text="Type:", bg="#0d1117", fg="#8b949e",
            font=("Arial", 9)
        )
        subtype_label.pack(side=tk.LEFT, padx=(0, 5))

        for value, text in [("all", "All"), ("Order", "Order"), ("Product", "Product"), ("Project", "Project")]:
            btn = tk.Label(
                self.physical_subtype_frame,
                text=text,
                font=("Arial", 9),
                fg="white",
                bg="#1c2128",
                padx=10,
                pady=3,
                cursor="hand2"
            )
            btn.pack(side=tk.LEFT, padx=(0, 2))

            def make_click(v):
                def on_click(e):
                    self.filter_physical_subtype.set(v)
                    self._update_physical_subtype_styles()
                    self.refresh_project_list()
                return on_click

            def make_enter(v, b):
                def on_enter(e):
                    if self.filter_physical_subtype.get() != v:
                        b.configure(bg="#2d333b")
                return on_enter

            def make_leave(v, b):
                def on_leave(e):
                    if self.filter_physical_subtype.get() != v:
                        b.configure(bg="#1c2128")
                return on_leave

            btn.bind("<Button-1>", make_click(value))
            btn.bind("<Enter>", make_enter(value, btn))
            btn.bind("<Leave>", make_leave(value, btn))
            self.physical_subtype_buttons[value] = btn

        self._update_physical_subtype_styles()

        # With both side panels open on a small screen the list column is too
        # narrow for search + toggles on one line: drop the toggles to a
        # second row instead of letting them run off the edge.
        self._controls_wrapped = False
        self._controls_parts = (controls_frame, search_label, scope_frame, filter_frame)
        controls_frame.bind("<Configure>", self._reflow_controls, add="+")

        list_header.pack(fill=tk.X, padx=10, pady=(5, 5))

        # View toggle buttons
        self.view_mode = tk.StringVar(value="list")

        # Toggle uses accent blue (#58a6ff) as the selected background so the
        # active view is unmistakable; unselected sits on a slightly raised
        # surface (#1c2128) so both buttons still read as clickable.
        grid_btn = make_toggle_button(list_header, text="⊞", variable=self.view_mode, value="grid",
                                      bg="#1c2128", fg="#8b949e", selectcolor="#58a6ff",
                                      activebackground="#2d333b", activeforeground="white",
                                      indicatoron=False, padx=10, pady=3, font=("Arial", 12, "bold"),
                                      borderwidth=0, highlightthickness=0,
                                      command=self._switch_view)
        grid_btn.pack(side=tk.RIGHT, padx=2)

        list_btn = make_toggle_button(list_header, text="≡", variable=self.view_mode, value="list",
                                      bg="#1c2128", fg="#8b949e", selectcolor="#58a6ff",
                                      activebackground="#2d333b", activeforeground="white",
                                      indicatoron=False, padx=10, pady=3, font=("Arial", 12, "bold"),
                                      borderwidth=0, highlightthickness=0,
                                      command=self._switch_view)
        list_btn.pack(side=tk.RIGHT, padx=2)

        # Track the buttons so _switch_view can refresh fg colour on the
        # selected one (Radiobutton's selectcolor only affects bg).
        self._view_mode_buttons = {"grid": grid_btn, "list": list_btn}

        def _view_btn_hint(text):
            def on_enter(e):
                if self.hint_callback:
                    self.hint_callback(text)
            def on_leave(e):
                if self.hint_callback:
                    self.hint_callback("")
            return on_enter, on_leave

        grid_enter, grid_leave = _view_btn_hint("Grid View: T")
        grid_btn.bind("<Enter>", grid_enter, add="+")
        grid_btn.bind("<Leave>", grid_leave, add="+")

        list_enter, list_leave = _view_btn_hint("List View: T")
        list_btn.bind("<Enter>", list_enter, add="+")
        list_btn.bind("<Leave>", list_leave, add="+")

        # Separate scale sliders for list and grid views
        self.list_scale_value = tk.IntVar(value=100)
        self.grid_scale_value = tk.IntVar(value=100)

        # List scale slider (shown when list view active)
        self.list_scale_frame = tk.Frame(list_header, bg="#0d1117")
        list_scale_label = tk.Label(self.list_scale_frame, text="Size:", bg="#0d1117", fg="#8b949e",
                                   font=("Arial", 8))
        list_scale_label.pack(side=tk.LEFT, padx=(0, 2))
        self.list_scale_slider = tk.Scale(self.list_scale_frame, from_=50, to=150, orient=tk.HORIZONTAL,
                                         variable=self.list_scale_value, command=self._on_list_scale_changed,
                                         bg="#0d1117", fg="white", highlightthickness=0,
                                         troughcolor="#1c2128", activebackground="#58a6ff",
                                         length=80, showvalue=False, sliderlength=15)
        self.list_scale_slider.pack(side=tk.LEFT)
        self.list_scale_frame.pack(side=tk.RIGHT, padx=(10, 2))

        # Grid scale slider (shown when grid view active)
        self.grid_scale_frame = tk.Frame(list_header, bg="#0d1117")
        grid_scale_label = tk.Label(self.grid_scale_frame, text="Size:", bg="#0d1117", fg="#8b949e",
                                   font=("Arial", 8))
        grid_scale_label.pack(side=tk.LEFT, padx=(0, 2))
        self.grid_scale_slider = tk.Scale(self.grid_scale_frame, from_=100, to=225, orient=tk.HORIZONTAL,
                                         variable=self.grid_scale_value, command=self._on_grid_scale_changed,
                                         bg="#0d1117", fg="white", highlightthickness=0,
                                         troughcolor="#1c2128", activebackground="#58a6ff",
                                         length=80, showvalue=False, sliderlength=15)
        self.grid_scale_slider.pack(side=tk.LEFT)
        # Grid slider hidden by default (list view is default)

        # Container for both views
        self.view_container = tk.Frame(right_frame, bg="#0d1117", highlightthickness=0, bd=0)
        self.view_container.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        # === LIST VIEW ===
        self.list_frame = tk.Frame(self.view_container, bg="#0d1117", highlightthickness=0, bd=0)

        # Wrapper frame to hide any white edges from treeview
        tree_wrapper = tk.Frame(self.list_frame, bg="#0d1117", highlightthickness=0, bd=0)
        tree_wrapper.pack(fill=tk.BOTH, expand=True)

        scrollbar = ttk.Scrollbar(tree_wrapper)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self._list_scrollbar = scrollbar

        # Treeview styling - dark theme to match container
        self.tree_style = ttk.Style()
        # Use 'clam' theme for better control over colors
        try:
            self.tree_style.theme_use('clam')
        except:
            pass

        # Shared flat scrollbar look (same as the Sandbox browser's)
        apply_clean_scrollbars()
        # Mouse wheel + trackpad scrolling for the grid, list and side panel
        # (app-wide; a no-op when the hub already turned it on).
        install_wheel_scrolling(self.root)

        # Base row height and font size (scaled later)
        self.base_row_height = 32
        self.base_list_font_size = 10

        self.tree_style.configure("Dark.Treeview",
                       background="#0d1117",
                       foreground="white",
                       fieldbackground="#0d1117",
                       borderwidth=0,
                       rowheight=self.base_row_height)
        self.tree_style.configure("Dark.Treeview.Heading",
                       background="#1c2128",
                       foreground="white",
                       font=("Arial", 10, "bold"))
        style_treeview_selection(self.tree_style, "Dark.Treeview")
        # Remove the border/focus highlight
        self.tree_style.layout("Dark.Treeview", [('Dark.Treeview.treearea', {'sticky': 'nswe'})])

        self.project_tree = ttk.Treeview(
            tree_wrapper,
            columns=("date", "client", "project"),
            displaycolumns=self.column_order,
            show="headings",
            yscrollcommand=scrollbar.set,
            selectmode="extended",
            style="Dark.Treeview"
        )

        # Tag styling for archived and sandbox projects in list view.
        # sandbox_archived = archived-styled row (grey) rendered italic so an
        # archived-sandbox project is distinguishable from a plain archive.
        self.project_tree.tag_configure("archived", foreground="#8b949e")
        self.project_tree.tag_configure("sandbox", foreground="#fbbf24")
        _tree_font = tkfont.nametofont("TkDefaultFont").copy()
        _tree_font.configure(slant="italic")
        self.project_tree.tag_configure(
            "sandbox_archived", foreground="#8b949e", font=_tree_font
        )

        # Column display names
        self.column_names = {"date": "Date", "client": "Client", "project": "Project"}

        # Configure columns with sort click handlers - equal widths, all stretch equally
        for col in ["date", "client", "project"]:
            self.project_tree.heading(col, text=self._get_column_header(col), anchor=tk.W,
                                      command=lambda c=col: self._on_column_click(c))
            self.project_tree.column(col, width=150, minwidth=80, stretch=True)

        self.project_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.project_tree.yview)

        # Bind column header drag events (use add=True to preserve default selection behavior)
        self.project_tree.bind('<Button-1>', self._on_tree_click, add=True)
        self.project_tree.bind('<B1-Motion>', self._on_tree_drag, add=True)
        self.project_tree.bind('<ButtonRelease-1>', self._on_tree_release, add=True)

        # Store project IDs mapped to tree items
        self.tree_item_to_project = {}
        self.project_tree.bind('<<TreeviewSelect>>', self._on_project_selected)
        self.project_tree.bind('<Return>', self._on_enter_key)
        self.project_tree.bind('<Double-1>', self._on_enter_key)
        # Override the Treeview's native arrow handling so we don't double-move
        # when the global root binding also fires _nav_item_up/down.
        self.project_tree.bind('<Up>', self._on_list_up)
        self.project_tree.bind('<Down>', self._on_list_down)

        # === GRID VIEW ===
        self.grid_frame = tk.Frame(self.view_container, bg="#0d1117", highlightthickness=0, bd=0)

        # Canvas with scrollbar for grid
        self.grid_canvas = tk.Canvas(self.grid_frame, bg="#0d1117", highlightthickness=0, bd=0, takefocus=True)
        grid_scrollbar = ttk.Scrollbar(self.grid_frame, orient=tk.VERTICAL, command=self.grid_canvas.yview)

        self.grid_canvas.configure(yscrollcommand=grid_scrollbar.set)
        grid_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self._grid_scrollbar = grid_scrollbar
        self.grid_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        # Everything in the grid is drawn on the canvas itself. No widget is
        # embedded in it: Tk draws embedded windows above canvas items, and a
        # frame that once held a label keeps its height after the label goes,
        # which hid the top of the first row of cards.

        # Bind resize and scroll events
        self.grid_canvas.bind("<Configure>", self._on_grid_canvas_resize)

        # Keyboard navigation for grid view
        self.grid_canvas.bind('<Left>', self._on_grid_left)
        self.grid_canvas.bind('<Right>', self._on_grid_right)
        self.grid_canvas.bind('<Up>', self._on_grid_up)
        self.grid_canvas.bind('<Down>', self._on_grid_down)
        self.grid_canvas.bind('<Return>', self._on_enter_key)
        # Wheel/trackpad scrolling: shared_wheel_scroll (installed app-wide).

        # Show list view by default
        self.list_frame.pack(fill=tk.BOTH, expand=True)

        # Footer row under the list: project count on the left, "+ New
        # Project" on the right. Every place that hides/re-shows
        # view_container must handle this bar too. Fixed
        # height, so the list doesn't change size when the button hides.
        self.count_bar = tk.Frame(right_frame, bg="#0d1117", highlightthickness=0, bd=0)
        self.count_bar.pack(before=self.view_container, **self.FOOTER_PACK)
        self.count_label = tk.Label(self.count_bar, text="", bg="#0d1117", fg="#8b949e",
                                    font=("Arial", 9))
        self.count_label.pack(side=tk.LEFT, padx=(2, 0))

        # The list column: creation panels are packed into it.
        self.right_frame = right_frame

        # Selected Project side panel (right of the list)
        self._build_details_panel()

        self._create_fab_button()

    def _reflow_controls(self, event=None):
        """Put the scope/status toggles beside the search box when they fit,
        otherwise on their own row underneath it."""
        controls, search_label, scope_frame, filter_frame = self._controls_parts
        if event is not None and event.widget is not controls:
            return
        one_line = (search_label.winfo_reqwidth() + 5 + self.search_entry.winfo_reqwidth() + 15
                    + 15 + scope_frame.winfo_reqwidth() + 15 + filter_frame.winfo_reqwidth())
        wrap = controls.winfo_width() < one_line
        if wrap == self._controls_wrapped:
            return
        self._controls_wrapped = wrap
        if wrap:
            # Both span the whole second row; the status toggles are offset
            # past the scope toggles so the two groups sit side by side.
            scope_frame.grid(row=1, column=0, columnspan=5, sticky=tk.W, padx=0, pady=(0, 5))
            filter_frame.grid(row=1, column=0, columnspan=5, sticky=tk.W,
                              padx=(scope_frame.winfo_reqwidth() + 15, 0), pady=(0, 5))
        else:
            scope_frame.grid(row=0, column=2, columnspan=1, sticky=tk.W, padx=(15, 0), pady=5)
            filter_frame.grid(row=0, column=3, columnspan=1, sticky=tk.W, padx=(15, 0), pady=5)

    # ----- Selected Project side panel --------------------------------

    # Size and look: shared_side_panel, the same for every page's panel.

    def _details_pack(self):
        """Pack options for the side panel: flush with the tracker's edges
        when embedded (matching the hub's sidebar), inset when standalone."""
        if self.embedded:
            return dict(side=tk.RIGHT, fill=tk.Y, padx=0, pady=0)
        return dict(side=tk.RIGHT, fill=tk.Y, padx=(0, 10), pady=10)

    def _build_details_panel(self):
        """Build the collapsible Selected Project panel inside details_frame.

        One vertical column: title, a few facts, the project's progress
        through its workflow, the primary action (its next step, or Open
        Folder), then Paths / Documents / Actions / Manage sections. Rows
        and buttons that don't apply to the selected project are hidden
        rather than shown disabled, and the body scrolls when the window is
        too short for it.
        """
        bg = SIDE_PANEL_BG
        muted = "#8b949e"
        pad = SIDE_PANEL_PAD

        self._details_collapsed = bool(self.settings.get("details_collapsed", False))
        self._details_width = None
        self._details_wrap_labels = []

        # Fold handle: a full-height bar down the panel's outer (right) edge,
        # so it stays put when the panel folds; folded,
        # the panel is just this bar. Clicking anywhere on it toggles (E).
        self.details_bar = ToggleBar(
            self.details_frame, on_toggle=self.toggle_details_panel,
            fold_glyph="»", unfold_glyph="«",
            hint="Show/Hide Project Panel: E", hint_callback=self.hint_callback)
        self.details_bar.frame.pack(side=tk.RIGHT, fill=tk.Y)

        # Expanded state
        self.details_content = tk.Frame(self.details_frame, bg=bg)

        # Top padding lines the title up with the bar's glyph.
        header = tk.Frame(self.details_content, bg=bg)
        header.pack(fill=tk.X, padx=pad, pady=(10, 0))
        tk.Label(header, text="SELECTED PROJECT", bg=bg, fg=muted,
                 font=("Arial", 8, "bold")).pack(side=tk.LEFT)

        # Scrollable body; its scrollbar only appears when the content is
        # taller than the panel (see _sync_details_scrollbar).
        self.details_scroll = ScrollableFrame(self.details_content, bg=bg)
        self.details_scroll.pack(fill=tk.BOTH, expand=True)
        self._details_scrollbar_shown = True
        body = self.details_scroll.get_frame()
        body.bind("<Configure>", self._sync_details_scrollbar, add="+")
        self.details_scroll.canvas.bind("<Configure>", self._sync_details_scrollbar, add="+")

        self.details_empty_label = tk.Label(
            body, text="Select a project to see its details.", bg=bg, fg=muted,
            font=("Arial", 9), anchor="w", justify="left",
        )
        self._details_wrap_labels.append(self.details_empty_label)

        # Everything below is only shown while a project is selected.
        self.details_sections = sections = tk.Frame(body, bg=bg)

        # Title block: project name (with the Pop out button beside it),
        # client underneath.
        self.detail_labels = {}
        title_row = tk.Frame(sections, bg=bg)
        title_row.pack(fill=tk.X, padx=pad, pady=(8, 0))
        # Pop out: the project in a small always-on-top window (the deck:
        # its Open Folder and actions, ui_project_deck). Beside the name
        # because it is about the project as a whole; ⧉ is the app's
        # "pop out into its own window" icon (the Invoice Manager's too).
        self.deck_btn = make_flat_button(
            title_row, "\u29c9  Pop out", self.open_deck_for_selected,
            bg=bg, fg=muted, hover_bg="#262c36", hover_fg="white",
            font=("Arial", 9), padx=8, pady=3,
        )
        self.deck_btn.pack(side=tk.RIGHT, anchor="n", padx=(8, 0))

        def _deck_hint(text):
            if self.hint_callback:
                self.hint_callback(text)
        self.deck_btn.bind(
            "<Enter>", lambda e: _deck_hint("Pop out in a small always-on-top window: Ctrl+D"),
            add="+")
        self.deck_btn.bind("<Leave>", lambda e: _deck_hint(""), add="+")
        self._set_deck_btn_state = lambda state: self.deck_btn.config(state=state)
        self._set_deck_btn_state(tk.DISABLED)

        title_label = tk.Label(title_row, text="", bg=bg, fg="white",
                               font=("Arial", 13, "bold"), anchor="w", justify="left")
        title_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._details_title_label = title_label
        client_label = tk.Label(sections, text="", bg=bg, fg=muted,
                                font=("Arial", 10), anchor="w", justify="left")
        client_label.pack(fill=tk.X, padx=pad, pady=(2, 0))
        self.detail_labels["project_name"] = title_label
        self.detail_labels["client_name"] = client_label
        # The title wraps narrower, beside the Pop out button
        # (_apply_details_width).
        self._details_wrap_labels.append(client_label)

        # Facts. A row whose value is empty for this project is hidden.
        meta = tk.Frame(sections, bg=bg)
        meta.pack(fill=tk.X, padx=pad, pady=(10, 0))
        self._detail_meta_rows = {}
        for i, (label, key) in enumerate([
            ("Type", "project_type"),
            ("Date", "date_created"),
            ("Order", "order_number"),
            ("Location", "location"),
        ]):
            caption = tk.Label(meta, text=label, bg=bg, fg=muted, font=("Arial", 8),
                               width=8, anchor="w")
            caption.grid(row=i, column=0, sticky="nw", pady=2)
            value_label = tk.Label(meta, text="", bg=bg, fg="white", font=("Arial", 9),
                                   anchor="w", justify="left")
            value_label.grid(row=i, column=1, sticky="w", pady=2)
            self.detail_labels[key] = value_label
            self._detail_meta_rows[key] = (caption, value_label)

        # Progress: where the project is in its workflow (project_workflow),
        # read from its folder each time - a checklist of the steps, each
        # with what the folder showed. Only for types that have a workflow.
        self.progress_frame = tk.Frame(sections, bg=bg)
        progress_head = tk.Frame(self.progress_frame, bg=bg)
        progress_head.pack(fill=tk.X, pady=(0, 6))
        tk.Label(progress_head, text="PROGRESS", bg=bg, fg=muted,
                 font=("Arial", 8, "bold"), anchor="w").pack(side=tk.LEFT)
        self.progress_count_label = tk.Label(progress_head, text="", bg=bg, fg=muted,
                                             font=("Arial", 8))
        self.progress_count_label.pack(side=tk.RIGHT)
        self.progress_rows = tk.Frame(self.progress_frame, bg=bg)
        self.progress_rows.pack(fill=tk.X)
        self._workflow = None

        # Primary action: the next step of the workflow when there is one
        # (Open Folder then steps back to a secondary button), else Open
        # Folder. Full width.
        primary = tk.Frame(sections, bg=bg)
        primary.pack(fill=tk.X, padx=pad, pady=(14, 0))
        self._primary_frame = primary

        # The next step, with a small ✓ beside it that ticks the step by
        # hand, for work the folder can't show (an invoice sent by mail).
        self.next_step_row = tk.Frame(primary, bg=bg)
        self.tick_btn = make_flat_button(
            self.next_step_row, "✓", self._tick_next_step,
            bg=self._SECONDARY_BG, fg="white", hover_bg=self._SECONDARY_HOVER,
            font=("Arial", 10, "bold"), padx=10, pady=6,
        )
        self.next_step_btn = make_icon_button(
            self.next_step_row, "", "", self._run_next_step,
            bg=self._PRIMARY_BG, fg="white", hover_bg=self._PRIMARY_HOVER,
            font=("Arial", 10, "bold"), icon_font=("Segoe UI Emoji", 11),
            padx=12, pady=6, icon_width=22, gap=6,
        )
        self.next_step_btn.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._hint_on_hover(self.tick_btn, lambda: (
            f"Mark \u201c{self._workflow.next_step.name}\u201d as done"
            if self._workflow and self._workflow.next_step else ""))
        self._hint_on_hover(self.next_step_btn, self._next_step_hint)

        self.open_btn = make_flat_button(
            primary, "📂 Open Folder", self._open_folder,
            bg=self._PRIMARY_BG, fg="white", hover_bg=self._PRIMARY_HOVER,
            font=("Arial", 10, "bold"), state=tk.DISABLED, padx=12, pady=6,
        )
        self.open_btn.pack(side=tk.TOP, fill=tk.X)

        def add_section(title):
            """A titled block under a hairline divider. Returns (frame, pack
            options); the caller packs it, since Actions comes and goes."""
            frame = tk.Frame(sections, bg=bg)
            tk.Frame(frame, bg="#30363d", height=1).pack(fill=tk.X, pady=(0, 10))
            tk.Label(frame, text=title, bg=bg, fg=muted, font=("Arial", 8, "bold"),
                     anchor="w").pack(fill=tk.X, pady=(0, 8))
            return frame

        self._details_section_pack = dict(fill=tk.X, padx=pad, pady=(14, 0))

        def side_button(parent, icon, text, command):
            return self._details_button(parent, icon, text, command,
                                        bg="#262c36", hover_bg="#30363d",
                                        state=tk.DISABLED)

        # --- Paths: caption above a clickable, wrapping value ---
        paths = add_section("PATHS")
        paths.pack(**self._details_section_pack)

        def link_row(caption, on_click, on_right_click, hint):
            row = tk.Frame(paths, bg=bg)
            tk.Label(row, text=caption, bg=bg, fg=muted, font=("Arial", 8),
                     anchor="w").pack(fill=tk.X)
            value = tk.Label(row, text="-", bg=bg, fg="#58a6ff", font=("Arial", 9),
                             cursor="hand2", anchor="w", justify="left")
            value.pack(fill=tk.X)
            value.bind("<Button-1>", lambda e: on_click())
            value.bind("<Button-3>", lambda e: on_right_click())

            def on_enter(e):
                value.configure(fg="#79c0ff")
                if self.hint_callback:
                    self.hint_callback(hint)

            def on_leave(e):
                value.configure(fg="#58a6ff")
                if self.hint_callback:
                    self.hint_callback("")

            value.bind("<Enter>", on_enter)
            value.bind("<Leave>", on_leave)
            self._details_wrap_labels.append(value)
            return row, value

        # Active path (only shown for active projects)
        self.active_path_frame, self.active_path_label = link_row(
            "Active", lambda: self._open_path_in_explorer("active"),
            lambda: self._copy_path_to_clipboard("active"),
            "Click: open  ·  Right-click: copy path",
        )
        self.active_path_frame.pack(**self._DETAILS_ROW_PACK)

        # RAW path (always shown)
        self.raw_path_frame, self.raw_path_label = link_row(
            "RAW", lambda: self._open_path_in_explorer("raw"),
            lambda: self._copy_path_to_clipboard("raw"),
            "Click: open  ·  Right-click: copy path",
        )
        self.raw_path_frame.pack(**self._DETAILS_ROW_PACK)

        # Website URL — read from/written to the project's own
        # Project_Details.txt (a "Website: <url>" line), normally filled in
        # once at project creation; that file is the single source of
        # truth, so hand-editing it there works too. Left-click opens it,
        # or prompts to set one if it's still empty; right-click always
        # opens the edit prompt.
        # Only Web projects have a website, so the row is shown for those
        # only (_display_project_details).
        self.website_frame, self.website_label = link_row(
            "Website", self._open_website, self._edit_website_url,
            "Click: open  ·  Right-click: edit URL",
        )

        # --- Documents ---
        # Every category has Project Details (in _LIBRARY, or the root without one), so it is always
        # listed (disabled until a details file exists). Order Details /
        # Invoice only exist once a project is linked to a WooCommerce order
        # (Physical), so they are hidden for every other project.
        documents = add_section("DOCUMENTS")
        documents.pack(**self._details_section_pack)

        # Project Details shares its row with a small Print button, which
        # prints the project's facts, Project_Details.txt and tracker notes
        # on the receipt printer (available for every project).
        # Everything about the project in one window (Ctrl+I): progress,
        # invoices and drafts, contacts, order, publishing, notes.
        self.record_btn = side_button(documents, "\U0001F4CB", "Project record  (Ctrl+I)",
                                      lambda: self.open_project_record())
        self.record_btn.pack(side=tk.TOP, fill=tk.X, pady=2)
        self.project_details_row = tk.Frame(documents, bg=bg)
        self.print_details_btn = make_flat_button(
            self.project_details_row, "Print", self._print_project_details,
            bg="#262c36", fg="white", hover_bg="#30363d", font=("Arial", 9),
            state=tk.DISABLED, padx=10, pady=5,
        )
        self.print_details_btn.pack(side=tk.RIGHT, fill=tk.Y, padx=(4, 0))
        self.project_details_btn = side_button(self.project_details_row, "📄", "Project Details",
                                               self._open_project_details)
        self.project_details_btn.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.order_details_btn = side_button(documents, "🧾", "Order Details", self._open_order_details)
        self.invoice_btn = side_button(documents, "💳", "Invoice", self._invoice_clicked)

        # --- Actions: project-context scripts ---
        # Populated in _populate_actions_section from the selected project's
        # project_type; the whole section is hidden when nothing applies.
        self.actions_frame = add_section("ACTIONS")
        self.actions_container = tk.Frame(self.actions_frame, bg=bg)
        self.actions_container.pack(fill=tk.X)
        # Buttons created on the fly per project; track them so we can clear.
        self._action_buttons = []

        # --- Manage ---
        self.manage_frame = add_section("MANAGE")
        self.manage_frame.pack(**self._details_section_pack)

        self.rename_btn = side_button(self.manage_frame, "✏️", "Rename", self._rename_project)
        self.archive_btn = side_button(self.manage_frame, "📦", "Archive", self._archive_project)
        self.unarchive_btn = side_button(self.manage_frame, "📤", "Un-Archive", self._unarchive_project)
        self.promote_btn = side_button(self.manage_frame, "🚀", "Promote to Active", self._promote_project)
        # Append a timestamped, project-tagged entry to the category-level
        # notes/<category>_notes.txt scratchpad. Per-project notes still live
        # in the project DB; this button is for the running category log.
        self.log_note_btn = side_button(self.manage_frame, "📝", "Log to Notes", self._log_to_category_notes)

        tk.Frame(sections, bg=bg, height=pad).pack(fill=tk.X)  # bottom breathing room

        self._clear_details()
        self._set_details_collapsed(self._details_collapsed, save=False)
        self.tracker_outer.bind("<Configure>", self._on_tracker_outer_resize, add="+")

    _DETAILS_ROW_PACK = dict(fill=tk.X, pady=(0, 6))
    # The side panel has one primary (green) button; the rest are secondary.
    _PRIMARY_BG, _PRIMARY_HOVER = "#238636", "#2ea043"
    _SECONDARY_BG, _SECONDARY_HOVER = "#262c36", "#30363d"
    # Progress checklist: (glyph, glyph colour, name colour) per step state.
    _STEP_LOOK = {
        project_workflow.DONE: ("✓", "#3fb950", "#c9d1d9"),
        project_workflow.SKIPPED: ("–", "#6e7681", "#6e7681"),
        project_workflow.NEXT: ("●", "white", "white"),
        project_workflow.TODO: ("○", "#6e7681", "#8b949e"),
        project_workflow.BLOCKED: ("⊘", "#d29922", "#8b949e"),
        project_workflow.UNKNOWN: ("?", "#d29922", "#8b949e"),
    }
    _STEP_NOTE_MAX = 30

    def details_nav_area(self):
        """(frame holding the side panel's clickables, its scroll canvas,
        the scrolled frame) for the hub's keyboard navigation (D)."""
        scroll = self.details_scroll
        return scroll.scrollable_frame, scroll.canvas, scroll.scrollable_frame

    def _notify_details_changed(self):
        """Tell the hub the side panel's contents changed (it re-lights its
        keyboard focus there)."""
        callback = getattr(self, "on_details_changed", None)
        if callback is not None:
            self.root.after_idle(callback)

    @staticmethod
    def _details_button(parent, icon, text, command, bg, hover_bg=None, state=tk.NORMAL):
        """One row button of the side panel (Documents / Actions / Manage).
        Every one goes through here so icons sit in the same fixed-width
        column and all labels start at the same x, whatever the emoji."""
        return make_icon_button(
            parent, icon, text, command,
            bg=bg, fg="white", hover_bg=hover_bg, font=("Arial", 9),
            padx=10, pady=5, icon_width=20, gap=6, state=state,
        )

    @staticmethod
    def _stack_buttons(buttons):
        """Re-pack a vertical stack of (button, visible) pairs in order,
        leaving out the ones that don't apply."""
        for btn, _visible in buttons:
            btn.pack_forget()
        for btn, visible in buttons:
            if visible:
                btn.pack(side=tk.TOP, fill=tk.X, pady=2)

    def _sync_details_scrollbar(self, _event=None):
        """Show the panel's scrollbar only while its content overflows."""
        scroll = self.details_scroll
        if scroll.scrollbar is None:
            return
        view_height = scroll.canvas.winfo_height()
        if view_height <= 1:  # not laid out yet
            return
        needed = scroll.scrollable_frame.winfo_reqheight() > view_height
        if needed == self._details_scrollbar_shown:
            return
        self._details_scrollbar_shown = needed
        if needed:
            scroll.scrollbar.pack(side="right", fill="y", before=scroll.canvas)
        else:
            scroll.scrollbar.pack_forget()
            scroll.canvas.yview_moveto(0)

    def _on_tracker_outer_resize(self, event):
        if event.widget is self.tracker_outer:
            self._apply_details_width(event.width)

    def _apply_details_width(self, outer_width=None):
        """Size the side panel for the tracker's current width (or to the
        collapsed rail) and re-wrap its text to fit."""
        if outer_width is None:
            outer_width = self.tracker_outer.winfo_width()
        width = side_panel_width(outer_width, self._details_collapsed)
        if width == self._details_width:
            return
        self._details_width = width
        self.details_frame.configure(width=width)
        if not self._details_collapsed:
            # Room for the side padding and the (sometimes shown) scrollbar,
            # so showing it never re-wraps the text.
            wrap = width - SIDE_PANEL_RAIL_WIDTH - 2 * SIDE_PANEL_PAD - 18
            for label in self._details_wrap_labels:
                label.configure(wraplength=wrap)
            self._details_title_label.configure(
                wraplength=max(60, wrap - self.deck_btn.winfo_reqwidth() - 8))
            for _caption, value_label in self._detail_meta_rows.values():
                value_label.configure(wraplength=wrap - 70)

    def _set_details_collapsed(self, collapsed, save=True):
        self._details_collapsed = bool(collapsed)
        if self._details_collapsed:
            self.details_content.pack_forget()
        else:
            self.details_content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.details_bar.set_collapsed(self._details_collapsed)
        self._apply_details_width()
        if save:
            self.settings.set("details_collapsed", self._details_collapsed)

    def toggle_details_panel(self):
        """Collapse the Selected Project panel to a thin rail, or bring it back."""
        run_without_flicker(self.details_frame,
                            lambda: self._set_details_collapsed(not self._details_collapsed))

    def _show_details_panel(self):
        """Re-pack the side panel after it was hidden for a creation form."""
        self.details_frame.pack(before=self.right_frame, **self._details_pack())

    # Footer row under the project list (same paddings as the header rows).
    # Packed at the bottom *before* the list, so a list that asks for more
    # height than fits can never squeeze the footer away.
    FOOTER_PACK = dict(side=tk.BOTTOM, fill=tk.X, padx=10, pady=(0, 8))

    GRID_EMPTY_TOP = 20  # where "No projects found" sits on the empty grid
    FAB_SIZE = 44      # the green "+" square
    FAB_MARGIN = 16    # its distance from the list's bottom and the scrollbar

    def _create_fab_button(self):
        """Create the floating action button for project creation."""
        # Create FAB as a fixed-size frame with label for precise control
        fab_size = self.FAB_SIZE  # Square size in pixels

        self.fab_button = tk.Frame(
            self.view_container,
            width=fab_size,
            height=fab_size,
            bg="#3fb950",
            cursor="hand2"
        )
        self.fab_button.pack_propagate(False)  # Prevent resizing based on content

        # Label with big plus sign centered in the frame
        self.fab_label = tk.Label(
            self.fab_button,
            text="+",
            font=("Arial", 34, "bold"),
            bg="#3fb950",
            fg="white",
            cursor="hand2"
        )
        self.fab_label.place(relx=0.5, rely=0.5, anchor="center")

        # Bind click events to both frame and label (use ButtonRelease for reliability)
        self.fab_button.bind("<ButtonRelease-1>", lambda e: self._on_fab_clicked())
        self.fab_label.bind("<ButtonRelease-1>", lambda e: self._on_fab_clicked())

        # Hover effects
        def on_enter(e):
            self.fab_button.configure(bg="#2ea043")
            self.fab_label.configure(bg="#2ea043")
            if self.hint_callback:
                self.hint_callback("Create New Project: Ctrl+N")

        def on_leave(e):
            self.fab_button.configure(bg="#3fb950")
            self.fab_label.configure(bg="#3fb950")
            if self.hint_callback:
                self.hint_callback("")

        self.fab_button.bind("<Enter>", on_enter)
        self.fab_button.bind("<Leave>", on_leave)
        self.fab_label.bind("<Enter>", on_enter)
        self.fab_label.bind("<Leave>", on_leave)

        # Fixed footer height (that of a header button), whatever it holds.
        sizer = tk.Label(self.count_bar, text="+", font=("Arial", 9, "bold"), padx=12, pady=4)
        self.count_bar.configure(height=sizer.winfo_reqheight())
        sizer.destroy()
        self.count_bar.pack_propagate(False)

        # Update FAB visibility (and place it) based on current category
        self._update_fab_visibility()

    def _place_fab(self):
        """Bottom-right of the list/grid, a fixed distance in from its edges
        and always left of the scrollbar (a relative 97%/97% position used to
        drift with the window size and overlap the scrollbar)."""
        grid = getattr(self, "view_mode", None) is not None and self.view_mode.get() == "grid"
        scrollbar = getattr(self, "_grid_scrollbar" if grid else "_list_scrollbar", None)
        bar = scrollbar.winfo_reqwidth() if scrollbar is not None else 0
        self.fab_button.place(relx=1.0, rely=1.0, anchor="se",
                              x=-(bar + self.FAB_MARGIN), y=-self.FAB_MARGIN)

    def _can_create_project(self) -> bool:
        """New projects can be made: one creative category, no form open."""
        return self.view_state == "PROJECT_LIST" and self._sole_creative_category() is not None

    def _set_count(self, selected: int, total: int):
        """Footer text: "58 projects", or "3 of 58 selected"."""
        if selected > 0:
            text = f"{selected} of {total} selected"
        else:
            text = f"{total} project" + ("" if total == 1 else "s")
        self.count_label.config(text=text)

    def _sole_creative_category(self):
        """Return the single selected creative category, or None if not exactly one."""
        creative = [c for c in self.selected_categories if is_creative_category(c)]
        if len(creative) == 1 and len(self.selected_categories) == 1:
            return creative[0]
        return None

    def _update_fab_visibility(self):
        """Show/hide FAB based on current category and view state."""
        if self.fab_button is None:
            return

        # Only with exactly one creative category selected, and not while a
        # creation form is open.
        if self._can_create_project():
            self._place_fab()
            self.fab_button.lift()  # Ensure FAB stays on top
            self.fab_label.lift()   # Also lift the label
        else:
            self.fab_button.place_forget()

    def _on_fab_clicked(self):
        """Handle FAB button click."""
        # Prevent opening multiple panels - only allow one structure panel at a time
        if self.view_state != "PROJECT_LIST":
            return

        category = self._sole_creative_category()
        if category is None:
            messagebox.showinfo(
                "Select Category",
                "Please select exactly one creative category before creating a project."
            )
            return

        # Notify parent that creation is starting
        if self.creation_start_callback:
            self.creation_start_callback()

        # Check if category has multiple subtypes
        if has_multiple_subtypes(category):
            self._show_subtype_selection(category)
        else:
            # Single subtype - open form directly
            subtypes = get_subtypes_for_category(category)
            if subtypes:
                self._open_creation_form(category, subtypes[0])

    def _show_subtype_selection(self, category):
        """Show panel with subtype selection buttons."""
        self.view_state = "SUBTYPE_SELECTION"
        self._update_fab_visibility()

        # Hide the view container (list/grid views), count bar and details panel
        self.view_container.pack_forget()
        self.count_bar.pack_forget()
        self.details_frame.pack_forget()

        # Create selection panel
        self.creation_panel = tk.Frame(self.right_frame, bg="#1c2128")
        self.creation_panel.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Header with back button and category color
        header_color = category_color(category) or "#1c2128"
        header = tk.Frame(self.creation_panel, bg=header_color, height=50)
        header.pack(fill=tk.X)
        header.pack_propagate(False)

        back_btn = make_flat_button(
            header, "< Back", self._close_creation_panel,
            bg=header_color, fg="white", hover_fg="#cccccc", font=("Arial", 10),
        )
        back_btn.pack(side=tk.LEFT, padx=10, pady=10)

        header_label = tk.Label(
            header,
            text=f"Create New {category} Project",
            font=("Arial", 14, "bold"),
            fg="white",
            bg=header_color
        )
        header_label.pack(pady=15)

        # Buttons container - horizontal layout
        buttons_frame = tk.Frame(self.creation_panel, bg="#1c2128")
        buttons_frame.pack(expand=True, pady=30)

        # Store subtype buttons for keyboard navigation
        self.subtype_buttons = []
        self.subtype_selected_index = 0
        self.subtype_category = category

        # Create buttons for each subtype - horizontally spaced
        subtypes = get_subtypes_for_category(category)
        for idx, subtype in enumerate(subtypes):
            display_name = get_subtype_display_name(subtype)
            btn = make_flat_button(
                buttons_frame, display_name,
                lambda s=subtype: self._open_creation_form(category, s),
                bg="#238636", fg="white", hover_bg="#2ea043", font=("Arial", 12),
                padx=20, pady=10,
            )
            btn.pack(side=tk.LEFT, padx=10)
            self.subtype_buttons.append({"button": btn, "subtype": subtype})

        # Highlight first button by default
        self._update_subtype_selection()

        # Bind keyboard navigation to the creation panel
        self.creation_panel.bind('<Left>', self._on_subtype_left)
        self.creation_panel.bind('<Right>', self._on_subtype_right)
        self.creation_panel.bind('<Return>', self._on_subtype_enter)
        self.creation_panel.focus_set()

    def _update_subtype_selection(self):
        """Update visual highlighting for subtype selection."""
        for idx, item in enumerate(self.subtype_buttons):
            if idx == self.subtype_selected_index:
                # Highlighted - darker green with border
                item["button"].configure(bg="#2ea043", highlightbackground="white", highlightthickness=2)
            else:
                # Normal green
                item["button"].configure(bg="#238636", highlightthickness=0)

    def _on_subtype_left(self, event):
        """Navigate left in subtype selection."""
        if self.subtype_buttons and self.subtype_selected_index > 0:
            self.subtype_selected_index -= 1
            self._update_subtype_selection()
        return "break"  # Stop event propagation

    def _on_subtype_right(self, event):
        """Navigate right in subtype selection."""
        if self.subtype_buttons and self.subtype_selected_index < len(self.subtype_buttons) - 1:
            self.subtype_selected_index += 1
            self._update_subtype_selection()
        return "break"  # Stop event propagation

    def _on_subtype_enter(self, event):
        """Select current subtype and open creation form."""
        if self.subtype_buttons and 0 <= self.subtype_selected_index < len(self.subtype_buttons):
            subtype = self.subtype_buttons[self.subtype_selected_index]["subtype"]
            self._open_creation_form(self.subtype_category, subtype)
        return "break"  # Stop event propagation

    def _open_creation_form(self, category, subtype):
        """Open the embedded creation form for a specific subtype."""
        self.view_state = "CREATION_FORM"
        self._update_fab_visibility()

        # Clear any existing creation panel (subtype selection)
        if self.creation_panel:
            self.creation_panel.destroy()
            self.creation_panel = None

        # Hide the view container (list/grid views), count bar and details panel
        self.view_container.pack_forget()
        self.count_bar.pack_forget()
        self.details_frame.pack_forget()

        # Create form panel
        self.creation_panel = tk.Frame(self.right_frame, bg="#1c2128")
        self.creation_panel.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Header with back button
        header_color = category_color(category) or "#1c2128"
        header = tk.Frame(self.creation_panel, bg=header_color, height=50)
        header.pack(fill=tk.X)
        header.pack_propagate(False)

        back_btn = make_flat_button(
            header, "< Back", self._close_creation_panel,
            bg=header_color, fg="white", hover_fg="#cccccc", font=("Arial", 10),
        )
        back_btn.pack(side=tk.LEFT, padx=10, pady=10)

        display_name = get_subtype_display_name(subtype)
        header_label = tk.Label(
            header,
            text=f"New {display_name} Project",
            font=("Arial", 14, "bold"),
            fg="white",
            bg=header_color
        )
        header_label.pack(pady=15)

        # Form container frame
        form_container = tk.Frame(self.creation_panel, bg="#0d1117")
        form_container.pack(fill=tk.BOTH, expand=True)

        # Get the creator class and instantiate it in embedded mode
        creator_class = get_creator_class(category, subtype)
        if creator_class:
            try:
                self.active_creator = creator_class(
                    form_container,
                    embedded=True,
                    on_project_created=self._on_project_created,
                    on_cancel=self._close_creation_panel,
                    project_db=self.db
                )
            except Exception as e:
                logger.error(f"Failed to create embedded form: {e}")
                messagebox.showerror("Error", f"Failed to open creation form: {e}")
                self._close_creation_panel()
        else:
            logger.error(f"Creator class not found for {category}/{subtype}")
            messagebox.showerror("Error", f"Creator not found for {category}/{subtype}")
            self._close_creation_panel()

    def _on_project_created(self, project_data):
        """Handle successful project creation from embedded form."""
        logger.info(f"Project created: {project_data.get('project_name')}")

        # Register project in database (centralized for all categories)
        if self.db and project_data:
            try:
                project_id = self.db.register_project(project_data)
                logger.info(f"Registered project in database: {project_id}")
            except Exception as e:
                logger.error(f"Failed to register project in database: {e}")
                messagebox.showerror("Project registration failed",
                                     f"The folder was created, but the project could not be saved.\n"
                                     f"{project_data.get('path')}\n\n{e}")
                self.db.reload()
                return

        self._close_creation_panel(notify_cancel=False)
        self._update_status(f"Created project: {project_data.get('project_name')}")

        # Notify parent that creation is done — parent handles
        # filter switching, refresh, and project selection
        if self.creation_done_callback:
            self.creation_done_callback(project_data)

    def _get_category_for_type(self, project_type: str) -> Optional[str]:
        """Map a project_type string to its tracker category."""
        if project_type in ("GD", "FX", "VFX", "VJ") or project_type.startswith("Visual-"):
            return "Visual"
        elif project_type == "Audio" or project_type.startswith("Audio-"):
            return "Audio"
        elif project_type == "Physical":
            return "Physical"
        elif project_type in ("Godot", "TD", "Resolume", "RealTime"):
            return "RealTime"
        elif project_type == "Photo":
            return "Photo"
        elif project_type == "Web":
            return "Web"
        return None

    def _select_project_by_path(self, path: str):
        """Select a project by its path in whichever view is active.

        Match normalized full paths so active and archived names can coincide.
        """
        if not path:
            return
        target = os.path.normcase(self.db.normalize_path(path))

        if self.view_mode.get() == "grid":
            for idx, project in enumerate(self.grid_projects):
                if os.path.normcase(project.get('path', '')) == target:
                    logger.debug(f"_select_project_by_path: found at grid index {idx}")
                    self.grid_selected_index = idx
                    self._select_grid_card(idx)
                    return
            logger.debug(f"_select_project_by_path: not found in {len(self.grid_projects)} grid projects")
        else:
            for item_id, project in self.tree_item_to_project.items():
                if os.path.normcase(project.get('path', '')) == target:
                    self.project_tree.selection_set(item_id)
                    self.project_tree.see(item_id)
                    self.selected_project = project
                    self._display_project_details(project)
                    return

    def _close_creation_panel(self, notify_cancel=True):
        """Close the creation panel and return to project list.

        Args:
            notify_cancel: If True, notify parent that creation was cancelled.
                          Set to False when called after successful creation.
        """
        # Clean up creator
        self.active_creator = None

        # Clean up subtype selection state
        self.subtype_buttons = []
        self.subtype_selected_index = 0
        self.subtype_category = None

        # Destroy creation panel
        if self.creation_panel:
            self.creation_panel.destroy()
            self.creation_panel = None

        # Reset state
        self.view_state = "PROJECT_LIST"

        # Show the view container, count bar and details panel again (in correct order)
        self.view_container.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        self.count_bar.pack(before=self.view_container, **self.FOOTER_PACK)
        self._show_details_panel()

        # Update FAB visibility
        self._update_fab_visibility()

        # Notify parent of cancellation
        if notify_cancel and self.creation_cancel_callback:
            self.creation_cancel_callback()

    def set_category(self, category_name: Optional[str]):
        """Single-category setter (kept for backward compat)."""
        self.set_categories([category_name] if category_name else [])

    def set_categories(self, category_names):
        """Set selected categories (public method for external callers like the hub)."""
        # If in creation mode, close it first
        if self.view_state != "PROJECT_LIST":
            self._close_creation_panel(notify_cancel=False)

        self.selected_categories = {n for n in (category_names or []) if n}

        # Update category button styles if in standalone mode
        for name, btn_info in self.category_buttons.items():
            self._update_category_card_style(btn_info, name)

        self._update_fab_visibility()
        self._update_physical_subtype_visibility()
        self._schedule_refresh()

    def _apply_saved_settings(self):
        """Apply saved settings after UI is built."""
        # Apply scale values
        saved_list_scale = self.settings.get("list_scale", 100)
        saved_grid_scale = self.settings.get("grid_scale", 100)

        self.list_scale_value.set(saved_list_scale)
        self.grid_scale_value.set(saved_grid_scale)

        # Apply list scale to treeview
        scale = saved_list_scale / 100.0
        new_row_height = int(self.base_row_height * scale)
        new_font_size = max(7, int(self.base_list_font_size * scale))
        self.tree_style.configure("Dark.Treeview", rowheight=new_row_height,
                                  font=("Arial", new_font_size))

        # Apply view mode
        saved_view_mode = self.settings.get("view_mode", "list")
        self.view_mode.set(saved_view_mode)

        # Switch to the saved view (without saving again)
        if saved_view_mode == "grid":
            self.list_frame.pack_forget()
            self.list_scale_frame.pack_forget()
            self.grid_frame.pack(fill=tk.BOTH, expand=True)
            self.grid_scale_frame.pack(side=tk.RIGHT, padx=(10, 2))

        # Sync toggle-button fg with the active view (selectcolor only swaps bg).
        if hasattr(self, "_view_mode_buttons"):
            for mode, btn in self._view_mode_buttons.items():
                btn.configure(fg="white" if mode == saved_view_mode else "#8b949e")

        # Update filter button styles based on saved filter
        self._update_filter_button_styles()

        logger.debug(f"Applied saved settings: view={saved_view_mode}, list_scale={saved_list_scale}, grid_scale={saved_grid_scale}")

    def _update_status(self, message: str, status_type: str = "info"):
        """Log status message to GUI and file logger."""
        logger.info(message)
        if self.status_callback:
            self.status_callback(message, status_type)

    def _select_category(self, category_name, *, additive=False):
        """Handle category button selection.

        Plain selection collapses to a single category. When ``additive`` is
        True (Shift+click), toggle this category in the existing set.
        """
        # If in creation mode, close it first
        if self.view_state != "PROJECT_LIST":
            self._close_creation_panel(notify_cancel=False)

        if additive:
            if category_name in self.selected_categories:
                self.selected_categories.discard(category_name)
            else:
                self.selected_categories.add(category_name)
        else:
            self.selected_categories = {category_name}

        # Update all button styles
        for name, btn_info in self.category_buttons.items():
            self._update_category_card_style(btn_info, name)

        self._update_fab_visibility()
        self._update_physical_subtype_visibility()
        self._schedule_refresh()

    def _update_category_card_style(self, btn_info, name):
        """Update category button styling based on selection state."""
        frame = btn_info["frame"]

        if name in self.selected_categories:
            # Selected style - white highlight border
            frame.configure(highlightbackground="white")
        else:
            # Unselected style - blend with background
            frame.configure(highlightbackground="#0d1117")

    def _clear_category_selection(self):
        """Clear category selection to show all projects."""
        # If in creation mode, close it first
        if self.view_state != "PROJECT_LIST":
            self._close_creation_panel(notify_cancel=False)

        self.selected_categories = set()

        # Update all button styles
        for name, btn_info in self.category_buttons.items():
            self._update_category_card_style(btn_info, name)

        self._update_fab_visibility()
        self._update_physical_subtype_visibility()
        self._schedule_refresh()

    def flush_initial_refresh(self):
        """Build the project list now if the deferred first refresh never ran."""
        if getattr(self, "_initial_refresh_pending", False):
            self.refresh_project_list()

    def _schedule_refresh(self, delay_ms: int = 25):
        """Refresh the list shortly, once, however many switches arrive meanwhile.

        Category shortcuts can be pressed faster than the grid can be rebuilt;
        rebuilding for every press queues up seconds of work. The buttons and
        the rest of the UI still update at once; only the project list waits
        for a brief pause in the input and is then built for the last choice.
        """
        self._cancel_scheduled_refresh()
        try:
            self._refresh_job = self.project_tree.after(delay_ms, self._run_scheduled_refresh)
        except tk.TclError:
            self._refresh_job = None
            self.refresh_project_list()

    def _cancel_scheduled_refresh(self):
        if self._refresh_job is not None:
            try:
                self.project_tree.after_cancel(self._refresh_job)
            except tk.TclError:
                pass
            self._refresh_job = None

    def _run_scheduled_refresh(self):
        self._refresh_job = None
        self.refresh_project_list()

    def refresh_project_list(self):
        """Refresh the project list from database based on selected category."""
        self._cancel_scheduled_refresh()
        self._initial_refresh_pending = False
        # Clear tree
        for item in self.project_tree.get_children():
            self.project_tree.delete(item)

        # Enabled filter toggles. "active"/"archived" are statuses;
        # "sandbox" is an orthogonal flag (metadata.is_sandbox).
        enabled = self._get_active_statuses()

        # Get search query
        query = self.search_query.get().strip()

        # The search pool needs archived rows whenever archive OR sandbox is
        # on, since an archived-sandbox project is surfaced by either toggle.
        include_archived = "archived" in enabled or "sandbox" in enabled
        if query:
            projects = self.db.search_projects(query, include_archived=include_archived)
        else:
            projects = self.db.get_all_projects(status="all")

        # Filter by toggles:
        #   active  → status=="active" AND NOT is_sandbox
        #   archived → status=="archived"
        #   sandbox → is_sandbox (any status)
        if enabled:
            want_active = "active" in enabled
            want_archived = "archived" in enabled
            want_sandbox = "sandbox" in enabled
            def _matches(p):
                is_sandbox = p.get("metadata", {}).get("is_sandbox", False)
                status = p.get("status")
                if self._keep_visible_id and p.get("id") == self._keep_visible_id:
                    return True  # just archived/restored here: stays until you move on
                if want_sandbox and is_sandbox:
                    return True
                if want_archived and status == "archived":
                    return True
                if want_active and status == "active" and not is_sandbox:
                    return True
                return False
            projects = [p for p in projects if _matches(p)]
        else:
            projects = []

        # Filter by scope (personal/client). Sandbox projects follow the same
        # dichotomy as regular projects — a sandbox folder without a client
        # name is personal, one with a client (e.g. Polysense) is a client
        # test project — so the scope filter applies to them too.
        scopes = self.filter_scopes
        def _is_personal(p):
            return (p.get("client_name", "").lower() == "personal" or
                    p.get("metadata", {}).get("is_personal", False))
        if not scopes:
            projects = []
        elif scopes == {"personal"}:
            projects = [p for p in projects if _is_personal(p)]
        elif scopes == {"client"}:
            projects = [p for p in projects if not _is_personal(p)]
        # else: scopes == {"personal", "client"} → no filter

        # Group projects by category
        from pipeline_categories import creative_categories, category_emoji
        categories = {
            name: {
                "icon": category_emoji(name),
                "projects": [],
                "color": category_color(name),
            }
            for name in creative_categories()
        }

        # Categorize all projects via the unified archive_category lookup
        for project in projects:
            project_type = project.get("project_type", "")
            cat = archive_category_for(project_type)
            if cat in categories:
                categories[cat]["projects"].append(project)

        # Update category button counts
        for cat_name, cat_info in categories.items():
            if cat_name in self.category_buttons:
                btn_info = self.category_buttons[cat_name]
                count = len(cat_info["projects"])
                btn_info["count_label"].config(text=f"({count})")

        # Filter by selected categories (union). Empty set = show all.
        if self.selected_categories:
            category_projects = []
            for name in self.selected_categories:
                category_projects.extend(categories.get(name, {}).get("projects", []))
        else:
            category_projects = []
            for cat_info in categories.values():
                category_projects.extend(cat_info["projects"])

        # Filter by physical subtype if applicable (only meaningful when Physical
        # is the single selected category).
        physical_subtype = self.filter_physical_subtype.get()
        if (self.selected_categories == {"Physical"}
                and physical_subtype != "all"):
            category_projects = [
                p for p in category_projects
                if p.get("metadata", {}).get("physical_subtype", "") == physical_subtype
            ]

        # Sort by selected column
        sort_key_map = {
            "date": lambda p: p.get("date_created", ""),
            "client": lambda p: p.get("client_name", "").lower(),
            "project": lambda p: p.get("project_name", "").lower()
        }
        sort_key = sort_key_map.get(self.sort_column, sort_key_map["date"])
        category_projects.sort(key=sort_key, reverse=self.sort_reverse)

        # Clear the project ID mapping
        self.tree_item_to_project = {}

        # Populate tree with flat list
        for project in category_projects:
            project_type = project.get("project_type", "")
            type_info = project_type_info(project_type)

            # Get display values
            date_str = project.get("date_created", "")
            client_name = project.get("client_name", "")
            project_name = project.get('project_name', '')

            # Insert into tree. Sandbox is a flag, not a status. An
            # archived-sandbox row gets the sandbox_archived tag (italic
            # grey); a plain active-sandbox row gets the sandbox tag.
            status = project.get("status")
            is_sandbox = project.get("metadata", {}).get("is_sandbox", False)
            if status == "archived" and is_sandbox:
                row_tags = ("sandbox_archived",)
            elif is_sandbox:
                row_tags = ("sandbox",)
            else:
                row_tags = (status,)
            item_id = self.project_tree.insert(
                "",
                tk.END,
                values=(date_str, client_name, project_name),
                tags=row_tags
            )

            # Store mapping from tree item to project
            self.tree_item_to_project[item_id] = project

        # Update count label (total and selected)
        count = len(category_projects)
        selected = len(self.project_tree.selection())
        self._set_count(selected, count)

        if self.selected_categories:
            cat_label = ", ".join(sorted(self.selected_categories))
            logger.debug(f"Refreshed project list: {count} projects in {cat_label}")
        else:
            logger.debug(f"Refreshed project list: {count} projects")

        # Back on the project you were on (this category's last one otherwise).
        self._pending_selection_id = self._restore_selection()

        # Also refresh grid view if it's currently visible
        if self.view_mode.get() == "grid":
            self._populate_grid()

    def _switch_view(self):
        """Switch between list and grid view."""
        view = self.view_mode.get()

        # Save view mode preference
        self.settings.set("view_mode", view)

        # Refresh button fg so the active view's icon is white on the accent
        # bg while the inactive one stays muted (selectcolor only swaps bg).
        if hasattr(self, "_view_mode_buttons"):
            for mode, btn in self._view_mode_buttons.items():
                btn.configure(fg="white" if mode == view else "#8b949e")

        self._update_fab_visibility()

        if view == "list":
            self.grid_frame.pack_forget()
            self.grid_scale_frame.pack_forget()
            self.list_frame.pack(fill=tk.BOTH, expand=True)
            self.list_scale_frame.pack(side=tk.RIGHT, padx=(10, 2))
            self.project_tree.focus_set()
            # Restore selection from selected_project
            if self.selected_project:
                for item_id, project in self.tree_item_to_project.items():
                    if project.get("id") == self.selected_project.get("id"):
                        self.project_tree.selection_set(item_id)
                        self.project_tree.see(item_id)
                        break
        else:
            self.list_frame.pack_forget()
            self.list_scale_frame.pack_forget()
            self.grid_frame.pack(fill=tk.BOTH, expand=True)
            self.grid_scale_frame.pack(side=tk.RIGHT, padx=(10, 2))
            self._populate_grid()
            # Set focus for keyboard navigation
            self.grid_canvas.focus_set()
            # Restore selection from selected_project
            if self.selected_project:
                for idx, project in enumerate(self.grid_projects):
                    if project.get("id") == self.selected_project.get("id"):
                        self.grid_selected_index = idx
                        self._select_grid_card(idx)
                        break
            elif self.grid_projects:
                # No selection, select first
                self.grid_selected_index = 0
                self._select_grid_card(0)

    def _on_list_scale_changed(self, value):
        """Handle list scale slider change - update row height and font size."""
        scale = int(value) / 100.0  # Convert to multiplier (0.5 - 1.5)
        new_row_height = int(self.base_row_height * scale)
        new_font_size = max(7, int(self.base_list_font_size * scale))
        self.tree_style.configure("Dark.Treeview", rowheight=new_row_height,
                                  font=("Arial", new_font_size))
        # Save scale preference
        self.settings.set("list_scale", int(value))

    def _on_grid_scale_changed(self, value):
        """Handle grid scale slider change - repopulate grid.

        This runs inside the Scale widget's own redraw. Rebuilding the grid
        right here ends in update_idletasks() (_scroll_to_grid_card), which
        redraws the Scale, which calls this command again, and so on without
        end - on macOS that froze the whole app. So only note the value here
        and rebuild from the event loop, once per burst of slider movement
        (which also saves the settings file once instead of on every step).
        """
        self._grid_scale_value_pending = int(value)
        if self._grid_scale_job is None:
            self._grid_scale_job = self.grid_canvas.after(40, self._apply_grid_scale)

    def _apply_grid_scale(self):
        """Save the slider's last value and rebuild the grid with it."""
        self._grid_scale_job = None
        try:
            self.settings.set("grid_scale", self._grid_scale_value_pending)
            if self.view_mode.get() == "grid":
                self._populate_grid()
        except tk.TclError:
            pass  # window closed while the update was waiting

    def _get_scaled_card_size(self) -> int:
        """Get card size based on current grid scale value."""
        base_card_size = 120
        scale = self.grid_scale_value.get() / 100.0
        return int(base_card_size * scale)

    def _on_grid_canvas_resize(self, event):
        """Keep the empty-grid message centred and repopulate on resize."""
        self.grid_canvas.coords("grid_empty", event.width / 2, self.GRID_EMPTY_TOP)
        # Repopulate grid when resized to adjust number of columns
        if self.view_mode.get() == "grid" and self.tree_item_to_project:
            cols = max(1, event.width // (self._get_scaled_card_size() + 16))
            if cols != self.grid_cols:
                self._populate_grid()

    def _populate_grid(self):
        """Populate the grid view with project cards.

        A rebuild that is asked for while another one is running (events
        processed by update_idletasks() halfway through it) must not start
        inside it - the inner one would destroy the cards the outer one is
        still creating. It is run once more after the current one instead.
        """
        if self._grid_populating:
            self._grid_populate_again = True
            return
        self._grid_populating = True
        try:
            self._populate_grid_now()
        finally:
            self._grid_populating = False
        if self._grid_populate_again:
            self._grid_populate_again = False
            try:
                self.grid_canvas.after_idle(self._populate_grid)
            except tk.TclError:
                pass

    def _populate_grid_now(self):
        # Reset grid tracking BEFORE removing items
        self.grid_cards = []
        self.grid_projects = []
        self.grid_selected_indices = set()
        self._highlighted_indices = set()

        # Cards are drawn as canvas items, not widgets: Tk on Windows spends
        # ~1.5 ms per widget on layout, so a grid of 75 cards (450 widgets)
        # took most of a second to appear. Dropping the items is instant.
        self.grid_canvas.delete("card")

        # Get current projects (use the same data as list view)
        projects = list(self.tree_item_to_project.values())

        if not projects:
            self.grid_canvas.create_text(
                max(1, self.grid_canvas.winfo_width()) / 2, self.GRID_EMPTY_TOP,
                text="No projects found", fill="#8b949e", font=("Arial", 11),
                anchor="n", tags=("card", "grid_empty"))
            self.grid_selected_index = -1
            self.grid_canvas.configure(scrollregion=(0, 0, 1, 1))
            return

        # Calculate number of columns based on canvas width and scaled card size
        canvas_width = self.grid_canvas.winfo_width()
        card_size = self._get_scaled_card_size()
        padding = 16  # Total padding between cards
        self.grid_cols = max(1, canvas_width // (card_size + padding))

        # Create grid of project cards
        for idx, project in enumerate(projects):
            row = idx // self.grid_cols
            col = idx % self.grid_cols

            card = self._create_project_card(project, row, col, card_size)
            self.grid_cards.append(card)
            self.grid_projects.append(project)

        rows = (len(projects) + self.grid_cols - 1) // self.grid_cols
        # Extra room under the last row while the "+" button floats there,
        # so the bottom-right card can always be scrolled clear of it.
        room = self.FAB_SIZE + self.FAB_MARGIN if self._can_create_project() else 0
        self.grid_canvas.configure(
            scrollregion=(0, 0, max(1, canvas_width), rows * (card_size + padding) + room))

        # Keep the project you were on selected (by id: the cards changed),
        # otherwise the same position, or the first card.
        target = self._pending_selection_id or (self.selected_project or {}).get("id")
        index = next((i for i, p in enumerate(self.grid_projects) if p.get("id") == target), None)
        if index is not None:
            self.grid_selected_index = index
        elif self.grid_selected_index >= len(self.grid_projects):
            self.grid_selected_index = 0 if self.grid_projects else -1

        # Highlight current selection
        if self.grid_selected_index >= 0:
            self.grid_selected_indices = {self.grid_selected_index}
            self._highlight_grid_cards()
            self._update_grid_count_label()

        # Ensure FAB stays on top after grid population
        if self.fab_button and self.view_state == "PROJECT_LIST":
            self.fab_button.lift()
            self.fab_label.lift()


    def _grid_font(self, size: int, bold: bool = False):
        """Shared Font objects for the grid cards (one per size/weight)."""
        cache = self.__dict__.setdefault("_grid_fonts", {})
        key = (size, bold)
        if key not in cache:
            cache[key] = tkfont.Font(root=self.grid_canvas, family="Arial", size=size,
                                     weight="bold" if bold else "normal")
        return cache[key]

    @staticmethod
    def _wrap_card_text(text: str, font, width: int, max_lines: int = 3) -> str:
        """Word-wrap text to the pixel width, at most max_lines lines ('...' if cut)."""
        lines, current = [], ""
        for word in text.split():
            while font.measure(word) > width and len(word) > 1:
                n = len(word) - 1
                while n > 1 and font.measure(word[:n]) > width:
                    n -= 1
                if current:
                    lines.append(current)
                    current = ""
                lines.append(word[:n])
                word = word[n:]
            candidate = f"{current} {word}".strip()
            if font.measure(candidate) <= width:
                current = candidate
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)
        if len(lines) > max_lines:
            lines = lines[:max_lines]
            last = lines[-1]
            while last and font.measure(last + "...") > width:
                last = last[:-1]
            lines[-1] = last + "..."
        return "\n".join(lines)

    def _create_project_card(self, project: Dict, row: int, col: int, card_size: int = 120):
        """Draw a single square project card for grid view (canvas items, one tag per card)."""
        canvas = self.grid_canvas
        project_type = project.get("project_type", "")
        type_info = project_type_info(project_type)
        status = project.get("status", "active")

        # Scale factor for fonts based on card size (120 is base)
        font_scale = card_size / 120.0
        name_font = self._grid_font(max(7, int(8 * font_scale)), bold=True)
        small_font = self._grid_font(max(6, int(7 * font_scale)))
        badge_size = max(5, int(5 * font_scale))
        badge_font = self._grid_font(badge_size)
        tag_font = self._grid_font(max(5, int(6 * font_scale)), bold=True)

        # Truncation length for subtitle
        client_max = max(6, int(10 * font_scale))

        # Colors - dim for archived projects, tint for sandbox. Sandbox is a
        # flag, not a status - an archived project can also be sandbox.
        tag_style = project_tag(project, type_info)
        accent_color = tag_style["color"]
        is_archived = status == "archived"
        is_sandbox_flag = bool(project.get("metadata", {}).get("is_sandbox", False))
        card_bg = ITEM_BG
        title_fg = "white"
        sub_fg = "#8b949e"
        bar_height = max(3, int(4 * font_scale))

        pad = 8
        x0 = pad + col * (card_size + 2 * pad)
        y0 = pad + row * (card_size + 2 * pad)
        x1, y1 = x0 + card_size, y0 + card_size
        card_index = len(self.grid_cards)  # Current index (before this card is added)
        tag = f"card{card_index}"
        tags = ("card", tag)

        bg_item = canvas.create_rectangle(x0, y0, x1, y1, fill=card_bg, width=0, tags=tags)

        # Colored accent bar at top - muted for archived, vibrant for active
        if is_archived:
            # Darken the accent color by blending towards dark grey
            r, g, b = int(accent_color[1:3], 16), int(accent_color[3:5], 16), int(accent_color[5:7], 16)
            bar_color = f"#{r//3:02x}{g//3:02x}{b//3:02x}"
        else:
            bar_color = accent_color
        canvas.create_rectangle(x0, y0, x1, y0 + bar_height, fill=bar_color, width=0, tags=tags)

        def badge(text, bg, fg, font, left=False, top=0):
            """Small label glued to a top corner, overlapping the accent bar."""
            w = font.measure(text) + 8
            h = font.metrics("linespace")
            bx0 = x0 if left else x1 - w
            canvas.create_rectangle(bx0, y0 + top, bx0 + w, y0 + top + h, fill=bg, width=0, tags=tags)
            canvas.create_text(bx0 + w / 2, y0 + top + h / 2, text=text, fill=fg, font=font, tags=tags)
            return h

        if is_archived:
            h = badge("archived", "#da3633", "#ffd7d5", badge_font)
            # If this archived project was a sandbox project, stack a sandbox
            # badge directly beneath the archive badge.
            if is_sandbox_flag:
                badge("sandbox", "#b45309", "#ffffff", badge_font, top=h + 1)
        elif is_sandbox_flag:
            badge("sandbox", "#b45309", "#ffffff", badge_font)

        # Subtype tag (DJ / PR / GD / FX ...) in the subtype colour, top-left,
        # so the kind of project reads at a glance. Only categories with
        # several subtypes carry one.
        if tag_style["badge"]:
            badge(tag_style["badge"].upper(), bar_color, "#ffffff", tag_font, left=True)

        # Project name - up to 3 lines of wrapping
        name_text = self._wrap_card_text(project.get("project_name", ""), name_font, card_size - 10)
        canvas.create_text(x0 + card_size / 2, y0 + bar_height + int(8 * font_scale), text=name_text,
                           fill=title_fg, font=name_font, anchor="n", justify="center", tags=tags)

        line = small_font.metrics("linespace")
        bottom = y1 - int(6 * font_scale)

        # Date - compact format, pinned to bottom
        date_str = project.get("date_created", "")
        if len(date_str) > 7:
            date_str = date_str[2:]  # Remove century: 2025-12-29 -> 25-12-29
        canvas.create_text(x0 + card_size / 2, bottom, text=date_str, fill=sub_fg,
                           font=small_font, anchor="s", tags=tags)
        bottom -= line

        # Subtitle - location for Photo, client name for others
        if project_type == "Photo":
            location = project.get("metadata", {}).get("location", "")
            subtitle = f"\U0001F4CD {location}" if location else ""
        else:
            subtitle = project.get("client_name", "")
        subtitle_display = subtitle[:client_max]
        if len(subtitle) > client_max:
            subtitle_display += "..."
        canvas.create_text(x0 + card_size / 2, bottom, text=subtitle_display, fill=sub_fg,
                           font=small_font, anchor="s", tags=tags)
        bottom -= line

        # Web variant indicator: plain small text above the subtitle so the
        # user sees WordPress vs. Static at a glance without an extra badge.
        if type_info.get("category") == "Web":
            try:
                folder = self._resolve_project_folder(project)
                is_wp = is_wordpress_project(folder)
            except Exception:
                is_wp = False
            canvas.create_text(x0 + card_size / 2, bottom, text="WordPress" if is_wp else "Static",
                               fill="#58a6ff" if is_wp else sub_fg, font=small_font, anchor="s", tags=tags)

        def on_card_click(e, p=project, idx=card_index):
            ctrl = e.state & 0x4   # Ctrl held
            shift = e.state & 0x1  # Shift held

            if ctrl:
                # Toggle this card in selection
                if idx in self.grid_selected_indices:
                    self.grid_selected_indices.discard(idx)
                    if self.grid_selected_indices:
                        self.grid_selected_index = max(self.grid_selected_indices)
                    else:
                        self.grid_selected_index = -1
                else:
                    self.grid_selected_indices.add(idx)
                    self.grid_selected_index = idx
            elif shift and self.grid_selected_index >= 0:
                # Range select from last selected to this card
                start = min(self.grid_selected_index, idx)
                end = max(self.grid_selected_index, idx)
                self.grid_selected_indices = set(range(start, end + 1))
                self.grid_selected_index = idx
            else:
                # Normal click - single select
                self.grid_selected_indices = {idx}
                self.grid_selected_index = idx

            # Update details for last clicked
            self.selected_project = p
            self._display_project_details(p)
            self._highlight_grid_cards()
            self._update_grid_count_label()
            # Set focus to canvas for keyboard navigation
            self.grid_canvas.focus_set()

        def on_card_double_click(e, p=project, idx=card_index):
            self.grid_selected_index = idx
            self.grid_selected_indices = {idx}
            self.selected_project = p
            self._open_folder()

        canvas.tag_bind(tag, "<Button-1>", on_card_click)
        canvas.tag_bind(tag, "<Double-1>", on_card_double_click)
        canvas.tag_bind(tag, "<Enter>", lambda e: canvas.configure(cursor="hand2"))
        canvas.tag_bind(tag, "<Leave>", lambda e: canvas.configure(cursor=""))

        return GridCard(bg_item, x0, y0, card_size)

    def _update_grid_count_label(self):
        """Update count label based on grid selection."""
        total = len(self.grid_projects)
        selected = len(self.grid_selected_indices)
        self._set_count(selected, total)

    def _style_grid_card(self, card, selected: bool):
        """Paint one card as selected or not (shared_selection_style)."""
        paint_canvas_card(self.grid_canvas, card.bg_item, selected)

    def _highlight_grid_cards(self, scroll: bool = True):
        """Highlight all selected cards and unhighlight others.

        Only the cards whose state changed are repainted.
        """
        current = set(self.grid_selected_indices)
        for i in self._highlighted_indices ^ current:
            if 0 <= i < len(self.grid_cards):
                self._style_grid_card(self.grid_cards[i], i in current)
        self._highlighted_indices = current

        # Scroll to make last selected card visible
        if scroll and self.grid_selected_index >= 0:
            self._scroll_to_grid_card(self.grid_selected_index)

    def _scroll_to_grid_card(self, index: int):
        """Scroll to make card at index visible."""
        if index < 0 or index >= len(self.grid_cards):
            return
        card = self.grid_cards[index]
        try:
            canvas_height = self.grid_canvas.winfo_height()
            region = self.grid_canvas.cget("scrollregion").split()
            content_height = float(region[3]) - float(region[1]) if len(region) == 4 else 0
            if content_height > canvas_height:
                scroll_top = self.grid_canvas.yview()[0] * content_height
                scroll_bottom = scroll_top + canvas_height
                if card.y < scroll_top:
                    self.grid_canvas.yview_moveto(card.y / content_height)
                elif card.y + card.size > scroll_bottom:
                    self.grid_canvas.yview_moveto((card.y + card.size - canvas_height) / content_height)
        except tk.TclError:
            pass

    def _highlight_grid_card(self, index: int):
        """Highlight the card at given index and unhighlight others (single select)."""
        self.grid_selected_indices = {index} if index >= 0 else set()
        self._highlight_grid_cards()
        self._update_grid_count_label()

    def _on_grid_left(self, event):
        """Navigate left in grid."""
        if not self.grid_projects:
            return "break"
        if self.grid_selected_index > 0:
            self.grid_selected_index -= 1
            self._select_grid_card(self.grid_selected_index)
        return "break"

    def _on_grid_right(self, event):
        """Navigate right in grid."""
        if not self.grid_projects:
            return "break"
        if self.grid_selected_index < len(self.grid_projects) - 1:
            self.grid_selected_index += 1
            self._select_grid_card(self.grid_selected_index)
        return "break"

    def _on_grid_up(self, event):
        """Navigate up in grid (previous row)."""
        if not self.grid_projects:
            return "break"
        new_index = self.grid_selected_index - self.grid_cols
        if new_index >= 0:
            self.grid_selected_index = new_index
            self._select_grid_card(self.grid_selected_index)
        return "break"

    def _on_grid_down(self, event):
        """Navigate down in grid (next row)."""
        if not self.grid_projects:
            return "break"
        new_index = self.grid_selected_index + self.grid_cols
        if new_index < len(self.grid_projects):
            self.grid_selected_index = new_index
            self._select_grid_card(self.grid_selected_index)
        return "break"

    def _select_grid_card(self, index: int):
        """Select card at index and update details."""
        if 0 <= index < len(self.grid_projects):
            self.selected_project = self.grid_projects[index]
            self._display_project_details(self.selected_project)
            self._highlight_grid_card(index)

    def _on_list_up(self, event=None):
        """Navigate up in list view (previous tree item)."""
        if not self.tree_item_to_project:
            return "break"
        items = self.project_tree.get_children()
        if not items:
            return "break"
        selection = self.project_tree.selection()
        if not selection:
            target = items[0]
        else:
            target = self.project_tree.prev(selection[0]) or selection[0]
        self.project_tree.selection_set(target)
        self.project_tree.focus(target)
        self.project_tree.see(target)
        return "break"

    def _on_list_down(self, event=None):
        """Navigate down in list view (next tree item)."""
        if not self.tree_item_to_project:
            return "break"
        items = self.project_tree.get_children()
        if not items:
            return "break"
        selection = self.project_tree.selection()
        if not selection:
            target = items[0]
        else:
            target = self.project_tree.next(selection[0]) or selection[0]
        self.project_tree.selection_set(target)
        self.project_tree.focus(target)
        self.project_tree.see(target)
        return "break"

    def _toggle_view_mode(self):
        """Flip between list and grid view (bound to T)."""
        new_view = "grid" if self.view_mode.get() == "list" else "list"
        self.view_mode.set(new_view)
        self._switch_view()

    def _on_enter_key(self, event):
        """Handle Enter key to open selected project folder."""
        if self.selected_project:
            self._open_folder()
        return "break"

    def _on_search_changed(self, *args):
        """Handle search query change."""
        self.refresh_project_list()

    def _on_filter_changed(self, event=None):
        """Handle filter status change."""
        # Save filter preference
        self.settings.set("filter_statuses", list(self._get_active_statuses()))
        # Update button styles
        self._update_filter_button_styles()
        self.refresh_project_list()

    def _get_active_statuses(self) -> set:
        """Get the set of currently enabled status filters."""
        return {k for k, v in self.filter_toggles.items() if v.get()}

    def _update_filter_button_styles(self):
        """Update filter button visual states based on current toggles.

        Active / Archive use the blue accent when on. Sandbox uses its own
        orange accent to reinforce that it's an orthogonal flag rather than
        another status option.
        """
        if not hasattr(self, 'filter_buttons'):
            return
        for value, btn in self.filter_buttons.items():
            is_on = self.filter_toggles[value].get()
            if value == "sandbox":
                if is_on:
                    btn.configure(bg="#b45309", fg="#ffffff")
                else:
                    btn.configure(bg="#1c2128", fg="white")
            else:
                if is_on:
                    btn.configure(bg="#58a6ff", fg="white")
                else:
                    btn.configure(bg="#1c2128", fg="white")

    def _update_physical_subtype_styles(self):
        """Update physical subtype button visual states."""
        if not hasattr(self, 'physical_subtype_buttons'):
            return
        current = self.filter_physical_subtype.get()
        for value, btn in self.physical_subtype_buttons.items():
            if value == current:
                btn.configure(bg="#58a6ff", fg="white")
            else:
                btn.configure(bg="#1c2128", fg="white")

    def _update_physical_subtype_visibility(self):
        """Show/hide physical subtype pills based on category and scope."""
        if not hasattr(self, 'physical_subtype_frame'):
            return
        # Physical pills are only meaningful when Physical is the single selection.
        is_physical = self.selected_categories == {"Physical"}
        # Show whenever client scope is enabled (alone or alongside personal).
        is_work_or_all = "client" in self.filter_scopes

        if is_physical and is_work_or_all:
            self.physical_subtype_frame.pack(side=tk.LEFT, padx=(15, 0), after=self._projects_label)
        else:
            self.physical_subtype_frame.pack_forget()
            # Reset filter when hidden so it doesn't silently filter
            if self.filter_physical_subtype.get() != "all":
                self.filter_physical_subtype.set("all")
                self._update_physical_subtype_styles()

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

    def _on_session_change(self, change):
        """Listener for the shared SessionState. Only scopes flow in via
        session today; categories are pushed from the hub through
        `set_categories`."""
        from ui_session_state import CHANGE_SCOPES
        if change == CHANGE_SCOPES:
            self.filter_scopes = set(self.session.scopes)
            self._on_scope_changed(persist=False)

    def _on_scope_changed(self, event=None, persist=True):
        """Handle scope filter change."""
        # Persist scope preference as a list, only when we own persistence
        # (no session). When a session drives us, persistence lives there.
        if persist and self.session is None:
            self.settings.set("filter_scopes", sorted(self.filter_scopes))
        # Update button styles (if buttons exist in this UI)
        self._update_scope_button_styles()
        self._update_physical_subtype_visibility()
        self.refresh_project_list()

    def _update_scope_button_styles(self):
        """Update scope button visual states based on current selection."""
        if not hasattr(self, 'scope_buttons') or not self.scope_buttons:
            return
        for value, btn in self.scope_buttons.items():
            if value in self.filter_scopes:
                # Selected state - highlighted
                btn.configure(bg="#58a6ff", fg="white")
            else:
                # Unselected state
                btn.configure(bg="#1c2128", fg="white")

    def _get_column_header(self, col: str) -> str:
        """Get column header text with sort indicator if applicable."""
        name = self.column_names.get(col, col)
        if col == self.sort_column:
            indicator = " ▼" if self.sort_reverse else " ▲"
            return name + indicator
        return name

    def _update_column_headers(self):
        """Update all column headers to reflect current sort state."""
        for col in ["date", "client", "project"]:
            self.project_tree.heading(col, text=self._get_column_header(col))

    def _on_column_click(self, col: str):
        """Handle column header click for sorting."""
        if col == self.sort_column:
            # Toggle sort direction
            self.sort_reverse = not self.sort_reverse
        else:
            # New column, default to descending for date, ascending for others
            self.sort_column = col
            self.sort_reverse = (col == "date")

        # Save settings
        self.settings.set("sort_column", self.sort_column)
        self.settings.set("sort_reverse", self.sort_reverse)

        # Update headers and refresh
        self._update_column_headers()
        self.refresh_project_list()

    def _get_column_at_x(self, x: int) -> str:
        """Get the column ID at the given x coordinate."""
        # Get column widths in display order
        total = 0
        for col in self.column_order:
            width = self.project_tree.column(col, "width")
            if x < total + width:
                return col
            total += width
        return None

    def _on_tree_click(self, event):
        """Handle click on treeview - detect header clicks for dragging."""
        region = self.project_tree.identify_region(event.x, event.y)
        if region == "heading":
            col = self._get_column_at_x(event.x)
            if col:
                self._drag_column = col
                self._drag_start_x = event.x

    def _on_tree_drag(self, event):
        """Handle dragging on treeview header."""
        if self._drag_column and self._drag_start_x is not None:
            # Check if we've moved enough to consider it a drag
            if abs(event.x - self._drag_start_x) > 20:
                # Change cursor to indicate dragging
                self.project_tree.configure(cursor="fleur")

    def _on_tree_release(self, event):
        """Handle mouse release - complete column reorder if dragging."""
        if self._drag_column and self._drag_start_x is not None:
            drag_distance = event.x - self._drag_start_x

            # Only reorder if we dragged far enough
            if abs(drag_distance) > 20:
                target_col = self._get_column_at_x(event.x)
                if target_col and target_col != self._drag_column:
                    # Reorder columns
                    new_order = self.column_order.copy()
                    old_idx = new_order.index(self._drag_column)
                    new_idx = new_order.index(target_col)

                    # Move the column
                    new_order.pop(old_idx)
                    new_order.insert(new_idx, self._drag_column)

                    self.column_order = new_order
                    self.project_tree["displaycolumns"] = self.column_order

                    # Save settings
                    self.settings.set("column_order", self.column_order)

        # Reset drag state
        self._drag_column = None
        self._drag_start_x = None
        self.project_tree.configure(cursor="")

    def _on_project_selected(self, event):
        """Handle project selection."""
        selection = self.project_tree.selection()

        # Update selection count in count label
        total = len(self.tree_item_to_project)
        selected = len(selection)
        self._set_count(selected, total)

        if not selection:
            self.selected_project = None
            self._clear_details()
            return

        # Get project from our mapping (show details for last selected)
        item = selection[-1]
        project = self.tree_item_to_project.get(item)

        if not project:
            return

        if project is self.selected_project and project is self._details_shown_for:
            return  # already shown (the list was rebuilt around it)
        self.selected_project = project
        self._display_project_details(project)

    # ---- the project you were on -------------------------------------------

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
        if any(self._remembered_projects.get(k) != pid for k in keys):
            for k in keys:
                self._remembered_projects[k] = pid
            if self._remember_job is not None:
                try:
                    self.root.after_cancel(self._remember_job)
                except tk.TclError:
                    pass
            self._remember_job = self.root.after(800, self._save_remembered)
        if self.session is not None and hasattr(self.session, "set_project"):
            self.session.set_project(self._session_project(project))

    def _save_remembered(self):
        self._remember_job = None
        self.settings.set("remembered_projects", dict(self._remembered_projects))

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
        }

    def _restore_selection(self) -> Optional[str]:
        """After the list is rebuilt: select the project you were on when it
        is still listed, else the one last selected in these categories.
        The tree's selection event then shows it. Returns its id."""
        by_id = {p.get("id"): item for item, p in self.tree_item_to_project.items()}
        candidates = ((self.selected_project or {}).get("id"),
                      self._remembered_projects.get(self._memory_key()))
        for pid in candidates:
            item = by_id.get(pid) if pid else None
            if item is not None:
                self.project_tree.selection_set(item)
                self.project_tree.focus(item)
                self.project_tree.see(item)
                return pid
        return None

    def select_project_by_id(self, project_id: str) -> bool:
        """Select a listed project (list and grid). False when not listed."""
        item = next((i for i, p in self.tree_item_to_project.items()
                     if p.get("id") == project_id), None)
        if item is None:
            return False
        self.project_tree.selection_set(item)
        self.project_tree.see(item)
        if self.view_mode.get() == "grid":
            idx = next((i for i, p in enumerate(self.grid_projects)
                        if p.get("id") == project_id), None)
            if idx is not None:
                self.grid_selected_index = idx
                self.grid_selected_indices = {idx}
                self._select_grid_card(idx)
        return True

    def _clear_details(self):
        """Clear detail panel (nothing selected): just a one-line prompt."""
        self._details_shown_for = None
        self.details_sections.pack_forget()
        self.details_empty_label.pack(fill=tk.X, padx=SIDE_PANEL_PAD, pady=(10, SIDE_PANEL_PAD))

        for label in self.detail_labels.values():
            label.config(text="")

        # Clear path labels and tracking variables
        self.active_path_label.config(text="-")
        self.raw_path_label.config(text="-")
        self.website_label.config(text="-")
        self._current_active_path = None
        self._current_raw_path = None

        self.open_btn.config(state=tk.DISABLED)
        self.rename_btn.config(state=tk.DISABLED)
        self._set_deck_btn_state(tk.DISABLED)
        self.archive_btn.config(state=tk.DISABLED)
        self.unarchive_btn.config(state=tk.DISABLED)
        self.promote_btn.config(state=tk.DISABLED)
        self.log_note_btn.config(state=tk.DISABLED)
        self.project_details_btn.config(state=tk.DISABLED)
        self.order_details_btn.config(state=tk.DISABLED)
        self.invoice_btn.config(state=tk.DISABLED)
        self.print_details_btn.config(state=tk.DISABLED)
        self.record_btn.config(state=tk.DISABLED)

        # Hide the progress and the next step; Open Folder is primary again.
        self._show_workflow(None)
        # Hide and clear the project-context Actions section.
        self._populate_actions_section(None)
        self._notify_details_changed()

    def _display_project_details(self, project: Dict):
        """Display project details in the side panel."""
        self._details_shown_for = project
        self._remember_project(project)
        self.details_empty_label.pack_forget()
        self.details_sections.pack(fill=tk.X)

        # Update detail labels
        for key, label in self.detail_labels.items():
            if key == "location":
                location = project.get("metadata", {}).get("location", "")
                if location:
                    value = f"📍 {location}"
                else:
                    value = "-"
            elif key == "order_number":
                order_num = project.get("metadata", {}).get("woo_order_number", "")
                value = f"#{order_num}" if order_num else "-"
            elif key == "project_type":
                raw_type = project.get(key, "")
                type_info = project_type_info(raw_type)
                value = type_info["name"]
                if type_info.get("category") == "Physical":
                    value = f"Physical - {physical_kind(project)}"
                # For Web projects, annotate the type with the WP/static variant
                # so the user can see at a glance which action set will apply.
                if type_info.get("category") == "Web":
                    folder = self._resolve_project_folder(project)
                    variant = "WordPress" if is_wordpress_project(folder) else "Static"
                    value = f"{value} — {variant}"
            else:
                value = project.get(key, "")

            label.config(text=str(value))

            # Facts with nothing to say for this project don't get a row.
            if key in self._detail_meta_rows:
                has_value = str(value).strip() not in ("", "-")
                for widget in self._detail_meta_rows[key]:
                    if has_value:
                        widget.grid()
                    else:
                        widget.grid_remove()

        # Get status and stored path
        status = project.get("status", "active")
        stored_path = project.get("path", "")

        # Store paths for clipboard copy
        self._current_raw_path = stored_path
        self._current_active_path = None

        # Handle paths based on project status
        if status == "active":
            # Show Active Path row (above RAW)
            self.active_path_frame.pack(before=self.raw_path_frame, **self._DETAILS_ROW_PACK)

            # Get the active path (work drive version)
            try:
                settings = get_rack_settings()
                active_path = settings.convert_to_work_drive_path(stored_path)
                self._current_active_path = active_path
                self.active_path_label.config(text=active_path)
            except Exception:
                self.active_path_label.config(text=stored_path)
                self._current_active_path = stored_path

            # RAW path is the stored D:\ path or derive it from active path
            # If stored path is already the work drive path, convert back to D:\ path
            work_drive = settings.get_work_drive().upper()
            active_base = settings.get_active_base()
            if stored_path.upper().startswith(work_drive):
                raw_path = active_base + stored_path[len(work_drive):]
            else:
                raw_path = stored_path
            self._current_raw_path = raw_path
            self.raw_path_label.config(text=raw_path)
        else:
            # Archived: there is no active path, so drop the row
            self.active_path_frame.pack_forget()
            self.active_path_label.config(text="-")
            self._current_active_path = None
            self.raw_path_label.config(text=stored_path)
            self._current_raw_path = stored_path

        if project_type_info(project.get("project_type", "")).get("category") == "Web":
            website_url = get_website_url(project)
            self.website_label.config(text=website_url if website_url else "Click to set")
            self.website_frame.pack(after=self.raw_path_frame, **self._DETAILS_ROW_PACK)
        else:
            self.website_frame.pack_forget()

        # Enable buttons
        self.open_btn.config(state=tk.NORMAL)
        self.rename_btn.config(state=tk.NORMAL)
        self._set_deck_btn_state(tk.NORMAL)

        # Project Details works for any project, any category, at any
        # moment: without a details file yet the button reads "Add Project
        # Details" and creates one (_open_project_details). Order Details /
        # Invoice only apply once a project is linked to a WooCommerce
        # order (metadata.woo_order_number/woo_order_id).
        has_details = project_details_exists(project)
        self.project_details_btn.config(state=tk.NORMAL)
        self.project_details_btn.configure(
            text="Project Details" if has_details else "Add Project Details")
        has_order_link = bool(project.get("metadata", {}).get("woo_order_number"))
        # Without an order, client work gets a draft invoice tied to the
        # project (contact roles); personal projects are never invoiced.
        can_invoice = has_order_link or self._can_invoice_project(project)
        self.order_details_btn.config(state=tk.NORMAL if has_order_link else tk.DISABLED)
        self.invoice_btn.config(state=tk.NORMAL if can_invoice else tk.DISABLED)
        self.print_details_btn.config(state=tk.NORMAL)
        self.record_btn.config(state=tk.NORMAL)
        self._stack_buttons([
            (self.project_details_row, True),
            (self.order_details_btn, has_order_link),
            (self.invoice_btn, can_invoice),
        ])

        # Enable archive/unarchive/promote based on status. Promote is offered
        # for active projects whose sandbox flag is set, to clear the flag.
        is_sandbox_flag = bool(self.selected_project.get("metadata", {}).get("is_sandbox", False))
        if status == "active":
            self.archive_btn.config(state=tk.NORMAL)
            self.unarchive_btn.config(state=tk.DISABLED)
            self.promote_btn.config(state=tk.NORMAL if is_sandbox_flag else tk.DISABLED)
        elif status == "archived":
            self.archive_btn.config(state=tk.DISABLED)
            self.unarchive_btn.config(state=tk.NORMAL)
            self.promote_btn.config(state=tk.DISABLED)

        # Only the status changes that apply to this project are listed.
        self._stack_buttons([
            (self.rename_btn, True),
            (self.archive_btn, status == "active"),
            (self.unarchive_btn, status == "archived"),
            (self.promote_btn, status == "active" and is_sandbox_flag),
            (self.log_note_btn, True),
        ])

        # Where the project is in its workflow (its next step becomes the
        # primary button), then the project-context Actions section, which
        # turns secondary while there is a next step.
        self._show_workflow(project, self._assess_workflow(project))
        self._populate_actions_section(project)

        # The note-log button is enabled whenever a project is selected; the
        # target category file is derived from the project's archive_category.
        self.log_note_btn.config(state=tk.NORMAL)
        self._notify_details_changed()

    def _resolve_project_folder(self, project: Dict) -> str:
        """Return the on-disk folder for a project, preferring the work-drive
        path for active projects and falling back to the stored path."""
        stored_path = project.get("path", "")
        status = project.get("status", "active")
        if status != "active":
            return stored_path
        try:
            settings = get_rack_settings()
            folder = settings.convert_to_work_drive_path(stored_path)
            if not Path(folder).exists():
                folder = stored_path
            return folder
        except Exception:
            return stored_path

    def _project_actions(self, project: Dict):
        """Return [(category_key, script_key, subcat_key, script_data)] for
        every project-context script applicable to the given project."""
        if not project:
            return []
        project_type = project.get("project_type", "")
        archive_cat = archive_category_for(project_type)
        if not archive_cat:
            return []
        cat_key = archive_cat.upper()
        cat_data = PIPELINE_CATEGORIES.get(cat_key, {})

        # Resolve once; predicate lookups below are memoized per-call so any
        # given applies_when key only fires its filesystem probe once even when
        # several actions share it.
        folder = self._resolve_project_folder(project)
        predicate_cache: Dict[str, bool] = {}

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

        def _matches(script_data):
            if script_data.get("context") != "project":
                return False
            allowed = script_data.get("project_types") or []
            if allowed and project_type not in allowed:
                return False
            predicate = script_data.get("applies_when")
            if predicate and not _check_applies_when(predicate):
                return False
            return True

        actions = []
        for script_key, script_data in cat_data.get("scripts", {}).items():
            if _matches(script_data):
                actions.append((cat_key, script_key, None, script_data))
        for subcat_key, subcat_data in cat_data.get("subcategories", {}).items():
            for script_key, script_data in subcat_data.get("scripts", {}).items():
                if _matches(script_data):
                    actions.append((cat_key, script_key, subcat_key, script_data))
        return actions

    def _populate_actions_section(self, project: Optional[Dict]):
        """Rebuild the Actions section for the selected project, or hide it."""
        for btn in self._action_buttons:
            btn.destroy()
        self._action_buttons = []

        actions = self._project_actions(project) if project else []
        # Visit Website isn't a category script — it's a fixed action shown
        # for every Web project (the URL lives in the project's own
        # Project_Details.txt, via the Website field above), so it's
        # appended here rather than going through _project_actions. Shown
        # even before a URL is set: pressing it then prompts for one.
        project_category = archive_category_for(project.get("project_type", "")) if project else None
        show_website_btn = project_category == "Web"
        if not actions and not show_website_btn:
            self.actions_frame.pack_forget()
            return

        self.actions_frame.pack(before=self.manage_frame, **self._details_section_pack)

        # While the project has a next step, that is the one primary button:
        # the actions are all still here, but secondary.
        secondary = self._has_next_step()

        for category_key, script_key, subcat_key, script_data in actions:
            color = category_color(category_key.capitalize()) or "#238636"
            btn = self._details_button(
                self.actions_container, script_data.get("icon", ""),
                script_data.get("name", script_key),
                lambda sd=script_data: self._run_project_action(sd),
                **self._action_colors(color, secondary),
            )
            btn.pack(side=tk.TOP, fill=tk.X, pady=2)
            self._action_buttons.append(btn)

        if show_website_btn:
            website_btn = self._details_button(
                self.actions_container, "🌐", "Visit Website", self._open_website,
                **self._action_colors("#ea580c", secondary),
            )
            website_btn.pack(side=tk.TOP, fill=tk.X, pady=2)
            self._action_buttons.append(website_btn)

    def _action_colors(self, color: str, secondary: bool) -> Dict[str, str]:
        if secondary:
            return {"bg": self._SECONDARY_BG, "hover_bg": self._SECONDARY_HOVER}
        return {"bg": color}

    # --- Workflow: where the project is, and its next step ---------------

    def _assess_workflow(self, project: Optional[Dict]):
        """project_workflow.assess for the project's folder on disk, or None
        (no project, a type without a workflow, or the probe failed)."""
        if not project:
            return None
        try:
            return project_workflow.assess(project, self._resolve_project_folder(project))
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

    def _show_workflow(self, project: Optional[Dict], state=None):
        """Show `state` (a project_workflow.WorkflowState, None for none):
        the Progress checklist, the next step as the primary button with
        Open Folder secondary - or, without a next step, Open Folder
        primary again."""
        self._workflow = state
        for child in self.progress_rows.winfo_children():
            child.destroy()

        if state is None or not state.steps:
            self.progress_frame.pack_forget()
        else:
            self.progress_frame.pack(before=self._primary_frame, **self._details_section_pack)
            total = state.required_count
            self.progress_count_label.configure(
                text="Required steps done" if state.complete else f"{state.done_count} of {total}")
            for step in state.steps:
                self._add_progress_row(project, step)

        step = state.next_step if state else None
        if step is not None:
            self.next_step_btn.configure(icon=step.icon, text=step.name)
            if step.allow_tick and step.action != "confirm":
                self.tick_btn.pack(side=tk.RIGHT, fill=tk.Y, padx=(4, 0), before=self.next_step_btn)
            else:
                self.tick_btn.pack_forget()
            self.next_step_row.pack(side=tk.TOP, fill=tk.X, pady=(0, 4), before=self.open_btn)
            self.open_btn.configure(bg=self._SECONDARY_BG, hover_bg=self._SECONDARY_HOVER,
                                    font=("Arial", 10))
        else:
            self.next_step_row.pack_forget()
            self.open_btn.configure(bg=self._PRIMARY_BG, hover_bg=self._PRIMARY_HOVER,
                                    font=("Arial", 10, "bold"))

    def _add_progress_row(self, project: Dict, step):
        """One checklist row: glyph, step name, and on the right what the
        folder showed. A step the folder doesn't show as done can be ticked
        (and a ticked one unticked) by clicking its row."""
        bg = SIDE_PANEL_BG
        glyph, glyph_fg, name_fg = self._STEP_LOOK[step.state]
        full_note = step.reason or step.note
        if step.optional and step.state in (project_workflow.NEXT, project_workflow.TODO):
            full_note = f"Optional · {full_note}" if full_note else "Optional"
        note = full_note
        if len(note) > self._STEP_NOTE_MAX:
            note = note[:self._STEP_NOTE_MAX - 1] + "…"

        row = tk.Frame(self.progress_rows, bg=bg)
        row.pack(fill=tk.X, pady=1)
        parts = [row]
        glyph_lbl = tk.Label(row, text=glyph, bg=bg, fg=glyph_fg, font=("Segoe UI Symbol", 9),
                             width=2, anchor="w", padx=0)
        glyph_lbl.pack(side=tk.LEFT)
        weight = "bold" if step.state == project_workflow.NEXT else "normal"
        name_lbl = tk.Label(row, text=step.name, bg=bg, fg=name_fg, font=("Arial", 9, weight),
                            anchor="w", padx=0)
        name_lbl.pack(side=tk.LEFT)
        parts += [glyph_lbl, name_lbl]
        if note:
            note_lbl = tk.Label(row, text=note, bg=bg, fg="#6e7681", font=("Arial", 8),
                                anchor="e", padx=0)
            note_lbl.pack(side=tk.RIGHT, padx=(6, 0))
            parts.append(note_lbl)

        if full_note:
            self._hint_on_hover(row, lambda: full_note)
        if not step.allow_tick or (not step.ticked and step.state not in (
                project_workflow.NEXT, project_workflow.TODO)):
            return
        tick = not step.ticked
        hint = (f"Click: mark \u201c{step.name}\u201d as done" if tick
                else f"Click: untick \u201c{step.name}\u201d")

        def on_click(_e=None, key=step.key, value=tick):
            self._set_step_ticked(key, value)

        def on_enter(_e=None):
            for w in parts:
                w.configure(bg=self._SECONDARY_BG)
            if self.hint_callback:
                self.hint_callback(hint)

        def on_leave(_e=None):
            x, y = row.winfo_pointerxy()
            if row.winfo_containing(x, y) in parts:
                return
            for w in parts:
                w.configure(bg=bg)
            if self.hint_callback:
                self.hint_callback("")

        for w in parts:
            w.configure(cursor="hand2")
            w.bind("<Button-1>", on_click)
            w.bind("<Enter>", on_enter, add="+")
            w.bind("<Leave>", on_leave, add="+")

    def refresh_progress(self):
        """Read the selected project's folder again and update its progress
        when it changed (the hub calls this when the window comes back to
        the front: an export made in Darktable meanwhile shows up)."""
        project = getattr(self, "selected_project", None)
        if not project or not self.details_sections.winfo_manager():
            return
        state = self._assess_workflow(project)
        if self._workflow_signature(state) == self._workflow_signature(self._workflow):
            return
        had_next = self._has_next_step()
        self._show_workflow(project, state)
        if had_next != self._has_next_step():
            self._populate_actions_section(project)  # primary <-> secondary
        self._notify_details_changed()

    def _set_step_ticked(self, key: str, ticked: bool):
        """Tick (or untick) a workflow step by hand for the selected project;
        saved in its metadata, so it sticks."""
        project = self.selected_project
        if not project:
            return
        state = self._assess_workflow(project)
        step = next((s for s in state.steps if s.key == key), None) if state else None
        if not step or not step.allow_tick or (ticked and step.state not in (
                project_workflow.NEXT, project_workflow.TODO)) or (not ticked and not step.ticked):
            self.refresh_progress()
            return
        keys = project_workflow.with_tick(project, key, ticked)
        try:
            self.db.update_project_metadata(project["id"], {project_workflow.TICKED_KEY: keys})
        except Exception as e:
            logger.error(f"Could not save the step tick: {e}")
            messagebox.showerror("Progress", f"Could not save:\n{e}")
            return
        project.setdefault("metadata", {})[project_workflow.TICKED_KEY] = keys
        if self.hint_callback:
            self.hint_callback("")
        self._show_workflow(project, self._assess_workflow(project))
        self._populate_actions_section(project)
        self._notify_details_changed()

    def _tick_next_step(self):
        step = self._workflow.next_step if self._workflow else None
        if step is not None:
            self._set_step_ticked(step.key, True)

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

    def _next_step_hint(self) -> str:
        step = self._workflow.next_step if self._workflow else None
        project = self.selected_project
        if step is None or not project:
            return ""
        if step.action == "confirm":
            return f"Click: confirm {step.name.lower()}"
        if step.action == "invoice":
            if project.get("metadata", {}).get("woo_order_number"):
                return "Click: fetch and open the WooCommerce invoice"
            if self._can_invoice_project(project):
                return "Click: make this project's invoice  ·  ✓ when it's sent"
            return "Click: open the Invoice Manager  ·  ✓ when it's sent"
        if step.action == "open_folder":
            return f"Click: open {step.folder or 'the project folder'}"
        script = self._find_project_script(project, step.action)
        return f"Click: {script.get('name')}" if script else ""

    def _hint_on_hover(self, widget, text_fn):
        """Show text_fn() in the hint line while the pointer (or the keyboard
        cursor) is on widget."""
        def on_enter(_e=None):
            if self.hint_callback:
                self.hint_callback(text_fn())

        def on_leave(_e=None):
            if self.hint_callback:
                self.hint_callback("")

        for w in [widget, *widget.winfo_children()]:
            w.bind("<Enter>", on_enter, add="+")
            w.bind("<Leave>", on_leave, add="+")

    def _run_next_step(self):
        step = self._workflow.next_step if self._workflow else None
        if step is not None and self.selected_project:
            self.refresh_progress()
            current = self._workflow.next_step if self._workflow else None
            if current is not None and current.key == step.key:
                self._run_workflow_step(self.selected_project, current)

    def _run_workflow_step(self, project: Dict, step):
        """Do what a workflow step's action says (see project_workflow)."""
        action = step.action
        if action == "confirm":
            self._set_step_ticked(step.key, True)
        elif action == "invoice":
            if project.get("metadata", {}).get("woo_order_number"):
                self._open_invoice()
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

    def open_deck_for_selected(self):
        """Open (or focus) the quick-actions deck for the selected project."""
        project = self.selected_project
        if not project:
            return
        key = project.get("id")
        existing = self._project_decks.get(key)
        if existing is not None and existing.winfo_exists():
            existing.focus_deck()
            return
        deck = ProjectDeckWindow(
            self.root, dict(project), tracker_app=self,
            offset_index=len(self._project_decks),
            on_close=lambda k=key: self._project_decks.pop(k, None),
        )
        self._project_decks[key] = deck

    def _run_project_action(self, script_data: Dict):
        """Run a project-context script for the selected project."""
        if not self.selected_project:
            return
        self._run_project_action_for(self.selected_project, script_data)

    def _run_project_action_for(self, project: Dict, script_data: Dict):
        """Run a project-context script, passing the given project's folder
        as the first positional argument."""
        script_path = script_data.get("path")
        if not script_path:
            logger.warning(f"Project action has no path: {script_data.get('name')}")
            return

        import subprocess
        folder = self._resolve_project_folder(project)
        extra = script_data.get("script_args") or []
        args = [sys.executable, script_path, folder, *extra]
        try:
            subprocess.Popen(args)
            logger.info(f"Launched {script_data.get('name')} for {folder}")
            self._update_status(f"Launched: {script_data.get('name')}")
        except Exception as e:
            logger.error(f"Failed to launch {script_data.get('name')}: {e}")
            messagebox.showerror("Action failed", f"Could not start tool:\n{e}")

    def _copy_path_to_clipboard(self, path_type: str):
        """Copy the specified path to clipboard."""
        if path_type == "active" and self._current_active_path:
            path = self._current_active_path
        elif path_type == "raw" and self._current_raw_path:
            path = self._current_raw_path
        else:
            return

        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(path)
            self._update_status(f"Copied: {path}")
            logger.debug(f"Copied path to clipboard: {path}")
        except Exception as e:
            logger.error(f"Failed to copy to clipboard: {e}")

    def _get_path_for_type(self, path_type: str) -> Optional[str]:
        """Get the path string for a given path type."""
        if path_type == "active" and self._current_active_path:
            return self._current_active_path
        elif path_type == "raw" and self._current_raw_path:
            return self._current_raw_path
        return None

    def _open_path_in_explorer(self, path_type: str):
        """Open the specified path in the system file explorer."""
        path_str = self._get_path_for_type(path_type)
        if not path_str:
            return

        path = Path(path_str)

        # On WSL, convert to Windows path for Windows file managers
        try:
            custom_file_manager = self.settings.get("file_manager", "")

            if custom_file_manager:
                import subprocess
                open_path = str(path)

                if sys.platform != "win32" and custom_file_manager.lower().endswith(".exe"):
                    if open_path.startswith("/mnt/"):
                        parts = open_path.split("/")
                        if len(parts) >= 3:
                            drive_letter = parts[2].upper()
                            rest = "/".join(parts[3:])
                            open_path = f"{drive_letter}:\\{rest}".replace("/", "\\")

                subprocess.Popen([custom_file_manager, open_path])
            elif sys.platform == "win32":
                os.startfile(path)
            elif sys.platform == "darwin":
                os.system(f'open "{path}"')
            else:
                os.system(f'xdg-open "{path}"')

            self._update_status(f"Opened: {path}")
            logger.info(f"Opened path from label: {path}")

        except Exception as e:
            logger.error(f"Failed to open path: {e}")
            messagebox.showerror("Error", f"Failed to open folder:\n{str(e)}")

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
            messagebox.showerror(
                "Folder Not Found",
                f"Project folder does not exist:\n{path}"
            )
            return

        self._open_in_file_manager(path)

    def _open_in_file_manager(self, path: Path):
        """Open a folder in the file manager (the custom one when set)."""
        try:
            # Check for custom file manager setting
            custom_file_manager = self.settings.get("file_manager", "")

            if custom_file_manager:
                # Use custom file manager
                import subprocess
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
            elif sys.platform == "darwin":
                os.system(f'open "{path}"')
            else:
                os.system(f'xdg-open "{path}"')

            logger.info(f"Opened folder: {path}")

        except Exception as e:
            logger.error(f"Failed to open folder: {e}")
            messagebox.showerror("Error", f"Failed to open folder:\n{str(e)}")


    def _rename_project(self):
        """Rename the selected project's display name and, on disk, its folder."""
        if not self.selected_project:
            return

        project = self.selected_project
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

    def _open_document(self, path: Path):
        """Open a single file with the OS-default application."""
        try:
            if sys.platform == "win32":
                os.startfile(str(path))
            elif sys.platform == "darwin":
                os.system(f'open "{path}"')
            else:
                os.system(f'xdg-open "{path}"')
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

    def _print_project_details(self):
        """Preview the selected project as a receipt (facts as shown in the
        side panel, Project_Details.txt, tracker notes) and print it."""
        project = self.selected_project
        if not project:
            return
        details_text = ""
        try:
            path = resolve_or_migrate_project_details(project)
            if path:
                details_text = Path(path).read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            logger.warning(f"Could not read project details for printing: {e}")

        def label(key):
            widget = self.detail_labels.get(key)
            text = widget.cget("text") if widget else ""
            return "" if text.strip() == "-" else text.lstrip("📍 ")

        status = project.get("status", "active")
        facts = [
            ("Type", label("project_type")),
            ("Date", project.get("date_created", "")),
            ("Status", status.capitalize() if status else ""),
            ("Order", label("order_number")),
            ("Location", label("location")),
            ("Website", get_website_url(project)),
            ("Path", self._current_active_path or self._current_raw_path or project.get("path", "")),
        ]
        ReceiptPrintDialog(
            self.tracker_outer,
            lambda columns: receipt_printer.project_receipt(project, details_text, columns, facts),
            title=f"Print - {project.get('project_name', 'Project')}",
        )

    def _fetch_and_open_document(self, fetch_fn, title: str, not_found_message: str):
        """Run fetch_fn(project) — may hit the network — in a background
        thread, then open the resulting path on the main thread. Shared by
        Order Details and Invoice, which both fetch from WooCommerce."""
        project = self.selected_project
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

        open_project_invoice(self.root, project_id, state=state,
                             on_done=lambda _pdf: finished("Invoice generated and linked to the project"),
                             on_close=lambda: finished(""),
                             on_client_changed=client_changed)
        return True

    # ---- project record ---------------------------------------------------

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

    def focus_project(self, project_id: str) -> bool:
        """Make a project the selected one again, e.g. coming back from
        Business: listed even when the status filter would hide it, and
        remembered for its category. Selected now when its category is
        showing, otherwise the next time it is (on_show_project switches)."""
        project = self.db.get_project_by_id(project_id)
        if project is None:
            return False
        self._keep_visible_id = project_id
        self.selected_project = project
        own = archive_category_for(project.get("project_type", ""))
        if own:
            self._remembered_projects[own] = project_id
        self._remembered_projects[self._memory_key()] = project_id
        if not self.selected_categories or own in self.selected_categories:
            self.refresh_project_list()
            self.select_project_by_id(project_id)
        return True

    def _open_invoice(self):
        """Open the selected project's linked WooCommerce invoice,
        downloading and caching it in the background if not already local."""
        self._update_status("Fetching invoice...")
        self._fetch_and_open_document(
            resolve_or_fetch_invoice, "Invoice",
            "No invoice available for this project yet (not generated "
            "on WooCommerce, or credentials aren't configured)."
        )

    def _archive_project(self):
        """Archive the selected project."""
        if not self.selected_project:
            return

        # Confirm
        response = messagebox.askyesno(
            "Confirm Archive",
            f"Archive this project?\n\n"
            f"Client: {self.selected_project.get('client_name')}\n"
            f"Project: {self.selected_project.get('project_name')}\n\n"
            f"The folder will be moved to {get_rack_settings().get_archive_base()}"
        )

        if not response:
            return

        # Archive
        self._update_status("Archiving project...")
        project = self.selected_project
        success = ArchiveManager.archive_project(project, self.db)

        if success:
            self._update_status("Project archived - it stays here until you select another one")
            self._stay_on(project)
        else:
            self._update_status("Archive failed")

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

    def _unarchive_project(self):
        """Un-archive the selected project."""
        if not self.selected_project:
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

        try:
            source_path = Path(project["path"])

            # Try work drive path if source doesn't exist directly
            if not source_path.exists():
                try:
                    settings = get_rack_settings()
                    converted = settings.convert_to_work_drive_path(str(source_path))
                    alt_path = Path(converted)
                    if not alt_path.exists():
                        # Try platform path conversion
                        alt_path = _get_platform_path(str(source_path))
                    if alt_path.exists():
                        source_path = alt_path
                except Exception:
                    source_path = _get_platform_path(str(source_path))

            if not source_path.exists():
                messagebox.showerror(
                    "Folder Not Found",
                    f"Sandbox folder does not exist:\n{source_path}"
                )
                return

            project_identity.check_source(self.db, source_path, project["id"])
            active_dir.mkdir(parents=True, exist_ok=True)
            active_path = active_dir / source_path.name

            if active_path.exists():
                if self.db.uses_identities:
                    messagebox.showerror("Promotion conflict", f"Rename one folder before promoting to {active_path}")
                    return
                overwrite = messagebox.askyesno(
                    "Path Conflict",
                    f"Active location already exists:\n{active_path}\n\n"
                    "Do you want to overwrite it?"
                )
                if not overwrite:
                    return
                shutil.rmtree(active_path)

            self._update_status("Promoting to active...")
            logger.info(f"Promoting: {source_path} -> {active_path}")
            shutil.move(str(source_path), str(active_path))

            # Update database: clear sandbox flag, update path. Status is
            # already "active" — sandbox is a flag, not a separate status.
            self.db.sync_location(project["id"], str(active_path), str(active_dir),
                                  "active", False)
            self.db.save()

            messagebox.showinfo(
                "Success",
                f"Project promoted to active:\n{active_path}"
            )

            logger.info(f"Successfully promoted project: {project['id']}")
            self._update_status("Project promoted to active")
            self.refresh_project_list()
            self._clear_details()

        except Exception as e:
            logger.error(f"Failed to promote project: {e}")
            messagebox.showerror(
                "Promote Failed",
                f"Failed to promote project:\n{str(e)}"
            )
            self._update_status("Promote failed")

    def _save_notes(self):
        """Save project notes."""
        if not self.selected_project:
            return

        notes = self.notes_text.get(1.0, tk.END).strip()

        try:
            self.db.update_project_notes(self.selected_project["id"], notes)
            self._update_status("Notes saved")
            logger.info(f"Saved notes for project: {self.selected_project['id']}")

            # Update selected project
            self.selected_project["notes"] = notes

        except Exception as e:
            logger.error(f"Failed to save notes: {e}")
            messagebox.showerror("Error", f"Failed to save notes:\n{str(e)}")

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
        snapshot = [
            {"id": p.get("id"), "path": p.get("path", ""), "base_directory": p.get("base_directory", ""),
             "personal": ProjectImporter._row_is_personal(p)}
            for p in self.db.get_all_projects(status="all")
        ]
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

    def _import_projects(self):
        """Import existing projects from filesystem (with dialogs)."""
        self.refresh_and_import(silent=False)


def main():
    """Main entry point."""
    # Initialize logging first! Use MODULE_NAME to match get_logger() call
    setup_logging(MODULE_NAME)
    logger.info("Starting Project Tracker")

    root = tk.Tk()
    app = ProjectTrackerApp(root)
    root.bind('<Control-d>', lambda e: app.open_deck_for_selected())
    root.bind('<Control-D>', lambda e: app.open_deck_for_selected())
    root.bind('<Control-i>', lambda e: app.open_project_record())
    root.bind('<Control-I>', lambda e: app.open_project_record())

    try:
        root.mainloop()
    except KeyboardInterrupt:
        logger.info("Project Tracker closed by user")
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        raise


if __name__ == "__main__":
    main()
