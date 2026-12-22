"""
UI Hub Side Panels - folding and scrolling the left sidebar, folding the details panel.
"""

import tkinter as tk
from tkinter import font
import time

from shared_side_panel import SIDE_PANEL_PAD, SIDE_PANEL_RAIL_WIDTH
from ui_theme import run_without_flicker
from ui_pipeline_categories import PIPELINE_CATEGORIES


class HubSidePanelsMixin:
    """Sidebar width, folding and scrolling. Listed before KeyboardNavigatorMixin: it extends its _nav_panel_*."""

    def _compute_sidebar_width(self):
        """Widest possible tool row across every category and subcategory, so
        a label is never clipped no matter which category is selected.
        Measured by building real (never-shown) probe rows via
        _create_tool_button itself, so this can't silently drift out of sync
        with that method's actual layout. Clamped to a sane range so one
        long name can't take over the window."""
        name_font = font.Font(family="Segoe UI", size=10)
        icon_font = font.Font(family="Segoe UI Emoji", size=14)

        # Measuring every distinct emoji icon costs ~0.5 s the first time a
        # process touches each glyph, and the answer only changes when the
        # tool list, fonts, display scaling or row layout change. So cache
        # it, keyed on exactly those inputs.
        signature = self._sidebar_width_signature(name_font, icon_font)
        cached = self.config_manager.config.get("sidebar_width_cache") or {}
        if cached.get("signature") == signature and isinstance(cached.get("width"), int):
            return cached["width"]

        probe_parent = tk.Frame(self.root)
        saved_tool_buttons, self.tool_buttons = self.tool_buttons, []

        def probe_chrome(icon_text, name_text, direct_run, mode_switch=False):
            for child in probe_parent.winfo_children():
                child.destroy()
            self._create_tool_button(probe_parent, "DATA", "__probe__", None,
                                      {"name": name_text, "icon": icon_text, "direct_run": direct_run,
                                       "mode_switch": mode_switch})
            probe_parent.update_idletasks()
            row_width = probe_parent.winfo_children()[0].winfo_reqwidth()
            return row_width - name_font.measure(name_text) - icon_font.measure(icon_text)

        chrome_with_gear = probe_chrome("X", "M", True)
        chrome_plain = probe_chrome("X", "M", False)
        chrome_with_gear_and_switch = probe_chrome("X", "M", True, mode_switch=True)

        widest = MIN_SIDEBAR_WIDTH = 280
        for cat in PIPELINE_CATEGORIES.values():
            scripts = list(cat.get("scripts", {}).values())
            for sub in cat.get("subcategories", {}).values():
                scripts.extend(sub.get("scripts", {}).values())
            for script in scripts:
                if script.get("mode_switch"):
                    chrome = chrome_with_gear_and_switch
                elif script.get("direct_run"):
                    chrome = chrome_with_gear
                else:
                    chrome = chrome_plain
                width = chrome + icon_font.measure(script.get("icon", "")) + name_font.measure(script.get("name", ""))
                widest = max(widest, width)

        probe_parent.destroy()
        self.tool_buttons = saved_tool_buttons

        # A row's own reqwidth (above) only covers the row itself. Between
        # left_panel_container's edge and tools_container there's also: the
        # ScrollableFrame's scrollbar (width=16), category_panel_outer's
        # padx=LEFT_CONTENT_INSET*2, category_panel's padx=1*2, and
        # tools_section's padx=10*2 - none of which the probe row sees. Plus
        # a small margin for font-metric rounding across platforms.
        outer_chrome = 16 + 2 * self.LEFT_CONTENT_INSET + 2 + 20
        width = max(MIN_SIDEBAR_WIDTH, min(440, widest + outer_chrome + 10))
        # The fold bar along the left edge comes on top.
        width += self.LEFT_RAIL_WIDTH
        self.config_manager.config["sidebar_width_cache"] = {"signature": signature, "width": int(width)}
        self.config_manager._save_config()
        return width

    def _sidebar_width_signature(self, name_font, icon_font):
        """Fingerprint of everything _compute_sidebar_width depends on."""
        import hashlib
        import inspect
        rows = []
        for key, cat in PIPELINE_CATEGORIES.items():
            scripts = list(cat.get("scripts", {}).values())
            for sub in cat.get("subcategories", {}).values():
                scripts.extend(sub.get("scripts", {}).values())
            rows.append((key, [(sc.get("icon", ""), sc.get("name", ""),
                                bool(sc.get("direct_run")), bool(sc.get("mode_switch")))
                               for sc in scripts]))
        parts = (
            rows,
            str(self.root.tk.call("tk", "scaling")),
            name_font.actual(), icon_font.actual(),
            # The row layout lives in code; editing it must invalidate the cache.
            inspect.getsource(self._create_tool_button),
            self.LEFT_CONTENT_INSET, self.LEFT_RAIL_WIDTH,
        )
        return hashlib.sha1(repr(parts).encode("utf-8")).hexdigest()

    # ----- collapsible panels ----------------------------------------

    # Folded sidebar: as wide as a folded right-hand panel
    LEFT_RAIL_WIDTH = SIDE_PANEL_RAIL_WIDTH

    # The sidebar's content edge: where the buttons, the Tools box and every
    # title start. Selection frame padding + the buttons' own grid padx.
    # Shared with the right-hand panels (shared_side_panel.SIDE_PANEL_PAD),
    # so text sits as far from the focus bar on both sides of the window.
    LEFT_CONTENT_INSET = SIDE_PANEL_PAD
    LEFT_SECTION_PADX = LEFT_CONTENT_INSET - 4

    # Below each section title (Categories, Operations, Tools) before its
    # buttons. Under "CATEGORIES" it is padding inside the header row, so
    # the keyboard-focus bar runs through it without a break.
    LEFT_HEADER_GAP = 16

    def _set_left_panel_collapsed(self, collapsed, save=True):
        self._left_panel_collapsed = bool(collapsed)
        self.left_bar.set_collapsed(self._left_panel_collapsed)
        if self._left_panel_collapsed:
            self.left_content.pack_forget()
            self.left_panel_container.configure(width=self.LEFT_RAIL_WIDTH)
            # Keyboard focus can't stay on a panel that is no longer shown.
            if self.focused_panel in self.LEFT_PANEL_ORDER:
                self.last_left_panel = self.focused_panel
                self.focused_panel = "tracker"
                self._update_panel_focus()
                self._focus_tracker_widget()
        else:
            self.left_content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            self.left_panel_container.configure(width=self._sidebar_width)
        if save:
            self.config_manager.config["left_panel_collapsed"] = self._left_panel_collapsed
            self.config_manager._save_config()

    def _sync_tools_scroll(self, _event=None):
        """Show the Tools panel's scrollbar only while the list is taller
        than the room it got. (The canvas is never sized to its content:
        see the tools list setup.)"""
        scroll = self.tools_scroll
        content_height = self.tools_container.winfo_reqheight()
        if scroll.scrollbar is None:
            return
        view_height = scroll.canvas.winfo_height()
        if view_height <= 1:  # not laid out yet
            return
        needed = content_height > view_height
        if needed == self._tools_scrollbar_shown:
            return
        self._tools_scrollbar_shown = needed
        if needed:
            scroll.scrollbar.pack(side="right", fill="y", before=scroll.canvas)
        else:
            scroll.scrollbar.pack_forget()
            scroll.canvas.yview_moveto(0)

    # How many tool buttons the Tools list keeps in view before the whole
    # left panel starts scrolling instead.
    MIN_VISIBLE_TOOLS = 4

    def _min_tools_height(self):
        """Height of the Tools list down to the bottom of its
        MIN_VISIBLE_TOOLS-th tool button (group headers included)."""
        height, rows = 0, 0
        page = self._tools_page
        rows_parent = page["frame"] if page is not None else self.tools_container
        for child in rows_parent.pack_slaves():
            # pack_info gives pady as an int (symmetric) or a tuple like
            # (8, 2) (asymmetric), not as Tcl's "8 2" string.
            pady = child.pack_info().get("pady", 0)
            pads = pady if isinstance(pady, (tuple, list)) else str(pady).split()
            pads = [int(p) for p in pads] or [0]
            height += child.winfo_reqheight() + pads[0] + pads[-1]
            if isinstance(child, tk.Frame):  # tool rows are frames, headers labels
                rows += 1
                if rows >= self.MIN_VISIBLE_TOOLS:
                    break
        return height

    def _queue_left_scroll_sync(self, _event=None):
        if not self._left_sync_pending:
            self._left_sync_pending = True
            self.root.after_idle(self._sync_left_scroll)

    def _sync_left_scroll(self):
        """Give the left panel the canvas's full height while that leaves
        the Tools list room for MIN_VISIBLE_TOOLS buttons; below that, keep the panel
        at that minimum and let the whole panel scroll."""
        self._left_sync_pending = False
        canvas = self.left_canvas
        try:
            view_h = canvas.winfo_height()
            if view_h <= 1:
                return
            natural = self.left_panel.winfo_reqheight()
            minimum = natural
            if self.category_panel_outer.winfo_ismapped():
                # The tools canvas asks only for a token height; below this
                # minimum the first MIN_VISIBLE_TOOLS rows would not fit.
                tools_h = int(self.tools_scroll.canvas.cget("height"))
                minimum = natural - tools_h + self._min_tools_height()
            needed = view_h < minimum
            if needed != self._left_scrollbar_shown:
                self._left_scrollbar_shown = needed
                if needed:
                    self._reveal_tools()
                    self.left_scrollbar.pack(side=tk.RIGHT, fill=tk.Y, before=canvas)
                else:
                    self.left_scrollbar.pack_forget()
                # The canvas width changes with the bar; size the panel
                # once that has settled.
                self._queue_left_scroll_sync()
                return
            height = minimum if needed else view_h
            canvas.itemconfigure(self._left_window, width=canvas.winfo_width(), height=height)
            canvas.configure(scrollregion=(0, 0, canvas.winfo_width(), height))
            if not needed:
                canvas.yview_moveto(0)
            elif time.monotonic() < self._left_reveal_until:
                # Scrolled to the top, a short window shows only the first
                # tool or so; scroll so the whole Tools panel is in view.
                canvas.yview_moveto(1.0)
        except tk.TclError:
            pass

    def _reveal_tools(self):
        """Scroll the whole left panel (when it overflows) so the Tools panel
        is fully in view. The panel's size settles over a few layout passes
        after a category switch or resize, so keep pinning it to the bottom
        for a moment rather than once (a single early scroll ends up short
        when the panel grows afterwards)."""
        self._left_reveal_until = time.monotonic() + 0.6
        self._queue_left_scroll_sync()
        for delay in (150, 400):
            self.root.after(delay, self._queue_left_scroll_sync)

    def _scroll_left_into_view(self, widget):
        """Scroll the whole left panel (only when it overflows) to show `widget`."""
        if not self._left_scrollbar_shown:
            return
        canvas = self.left_canvas
        try:
            total = self.left_panel.winfo_height()
            view = canvas.winfo_height()
            top = widget.winfo_rooty() - self.left_panel.winfo_rooty()
            bottom = top + widget.winfo_height()
            first = canvas.canvasy(0)
            if top < first:
                canvas.yview_moveto(top / total)
            elif bottom > first + view:
                canvas.yview_moveto((bottom - view) / total)
        except (tk.TclError, ZeroDivisionError):
            pass

    def _scroll_tool_into_view(self, widget):
        """Scroll the Tools list just enough to show `widget` (keyboard focus)."""
        self._scroll_left_into_view(self.tools_section)
        canvas = self.tools_scroll.canvas
        try:
            total = self.tools_container.winfo_height()
            view = canvas.winfo_height()
            if total <= view or total <= 1:
                return
            top = widget.winfo_rooty() - self.tools_container.winfo_rooty()
            bottom = top + widget.winfo_height()
            first = canvas.canvasy(0)
            if top < first:
                canvas.yview_moveto(top / total)
            elif bottom > first + view:
                canvas.yview_moveto((bottom - view) / total)
        except tk.TclError:
            pass

    def toggle_left_panel(self):
        """Collapse the categories/tools sidebar to a thin rail, or bring it back (Q)."""
        run_without_flicker(self.root, lambda: self._set_left_panel_collapsed(not self._left_panel_collapsed))

    def toggle_details_panel(self):
        """Collapse/expand the right-hand side panel (E): the tracker's
        Selected Project panel, the Sandbox browser's Selected Item panel,
        or the Data Manager's Selected Dataset panel."""
        tracker = getattr(self, "project_tracker", None)
        if tracker is not None and self._right_panel == "tracker":
            tracker.toggle_details_panel()
        elif self.sandbox_browser is not None and self._right_panel == "sandbox":
            run_without_flicker(self.root, self.sandbox_browser.toggle_details_panel)
        elif self.data_apps is not None and self._right_panel == "data":
            run_without_flicker(self.root, self.data_apps.toggle_details_panel)
        # Folding the side panel while it has keyboard focus hands focus
        # back to the list.
        self._refresh_details_focus()

    def _expand_left_panel_if_focused(self):
        """WASD moved keyboard focus into the sidebar: make sure it is visible."""
        if self._left_panel_collapsed and self.focused_panel in self.LEFT_PANEL_ORDER:
            run_without_flicker(self.root, lambda: self._set_left_panel_collapsed(False))

    def _nav_panel_up(self):
        super()._nav_panel_up()
        self._expand_left_panel_if_focused()

    def _nav_panel_down(self):
        super()._nav_panel_down()
        self._expand_left_panel_if_focused()

    def _nav_panel_left(self):
        super()._nav_panel_left()
        self._expand_left_panel_if_focused()
