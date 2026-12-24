"""
UI Settings General - the General tab, with the profile backup section.
"""

import os
import sys
import tkinter as tk
from tkinter import font

from ui_theme import COLORS
from shared_color_button import make_button
import environment_status as env_status


class GeneralSettingsMixin:
    """General tab and profile backup."""

    _on_open_old = None         # see SettingsDialog

    def _build_general_tab(self, parent):
        """Build the General settings tab."""
        content_frame = self._scrolling(parent)

        self.start_fullscreen_var = tk.BooleanVar(value=self.settings.get_start_fullscreen())
        self.always_on_bottom_var = tk.BooleanVar(value=self.settings.get_always_on_bottom())
        choices = []
        if os.environ.get("FASTRACK_UI") != "qml":      # the Qt hub opens the way it was closed
            choices.append(("Start in fullscreen (borderless)", self.start_fullscreen_var))
        if sys.platform == "win32":
            choices.append(("In fullscreen, stay behind other windows when clicked (stick to background)", self.always_on_bottom_var))
        if choices:
            section = tk.LabelFrame(
                content_frame,
                text=" Window ",
                font=font.Font(family="Segoe UI", size=11, weight="bold"),
                fg=COLORS["text_primary"],
                bg=COLORS["bg_card"],
                padx=15,
                pady=10
            )
            section.pack(fill=tk.X, padx=20, pady=(0, 15))
        for text, variable in choices:
            tk.Checkbutton(
                section,
                text=text,
                variable=variable,
                font=font.Font(family="Segoe UI", size=10),
                fg=COLORS["text_primary"],
                bg=COLORS["bg_card"],
                selectcolor=COLORS["bg_secondary"],
                activebackground=COLORS["bg_card"],
                activeforeground=COLORS["text_primary"]
            ).pack(anchor="w")

        self._build_profile_backup_section(content_frame)

        # Setup & Maintenance section
        setup_section = tk.LabelFrame(
            content_frame,
            text=" Setup & Maintenance ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            padx=15,
            pady=10
        )
        setup_section.pack(fill=tk.X, padx=20, pady=(0, 15))

        setup_row = tk.Frame(setup_section, bg=COLORS["bg_card"])
        setup_row.pack(fill=tk.X, pady=5)

        make_button(
            setup_row,
            text="Install Dependencies",
            command=self._install_dependencies,
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=10),
            relief=tk.FLAT,
            cursor="hand2",
            padx=15,
            pady=6
        ).pack(side=tk.LEFT)

        make_button(
            setup_row,
            text="Create Shortcut",
            command=self._create_shortcut,
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=10),
            relief=tk.FLAT,
            cursor="hand2",
            padx=15,
            pady=6
        ).pack(side=tk.LEFT, padx=(10, 0))

        if self._on_open_old:
            make_button(
                setup_row,
                text="Open the old FastRack",
                command=self._on_open_old,
                bg=COLORS["bg_secondary"],
                fg=COLORS["text_primary"],
                font=font.Font(family="Segoe UI", size=10),
                relief=tk.FLAT,
                cursor="hand2",
                padx=15,
                pady=6
            ).pack(side=tk.LEFT, padx=(10, 0))

        # Environment Setup: one button per step in setup_environment.py.
        # "Run All" preserves the original behaviour; the per-step buttons
        # launch the script with --step <name> so you can re-test or
        # re-apply a single piece (e.g. just remap drives) on a PC that
        # is already partially set up.
        env_header = tk.Frame(setup_section, bg=COLORS["bg_card"])
        env_header.pack(fill=tk.X, pady=(10, 2))
        tk.Label(
            env_header,
            text="Environment Setup:",
            font=font.Font(family="Segoe UI", size=10, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
        ).pack(side=tk.LEFT)
        make_button(
            env_header,
            text="Refresh",
            command=self._refresh_environment_status,
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT,
            cursor="hand2",
            padx=10,
            pady=2,
        ).pack(side=tk.RIGHT)

        env_row = tk.Frame(setup_section, bg=COLORS["bg_card"])
        env_row.pack(fill=tk.X, pady=2)

        # (button_label, step_name) — step matches setup_environment.STEPS,
        # plus "all" which the script also accepts.
        env_steps = (
            ("Run All",  "all"),
            ("Folders",  "folders"),
            ("Drives",   "drives"),
            ("Synology", "synology"),
            ("Config",   "config"),
            ("Startup",  "startup"),
        )
        self._env_step_labels = dict((step, label) for label, step in env_steps)
        for label, step in env_steps:
            make_button(
                env_row,
                text=label,
                command=lambda s=step: self._run_environment_setup(s),
                bg=COLORS["bg_secondary"],
                fg=COLORS["text_primary"],
                font=font.Font(family="Segoe UI", size=10),
                relief=tk.FLAT,
                cursor="hand2",
                padx=12,
                pady=6,
            ).pack(side=tk.LEFT, padx=(0, 6))

        # One line per step: what still needs action, what is done, what
        # does not apply on this system. Filled in by the background check.
        env_status_frame = tk.Frame(setup_section, bg=COLORS["bg_card"])
        env_status_frame.pack(fill=tk.X, pady=(8, 0))
        self._env_status_rows = {}
        for step in env_status.STEPS:
            row = tk.Label(
                env_status_frame,
                text=f"…  {self._env_step_labels[step]}",
                font=font.Font(family="Segoe UI", size=9),
                fg=COLORS["text_secondary"],
                bg=COLORS["bg_card"],
                justify="left", anchor="w", wraplength=700,
            )
            row.pack(fill=tk.X, anchor="w")
            self._env_status_rows[step] = row
        self._env_statuses = None
        self._env_status_running = False
        self._env_status_again = False
        self._env_refresh_until = 0.0
        self.dialog.bind("<FocusIn>", self._on_dialog_focus_in, add="+")
        self._refresh_environment_status()

        tk.Label(
            setup_section,
            text=(
                "Install Dependencies: runs install_dependencies.py via pip in a new console.\n"
                "Create Shortcut: regenerates Fastrack.lnk (Windows) or Fastrack.app (macOS).\n"
                "Environment Setup steps (all run in a new console):\n"
                "  Run All  - everything below in one pass\n"
                "  Folders  - create Active/Archive/category dirs from setup_config.json\n"
                "  Drives   - subst mappings + HKCU autorun + Explorer drive labels (Windows only)\n"
                "  Synology - check Drive Client install + sync folder status (Windows only)\n"
                "  Config   - generate/update rack_config.json from setup_config.json\n"
                "  Startup  - deploy startup-apps launcher + scheduled task (Windows only)"
            ),
            font=font.Font(family="Segoe UI", size=9, slant="italic"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"],
            justify="left"
        ).pack(anchor="w", pady=(6, 0))

    # ------------------------------------------------------------------
    # Profile backup (see profile_backup.py)
    # ------------------------------------------------------------------

    def _build_profile_backup_section(self, parent):
        """Daily backup of this profile: on/off, folder, how many to keep,
        when the last one was made, and Back up now."""
        card, text = COLORS["bg_card"], COLORS["text_primary"]
        section = tk.LabelFrame(
            parent, text=" Profile Backup ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=text, bg=card, padx=15, pady=10)
        section.pack(fill=tk.X, padx=20, pady=(0, 15))

        self.profile_backup_enabled_var = tk.BooleanVar(
            value=self.settings.get_profile_backup_enabled())
        tk.Checkbutton(
            section,
            text="Back up the FastRack profile once a day (invoices, projects, contacts, settings)",
            variable=self.profile_backup_enabled_var,
            font=font.Font(family="Segoe UI", size=10), fg=text, bg=card,
            selectcolor=COLORS["bg_secondary"], activebackground=card,
            activeforeground=text,
        ).pack(anchor="w")

        row = tk.Frame(section, bg=card)
        row.pack(fill=tk.X, pady=(6, 2))
        tk.Label(row, text="Backup folder:", font=font.Font(family="Segoe UI", size=10),
                 fg=text, bg=card, width=15, anchor="w").pack(side=tk.LEFT)
        self.profile_backup_folder_var = tk.StringVar(
            value=self.settings.get_profile_backup_folder())
        entry = tk.Entry(
            row, textvariable=self.profile_backup_folder_var,
            font=font.Font(family="Segoe UI", size=10), bg=COLORS["bg_secondary"],
            fg=text, insertbackground=text, width=36)
        entry.pack(side=tk.LEFT, padx=(0, 10))
        for event in ("<FocusOut>", "<Return>"):
            entry.bind(event, lambda e: self._refresh_profile_backup_status())
        for label, command in (
                ("Browse", lambda: (self._browse_to_var(self.profile_backup_folder_var,
                                                        "Select the profile backup folder"),
                                    self._refresh_profile_backup_status())),
                ("Use default", lambda: (self.profile_backup_folder_var.set(""),
                                         self._refresh_profile_backup_status()))):
            make_button(row, text=label, command=command, bg=COLORS["bg_secondary"], fg=text,
                        font=font.Font(family="Segoe UI", size=9), relief=tk.FLAT,
                        cursor="hand2", padx=10).pack(side=tk.LEFT, padx=(0, 6))

        keep_row = tk.Frame(section, bg=card)
        keep_row.pack(fill=tk.X, pady=2)
        tk.Label(keep_row, text="Keep:", font=font.Font(family="Segoe UI", size=10),
                 fg=text, bg=card, width=15, anchor="w").pack(side=tk.LEFT)
        self.profile_backup_keep_var = tk.StringVar(
            value=str(self.settings.get_profile_backup_keep()))
        tk.Spinbox(
            keep_row, from_=1, to=365, width=5, textvariable=self.profile_backup_keep_var,
            font=font.Font(family="Segoe UI", size=10), bg=COLORS["bg_secondary"], fg=text,
            buttonbackground=COLORS["bg_secondary"], insertbackground=text,
        ).pack(side=tk.LEFT)
        tk.Label(keep_row, text="most recent backups of this computer",
                 font=font.Font(family="Segoe UI", size=10), fg=COLORS["text_secondary"],
                 bg=card).pack(side=tk.LEFT, padx=(8, 0))

        actions = tk.Frame(section, bg=card)
        actions.pack(fill=tk.X, pady=(8, 0))
        self._profile_backup_button = make_button(
            actions, text="Back up now", command=self._profile_backup_now,
            bg=COLORS["bg_secondary"], fg=text, font=font.Font(family="Segoe UI", size=10),
            relief=tk.FLAT, cursor="hand2", padx=15, pady=6)
        self._profile_backup_button.pack(side=tk.LEFT)
        make_button(
            actions, text="Open folder", command=self._open_profile_backup_folder,
            bg=COLORS["bg_secondary"], fg=text, font=font.Font(family="Segoe UI", size=10),
            relief=tk.FLAT, cursor="hand2", padx=15, pady=6,
        ).pack(side=tk.LEFT, padx=(10, 0))

        self.profile_backup_status = tk.Label(
            section, text="", font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=card, justify="left", anchor="w", wraplength=700)
        self.profile_backup_status.pack(fill=tk.X, anchor="w", pady=(6, 0))
        self._refresh_profile_backup_status()

    def _profile_backup_root(self):
        """(folder, why not) for what the form shows now."""
        import profile_backup
        active = (self.active_base_var.get() if hasattr(self, "active_base_var")
                  else self.settings.get_active_base())
        return profile_backup.resolve_root(self.profile_backup_folder_var.get().strip(), active)

    def _refresh_profile_backup_status(self, note=None, level=None):
        """Where this computer's backups go and when the newest was made."""
        import profile_backup
        root, why_not = self._profile_backup_root()
        if root is None:
            self.profile_backup_status.config(text=note or why_not, fg=COLORS["warning"])
            return
        folder = profile_backup.machine_folder(root)
        found = profile_backup.snapshots(folder)
        if found:
            when = profile_backup.created_at(found[-1]).astimezone().strftime("%Y-%m-%d %H:%M")
            summary = f"Last backup {when} · {len(found)} kept"
        else:
            summary = "No backup yet"
        lines = [note] if note else []
        lines.append(f"{summary} in {folder}")
        colour = {"error": COLORS["error"], "success": COLORS["success"]}.get(
            level, COLORS["text_secondary"])
        self.profile_backup_status.config(text="\n".join(lines), fg=colour)

    def _profile_backup_now(self):
        import profile_backup
        root, why_not = self._profile_backup_root()
        if root is None:
            self._refresh_profile_backup_status(why_not, "error")
            return
        try:
            keep = max(1, int(self.profile_backup_keep_var.get()))
        except ValueError:
            keep = self.settings.get_profile_backup_keep()
        self._profile_backup_button.config(state=tk.DISABLED)
        self.profile_backup_status.config(text="Backing up…", fg=COLORS["text_secondary"])
        self._run_async(lambda: profile_backup.back_up(root, keep), self._profile_backup_done)

    def _profile_backup_done(self, snapshot, exc):
        self._profile_backup_button.config(state=tk.NORMAL)
        if exc is not None:
            self._refresh_profile_backup_status(f"Backup failed: {exc}", "error")
            return
        size = snapshot.size / (1024 * 1024)
        note = f"Backed up {snapshot.files} files ({size:.1f} MB)"
        if snapshot.skipped:
            note += f"; left out, unreadable: {', '.join(snapshot.skipped)}"
        self._refresh_profile_backup_status(note, "success")

    def _open_profile_backup_folder(self):
        import profile_backup
        from shared_open_path import open_path
        root, why_not = self._profile_backup_root()
        if root is None:
            self._refresh_profile_backup_status(why_not, "error")
            return
        folder = profile_backup.machine_folder(root)
        target = folder if folder.is_dir() else root
        if not target.is_dir():
            self._refresh_profile_backup_status("No backup made there yet.", None)
            return
        open_path(str(target))
