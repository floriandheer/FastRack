#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project Tracker

Standalone GUI for managing active projects, clients, and archives.
Provides overview of all projects, search/filter, archive/unarchive, and import functionality.

Can be run standalone or embedded as a tab in FastRack.
"""

import tkinter as tk
from tkinter import messagebox, simpledialog
import os
import sys
import threading
from pathlib import Path
import json
from datetime import datetime
from typing import List, Dict, Optional

# Add modules to path (modules folder is a subdirectory)
SCRIPT_DIR = Path(__file__).parent
MODULES_DIR = SCRIPT_DIR / "modules"
sys.path.insert(0, str(MODULES_DIR))

from shared_logging import get_logger, setup_logging
from shared_project_db import ProjectDatabase
from shared_wordpress import is_wordpress_project
from rack_settings import get_rack_settings
from shared_appdata import get_appdata_path
from pipeline_categories import category_color, archive_category as archive_category_for
from ui_project_creation import ProjectCreationMixin
from ui_project_details import ProjectDetails, ProjectDetailsMixin
from ui_project_filters import ProjectFiltersMixin, event_has_shift
from ui_project_grid import ProjectGridMixin, GridCard, project_tag
from ui_project_list import ProjectListMixin
from project_listing import physical_kind
from ui_pipeline_categories import PIPELINE_CATEGORIES
from ui_theme import make_flat_button
from ui_project_deck import ProjectDeckWindow
# The side panel's reads (_read_project_details) look these up here.
from invoice_manager.order_project_linker import project_details_exists, get_website_url
import project_focus
import project_listing
import project_importer
import project_operations as operations
from project_paths import project_directory
from project_paths import existing_folder as _existing_folder, folder_candidates, platform_path as _get_platform_path
import project_workflow
from shared_wheel_scroll import install_wheel_scrolling

# Module name for logging (must match setup_logging call)
MODULE_NAME = "project_tracker"

# Get logger reference (configured in main())
logger = get_logger(MODULE_NAME)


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
        has_order or probe(ProjectTrackerApp._can_invoice_project, project, default=False),
        website, predicates.get("wordpress"), workflow,
        ProjectTrackerApp._matching_actions(project, folder, predicates),
    )


class ProjectTrackerApp(ProjectFiltersMixin, ProjectListMixin, ProjectGridMixin,
                        ProjectDetailsMixin, ProjectCreationMixin):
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
        self._init_details()
        self._pending_selection_id: Optional[str] = None
        self._record_windows: Dict[str, tk.Toplevel] = {}
        # Called after projects are starred or unstarred here (the hub
        # redraws the Overview board).
        self.on_star_changed = None
        # Selected categories (set). Empty = no category filter (show all).
        self.selected_categories = set()
        self._project_decks: Dict[str, "ProjectDeckWindow"] = {}  # Open decks, keyed by project id

        self._init_list()
        self._init_grid()
        self._refresh_job = None  # pending coalesced refresh_project_list (see _schedule_refresh)

        self._init_filters()

        # Category buttons storage
        self.category_buttons = {}

        self._init_creation()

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
        # Mouse wheel + trackpad scrolling for the grid, list and side panel
        # (app-wide; a no-op when the hub already turned it on).
        install_wheel_scrolling(self.root)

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
        self._build_details_frame(outer)

        right_frame = tk.Frame(outer, bg="#0d1117", highlightthickness=0, bd=0)
        right_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Top: search, Personal/Work and Active/Archive/Sandbox (ui_project_filters)
        self._build_filter_bar(right_frame)

        # Middle: Project list header ("Projects" ... size + view toggle).
        # Created here so the Physical pills below can live in it; packed
        # after the controls further down.
        list_header = tk.Frame(right_frame, bg="#0d1117")
        list_label = tk.Label(list_header, text="Projects", bg="#0d1117", fg="white",
                            font=("Arial", 10, "bold"))
        list_label.pack(side=tk.LEFT)
        self._projects_label = list_label

        # Physical type pills beside the label (ui_project_filters)
        self._build_physical_filter(list_header)

        list_header.pack(fill=tk.X, padx=10, pady=(5, 5))

        # List / grid switch and each view's size slider (ui_project_list,
        # ui_project_grid)
        self._build_view_toggle(list_header)
        self._build_list_scale(list_header)
        self._build_grid_scale(list_header)

        # Container for both views
        self.view_container = tk.Frame(right_frame, bg="#0d1117", highlightthickness=0, bd=0)
        self.view_container.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self._build_list()

        self._build_grid()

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
        self._build_details_panel(_read_project_details)

        self._create_fab_button()

    # Footer row under the project list (same paddings as the header rows).
    # Packed at the bottom *before* the list, so a list that asks for more
    # height than fits can never squeeze the footer away.
    FOOTER_PACK = dict(side=tk.BOTTOM, fill=tk.X, padx=10, pady=(0, 8))

    def _set_count(self, selected: int, total: int):
        """Footer text: "58 projects", or "3 of 58 selected"."""
        if selected > 0:
            text = f"{selected} of {total} selected"
        else:
            text = f"{total} project" + ("" if total == 1 else "s")
        self.count_label.config(text=text)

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
                    # A queued TreeviewSelect from refresh must see the same
                    # row as the grid, even when the previous row was removed.
                    self.select_project_by_id(project["id"])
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
        self._apply_list_scale(saved_list_scale)

        # Apply view mode
        saved_view_mode = self.settings.get("view_mode", "list")
        self.view_mode.set(saved_view_mode)

        # Switch to the saved view (without saving again)
        if saved_view_mode == "grid":
            self._pack_view("grid")

        # Sync toggle-button fg with the active view (selectcolor only swaps bg).
        self._paint_view_buttons(saved_view_mode)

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

        category_projects, counts = project_listing.visible_projects(
            projects, statuses=enabled, scopes=self.filter_scopes,
            selected=self.selected_categories, subtype=self.filter_physical_subtype.get(),
            column=self.sort_column, reverse=self.sort_reverse, keep_id=self._keep_visible_id)
        for name, count in counts.items():
            if name in self.category_buttons:
                self.category_buttons[name]["count_label"].config(text=f"({count})")

        self._render_list_rows(category_projects)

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

    def _on_enter_key(self, event):
        """Handle Enter key to open selected project folder."""
        if self.selected_project:
            self._open_folder()
        return "break"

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

    # ---- starring (the Overview board) -------------------------------------

    _STAR_FG = "#e3b341"

    def _selected_projects(self) -> List[Dict]:
        """Every selected project (several with Ctrl/Shift), last one last."""
        if self.view_mode.get() == "grid" and self.grid_selected_indices:
            chosen = [self.grid_projects[i] for i in sorted(self.grid_selected_indices)
                      if 0 <= i < len(self.grid_projects)]
        else:
            chosen = [self.tree_item_to_project[i] for i in self.project_tree.selection()
                      if i in self.tree_item_to_project]
        if not chosen and self.selected_project:
            chosen = [self.selected_project]
        return chosen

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

    def _project_actions(self, project: Dict, folder=None):
        """Return [(category_key, script_key, subcat_key, script_data)] for
        every project-context script applicable to the given project."""
        if not project:
            return []
        if folder is None:
            folder = self._resolve_project_folder(project)
        return self._matching_actions(project, folder, {})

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
        if self.selected_project:
            self.open_deck_for(self.selected_project)

    def open_deck_for(self, project: Dict):
        """Open (or focus) the quick-actions deck for a project."""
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
            messagebox.showerror(
                "Folder Not Found",
                f"Project folder does not exist:\n{path}"
            )
            return

        self._open_in_file_manager(path)
        project_focus.note_activity(project, "Opened its folder")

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
        self._show_view_of(project)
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

    def _archive_project(self):
        """Archive the selected project."""
        project = self.selected_project
        if project and self.archive_project(project):
            self._update_status("Project archived - it stays here until you select another one")
            self._stay_on(project)

    def archive_project(self, project: Dict) -> bool:
        """Ask, then archive a project (move its folder to the archive).
        True when archived. Also used by the Overview."""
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
