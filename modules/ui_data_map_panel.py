"""
Data Map Panel
Author: Florian Dheer
Description: The Data Manager's right-hand view. A matrix with datasets
(music library, notes vault, Kodi database, ...) as rows and locations
(workstation, laptop, NAS, phone, cloud, ...) as columns. Each cell shows the
role that copy plays and what moves it there. Below it, a detail pane for
the selected dataset: its notes, where each copy lives, setup gaps, and the
tools that act on it (drawn by the hub, so they behave like the sidebar's).

Everything shown is user-configured (shared_data_map, saved to appdata):
click a cell to say what lives there, a column header to edit the location,
a row to see details. Rows are split into groups (Collections: data that is
yours; Software setups: what an app works from), each under a header with
its own ＋. "Groups", "Locations" and "Transports" open list editors.
Replaces the static app cards (ui_data_apps_panel).

Pipeline files: given ``pipeline_root`` (the mapped software path,
P:\\Software), every folder there becomes a Software setup dataset, linked
to a catalog app when its name resembles one (shared_pipeline_files). The
folder is scanned off the UI thread; the Selected Dataset panel lists its
files and copies new ones in.

Hardware: given ``hardware_root`` (P:\\Hardware), a dataset in a "hardware"
group is a device whose folder there (driver, preference backups, manuals)
is listed the same way. That path is read but never turned into datasets:
the user adds the devices they want (shared_hardware). A known device
(Wacom) gets its driver folder, preferences folder and utility filled in.
"""

import os
import shutil
import threading
import tkinter as tk
from tkinter import filedialog, font
from typing import Callable, List, Optional

import shared_data_map as dm
import shared_hardware as hw
import shared_pipeline_files as pf
from shared_side_panel import (
    SIDE_PANEL_BG, SIDE_PANEL_MIN_WIDTH, SIDE_PANEL_PAD, SIDE_PANEL_RAIL_WIDTH,
    ToggleBar, side_panel_width,
)
from shared_scrollable_frame import ScrollableFrame
from shared_open_path import open_path
from ui_theme import COLORS
from ui_data_map_editors import DatasetDialog, ListManagerDialog, PlaceDialog

ROLE_COLORS = {
    "master": "#e3b341",
    "live": COLORS["success"],
    "mirror": COLORS["accent"],
    "backup": "#a371f7",
    "export": "#db61a2",
    "server": "#39c5cf",
    "client": "#39c5cf",
}

_NAME_COL_MIN = 180
# The shortcut chips in a dataset's row, each in its own fixed-width slot
# in this order, so a chip sits at the same place in every row (a row
# without one leaves its slot empty). Configure (a device's settings app)
# only takes a slot when some dataset has one.
LINK_SLOTS = ("Pipeline", "Program", "AppData", "Configure")
_CELL_MIN = 92



class DataMapPanel(tk.Frame):
    """Configurable overview of personal data.

    ``make_tool_row(parent, category_key, script_key, subcat_key, script_data)``
    draws one hub tool row. ``resolve_tool(ref)`` turns a stored tool ref
    into that 4-tuple (or None). ``launch_app(name)`` starts a catalog app.
    ``app_names()`` and ``tool_refs()`` feed the editors' pickers.
    """

    def __init__(self, parent, make_tool_row: Callable, resolve_tool: Callable,
                 launch_app: Callable = None, app_names: Callable = None,
                 tool_refs: Callable = None, status: Callable = None, accent: str = None,
                 map_file=None, details_collapsed: bool = False,
                 on_details_collapsed: Callable = None, hint: Callable = None,
                 build_now: bool = True, pipeline_root: Callable = None,
                 app_folders: Callable = None, hardware_root: Callable = None):
        super().__init__(parent, bg=COLORS["bg_primary"])
        self._make_tool_row = make_tool_row
        self._resolve_tool = resolve_tool
        self._launch_app = launch_app
        self._app_names = app_names or (lambda: [])
        self._tool_refs = tool_refs or (lambda: [])
        self._status = status or (lambda *_a, **_k: None)
        self._accent = accent or COLORS["accent"]
        self._map_file = map_file
        self.data = dm.load(map_file)
        self.selected: Optional[str] = self.data["datasets"][0]["key"] if self.data["datasets"] else None

        self._on_details_collapsed = on_details_collapsed
        self._hint = hint or (lambda _t: None)
        self._wrap_labels: List[tk.Label] = []
        # Per dataset row: the widgets a selection change repaints, so
        # selecting never rebuilds the map (see _select)
        self._rows = {}
        # Selected Dataset pages, one per dataset, built once and stacked
        # with place: switching raises one (no native windows created or
        # shown, so no flash). See _detail_page.
        self._detail_pages = {}
        self._detail_stack = None
        self._shown_page = None
        self._building_sync = False
        self._refreshing = False
        self._built = False  # refresh_steps has run to the end once
        # Pipeline files (see module doc). state: "off" (no root given),
        # "idle" (not read yet), "scanning", "ok" or "offline" (root
        # couldn't be read)
        self._pipeline_root = pipeline_root
        self._pipeline_state = "off" if pipeline_root is None else "idle"
        self._pipeline = {}          # folder name, lower-cased -> pf.SoftwareFolder
        self._pipeline_busy = False  # a copy into a folder is running
        # Device folders under the hardware path: read with the pipeline
        # scan, same states, never merged into datasets
        self._hardware_root = hardware_root
        self._hardware_state = "off" if hardware_root is None else "idle"
        self._hardware = {}          # folder name, lower-cased -> pf.SoftwareFolder
        # app_folders(app name) -> {"program": install folder, "appdata":
        # settings folder}, either missing when unknown. It hits the disk and
        # registry, so it runs with the pipeline scan, off the UI thread.
        self._app_folders = app_folders
        self._folders = {}           # app name -> that dict

        self._f_title = font.Font(family="Segoe UI", size=14, weight="bold")
        self._f_sub = font.Font(family="Segoe UI", size=9)
        self._f_small = font.Font(family="Segoe UI", size=8)
        self._f_section = font.Font(family="Arial", size=8, weight="bold")
        self._f_cell = font.Font(family="Segoe UI Symbol", size=16)
        self._f_bold = font.Font(family="Segoe UI", size=11, weight="bold")
        self._f_name = font.Font(family="Segoe UI", size=11)
        self._f_body = font.Font(family="Segoe UI", size=10)
        self._f_body_bold = font.Font(family="Segoe UI", size=10, weight="bold")
        self._f_head = font.Font(family="Segoe UI", size=13, weight="bold")
        self._f_emoji = font.Font(family="Segoe UI Emoji", size=14)

        self.details_frame = tk.Frame(self, bg=SIDE_PANEL_BG, width=SIDE_PANEL_MIN_WIDTH)
        self.details_frame.pack(side=tk.RIGHT, fill=tk.Y)
        self.details_frame.pack_propagate(False)
        self._main = tk.Frame(self, bg=COLORS["bg_primary"])
        self._main.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self._build_header()
        self._scroll = ScrollableFrame(self._main, bg=COLORS["bg_primary"])
        self._scroll.pack(fill=tk.BOTH, expand=True, padx=(20, 4), pady=(4, 12))
        self._content = self._scroll.scrollable_frame
        self._build_details_panel(bool(details_collapsed))
        if build_now:
            self.refresh()
        # else: the caller drives refresh_steps() to build it in slices
        self.rescan_pipeline()

    def refresh_steps(self):
        """refresh() in slices: a generator that yields after each part (a
        transport chip, a matrix row, ...), so a background preload can build
        the panel between key presses."""
        self._refreshing = True
        try:
            yield from self._refresh_body_steps()
            self._built = True
        finally:
            self._refreshing = False

    def _refresh_body_steps(self):
        for child in self._content.winfo_children():
            child.destroy()
        self._rows = {}
        if self.data.get("_load_error"):
            tk.Label(self._content, text=f"⚠ {self.data['_load_error']} — showing defaults; "
                                         "saving will replace the file.",
                     font=self._f_sub, fg=COLORS["warning"], bg=COLORS["bg_primary"], anchor="w",
                     wraplength=700, justify="left").pack(fill=tk.X, pady=(0, 8))
        yield from self._transport_strip_steps()
        yield from self._matrix_steps()
        self._build_legend()
        yield
        self._reset_detail_pages()
        self._build_detail()
        # Then every other dataset's page, so the first time each is
        # selected is as fast as the rest (the preload runs this in slices;
        # a plain refresh() after an edit skips it, see refresh)
        if not self._building_sync:
            for ds in self.data["datasets"]:
                yield
                self._detail_page(ds["key"])

    # ------------------------------------------------------------ header

    def _build_header(self):
        header = tk.Frame(self._main, bg=COLORS["bg_primary"])
        header.pack(fill=tk.X, padx=20, pady=(18, 4))
        text = tk.Frame(header, bg=COLORS["bg_primary"])
        text.pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(text, text="Data Map", font=self._f_title, fg=COLORS["text_primary"],
                 bg=COLORS["bg_primary"], anchor="w").pack(fill=tk.X)
        tk.Label(text, text="Where your data lives, what moves it, and the details you'd otherwise forget",
                 font=self._f_sub, fg=COLORS["text_secondary"], bg=COLORS["bg_primary"],
                 anchor="w").pack(fill=tk.X)
        bar = tk.Frame(header, bg=COLORS["bg_primary"])
        bar.pack(side=tk.RIGHT, anchor="n")
        if self._pipeline_root is not None or self._hardware_root is not None:
            chip = self._chip(bar, "⟳ Folders", lambda: self.rescan_pipeline(announce=True))
            chip.pack(side=tk.LEFT, padx=(6, 0))
            chip.bind("<Enter>", lambda _e: self._status(self._pipeline_hint()), add="+")
        for label, command in (("＋ Dataset", self._new_dataset),
                               ("Groups", self._edit_groups),
                               ("Locations", self._edit_locations),
                               ("Transports", self._edit_transports)):
            self._chip(bar, label, command).pack(side=tk.LEFT, padx=(6, 0))

    def _chip(self, parent, text, command, fg=None, bg=None):
        bg = bg or COLORS["bg_secondary"]
        chip = tk.Label(parent, text=text, font=self._f_sub, fg=fg or COLORS["text_primary"], bg=bg,
                        padx=10, pady=4, cursor="hand2", highlightthickness=1,
                        highlightbackground=COLORS["border"])
        chip.bind("<Button-1>", lambda _e: command())
        chip.bind("<Enter>", lambda _e: chip.configure(bg=COLORS["bg_hover"]))
        chip.bind("<Leave>", lambda _e: chip.configure(bg=bg))
        return chip

    # ----------------------------------------------------------- refresh

    def reload(self):
        """Re-read the data map file (edited elsewhere) and redraw."""
        self.data = dm.load(self._map_file)
        self.refresh()

    def refresh(self):
        """Rebuild now. Only the selected dataset's detail page is built; the
        others are built the first time they are selected."""
        self._building_sync = True
        try:
            for _ in self.refresh_steps():
                pass
        finally:
            self._building_sync = False

    def _save(self, message="Data map saved"):
        self.data.pop("_load_error", None)
        try:
            dm.save(self.data, self._map_file)
            self.data = dm.load(self._map_file)
            self._status(message, "success")
        except OSError as exc:
            self._status(f"Couldn't save data map: {exc}", "error")
        self.refresh()

    # --------------------------------------------------------- transports

    def _transport_strip_steps(self):
        strip = tk.Frame(self._content, bg=COLORS["bg_primary"])
        strip.pack(fill=tk.X, pady=(0, 10))
        tk.Label(strip, text="MOVED BY", font=self._f_small, fg=COLORS["text_secondary"],
                 bg=COLORS["bg_primary"]).pack(side=tk.LEFT, padx=(0, 8))
        if not self.data["transports"]:
            self._chip(strip, "＋ Add a transport", self._edit_transports,
                       fg=COLORS["text_secondary"]).pack(side=tk.LEFT)
        for t in self.data["transports"]:
            used = sum(1 for ds in self.data["datasets"] for p in ds["places"] if p["transport"] == t["key"])
            label = f"{t['icon']} {t['name']}".strip() + (f"  ·{used}" if used else "")
            chip = self._chip(strip, label, lambda k=t["key"]: self._edit_transports(k))
            chip.pack(side=tk.LEFT, padx=(0, 6))
            if t.get("notes"):
                self._hover_status(chip, f"{t['name']}: {t['notes']}")
            yield

    def _hover_status(self, widget, text):
        widget.bind("<Enter>", lambda _e: self._status(text.replace("\n", "  ·  ")), add="+")

    # ------------------------------------------------------------- matrix

    def _matrix_steps(self):
        locations = self.data["locations"]
        grid = tk.Frame(self._content, bg=COLORS["border"])
        grid.pack(fill=tk.X)
        bg_head = COLORS["bg_secondary"]

        corner = tk.Label(grid, text="DATASET", font=self._f_small, fg=COLORS["text_secondary"],
                          bg=bg_head, anchor="w", padx=10)
        corner.grid(row=0, column=0, sticky="nsew", padx=(0, 1), pady=(0, 1))
        # No weight: the name column keeps the width its longest name and
        # shortcut slots need; spare (or missing) room goes to the locations
        grid.grid_columnconfigure(0, minsize=_NAME_COL_MIN, weight=0)
        for col, loc in enumerate(locations, start=1):
            grid.grid_columnconfigure(col, minsize=_CELL_MIN, weight=1, uniform="loc")
            head = tk.Frame(grid, bg=bg_head, cursor="hand2")
            head.grid(row=0, column=col, sticky="nsew", padx=(0, 1), pady=(0, 1))
            parts = [head]
            if loc["icon"]:
                parts.append(tk.Label(head, text=loc["icon"], font=self._f_emoji,
                                      fg=COLORS["text_primary"], bg=bg_head))
                parts[-1].pack(pady=(6, 0))
            parts.append(tk.Label(head, text=loc["name"], font=self._f_sub,
                                  fg=COLORS["text_primary"], bg=bg_head))
            parts[-1].pack(pady=(0 if loc["icon"] else 6, 6))
            for w in parts:
                w.bind("<Button-1>", lambda _e, k=loc["key"]: self._edit_locations(k))
                w.bind("<Enter>", lambda _e, ws=parts: [x.configure(bg=COLORS["bg_hover"]) for x in ws])
                w.bind("<Leave>", lambda _e, ws=parts: [x.configure(bg=bg_head) for x in ws])
            tip = loc["name"] + (f" ({loc['address']})" if loc.get("address") else "")
            if loc.get("notes"):
                tip += f": {loc['notes']}"
            self._hover_status(head, tip)
        health_col = len(locations) + 1
        tk.Label(grid, text="SETUP", font=self._f_small, fg=COLORS["text_secondary"], bg=bg_head,
                 padx=10).grid(row=0, column=health_col, sticky="nsew", pady=(0, 1))
        grid.grid_columnconfigure(health_col, minsize=80)

        if not self.data["datasets"]:
            tk.Label(grid, text="No datasets yet — add one with ＋ Dataset", font=self._f_sub,
                     fg=COLORS["text_secondary"], bg=COLORS["bg_primary"], pady=20).grid(
                row=1, column=0, columnspan=health_col + 1, sticky="nsew")
            return
        yield

        names = {l["key"]: l["name"] for l in locations}
        row = 0
        for group, datasets in dm.grouped_datasets(self.data):
            if group is not None:
                row += 1
                self._build_group_header(grid, row, health_col + 1, group, first=row == 1)
                if not datasets:
                    row += 1
                    tk.Label(grid, text="Nothing in this group yet: add one with its ＋",
                             font=self._f_sub, fg=COLORS["text_secondary"], bg=COLORS["bg_primary"],
                             anchor="w", padx=12, pady=10).grid(
                        row=row, column=0, columnspan=health_col + 1, sticky="nsew", pady=(0, 1))
                yield
            for ds in datasets:
                row += 1
                yield from self._dataset_row_steps(grid, row, ds, locations, names, health_col)

    def _build_group_header(self, grid, row, span, group, first):
        """A row across the whole matrix naming a group of datasets: click it
        to edit the group, its ＋ to add a dataset straight into it."""
        bg = COLORS["bg_primary"]
        head = tk.Frame(grid, bg=bg)
        head.grid(row=row, column=0, columnspan=span, sticky="nsew", pady=(0, 1))
        inner = tk.Frame(head, bg=bg, cursor="hand2")
        inner.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0), pady=((6 if first else 18), 6))
        title = f"{group['icon']}  {group['name'].upper()}".strip()
        parts = [inner,
                 tk.Label(inner, text=title, font=self._f_section, fg=COLORS["text_primary"], bg=bg)]
        parts[-1].pack(side=tk.LEFT)
        if group.get("description"):
            parts.append(tk.Label(inner, text=group["description"], font=self._f_small,
                                  fg=COLORS["text_secondary"], bg=bg))
            parts[-1].pack(side=tk.LEFT, padx=(10, 0))
        for w in parts:
            w.bind("<Button-1>", lambda _e, k=group["key"]: self._edit_groups(k))
        kind_label = dm.GROUP_KINDS[group["kind"]][0]
        self._hover_status(inner, f"{group['name']} ({kind_label})"
                                  + (f": {group['notes']}" if group.get("notes") else "")
                                  + "  ·  click to edit groups")
        add = self._chip(head, "＋", lambda k=group["key"]: self._new_dataset(k), bg=bg)
        add.pack(side=tk.RIGHT, padx=(0, 4), pady=((6 if first else 18), 6))
        self._hover_status(add, f"Add a dataset to {group['name']}")

    def _dataset_row_steps(self, grid, row, ds, locations, names, health_col):
        """One dataset's matrix row: name, a cell per location, setup health."""
        row_bg = self._row_bg(ds["key"])
        name = tk.Frame(grid, bg=row_bg, cursor="hand2")
        name.grid(row=row, column=0, sticky="nsew", padx=(0, 1), pady=(0, 1))
        bar = tk.Frame(name, bg=self._accent, width=3)  # packed only while selected
        icon = tk.Label(name, text=ds["icon"], font=self._f_emoji, bg=row_bg,
                        fg=COLORS["text_primary"], padx=6)
        icon.pack(side=tk.LEFT)
        label = tk.Label(name, text=ds["name"], font=self._f_name,
                         bg=row_bg, fg=COLORS["text_primary"], anchor="w")
        label.pack(side=tk.LEFT, fill=tk.X, expand=True, pady=12)
        # Folder shortcuts (pipeline files, install folder), right-aligned in
        # the name cell; filled in once the scan knows them (_fill_row_links)
        links = tk.Frame(name, bg=row_bg)
        links.pack(side=tk.RIGHT, padx=(4, 8), before=label)
        for w in (name, icon, label, links):
            w.bind("<Button-1>", lambda _e, k=ds["key"]: self._select(k))
            w.bind("<Double-Button-1>", lambda _e, d=ds: self._edit_dataset(d))
        painted = [name, icon, label, links]

        for col, loc in enumerate(locations, start=1):
            painted += self._build_cell(grid, row, col, ds, loc, row_bg)

        warnings = dm.warnings_for(ds, names, dm.group_kind(self.data, ds))
        text, fg = ("✓", COLORS["success"]) if not warnings else (f"⚠ {len(warnings)}", COLORS["warning"])
        health = tk.Label(grid, text=text, font=self._f_sub, fg=fg, bg=row_bg, cursor="hand2")
        health.grid(row=row, column=health_col, sticky="nsew", pady=(0, 1))
        health.bind("<Button-1>", lambda _e, k=ds["key"]: self._select(k))
        if warnings:
            self._hover_status(health, " · ".join(warnings))
        painted.append(health)
        self._rows[ds["key"]] = {"name": name, "bar": bar, "icon": icon, "label": label,
                                 "painted": painted, "links": links, "link_chips": []}
        self._fill_row_links(ds)
        self._paint_row(ds["key"])
        yield

    def _build_cell(self, grid, row, col, ds, loc, row_bg):
        place = dm.place_at(ds, loc["key"])
        cell = tk.Frame(grid, bg=row_bg, cursor="hand2")
        cell.grid(row=row, column=col, sticky="nsew", padx=(0, 1), pady=(0, 1))
        widgets = [cell]
        if place:
            glyph, role_label, _hint = dm.ROLES[place["role"]]
            transport = dm.find(self.data["transports"], place["transport"])
            g = tk.Label(cell, text=glyph, font=self._f_cell, fg=ROLE_COLORS.get(place["role"]), bg=row_bg)
            g.pack(pady=(6, 0))
            sub = transport["name"] if transport else role_label
            s = tk.Label(cell, text=sub, font=self._f_small, fg=COLORS["text_secondary"], bg=row_bg)
            s.pack(pady=(0, 6))
            widgets += [g, s]
            tip = f"{ds['name']} on {loc['name']}: {role_label}"
            if transport:
                tip += f" via {transport['name']}"
            if place["path"]:
                tip += f"  ·  {place['path']}"
            if place["notes"]:
                tip += f"  ·  {place['notes']}"
        else:
            g = tk.Label(cell, text="·", font=self._f_cell, fg=COLORS["border"], bg=row_bg)
            g.pack(expand=True)
            widgets.append(g)
            tip = f"Click to say what {ds['name']} has on {loc['name']}"

        def enter(_e):
            for w in widgets:
                w.configure(bg=COLORS["bg_hover"])
            if not place:
                g.configure(text="＋", fg=COLORS["text_secondary"])
            self._status(tip)

        def leave(_e):
            for w in widgets:
                w.configure(bg=self._row_bg(ds["key"]))
            if not place:
                g.configure(text="·", fg=COLORS["border"])

        for w in widgets:
            w.bind("<Enter>", enter)
            w.bind("<Leave>", leave)
            w.bind("<Button-1>", lambda _e: self._edit_place(ds, loc))
        return widgets

    def _row_bg(self, key):
        return COLORS["bg_hover"] if key == self.selected else COLORS["bg_primary"]

    def _paint_row(self, key):
        """Show a row as selected or not: background, accent bar, bold name."""
        row = self._rows.get(key)
        if row is None:
            return
        bg = self._row_bg(key)
        for w in row["painted"] + row["link_chips"]:
            w.configure(bg=bg)
        if key == self.selected:
            row["bar"].pack(side=tk.LEFT, fill=tk.Y, before=row["icon"])
            row["label"].configure(font=self._f_bold)
        else:
            row["bar"].pack_forget()
            row["label"].configure(font=self._f_name)

    def _build_legend(self):
        legend = tk.Frame(self._content, bg=COLORS["bg_primary"])
        legend.pack(fill=tk.X, pady=(6, 14))
        for key, (glyph, label, hint) in dm.ROLES.items():
            item = tk.Frame(legend, bg=COLORS["bg_primary"])
            item.pack(side=tk.LEFT, padx=(0, 12))
            tk.Label(item, text=glyph, font=self._f_sub, fg=ROLE_COLORS[key],
                     bg=COLORS["bg_primary"]).pack(side=tk.LEFT)
            lab = tk.Label(item, text=label, font=self._f_small, fg=COLORS["text_secondary"],
                           bg=COLORS["bg_primary"])
            lab.pack(side=tk.LEFT, padx=(3, 0))
            self._hover_status(lab, f"{label}: {hint}")

    # ------------------------------------------------------------- detail

    # ------------------------------------------------- details side panel

    def _build_details_panel(self, collapsed):
        bg = SIDE_PANEL_BG
        self._details_collapsed = collapsed
        self._details_width = None

        # Fold handle: a full-height bar down the panel's outer (right) edge,
        # so it stays put when the panel folds; folded,
        # the panel is just this bar.
        self.details_bar = ToggleBar(
            self.details_frame, on_toggle=self.toggle_details_panel,
            fold_glyph="»", unfold_glyph="«",
            hint="Show/Hide Dataset Panel: E", hint_callback=self._hint)
        self.details_bar.frame.pack(side=tk.RIGHT, fill=tk.Y)

        self.details_content = tk.Frame(self.details_frame, bg=bg)
        header = tk.Frame(self.details_content, bg=bg)
        header.pack(fill=tk.X, padx=SIDE_PANEL_PAD, pady=(10, 0))
        tk.Label(header, text="SELECTED DATASET", bg=bg, fg=COLORS["text_secondary"],
                 font=self._f_section).pack(side=tk.LEFT)
        self._detail_scroll = ScrollableFrame(self.details_content, bg=bg)
        self._detail_scroll.pack(fill=tk.BOTH, expand=True, pady=(4, 8))
        self._detail = self._detail_scroll.scrollable_frame
        self._detail_scroll.canvas.bind("<Configure>", lambda _e: self._fit_detail_stack(), add="+")

        self._apply_details_state()
        self.bind("<Configure>", self._on_resize, add="+")

    def _on_resize(self, event):
        if event.widget is self:
            self._apply_details_width(event.width)

    def _wrap(self):
        width = self._details_width or SIDE_PANEL_RAIL_WIDTH + SIDE_PANEL_MIN_WIDTH
        return width - SIDE_PANEL_RAIL_WIDTH - 2 * SIDE_PANEL_PAD - 24

    def _apply_details_width(self, outer_width=None):
        """Size the panel for the view's width (or to the collapsed rail),
        using the tracker's width rules, and re-wrap its text."""
        if outer_width is None:
            outer_width = self.winfo_width()
        width = side_panel_width(outer_width, self._details_collapsed)
        if width == self._details_width:
            return
        self._details_width = width
        self.details_frame.configure(width=width)
        if not self._details_collapsed:
            for label in self._wrap_labels:
                try:
                    label.configure(wraplength=self._wrap() - getattr(label, "indent", 0))
                except tk.TclError:
                    pass

    def _apply_details_state(self):
        if self._details_collapsed:
            self.details_content.pack_forget()
        else:
            self.details_content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.details_bar.set_collapsed(self._details_collapsed)
        self._details_width = None
        self._apply_details_width()

    def sync_details_collapsed(self, collapsed):
        """Match a folded state set elsewhere (the tracker's panel)."""
        if bool(collapsed) != self._details_collapsed:
            self._details_collapsed = bool(collapsed)
            self._apply_details_state()

    def toggle_details_panel(self):
        """Fold the Selected Dataset panel to a thin rail, or bring it back."""
        self._details_collapsed = not self._details_collapsed
        self._apply_details_state()
        if self._on_details_collapsed:
            self._on_details_collapsed(self._details_collapsed)

    def _reset_detail_pages(self):
        """Drop every built page (the data changed)."""
        for child in self._detail.winfo_children():
            child.destroy()
        self._wrap_labels = []
        self._detail_pages = {}
        self._shown_page = None
        # Placed pages don't size their parent: the stack takes the shown
        # page's height (see _fit_detail_stack)
        self._detail_stack = tk.Frame(self._detail, bg=SIDE_PANEL_BG, height=1)
        self._detail_stack.pack(fill=tk.X)

    def _detail_page(self, key):
        """The Selected Dataset page for one dataset (None = nothing
        selected), built the first time it is asked for."""
        page = self._detail_pages.get(key)
        if page is None:
            page = tk.Frame(self._detail_stack, bg=SIDE_PANEL_BG)
            inner = tk.Frame(page, bg=SIDE_PANEL_BG)
            inner.pack(fill=tk.X, padx=SIDE_PANEL_PAD)
            self._fill_detail(inner, key)
            # Full height, so a short page covers a taller one behind it
            page.place(x=0, y=0, relwidth=1.0, relheight=1.0)
            page.lower()  # built behind the page on show
            # The content's size (not the page's) says how tall the stack
            # must be: it changes on a re-wrap
            inner.bind("<Configure>", lambda _e, p=page: self._fit_detail_stack(p))
            self._detail_pages[key] = page
        return page

    def _fit_detail_stack(self, page=None):
        """Size the stack for the shown page, but never below the visible
        area: then switching between pages that fit leaves its height alone
        (a height change re-lays out every page and the canvas: ~40 ms)."""
        page = page or self._shown_page
        if page is None or page is not self._shown_page or self._detail_stack is None:
            return
        height = max(1, page.winfo_reqheight(), self._detail_scroll.canvas.winfo_height())
        if int(self._detail_stack.cget("height")) != height:
            self._detail_stack.configure(height=height)

    def _build_detail(self):
        """Show the selected dataset's page: raise it over the others."""
        if self._detail_stack is None:
            self._reset_detail_pages()
        page = self._detail_page(self.selected)
        page.tkraise()
        self._shown_page = page
        self._fit_detail_stack(page)
        if self._detail_scroll.canvas.yview()[0] > 0:
            self._detail_scroll.canvas.yview_moveto(0)
        callback = getattr(self, "on_details_changed", None)
        if callback is not None:
            self.after_idle(callback)

    def details_nav_area(self):
        """(frame holding the Selected Dataset panel's clickables, its scroll
        canvas, the scrolled frame) for the hub's keyboard navigation (D)."""
        return self._shown_page, self._detail_scroll.canvas, self._detail

    def _fill_detail(self, inner, key):
        bg = SIDE_PANEL_BG
        ds = dm.find(self.data["datasets"], key) if key else None
        if ds is None:
            self._wrapped(inner, "Select a dataset in the map.", fg=COLORS["text_secondary"])
            return

        tk.Label(inner, text=f"{ds['icon']}  {ds['name']}".strip(), font=self._f_head,
                 fg=COLORS["text_primary"], bg=bg, anchor="w").pack(fill=tk.X, pady=(6, 0))
        if ds.get("description"):
            self._wrapped(inner, ds["description"], fg=COLORS["text_secondary"], font=self._f_sub)
        actions = tk.Frame(inner, bg=bg)
        actions.pack(fill=tk.X, pady=(8, 0))
        self._chip(actions, "Edit", lambda: self._edit_dataset(ds), bg=bg).pack(side=tk.LEFT)
        if ds.get("app") and self._launch_app:
            self._chip(actions, f"Launch {ds['app']} ↗", lambda: self._launch_app(ds["app"]),
                       fg=self._accent, bg=bg).pack(side=tk.LEFT, padx=(6, 0))
        # A device's own apps: the one that configures it, and its utility
        # (Wacom: Tablet Properties, the preferences backup tool). On a line
        # of their own when there's an app to launch too: the panel is narrow
        device_apps = [(f, ds[f]) for f in ("configure", "utility") if ds.get(f)]
        if device_apps:
            line = actions
            if ds.get("app") and self._launch_app:
                line = tk.Frame(inner, bg=bg)
                line.pack(fill=tk.X, pady=(6, 0))
            for i, (f, path) in enumerate(device_apps):
                chip = self._chip(line, f"{hw.app_label(ds, f)} ↗", lambda p=path: self._open(p),
                                  fg=self._accent, bg=bg)
                chip.pack(side=tk.LEFT, padx=(0 if i == 0 and line is not actions else 6, 0))
                self._hover_status(chip, f"Run {path}")
        # The app's folders on a line of their own: the side panel is too
        # narrow for them next to Edit and Launch
        names = {"program": "Program folder", "appdata": "AppData folder"}
        folders = self._app_dirs(ds)
        links = [(names[kind], folders[kind]) for kind in ("program", "appdata") if folders.get(kind)]
        if links:
            line = tk.Frame(inner, bg=bg)
            line.pack(fill=tk.X, pady=(6, 0))
            for i, (text, path) in enumerate(links):
                chip = self._chip(line, text, lambda p=path: self._open(p), bg=bg)
                chip.pack(side=tk.LEFT, padx=(0 if i == 0 else 6, 0))
                self._hover_status(chip, f"Open {path}")

        rows = [r for r in (self._resolve_tool(ref) for ref in ds["tools"]) if r]
        used = {p["transport"] for p in ds["places"] if p["transport"]}
        for t in self.data["transports"]:
            if t["key"] in used and t.get("tool"):
                r = self._resolve_tool(t["tool"])
                if r and all(r[:3] != x[:3] for x in rows):
                    rows.append(r)
        self._section(inner, "TOOLS")
        if not rows:
            self._wrapped(inner, "No tools linked. Add some with Edit.", fg=COLORS["text_secondary"],
                          font=self._f_sub)
        tools = tk.Frame(inner, bg=bg)
        tools.pack(fill=tk.X)
        for category_key, script_key, subcat_key, script_data in rows:
            self._make_tool_row(tools, category_key, script_key, subcat_key, script_data)

        self._section(inner, "WHERE IT LIVES")
        if not ds["places"]:
            self._wrapped(inner, "Not mapped yet. Click a cell in its row.", fg=COLORS["text_secondary"],
                          font=self._f_sub)
        order = [l["key"] for l in self.data["locations"]]
        for place in sorted(ds["places"], key=lambda p: order.index(p["location"])):
            self._place_row(inner, ds, place)

        self._pipeline_section(inner, ds)

        warnings = dm.warnings_for(ds, {l["key"]: l["name"] for l in self.data["locations"]},
                                   dm.group_kind(self.data, ds))
        if warnings:
            self._section(inner, "SETUP GAPS")
            for w in warnings:
                self._wrapped(inner, f"⚠  {w}", fg=COLORS["warning"], font=self._f_sub)

        self._section(inner, "NOTES")
        if ds.get("notes"):
            self._wrapped(inner, ds["notes"])
        else:
            self._wrapped(inner, "Nothing written down yet. Use Edit to note what you'd forget: "
                                 "server addresses, database names, why it's set up this way.",
                          fg=COLORS["text_secondary"], font=self._f_sub)

    def _wrapped(self, parent, text, fg=None, font=None, indent=0):
        label = tk.Label(parent, text=text, font=font or self._f_body, bg=SIDE_PANEL_BG,
                         fg=fg or COLORS["text_primary"], anchor="w", justify="left",
                         wraplength=self._wrap() - indent)
        label.indent = indent
        label.pack(fill=tk.X)
        self._wrap_labels.append(label)
        return label

    def _section(self, parent, text):
        tk.Label(parent, text=text, font=self._f_section, fg=COLORS["text_secondary"],
                 bg=SIDE_PANEL_BG, anchor="w").pack(fill=tk.X, pady=(16, 4))

    def _place_row(self, parent, ds, place):
        bg = SIDE_PANEL_BG
        loc = dm.find(self.data["locations"], place["location"])
        transport = dm.find(self.data["transports"], place["transport"])
        glyph, role_label, _ = dm.ROLES[place["role"]]
        row = tk.Frame(parent, bg=bg, cursor="hand2")
        row.pack(fill=tk.X, pady=(0, 6))
        top = tk.Frame(row, bg=bg)
        top.pack(fill=tk.X)
        g = tk.Label(top, text=glyph, font=self._f_body, fg=ROLE_COLORS[place["role"]], bg=bg, width=2)
        g.pack(side=tk.LEFT)
        name = tk.Label(top, text=f"{loc['icon']} {loc['name']}".strip(), font=self._f_body_bold,
                        fg=COLORS["text_primary"], bg=bg)
        name.pack(side=tk.LEFT)
        body = tk.Frame(row, bg=bg)
        body.pack(fill=tk.X, padx=(24, 0))
        widgets = [row, top, g, name, body]
        widgets.append(self._wrapped(body, role_label + (f" via {transport['name']}" if transport else ""),
                                     fg=COLORS["text_secondary"], font=self._f_sub, indent=24))
        if place["path"]:
            path = self._wrapped(body, place["path"], fg=self._accent, font=self._f_sub, indent=24)
            path.configure(cursor="hand2")
            path.bind("<Button-1>", lambda _e, p=place["path"]: self._open(p))
        if place["notes"]:
            widgets.append(self._wrapped(body, place["notes"], fg=COLORS["text_secondary"],
                                         font=self._f_sub, indent=24))
        for w in widgets:
            w.bind("<Button-1>", lambda _e: self._edit_place(ds, loc))

    def _open(self, path):
        expanded = hw.expand(path)
        if os.path.exists(expanded):
            open_path(expanded)
        else:
            self._status(f"{path} isn't reachable from this machine", "warning")
        return "break"

    # ------------------------------------------------------------ editing

    def _select(self, key):
        """Select a dataset: repaint the old and new rows and fill the
        Selected Dataset panel. The map itself is not rebuilt."""
        if key == self.selected and self._shown_page is not None:
            return
        previous, self.selected = self.selected, key
        if previous is not None:
            self._paint_row(previous)
        self._paint_row(key)
        self._build_detail()
        self._scroll_into_view(key)

    def _scroll_into_view(self, key):
        """Scroll the map just enough for the selected row to show."""
        row = self._rows.get(key)
        if row is None:
            return
        # The map's layout doesn't change on a selection, so its geometry is
        # already current: no update_idletasks (a full layout pass, slow).
        canvas = self._scroll.canvas
        total = self._content.winfo_height()
        view = canvas.winfo_height()
        if total <= view or total <= 1:
            return
        widget = row["name"]
        top = widget.winfo_y() + widget.master.winfo_y()   # cell in grid, grid in content
        bottom = top + widget.winfo_height()
        shown_top = canvas.canvasy(0)
        if top < shown_top:
            canvas.yview_moveto(top / total)
        elif bottom > shown_top + view:
            canvas.yview_moveto((bottom - view) / total)

    # --------------------------------------------- hub keyboard navigation

    def focus_map(self):
        """Take keyboard focus (hub: D into the right-hand panel) and make
        sure a dataset is selected, so the arrows have a start."""
        self.focus_set()
        if self.selected is None and self.data["datasets"]:
            self._select(self.data["datasets"][0]["key"])

    def move_selection(self, step):
        """Up/Down: select the previous/next dataset (stops at the ends)."""
        keys = [ds["key"] for ds in self.data["datasets"]]
        if not keys:
            return
        index = keys.index(self.selected) if self.selected in keys else -1
        target = max(0, min(len(keys) - 1, index + step))
        if index == -1:
            target = 0
        if keys[target] != self.selected:
            self._select(keys[target])

    def _edit_place(self, ds, loc):
        result = PlaceDialog(self, ds["name"], loc["name"], dm.place_at(ds, loc["key"]),
                             self.data["transports"]).show()
        if result is None:
            return
        target = dm.find(self.data["datasets"], ds["key"])
        dm.set_place(target, None if result == "remove" else result, loc["key"])
        self.selected = ds["key"]
        self._save(f"{ds['name']} on {loc['name']} saved")

    def _new_dataset(self, group=None):
        """＋ Dataset: into ``group`` (a group header's ＋), else into the
        selected dataset's group."""
        if group is None:
            current = dm.find(self.data["datasets"], self.selected) if self.selected else None
            group = current["group"] if current else ""
        self._edit_dataset(None, group)

    def _edit_dataset(self, ds, group=""):
        groups = [(g["key"], f"{g['icon']}  {g['name']}".strip()) for g in self.data["groups"]]
        folders = None
        if self._pipeline_root is not None:
            folders = sorted((f.name for f in self._pipeline.values()), key=str.lower)
        hardware_folders = None
        if self._hardware_root is not None:
            hardware_folders = sorted((f.name for f in self._hardware.values()), key=str.lower)
        result = DatasetDialog(self, ds, [d["key"] for d in self.data["datasets"]],
                               self._app_names(), self._tool_refs(), groups, group,
                               pipeline_folders=folders, pipeline_root=self._root_path(),
                               hardware_folders=hardware_folders,
                               hardware_root=self._hardware_path(),
                               group_kinds={g["key"]: g["kind"] for g in self.data["groups"]}).show()
        if result is None:
            return
        was_hardware = ds is not None and dm.group_kind(self.data, ds) == "hardware"
        if result == "delete":
            self.data["datasets"] = [d for d in self.data["datasets"] if d["key"] != ds["key"]]
            self.selected = self.data["datasets"][0]["key"] if self.data["datasets"] else None
            message = f"{ds['name']} removed"
            if ds.get("folder") and not was_hardware:
                # Else the next scan adds it right back. The files stay.
                pf.ignore_folder(self.data, ds["folder"])
                message += (f"; its folder {ds['folder']} is left alone and won't be added again "
                            "(link it from a dataset's Edit to bring it back)")
            self._save(message)
            return
        message = f"{result['name']} saved"
        if dm.group_kind(self.data, result) == "hardware":
            # A device Fastrack knows: fill in its driver/preferences folders
            # and utility, when it's new or just got linked to its folder
            if ds is None or not was_hardware or result.get("folder") != (ds or {}).get("folder"):
                filled = hw.apply_preset(result)
                if any(f in filled for f in hw.PATH_FIELDS):
                    message += "; found its driver and preferences on this machine"
        elif result.get("folder"):
            pf.unignore_folder(self.data, result["folder"])
        existing = dm.find(self.data["datasets"], result["key"])
        if existing:
            existing.update(result)
        else:
            self.data["datasets"].append(result)
        self.selected = result["key"]
        self._save(message)

    def _edit_groups(self, select_key=None):
        kinds = [(k, label) for k, (label, _hint) in dm.GROUP_KINDS.items()]
        fields = [("name", "Name", "entry", None), ("icon", "Icon", "short", None),
                  ("kind", "Kind", "dropdown", (kinds, False)),
                  ("description", "Description", "entry", None), ("notes", "Notes", "text", None)]
        self._edit_list("groups", "Groups", "How the datasets are split up",
                        "Sections of the matrix, in this order. Kind: personal data is a collection "
                        "that is yours; a software setup is what an app works from (presets, configs); "
                        "hardware is a device and its folder of drivers and preference backups. "
                        "Deleting a group moves its datasets to the first one left.",
                        fields, "New group", select_key, dm.remove_group,
                        new_defaults={"kind": "data"})

    def _edit_locations(self, select_key=None):
        fields = [("name", "Name", "entry", None), ("icon", "Icon", "short", None),
                  ("address", "Address", "entry", None), ("notes", "Notes", "text", None)]
        self._edit_list("locations", "Locations", "Where data can live",
                        "Machines, servers, phones, cloud accounts, drives. They're the matrix's "
                        "columns, in this order. Address is a hostname, IP or URL.",
                        fields, "New location", select_key, dm.remove_location)

    def _edit_transports(self, select_key=None):
        apps = [(n, n) for n in self._app_names()]
        tools = [(tuple(r), l) for r, l in self._tool_refs()]
        fields = [("name", "Name", "entry", None), ("icon", "Icon", "short", None),
                  ("app", "App", "dropdown", (apps, False)),
                  ("tool", "Tool", "dropdown", (tools, True)),
                  ("notes", "Notes", "text", None)]
        self._edit_list("transports", "Transports", "What moves your data",
                        "Sync services, copy jobs, cables, shared databases. A linked tool shows up "
                        "on every dataset that uses this transport.",
                        fields, "New transport", select_key, dm.remove_transport)

    def _edit_list(self, field, title, heading, sub, fields, new_label, select_key, remove,
                   new_defaults=None):
        items = self.data[field]
        dialog = ListManagerDialog(self, title, heading, sub, items, fields, new_label, new_defaults)
        if select_key:
            index = next((i for i, it in enumerate(items) if it["key"] == select_key), None)
            if index is not None:
                dialog._select(index)
        result = dialog.show()
        if result is None:
            return
        kept = {i["key"] for i in result}
        for item in items:
            if item["key"] not in kept:
                remove(self.data, item["key"])
        self.data[field] = result
        self._save(f"{title} saved")

    # ----------------------------------------------------- pipeline files

    def _root_path(self) -> str:
        if self._pipeline_root is None:
            return ""
        try:
            return os.path.expandvars(self._pipeline_root() or "")
        except Exception:
            return ""

    def _hardware_path(self) -> str:
        if self._hardware_root is None:
            return ""
        try:
            return hw.expand(self._hardware_root() or "")
        except Exception:
            return ""

    def _is_hardware(self, ds) -> bool:
        return dm.group_kind(self.data, ds) == "hardware"

    def _folder_root(self, ds) -> str:
        """Where ``ds``'s folder is: the hardware path for a device, else
        the software path."""
        return self._hardware_path() if self._is_hardware(ds) else self._root_path()

    def _app_dirs(self, ds) -> dict:
        """{"program", "appdata"} folders for ``ds``: what was set by hand
        (a device driver the catalog doesn't know) wins over what the
        catalog app's install says."""
        out = dict(self._folders.get(ds.get("app", ""), {}))
        for field, kind in (("program_dir", "program"), ("settings_dir", "appdata")):
            if ds.get(field):
                out[kind] = ds[field]
        return out

    def _pipeline_hint(self) -> str:
        parts = []
        if self._pipeline_root is not None:
            root = self._root_path() or "(no software path set)"
            text = f"Rescan {root}: every folder there is a software setup"
            ignored = self.data.get("ignored_folders", [])
            if ignored:
                text += f" (not shown, deleted: {', '.join(ignored)})"
            parts.append(text)
        if self._hardware_root is not None:
            parts.append(f"reread the device folders in {self._hardware_path() or '(no hardware path set)'}")
        return "  ·  ".join(parts)

    def rescan_pipeline(self, announce=False):
        """Read the pipeline root off the UI thread, then add a dataset for
        each new folder (see _apply_scan)."""
        if self._pipeline_state == "scanning" or self._hardware_state == "scanning":
            return
        if self._pipeline_root is None and self._hardware_root is None:
            return
        root = self._root_path()
        hardware_root = self._hardware_path()
        if self._pipeline_root is not None:
            self._pipeline_state = "scanning"
        if self._hardware_root is not None:
            self._hardware_state = "scanning"
        if announce:
            self._status(f"Scanning {' and '.join(p for p in (root, hardware_root) if p)}...")

        def work():
            folders = pf.scan(root) if self._pipeline_root is not None else None
            devices = pf.scan(hardware_root) if self._hardware_root is not None else None
            try:
                apps = list(self._app_names())
            except Exception:
                apps = []
            dirs = {}
            if self._app_folders is not None:
                for app in apps:
                    try:
                        found = self._app_folders(app)
                    except Exception:
                        found = None
                    if found:
                        dirs[app] = found
            return folders, devices, apps, dirs

        def then(result):
            folders, devices, apps, dirs = result
            self._folders = dirs
            if self._hardware_root is not None:
                self._hardware_state = "offline" if devices is None else "ok"
                self._hardware = {f.name.lower(): f for f in devices or []}
            self._apply_scan(root, folders, apps, announce)

        self._in_background(work, then)

    def _in_background(self, work, then):
        """Run ``work()`` on a thread and ``then(result)`` on the UI thread.
        Tk must only be touched from its own thread, so the UI side polls
        for the result instead of the thread calling into Tk."""
        box = []
        threading.Thread(target=lambda: box.append(work()), daemon=True).start()

        def poll():
            try:
                if not self.winfo_exists():
                    return
            except tk.TclError:
                return  # the panel closed meanwhile
            if box:
                then(box[0])
            else:
                self.after(40, poll)

        self.after(40, poll)

    def _apply_scan(self, root, folders, apps, announce):
        if self._refreshing:
            # Mid-build (the hub's preload): don't change the data under it
            self.after(150, lambda: self._apply_scan(root, folders, apps, announce))
            return
        if self._pipeline_root is None:
            pass  # hardware only: no software folders to read or merge
        elif folders is None:
            self._pipeline_state, self._pipeline = "offline", {}
        else:
            self._pipeline_state = "ok"
            self._pipeline = {f.name.lower(): f for f in folders}
        changes = []
        # A map that couldn't be read is never saved over from here
        if folders is not None and not self.data.get("_load_error"):
            changes = pf.merge(self.data, [f.name for f in folders], apps, root)
        message = "Pipeline files: " + "; ".join(changes)
        if not self._built:
            # Not drawn yet (the hub builds it later): just keep the data
            if changes:
                try:
                    dm.save(self.data, self._map_file)
                    self.data = dm.load(self._map_file)
                    self._status(message, "success")
                except OSError as exc:
                    self._status(f"Couldn't save data map: {exc}", "error")
            return
        if changes:
            self._save(message)
            return
        self._refresh_row_links()
        self._reset_detail_pages()
        self._build_detail()
        if announce:
            if self._pipeline_root is not None and folders is None:
                self._status(f"{root or 'The software path'} isn't reachable from this machine", "warning")
            elif self._hardware_state == "offline":
                self._status(f"{self._hardware_path() or 'The hardware path'} isn't reachable "
                             "from this machine", "warning")
            else:
                parts = []
                if folders is not None:
                    parts.append(f"{len(folders)} software folders in {root}")
                if self._hardware_state == "ok":
                    parts.append(f"{len(self._hardware)} device folders in {self._hardware_path()}")
                self._status("Folders up to date: " + ", ".join(parts), "success")

    def _pipeline_section(self, inner, ds):
        """PIPELINE FILES: the dataset's folder under the software path (the
        hardware path for a device), its top-level contents and ways to add
        to it. Shown for datasets with a folder and for every
        software-setup and hardware dataset (to create one)."""
        kind = dm.group_kind(self.data, ds)
        hardware = kind == "hardware"
        if (self._hardware_root if hardware else self._pipeline_root) is None:
            return
        folder = ds.get("folder", "")
        if not folder and kind not in ("software", "hardware"):
            return
        bg = SIDE_PANEL_BG
        root = self._folder_root(ds)
        where = root or ("the hardware path" if hardware else "the software path")
        self._section(inner, "PIPELINE FILES")
        if not folder:
            self._wrapped(inner, f"No folder for {ds['name']} in {where} yet."
                          + (" Pick one with Edit, or:" if hardware else ""),
                          fg=COLORS["text_secondary"], font=self._f_sub)
            bar = tk.Frame(inner, bg=bg)
            bar.pack(fill=tk.X, pady=(6, 0))
            self._chip(bar, "＋ Create folder", lambda: self._create_pipeline_folder(ds),
                       bg=bg).pack(side=tk.LEFT)
            return

        path = pf.folder_path(root, folder)
        link = self._wrapped(inner, path, fg=self._accent, font=self._f_sub)
        link.configure(cursor="hand2")
        link.bind("<Button-1>", lambda _e: self._open(path))
        state = self._hardware_state if hardware else self._pipeline_state
        if state in ("idle", "scanning"):
            self._wrapped(inner, "Reading the folder...", fg=COLORS["text_secondary"], font=self._f_sub)
            return
        if state == "offline":
            self._wrapped(inner, f"⚠  {root} isn't reachable from this machine", fg=COLORS["warning"],
                          font=self._f_sub)
            return
        found = (self._hardware if hardware else self._pipeline).get(folder.lower())
        bar = tk.Frame(inner, bg=bg)
        if found is None:
            self._wrapped(inner, "⚠  The folder isn't there (renamed or moved?)", fg=COLORS["warning"],
                          font=self._f_sub)
            bar.pack(fill=tk.X, pady=(6, 0))
            self._chip(bar, "＋ Create folder", lambda: self._create_pipeline_folder(ds),
                       bg=bg).pack(side=tk.LEFT)
            return

        listing = tk.Frame(inner, bg=bg)
        listing.pack(fill=tk.X, pady=(4, 0))
        if not found.entries:
            self._wrapped(listing, "Empty: add files below", fg=COLORS["text_secondary"], font=self._f_sub)
        shown = 14
        for entry in found.entries[:shown]:
            self._pipeline_entry_row(listing, path, entry)
        if len(found.entries) > shown:
            more = self._wrapped(listing, f"+ {len(found.entries) - shown} more: open the folder",
                                 fg=COLORS["text_secondary"], font=self._f_sub)
            more.configure(cursor="hand2")
            more.bind("<Button-1>", lambda _e: self._open(path))

        bar.pack(fill=tk.X, pady=(8, 0))
        self._chip(bar, "Open folder", lambda: self._open(path), bg=bg).pack(side=tk.LEFT)
        self._chip(bar, "＋ Files", lambda: self._add_pipeline_files(ds, path, False),
                   bg=bg).pack(side=tk.LEFT, padx=(6, 0))
        self._chip(bar, "＋ Folder", lambda: self._add_pipeline_files(ds, path, True),
                   bg=bg).pack(side=tk.LEFT, padx=(6, 0))

    def _pipeline_entry_row(self, parent, folder, entry):
        bg = SIDE_PANEL_BG
        row = tk.Frame(parent, bg=bg, cursor="hand2")
        row.pack(fill=tk.X)
        name = tk.Label(row, text=f"{'📁' if entry.is_dir else '📄'}  {entry.name}", font=self._f_sub,
                        fg=COLORS["text_primary"], bg=bg, anchor="w")
        name.pack(side=tk.LEFT, fill=tk.X, expand=True)
        widgets = [row, name]
        if not entry.is_dir:
            size = tk.Label(row, text=pf.human_size(entry.size), font=self._f_small,
                            fg=COLORS["text_secondary"], bg=bg)
            size.pack(side=tk.RIGHT)
            widgets.append(size)
        target = os.path.join(folder, entry.name)

        def enter(_e):
            for w in widgets:
                w.configure(bg=COLORS["bg_hover"])
            self._status(target)

        def leave(_e):
            for w in widgets:
                w.configure(bg=bg)

        for w in widgets:
            w.bind("<Button-1>", lambda _e: self._open(target))
            w.bind("<Enter>", enter)
            w.bind("<Leave>", leave)

    def _create_pipeline_folder(self, ds):
        hardware = self._is_hardware(ds)
        root = self._folder_root(ds)
        if not root:
            self._status(f"No {'hardware' if hardware else 'software'} path set (Settings > Paths)",
                         "warning")
            return
        name = ds.get("folder") or ds["name"]
        try:
            path = pf.create_folder(root, name)
        except (OSError, ValueError) as exc:
            self._status(f"Couldn't create the folder: {exc}", "error")
            return
        target = dm.find(self.data["datasets"], ds["key"])
        target["folder"] = os.path.basename(path)
        if not hardware:
            pf.unignore_folder(self.data, target["folder"])
        self.selected = ds["key"]
        self._save(f"Created {path}")
        self.rescan_pipeline()

    def _add_pipeline_files(self, ds, dest, folder):
        """Copy picked files (or one folder) into the dataset's pipeline
        folder, off the UI thread: a NAS copy of an installer takes a while.
        Nothing there is overwritten (copy_into numbers a clashing name)."""
        if self._pipeline_busy:
            self._status("Still copying the last files...", "warning")
            return
        if folder:
            picked = filedialog.askdirectory(parent=self, title=f"Add a folder to {ds['name']}")
            sources = [picked] if picked else []
        else:
            sources = list(filedialog.askopenfilenames(parent=self, title=f"Add files to {ds['name']}"))
        if not sources:
            return
        self._pipeline_busy = True
        self._status(f"Copying {len(sources)} item(s) to {dest}...")

        def work():
            try:
                made = pf.copy_into(dest, sources)
                return f"Added {len(made)} item(s) to {ds['name']}'s pipeline files", "success"
            except (OSError, shutil.Error) as exc:
                return f"Copy to {dest} failed: {exc}", "error"

        def done(result):
            self._pipeline_busy = False
            self._status(*result)
            self.rescan_pipeline()

        self._in_background(work, done)

    # ------------------------------------------- folder shortcuts in rows

    def _row_link_targets(self, ds):
        """(text, path, hint) for the shortcuts in a dataset's row, in
        LINK_SLOTS order: its pipeline files (P:\\Software, or P:\\Hardware
        for a device), its app's program (install) folder, its settings
        folder (AppData; Documents for some apps) and a device's settings
        app."""
        out = []
        root = self._folder_root(ds)
        if ds.get("folder") and root:
            path = pf.folder_path(root, ds["folder"])
            out.append(("Pipeline", path, f"{ds['name']} pipeline files: {path}"))
        folders = self._app_dirs(ds)
        who = ds.get("app") or ds["name"]
        if folders.get("program"):
            out.append(("Program", folders["program"], f"{who} is installed in {folders['program']}"))
        if folders.get("appdata"):
            out.append(("AppData", folders["appdata"], f"{who} keeps its settings in {folders['appdata']}"))
        if ds.get("configure"):
            out.append(("Configure", ds["configure"],
                        f"{hw.app_label(ds, 'configure')}: {ds['configure']}"))
        return out

    def _slot_width(self, slot):
        """The width of ``slot``'s column: what its chip asks for (measured
        on a real chip, borders included) plus the 4px gap before it."""
        widths = self.__dict__.setdefault("_slot_widths", {})
        if slot not in widths:
            probe = tk.Label(self, text=slot, font=self._f_small, padx=6, pady=1, highlightthickness=1)
            widths[slot] = probe.winfo_reqwidth() + 4
            probe.destroy()
        return widths[slot]

    def _link_slots(self):
        """The row shortcut slots in use: Configure only when some dataset
        has a settings app."""
        if any(ds.get("configure") for ds in self.data["datasets"]):
            return LINK_SLOTS
        return tuple(s for s in LINK_SLOTS if s != "Configure")

    def _fill_row_links(self, ds):
        row = self._rows.get(ds["key"])
        if row is None:
            return
        for chip in row["link_chips"]:
            chip.destroy()
        row["link_chips"] = []
        bg = self._row_bg(ds["key"])
        links = row["links"]
        # One fixed-width column per slot, empty ones included, so every
        # chip lines up with its kind in the other rows
        slots = self._link_slots()
        for i, slot in enumerate(slots):
            links.grid_columnconfigure(i, minsize=self._slot_width(slot))
        for i in range(len(slots), len(LINK_SLOTS)):
            links.grid_columnconfigure(i, minsize=0)
        for text, path, hint in self._row_link_targets(ds):
            if text not in slots:
                continue
            # Configure runs the device's settings app instead of opening a
            # folder: it gets the accent colour to tell it apart
            action = text == "Configure"
            fg = self._accent if action else COLORS["text_secondary"]
            hover = COLORS["text_primary"] if action else self._accent
            chip = tk.Label(links, text=text, font=self._f_small, fg=fg,
                            bg=bg, padx=6, pady=1, cursor="hand2", highlightthickness=1,
                            highlightbackground=self._accent if action else COLORS["border"])
            chip.grid(row=0, column=slots.index(text), sticky="ew", padx=(4, 0))
            chip.bind("<Button-1>", lambda _e, p=path: self._open(p))
            verb = "click to run" if action else "click to open"
            chip.bind("<Enter>", lambda _e, c=chip, h=hint, v=verb, f=hover: (
                c.configure(fg=f), self._status(f"{h}  ·  {v}")))
            chip.bind("<Leave>", lambda _e, c=chip, f=fg: c.configure(fg=f))
            row["link_chips"].append(chip)

    def _refresh_row_links(self):
        for ds in self.data["datasets"]:
            self._fill_row_links(ds)
