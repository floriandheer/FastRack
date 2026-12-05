"""
Settings window of a single category (e.g. "Photo Settings"), built from
the fields category_settings.py lists for that category.

Each field shows its own value; when left empty the default it falls back
to is shown below it. File fields get Browse / Open / Default buttons.
"""

import os
import tkinter as tk
from tkinter import filedialog, font

from category_settings import FILE, FOLDER, fields_for
from shared_logging import get_logger
from shared_open_path import open_path
from ui_theme import CATEGORY_COLORS, COLORS, make_flat_button

logger = get_logger(__name__)


class CategorySettingsDialog:
    def __init__(self, parent, settings, category_key: str, title: str, icon: str = ""):
        self.settings = settings
        self.category_key = category_key
        self.section = category_key.lower()
        self.fields = fields_for(category_key)
        self.vars = {}
        self.status_labels = {}
        self.result = False
        color = CATEGORY_COLORS.get(category_key.upper(), COLORS["accent"])

        self.dialog = tk.Toplevel(parent)
        self.dialog.title(f"{title} Settings")
        self.dialog.configure(bg=COLORS["bg_primary"])
        self.dialog.transient(parent)
        self.dialog.protocol("WM_DELETE_WINDOW", self._cancel)
        self.dialog.bind("<Escape>", lambda e: self._cancel())
        self.dialog.minsize(560, 0)

        header = tk.Frame(self.dialog, bg=COLORS["bg_secondary"])
        header.pack(fill=tk.X)
        tk.Frame(header, bg=color, width=6).pack(side=tk.LEFT, fill=tk.Y)
        if icon:
            tk.Label(header, text=icon, font=font.Font(family="Segoe UI Emoji", size=14),
                     fg=color, bg=COLORS["bg_secondary"]).pack(side=tk.LEFT, padx=(14, 0), pady=12)
        tk.Label(header, text=f"{title} Settings",
                 font=font.Font(family="Segoe UI", size=14, weight="bold"),
                 fg=COLORS["text_primary"], bg=COLORS["bg_secondary"],
                 ).pack(side=tk.LEFT, padx=(8 if icon else 14, 14), pady=12)

        body = tk.Frame(self.dialog, bg=COLORS["bg_primary"])
        body.pack(fill=tk.BOTH, expand=True, padx=20, pady=15)
        for field in self.fields:
            self._build_field(body, field)

        buttons = tk.Frame(self.dialog, bg=COLORS["bg_primary"])
        buttons.pack(fill=tk.X, padx=20, pady=(0, 15))
        btn_font = font.Font(family="Segoe UI", size=10)
        make_flat_button(buttons, "Save", self._save, bg=COLORS["accent"], fg="#ffffff",
                         font=btn_font, hover_bg=COLORS["accent_hover"], padx=16, pady=5,
                         ).pack(side=tk.RIGHT)
        make_flat_button(buttons, "Cancel", self._cancel, bg=COLORS["bg_card"],
                         fg=COLORS["text_primary"], font=btn_font, hover_bg=COLORS["bg_hover"],
                         padx=16, pady=5).pack(side=tk.RIGHT, padx=(0, 8))
        self.dialog.bind("<Return>", lambda e: self._save())

        self.dialog.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.dialog.winfo_width()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.dialog.winfo_height()) // 3
        self.dialog.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    # ------------------------------------------------------------------

    def _build_field(self, parent, field):
        small = font.Font(family="Segoe UI", size=9)
        row = tk.Frame(parent, bg=COLORS["bg_primary"])
        row.pack(fill=tk.X, pady=(0, 14))

        tk.Label(row, text=field.label, font=font.Font(family="Segoe UI", size=10, weight="bold"),
                 fg=COLORS["text_primary"], bg=COLORS["bg_primary"], anchor="w").pack(fill=tk.X)
        if field.help:
            tk.Label(row, text=field.help, font=small, fg=COLORS["text_secondary"],
                     bg=COLORS["bg_primary"], anchor="w", justify=tk.LEFT,
                     wraplength=520).pack(fill=tk.X, pady=(0, 4))

        line = tk.Frame(row, bg=COLORS["bg_primary"])
        line.pack(fill=tk.X)
        var = tk.StringVar(value=self.settings.get_category_setting(self.section, field.key))
        self.vars[field.key] = var
        tk.Entry(line, textvariable=var, font=small, bg=COLORS["bg_card"],
                 fg=COLORS["text_primary"], insertbackground=COLORS["text_primary"],
                 relief=tk.FLAT, highlightthickness=1, highlightbackground=COLORS["border"],
                 highlightcolor=COLORS["accent"]).pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=4)

        def button(text, command):
            make_flat_button(line, text, command, bg=COLORS["bg_card"], fg=COLORS["text_primary"],
                             font=small, hover_bg=COLORS["bg_hover"], padx=10, pady=4,
                             ).pack(side=tk.LEFT, padx=(6, 0))

        if field.kind in (FILE, FOLDER):
            button("Browse...", lambda f=field: self._browse(f))
            button("Open", lambda f=field: self._open(f))
        button("Default", lambda v=var: v.set(""))

        status = tk.Label(row, font=small, bg=COLORS["bg_primary"], anchor="w", justify=tk.LEFT)
        status.pack(fill=tk.X, pady=(3, 0))
        self.status_labels[field.key] = status
        var.trace_add("write", lambda *a, f=field: self._update_status(f))
        self._update_status(field)

    def effective_value(self, field) -> str:
        value = self.vars[field.key].get().strip()
        if not value and field.default:
            value = field.default(self.settings)
        return value

    def _update_status(self, field):
        label = self.status_labels[field.key]
        explicit = self.vars[field.key].get().strip()
        value = self.effective_value(field)
        prefix = "" if explicit else "Default: "
        if field.kind == FILE and value:
            ok = os.path.isfile(value)
        elif field.kind == FOLDER and value:
            ok = os.path.isdir(value)
        else:
            label.config(text=f"{prefix}{value}" if prefix and value else "", fg=COLORS["text_secondary"])
            return
        mark = "OK" if ok else "Not found"
        text = f"{mark}  {prefix}{value}" if prefix else mark
        label.config(text=text, fg=COLORS["success"] if ok else COLORS["warning"])

    def _browse(self, field):
        current = self.effective_value(field)
        start = os.path.dirname(current) if field.kind == FILE else current
        if start and not os.path.isdir(start):
            start = ""
        if field.kind == FILE:
            path = filedialog.askopenfilename(
                parent=self.dialog, title=field.label, initialdir=start or None,
                filetypes=list(field.filetypes) or [("All files", "*.*")])
        else:
            path = filedialog.askdirectory(parent=self.dialog, title=field.label,
                                           initialdir=start or None)
        if path:
            self.vars[field.key].set(os.path.normpath(path))

    def _open(self, field):
        value = self.effective_value(field)
        if value and os.path.exists(value):
            open_path(value)

    def _save(self):
        for field in self.fields:
            value = self.vars[field.key].get().strip()
            if value != self.settings.get_category_setting(self.section, field.key):
                self.settings.set_category_setting(self.section, field.key, value)
        self.result = True
        self.dialog.destroy()

    def _cancel(self):
        self.dialog.destroy()

    def show(self) -> bool:
        self.dialog.focus_set()
        self.dialog.wait_window()
        return self.result
