"""
UI Keyboard Navigator - Keyboard navigation system for FastRack.

Provides WASD panel navigation, arrow key item navigation, and keyboard shortcuts
as a mixin class that can be added to the main GUI.
"""

import tkinter as tk
from tkinter import ttk

from ui_theme import COLORS
from ui_pipeline_categories import PIPELINE_CATEGORIES
import pipeline_layout
from shared_side_panel import SIDE_PANEL_BG
from shared_selection_style import FocusRing


class KeyboardNavigatorMixin:
    """Mixin class providing keyboard navigation for ProfessionalPipelineGUI.

    Expects the host class to have:
        - self.root: tk.Tk
        - self.focused_panel: str
        - self.last_left_panel: str
        - self.panel_before_creation: str
        - self.category_focus_index: int (index into NAV_ORDER)
        - self.tools_focus_index: int
        - self.tool_buttons: list
        - self.CATEGORY_ORDER: list
        - self.OPERATIONS_ORDER: list
        - self.SCOPE_ORDER: list
        - self.STATUS_ORDER: list
        - self.LEFT_PANEL_ORDER: list
        - self.selected_categories: list[str] (ordered; last = primary)
        - self.selection_section: tk.Frame (categories + operations, one focus panel)
        - self.tools_section: tk.Frame
        - self.tracker_panel: tk.Frame
        - self.right_focus_strip: tk.Frame (optional; layout slot lit while the
          right-hand area has focus -- see _update_panel_indicator)
        - self._folder_category, self._folder_path, self._notes_category: str
        - self.current_scopes: set[str]
        - self.settings: RackSettings
        - self.project_tracker: ProjectTrackerApp
        - self._select_category(key): method
        - self._set_scope(scope): method
        - self.open_folder(path): method
        - self.open_note(category): method
        - self.run_script(...): method
        - self.header_hint_label: tk.Label
    """

    _CATEGORY_GRID_COLS = 2

    @property
    def NAV_ORDER(self):
        """Every selectable square of the sidebar, in reading order:
        categories first, then operations. The arrows move through all of
        them as one grid; the Operations heading is only a divider."""
        return list(self.CATEGORY_ORDER) + list(self.OPERATIONS_ORDER)

    def _is_banner(self, key):
        """Full-width banner buttons take a row of their own; the hub sets
        _banner_keys from the pipeline layout (Sandbox by default)."""
        keys = getattr(self, "_banner_keys", None)
        if keys is None:
            layout = pipeline_layout.current_layout()
            keys = {k.upper() for s in layout["sections"] for k in s["items"]
                    if pipeline_layout.item_style(layout, k) == pipeline_layout.STYLE_BANNER}
        return key in keys

    def _category_grid_rows(self):
        """Row layout of the selection grid: lists of NAV_ORDER indices,
        2 per row, with banner items on a row alone, and the operations
        starting a row of their own (the same rows the sidebar shows)."""
        cols = self._CATEGORY_GRID_COLS
        offset = len(self.CATEGORY_ORDER)
        rows = pipeline_layout.grid_rows(self.CATEGORY_ORDER, self._is_banner, cols)
        rows += [[offset + i for i in row]
                 for row in pipeline_layout.grid_rows(self.OPERATIONS_ORDER, self._is_banner, cols)]
        return rows

    # A banner (Sandbox) spans the whole row, so "the square below it" is
    # ambiguous. Up onto a banner remembers where it came from:
    # (banner index, square index), and Down from that banner goes back
    # there. Left/Right on a banner pick the square below-left/below-right.
    _grid_return = None

    def _category_row_col(self, rows):
        """(row, col) of the currently focused category within `rows`."""
        for r, indices in enumerate(rows):
            if self.category_focus_index in indices:
                return r, indices.index(self.category_focus_index)
        return 0, 0

    def _should_handle_keyboard(self):
        """Check if keyboard shortcuts should be handled (not when typing in text fields)."""
        focused = self.root.focus_get()
        # Don't handle shortcuts when focused on text input widgets
        return not isinstance(focused, (tk.Entry, tk.Text, ttk.Entry))

    def _nav_panel_up(self):
        """Navigate up between panels (W key)."""
        if not self._should_handle_keyboard():
            return
        if self.focused_panel == "details":
            self._details_move(-1, 0)
        elif self.focused_panel == "tracker":
            # From tracker, W goes to left panel (categories)
            self.focused_panel = "categories"
            self._update_panel_focus()
            self.root.focus_set()
        elif self.focused_panel in self.LEFT_PANEL_ORDER:
            idx = self.LEFT_PANEL_ORDER.index(self.focused_panel)
            if idx > 0:
                self.focused_panel = self.LEFT_PANEL_ORDER[idx - 1]
            else:
                # Wrap to the bottom: Tools, when there are any to show
                if self.selected_categories:
                    self.focused_panel = "tools"
            self._update_panel_focus()

    def _nav_panel_down(self):
        """Navigate down between panels (S key)."""
        if not self._should_handle_keyboard():
            return
        if self.focused_panel == "details":
            self._details_move(1, 0)
        elif self.focused_panel == "tracker":
            # From tracker, S goes to tools (bottom of left panel)
            if self.selected_categories:
                self.focused_panel = "tools"
            else:
                # Nothing selected, so no tools: go to the selection grid
                self.focused_panel = "categories"
            self._update_panel_focus()
            self.root.focus_set()
        elif self.focused_panel in self.LEFT_PANEL_ORDER:
            idx = self.LEFT_PANEL_ORDER.index(self.focused_panel)
            if idx < len(self.LEFT_PANEL_ORDER) - 1:
                # Skip tools panel if no category is selected
                next_panel = self.LEFT_PANEL_ORDER[idx + 1]
                if next_panel == "tools" and not self.selected_categories:
                    # Wrap to top
                    self.focused_panel = self.LEFT_PANEL_ORDER[0]
                else:
                    self.focused_panel = next_panel
            else:
                # Wrap to top
                self.focused_panel = self.LEFT_PANEL_ORDER[0]
            self._update_panel_focus()

    def _nav_panel_left(self):
        """Navigate one panel to the left (A key): side panel -> project
        list -> sidebar."""
        if not self._should_handle_keyboard():
            return
        if self.focused_panel == "details":
            self._leave_details_panel()
        elif self.focused_panel == "tracker":
            # Return to last selected left panel
            self.focused_panel = self.last_left_panel
            self._update_panel_focus()
            # Remove focus from tracker's grid canvas so arrow keys work on left panel
            self.root.focus_set()

    def _nav_panel_right(self):
        """Navigate one panel to the right (D key): sidebar -> project
        list -> its side panel (Selected Project / Selected Dataset)."""
        if not self._should_handle_keyboard():
            return
        if self.focused_panel in self.LEFT_PANEL_ORDER:
            # Remember current left panel before switching to tracker
            self.last_left_panel = self.focused_panel
            self.focused_panel = "tracker"
            self._update_panel_focus()
            self._focus_tracker_widget()
        elif self.focused_panel == "tracker":
            self._enter_details_panel()

    def _active_sandbox(self):
        """The Sandbox browser if it currently fills the right-hand slot,
        else None. While it does, the "tracker" focus panel (WASD target)
        means the Sandbox browser instead of the hidden project tracker."""
        sandbox = getattr(self, 'sandbox_browser', None)
        panel = getattr(self, 'sandbox_browser_panel', None)
        if sandbox is not None and panel is not None and self.right_panel_showing("sandbox"):
            return sandbox
        return None

    def _active_data_map(self):
        """The Data Manager's data map if it is in front, else None. While it
        is, Up/Down step through its datasets."""
        data = getattr(self, 'data_apps', None)
        if data is not None and self.right_panel_showing("data"):
            return data
        return None

    def _overview_in_front(self):
        """The Overview board if it fills the right-hand slot, else None.
        While it does, the "tracker" focus panel means the board: the arrows
        move between its cards, Enter shows the selected one in its category."""
        finder = getattr(self, "_active_overview", None)
        return finder() if callable(finder) else None

    def _focus_tracker_widget(self):
        """Give focus to whichever tracker widget matches the active view."""
        overview = self._overview_in_front()
        if overview is not None:
            if overview.selected_id is None:
                overview.move_selection(0, 0)   # the first card
            overview.focus_board()
            return
        sandbox = self._active_sandbox()
        if sandbox is not None:
            sandbox.focus_browser()
            return
        data = self._active_data_map()
        if data is not None:
            data.focus_map()
            return
        tracker = getattr(self, 'project_tracker', None)
        if tracker is None:
            return
        view = tracker.view_mode.get() if hasattr(tracker, 'view_mode') else "grid"
        if view == "list" and hasattr(tracker, 'project_tree'):
            tracker.project_tree.focus_set()
        elif hasattr(tracker, 'grid_canvas'):
            tracker.grid_canvas.focus_set()

    def _nav_item_up(self):
        """Navigate up within current panel (Up arrow)."""
        if not self._should_handle_keyboard():
            return
        if self.focused_panel == "categories":
            # Grid: up moves to the same column in the previous row (clamped
            # for the ragged trailing Sandbox row).
            rows = self._category_grid_rows()
            row, col = self._category_row_col(rows)
            if row > 0:
                prev_row = rows[row - 1]
                origin = self.category_focus_index
                self.category_focus_index = prev_row[min(col, len(prev_row) - 1)]
                # Onto a narrower row (a banner): Down comes back here
                self._grid_return = ((self.category_focus_index, origin)
                                     if len(prev_row) < len(rows[row]) else None)
                self._select_focused_category()
        elif self.focused_panel == "details":
            self._details_move(-1, 0)
        elif self.focused_panel == "tools":
            # Tools + folder + notes (folder = len(tools), notes = len(tools)+1)
            if self.tools_focus_index > 0:
                self.tools_focus_index -= 1
                self._update_item_focus()
        elif self.focused_panel == "tracker":
            overview = self._overview_in_front()
            if overview is not None:
                overview.move_selection(0, -1)
                return
            if self._active_sandbox() is not None:
                return  # the focused Sandbox list/grid moves itself
            data = self._active_data_map()
            if data is not None:
                data.move_selection(-1)
                return
            tracker = getattr(self, 'project_tracker', None)
            if tracker is not None:
                if tracker.view_mode.get() == "list":
                    tracker._on_list_up(None)
                else:
                    tracker._on_grid_up(None)

    def _nav_item_down(self):
        """Navigate down within current panel (Down arrow)."""
        if not self._should_handle_keyboard():
            return
        if self.focused_panel == "categories":
            # Grid: down moves to the same column in the next row (clamped
            # for the ragged trailing Sandbox row).
            rows = self._category_grid_rows()
            row, col = self._category_row_col(rows)
            if row < len(rows) - 1:
                next_row = rows[row + 1]
                back = self._grid_return
                self._grid_return = None
                if back and back[0] == self.category_focus_index and back[1] in next_row:
                    self.category_focus_index = back[1]
                else:
                    self.category_focus_index = next_row[min(col, len(next_row) - 1)]
                self._select_focused_category()
        elif self.focused_panel == "details":
            self._details_move(1, 0)
        elif self.focused_panel == "tools":
            # Tools + folder + notes (folder = len(tools), notes = len(tools)+1)
            max_index = len(self.tool_buttons) + 1  # +2 items (folder, notes), last index = len+1
            if self.tools_focus_index < max_index:
                self.tools_focus_index += 1
                self._update_item_focus()
        elif self.focused_panel == "tracker":
            overview = self._overview_in_front()
            if overview is not None:
                overview.move_selection(0, 1)
                return
            if self._active_sandbox() is not None:
                return
            data = self._active_data_map()
            if data is not None:
                data.move_selection(1)
                return
            tracker = getattr(self, 'project_tracker', None)
            if tracker is not None:
                if tracker.view_mode.get() == "list":
                    tracker._on_list_down(None)
                else:
                    tracker._on_grid_down(None)

    def _nav_item_left(self):
        """Navigate left within current panel (Left arrow)."""
        if not self._should_handle_keyboard():
            return
        if self.focused_panel == "categories":
            self._grid_return = None
            # On a banner (Sandbox): down to the left square of the row below
            if self._banner_step_down(first=True):
                return
            # Flat order: left moves by 1 (crosses rows, Sandbox and the
            # operations included)
            if self.category_focus_index > 0:
                self.category_focus_index -= 1
                self._select_focused_category()
        elif self.focused_panel == "details":
            self._details_move(0, -1)
        elif self.focused_panel == "tracker":
            overview = self._overview_in_front()
            if overview is not None:
                overview.move_selection(-1, 0)
                return
            if self._active_sandbox() is not None or self._active_data_map() is not None:
                return  # the data map is a list: only Up/Down move
            tracker = getattr(self, 'project_tracker', None)
            # Left/Right are meaningless in the 1-D list view; only forward
            # to the grid handler when grid view is active.
            if tracker is not None and tracker.view_mode.get() != "list":
                tracker._on_grid_left(None)

    def _nav_item_right(self):
        """Navigate right within current panel (Right arrow)."""
        if not self._should_handle_keyboard():
            return
        if self.focused_panel == "categories":
            self._grid_return = None
            # On a banner (Sandbox): down to the right square of the row below
            if self._banner_step_down(first=False):
                return
            # Flat order: right moves by 1 (crosses rows, Sandbox and the
            # operations included)
            if self.category_focus_index < len(self.NAV_ORDER) - 1:
                self.category_focus_index += 1
                self._select_focused_category()
        elif self.focused_panel == "details":
            self._details_move(0, 1)
        elif self.focused_panel == "tracker":
            overview = self._overview_in_front()
            if overview is not None:
                overview.move_selection(1, 0)
                return
            if self._active_sandbox() is not None or self._active_data_map() is not None:
                return
            tracker = getattr(self, 'project_tracker', None)
            if tracker is not None and tracker.view_mode.get() != "list":
                tracker._on_grid_right(None)

    def _banner_step_down(self, first):
        """Left/Right on a banner row: move to the first/last square of the
        row below. False when not on a banner, or nothing is below it."""
        rows = self._category_grid_rows()
        row, _col = self._category_row_col(rows)
        if len(rows[row]) != 1 or row >= len(rows) - 1:
            return False
        below = rows[row + 1]
        self.category_focus_index = below[0] if first else below[-1]
        self._select_focused_category()
        return True

    def _select_focused_category(self):
        """Select the focused square, category or operation (auto-select on
        navigation)."""
        order = self.NAV_ORDER
        if 0 <= self.category_focus_index < len(order):
            self._select_category(order[self.category_focus_index])

    def _sync_focus_to_selection(self):
        """Put the arrow cursor on the selected square (a mouse click, a
        Shift+letter, the selection restored at startup), so the arrows
        continue from what is lit rather than from where they last were."""
        primary = self.selected_categories[-1] if self.selected_categories else None
        order = self.NAV_ORDER
        if primary in order:
            self.category_focus_index = order.index(primary)

    def _on_enter_key(self, open_window=False):
        """Handle Enter key to activate focused item.

        On a tool, Enter does what clicking its name does (run directly when
        the tool can); Shift+Enter (open_window) opens its window, like the gear.
        """
        if not self._should_handle_keyboard():
            return
        if self.focused_panel == "categories":
            # Already auto-selected, but Enter can confirm
            pass
        elif self.focused_panel == "tools":
            if 0 <= self.tools_focus_index < len(self.tool_buttons):
                tool = self.tool_buttons[self.tools_focus_index]
                self.run_script(tool["category_key"], tool["script_key"], tool["subcat_key"],
                                direct_run=False if open_window else tool.get("direct_run", False))
            elif self.tools_focus_index == len(self.tool_buttons):
                # Open folder
                self._quick_open_folder()
            elif self.tools_focus_index == len(self.tool_buttons) + 1:
                # Open notes
                self._quick_open_notes()
        elif self.focused_panel == "details":
            # Shift+Enter: the item's right-click (copy path, edit URL)
            self._details_activate(secondary=open_window)
        elif self.focused_panel == "tracker":
            sandbox = self._active_sandbox()
            overview = self._overview_in_front()
            if overview is not None:
                overview.activate_selected()
            elif sandbox is not None:
                sandbox.activate_selected()
            elif self._active_data_map() is not None:
                pass  # not the hidden tracker's project
            elif hasattr(self, 'project_tracker'):
                self.project_tracker._on_enter_key(None)

    def _quick_select_category(self, category_key):
        """Quick select a category via Shift+Letter."""
        if not self._should_handle_keyboard():
            return
        # Only what is on the sidebar (an item removed in Rack Settings >
        # Pipeline has no shortcut).
        if category_key in PIPELINE_CATEGORIES and category_key in self.NAV_ORDER:
            self._select_category(category_key)
            # Update focus index
            if category_key in self.NAV_ORDER:
                self.focused_panel = "categories"
                self.category_focus_index = self.NAV_ORDER.index(category_key)
            self._update_panel_focus()

    def _quick_open_folder(self):
        """Quick open current category's folder (G key); on the Overview
        board, the selected project's folder."""
        if not self._should_handle_keyboard():
            return
        overview = self._overview_in_front()
        if overview is not None:
            overview.open_folder()
            return
        if self._folder_category and self._folder_path:
            # Check if project tracker is in archive mode
            is_archive_mode = False
            if hasattr(self, 'project_tracker') and self.project_tracker:
                if hasattr(self.project_tracker, 'filter_toggles'):
                    statuses = self.project_tracker._get_active_statuses()
                    is_archive_mode = statuses == {"archived"}

            if is_archive_mode:
                archive_path = self.settings.get_archive_path(self._folder_category)
                self.open_folder(archive_path)
            else:
                self.open_folder(self._folder_path)

    def _quick_open_notes(self):
        """Quick open current category's notes (N key)."""
        if not self._should_handle_keyboard():
            return
        if self._notes_category:
            self.open_note(self._notes_category)

    def _cycle_scope(self):
        """Cycle through scope options: personal → client → both (backtick key)."""
        if not self._should_handle_keyboard():
            return
        scopes = set(getattr(self, "current_scopes", set()))
        both = {"personal", "client"}
        if scopes == {"personal"}:
            next_scopes = {"client"}
        elif scopes == {"client"}:
            next_scopes = both
        else:
            next_scopes = {"personal"}
        # Route through shared session so hub + tracker stay in lockstep.
        session = getattr(self, "session", None)
        if session is not None:
            session.set_scopes(next_scopes)
        else:
            self.current_scopes = next_scopes
            self._apply_scopes()

    def _toggle_status_filter(self, status):
        """Toggle project tracker status filter (4/5/6 keys)."""
        if not self._should_handle_keyboard():
            return
        if hasattr(self, 'project_tracker') and self.project_tracker:
            var = self.project_tracker.filter_toggles.get(status)
            if var:
                var.set(not var.get())
                self.project_tracker._on_filter_changed()

    def _focus_tracker_search(self):
        """Focus the project tracker search field (/ key)."""
        if not self._should_handle_keyboard():
            return
        sandbox = self._active_sandbox()
        if sandbox is not None:
            sandbox.focus_filter()
            return
        if hasattr(self, 'project_tracker') and hasattr(self.project_tracker, 'search_entry'):
            self.project_tracker.search_entry.focus_set()

    def _toggle_tracker_view(self):
        """Toggle the project tracker between list and grid view (T key)."""
        if not self._should_handle_keyboard():
            return
        # The Sandbox browser shares the right-hand slot and has its own
        # list/grid toggle; T goes to whichever one is on screen.
        sandbox = self._active_sandbox()
        if sandbox is not None:
            sandbox._toggle_view_mode()
            return
        tracker = getattr(self, 'project_tracker', None)
        if tracker is None or not hasattr(tracker, '_toggle_view_mode'):
            return
        tracker._toggle_view_mode()
        # Keep arrow-key navigation working by re-focusing the now-visible
        # view's widget when the user is already in the tracker panel.
        if self.focused_panel == "tracker":
            self._focus_tracker_widget()

    def open_project_deck(self):
        """Open/focus the quick-actions deck for the tracker's selected project (Ctrl+D)."""
        if not self._should_handle_keyboard():
            return
        tracker = getattr(self, 'project_tracker', None)
        overview = self._overview_in_front()
        if overview is not None:
            project = overview.selected_project()
            if tracker is not None and project is not None and hasattr(tracker, 'open_deck_for'):
                tracker.open_deck_for(project)
            return
        if tracker is not None and hasattr(tracker, 'open_deck_for_selected'):
            tracker.open_deck_for_selected()

    def open_project_record(self):
        """Open the record of the current project (Ctrl+I): the tracker's
        selected project, or the one you came from (e.g. while in Business)."""
        if not self._should_handle_keyboard():
            return
        tracker = getattr(self, 'project_tracker', None)
        overview = self._overview_in_front()
        if overview is not None and overview.selected_id and tracker is not None:
            tracker.open_project_record(overview.selected_id)
            return
        if tracker is not None and hasattr(tracker, 'open_project_record'):
            tracker.open_project_record()

    def _new_project(self):
        """Create new project for current category (Ctrl+N)."""
        if hasattr(self, 'project_tracker') and self.project_tracker:
            # Launch the creation flow (callback will save current panel state)
            self.project_tracker._on_fab_clicked()
            # Switch focus to tracker for arrow key navigation in subtype selection
            if self.project_tracker.view_state != "PROJECT_LIST":
                self.focused_panel = "tracker"
                self._update_panel_focus()

    def _on_escape_key(self):
        """Handle Escape key - leave the side panel, or close the creation
        panel if open."""
        if self.focused_panel == "details":
            if self._should_handle_keyboard():
                self._leave_details_panel()
            return
        # Check if project tracker is in creation mode - close that
        # The cancel callback (_return_to_last_panel) handles focus restoration
        if hasattr(self, 'project_tracker') and self.project_tracker:
            if self.project_tracker.view_state != "PROJECT_LIST":
                self.project_tracker._close_creation_panel()

    def _on_creation_start(self):
        """Called when project creation starts (FAB clicked or Ctrl+N)."""
        # Remember current panel before switching to creation mode
        self.panel_before_creation = self.focused_panel
        if self.focused_panel in self.LEFT_PANEL_ORDER:
            self.last_left_panel = self.focused_panel

    def _return_to_last_panel(self):
        """Return focus to the panel we were on before project creation."""
        self.focused_panel = self.panel_before_creation
        self._update_panel_focus()
        # Set appropriate focus based on panel type
        if self.focused_panel == "tracker":
            self._focus_tracker_widget()
        else:
            self.root.focus_set()

    def _on_project_creation_done(self, project_data=None):
        """Called after successful project creation. Switch filters, refresh, focus tracker, select project."""
        if not hasattr(self, 'project_tracker') or not self.project_tracker:
            return

        tracker = self.project_tracker

        # 1. Reload DB to pick up the project registered by the creation form
        tracker.db.reload()

        # 2. Ensure the right status toggle is on so the new project is visible
        project_status = project_data.get("status", "active") if project_data else "active"
        target_toggle = project_status if project_status in tracker.filter_toggles else "active"
        if project_data and project_data.get("metadata", {}).get("is_sandbox"):
            target_toggle = "sandbox"
        if not tracker.filter_toggles[target_toggle].get():
            tracker.filter_toggles[target_toggle].set(True)
            tracker._update_filter_button_styles()

        # 3. Switch scope to match the new project (personal vs work)
        if project_data:
            query = tracker.search_query.get().strip().lower()
            if query and not any(query in project_data.get(k, "").lower()
                                 for k in ("project_name", "client_name")):
                tracker.search_query.set("")
            if (project_data.get("project_type") == "Physical" and
                    tracker.filter_physical_subtype.get() not in
                    ("all", project_data.get("metadata", {}).get("physical_subtype"))):
                tracker.filter_physical_subtype.set("all")
                tracker._update_physical_subtype_styles()
            is_personal = (
                project_data.get('client_name', '').lower() == 'personal' or
                project_data.get('metadata', {}).get('is_personal', False)
            )
            target_scope = "personal" if is_personal else "client"
            # Only switch if the target scope isn't already enabled.
            current_scopes = getattr(self, "current_scopes", set())
            if target_scope not in current_scopes:
                self._set_scope(target_scope)

        # 4. Set category filter to match the new project (only if a filter is
        # already active and the new project isn't already covered by it).
        if project_data:
            project_type = project_data.get('project_type', '')
            category = tracker._get_category_for_type(project_type)
            current_cats = getattr(tracker, "selected_categories", set())
            if category and current_cats and category not in current_cats:
                # Route through session when available so hub button styling
                # and tools panel stay in sync. In standalone (no session)
                # fall back to the tracker-local cache update.
                session = getattr(self, "session", None)
                if session is not None:
                    # Session owns hub-side category keys; resolve the display
                    # name back to a key via the pipeline category map.
                    from ui_pipeline_categories import CREATIVE_CATEGORIES
                    match_key = next(
                        (k for k, v in CREATIVE_CATEGORIES.items()
                         if v.get("category_key") == category),
                        None,
                    )
                    if match_key is not None:
                        session.set_categories([match_key])
                    else:
                        tracker.selected_categories = {category}
                        for name, btn_info in tracker.category_buttons.items():
                            tracker._update_category_card_style(btn_info, name)
                else:
                    tracker.selected_categories = {category}
                    for name, btn_info in tracker.category_buttons.items():
                        tracker._update_category_card_style(btn_info, name)

        # 5. Force geometry update so grid canvas has valid dimensions
        self.root.update_idletasks()

        # 6. Refresh project list (populates grid_projects)
        tracker.refresh_project_list()

        # 6. Focus tracker panel
        self.focused_panel = "tracker"
        self._update_panel_focus()
        self._focus_tracker_widget()

        # 7. Select the newly created project
        if project_data and project_data.get('path'):
            tracker._select_project_by_path(project_data['path'])

    def _update_panel_focus(self):
        """Update visual focus indicator for panels."""
        # Clear all item focus first
        self._clear_all_item_focus()

        # Update panel focus indicators (subtle left accent bar)
        self._update_panel_indicator()

        # Update item focus for current panel
        self._update_item_focus()

        # Update status bar hint
        self._update_keyboard_hint()

    _INDICATOR_WIDTH = 3

    def _left_indicator_hosts(self):
        """(focus-panel name, host, target, x) for each piece of overlay bar
        on the left. The bar is a child of `host` and runs alongside `target`
        (the host itself or a widget inside it), at `x` from the target's
        left edge.

        Every piece sits on the sidebar's inner edge, flush against the fold
        bar, like the right-hand panel's focus bar: one vertical line for
        Categories/Operations and Tools alike, clear of their titles and
        buttons. (Hosts span the full sidebar width; targets inset by their
        padding are reached with a negative x.)"""
        body = getattr(self, "left_panel", None)
        return [
            # Categories and operations: one focus panel, one bar from the
            # "CATEGORIES" title (fixed header row) down through both grids
            ("categories", getattr(self, "cat_header_row", None), None, 0),
            ("categories", body, getattr(self, "selection_section", None),
             -getattr(self, "LEFT_SECTION_PADX", 0)),
            ("tools", body, getattr(self, "category_panel_outer", None),
             -getattr(self, "LEFT_CONTENT_INSET", 0)),
        ]

    def _invoice_panel_showing(self):
        """True while the Invoice Manager fills the right-hand slot. It has no
        keyboard-navigable content, so it never shows the focus indicator."""
        panel = getattr(self, "invoice_manager_panel", None)
        return panel is not None and self.right_panel_showing("invoice")

    def _update_panel_indicator(self):
        """Show the accent bar beside whichever panel has keyboard focus.

        Left-hand panels: a thin frame placed over the host's left edge, raised
        on every update so content created after it can never cover it.
        Right-hand area (tracker / sandbox browser): one persistent strip that
        the hub reserves in the layout (``right_focus_strip``). It is a layout
        slot, not an overlay, so it cannot be buried by lazily created panels
        and stays correct whichever panel is showing.
        """
        focused = self.focused_panel
        accent = COLORS["accent"]
        bars = self.__dict__.setdefault("_panel_indicators", {})

        for panel, host, target, x in self._left_indicator_hosts():
            if host is None:
                continue
            target = target or host
            key = str(target)
            try:
                bar = bars.get(key)
                if bar is None or not bar.winfo_exists():
                    bar = tk.Frame(host, width=self._INDICATOR_WIDTH)
                    bars[key] = bar
                # Re-placed every time: the target can be unpacked and packed
                # again (the Tools box), which drops a bar placed in it.
                if target.winfo_manager():
                    bar.place(in_=target, x=x, y=0, relheight=1.0)
                else:
                    bar.place_forget()
                # At rest it takes the sidebar's colour, so it disappears.
                bar.configure(bg=accent if panel == focused else host.cget("bg"))
                bar.lift()
            except tk.TclError:
                bars.pop(key, None)  # host destroyed; rebuilt on next update

        # Side panels (Selected Project / Selected Dataset): a bar along
        # the panel's left edge while D has moved focus into them. Its text
        # starts SIDE_PANEL_PAD in, the same inset as the sidebar's, so the
        # bar sits as far from the text on both sides.
        lit_host = self._details_host() if focused == "details" else None
        for host in self._details_hosts():
            frame = getattr(host, "details_content", None) or getattr(host, "details_frame", None)
            if frame is None:
                continue
            key = str(frame)
            try:
                bar = bars.get(key)
                if bar is None or not bar.winfo_exists():
                    bar = tk.Frame(frame, width=self._INDICATOR_WIDTH)
                    bar.place(x=0, y=0, relheight=1.0)
                    bars[key] = bar
                bar.configure(bg=accent if host is lit_host else SIDE_PANEL_BG)
                bar.lift()
            except tk.TclError:
                bars.pop(key, None)

        strip = getattr(self, "right_focus_strip", None)
        if strip is not None:
            lit = focused == "tracker" and not self._invoice_panel_showing()
            try:
                strip.configure(bg=accent if lit else COLORS["bg_primary"])
            except tk.TclError:
                pass

    def _focus_ring(self):
        """The keyboard cursor's outline (shared_selection_style.FocusRing):
        one for the whole hub, moved to whichever item the arrows are on."""
        ring = self.__dict__.get("_keyboard_focus_ring")
        if ring is None:
            ring = self.__dict__["_keyboard_focus_ring"] = FocusRing()
        return ring

    def _show_focus_ring(self, widget):
        try:
            self._focus_ring().show(widget)
        except tk.TclError:
            self._focus_ring().hide()  # the item went away with a rebuilt list

    def _clear_all_item_focus(self):
        """Clear focus highlighting from all items (reset to normal background)."""
        self._focus_ring().hide()
        self._unpaint_details_focus()
        # Clear tool focus - reset to normal (resting chip) background
        for tool in self.tool_buttons:
            tool["name_chip"].configure(bg=COLORS["bg_card"])
            tool["icon_label"].configure(bg=COLORS["bg_card"])
            tool["name_label"].configure(bg=COLORS["bg_card"])
            tool["arrow_label"].configure(bg=COLORS["bg_card"])
        # Clear folder/notes button focus
        if hasattr(self, '_folder_btn_frame'):
            self._folder_btn_frame.configure(bg=self._folder_bg)
            self._folder_content.configure(bg=self._folder_bg)
            self._folder_icon.configure(bg=self._folder_bg)
            self._folder_label.configure(bg=self._folder_bg)
        if hasattr(self, '_notes_btn_frame'):
            self._notes_btn_frame.configure(bg=self._notepad_bg)
            self._notes_content.configure(bg=self._notepad_bg)
            self._notes_icon.configure(bg=self._notepad_bg)
            self._notes_label.configure(bg=self._notepad_bg)

    def _update_item_focus(self):
        """Update visual focus indicator for items within panels (darken focused item)."""
        if self.focused_panel == "categories":
            # Categories auto-select, no extra focus needed
            pass

        elif self.focused_panel == "details":
            self._paint_details_focus()

        elif self.focused_panel == "tools":
            # Tools + folder + notes: the focused item shows its hover look
            # plus the keyboard cursor's outline.
            for idx, tool in enumerate(self.tool_buttons):
                if idx == self.tools_focus_index:
                    if hasattr(self, "_scroll_tool_into_view"):
                        self._scroll_tool_into_view(tool["name_chip"])
                    self._show_focus_ring(tool["name_chip"])
                    tool["name_chip"].configure(bg=COLORS["bg_hover"])
                    tool["icon_label"].configure(bg=COLORS["bg_hover"])
                    tool["name_label"].configure(bg=COLORS["bg_hover"])
                    tool["arrow_label"].configure(bg=COLORS["bg_hover"], fg=tool["color"])
                else:
                    tool["name_chip"].configure(bg=COLORS["bg_card"])
                    tool["icon_label"].configure(bg=COLORS["bg_card"])
                    tool["name_label"].configure(bg=COLORS["bg_card"])
                    tool["arrow_label"].configure(bg=COLORS["bg_card"], fg=COLORS["text_secondary"])

            # Folder button highlight
            if hasattr(self, '_folder_btn_frame'):
                if self.tools_focus_index == len(self.tool_buttons):
                    self._show_focus_ring(self._folder_btn_frame)
                    self._folder_btn_frame.configure(bg=self._folder_hover)
                    self._folder_content.configure(bg=self._folder_hover)
                    self._folder_icon.configure(bg=self._folder_hover)
                    self._folder_label.configure(bg=self._folder_hover)
                else:
                    self._folder_btn_frame.configure(bg=self._folder_bg)
                    self._folder_content.configure(bg=self._folder_bg)
                    self._folder_icon.configure(bg=self._folder_bg)
                    self._folder_label.configure(bg=self._folder_bg)

            # Notes button highlight
            if hasattr(self, '_notes_btn_frame'):
                if self.tools_focus_index == len(self.tool_buttons) + 1:
                    self._show_focus_ring(self._notes_btn_frame)
                    self._notes_btn_frame.configure(bg=self._notepad_hover)
                    self._notes_content.configure(bg=self._notepad_hover)
                    self._notes_icon.configure(bg=self._notepad_hover)
                    self._notes_label.configure(bg=self._notepad_hover)
                else:
                    self._notes_btn_frame.configure(bg=self._notepad_bg)
                    self._notes_content.configure(bg=self._notepad_bg)
                    self._notes_icon.configure(bg=self._notepad_bg)
                    self._notes_label.configure(bg=self._notepad_bg)

    def _update_keyboard_hint(self):
        """Update status bar with keyboard hints based on focused panel."""
        hints = {
            "categories": "Arrows: navigate | Shift+Letter: quick select | S: tools | D: tracker",
            "tools": "Up/Down: navigate | Enter: run | G: folder | N: notes | W/S: panels",
            "tracker": "Arrows: navigate | Enter: open | T: list/grid | A: left panel | "
                       "D: side panel | /: search",
            "details": "W/S, Arrows: navigate | Enter: click | A/Esc: back to list",
        }
        if self._active_sandbox() is not None:
            hints["tracker"] = ("Arrows: navigate | Enter: open | T: list/grid | Alt+Up: up | "
                                "Ctrl+E: show in Explorer | A: left panel | /: filter")
        if self._overview_in_front() is not None:
            hints["tracker"] = ("Up/Down: projects | Left/Right: categories | Enter: show in its "
                                "category | F: star | G: folder | D: side panel | A: left panel")
        if self.focused_panel == "details":
            item = self._details_focused_item()
            if item is not None and self._has_binding(item, "<Button-3>"):
                hints["details"] = ("W/S, Arrows: navigate | Enter: click | "
                                    "Shift+Enter: right-click | A/Esc: back to list")
        if hasattr(self, 'header_hint_label'):
            self.header_hint_label.config(text=hints.get(self.focused_panel, ""))

    # ----- Side panel of the right-hand view ("details" focus panel) -----
    #
    # D from the project list (or the Data Manager's map) steps one panel
    # further right, into its side panel. There W/S and Up/Down move between
    # the rows of clickable things, Left/Right between the ones sharing a
    # row (Open Folder | Deck), Enter clicks, Shift+Enter right-clicks (copy
    # path, edit URL), and A or Escape go back to the list.
    #
    # The clickables are found rather than listed: every mapped widget in
    # the panel with a click binding of its own (the flat buttons, path
    # links, chips), minus disabled buttons. So rows that come and go with
    # the selected project are picked up without the panel having to say.
    # A widget with a ``_nav_item`` attribute counts as that one item, and
    # its other clickables (a tool row's gear and out/in switch) are skipped.

    def _details_hosts(self):
        """Every right-hand view that has a keyboard-reachable side panel."""
        hosts = []
        for name in ("project_tracker", "data_apps", "overview"):
            host = getattr(self, name, None)
            if host is not None and hasattr(host, "details_nav_area"):
                hosts.append(host)
        return hosts

    def _details_host(self):
        """The view in front whose side panel D can step into, or None (the
        Sandbox browser, Invoice Manager, a creation form)."""
        if self._active_sandbox() is not None:
            return None
        overview = self._overview_in_front()
        if overview is not None:
            return overview
        data = self._active_data_map()
        if data is not None:
            return data if hasattr(data, "details_nav_area") else None
        showing = getattr(self, "right_panel_showing", None)
        if showing is not None and not showing("tracker"):
            return None
        tracker = getattr(self, "project_tracker", None)
        if tracker is None or not hasattr(tracker, "details_nav_area"):
            return None
        if getattr(tracker, "view_state", "PROJECT_LIST") != "PROJECT_LIST":
            return None
        return tracker

    @staticmethod
    def _has_binding(widget, sequence):
        try:
            return bool(widget.bind(sequence))
        except tk.TclError:
            return False

    def _click_sequence(self, widget):
        """The click event `widget` itself answers to, or None."""
        for sequence in ("<Button-1>", "<ButtonRelease-1>"):
            if self._has_binding(widget, sequence):
                return sequence
        return None

    def _details_rows(self, host=None):
        """The side panel's clickables as rows (top to bottom), each row's
        items left to right. Empty while the panel is folded."""
        host = host if host is not None else self._details_host()
        if host is None or getattr(host, "_details_collapsed", False):
            return []
        area = host.details_nav_area()
        root = area[0] if area else None
        if root is None:
            return []
        found = []

        def walk(widget):
            for child in widget.winfo_children():
                try:
                    if not child.winfo_ismapped():
                        continue
                except tk.TclError:
                    continue
                # A compound row (a tool with its gear and out/in switch)
                # names the one widget the keyboard stops on.
                nav_item = getattr(child, "_nav_item", None)
                if nav_item is not None:
                    found.append(nav_item)
                    continue
                if self._click_sequence(child) is not None:
                    # Take the outermost clickable (an icon button's frame,
                    # not its labels) and skip disabled buttons.
                    if getattr(child, "_state", tk.NORMAL) != tk.DISABLED:
                        found.append(child)
                    continue
                walk(child)

        try:
            walk(root)
            boxes = sorted(((w.winfo_rooty(), w.winfo_rooty() + w.winfo_height(),
                             w.winfo_rootx(), w) for w in found),
                           key=lambda b: (b[0], b[2]))
        except tk.TclError:
            return []
        rows, row_bottom = [], None
        for top, bottom, x, widget in boxes:
            # Items whose vertical extents overlap share a row.
            if rows and top < row_bottom - 2:
                rows[-1].append((x, widget))
                row_bottom = max(row_bottom, bottom)
            else:
                rows.append([(x, widget)])
                row_bottom = bottom
        return [[w for _x, w in sorted(row, key=lambda item: item[0])] for row in rows]

    def _details_clamped(self, rows):
        row, col = getattr(self, "details_focus", (0, 0))
        row = max(0, min(len(rows) - 1, row))
        col = max(0, min(len(rows[row]) - 1, col))
        return row, col

    def _details_focused_item(self):
        rows = self._details_rows()
        if not rows:
            return None
        row, col = self._details_clamped(rows)
        return rows[row][col]

    def _enter_details_panel(self):
        """D from the list: move keyboard focus into its side panel,
        unfolding the panel first. Stays on the list when there is nothing
        in it to select (no project selected)."""
        host = self._details_host()
        if host is None:
            return
        if getattr(host, "_details_collapsed", False):
            toggle = getattr(self, "toggle_details_panel", None) or host.toggle_details_panel
            toggle()
            self.root.update_idletasks()
        if not self._details_rows(host):
            return
        self.focused_panel = "details"
        self.details_focus = (0, 0)
        # Take focus off the list widget, whose own arrow bindings would
        # otherwise move the project selection instead.
        self.root.focus_set()
        self._update_panel_focus()

    def _leave_details_panel(self):
        """A / Escape: back from the side panel to the list."""
        self.focused_panel = "tracker"
        self._update_panel_focus()
        self._focus_tracker_widget()

    def _details_move(self, d_row, d_col):
        rows = self._details_rows()
        if not rows:
            return
        row, col = self._details_clamped(rows)
        if d_row:
            row = max(0, min(len(rows) - 1, row + d_row))
            col = min(col, len(rows[row]) - 1)
        if d_col:
            col = max(0, min(len(rows[row]) - 1, col + d_col))
        self.details_focus = (row, col)
        self._unpaint_details_focus()
        self._paint_details_focus()
        self._update_keyboard_hint()

    def _details_activate(self, secondary=False):
        """Enter: click the focused item; Shift+Enter: right-click it when
        it has a right-click (otherwise a plain click)."""
        item = self._details_focused_item()
        if item is None:
            return
        sequence = self._click_sequence(item)
        if secondary and self._has_binding(item, "<Button-3>"):
            sequence = "<Button-3>"
        self._unpaint_details_focus()
        try:
            item.event_generate(sequence)
        except tk.TclError:
            pass
        # The click may have changed the panel (Archive swaps its buttons,
        # a new selection rebuilds Actions): light what is there now.
        try:
            self.root.after_idle(self._refresh_details_focus)
        except tk.TclError:
            pass

    def _refresh_details_focus(self):
        """Re-light the side panel's focused item after the panel changed
        (another project selected, panel folded, right-hand view swapped).
        Falls back to the list when the side panel can't hold focus now."""
        if self.focused_panel != "details":
            return
        if not self._details_rows():
            self._leave_details_panel()
            return
        self._unpaint_details_focus()
        self._paint_details_focus()
        self._update_keyboard_hint()

    def _paint_details_focus(self):
        """Light the focused item: its hover look plus the keyboard cursor's
        outline (shared_selection_style.FocusRing)."""
        if self.focused_panel != "details":
            return
        host = self._details_host()
        rows = self._details_rows(host)
        if not rows:
            return
        row, col = self._details_clamped(rows)
        self.details_focus = (row, col)
        item = rows[row][col]
        try:
            item.event_generate("<Enter>")
        except tk.TclError:
            return
        self._show_focus_ring(item)
        self.__dict__["_details_lit"] = item
        area = host.details_nav_area()
        if area and len(area) == 3 and area[1] is not None:
            self._scroll_details_into_view(area[1], area[2], item)

    def _unpaint_details_focus(self):
        lit = self.__dict__.pop("_details_lit", None)
        if lit is None:
            return
        self._focus_ring().hide()
        try:
            lit.event_generate("<Leave>")
        except tk.TclError:
            pass  # already destroyed with a rebuilt panel

    @staticmethod
    def _scroll_details_into_view(canvas, inner, widget):
        """Scroll the side panel just enough to show `widget`."""
        try:
            total = inner.winfo_height()
            view = canvas.winfo_height()
            if total <= view or total <= 1:
                return
            top = widget.winfo_rooty() - inner.winfo_rooty()
            bottom = top + widget.winfo_height()
            first = canvas.canvasy(0)
            if top < first:
                canvas.yview_moveto(top / total)
            elif bottom > first + view:
                canvas.yview_moveto((bottom - view) / total)
        except tk.TclError:
            pass
