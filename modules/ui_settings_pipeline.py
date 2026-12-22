"""
UI Settings Pipeline - the Pipeline tab: sidebar sections and items, and folder templates.
"""

import os
import tkinter as tk
from tkinter import ttk, messagebox, font

from ui_theme import COLORS
from shared_color_button import make_button


class PipelineSettingsMixin:
    """Sidebar layout editor and folder templates."""

    # ------------------------------------------------------------------
    # Folder Templates tab
    # ------------------------------------------------------------------
    # One row per creatable folder structure (category/subtype that has a
    # tree_template in pipeline_categories). The tree itself is never shown
    # here -- the button opens the plain-text template file in the default
    # editor. Edits take effect the next time a project is created.

    _TEMPLATE_SKELETON = (
        "# Folder template: {name}\n"
        "# One folder per line; indent (4 spaces) to nest. Lines starting with # are ignored.\n"
        "# Append [CONDITIONAL:tag] to make a folder optional. YYY-MM-DD is replaced by the date.\n"
        "\n"
        "00_Incoming\n"
        "01_Production\n"
        "    Example_Subfolder\n"
        "02_Outgoing\n"
        "_LIBRARY\n"
    )

    @staticmethod
    def _templates_dir():
        return os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates")

    def _template_folder_count(self, fname):
        try:
            from shared_folder_tree_parser import parse_tree_file
            return len(parse_tree_file(os.path.join(self._templates_dir(), fname)))
        except Exception:
            return None

    def _open_template_file(self, fname):
        path = os.path.join(self._templates_dir(), fname)
        if not os.path.isfile(path):
            messagebox.showerror("Template missing", f"File not found:\n{path}", parent=self.dialog)
            return
        try:
            os.startfile(path)
        except OSError as e:
            messagebox.showerror("Open failed", f"Could not open {fname}:\n{e}", parent=self.dialog)

    def _open_templates_dir(self):
        try:
            os.startfile(self._templates_dir())
        except OSError as e:
            messagebox.showerror("Open failed", str(e), parent=self.dialog)

    def _new_template(self):
        import re
        from tkinter import simpledialog
        raw = simpledialog.askstring(
            "New folder template",
            "Name for the new template (e.g. 'podcast'):",
            parent=self.dialog)
        if not raw:
            return
        slug = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")
        if not slug:
            messagebox.showerror("Invalid name", "Use letters or digits.", parent=self.dialog)
            return
        fname = f"{slug}_structure.txt"
        path = os.path.join(self._templates_dir(), fname)
        if os.path.exists(path):
            messagebox.showerror("Already exists", f"{fname} already exists.", parent=self.dialog)
            return
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(self._TEMPLATE_SKELETON.format(name=fname))
        except OSError as e:
            messagebox.showerror("Create failed", str(e), parent=self.dialog)
            return
        if hasattr(self, "_pipeline_list"):
            self._pipeline_refresh()
        self._open_template_file(fname)
        messagebox.showinfo(
            "Template created",
            f"{fname} was created and opened for editing.\n\n"
            "To make it selectable in the New Project flow, set its filename as "
            "\"tree_template\" on a subtype in modules/pipeline_categories.py.",
            parent=self.dialog)

    # ------------------------------------------------------------------
    # Pipeline tab: the hub sidebar's sections and items, plus the folder
    # templates of each item
    # ------------------------------------------------------------------
    # Edits go to a working copy (self._layout) and are written on Save
    # (pipeline_layout.save_layout), after which the hub rebuilds its
    # sidebar (on_pipeline_saved). Folder templates are separate files and
    # open in the default editor; edits to them apply to the next project.

    ICON_CHOICES = (
        "🎬 🎞️ 🎨 🖼️ 💫 📸 📷 🎥 ⚡ 🎮 🕹️ 🎵 🎧 🎛️ 🎙️ 🔊 🎹 🥁 "
        "🛠️ 🔧 🪚 🧱 🖨️ 📐 🌐 💻 🖥️ 📱 💼 📊 🧾 💰 🗂️ 📁 🗃️ 💾 "
        "🗄️ ☁️ 🔄 ✍️ 📝 📓 📚 💡 🧪 🧩 🎯 ⭐ 🔥 🌱 🏠 🚀 "
        "🎭 🎤 🎸 🧵 🪴 🍳 🏃 ✈️ 🗺️ 🧭 📦 🔒 🧠 👥").split()

    # (Tk draws emoji in one colour, tinted like the sidebar's icons, so
    # glyphs that differ only in colour -- the coloured circles -- are left out.)

    def _category_templates(self):
        """{category: [((icon, label), filename)]} of every linked folder
        template, plus the set of linked filenames."""
        from pipeline_categories import CATEGORIES, all_creative_subtype_pairs
        out, seen = {}, set()
        for cat, sub in all_creative_subtype_pairs():
            s = CATEGORIES[cat]["subtypes"][sub]
            out.setdefault(cat, []).append(
                ((s.get('emoji', ''), s.get('display_name', sub)), s["tree_template"]))
            seen.add(s["tree_template"])
        # Used outside the New Project flow (Invoice Manager bookkeeping folders)
        extra = "bookkeeping_structure.txt"
        if os.path.isfile(os.path.join(self._templates_dir(), extra)):
            out.setdefault("Business", []).append((("", "Bookkeeping (Invoice Manager)"), extra))
            seen.add(extra)
        return out, seen

    def _unlinked_templates(self, linked):
        try:
            names = sorted(os.listdir(self._templates_dir()))
        except OSError:
            names = []
        return [f for f in names if f.endswith("_structure.txt") and f not in linked]

    def _build_pipeline_tab(self, parent):
        """Build the Pipeline tab (see the section comment above)."""
        import pipeline_layout as pl
        self._pl = pl
        self._layout = pl.load_layout()
        self._layout_dirty = False
        self._pipeline_expanded = set()   # items whose templates are shown
        pad = 20

        tk.Label(
            parent,
            text=("How the hub's sidebar is laid out: rename its two sections, and give each item "
                  "its own name, icon,\ncolour and button style. A removed item keeps its tools and "
                  "projects, and can be restored here.\nChanges apply when you click Save."),
            font=font.Font(family="Segoe UI", size=10), fg=COLORS["text_secondary"],
            bg=COLORS["bg_primary"], justify="left",
        ).pack(anchor="w", padx=pad, pady=(10, 8))

        # Section names
        names = tk.Frame(parent, bg=COLORS["bg_primary"])
        names.pack(fill=tk.X, padx=pad, pady=(0, 8))
        label_font = font.Font(family="Segoe UI", size=10)
        self._section_title_vars = {}
        for col, key in enumerate(pl.SECTION_KEYS):
            tk.Label(names, text=f"{pl.section(pl.default_layout(), key)['title']} section name",
                     font=font.Font(family="Segoe UI", size=9), fg=COLORS["text_secondary"],
                     bg=COLORS["bg_primary"]).grid(row=0, column=col, sticky="w", padx=(0, 16))
            var = tk.StringVar(value=pl.section_title(self._layout, key))
            entry = tk.Entry(names, textvariable=var, font=label_font, width=24,
                             bg=COLORS["bg_card"], fg=COLORS["text_primary"],
                             insertbackground=COLORS["text_primary"], relief=tk.FLAT,
                             highlightthickness=1, highlightbackground=COLORS["border"],
                             highlightcolor=COLORS["accent"])
            entry.grid(row=1, column=col, sticky="w", padx=(0, 16), ipady=4)
            var.trace_add("write", lambda *_a, k=key, v=var: self._pipeline_set_title(k, v.get()))
            self._section_title_vars[key] = var

        actions = tk.Frame(parent, bg=COLORS["bg_primary"])
        actions.pack(fill=tk.X, padx=pad, pady=(4, 10))
        for text, cmd in (("Restore default layout", self._pipeline_restore_defaults),
                          ("New folder template...", self._new_template),
                          ("Open templates folder", self._open_templates_dir),
                          ("Refresh", lambda: self._pipeline_refresh())):
            make_button(
                actions, text=text, command=cmd,
                bg=COLORS["bg_secondary"], fg=COLORS["text_primary"],
                font=label_font, relief=tk.FLAT, cursor="hand2", padx=15, pady=6,
            ).pack(side=tk.LEFT, padx=(0, 10))

        body = tk.Frame(parent, bg=COLORS["bg_primary"])
        body.pack(fill=tk.BOTH, expand=True, padx=pad, pady=(0, 10))
        canvas = tk.Canvas(body, bg=COLORS["bg_primary"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        self._pipeline_list = tk.Frame(canvas, bg=COLORS["bg_primary"])
        self._pipeline_list.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win_id = canvas.create_window((0, 0), window=self._pipeline_list, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(win_id, width=e.width))
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self._pipeline_refresh()

    # -- editing -------------------------------------------------------

    def _pipeline_change(self, layout, rerender=True):
        self._layout = layout
        self._layout_dirty = True
        if rerender:
            self._pipeline_refresh()

    def _pipeline_set_title(self, key, title):
        self._layout = self._pl.set_section_title(self._layout, key, title)
        self._layout_dirty = True
        label = getattr(self, "_section_heading_labels", {}).get(key)
        if label is not None and label.winfo_exists():
            label.config(text=self._pipeline_heading_text(key))

    def _pipeline_heading_text(self, key):
        title = self._pl.section_title(self._layout, key).strip()
        title = title or self._pl.section(self._pl.default_layout(), key)["title"]
        n = len(self._pl.section_items(self._layout, key))
        return f"{title.upper()}  ·  {n}"

    def _pipeline_restore_defaults(self):
        if not messagebox.askyesno(
                "Restore default layout",
                "Put every category and operation back as FastRack ships them: "
                "original names, icons, colours, order and sections, with removed items restored?\n\n"
                "Folder templates are not changed. Nothing is saved until you click Save.",
                parent=self.dialog):
            return
        self._pipeline_change(self._pl.default_layout(), rerender=False)
        for key, var in self._section_title_vars.items():
            var.set(self._pl.section_title(self._layout, key))
        self._pipeline_refresh()

    def _pipeline_remove(self, cat_key):
        name = self._pl.item_value(self._layout, cat_key, "name")
        if not messagebox.askyesno(
                "Remove from sidebar",
                f"Remove {name} from the sidebar?\n\nIts tools, projects and folder templates "
                "stay as they are, and you can restore it here at any time.",
                parent=self.dialog):
            return
        self._pipeline_change(self._pl.remove_item(self._layout, cat_key))

    def _pipeline_pick_color(self, cat_key):
        from tkinter import colorchooser
        current = self._pl.item_value(self._layout, cat_key, "color")
        _rgb, picked = colorchooser.askcolor(color=current, parent=self.dialog,
                                             title="Choose colour")
        if picked:
            self._pipeline_change(self._pl.set_item_field(self._layout, cat_key, "color", picked))

    def _pipeline_pick_icon(self, cat_key, anchor):
        """A small window of icons to click, plus a field for any other
        emoji or character."""
        win = tk.Toplevel(self.dialog)
        win.title("Choose icon")
        win.configure(bg=COLORS["bg_primary"])
        win.transient(self.dialog)
        win.resizable(False, False)
        emoji_font = font.Font(family="Segoe UI Emoji", size=16)

        def choose(value):
            win.destroy()
            self._pipeline_change(self._pl.set_item_field(self._layout, cat_key, "icon", value))

        grid = tk.Frame(win, bg=COLORS["bg_primary"])
        grid.pack(padx=12, pady=(12, 6))
        cols = 10
        for i, glyph in enumerate(self.ICON_CHOICES):
            cell = tk.Label(grid, text=glyph, font=emoji_font, width=2, cursor="hand2",
                            bg=COLORS["bg_card"], fg=COLORS["text_primary"])
            cell.grid(row=i // cols, column=i % cols, padx=2, pady=2)
            cell.bind("<Button-1>", lambda _e, g=glyph: choose(g))
            cell.bind("<Enter>", lambda _e, c=cell: c.config(bg=COLORS["bg_hover"]))
            cell.bind("<Leave>", lambda _e, c=cell: c.config(bg=COLORS["bg_card"]))

        other = tk.Frame(win, bg=COLORS["bg_primary"])
        other.pack(fill=tk.X, padx=12, pady=(4, 12))
        tk.Label(other, text="Or type / paste one:", font=font.Font(family="Segoe UI", size=9),
                 fg=COLORS["text_secondary"], bg=COLORS["bg_primary"]).pack(side=tk.LEFT)
        var = tk.StringVar(value=self._pl.item_value(self._layout, cat_key, "icon"))
        entry = tk.Entry(other, textvariable=var, font=emoji_font, width=4,
                         bg=COLORS["bg_card"], fg=COLORS["text_primary"],
                         insertbackground=COLORS["text_primary"], relief=tk.FLAT)
        entry.pack(side=tk.LEFT, padx=8)
        entry.bind("<Return>", lambda _e: choose(var.get()))
        small = font.Font(family="Segoe UI", size=9)
        make_button(other, text="Use", command=lambda: choose(var.get()),
                    bg=COLORS["accent_dark"], fg="#ffffff", font=small, relief=tk.FLAT,
                    cursor="hand2", padx=10, pady=3).pack(side=tk.LEFT)
        make_button(other, text="Original", command=lambda: choose(""),
                    bg=COLORS["bg_secondary"], fg=COLORS["text_primary"], font=small,
                    relief=tk.FLAT, cursor="hand2", padx=10, pady=3).pack(side=tk.LEFT, padx=(6, 0))
        win.bind("<Escape>", lambda _e: win.destroy())

        win.update_idletasks()
        # Under the icon, kept on screen.
        x = anchor.winfo_rootx()
        y = anchor.winfo_rooty() + anchor.winfo_height() + 4
        x = max(0, min(x, win.winfo_screenwidth() - win.winfo_reqwidth()))
        if y + win.winfo_reqheight() > win.winfo_screenheight():
            y = max(0, anchor.winfo_rooty() - win.winfo_reqheight() - 4)
        win.geometry(f"+{x}+{y}")
        win.grab_set()
        win.focus_set()

    # -- rendering -----------------------------------------------------

    def _pipeline_refresh(self):
        frame = self._pipeline_list
        for w in frame.winfo_children():
            w.destroy()
        pl = self._pl
        head_font = font.Font(family="Segoe UI", size=9, weight="bold")
        templates, linked = self._category_templates()
        self._section_heading_labels = {}

        for s in self._layout["sections"]:
            key = s["key"]
            heading = tk.Label(frame, text=self._pipeline_heading_text(key), font=head_font,
                               fg=COLORS["text_secondary"], bg=COLORS["bg_primary"])
            heading.pack(anchor="w", pady=(6, 6))
            self._section_heading_labels[key] = heading
            other = next(k for k in pl.SECTION_KEYS if k != key)
            if not s["items"]:
                tk.Label(frame, text="Empty: move an item here with its → button.",
                         font=font.Font(family="Segoe UI", size=9, slant="italic"),
                         fg=COLORS["text_secondary"], bg=COLORS["bg_primary"]
                         ).pack(anchor="w", padx=12, pady=(0, 12))
            for i, cat_key in enumerate(s["items"]):
                self._pipeline_item_card(frame, cat_key, i, len(s["items"]), other,
                                         templates.get(cat_key, []))
            tk.Frame(frame, bg=COLORS["bg_primary"], height=12).pack()

        if self._layout["removed"]:
            tk.Label(frame, text="REMOVED FROM THE SIDEBAR", font=head_font,
                     fg=COLORS["text_secondary"], bg=COLORS["bg_primary"]
                     ).pack(anchor="w", pady=(6, 6))
            for cat_key in self._layout["removed"]:
                self._pipeline_removed_row(frame, cat_key)
            tk.Frame(frame, bg=COLORS["bg_primary"], height=12).pack()

        unlinked = self._unlinked_templates(linked)
        if unlinked:
            tk.Label(frame, text="⚠  TEMPLATES NOT LINKED TO A PROJECT TYPE YET", font=head_font,
                     fg=COLORS["text_secondary"], bg=COLORS["bg_primary"]
                     ).pack(anchor="w", pady=(6, 6))
            box = tk.Frame(frame, bg=COLORS["bg_card"])
            box.pack(fill=tk.X, pady=(0, 12))
            for fname in unlinked:
                self._pipeline_template_row(box, ("", fname), fname)

    def _pipeline_small_btn(self, parent, text, command, tip=None, fg=None, width=None):
        btn = tk.Label(parent, text=text, font=font.Font(family="Segoe UI", size=10),
                       fg=fg or COLORS["text_secondary"], bg=COLORS["bg_secondary"],
                       cursor="hand2", padx=6, pady=2, width=width)
        btn.bind("<Button-1>", lambda _e: command())
        btn.bind("<Enter>", lambda _e: btn.config(bg=COLORS["bg_hover"],
                                                  fg=COLORS["text_primary"]))
        btn.bind("<Leave>", lambda _e: btn.config(bg=COLORS["bg_secondary"],
                                                  fg=fg or COLORS["text_secondary"]))
        if tip:
            self._startup_attach_tooltip(btn, tip, "", delay_ms=350)
        return btn

    def _pipeline_item_card(self, parent, cat_key, index, count, other_section, templates):
        pl = self._pl
        bar_bg = COLORS["bg_secondary"]
        name_font = font.Font(family="Segoe UI", size=10, weight="bold")
        small_font = font.Font(family="Segoe UI", size=9)
        color = pl.item_value(self._layout, cat_key, "color")
        style = pl.item_style(self._layout, cat_key)
        expanded = cat_key in self._pipeline_expanded

        card = tk.Frame(parent, bg=COLORS["bg_primary"])
        card.pack(fill=tk.X, pady=(0, 6))
        bar = tk.Frame(card, bg=bar_bg)
        bar.pack(fill=tk.X)
        tk.Frame(bar, bg=color, width=5).pack(side=tk.LEFT, fill=tk.Y)

        def toggle(_e=None):
            self._pipeline_expanded.symmetric_difference_update({cat_key})
            self._pipeline_refresh()

        chevron = tk.Label(bar, text="▾" if expanded else "▸", width=2, cursor="hand2",
                           font=font.Font(family="Segoe UI", size=11), bg=bar_bg,
                           fg=COLORS["text_secondary"])
        chevron.pack(side=tk.LEFT, padx=(6, 0))
        chevron.bind("<Button-1>", toggle)

        icon_btn = tk.Label(bar, text=pl.item_value(self._layout, cat_key, "icon"),
                            font=font.Font(family="Segoe UI Emoji", size=14), width=2,
                            fg=color, bg=COLORS["bg_card"], cursor="hand2")
        icon_btn.pack(side=tk.LEFT, padx=(4, 6), pady=6)
        icon_btn.bind("<Button-1>", lambda _e: self._pipeline_pick_icon(cat_key, icon_btn))
        self._startup_attach_tooltip(icon_btn, "Choose icon", "", delay_ms=350)

        name_var = tk.StringVar(value=pl.item_value(self._layout, cat_key, "name"))
        name_entry = tk.Entry(bar, textvariable=name_var, font=name_font, width=18,
                              bg=COLORS["bg_card"], fg=COLORS["text_primary"],
                              insertbackground=COLORS["text_primary"], relief=tk.FLAT,
                              highlightthickness=1, highlightbackground=bar_bg,
                              highlightcolor=COLORS["accent"])
        name_entry.pack(side=tk.LEFT, ipady=3)
        name_var.trace_add("write", lambda *_a: self._pipeline_change(
            pl.set_item_field(self._layout, cat_key, "name", name_var.get()), rerender=False))

        swatch = tk.Frame(bar, bg=color, width=20, height=20, cursor="hand2",
                          highlightthickness=1, highlightbackground=COLORS["border"])
        swatch.pack(side=tk.LEFT, padx=(8, 0))
        swatch.bind("<Button-1>", lambda _e: self._pipeline_pick_color(cat_key))
        self._startup_attach_tooltip(swatch, "Choose colour", "", delay_ms=350)

        # Button style: segmented Tile | Banner
        seg = tk.Frame(bar, bg=COLORS["border"])
        seg.pack(side=tk.LEFT, padx=(12, 0))
        for value, text in ((pl.STYLE_TILE, "Tile"), (pl.STYLE_BANNER, "Banner")):
            on = value == style
            lbl = tk.Label(seg, text=text, font=small_font, padx=8, pady=2,
                           cursor="" if on else "hand2",
                           bg=COLORS["accent_dark"] if on else COLORS["bg_card"],
                           fg="#ffffff" if on else COLORS["text_secondary"])
            lbl.pack(side=tk.LEFT, padx=1, pady=1)
            if not on:
                lbl.bind("<Button-1>", lambda _e, v=value: self._pipeline_change(
                    pl.set_item_field(self._layout, cat_key, "style", v)))

        # Right-hand actions (packed right to left)
        self._pipeline_small_btn(bar, "✕", lambda: self._pipeline_remove(cat_key),
                                 tip="Remove from the sidebar").pack(side=tk.RIGHT, padx=(2, 8))
        other_title = pl.section_title(self._layout, other_section)
        self._pipeline_small_btn(
            bar, f"→ {other_title}", lambda: self._pipeline_change(
                pl.move_to_section(self._layout, cat_key, other_section)),
            tip=f"Move to {other_title}").pack(side=tk.RIGHT, padx=2)
        down = self._pipeline_small_btn(
            bar, "▼", lambda: self._pipeline_change(pl.move_item(self._layout, cat_key, 1)),
            tip="Move down")
        up = self._pipeline_small_btn(
            bar, "▲", lambda: self._pipeline_change(pl.move_item(self._layout, cat_key, -1)),
            tip="Move up")
        down.pack(side=tk.RIGHT, padx=2)
        up.pack(side=tk.RIGHT, padx=2)
        if index == count - 1:
            down.config(fg=COLORS["bg_hover"], cursor="")
            down.unbind("<Button-1>"); down.unbind("<Enter>"); down.unbind("<Leave>")
        if index == 0:
            up.config(fg=COLORS["bg_hover"], cursor="")
            up.unbind("<Button-1>"); up.unbind("<Enter>"); up.unbind("<Leave>")
        if cat_key in self._layout.get("items", {}):
            self._pipeline_small_btn(
                bar, "↺", lambda: self._pipeline_change(pl.reset_item(self._layout, cat_key)),
                tip="Back to the original name, icon, colour and style"
            ).pack(side=tk.RIGHT, padx=(2, 6))

        n = len(templates)
        badge = tk.Label(bar, text=f"{n} template{'s' if n != 1 else ''}" if n else "",
                         font=small_font, fg=COLORS["text_secondary"], bg=bar_bg, cursor="hand2")
        badge.pack(side=tk.RIGHT, padx=10)
        badge.bind("<Button-1>", toggle)

        if expanded:
            body = tk.Frame(card, bg=COLORS["bg_card"])
            body.pack(fill=tk.X)
            if not templates:
                tk.Label(body, text="No folder templates: this item doesn't create projects.",
                         font=small_font, fg=COLORS["text_secondary"], bg=COLORS["bg_card"]
                         ).pack(anchor="w", padx=(46, 10), pady=8)
            for label, fname in templates:
                self._pipeline_template_row(body, label, fname)

    def _pipeline_removed_row(self, parent, cat_key):
        pl = self._pl
        row = tk.Frame(parent, bg=COLORS["bg_card"])
        row.pack(fill=tk.X, pady=(0, 4))
        tk.Label(row, text=pl.item_value(self._layout, cat_key, "icon"),
                 font=font.Font(family="Segoe UI Emoji", size=12), width=3,
                 fg=COLORS["text_secondary"], bg=COLORS["bg_card"]).pack(side=tk.LEFT, padx=(8, 0), pady=4)
        tk.Label(row, text=pl.item_value(self._layout, cat_key, "name"),
                 font=font.Font(family="Segoe UI", size=10), fg=COLORS["text_secondary"],
                 bg=COLORS["bg_card"]).pack(side=tk.LEFT)
        make_button(
            row, text="Restore", command=lambda: self._pipeline_change(pl.restore_item(self._layout, cat_key)),
            bg=COLORS["bg_secondary"], fg=COLORS["text_primary"],
            activebackground=COLORS["bg_hover"], activeforeground=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9), relief=tk.FLAT, cursor="hand2", padx=12, pady=3,
        ).pack(side=tk.RIGHT, padx=10, pady=4)

    def _pipeline_template_row(self, parent, label, fname):
        label_font = font.Font(family="Segoe UI", size=10)
        small_font = font.Font(family="Segoe UI", size=9)
        icon_font = font.Font(family="Segoe UI Emoji", size=11)
        row = tk.Frame(parent, bg=COLORS["bg_card"])
        row.pack(fill=tk.X, padx=(32, 10), pady=5)
        row.columnconfigure(1, weight=1)
        label_icon, label_text = label
        tk.Label(row, text=label_icon, font=icon_font, fg=COLORS["text_primary"],
                 bg=COLORS["bg_card"], width=3, anchor="center").grid(row=0, column=0, sticky="w")
        tk.Label(row, text=label_text, font=label_font, fg=COLORS["text_primary"],
                 bg=COLORS["bg_card"], anchor="w").grid(row=0, column=1, sticky="w")
        count = self._template_folder_count(fname)
        detail = fname if count is None else (
            f"{fname}  ·  {count} folder{'s' if count != 1 else ''}")
        tk.Label(row, text=detail, font=small_font, fg=COLORS["text_secondary"],
                 bg=COLORS["bg_card"], anchor="w").grid(row=1, column=1, sticky="w")
        make_button(
            row, text="Edit template", command=lambda f=fname: self._open_template_file(f),
            bg=COLORS["bg_secondary"], fg=COLORS["text_primary"],
            activebackground=COLORS["bg_hover"], activeforeground=COLORS["text_primary"],
            font=small_font, relief=tk.FLAT, cursor="hand2", padx=12, pady=4,
        ).grid(row=0, column=2, rowspan=2, padx=(10, 0))
