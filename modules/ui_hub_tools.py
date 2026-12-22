"""
UI Hub Tools - the Tools list for the selected categories.
"""

import importlib
import tkinter as tk
from tkinter import font

from ui_theme import COLORS, CATEGORY_COLORS
from ui_pipeline_categories import PIPELINE_CATEGORIES
from shared_logging import get_logger

logger = get_logger("pipeline")


class HubToolsMixin:
    """Tools pages, tool buttons and mode switches."""

    # How many tools pages (one per category selection) stay built. Switching
    # back to a cached page only re-packs one frame instead of destroying and
    # recreating every row (~100 ms per switch on Windows, where each widget
    # is a native window).
    TOOLS_PAGE_CACHE_SIZE = 12

    def _update_tools_panel(self, category_keys):
        """Update the tools panel to show tools for all selected categories.

        Accepts a list of category keys (ordered; last entry is the primary
        category that drives the notes/folder buttons). For backward compat,
        a single string is also accepted.
        """
        if isinstance(category_keys, str):
            category_keys = [category_keys]

        self.tools_focus_index = 0

        valid_keys = [k for k in category_keys if k in PIPELINE_CATEGORIES]
        if not valid_keys:
            self.tool_buttons = []
            self._show_tools_page(None)
            self.category_panel_outer.pack_forget()
            return

        # Show the category panel in the left panel (full height)
        # Box edges on the content edge, in line with the buttons above
        self.category_panel_outer.pack(fill=tk.BOTH, expand=True,
                                       padx=self.LEFT_CONTENT_INSET, pady=(15, 15))

        key = tuple(valid_keys)
        if len(key) == 1:
            self._finish_pending_preload(("tools", key[0]))
        page = self._tools_pages.pop(key, None)
        if page is None:
            page = self._build_tools_page(valid_keys)
        else:
            # A Traktor tool's out/in mode (or its lock) can be changed from
            # the tool's own window while this page was hidden.
            for tool in page["tools"]:
                if tool.get("refresh_mode"):
                    tool["refresh_mode"]()
        self._tools_pages[key] = page  # most recently used goes last
        while len(self._tools_pages) > self.TOOLS_PAGE_CACHE_SIZE:
            _old_key, old = self._tools_pages.popitem(last=False)
            old["frame"].destroy()

        self._show_tools_page(page)
        self.tool_buttons = page["tools"]
        self.tools_scroll.canvas.yview_moveto(0)
        # If the whole panel scrolls, bring the new tools into view.
        self._reveal_tools()

        # Notes/folder buttons target the primary (last-clicked) category only.
        primary = valid_keys[-1]
        if primary in ("DATA", "OVERVIEW"):
            self.notes_button_container.pack_forget()
        else:
            # Packed before the tools list so it keeps its space when the
            # list has to shrink and scroll.
            self.notes_button_container.pack(fill=tk.X, side=tk.BOTTOM, padx=10, pady=(5, 10),
                                             before=self.tools_section)
            self._update_notes_button(primary)

    def _show_tools_page(self, page):
        """Swap the visible tools page (None hides the current one)."""
        current = self._tools_page
        if current is page:
            return
        if current is not None and current["frame"].winfo_exists():
            current["frame"].pack_forget()
        if page is not None:
            page["frame"].pack(fill=tk.X)
        self._tools_page = page

    def _clear_tools_pages(self):
        """Drop every cached tools page (tool definitions or settings changed);
        the current selection is rebuilt from scratch."""
        self._cancel_pending_tools_preload()
        for page in self._tools_pages.values():
            page["frame"].destroy()
        self._tools_pages.clear()
        self._tools_page = None
        self.tool_buttons = []
        if getattr(self, "selected_categories", None):
            self._update_tools_panel(self.selected_categories)

    def _build_tools_page(self, valid_keys):
        """Build the tool rows for one category selection into a new frame.
        Returns {"frame": frame, "tools": [tool_button dicts]}."""
        return self._run_to_end(self._tools_page_builder(valid_keys))

    def _tools_page_builder(self, valid_keys):
        """_build_tools_page in slices: a generator that yields after each
        tool row and returns the page. If it is closed part-way, the
        half-built frame is destroyed."""
        frame = tk.Frame(self.tools_container, bg=COLORS["bg_secondary"])
        page = {"frame": frame, "tools": []}
        steps = self._fill_tools_page_steps(frame, valid_keys)
        finished = False
        try:
            while True:
                saved_tools, self.tool_buttons = self.tool_buttons, page["tools"]
                try:
                    more = next(steps, StopIteration) is not StopIteration
                finally:
                    self.tool_buttons = saved_tools
                if not more:
                    finished = True
                    return page
                yield
        finally:
            if not finished:
                frame.destroy()

    def _fill_tools_page(self, parent, valid_keys):
        for _ in self._fill_tools_page_steps(parent, valid_keys):
            pass

    def _fill_tools_page_steps(self, parent, valid_keys):
        # Collect tools from every selected category. Each tool is tagged with
        # its source category so it keeps the right color accent. Project-
        # context scripts are surfaced in the project detail Actions section
        # instead, so skip them here.
        all_tools = []
        for category_key in valid_keys:
            category_data = PIPELINE_CATEGORIES[category_key]

            scripts = category_data.get("scripts", {})
            for script_key, script_data in scripts.items():
                if script_data.get("context") == "project":
                    continue
                if script_data.get("show_in_tools") is False:
                    continue
                all_tools.append((category_key, script_key, None, script_data))

            subcategories = category_data.get("subcategories", {})
            for subcat_key, subcat_data in subcategories.items():
                subcat_scripts = subcat_data.get("scripts", {})
                for script_key, script_data in subcat_scripts.items():
                    if script_data.get("context") == "project":
                        continue
                    if script_data.get("show_in_tools") is False:
                        continue
                    all_tools.append((category_key, script_key, subcat_key, script_data))

        if not all_tools:
            placeholder = tk.Label(
                parent,
                text="No tools available\nfor this category",
                font=font.Font(family="Segoe UI", size=10),
                fg=COLORS["text_secondary"],
                bg=COLORS["bg_card"],
                justify="center"
            )
            placeholder.pack(expand=True)
            return

        # Sort by priority within category, then keep categories in selection order.
        cat_order = {k: i for i, k in enumerate(valid_keys)}
        # Subcategories flagged tools_header (e.g. Business > Inventory)
        # sort after the category's other tools, grouped under a header.
        def headed_group(t):
            if not t[2]:
                return ""
            sub = PIPELINE_CATEGORIES[t[0]]["subcategories"].get(t[2], {})
            return t[2] if sub.get("tools_header") else ""

        all_tools.sort(key=lambda t: (
            cat_order[t[0]],
            headed_group(t),
            self._get_script_priority(t[1], t[3].get("name", ""))
        ))

        current_group = None
        for category_key, script_key, subcat_key, script_data in all_tools:
            group = (category_key, headed_group((category_key, script_key, subcat_key)))
            if group[1] and group != current_group:
                sub = PIPELINE_CATEGORIES[category_key]["subcategories"][group[1]]
                tk.Label(
                    parent,
                    text=f"{sub.get('icon', '')} {sub.get('name', group[1])}".strip().upper(),
                    font=font.Font(family="Segoe UI", size=8, weight="bold"),
                    fg=COLORS["text_secondary"],
                    bg=COLORS["bg_secondary"],
                    anchor="w",
                ).pack(fill=tk.X, pady=(8, 2))
            current_group = group
            self._create_tool_button(
                parent,
                category_key,
                script_key,
                subcat_key,
                script_data
            )
            yield

    def _get_traktor_mode(self, module_name):
        """Which mode (export/import) direct-run will replay for a Traktor
        sync tool (Traktor Music, Playlist or Drive Sync) - read straight
        from that script's own saved settings."""
        if not module_name:
            # _compute_sidebar_width()'s probe rows pass no module - they're
            # only measuring chrome width and are never shown or clicked.
            return "export"
        try:
            module = importlib.import_module(module_name)
            mode = module.ConfigManager().settings.last_mode
            return "import" if mode == "import" else "export"
        except Exception as e:
            logger.warning(f"Could not read {module_name} mode: {e}")
            return "export"

    def _is_mode_locked(self, module_name):
        """True when the tool's own settings lock its out/in switch."""
        if not module_name:
            return False
        try:
            module = importlib.import_module(module_name)
            return bool(getattr(module.ConfigManager().settings, "mode_locked", False))
        except Exception as e:
            logger.warning(f"Could not read {module_name} mode lock: {e}")
            return False

    def _set_traktor_mode(self, module_name, mode):
        """Save the mode; False if the tool has it locked (or saving failed)."""
        if not module_name or self._is_mode_locked(module_name):
            return False
        try:
            module = importlib.import_module(module_name)
            module.ConfigManager().update_settings(last_mode=mode)
            return True
        except Exception as e:
            logger.warning(f"Could not save {module_name} mode: {e}")
            return False

    def _create_mode_switch(self, parent, module_name):
        """Two stacked half-height segments acting as a single switch (only
        one selected at a time) - lets you pick which mode a Traktor sync
        tool's direct-run will replay (out=export, in=import) without
        opening the full tool. Each option keeps a consistent color
        (out=green, in=red) whether selected or not, so the two stay
        identifiable at a glance."""
        switch_font = font.Font(family="Segoe UI", size=8)
        out_color, in_color = COLORS["success"], COLORS["error"]

        switch_frame = tk.Frame(
            parent, bg=COLORS["bg_card"], cursor="hand2",
            highlightthickness=1, highlightbackground=COLORS["border"], highlightcolor=COLORS["border"]
        )
        switch_frame.pack(side=tk.LEFT, fill=tk.Y)

        out_label = tk.Label(switch_frame, text="out", font=switch_font)
        out_label.pack(fill=tk.BOTH, expand=True, padx=8, pady=(4, 1))
        in_label = tk.Label(switch_frame, text="in", font=switch_font)
        in_label.pack(fill=tk.BOTH, expand=True, padx=8, pady=(1, 4))

        def refresh(mode):
            # A locked tool keeps its mode: the option that isn't selected is greyed out.
            locked = self._is_mode_locked(module_name)
            idle_fg = "#484f58" if locked else COLORS["text_primary"]  # dim grey, still readable on the card
            cursor = "arrow" if locked else "hand2"
            for widget in (switch_frame, out_label, in_label):
                widget.configure(cursor=cursor)
            if mode == "export":
                out_label.configure(bg=out_color, fg=COLORS["bg_primary"])
                in_label.configure(bg=COLORS["bg_card"], fg=idle_fg)
            else:
                out_label.configure(bg=COLORS["bg_card"], fg=idle_fg)
                in_label.configure(bg=in_color, fg=COLORS["bg_primary"])

        def flash_locked():
            switch_frame.configure(highlightbackground=COLORS["error"], highlightcolor=COLORS["error"],
                                   highlightthickness=2)
            switch_frame.after(700, lambda: switch_frame.configure(
                highlightbackground=COLORS["border"], highlightcolor=COLORS["border"], highlightthickness=1))

        def select(mode):
            # A locked tool keeps its saved mode (untick "lock out/in" in the tool's header to change it).
            if self._is_mode_locked(module_name):
                flash_locked()
                logger.info(f"Mode switch {module_name}: click '{mode}' refused - mode is locked")
            else:
                saved = self._set_traktor_mode(module_name, mode)
                logger.info(f"Mode switch {module_name}: click '{mode}' -> saved={saved}, "
                            f"now '{self._get_traktor_mode(module_name)}'")
            refresh(self._get_traktor_mode(module_name))

        refresh(self._get_traktor_mode(module_name))
        out_label.bind("<Button-1>", lambda e: select("export"))
        in_label.bind("<Button-1>", lambda e: select("import"))
        return lambda: refresh(self._get_traktor_mode(module_name))

    def _create_tool_button(self, parent, category_key, script_key, subcat_key, script_data):
        """Create a professional tool button: an optional settings-gear chip
        (for tools that can run directly from this row) followed by a
        name/arrow chip that fills the rest of the row."""
        color = CATEGORY_COLORS.get(category_key, COLORS["accent"])
        icon = script_data.get("icon", "")
        name = script_data.get("name", script_key)
        has_gear = bool(script_data.get("direct_run"))

        # Fonts are cached: creating new Font objects per row on every
        # category switch is slow and leaks Tk font handles.
        if not hasattr(self, "_tool_icon_font"):
            self._tool_icon_font = font.Font(family="Segoe UI Emoji", size=14)
            self._tool_name_font = font.Font(family="Segoe UI", size=10)
        icon_font = self._tool_icon_font
        name_font = self._tool_name_font

        # Row frame with left color accent
        btn_frame = tk.Frame(parent, bg=COLORS["bg_secondary"], cursor="hand2")
        btn_frame.pack(fill=tk.X, pady=3)

        accent_bar = tk.Frame(btn_frame, bg=color, width=4)
        accent_bar.pack(side=tk.LEFT, fill=tk.Y)

        content = tk.Frame(btn_frame, bg=COLORS["bg_secondary"])
        content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=12, pady=10)

        gear_chip = None
        gear_label = None
        if has_gear:
            gear_chip = tk.Frame(
                content, bg=COLORS["bg_card"], cursor="hand2",
                highlightthickness=1, highlightbackground=COLORS["border"], highlightcolor=COLORS["border"]
            )
            gear_chip.pack(side=tk.LEFT, fill=tk.Y)
            gear_label = tk.Label(gear_chip, text="⚙️", font=icon_font, fg=COLORS["text_secondary"], bg=COLORS["bg_card"])
            gear_label.pack(padx=10, pady=6, fill=tk.Y, expand=True)

            spacer = tk.Frame(content, bg=COLORS["bg_secondary"], width=8)
            spacer.pack(side=tk.LEFT, fill=tk.Y)

        refresh_mode = None
        if script_data.get("mode_switch"):
            refresh_mode = self._create_mode_switch(content, script_data.get("module", ""))

            spacer2 = tk.Frame(content, bg=COLORS["bg_secondary"], width=8)
            spacer2.pack(side=tk.LEFT, fill=tk.Y)

        # Name/arrow chip - fills the remaining width of the row
        name_chip = tk.Frame(
            content, bg=COLORS["bg_card"], cursor="hand2",
            highlightthickness=1, highlightbackground=COLORS["border"], highlightcolor=COLORS["border"]
        )
        name_chip.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        icon_label = tk.Label(name_chip, text=icon, font=icon_font, fg=color, bg=COLORS["bg_card"])
        icon_label.pack(side=tk.LEFT, padx=(10, 0), pady=6)

        name_label = tk.Label(name_chip, text=name, font=name_font, fg=COLORS["text_primary"], bg=COLORS["bg_card"], anchor="w")
        name_label.pack(side=tk.LEFT, padx=(8, 0), pady=6, fill=tk.X, expand=True)

        arrow_label = tk.Label(name_chip, text=">", font=name_font, fg=COLORS["text_secondary"], bg=COLORS["bg_card"])
        arrow_label.pack(side=tk.RIGHT, padx=(0, 10), pady=6)

        # Hover effects - each chip highlights independently, since they
        # trigger different actions (gear opens settings, name runs directly)
        def on_gear_enter(e):
            gear_chip.configure(bg=COLORS["bg_hover"])
            gear_label.configure(bg=COLORS["bg_hover"], fg=color)

        def on_gear_leave(e):
            gear_chip.configure(bg=COLORS["bg_card"])
            gear_label.configure(bg=COLORS["bg_card"], fg=COLORS["text_secondary"])

        def on_gear_click(e):
            self.run_script(category_key, script_key, subcat_key)

        if has_gear:
            for widget in [gear_chip, gear_label]:
                widget.bind("<Enter>", on_gear_enter)
                widget.bind("<Leave>", on_gear_leave)
                widget.bind("<Button-1>", on_gear_click)

        def on_name_enter(e):
            name_chip.configure(bg=COLORS["bg_hover"])
            icon_label.configure(bg=COLORS["bg_hover"])
            name_label.configure(bg=COLORS["bg_hover"])
            arrow_label.configure(bg=COLORS["bg_hover"], fg=color)

        def on_name_leave(e):
            name_chip.configure(bg=COLORS["bg_card"])
            icon_label.configure(bg=COLORS["bg_card"])
            name_label.configure(bg=COLORS["bg_card"])
            arrow_label.configure(bg=COLORS["bg_card"], fg=COLORS["text_secondary"])

        def on_name_click(e):
            self.run_script(category_key, script_key, subcat_key,
                             direct_run=script_data.get("direct_run", False))

        for widget in [name_chip, icon_label, name_label, arrow_label]:
            widget.bind("<Enter>", on_name_enter)
            widget.bind("<Leave>", on_name_leave)
            widget.bind("<Button-1>", on_name_click)

        # Keyboard navigation (a side panel's W/S/arrows) stops on the row
        # once, as its name chip: Enter just runs the tool. The gear and the
        # out/in switch stay mouse-only.
        btn_frame._nav_item = name_chip

        # Store tool button reference for keyboard navigation
        self.tool_buttons.append({
            "name_chip": name_chip,
            "icon_label": icon_label,
            "name_label": name_label,
            "arrow_label": arrow_label,
            "category_key": category_key,
            "script_key": script_key,
            "subcat_key": subcat_key,
            "color": color,
            "refresh_mode": refresh_mode,
            "direct_run": script_data.get("direct_run", False),
        })

    def _get_script_priority(self, script_key, script_name):
        """Get priority for script ordering (1=highest priority)."""
        # Check both script key and name for folder structure
        if 'folder_structure' in script_key.lower() or 'folder structure' in script_name.lower():
            return 1
        # Check for backup scripts
        elif 'backup' in script_key.lower() or 'backup' in script_name.lower():
            return 2
        # Formatting utilities sort last
        elif 'format' in script_key.lower() or 'format' in script_name.lower():
            return 4
        else:
            return 3
