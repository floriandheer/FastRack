"""
UI Hub Sidebar - category and operation buttons, the scope filter and what selecting them does.
"""

import tkinter as tk
from tkinter import font

from ui_theme import COLORS, CATEGORY_COLORS, refresh_category_colors
from ui_pipeline_categories import CREATIVE_CATEGORIES, PIPELINE_CATEGORIES, refresh_category_labels
import pipeline_layout
from pipeline_categories import apply_label_overrides
from category_settings import has_settings as has_category_settings
from ui_session_state import CHANGE_CATEGORIES, CHANGE_SCOPES, CHANGE_PROJECT
from ui_project_filters import event_has_shift


class HubSidebarMixin:
    """Sidebar buttons, their layout, and applying the selected categories and scopes."""

    def _create_category_button(self, parent, category_key, category_data):
        """Create a square category selection button."""
        color = CATEGORY_COLORS.get(category_key, COLORS["accent"])
        icon = category_data.get("icon", "")
        name = category_data.get("name", category_key)

        shortcut = self.CATEGORY_SHORTCUTS.get(category_key, "")

        # Button container (square)
        btn_size = 115
        btn_frame = tk.Frame(
            parent,
            bg=COLORS["bg_secondary"],
            width=btn_size,
            height=btn_size,
            cursor="hand2"
        )
        btn_frame.pack_propagate(False)

        # Content
        content = tk.Frame(btn_frame, bg=COLORS["bg_secondary"])
        content.place(relx=0.5, rely=0.5, anchor="center")

        # Icon
        icon_label = tk.Label(
            content,
            text=icon,
            font=font.Font(family="Segoe UI Emoji", size=24),
            fg=color,
            bg=COLORS["bg_secondary"]
        )
        icon_label.pack()

        # Name
        name_label = tk.Label(
            content,
            text=name,
            font=font.Font(family="Segoe UI", size=10, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_secondary"]
        )
        name_label.pack(pady=(5, 0))

        # Store references
        self.category_buttons[category_key] = {
            "frame": btn_frame,
            "content": content,
            "icon": icon_label,
            "name": name_label,
            "color": color
        }

        # Hover and click effects
        def on_enter(e):
            if category_key not in self.selected_categories:
                btn_frame.configure(bg=COLORS["bg_hover"])
                content.configure(bg=COLORS["bg_hover"])
                icon_label.configure(bg=COLORS["bg_hover"], fg=color)
                name_label.configure(bg=COLORS["bg_hover"])
            # Show shortcut hint
            if shortcut and hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text=f"Shortcut: {shortcut}")

        def on_leave(e):
            if category_key not in self.selected_categories:
                btn_frame.configure(bg=COLORS["bg_secondary"])
                content.configure(bg=COLORS["bg_secondary"])
                icon_label.configure(bg=COLORS["bg_secondary"], fg=color)
                name_label.configure(bg=COLORS["bg_secondary"])
            # Clear shortcut hint
            if hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text="")

        def on_click(e):
            # Shift+click: toggle this category in the selection.
            # Plain click: collapse the selection to just this one.
            self.session.toggle_category(category_key, additive=event_has_shift(e))

        def on_right_click(e):
            self.open_category_settings(category_key)

        for widget in [btn_frame, content, icon_label, name_label]:
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)
            widget.bind("<Button-1>", on_click)
            if has_category_settings(category_key):
                widget.bind("<Button-3>", on_right_click)

        return btn_frame

    def _create_banner_button(self, parent, category_key, category_data):
        """Create a wide, short banner button (the "banner" style; the
        Sandbox ships with it).

        Unlike _create_category_button's square icon-over-name layout (which
        needs ~70px of vertical room), this lays icon and name out side by
        side on one line so it comfortably fits at half that height.
        """
        color = CATEGORY_COLORS.get(category_key, COLORS["accent"])
        icon = category_data.get("icon", "")
        name = category_data.get("name", category_key)

        btn_frame = tk.Frame(parent, bg=COLORS["bg_secondary"], height=58, cursor="hand2")
        btn_frame.pack_propagate(False)

        content = tk.Frame(btn_frame, bg=COLORS["bg_secondary"])
        content.place(relx=0.5, rely=0.5, anchor="center")

        icon_label = tk.Label(
            content,
            text=icon,
            font=font.Font(family="Segoe UI Emoji", size=18),
            fg=color,
            bg=COLORS["bg_secondary"]
        )
        icon_label.pack(side=tk.LEFT)

        name_label = tk.Label(
            content,
            text=name.upper(),
            font=font.Font(family="Segoe UI", size=12, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_secondary"]
        )
        name_label.pack(side=tk.LEFT, padx=(10, 0))

        self.category_buttons[category_key] = {
            "frame": btn_frame,
            "content": content,
            "icon": icon_label,
            "name": name_label,
            "color": color
        }

        shortcut = self.CATEGORY_SHORTCUTS.get(category_key, "")

        def on_enter(e):
            if category_key not in self.selected_categories:
                btn_frame.configure(bg=COLORS["bg_hover"])
                content.configure(bg=COLORS["bg_hover"])
                icon_label.configure(bg=COLORS["bg_hover"], fg=color)
                name_label.configure(bg=COLORS["bg_hover"])
            if shortcut and hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text=f"Shortcut: {shortcut}")

        def on_leave(e):
            if category_key not in self.selected_categories:
                btn_frame.configure(bg=COLORS["bg_secondary"])
                content.configure(bg=COLORS["bg_secondary"])
                icon_label.configure(bg=COLORS["bg_secondary"], fg=color)
                name_label.configure(bg=COLORS["bg_secondary"])
            if hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text="")

        def on_click(e):
            self.session.toggle_category(category_key, additive=event_has_shift(e))

        def on_right_click(e):
            self.open_category_settings(category_key)

        for widget in [btn_frame, content, icon_label, name_label]:
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)
            widget.bind("<Button-1>", on_click)
            if has_category_settings(category_key):
                widget.bind("<Button-3>", on_right_click)

        return btn_frame

    # ------------------------------------------------------------------
    # Sidebar layout (Rack Settings > Pipeline)
    # ------------------------------------------------------------------

    CATEGORY_SHORTCUTS = {
        "VISUAL": "Shift+V",
        "REALTIME": "Shift+R",
        "AUDIO": "Shift+A",
        "PHYSICAL": "Shift+P",
        "PHOTO": "Shift+H",
        "WEB": "Shift+W",
        "BUSINESS": "Shift+B",
        "DATA": "Shift+D",
        "OVERVIEW": "Shift+O",
    }

    def _load_sidebar_layout(self):
        """Take the section order and button styles from the current
        pipeline layout (menu keys are the UPPER-cased category keys)."""
        layout = pipeline_layout.current_layout()
        self._sidebar_layout = layout

        def menu_keys(section_key):
            return [k.upper() for k in pipeline_layout.section_items(layout, section_key)
                    if k.upper() in PIPELINE_CATEGORIES]

        self.CATEGORY_ORDER = menu_keys("categories")
        self.OPERATIONS_ORDER = menu_keys("operations")
        self._banner_keys = {
            k.upper() for s in layout["sections"] for k in s["items"]
            if pipeline_layout.item_style(layout, k) == pipeline_layout.STYLE_BANNER}

    def _section_heading(self, section_key):
        return pipeline_layout.section_title(self._sidebar_layout, section_key).upper()

    def _fallback_category(self):
        """What to select when nothing (valid) is: the first-run default if
        it is on the sidebar, else the first item there."""
        order = self.NAV_ORDER
        return self.DEFAULT_CATEGORY if self.DEFAULT_CATEGORY in order else order[0]

    def _populate_selection_grids(self):
        """(Re)build the buttons of both sidebar sections: tiles two per
        row, banners on a row of their own (same rows as the arrow keys
        use, see _category_grid_rows). An empty section hides."""
        self.category_buttons = {}
        for grid, order in ((self.cat_grid, self.CATEGORY_ORDER),
                            (self.ops_grid, self.OPERATIONS_ORDER)):
            for child in grid.winfo_children():
                child.destroy()
            rows = pipeline_layout.grid_rows(order, self._is_banner)
            for r, indices in enumerate(rows):
                for c, i in enumerate(indices):
                    key = order[i]
                    data = PIPELINE_CATEGORIES[key]
                    if self._is_banner(key):
                        btn = self._create_banner_button(grid, key, data)
                        btn.grid(row=r, column=0, columnspan=2, padx=4, pady=4, sticky="nsew")
                    else:
                        btn = self._create_category_button(grid, key, data)
                        btn.grid(row=r, column=c, padx=4, pady=4, sticky="nsew")
        # An empty section takes no room (its title would head nothing).
        if self.CATEGORY_ORDER:
            if not self.categories_section.winfo_ismapped():
                self.categories_section.pack(fill=tk.X, before=self.operations_section)
        else:
            self.categories_section.pack_forget()
        if self.OPERATIONS_ORDER:
            pad = (24, 0) if self.CATEGORY_ORDER else (0, 0)
            self.operations_section.pack(fill=tk.X, pady=pad)
        else:
            self.operations_section.pack_forget()
        self.cat_header.config(text=self._section_heading("categories")
                               if self.CATEGORY_ORDER else self._section_heading("operations"))
        self.ops_header.config(text=self._section_heading("operations"))
        # With Categories empty the fixed top title stands for Operations,
        # so don't repeat it inside the section.
        if self.CATEGORY_ORDER:
            if not self.ops_header.winfo_manager():
                self.ops_header.pack(anchor="w", before=self.ops_grid,
                                     padx=(self.LEFT_CONTENT_INSET - self.LEFT_SECTION_PADX, 0),
                                     pady=(0, self.LEFT_HEADER_GAP))
        else:
            self.ops_header.pack_forget()

    def apply_pipeline_layout(self):
        """Rack Settings > Pipeline was saved: show the new names, icons,
        colours, order and styles right away."""
        layout = pipeline_layout.reload_current()
        apply_label_overrides(pipeline_layout.label_overrides(layout))
        refresh_category_colors()
        refresh_category_labels()
        self._load_sidebar_layout()
        self._populate_selection_grids()
        # Tool pages carry category names/icons; rebuild them on next view.
        self._clear_tools_pages()
        order = self.NAV_ORDER
        kept = [k for k in self.selected_categories if k in order] or [self._fallback_category()]
        if kept != list(self.selected_categories):
            self.session.set_categories(kept)
        self._sync_focus_to_selection()
        self._apply_categories()
        self._flush_category_apply()
        self._update_panel_focus()

    @property
    def primary_category(self):
        """The last-clicked category in the selection, or None."""
        return self.selected_categories[-1] if self.selected_categories else None

    def _select_category(self, category_key):
        """Select a single category (collapse multi-selection to just this one)."""
        self.session.set_categories([category_key])

    def _on_session_change(self, change):
        """Shared-state listener. Sync cached views and re-render."""
        if change == CHANGE_CATEGORIES:
            self.selected_categories = list(self.session.categories)
            self._sync_focus_to_selection()   # e.g. a click: arrows continue from there
            self._apply_categories()
        elif change == CHANGE_SCOPES:
            self.current_scopes = set(self.session.scopes)
            self._apply_scopes()
        elif change == CHANGE_PROJECT:
            self._update_business_context()

    def _apply_categories(self):
        """Push the current category selection to the UI (buttons, tools, tracker)."""
        # Update button styles for every category.
        for key, btn_info in self.category_buttons.items():
            color = btn_info["color"]
            if key in self.selected_categories:
                btn_info["frame"].configure(bg=color)
                btn_info["content"].configure(bg=color)
                btn_info["icon"].configure(bg=color, fg="#ffffff")
                btn_info["name"].configure(bg=color, fg="#ffffff")
            else:
                btn_info["frame"].configure(bg=COLORS["bg_secondary"])
                btn_info["content"].configure(bg=COLORS["bg_secondary"])
                btn_info["icon"].configure(bg=COLORS["bg_secondary"], fg=color)
                btn_info["name"].configure(bg=COLORS["bg_secondary"], fg=COLORS["text_primary"])

        # Everything below is expensive (rebuilds the tool rows, writes the
        # config, swaps the right panel). Run it once after input pauses so
        # rapid WASD/arrow presses only pay for the final category.
        job = getattr(self, "_category_apply_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
        self._category_apply_job = self.root.after(30, self._run_category_apply)

    def _run_category_apply(self):
        self._category_apply_job = None
        self._apply_categories_heavy()

    def _flush_category_apply(self):
        """Run a pending deferred category update right now."""
        job = getattr(self, "_category_apply_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
            self._run_category_apply()

    def _apply_categories_heavy(self):
        # Update tools panel with every selected category.
        self._update_tools_panel(self.selected_categories)

        # Persist selection.
        self.config_manager.config["last_selected_category"] = self.primary_category
        self.config_manager.config["last_selected_categories"] = list(self.selected_categories)
        self.config_manager._save_config()

        # Swap the right panel between Project Tracker (creative
        # categories), Invoice Manager (Business), and the Sandbox
        # Browser (Sandbox). When the selection is operations-only with
        # none of those, everything hides.
        if hasattr(self, 'project_tracker') and self.project_tracker:
            creative_selected = [k for k in self.selected_categories if k in CREATIVE_CATEGORIES]
            business_selected = "BUSINESS" in self.selected_categories
            sandbox_selected = "SANDBOX" in self.selected_categories
            if creative_selected:
                # Creative wins when both creative + business are picked —
                # the tracker is the everyday view; users can still hit
                # the Business button alone to flip to invoices.
                self._show_tracker_panel()
                category_names = [
                    CREATIVE_CATEGORIES.get(k, {}).get("category_key", k) for k in creative_selected
                ]
                if hasattr(self.project_tracker, 'set_categories'):
                    self.project_tracker.set_categories(category_names)
            elif business_selected:
                self._show_invoice_manager_panel()
            elif sandbox_selected:
                self._show_sandbox_browser_panel()
            elif "DATA" in self.selected_categories:
                self._show_data_apps_panel()
            elif "OVERVIEW" in self.selected_categories:
                self._show_overview_panel()
            else:
                self._hide_right_panels()

        # The right-hand panel may have just changed (tracker/sandbox/invoices);
        # keep the keyboard-focus indicator in step with it.
        self._update_panel_indicator()

    def _set_scope(self, scope: str):
        """Keyboard/shortcut entry point: select a single scope."""
        self.session.set_scopes({scope})

    def _apply_scopes(self):
        """Update scope UI and persist. The tracker subscribes to the same
        session and updates itself; no direct push needed."""
        self._update_scope_button_styles()

        # Persist centrally.
        self.config_manager.config["filter_scopes"] = sorted(self.current_scopes)
        self.config_manager._save_config()

        # Update folder path based on new scope (if a category is selected)
        if hasattr(self, '_folder_category') and self._folder_category:
            self._update_notes_button(self._folder_category)

    def _update_scope_button_styles(self):
        """Update scope button visual states based on current selection."""
        if not hasattr(self, 'scope_buttons'):
            return
        for value, btn in self.scope_buttons.items():
            if value in self.current_scopes:
                # Selected state - highlighted
                btn.configure(bg=COLORS["accent"], fg="white")
            else:
                # Unselected state
                btn.configure(bg=COLORS["bg_secondary"], fg="white")
