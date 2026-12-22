"""
UI Settings Drives - the Drives tab: drive mappings in setup_config.json.
"""

import json
import os
import sys
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, font

from shared_json_store import read_json, write_json
from ui_theme import COLORS
from shared_color_button import make_button
from shared_logging import get_logger

logger = get_logger("pipeline")


class DrivesSettingsMixin:
    """Edits the drive_mappings list."""

    # ============================================================
    # Drives tab
    # ============================================================
    #
    # Editor for setup_config.json's drive_mappings list. Edits here
    # save to setup_config.json (NOT rack_config.json); the actual
    # subst / HKCU autorun / Explorer-label writes happen when you run
    # Environment Setup > Drives. This tab edits intent; the Drives
    # step applies it. The "Run Drives step now" button below is a
    # shortcut to that same step.

    def _build_drives_tab(self, parent):
        """Build the Drives configuration tab."""
        self._drives_config_path = os.path.join(
            self._project_root(), "setup_config.json"
        )
        self._drives_cfg = self._drives_load_config()

        # Header explanation
        intro = (
            "Drive mappings applied by Environment Setup > Drives. Each row "
            "defines a `subst` mapping: a virtual drive letter pointing at an "
            "existing folder on disk. Edits save to setup_config.json — click "
            "'Run Drives step now' below to apply them."
        )
        tk.Label(
            parent, text=intro,
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_primary"],
            justify="left", anchor="w", wraplength=720,
        ).pack(anchor="w", padx=20, pady=(10, 6))

        # `subst` drive letters only exist on Windows. Say so, rather than
        # letting 'Run Drives step now' silently do nothing.
        subst_available = sys.platform == "win32"
        self._drives_platform_note = None
        if not subst_available:
            self._drives_platform_note = tk.Label(
                parent,
                text=(
                    "Windows only: `subst` drive letters (I:, M:, P:, F:) have no "
                    "macOS/Linux equivalent, so nothing is mapped on this system. "
                    "Here the work root is a real folder (the active base under "
                    "Paths). These mappings are only used on the Windows PC, and "
                    "'Run Drives step now' is disabled."
                ),
                font=font.Font(family="Segoe UI", size=9),
                fg=COLORS["text_primary"], bg=COLORS["bg_card"],
                justify="left", anchor="w", wraplength=720, padx=10, pady=6,
            )
            self._drives_platform_note.pack(fill=tk.X, padx=20, pady=(0, 6))

        # Actions row (above the list so it stays in view)
        actions = tk.Frame(parent, bg=COLORS["bg_primary"])
        actions.pack(fill=tk.X, padx=20, pady=(0, 6))

        make_button(
            actions, text="+ Add mapping",
            command=self._drives_add_mapping,
            bg=COLORS["bg_secondary"], fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=10),
            relief=tk.FLAT, cursor="hand2", padx=15, pady=6,
        ).pack(side=tk.LEFT)

        self._drives_run_btn = make_button(
            actions, text="Run Drives step now",
            command=lambda: self._run_environment_setup("drives"),
            bg=COLORS["bg_secondary"], fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=10),
            relief=tk.FLAT, cursor="hand2", padx=15, pady=6,
            **({} if subst_available else {"state": tk.DISABLED}),
        )
        self._drives_run_btn.pack(side=tk.LEFT, padx=(10, 0))

        make_button(
            actions, text="Reload from disk",
            command=self._drives_reload,
            bg=COLORS["bg_secondary"], fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=10),
            relief=tk.FLAT, cursor="hand2", padx=15, pady=6,
        ).pack(side=tk.LEFT, padx=(10, 0))

        # Scrollable list of rows
        list_frame = tk.LabelFrame(
            parent, text=" Drive mappings ",
            font=font.Font(family="Segoe UI", size=10, weight="bold"),
            fg=COLORS["text_primary"], bg=COLORS["bg_card"],
            padx=8, pady=6,
        )
        list_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=(0, 10))

        canvas = tk.Canvas(list_frame, bg=COLORS["bg_card"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=canvas.yview)
        self._drives_list_inner = tk.Frame(canvas, bg=COLORS["bg_card"])

        self._drives_list_inner.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        win_id = canvas.create_window(
            (0, 0), window=self._drives_list_inner, anchor="nw"
        )
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind(
            "<Configure>",
            lambda e, wid=win_id: canvas.itemconfig(wid, width=e.width),
        )


        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self._drives_render_list()

    def _drives_load_config(self):
        """Read setup_config.json into a dict. If the file is missing,
        seed from setup_config.json.example so the user sees the
        canonical mapping list; if neither exists, return a skeleton
        with an empty drive_mappings list."""
        path = self._drives_config_path
        if os.path.isfile(path):
            try:
                # A damaged or unreadable file stays as it is, and Save will
                # not replace it with the empty list below: it holds far more
                # than the drive mappings. Reload from disk lifts that.
                return read_json(path, set_aside=False)
            except (OSError, ValueError) as e:
                logger.error("Could not load setup_config.json: %s", e)
                messagebox.showerror(
                    "setup_config.json error",
                    f"Could not parse setup_config.json:\n{e}\n\n"
                    "Drives tab will open empty; fix the file on disk "
                    "and click 'Reload from disk' to recover.",
                    parent=self.dialog,
                )
                return {"drive_mappings": []}

        example = os.path.join(
            self._project_root(), "setup_config.json.example"
        )
        if os.path.isfile(example):
            try:
                with open(example, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, json.JSONDecodeError):
                pass
        return {"drive_mappings": []}

    def _drives_reload(self):
        """Discard in-memory edits and re-read from disk."""
        if not messagebox.askyesno(
            "Reload drive mappings?",
            "Reload from setup_config.json on disk?\n\n"
            "Any unsaved changes in this tab will be lost.",
            parent=self.dialog,
        ):
            return
        self._drives_cfg = self._drives_load_config()
        self._drives_render_list()

    def _drives_render_list(self):
        """Rebuild every row from self._drives_cfg["drive_mappings"]."""
        for child in self._drives_list_inner.winfo_children():
            child.destroy()
        self._drives_row_vars = []

        mappings = self._drives_cfg.get("drive_mappings", []) or []

        # Header row
        hdr = tk.Frame(self._drives_list_inner, bg=COLORS["bg_card"])
        hdr.pack(fill=tk.X, padx=2, pady=(0, 4))
        for text, width in [
            ("Letter", 5), ("Target Path", 30), ("Label", 12),
            ("Description", 24), ("OK", 3),
        ]:
            tk.Label(
                hdr, text=text, width=width, anchor="w",
                font=font.Font(family="Segoe UI", size=9, weight="bold"),
                fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
            ).pack(side=tk.LEFT)

        if not mappings:
            tk.Label(
                self._drives_list_inner,
                text=("No drive mappings configured. Click '+ Add mapping' "
                      "to create one."),
                font=font.Font(family="Segoe UI", size=9, slant="italic"),
                fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
            ).pack(anchor="nw", padx=4, pady=8)
            return

        for idx, m in enumerate(mappings):
            self._drives_build_row(idx, m)

    def _drives_build_row(self, idx, mapping):
        row = tk.Frame(self._drives_list_inner, bg=COLORS["bg_card"])
        row.pack(fill=tk.X, padx=2, pady=1)

        letter_var = tk.StringVar(value=mapping.get("drive_letter", ""))
        target_var = tk.StringVar(value=mapping.get("target_path", ""))
        label_var  = tk.StringVar(value=mapping.get("label", ""))
        desc_var   = tk.StringVar(value=mapping.get("description", ""))

        # Wire changes back into the in-memory cfg so _save picks them
        # up without an extra Apply step — same pattern the Startup
        # Apps tab uses.
        def _bind(var, key):
            def _cb(*_a, key=key, var=var, idx=idx):
                try:
                    self._drives_cfg["drive_mappings"][idx][key] = var.get()
                except (IndexError, KeyError):
                    pass
                if key == "target_path":
                    self._drives_update_status(idx, var.get())
            var.trace_add("write", _cb)
        _bind(letter_var, "drive_letter")
        _bind(target_var, "target_path")
        _bind(label_var,  "label")
        _bind(desc_var,   "description")

        tk.Entry(
            row, textvariable=letter_var, width=5,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"], fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
        ).pack(side=tk.LEFT, padx=(2, 4))

        tk.Entry(
            row, textvariable=target_var, width=30,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"], fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
        ).pack(side=tk.LEFT, padx=(0, 2))

        make_button(
            row, text="...",
            command=lambda v=target_var: self._drives_browse_target(v),
            bg=COLORS["bg_card"], fg=COLORS["text_secondary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT, cursor="hand2", padx=4, pady=0, width=2,
        ).pack(side=tk.LEFT, padx=(0, 4))

        tk.Entry(
            row, textvariable=label_var, width=12,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"], fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
        ).pack(side=tk.LEFT, padx=(0, 4))

        tk.Entry(
            row, textvariable=desc_var, width=24,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"], fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
        ).pack(side=tk.LEFT, padx=(0, 4))

        status_lbl = tk.Label(
            row, width=3, anchor="center",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            bg=COLORS["bg_card"],
        )
        status_lbl.pack(side=tk.LEFT)

        make_button(
            row, text="×",
            command=lambda i=idx: self._drives_remove(i),
            bg=COLORS["bg_card"], fg="#ef4444",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            relief=tk.FLAT, cursor="hand2", width=2, padx=0, pady=0,
        ).pack(side=tk.RIGHT, padx=(2, 0))

        self._drives_row_vars.append({
            "letter": letter_var, "target": target_var,
            "label":  label_var,  "description": desc_var,
            "status_lbl": status_lbl,
        })
        self._drives_update_status(idx, target_var.get())

    def _drives_update_status(self, idx, target_path):
        """Refresh the OK/missing indicator for a row when target_path
        changes (or when the row is built)."""
        try:
            lbl = self._drives_row_vars[idx]["status_lbl"]
        except (IndexError, KeyError):
            return
        if target_path and os.path.isdir(target_path):
            lbl.config(text="✓", fg="#22c55e")
        else:
            lbl.config(text="✗", fg="#ef4444")

    def _drives_browse_target(self, var):
        """Open folder browser to pick a target path for a mapping."""
        current = var.get()
        initial_dir = current if os.path.isdir(current) else None
        folder = filedialog.askdirectory(
            parent=self.dialog,
            title="Select drive mapping target folder",
            initialdir=initial_dir,
        )
        if folder:
            var.set(folder.replace("/", "\\"))

    def _drives_add_mapping(self):
        """Append a blank mapping and rebuild the list."""
        mappings = self._drives_cfg.setdefault("drive_mappings", [])
        mappings.append({
            "drive_letter": "",
            "target_path":  "",
            "label":        "",
            "description":  "",
        })
        self._drives_render_list()

    def _drives_remove(self, idx):
        """Remove a mapping by index and rebuild."""
        mappings = self._drives_cfg.get("drive_mappings", [])
        if not (0 <= idx < len(mappings)):
            return
        removed = mappings.pop(idx)
        logger.info("Removed drive mapping: %s -> %s",
                    removed.get("drive_letter"), removed.get("target_path"))
        self._drives_render_list()

    def _drives_save_config(self):
        """Write self._drives_cfg back to setup_config.json. Normalizes
        drive_letter to upper-case "X:" form and target_path to
        backslashes to match the file's existing style. Drops fully
        blank rows. Preserves all other top-level keys
        (folder_structure, synology_drive, workstation_apps, etc.)
        because we round-tripped the whole file. Raises OSError on
        write failure so the caller can surface it."""
        mappings = self._drives_cfg.get("drive_mappings", []) or []
        cleaned = []
        for m in mappings:
            letter = (m.get("drive_letter") or "").strip().upper()
            # Accept "M", "m", "M:", "M:\" etc -> "M:"
            letter = letter.rstrip("\\").rstrip(":")
            if letter:
                letter = f"{letter[0]}:"
            target = (m.get("target_path") or "").strip().replace("/", "\\")
            entry = {
                "drive_letter": letter,
                "target_path":  target,
                "label":        (m.get("label") or "").strip(),
                "description":  (m.get("description") or "").strip(),
            }
            # Skip totally blank rows so they don't pollute the file.
            if not entry["drive_letter"] and not entry["target_path"]:
                continue
            # Preserve any extras (registry_name, custom keys) from
            # the original mapping.
            for k, v in m.items():
                if k not in entry:
                    entry[k] = v
            cleaned.append(entry)

        self._drives_cfg["drive_mappings"] = cleaned

        write_json(self._drives_config_path, self._drives_cfg, indent=2, ensure_ascii=False)
        logger.info("Wrote drive_mappings (%d entries) to %s",
                    len(cleaned), self._drives_config_path)
