#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Project Tracker

Standalone GUI for managing active projects, clients, and archives.
Provides overview of all projects, search/filter, archive/unarchive, and import functionality.

Can be run standalone or embedded as a tab in FastRack.
"""

import tkinter as tk
import os
import sys
from pathlib import Path
from typing import List, Dict, Optional

# Add modules to path (modules folder is a subdirectory)
SCRIPT_DIR = Path(__file__).parent
MODULES_DIR = SCRIPT_DIR / "modules"
sys.path.insert(0, str(MODULES_DIR))

from shared_logging import get_logger, setup_logging
from shared_project_db import ProjectDatabase
from pipeline_categories import category_color
from ui_project_creation import ProjectCreationMixin
from ui_project_details import ProjectDetailsMixin
from ui_project_filters import ProjectFiltersMixin, event_has_shift
from ui_project_grid import ProjectGridMixin
from ui_project_list import ProjectListMixin
from ui_theme import make_flat_button
from ui_project_deck import ProjectDeckWindow
import project_listing
# What happens to a project is shared with the Qt hub (qml_hub/tracker.py)
from project_commands import ProjectCommands, TrackerSettings, _read_project_details
from shared_wheel_scroll import install_wheel_scrolling

# Module name for logging (must match setup_logging call)
MODULE_NAME = "project_tracker"

# Get logger reference (configured in main())
logger = get_logger(MODULE_NAME)


class ProjectTrackerApp(ProjectFiltersMixin, ProjectListMixin, ProjectGridMixin,
                        ProjectDetailsMixin, ProjectCreationMixin, ProjectCommands):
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

    def _project_actions(self, project: Dict, folder=None):
        """Return [(category_key, script_key, subcat_key, script_data)] for
        every project-context script applicable to the given project."""
        if not project:
            return []
        if folder is None:
            folder = self._resolve_project_folder(project)
        return self._matching_actions(project, folder, {})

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
