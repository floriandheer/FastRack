"""Project Explorer grid, size control, viewport rendering and navigation."""
import queue
import threading
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from typing import Dict

import project_focus
from pipeline_categories import archive_category as archive_category_for, kind_style, project_type_info
from project_listing import physical_kind
from shared_selection_style import ITEM_BG, paint_canvas_card


class GridCard:
    """Handle to one project card drawn on the grid canvas."""

    __slots__ = ("bg_item", "x", "y", "size")

    def __init__(self, bg_item, x, y, size):
        self.bg_item, self.x, self.y, self.size = bg_item, x, y, size


def project_tag(project: Dict, type_info: Dict) -> Dict[str, str]:
    """{badge, color} shown on a project's card: its subtype tag and shade."""
    if type_info.get("category") == "Physical":
        style = kind_style("Physical", physical_kind(project))
        if style:
            return style
    return {"badge": type_info.get("badge", ""), "color": type_info.get("color", "#8b949e")}


class ProjectGridMixin:
    """Render the tracker rows and forward selection to the shared details panel."""

    GRID_EMPTY_TOP = 20  # where "No projects found" sits on the empty grid

    def _init_grid(self):
        # Grid view selection tracking
        self.grid_selected_index = -1  # Last selected (for details panel + keyboard nav anchor)
        self.grid_selected_indices = set()  # All selected indices (for multi-select)
        self.grid_cards = []  # One slot per project, None outside the rendered rows
        self._card_keys = {}  # Only populated slots own canvas items
        self._grid_window = None
        self.grid_projects = []  # List of projects in grid order
        self.grid_cols = 1  # Current number of columns
        self._grid_scale_job = None  # pending after() that applies the size slider (see _on_grid_scale_changed)
        self._grid_populating = False  # a _populate_grid pass is running (see _populate_grid)
        self._grid_populate_again = False  # a rebuild was asked for while one was running
        self._highlighted_indices = set()  # cards currently drawn as selected

    def _build_grid_scale(self, list_header):
        self.grid_scale_value = tk.IntVar(value=100)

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

    def _build_grid(self):
        self.grid_frame = tk.Frame(self.view_container, bg="#0d1117", highlightthickness=0, bd=0)

        # Canvas with scrollbar for grid
        self.grid_canvas = tk.Canvas(self.grid_frame, bg="#0d1117", highlightthickness=0, bd=0, takefocus=True)
        grid_scrollbar = ttk.Scrollbar(self.grid_frame, orient=tk.VERTICAL, command=self.grid_canvas.yview)

        self.grid_canvas.configure(yscrollcommand=self._grid_view_changed)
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
        # Selection and scroll bounds cover the whole result, even though
        # only a window of rows has canvas items.
        projects = list(self.tree_item_to_project.values())
        self.grid_projects = projects
        self._grid_window = None
        self._web_slots = {}
        self._web_checked = set()
        self._web_pending = ()
        self.grid_selected_indices = set()
        self._highlighted_indices = set()
        self.grid_canvas.delete("grid_empty")
        for idx in list(self._card_keys):
            if idx >= len(projects):
                self._discard_grid_card(idx)
        del self.grid_cards[len(projects):]
        if len(projects) > len(self.grid_cards):
            self.grid_cards.extend([None] * (len(projects) - len(self.grid_cards)))

        if not projects:
            if getattr(self, "_web_running", False):
                self._web_cancel.set()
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

        self._grid_size = card_size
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
            self._highlighted_indices = {self.grid_selected_index}
            self._scroll_to_grid_card(self.grid_selected_index)
            self._update_grid_count_label()

        self._render_grid_window()

        # Ensure FAB stays on top after grid population
        if self.fab_button and self.view_state == "PROJECT_LIST":
            self.fab_button.lift()
            self.fab_label.lift()


    def _grid_view_changed(self, first, last):
        # Tk calls this for wheel, scrollbar, keyboard and viewport size changes.
        self._grid_scrollbar.set(first, last)
        if self.grid_projects and not self._grid_populating:
            self._render_grid_window()

    def _discard_grid_card(self, index):
        self.grid_canvas.delete(f"card{index}")
        self.grid_cards[index] = None
        del self._card_keys[index]

    def _render_grid_window(self):
        """Draw visible rows plus two rows either side for continuous scrolling."""
        canvas = self.grid_canvas
        size = self._grid_size
        stride = size + 16
        top = max(0, int(canvas.canvasy(0)))
        bottom = top + canvas.winfo_height()
        start = max(0, top // stride - 2) * self.grid_cols
        stop = min(len(self.grid_projects), ((bottom + stride - 1) // stride + 2) * self.grid_cols)
        # Keep small grids entirely resident, even before Tk maps the canvas.
        if len(self.grid_projects) <= 32:
            start, stop = 0, len(self.grid_projects)
        if self._grid_window == (start, stop):
            return
        refresh = self._grid_window is None
        for idx in list(self._card_keys):
            if not start <= idx < stop:
                self._discard_grid_card(idx)

        self._web_slots = {}
        for idx in range(start, stop):
            project = self.grid_projects[idx]
            if archive_category_for(project.get("project_type", "")) == "Web":
                paths = self._folder_candidates(project)
                self._web_slots.setdefault(paths, []).append(f"variant{idx}")
            if not refresh and idx in self._card_keys:
                continue
            row, col = divmod(idx, self.grid_cols)
            meta = project.get("metadata") or {}
            key = (size, project.get("project_type"), project.get("status"),
                   project.get("project_name"), project.get("client_name"), project.get("date_created"),
                   project.get("path"), meta.get("location"), meta.get("physical_kind"),
                   meta.get("is_sandbox"), project_focus.is_starred(project))
            card = self.grid_cards[idx]
            if card is not None and self._card_keys[idx] == key:
                x, y = 8 + col * stride, 8 + row * stride
                if (x, y) != (card.x, card.y):
                    canvas.move(f"card{idx}", x - card.x, y - card.y)
                    card.x, card.y = x, y
            else:
                if card is not None:
                    self._discard_grid_card(idx)
                card = self._create_project_card(project, row, col, size)
                self.grid_cards[idx] = card
                self._card_keys[idx] = key
            self._style_grid_card(card, idx in self.grid_selected_indices)

        self._grid_window = (start, stop)
        self._grid_measurements = {}
        if self._web_slots or getattr(self, "_web_running", False):
            self._refresh_web_labels()

    def _grid_font(self, size: int, bold: bool = False):
        """Shared Font objects for the grid cards (one per size/weight)."""
        cache = self.__dict__.setdefault("_grid_fonts", {})
        key = (size, bold)
        if key not in cache:
            cache[key] = tkfont.Font(root=self.grid_canvas, family="Arial", size=size,
                                     weight="bold" if bold else "normal")
        return cache[key]

    def _grid_measure(self, font, text=None):
        """Share exact Tk measurements within a layout pass, including badge sizes."""
        cache = self.__dict__.setdefault("_grid_measurements", {})
        key = (str(font), text)
        if key not in cache:
            cache[key] = font.metrics("linespace") if text is None else font.measure(text)
        return cache[key]

    def _wrap_card_text(self, text: str, font, width: int, max_lines: int = 3) -> str:
        """Word-wrap text to the pixel width, at most max_lines lines ('...' if cut)."""
        lines, current = [], ""
        for word in text.split():
            while self._grid_measure(font, word) > width and len(word) > 1:
                n = len(word) - 1
                while n > 1 and self._grid_measure(font, word[:n]) > width:
                    n -= 1
                if current:
                    lines.append(current)
                    current = ""
                lines.append(word[:n])
                word = word[n:]
            candidate = f"{current} {word}".strip()
            if self._grid_measure(font, candidate) <= width:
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
            while last and self._grid_measure(font, last + "...") > width:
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
        card_index = row * getattr(self, "grid_cols", 1) + col
        tag = f"card{card_index}"
        tags = ("card", tag, "project_card")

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
            w = self._grid_measure(font, text) + 8
            h = self._grid_measure(font)
            bx0 = x0 if left else x1 - w
            canvas.create_rectangle(bx0, y0 + top, bx0 + w, y0 + top + h, fill=bg, width=0, tags=tags)
            canvas.create_text(bx0 + w / 2, y0 + top + h / 2, text=text, fill=fg, font=font, tags=tags)
            return h

        right_used = 0  # height taken by badges in the top-right corner
        if is_archived:
            h = badge("archived", "#da3633", "#ffd7d5", badge_font)
            right_used = h + 1
            # If this archived project was a sandbox project, stack a sandbox
            # badge directly beneath the archive badge.
            if is_sandbox_flag:
                right_used += badge("sandbox", "#b45309", "#ffffff", badge_font, top=h + 1) + 1
        elif is_sandbox_flag:
            right_used = badge("sandbox", "#b45309", "#ffffff", badge_font) + 1

        # Starred (on the Overview board): a gold star in the top-right corner.
        if project_focus.is_starred(project):
            canvas.create_text(x1 - 4, y0 + max(bar_height, right_used) + 1, text="\u2605",
                               fill=self._STAR_FG, font=self._grid_font(max(8, int(10 * font_scale))),
                               anchor="ne", tags=tags)

        # Subtype tag (DJ / PR / GD / FX ...) in the subtype colour, top-left,
        # so the kind of project reads at a glance. Only categories with
        # several subtypes carry one.
        if tag_style["badge"]:
            badge(tag_style["badge"].upper(), bar_color, "#ffffff", tag_font, left=True)

        # Project name - up to 3 lines of wrapping
        name_text = self._wrap_card_text(project.get("project_name", ""), name_font, card_size - 10)
        canvas.create_text(x0 + card_size / 2, y0 + bar_height + int(8 * font_scale), text=name_text,
                           fill=title_fg, font=name_font, anchor="n", justify="center", tags=tags)

        line = self._grid_measure(small_font)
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
            canvas.create_text(x0 + card_size / 2, bottom, text="", fill=sub_fg,
                               font=small_font, anchor="s", tags=(*tags, f"variant{card_index}"))

        # Bind once for the canvas, including cards drawn after a scroll.
        if not getattr(self, "_cards_bound", False):
            self._bind_card_events()
            self._cards_bound = True
        return GridCard(bg_item, x0, y0, card_size)

    def _refresh_web_labels(self):
        """Keep disk probes off Tk. Only the latest grid owns the label tags."""
        cache = self.__dict__.setdefault("_web_variants", {})
        for paths in self._web_slots:
            if paths in cache:
                self._paint_web_label(paths, cache[paths])
        pending = tuple(paths for paths in self._web_slots if paths not in self._web_checked)
        if getattr(self, "_web_running", False):
            if pending != self._web_active:
                self._web_pending = pending
                self._web_cancel.set()
            elif self._web_cancel.is_set():
                self._web_pending = pending
            return
        if pending:
            self._start_web_probes(pending)

    def _paint_web_label(self, paths, wordpress):
        for tag in self._web_slots.get(paths, ()):
            self.grid_canvas.itemconfigure(tag, text="WordPress" if wordpress else "Static",
                                           fill="#58a6ff" if wordpress else "#8b949e")

    def _start_web_probes(self, paths_to_check):
        results = queue.SimpleQueue()
        check_wordpress = self._check_wordpress
        self._web_running = True
        self._web_active = paths_to_check
        cancel = self._web_cancel = threading.Event()
        self._web_pending = ()

        def work():
            # Only immutable path pairs cross the thread boundary.
            for paths in paths_to_check:
                if cancel.is_set():
                    break
                try:
                    wordpress = check_wordpress(paths)
                except Exception:
                    wordpress = False
                results.put((paths, wordpress))
            results.put(None)

        def poll():
            while True:
                try:
                    result = results.get_nowait()
                except queue.Empty:
                    self.grid_canvas.after(25, poll)
                    return
                if result is None:
                    self._web_running = False
                    if self._web_pending and self._web_slots:
                        self._start_web_probes(self._web_pending)
                    return
                paths, wordpress = result
                if paths in self._web_slots:
                    self._web_checked.add(paths)
                    self._web_variants[paths] = wordpress
                    self._paint_web_label(paths, wordpress)

        threading.Thread(target=work, daemon=True).start()
        self.grid_canvas.after(25, poll)

    def _bind_card_events(self):
        canvas = self.grid_canvas

        tag = "project_card"

        def current_index():
            for name in canvas.gettags("current"):
                if name.startswith("card") and name[4:].isdigit():
                    return int(name[4:])
            return None

        def on_card_click(e):
            idx = current_index()
            if idx is None or idx >= len(self.grid_projects):
                return
            p = self.grid_projects[idx]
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

        def on_card_double_click(e):
            idx = current_index()
            if idx is None or idx >= len(self.grid_projects):
                return
            p = self.grid_projects[idx]
            self.grid_selected_index = idx
            self.grid_selected_indices = {idx}
            self.selected_project = p
            self._open_folder()

        canvas.tag_bind(tag, "<Button-1>", on_card_click)
        canvas.tag_bind(tag, "<Double-1>", on_card_double_click)
        canvas.tag_bind(tag, "<Enter>", lambda e: canvas.configure(cursor="hand2"))
        canvas.tag_bind(tag, "<Leave>", lambda e: canvas.configure(cursor=""))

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
            if 0 <= i < len(self.grid_cards) and self.grid_cards[i] is not None:
                self._style_grid_card(self.grid_cards[i], i in current)
        self._highlighted_indices = current

        # Scroll to make last selected card visible
        if scroll and self.grid_selected_index >= 0:
            self._scroll_to_grid_card(self.grid_selected_index)

    def _scroll_to_grid_card(self, index: int):
        """Scroll to make card at index visible."""
        if index < 0 or index >= len(self.grid_cards):
            return
        size = self._grid_size
        y = 8 + (index // self.grid_cols) * (size + 16)
        try:
            canvas_height = self.grid_canvas.winfo_height()
            region = self.grid_canvas.cget("scrollregion").split()
            content_height = float(region[3]) - float(region[1]) if len(region) == 4 else 0
            if content_height > canvas_height:
                scroll_top = self.grid_canvas.yview()[0] * content_height
                scroll_bottom = scroll_top + canvas_height
                if y < scroll_top:
                    self.grid_canvas.yview_moveto(y / content_height)
                elif y + size > scroll_bottom:
                    self.grid_canvas.yview_moveto((y + size - canvas_height) / content_height)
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
