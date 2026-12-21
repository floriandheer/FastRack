"""Project Explorer list view, column sorting and the list/grid view switch."""
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from typing import Dict

import project_focus
from shared_color_button import make_toggle_button
from shared_scrollbar_style import apply_clean_scrollbars
from shared_selection_style import style_treeview_selection


class ProjectListMixin:
    """Render the tracker rows in the Treeview. The grid shows the same rows."""

    LIST_COLUMNS = ("date", "client", "project")

    def _init_list(self):
        self.tree_item_to_project = {}  # Map tree items to project data

        # Column sorting and ordering (load from settings)
        self.sort_column = self.settings.get("sort_column", "date")
        self.sort_reverse = self.settings.get("sort_reverse", True)  # True = descending (newest first)
        self.column_order = self.settings.get("column_order", ["date", "client", "project"])

        # Column drag state
        self._drag_column = None
        self._drag_start_x = None

    # ---- list / grid switch ---------------------------------------------------

    def _build_view_toggle(self, list_header):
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

    def _paint_view_buttons(self, view):
        """Active view's icon white on the accent bg, the other one muted
        (the toggle's selectcolor only swaps bg)."""
        if hasattr(self, "_view_mode_buttons"):
            for mode, btn in self._view_mode_buttons.items():
                btn.configure(fg="white" if mode == view else "#8b949e")

    def _pack_view(self, view):
        """Show the list or the grid, with its own size slider."""
        if view == "list":
            self.grid_frame.pack_forget()
            self.grid_scale_frame.pack_forget()
            self.list_frame.pack(fill=tk.BOTH, expand=True)
            self.list_scale_frame.pack(side=tk.RIGHT, padx=(10, 2))
        else:
            self.list_frame.pack_forget()
            self.list_scale_frame.pack_forget()
            self.grid_frame.pack(fill=tk.BOTH, expand=True)
            self.grid_scale_frame.pack(side=tk.RIGHT, padx=(10, 2))

    def _switch_view(self):
        """Switch between list and grid view."""
        view = self.view_mode.get()

        # Save view mode preference
        self.settings.set("view_mode", view)

        # Refresh button fg so the active view's icon is white on the accent
        # bg while the inactive one stays muted (selectcolor only swaps bg).
        self._paint_view_buttons(view)

        self._update_fab_visibility()

        self._pack_view(view)
        if view == "list":
            self.project_tree.focus_set()
            # Restore selection from selected_project
            if self.selected_project:
                for item_id, project in self.tree_item_to_project.items():
                    if project.get("id") == self.selected_project.get("id"):
                        self.project_tree.selection_set(item_id)
                        self.project_tree.see(item_id)
                        break
        else:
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

    def _toggle_view_mode(self):
        """Flip between list and grid view (bound to T)."""
        new_view = "grid" if self.view_mode.get() == "list" else "list"
        self.view_mode.set(new_view)
        self._switch_view()

    # ---- the list --------------------------------------------------------------

    def _build_list_scale(self, list_header):
        # Separate scale sliders for list and grid views
        self.list_scale_value = tk.IntVar(value=100)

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

    def _build_list(self):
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
            columns=self.LIST_COLUMNS,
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
        for col in self.LIST_COLUMNS:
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

    def _render_list_rows(self, projects):
        """Show `projects` in the tree, reusing its rows.

        Keep the tree available for cross-view selection and keyboard commands.
        Snapshot displayed values since the database mutates project dicts in place.
        """
        tree = self.project_tree
        items = list(self.tree_item_to_project)
        previous = getattr(self, "_list_rows", {})
        current = {}
        mapping = {}
        selection = tree.selection()
        if selection:
            tree.selection_remove(*selection)
        if len(items) > len(projects):
            tree.delete(*items[len(projects):])
        for index, project in enumerate(projects):
            tag = project.get("status")
            if project.get("metadata", {}).get("is_sandbox"):
                tag = "sandbox_archived" if tag == "archived" else "sandbox"
            values = (project.get("date_created", ""), project.get("client_name", ""),
                      self._list_name(project))
            if index < len(items):
                item = items[index]
                if previous.get(item) != (values, tag):
                    tree.item(item, values=values, tags=(tag,))
            else:
                item = tree.insert("", tk.END, values=values, tags=(tag,))
            current[item] = (values, tag)
            mapping[item] = project
        self._list_rows = current
        self.tree_item_to_project = mapping

    @staticmethod
    def _list_name(project: Dict) -> str:
        name = project.get("project_name", "")
        return f"\u2605 {name}" if project_focus.is_starred(project) else name

    def _redraw_list_names(self, ids):
        """Redraw the Project column of the listed projects in `ids` (their
        star changed). The rows shown are the store's own dicts."""
        for item, project in self.tree_item_to_project.items():
            if project.get("id") in ids:
                values = list(self.project_tree.item(item, "values"))
                if len(values) == 3:
                    values[2] = self._list_name(project)
                    self.project_tree.item(item, values=values)
                    self._list_rows.pop(item, None)

    def _apply_list_scale(self, value):
        """Row height and font size for a list size of `value` percent."""
        scale = value / 100.0  # Convert to multiplier (0.5 - 1.5)
        new_row_height = int(self.base_row_height * scale)
        new_font_size = max(7, int(self.base_list_font_size * scale))
        self.tree_style.configure("Dark.Treeview", rowheight=new_row_height,
                                  font=("Arial", new_font_size))

    def _on_list_scale_changed(self, value):
        """Handle list scale slider change - update row height and font size."""
        self._apply_list_scale(int(value))
        # Save scale preference
        self.settings.set("list_scale", int(value))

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

    # ---- columns: sort by clicking a header, reorder by dragging it ----------

    def _get_column_header(self, col: str) -> str:
        """Get column header text with sort indicator if applicable."""
        name = self.column_names.get(col, col)
        if col == self.sort_column:
            indicator = " ▼" if self.sort_reverse else " ▲"
            return name + indicator
        return name

    def _update_column_headers(self):
        """Update all column headers to reflect current sort state."""
        for col in self.LIST_COLUMNS:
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
