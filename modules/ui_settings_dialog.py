"""
UI Settings Dialog - Multi-tab settings window for FastRack.
"""

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, font

from shared_logging import get_logger
from shared_json_store import read_json, write_json
from rack_settings import RackSettings
from ui_theme import COLORS, CATEGORY_COLORS
from shared_color_button import make_button
from shared_wheel_scroll import install_wheel_scrolling
import environment_status as env_status

logger = get_logger("pipeline")


class SettingsDialog:
    """Settings dialog for configuring pipeline paths and preferences."""

    def __init__(self, parent, settings: RackSettings, on_pipeline_saved=None):
        """
        Initialize the settings dialog.

        Args:
            parent: Parent window
            settings: RackSettings instance
            on_pipeline_saved: called after Save wrote a changed pipeline
                layout (the hub rebuilds its sidebar)
        """
        self.parent = parent
        self.settings = settings
        self._on_pipeline_saved = on_pipeline_saved
        self.result = False  # True if saved

        # Create dialog window
        self.dialog = tk.Toplevel(parent)
        # Every list/page canvas here scrolls by wheel + trackpad (app-wide).
        install_wheel_scrolling(self.dialog)
        self.dialog.title("Rack Settings")
        # Default sized for the Startup Apps tab (deps panel + monitors
        # strip + apps list + actions row + add footer stack tall).
        self.dialog.geometry("800x900")
        self.dialog.minsize(700, 600)
        self.dialog.configure(bg=COLORS["bg_primary"])

        # Non-modal: Save keeps this window open (see _save()), and the
        # caller's Settings button/shortcut toggles it closed on a second
        # press — both need the main window to stay clickable, so no
        # grab_set() here.
        self.dialog.transient(parent)
        # X-button on title bar = treat as Cancel (also persists geometry).
        self.dialog.protocol("WM_DELETE_WINDOW", self._cancel)

        # Restore the user's last size/position if they previously
        # resized; otherwise center the default size on the parent.
        saved_geo = settings.get_settings_dialog_geometry()
        self.dialog.update_idletasks()
        if saved_geo:
            self.dialog.geometry(saved_geo)
        else:
            x = parent.winfo_x() + (parent.winfo_width() - self.dialog.winfo_width()) // 2
            y = parent.winfo_y() + (parent.winfo_height() - self.dialog.winfo_height()) // 2
            self.dialog.geometry(f"+{x}+{y}")

        # Store original values for cancel
        self._original_work_drive = settings.get_work_drive()
        self._original_archive_base = settings.get_archive_base()

        # Background-work plumbing (see _run_async) must exist before the
        # tabs are built -- they start their slow system probes while building.
        self._async_q = queue.Queue()
        self._async_pending = 0
        self._ws_probe_result = None      # [(app, resolved_path, installed)] or None
        self._ws_probe_waiters = None     # callbacks while a probe is in flight

        # Build UI
        self._build_ui()

        # Validate on open
        self._validate_paths()

    # ------------------------------------------------------------------
    # Background work
    # ------------------------------------------------------------------
    # Slow system probes (PowerShell, PATH scans, registry) must never run
    # on the Tk thread or the dialog freezes while it opens. Standard Tk
    # pattern: a worker thread does the blocking call and puts the result on
    # a queue; the Tk thread drains that queue with after() and runs the
    # callback. Workers never touch widgets (Tk is not thread-safe).

    def _run_async(self, work, done):
        """Run ``work()`` on a daemon thread, then ``done(result, exc)`` on
        the Tk thread. Exactly one of result/exc is meaningful."""
        def runner():
            try:
                self._async_q.put((done, work(), None))
            except Exception as exc:  # noqa: BLE001 - reported to the callback
                self._async_q.put((done, None, exc))

        self._async_pending += 1
        if self._async_pending == 1:
            self.dialog.after(40, self._drain_async)
        threading.Thread(target=runner, daemon=True, name="settings-probe").start()

    def _drain_async(self):
        try:
            if not self.dialog.winfo_exists():
                return
        except tk.TclError:
            return
        while True:
            try:
                done, result, exc = self._async_q.get_nowait()
            except queue.Empty:
                break
            self._async_pending -= 1
            if exc is not None:
                logger.warning("Settings background check failed: %s", exc)
            try:
                done(result, exc)
            except tk.TclError:
                pass  # widget destroyed while the check was running
            except Exception:  # noqa: BLE001 - keep draining the queue
                logger.exception("Settings background callback failed")
        if self._async_pending > 0:
            self.dialog.after(40, self._drain_async)

    def _request_ws_probe(self, callback, fresh=False):
        """Workstation-app status for the Startup Apps and Workstation Apps
        tabs, computed once and shared. ``callback(rows)`` runs on the Tk
        thread with ``[(app, resolved_path, installed)]`` (None on failure)."""
        if self._ws_probe_waiters is not None:      # already running: join it
            self._ws_probe_waiters.append(callback)
            return
        if not fresh and self._ws_probe_result is not None:
            callback(self._ws_probe_result)
            return
        try:
            import workstation_apps as wa  # noqa: WPS433
        except ImportError:
            callback(None)
            return
        self._ws_probe_waiters = [callback]

        def work():
            if hasattr(wa, "invalidate_program_cache"):
                wa.invalidate_program_cache()
            rows = []
            for app in wa.load_apps():
                path, installed = wa.probe_app(app)
                rows.append((app, path, installed))
            return rows

        def done(rows, exc):
            waiters, self._ws_probe_waiters = self._ws_probe_waiters, None
            if exc is None:
                self._ws_probe_result = rows
            for cb in waiters:
                cb(rows if exc is None else None)

        self._run_async(work, done)

    def _build_when_first_shown(self, tab, builder):
        """Defer building a tab's widgets until the user first opens it.
        Keeps dialog start-up cheap for tabs most visits never touch.
        Nothing outside these tabs reads their widgets, so Save/Cancel
        are unaffected."""
        if not hasattr(self, "_lazy_tabs"):
            self._lazy_tabs = {}
            self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self._lazy_tabs[str(tab)] = (tab, builder)

    def _on_tab_changed(self, _event=None):
        try:
            key = self.notebook.select()
        except tk.TclError:
            return
        entry = self._lazy_tabs.pop(key, None)
        if entry:
            tab, builder = entry
            builder(tab)

    def _build_ui(self):
        """Build the settings dialog UI."""
        # Header
        header_frame = tk.Frame(self.dialog, bg=COLORS["bg_secondary"], height=60)
        header_frame.pack(fill=tk.X)
        header_frame.pack_propagate(False)

        header_label = tk.Label(
            header_frame,
            text="Rack Settings",
            font=font.Font(family="Segoe UI", size=16, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_secondary"]
        )
        header_label.pack(side=tk.LEFT, padx=20, pady=15)

        # Notebook for tabs
        style = ttk.Style()
        style.configure("Settings.TNotebook", background=COLORS["bg_primary"])
        style.configure("Settings.TNotebook.Tab",
                       background=COLORS["bg_secondary"],
                       foreground=COLORS["text_primary"],
                       padding=[15, 8],
                       width=20)
        style.map("Settings.TNotebook.Tab",
                 background=[("selected", COLORS["accent_dark"])],
                 foreground=[("selected", "#ffffff")],
                 padding=[("selected", [15, 8])])

        # === BUTTON ROW (pack first so it always stays visible at bottom) ===
        self._build_button_row()

        self.notebook = ttk.Notebook(self.dialog, style="Settings.TNotebook")
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)

        # === GENERAL TAB ===
        general_tab = tk.Frame(self.notebook, bg=COLORS["bg_primary"])
        self.notebook.add(general_tab, text="General")
        self._build_general_tab(general_tab)

        # === PATHS TAB ===
        paths_tab = tk.Frame(self.notebook, bg=COLORS["bg_primary"])
        self.notebook.add(paths_tab, text="Paths")
        self._build_paths_tab(paths_tab)

        # === DRIVES TAB ===
        drives_tab = tk.Frame(self.notebook, bg=COLORS["bg_primary"])
        self.notebook.add(drives_tab, text="Drives")
        self._build_drives_tab(drives_tab)

        # === SOFTWARE TAB ===
        software_tab = tk.Frame(self.notebook, bg=COLORS["bg_primary"])
        self.notebook.add(software_tab, text="Software Defaults")
        self._build_software_tab(software_tab)

        # === STARTUP APPS TAB ===
        startup_tab = tk.Frame(self.notebook, bg=COLORS["bg_primary"])
        self.notebook.add(startup_tab, text="Startup Apps")
        self._build_startup_apps_tab(startup_tab)

        # === WORKSTATION APPS TAB ===
        apps_tab = tk.Frame(self.notebook, bg=COLORS["bg_primary"])
        self.notebook.add(apps_tab, text="Workstation Apps")
        self._build_when_first_shown(apps_tab, self._build_workstation_apps_tab)

        # Pipeline tab: sidebar sections/items and their folder templates
        pipeline_tab = tk.Frame(self.notebook, bg=COLORS["bg_primary"])
        self.notebook.add(pipeline_tab, text="Pipeline")
        self._build_when_first_shown(pipeline_tab, self._build_pipeline_tab)

    def _build_general_tab(self, parent):
        """Build the General settings tab."""
        content_frame = tk.Frame(parent, bg=COLORS["bg_primary"])
        content_frame.pack(fill=tk.BOTH, expand=True, pady=10)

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

        self.start_fullscreen_var = tk.BooleanVar(
            value=self.settings.get_start_fullscreen()
        )
        cb = tk.Checkbutton(
            section,
            text="Start in fullscreen (borderless)",
            variable=self.start_fullscreen_var,
            font=font.Font(family="Segoe UI", size=10),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            selectcolor=COLORS["bg_secondary"],
            activebackground=COLORS["bg_card"],
            activeforeground=COLORS["text_primary"]
        )
        cb.pack(anchor="w")

        self.always_on_bottom_var = tk.BooleanVar(
            value=self.settings.get_always_on_bottom()
        )
        tk.Checkbutton(
            section,
            text="Keep window behind all others while fullscreen (stick to background)",
            variable=self.always_on_bottom_var,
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

    # ------------------------------------------------------------------
    # Environment Setup status (which steps still need action)
    # ------------------------------------------------------------------

    _ENV_MARKS = {env_status.TODO: "●", env_status.DONE: "✓",
                  env_status.SKIPPED: "–", env_status.UNKNOWN: "?"}

    def _refresh_environment_status(self):
        """Re-check every Environment Setup step in the background and
        update the status lines. Overlapping requests are merged."""
        if self._env_status_running:
            self._env_status_again = True
            return
        self._env_status_running = True
        project_root = self._project_root()
        self._run_async(
            lambda: env_status.check_environment(project_root, settings=self.settings),
            self._environment_status_done,
        )

    def _environment_status_done(self, statuses, exc):
        self._env_status_running = False
        if exc is None and statuses:
            self._apply_environment_status(statuses)
        if self._env_status_again:
            self._env_status_again = False
            self._refresh_environment_status()

    def _apply_environment_status(self, statuses):
        """Colour each step's status line by its state: amber with a dot =
        still needs action, green tick = done, dim = not applicable here. The
        buttons themselves are left alone."""
        self._env_statuses = statuses
        for step in env_status.STEPS:
            status = statuses.get(step)
            if status is None:
                continue
            line = f"{self._ENV_MARKS.get(status.state, '?')}  {self._env_step_labels[step]}"
            if status.detail:
                line += f"  —  {status.detail}"
            self._env_status_rows[step].config(text=line, fg=self._env_state_color(status.state))

    @staticmethod
    def _env_state_color(state):
        return {env_status.TODO: COLORS["warning"],
                env_status.DONE: COLORS["success"]}.get(state, COLORS["text_secondary"])

    def _on_dialog_focus_in(self, event):
        """Back from the setup console: re-check, for a while after a step was started."""
        if event.widget is self.dialog and time.time() < self._env_refresh_until:
            self._refresh_environment_status()

    def _project_root(self):
        """Return the directory containing fastrack_hub.py."""
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def _console_python(self):
        """Return python.exe (not pythonw.exe) so the spawned console gets working stdio."""
        exe = sys.executable
        base = os.path.basename(exe).lower()
        if base.startswith("pythonw"):
            candidate = os.path.join(os.path.dirname(exe), "python.exe")
            if os.path.isfile(candidate):
                return candidate
        return exe

    def _ensure_setup_config(self, project_root):
        """Make sure setup_config.json exists; offer to copy from .example if not."""
        config_path = os.path.join(project_root, "setup_config.json")
        if os.path.isfile(config_path):
            return True

        example_path = os.path.join(project_root, "setup_config.json.example")
        if not os.path.isfile(example_path):
            messagebox.showerror(
                "Config Missing",
                "setup_config.json not found, and no setup_config.json.example "
                "exists to copy from.",
                parent=self.dialog,
            )
            return False

        if not messagebox.askyesno(
            "Create setup_config.json?",
            "setup_config.json doesn't exist yet.\n\n"
            "Copy setup_config.json.example to setup_config.json now? "
            "You can edit it afterwards to match this PC.",
            parent=self.dialog,
        ):
            return False

        try:
            shutil.copy(example_path, config_path)
            logger.info("Copied setup_config.json.example -> setup_config.json")
            return True
        except OSError as e:
            messagebox.showerror(
                "Copy Failed",
                f"Could not create setup_config.json:\n{e}",
                parent=self.dialog,
            )
            return False

    # Per-step blurbs for the confirmation dialog. Keys match
    # setup_environment.STEPS plus "all".
    _ENV_STEP_BLURBS = {
        "all":      "create folders, configure drive mappings, check Synology "
                    "Drive status, generate the pipeline config, and deploy the "
                    "startup-apps launcher (afterwards it opens the Synology "
                    "Drive download page if Synology Drive Client is not installed)",
        "folders":  "create the Active/Archive/category folder structure defined "
                    "in setup_config.json (afterwards it opens the Synology Drive "
                    "download page if Synology Drive Client is not installed)",
        "drives":   "set up subst drive mappings, persist them via HKCU autorun, "
                    "and write Explorer drive labels (afterwards it opens the "
                    "Synology Drive download page if Synology Drive Client is "
                    "not installed)",
        "synology": "check Synology Drive Client installation and report sync "
                    "folder status (no changes are made automatically)",
        "config":   "generate or update rack_config.json from setup_config.json's "
                    "pipeline_config section",
        "startup":  "deploy the startup-apps PowerShell launcher and register the "
                    "logon scheduled task",
    }

    def _run_environment_setup(self, step="all"):
        """Launch setup_environment.py in a new console window, optionally
        scoped to a single step. ``step`` is one of "all" or any value in
        setup_environment.STEPS."""
        project_root = self._project_root()
        script_path = os.path.join(project_root, "setup_environment.py")

        if not os.path.isfile(script_path):
            messagebox.showerror(
                "Setup Script Not Found",
                f"Could not locate:\n{script_path}",
                parent=self.dialog,
            )
            return

        if not self._ensure_setup_config(project_root):
            return

        blurb = self._ENV_STEP_BLURBS.get(step, self._ENV_STEP_BLURBS["all"])
        title = "Run Environment Setup" if step == "all" \
            else f"Run Environment Setup — {step}"
        if not messagebox.askyesno(
            title,
            f"This will {blurb} on this PC.\n\n"
            "The script runs interactively in a new console window — you can answer "
            "prompts there. Continue?",
            parent=self.dialog,
        ):
            return

        exe = self._console_python()
        extra_args = ["--step", step] if step != "all" else []
        try:
            self._launch_in_console(project_root, [exe, script_path] + extra_args)
            logger.info("Launched setup_environment.py (step=%s) in new console", step)
            # Re-check the status lines when the user comes back to this window.
            self._env_refresh_until = time.time() + 600
        except Exception as e:
            logger.exception("Failed to launch setup_environment.py")
            messagebox.showerror(
                "Launch Failed",
                f"Could not start setup script:\n{e}",
                parent=self.dialog,
            )

    def _launch_in_console(self, project_root, argv):
        """Run ``argv`` in its own interactive console so its prompts can be
        answered. Windows: a new console window kept open with ``cmd /k``.
        macOS: a Terminal window (a plain background Popen there has no usable
        stdin, so any yes/no prompt would die). Elsewhere: a plain Popen."""
        if sys.platform == "win32":
            # Wrap with `cmd /k` so the console stays open after the script
            # exits, even if it fails fast (otherwise the window closes
            # before you can read it).
            subprocess.Popen(
                ["cmd", "/k"] + argv,
                cwd=project_root,
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
        elif sys.platform == "darwin":
            import shlex
            import tempfile
            script_body = (
                "#!/bin/bash\n"
                f"cd {shlex.quote(project_root)}\n"
                f"{' '.join(shlex.quote(a) for a in argv)}\n"
                'echo\necho "Press Enter to close..."\nread\n'
            )
            fd, tmp_path = tempfile.mkstemp(suffix=".command")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(script_body)
            os.chmod(tmp_path, 0o755)
            subprocess.Popen(["open", tmp_path])
        else:
            subprocess.Popen(argv, cwd=project_root)

    def _install_dependencies(self):
        """Launch install_dependencies.py in a new console window."""
        project_root = self._project_root()
        script_path = os.path.join(project_root, "install_dependencies.py")

        if not os.path.isfile(script_path):
            messagebox.showerror(
                "Installer Not Found",
                f"Could not locate:\n{script_path}",
                parent=self.dialog,
            )
            return

        if not messagebox.askyesno(
            "Install Dependencies",
            "This will install the Python packages required by the pipeline "
            "(Pillow, pdfplumber, invoice2data, etc.) via pip.\n\n"
            "The installer runs interactively in a new console window — you can "
            "answer prompts there. Continue?",
            parent=self.dialog,
        ):
            return

        exe = self._console_python()
        try:
            if sys.platform == "win32":
                # `cmd /k` keeps the console open so install output stays readable.
                subprocess.Popen(
                    ["cmd", "/k", exe, script_path],
                    cwd=project_root,
                    creationflags=subprocess.CREATE_NEW_CONSOLE,
                )
            else:
                subprocess.Popen([exe, script_path], cwd=project_root)
            logger.info("Launched install_dependencies.py in new console")
        except Exception as e:
            logger.exception("Failed to launch install_dependencies.py")
            messagebox.showerror(
                "Launch Failed",
                f"Could not start dependency installer:\n{e}",
                parent=self.dialog,
            )

    def _create_shortcut(self):
        """Run make_shortcut.py to (re)generate the desktop launcher
        (Fastrack.lnk on Windows, Fastrack.app on macOS)."""
        if sys.platform not in ("win32", "darwin"):
            messagebox.showwarning(
                "Not Supported",
                "No desktop-shortcut generator for this platform yet.",
                parent=self.dialog,
            )
            return

        project_root = self._project_root()
        script_path = os.path.join(project_root, "make_shortcut.py")
        shortcut_name = "Fastrack.lnk" if sys.platform == "win32" else "Fastrack.app"

        if not os.path.isfile(script_path):
            messagebox.showerror(
                "make_shortcut.py Not Found",
                f"Could not locate:\n{script_path}",
                parent=self.dialog,
            )
            return

        shortcut_path = os.path.join(project_root, shortcut_name)
        if os.path.exists(shortcut_path):
            if not messagebox.askyesno(
                "Regenerate Shortcut?",
                f"{shortcut_name} already exists in:\n{project_root}\n\nReplace it?",
                parent=self.dialog,
            ):
                return

        exe = self._console_python()
        try:
            result = subprocess.run(
                [exe, script_path],
                cwd=project_root,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except subprocess.TimeoutExpired:
            messagebox.showerror(
                "Shortcut Creation Timed Out",
                "make_shortcut.py did not finish within 30 seconds.",
                parent=self.dialog,
            )
            return
        except Exception as e:
            logger.exception("Failed to run make_shortcut.py")
            messagebox.showerror(
                "Launch Failed",
                f"Could not run make_shortcut.py:\n{e}",
                parent=self.dialog,
            )
            return

        if result.returncode == 0:
            logger.info("Shortcut created: %s", shortcut_path)
            tip = ("Right-click it and choose 'Pin to taskbar' or 'Pin to Start'."
                   if sys.platform == "win32" else
                   "Drag it to the Dock, or double-click from Finder (first launch "
                   "needs right-click -> Open, since it's unsigned).")
            messagebox.showinfo(
                "Shortcut Created",
                f"{shortcut_name} created at:\n{shortcut_path}\n\n{tip}",
                parent=self.dialog,
            )
        else:
            err = (result.stderr or result.stdout or "").strip() or "Unknown error"
            logger.error("make_shortcut.py failed: %s", err)
            messagebox.showerror(
                "Shortcut Creation Failed",
                f"make_shortcut.py exited with code {result.returncode}.\n\n{err}",
                parent=self.dialog,
            )

    def _build_paths_tab(self, parent):
        """Build the Paths settings tab."""
        canvas = tk.Canvas(parent, bg=COLORS["bg_primary"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        content_frame = tk.Frame(canvas, bg=COLORS["bg_primary"])

        content_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        win_id_paths = canvas.create_window((0, 0), window=content_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind("<Configure>", lambda e, wid=win_id_paths: canvas.itemconfig(wid, width=e.width))


        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, pady=10)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, pady=10)

        # === DRIVE CONFIGURATION SECTION ===
        drive_section = tk.LabelFrame(
            content_frame,
            text=" Drive Configuration ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            padx=15,
            pady=10
        )
        drive_section.pack(fill=tk.X, padx=20, pady=(0, 15))

        # Active Drive row
        work_frame = tk.Frame(drive_section, bg=COLORS["bg_card"])
        work_frame.pack(fill=tk.X, pady=5)

        tk.Label(
            work_frame,
            text="Active Drive:",
            font=font.Font(family="Segoe UI", size=10),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            width=15,
            anchor="w"
        ).pack(side=tk.LEFT)

        self.work_drive_var = tk.StringVar(value=self.settings.get_work_drive())
        work_entry = tk.Entry(
            work_frame,
            textvariable=self.work_drive_var,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            width=30
        )
        work_entry.pack(side=tk.LEFT, padx=(0, 10))
        work_entry.bind('<KeyRelease>', lambda e: self._validate_paths())

        self.work_status_label = tk.Label(
            work_frame,
            text="",
            font=font.Font(family="Segoe UI", size=9),
            bg=COLORS["bg_card"],
            width=25,
            anchor="w"
        )
        self.work_status_label.pack(side=tk.LEFT)

        # Help text for work drive
        tk.Label(
            drive_section,
            text="Mapped via VisualSubst to your active projects directory",
            font=font.Font(family="Segoe UI", size=9, slant="italic"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"]
        ).pack(anchor="w", padx=(15 * 10, 0), pady=(0, 5))

        # Active Base row
        active_frame = tk.Frame(drive_section, bg=COLORS["bg_card"])
        active_frame.pack(fill=tk.X, pady=5)

        tk.Label(
            active_frame,
            text="Active Base:",
            font=font.Font(family="Segoe UI", size=10),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            width=15,
            anchor="w"
        ).pack(side=tk.LEFT)

        self.active_base_var = tk.StringVar(value=self.settings.get_active_base())
        active_entry = tk.Entry(
            active_frame,
            textvariable=self.active_base_var,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            width=30
        )
        active_entry.pack(side=tk.LEFT, padx=(0, 10))
        active_entry.bind('<KeyRelease>', lambda e: self._validate_paths())

        browse_active_btn = make_button(
            active_frame,
            text="Browse",
            command=self._browse_active,
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT,
            cursor="hand2",
            padx=10
        )
        browse_active_btn.pack(side=tk.LEFT, padx=(0, 10))

        self.active_status_label = tk.Label(
            active_frame,
            text="",
            font=font.Font(family="Segoe UI", size=9),
            bg=COLORS["bg_card"],
            width=20,
            anchor="w"
        )
        self.active_status_label.pack(side=tk.LEFT)

        tk.Label(
            drive_section,
            text="Real path the active drive maps to (e.g. D:\\_work\\Active)",
            font=font.Font(family="Segoe UI", size=9, slant="italic"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"]
        ).pack(anchor="w", padx=(15 * 10, 0), pady=(0, 5))

        # Archive Base row
        archive_frame = tk.Frame(drive_section, bg=COLORS["bg_card"])
        archive_frame.pack(fill=tk.X, pady=5)

        tk.Label(
            archive_frame,
            text="Archive Base:",
            font=font.Font(family="Segoe UI", size=10),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            width=15,
            anchor="w"
        ).pack(side=tk.LEFT)

        self.archive_base_var = tk.StringVar(value=self.settings.get_archive_base())
        archive_entry = tk.Entry(
            archive_frame,
            textvariable=self.archive_base_var,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            width=30
        )
        archive_entry.pack(side=tk.LEFT, padx=(0, 10))
        archive_entry.bind('<KeyRelease>', lambda e: self._validate_paths())

        browse_btn = make_button(
            archive_frame,
            text="Browse",
            command=self._browse_archive,
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT,
            cursor="hand2",
            padx=10
        )
        browse_btn.pack(side=tk.LEFT, padx=(0, 10))

        self.archive_status_label = tk.Label(
            archive_frame,
            text="",
            font=font.Font(family="Segoe UI", size=9),
            bg=COLORS["bg_card"],
            width=20,
            anchor="w"
        )
        self.archive_status_label.pack(side=tk.LEFT)

        tk.Label(
            drive_section,
            text="Root directory for completed and archived projects",
            font=font.Font(family="Segoe UI", size=9, slant="italic"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"]
        ).pack(anchor="w", padx=(15 * 10, 0), pady=(0, 5))

        # === SOFTWARE TOOLS SECTION ===
        tools_section = tk.LabelFrame(
            content_frame,
            text=" Software Tools ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            padx=15,
            pady=10
        )
        tools_section.pack(fill=tk.X, padx=20, pady=(0, 15))

        # Mapped Software Path row
        mapped_sw_frame = tk.Frame(tools_section, bg=COLORS["bg_card"])
        mapped_sw_frame.pack(fill=tk.X, pady=5)

        tk.Label(
            mapped_sw_frame,
            text="Software (NAS):",
            font=font.Font(family="Segoe UI", size=10),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            width=15,
            anchor="w"
        ).pack(side=tk.LEFT)

        self.mapped_sw_var = tk.StringVar(value=self.settings.get_mapped_software_path())
        mapped_sw_entry = tk.Entry(
            mapped_sw_frame,
            textvariable=self.mapped_sw_var,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            width=30
        )
        mapped_sw_entry.pack(side=tk.LEFT, padx=(0, 10))

        make_button(
            mapped_sw_frame,
            text="Browse",
            command=lambda: self._browse_to_var(self.mapped_sw_var, "Select Software Sync Directory"),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT,
            cursor="hand2",
            padx=10
        ).pack(side=tk.LEFT, padx=(0, 10))

        self.mapped_sw_status_label = tk.Label(
            mapped_sw_frame,
            text="",
            font=font.Font(family="Segoe UI", size=9),
            bg=COLORS["bg_card"],
            width=20,
            anchor="w"
        )
        self.mapped_sw_status_label.pack(side=tk.LEFT)

        tk.Label(
            tools_section,
            text="Mapped drive path for software config sync (e.g. P:\\Software)",
            font=font.Font(family="Segoe UI", size=9, slant="italic"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"]
        ).pack(anchor="w", padx=(15 * 10, 0), pady=(0, 5))

        # Hardware path row: one folder per device, for the Data Manager
        hardware_frame = tk.Frame(tools_section, bg=COLORS["bg_card"])
        hardware_frame.pack(fill=tk.X, pady=5)
        tk.Label(
            hardware_frame,
            text="Hardware:",
            font=font.Font(family="Segoe UI", size=10),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            width=15,
            anchor="w"
        ).pack(side=tk.LEFT)
        self.mapped_hw_var = tk.StringVar(value=self.settings.get_mapped_hardware_path())
        tk.Entry(
            hardware_frame,
            textvariable=self.mapped_hw_var,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            width=30
        ).pack(side=tk.LEFT, padx=(0, 10))
        make_button(
            hardware_frame,
            text="Browse",
            command=lambda: self._browse_to_var(self.mapped_hw_var, "Select Hardware Directory"),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT,
            cursor="hand2",
            padx=10
        ).pack(side=tk.LEFT, padx=(0, 10))
        tk.Label(
            tools_section,
            text="One folder per device: drivers, preference backups, manuals (e.g. P:\\Hardware). "
                 "Blank: Hardware next to the software path",
            font=font.Font(family="Segoe UI", size=9, slant="italic"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"]
        ).pack(anchor="w", padx=(15 * 10, 0), pady=(0, 5))

        # Launchers Base Path row
        launchers_frame = tk.Frame(tools_section, bg=COLORS["bg_card"])
        launchers_frame.pack(fill=tk.X, pady=5)

        tk.Label(
            launchers_frame,
            text="Launchers Path:",
            font=font.Font(family="Segoe UI", size=10),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            width=15,
            anchor="w"
        ).pack(side=tk.LEFT)

        self.launchers_var = tk.StringVar(value=self.settings.get_launchers_base_path())
        launchers_entry = tk.Entry(
            launchers_frame,
            textvariable=self.launchers_var,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            width=30
        )
        launchers_entry.pack(side=tk.LEFT, padx=(0, 10))

        make_button(
            launchers_frame,
            text="Browse",
            command=lambda: self._browse_to_var(self.launchers_var, "Select Launchers Directory"),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT,
            cursor="hand2",
            padx=10
        ).pack(side=tk.LEFT, padx=(0, 10))

        self.launchers_status_label = tk.Label(
            launchers_frame,
            text="",
            font=font.Font(family="Segoe UI", size=9),
            bg=COLORS["bg_card"],
            width=20,
            anchor="w"
        )
        self.launchers_status_label.pack(side=tk.LEFT)

        tk.Label(
            tools_section,
            text="Base path for portable software launchers",
            font=font.Font(family="Segoe UI", size=9, slant="italic"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"]
        ).pack(anchor="w", padx=(15 * 10, 0), pady=(0, 5))

        # === BUSINESS / INVOICING SECTION ===
        business_section = tk.LabelFrame(
            content_frame,
            text=" Business / Invoicing ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            padx=15,
            pady=10
        )
        business_section.pack(fill=tk.X, padx=20, pady=(0, 15))

        # Boekhouding base row
        boek_frame = tk.Frame(business_section, bg=COLORS["bg_card"])
        boek_frame.pack(fill=tk.X, pady=5)

        tk.Label(
            boek_frame,
            text="Boekhouding Path:",
            font=font.Font(family="Segoe UI", size=10),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            width=15,
            anchor="w"
        ).pack(side=tk.LEFT)

        self.boekhouding_base_var = tk.StringVar(value=self.settings.get_boekhouding_base_explicit())
        boek_entry = tk.Entry(
            boek_frame,
            textvariable=self.boekhouding_base_var,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            width=30
        )
        boek_entry.pack(side=tk.LEFT, padx=(0, 10))
        boek_entry.bind('<KeyRelease>', lambda e: self._validate_paths())

        make_button(
            boek_frame,
            text="Browse",
            command=lambda: self._browse_to_var(self.boekhouding_base_var, "Select Boekhouding/Invoices Directory"),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT,
            cursor="hand2",
            padx=10
        ).pack(side=tk.LEFT, padx=(0, 10))

        make_button(
            boek_frame,
            text="Use default",
            command=self._clear_boekhouding_base,
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT,
            cursor="hand2",
            padx=10
        ).pack(side=tk.LEFT, padx=(0, 10))

        self.boekhouding_status_label = tk.Label(
            boek_frame,
            text="",
            font=font.Font(family="Segoe UI", size=9),
            bg=COLORS["bg_card"],
            anchor="w"
        )
        self.boekhouding_status_label.pack(side=tk.LEFT)

        tk.Label(
            business_section,
            text=("Root folder where invoices are filed/linked from (Invoice Manager, "
                  "WooCommerce order linking). Leave blank to use the default: "
                  "<Active Base>\\_LIBRARY\\Boekhouding"),
            font=font.Font(family="Segoe UI", size=9, slant="italic"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"],
            wraplength=600,
            justify="left",
        ).pack(anchor="w", padx=(15 * 10, 0), pady=(0, 5))

        # === CATEGORY PATHS SECTION ===
        paths_section = tk.LabelFrame(
            content_frame,
            text=" Category Paths ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            padx=15,
            pady=10
        )
        paths_section.pack(fill=tk.BOTH, expand=True, padx=20, pady=(0, 15))

        # Header row
        header_row = tk.Frame(paths_section, bg=COLORS["bg_card"])
        header_row.pack(fill=tk.X, pady=(0, 5))

        tk.Label(
            header_row,
            text="Category",
            font=font.Font(family="Segoe UI", size=9, weight="bold"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"],
            width=12,
            anchor="w"
        ).pack(side=tk.LEFT)

        tk.Label(
            header_row,
            text="Active Path",
            font=font.Font(family="Segoe UI", size=9, weight="bold"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"],
            width=25,
            anchor="w"
        ).pack(side=tk.LEFT, padx=(10, 0))

        tk.Label(
            header_row,
            text="Archive Path",
            font=font.Font(family="Segoe UI", size=9, weight="bold"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"],
            width=30,
            anchor="w"
        ).pack(side=tk.LEFT, padx=(10, 0))

        # Separator
        sep = tk.Frame(paths_section, bg=COLORS["border"], height=1)
        sep.pack(fill=tk.X, pady=5)

        # Category rows
        self.category_labels = {}
        for category in self.settings.get_ordered_categories():
            row = tk.Frame(paths_section, bg=COLORS["bg_card"])
            row.pack(fill=tk.X, pady=2)

            # Category name with color indicator
            cat_color = CATEGORY_COLORS.get(category.upper(), COLORS["text_primary"])
            cat_label = tk.Label(
                row,
                text=f"  {category}",
                font=font.Font(family="Segoe UI", size=10),
                fg=cat_color,
                bg=COLORS["bg_card"],
                width=12,
                anchor="w"
            )
            cat_label.pack(side=tk.LEFT)

            # Work path (read-only, computed from drive + subpath)
            work_path = self.settings.get_work_path(category)
            work_label = tk.Label(
                row,
                text=work_path.replace('\\', '/'),
                font=font.Font(family="Consolas", size=9),
                fg=COLORS["text_primary"],
                bg=COLORS["bg_secondary"],
                width=25,
                anchor="w",
                padx=5
            )
            work_label.pack(side=tk.LEFT, padx=(10, 0))

            # Archive path
            archive_path = self.settings.get_archive_path(category)
            archive_label = tk.Label(
                row,
                text=archive_path.replace('\\', '/'),
                font=font.Font(family="Consolas", size=9),
                fg=COLORS["text_primary"],
                bg=COLORS["bg_secondary"],
                width=30,
                anchor="w",
                padx=5
            )
            archive_label.pack(side=tk.LEFT, padx=(10, 0))

            self.category_labels[category] = {
                "work": work_label,
                "archive": archive_label
            }

            # Show subcategories if any
            cat_config = self.settings.get_category_config(category)
            subcats = cat_config.get("subcategories", [])
            if subcats:
                for subcat in subcats:
                    sub_row = tk.Frame(paths_section, bg=COLORS["bg_card"])
                    sub_row.pack(fill=tk.X, pady=1)

                    tk.Label(
                        sub_row,
                        text=f"    {subcat}",
                        font=font.Font(family="Segoe UI", size=9),
                        fg=COLORS["text_secondary"],
                        bg=COLORS["bg_card"],
                        width=12,
                        anchor="w"
                    ).pack(side=tk.LEFT)

                    tk.Label(
                        sub_row,
                        text="(inherits)",
                        font=font.Font(family="Segoe UI", size=9, slant="italic"),
                        fg=COLORS["text_secondary"],
                        bg=COLORS["bg_card"]
                    ).pack(side=tk.LEFT, padx=(10, 0))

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

    def _build_software_tab(self, parent):
        """Build the Software Defaults settings tab."""
        # Scrollable frame for software settings
        canvas = tk.Canvas(parent, bg=COLORS["bg_primary"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg=COLORS["bg_primary"])

        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        win_id_sw = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind("<Configure>", lambda e, wid=win_id_sw: canvas.itemconfig(wid, width=e.width))


        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, pady=10)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, pady=10)

        # Store software entry widgets for saving
        self.software_entries = {}

        # Get current software defaults (flat dict)
        software_defaults = self.settings.get_software_defaults()

        # Software grouped by section for display (vertical layout)
        software_sections = [
            ("3D", ["houdini", "blender", "freecad", "alibre", "slicer", "printer"]),
            ("2D", ["affinity"]),
            ("FX", ["fusion", "after_effects"]),
            ("Realtime", ["godot", "resolume", "touchdesigner", "python", "platform", "renderer", "resolution"]),
            ("Audio", ["ableton", "reaper", "traktor"]),
        ]

        for section_label, software_list in software_sections:
            section = tk.LabelFrame(
                scrollable_frame,
                text=f" {section_label} ",
                font=font.Font(family="Segoe UI", size=11, weight="bold"),
                fg=COLORS["text_primary"],
                bg=COLORS["bg_card"],
                padx=15,
                pady=10
            )
            section.pack(fill=tk.X, padx=20, pady=(0, 15))

            for software in software_list:
                # Skip if already has an entry (e.g. touchdesigner appears in both)
                if software in self.software_entries:
                    continue

                current_value = software_defaults.get(software, "")
                label_text = software.replace("_", " ").title()

                row = tk.Frame(section, bg=COLORS["bg_card"])
                row.pack(fill=tk.X, pady=2)

                tk.Label(
                    row,
                    text=f"{label_text}:",
                    font=font.Font(family="Segoe UI", size=10),
                    fg=COLORS["text_secondary"],
                    bg=COLORS["bg_card"],
                    width=18,
                    anchor="w"
                ).pack(side=tk.LEFT)

                var = tk.StringVar(value=current_value)
                entry = tk.Entry(
                    row,
                    textvariable=var,
                    font=font.Font(family="Segoe UI", size=10),
                    bg=COLORS["bg_secondary"],
                    fg=COLORS["text_primary"],
                    insertbackground=COLORS["text_primary"],
                    width=20
                )
                entry.pack(side=tk.LEFT)

                self.software_entries[software] = var

    # ============================================================
    # Startup Apps tab
    # ============================================================
    #
    # Editor for the data-driven launcher in tools/startup/StartupLauncher.ps1.
    # The sidecar JSON at %LOCALAPPDATA%\PipelineManager\startup_apps.json is
    # owned by modules/startup_apps_manager.py — this tab is the user-facing
    # surface. Saves go through sam.save_config() in _save(); the scheduled-
    # task install/uninstall buttons mutate Windows state immediately (not
    # tied to the Save button) because they're irreversible-ish operations
    # the user should opt into explicitly.

    _STARTUP_POSITIONS = ("maximize", "fullscreen", "minimized", "free")
    _STARTUP_DESKTOP_CHOICES = (1, 2, 3, 4, 5, 6)

    @staticmethod
    def _startup_make_toggle(parent, var, on_text="ON", off_text="OFF"):
        """Replacement for tk.Checkbutton — the default indicator reads
        poorly against the dark theme. This button flips between a vivid
        green (on) and muted grey (off) so state is obvious at a glance.
        Tracks the BooleanVar two-way so programmatic changes update the
        visual."""
        btn = make_button(
            parent,
            font=font.Font(family="Segoe UI", size=8, weight="bold"),
            relief=tk.FLAT, cursor="hand2", width=3, padx=4, pady=2,
            borderwidth=0, highlightthickness=0,
        )

        def render():
            if var.get():
                btn.config(text=on_text, bg="#22c55e", fg="white",
                           activebackground="#16a34a", activeforeground="white")
            else:
                btn.config(text=off_text, bg="#374151", fg="#d1d5db",
                           activebackground="#4b5563", activeforeground="white")

        def toggle():
            var.set(not var.get())

        btn.config(command=toggle)
        render()
        var.trace_add("write", lambda *_a: render())
        return btn

    @staticmethod
    def _startup_dim(color, strength=0.55):
        """Blend ``color`` toward the card background (strength = share of
        the original colour kept) for muted-but-still-coloured buttons."""
        def rgb(h):
            h = h.lstrip("#")
            return [int(h[i:i + 2], 16) for i in (0, 2, 4)]
        fg, bg = rgb(color), rgb(COLORS["bg_card"])
        return "#%02x%02x%02x" % tuple(
            round(f * strength + b * (1 - strength)) for f, b in zip(fg, bg)
        )

    def _startup_btn(self, parent, text, command, color=None, size=9):
        """Shared button look for this tab: dimmed colour that keeps its
        meaning (green/red task toggle, blue test, amber import), neutral
        grey for plain utilities."""
        base = color or COLORS["bg_hover"]
        return make_button(
            parent, text=text, command=command,
            bg=self._startup_dim(base), fg=COLORS["text_primary"],
            activebackground=self._startup_dim(base, 0.8),
            activeforeground=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=size),
            relief=tk.FLAT, cursor="hand2", padx=12, pady=4,
        )

    # Pixel widths for the app-list columns (On, Label, Monitor, Desktop,
    # Position, Timeout, Order); column 7 stretches and holds the row buttons.
    _STARTUP_COLS = (46, 130, 68, 68, 108, 88, 48)

    def _startup_grid_columns(self, frame):
        for col, width in enumerate(self._STARTUP_COLS):
            frame.columnconfigure(col, minsize=width)
        frame.columnconfigure(len(self._STARTUP_COLS), weight=1)

    def _startup_build_timing_controls(self, parent):
        """Launcher-wide controls (StartupLauncher.ps1):
          - ``timing.min_window_wait_ms`` — how long the launcher keeps
            watching for an app's window before giving up on it. Windows
            are placed the moment they exist, so this is a bound, not a
            delay.
          - ``final_desktop`` — the desktop the launcher switches to once,
            before launching; apps are moved from there to their own
            desktop.
        The fixed "between desktops" / "before returning" sleeps this
        section used to edit no longer exist in the launcher.
        Both bind the same way per-row app vars do (trace_add -> write
        straight into self._startup_cfg) so the global Save button picks
        them up with no extra sync step."""
        timing = self._startup_cfg.setdefault("timing", {})
        parent.columnconfigure(1, weight=1)

        def _bind(var, store, key, minimum):
            def _cb(*_a):
                try:
                    store[key] = max(minimum, int(var.get()))
                except (ValueError, tk.TclError):
                    pass
            var.trace_add("write", _cb)

        def _row(r, title, hint, widget_factory, unit=None):
            tk.Label(
                parent, text=title, anchor="w",
                font=font.Font(family="Segoe UI", size=9),
                fg=COLORS["text_primary"], bg=COLORS["bg_card"],
            ).grid(row=r, column=0, sticky="w", padx=(0, 12), pady=3)
            ctl = tk.Frame(parent, bg=COLORS["bg_card"])
            ctl.grid(row=r, column=1, sticky="w", pady=3)
            widget_factory(ctl).pack(side=tk.LEFT)
            if unit:
                tk.Label(
                    ctl, text=unit,
                    font=font.Font(family="Segoe UI", size=9),
                    fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
                ).pack(side=tk.LEFT, padx=(4, 0))
            tk.Label(
                ctl, text=hint,
                font=font.Font(family="Segoe UI", size=8),
                fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
            ).pack(side=tk.LEFT, padx=(16, 0))

        self._startup_min_wait_var = tk.IntVar(
            value=int(timing.get("min_window_wait_ms", 30000))
        )
        _bind(self._startup_min_wait_var, self._startup_cfg["timing"],
              "min_window_wait_ms", 1000)
        _row(0, "Give up on a window after",
             "Apps are placed as soon as their window exists; this only "
             "bounds the wait",
             lambda p: ttk.Spinbox(
                 p, from_=1000, to=120000, increment=1000, width=8,
                 textvariable=self._startup_min_wait_var),
             unit="ms")

        self._startup_final_desktop_var = tk.IntVar(
            value=int(self._startup_cfg.get("final_desktop", 1))
        )
        _bind(self._startup_final_desktop_var, self._startup_cfg,
              "final_desktop", 1)
        _row(1, "Landing desktop",
             "Desktop you stay on while apps are sent to theirs",
             lambda p: ttk.Combobox(
                 p, textvariable=self._startup_final_desktop_var,
                 values=list(self._STARTUP_DESKTOP_CHOICES),
                 state="readonly", width=6))

        self._startup_display_watch_var = tk.IntVar(
            value=int(self._startup_cfg.get("display_watch_minutes", 45))
        )
        _bind(self._startup_display_watch_var, self._startup_cfg,
              "display_watch_minutes", 0)
        _row(2, "Wait for a display that is off",
             "Apps for it are moved over once it turns on (0 = off)",
             lambda p: ttk.Spinbox(
                 p, from_=0, to=55, increment=5, width=8,
                 textvariable=self._startup_display_watch_var),
             unit="min")

        self._startup_reopen_var = tk.BooleanVar(
            value=bool(self._startup_cfg.get("reopen_watch", True))
        )
        self._startup_reopen_var.trace_add(
            "write", lambda *_a: self._startup_cfg.__setitem__(
                "reopen_watch", bool(self._startup_reopen_var.get())))
        _row(3, "Put reopened apps back",
             "Close a startup app and open it again: its first window goes "
             "to its monitor + desktop",
             lambda p: self._startup_make_toggle(p, self._startup_reopen_var))

    def _build_startup_apps_tab(self, parent):
        try:
            import startup_apps_manager as sam  # noqa: WPS433
        except ImportError as e:
            tk.Label(
                parent,
                text=f"startup_apps_manager module not available:\n{e}",
                font=font.Font(family="Segoe UI", size=10),
                fg=COLORS["text_secondary"],
                bg=COLORS["bg_primary"],
                justify="left",
            ).pack(padx=20, pady=20, anchor="nw")
            return

        self._sam = sam
        self._startup_cfg = sam.load_config()
        self._startup_monitors = sam.detect_monitors()
        self._startup_row_vars = []  # parallel to cfg["apps"]
        # Filled in by the background workstation probe (see end of tab build).
        self._startup_workstation_choices = []

        # ----- Top: master toggle -----
        top = tk.Frame(parent, bg=COLORS["bg_primary"])
        top.pack(fill=tk.X, padx=20, pady=(10, 4))

        self._startup_enabled_var = tk.BooleanVar(
            value=bool(self._startup_cfg.get("enabled", False))
        )
        # Toggle button + plain label gives a clearer on/off signal than
        # a default Checkbutton's tiny indicator on a dark background.
        self._startup_make_toggle(top, self._startup_enabled_var).pack(side=tk.LEFT)
        tk.Label(
            top,
            text="  Enable startup app launcher  (read by the scheduled task on logon)",
            font=font.Font(family="Segoe UI", size=10, weight="bold"),
            fg=COLORS["text_primary"], bg=COLORS["bg_primary"],
        ).pack(side=tk.LEFT)

        _btn = self._startup_btn

        # Launcher-level actions sit on the master toggle row: they act
        # on the scheduled task / whole launcher, not on one app.
        self._startup_task_btn = _btn(top, "...", self._startup_toggle_task)
        _btn(top, "Test now", self._startup_test_now,
             COLORS["accent_dark"]).pack(side=tk.RIGHT)
        _btn(top, "Move to displays", self._startup_arrange_now).pack(
            side=tk.RIGHT, padx=(0, 6))
        self._startup_task_btn.pack(side=tk.RIGHT, padx=(0, 6))

        # ----- Window placement (wait bound + landing desktop) -----
        timing_frame = tk.LabelFrame(
            parent, text=" Window Placement ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"], bg=COLORS["bg_card"],
            padx=15, pady=8,
        )
        timing_frame.pack(fill=tk.X, padx=20, pady=(6, 4))
        self._startup_build_timing_controls(timing_frame)

        # ----- Dependencies panel -----
        # Compact view of what the launcher needs to work — kept in this
        # tab (not a separate Dependencies tab) because every dep here
        # exists solely to enable this feature. Packed with side=tk.BOTTOM
        # BEFORE the apps box so the apps list (which expands) eats the
        # slack above it instead of pushing this off-screen.
        self._startup_deps_frame = tk.LabelFrame(
            parent, text=" Dependencies ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"], bg=COLORS["bg_card"],
            padx=15, pady=8,
        )
        self._startup_deps_frame.pack(side=tk.BOTTOM, fill=tk.X, padx=20, pady=(4, 10))
        self._startup_render_deps()

        # ----- Apps box -----
        # One card for everything that concerns the app list: monitor info
        # and list-level actions on top, the scrollable list in the middle,
        # the add controls underneath.
        list_frame = tk.LabelFrame(
            parent, text=" Apps ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"], bg=COLORS["bg_card"],
            padx=15, pady=8,
        )
        list_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=(6, 4))

        # Header: monitors (left) + list actions (right)
        apps_hdr = tk.Frame(list_frame, bg=COLORS["bg_card"])
        apps_hdr.pack(fill=tk.X, pady=(0, 6))

        if not self._startup_monitors:
            mon_text = "Monitors: detection unavailable"
        else:
            mon_text = "Monitors:  " + "   ".join(
                f"[{m['index']}] {m['width']}x{m['height']}"
                + (" primary" if m["primary"] else "")
                for m in self._startup_monitors
            )
        tk.Label(
            apps_hdr, text=mon_text,
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
            anchor="w",
        ).pack(side=tk.LEFT)
        self._startup_import_btn = _btn(
            apps_hdr, "Import legacy Startup folder",
            self._startup_import_legacy, COLORS["warning"])
        self._startup_import_btn.pack(side=tk.RIGHT)
        self._startup_attach_tooltip(
            self._startup_import_btn,
            "Import from your old Startup folder",
            "Scans the Desktop1, Desktop2, … subfolders of your legacy "
            "Startup folder and turns each shortcut into an app entry, "
            "using the folder number as its virtual desktop.\n\n"
            "You'll see a preview and choose to add or replace before "
            "anything changes.",
        )
        _btn(apps_hdr, "Refresh paths",
             self._startup_refresh_paths).pack(side=tk.RIGHT, padx=(0, 6))

        # Footer (packed before the list so the list expands above it)
        add_frame = tk.Frame(list_frame, bg=COLORS["bg_card"])
        add_frame.pack(side=tk.BOTTOM, fill=tk.X)
        tk.Frame(list_frame, height=1, bg=COLORS["border"]).pack(
            side=tk.BOTTOM, fill=tk.X, pady=(6, 8))

        list_body = tk.Frame(list_frame, bg=COLORS["bg_card"])
        list_body.pack(fill=tk.BOTH, expand=True)

        canvas = tk.Canvas(list_body, bg=COLORS["bg_card"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_body, orient="vertical", command=canvas.yview)
        self._startup_list_inner = tk.Frame(canvas, bg=COLORS["bg_card"])

        self._startup_list_inner.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        win_id = canvas.create_window((0, 0), window=self._startup_list_inner, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind("<Configure>", lambda e, wid=win_id: canvas.itemconfig(wid, width=e.width))


        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self._startup_choice_map = {}  # label -> workstation name

        tk.Label(
            add_frame, text="Add app:",
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
        ).pack(side=tk.LEFT)

        self._startup_add_combo = ttk.Combobox(
            add_frame, values=[], state="readonly", width=32,
        )
        self._startup_add_combo.set("Checking installed apps...")
        self._startup_add_combo.pack(side=tk.LEFT, padx=(8, 6))

        _btn(add_frame, "Add", self._startup_add_workstation).pack(side=tk.LEFT)

        tk.Label(
            add_frame, text="or",
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
        ).pack(side=tk.LEFT, padx=10)

        _btn(add_frame, "Browse for file...",
             self._startup_browse_custom).pack(side=tk.LEFT)

        # Initial render. The slow probes (workstation apps, scheduled task,
        # dependency check) finish in the background and fill their widgets in.
        self._startup_update_task_button()
        self._startup_render_list()
        self._request_ws_probe(self._startup_apply_ws_probe)

    def _startup_apply_ws_probe(self, rows):
        """Populate the 'Add app' picker once the workstation probe is done."""
        if rows is None:
            self._startup_add_combo.set("")
            return
        # Plain-text indicator (no icons): show the name as-is when the
        # app resolves to a launchable exe, append "(not installed)"
        # otherwise. One entry per catalog name.
        labels, seen = [], set()
        self._startup_choice_map = {}
        self._startup_workstation_choices = []
        for app, path, installed in rows:
            if app.name in seen:
                continue
            seen.add(app.name)
            self._startup_workstation_choices.append(
                {"name": app.name, "resolved_path": path, "installed": installed})
            label = app.name if path else f"{app.name}  (not installed)"
            labels.append(label)
            self._startup_choice_map[label] = app.name
        self._startup_add_combo.config(values=labels)
        self._startup_add_combo.set("")

    # ---------- Dependencies panel ----------

    def _startup_render_deps(self):
        """Re-run the dep check (in the background) and rebuild the panel.
        Called on tab build and from the Recheck button."""
        for child in self._startup_deps_frame.winfo_children():
            child.destroy()
        tk.Label(
            self._startup_deps_frame, text="Checking dependencies...",
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
        ).pack(anchor="w")
        self._startup_deps_gen = getattr(self, "_startup_deps_gen", 0) + 1
        gen = self._startup_deps_gen
        self._run_async(
            self._sam.check_dependencies,
            lambda deps, exc: self._startup_show_deps(gen, deps, exc))

    def _startup_show_deps(self, gen, deps, exc):
        if gen != self._startup_deps_gen:
            return  # a newer Recheck superseded this result
        for child in self._startup_deps_frame.winfo_children():
            child.destroy()
        if exc is not None:
            tk.Label(
                self._startup_deps_frame, text=f"Dependency check failed: {exc}",
                font=font.Font(family="Segoe UI", size=9),
                fg=COLORS["warning"], bg=COLORS["bg_card"],
            ).pack(anchor="w")
            return

        # Header with Recheck button on the right
        hdr = tk.Frame(self._startup_deps_frame, bg=COLORS["bg_card"])
        hdr.pack(fill=tk.X, pady=(0, 4))
        n_ok = sum(1 for d in deps if d["ok"])
        n_req_missing = sum(1 for d in deps if d["required"] and not d["ok"])
        summary = f"{n_ok}/{len(deps)} present"
        if n_req_missing:
            summary += f" — {n_req_missing} required missing"
        tk.Label(
            hdr, text=summary,
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["warning"] if n_req_missing else COLORS["text_secondary"],
            bg=COLORS["bg_card"],
        ).pack(side=tk.LEFT)
        self._startup_btn(
            hdr, "Recheck", self._startup_render_deps,
        ).pack(side=tk.RIGHT)

        for dep in deps:
            self._startup_build_dep_row(dep)

    def _startup_build_dep_row(self, dep):
        row = tk.Frame(self._startup_deps_frame, bg=COLORS["bg_card"])
        row.pack(fill=tk.X, pady=1)

        ok = dep["ok"]
        icon = "✓" if ok else ("!" if not dep["required"] else "✗")
        icon_color = (
            "#22c55e" if ok
            else ("#f59e0b" if not dep["required"] else "#ef4444")
        )

        # Install button on the right first so the detail label can fill
        # the remaining space and wrap cleanly.
        if dep.get("install_label") and dep.get("install_action") and not ok:
            self._startup_btn(
                row, dep["install_label"],
                lambda a=dep["install_action"]: self._startup_run_install(a),
            ).pack(side=tk.RIGHT, padx=(4, 0))
        elif dep.get("install_label") and dep.get("install_action") and ok:
            # Already installed but offer a Reinstall path (useful for the
            # VirtualDesktop module after a Windows update breaks it).
            make_button(
                row, text=dep["install_label"],
                command=lambda a=dep["install_action"]: self._startup_run_install(a),
                bg=COLORS["bg_card"], fg=COLORS["text_secondary"],
                font=font.Font(family="Segoe UI", size=9),
                relief=tk.FLAT, cursor="hand2", padx=10, pady=2,
            ).pack(side=tk.RIGHT, padx=(4, 0))

        tk.Label(
            row, text=icon, width=2,
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=icon_color, bg=COLORS["bg_card"],
        ).pack(side=tk.LEFT)

        name_text = dep["name"]
        if dep["required"] and not ok:
            name_text += "  (required)"
        tk.Label(
            row, text=name_text, width=28, anchor="w",
            font=font.Font(family="Segoe UI", size=10, weight="bold"),
            fg=COLORS["text_primary"], bg=COLORS["bg_card"],
        ).pack(side=tk.LEFT)

        tk.Label(
            row, text=dep.get("detail", ""),
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
            anchor="w", justify="left",
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))

    def _startup_run_install(self, action):
        ok, detail = self._sam.run_install_action(action)
        if ok:
            messagebox.showinfo(
                "Installer launched",
                detail + "\n\nClick Recheck once it's done to refresh the status.",
                parent=self.dialog,
            )
        else:
            messagebox.showerror("Could not launch installer", detail, parent=self.dialog)

    # ---------- Apps list rendering ----------

    def _startup_render_list(self):
        """Rebuild every row from the in-memory cfg. Called whenever the
        list changes (add/remove/reorder/import)."""
        for child in self._startup_list_inner.winfo_children():
            child.destroy()
        self._startup_row_vars = []

        apps = self._startup_cfg.get("apps", [])
        if not apps:
            tk.Label(
                self._startup_list_inner,
                text="No startup apps configured. Add one from the picker below, "
                     "or click Import to pull in existing shortcuts.",
                font=font.Font(family="Segoe UI", size=9, slant="italic"),
                fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
                wraplength=600, justify="left",
            ).pack(anchor="nw", padx=4, pady=8)
            return

        # Header row — shares _STARTUP_COLS with the rows so columns line up
        hdr = tk.Frame(self._startup_list_inner, bg=COLORS["bg_card"])
        hdr.pack(fill=tk.X, padx=2, pady=(0, 4))
        self._startup_grid_columns(hdr)
        for col, text in enumerate(
            ["On", "Label", "Monitor", "Desktop", "Position", "Timeout", "Order"]
        ):
            tk.Label(
                hdr, text=text, anchor="w",
                font=font.Font(family="Segoe UI", size=9, weight="bold"),
                fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
            ).grid(row=0, column=col, sticky="w")

        monitor_count = max(1, len(self._startup_monitors) or 1)
        monitor_choices = list(range(1, max(monitor_count, 1) + 1))

        for idx, app in enumerate(apps):
            self._startup_build_row(idx, app, monitor_choices)

    def _startup_build_row(self, idx, app, monitor_choices):
        row = tk.Frame(self._startup_list_inner, bg=COLORS["bg_card"])
        row.pack(fill=tk.X, padx=2, pady=1)

        enabled_var = tk.BooleanVar(value=bool(app.get("enabled", True)))
        monitor_var = tk.IntVar(value=int(app.get("monitor") or 1))
        desktop_var = tk.IntVar(value=int(app.get("virtual_desktop") or 1))
        position_var = tk.StringVar(value=str(app.get("position") or "maximize"))
        timeout_var = tk.IntVar(value=int(app.get("window_timeout_ms") or 5000))

        # Wire each var so changes flow into the cfg immediately. Saves
        # pick up the latest cfg in _save() with no extra wiring.
        def _bind(var, key, cast):
            def _cb(*_a, key=key, cast=cast, var=var, idx=idx):
                try:
                    self._startup_cfg["apps"][idx][key] = cast(var.get())
                except (ValueError, IndexError):
                    pass
            var.trace_add("write", _cb)
        _bind(enabled_var, "enabled", bool)
        _bind(monitor_var, "monitor", int)
        _bind(desktop_var, "virtual_desktop", int)
        _bind(position_var, "position", str)
        _bind(timeout_var, "window_timeout_ms", int)

        self._startup_row_vars.append({
            "enabled": enabled_var, "monitor": monitor_var,
            "desktop": desktop_var, "position": position_var,
            "timeout": timeout_var,
        })

        self._startup_grid_columns(row)
        self._startup_make_toggle(row, enabled_var).grid(row=0, column=0, sticky="w")

        label = app.get("label") or "(unnamed)"
        path = app.get("resolved_path") or app.get("custom_path") or ""
        path_ok = bool(path) and os.path.isfile(path)
        label_color = COLORS["text_primary"] if path_ok else "#f59e0b"  # amber when missing
        tooltip = path or "(unresolved path)"
        lbl = tk.Label(
            row, text=label, anchor="w",
            font=font.Font(family="Segoe UI", size=10),
            fg=label_color, bg=COLORS["bg_card"],
        )
        lbl.grid(row=0, column=1, sticky="w")
        # Lightweight "tooltip": click the label to print path to status — keep simple
        lbl.bind("<Button-1>", lambda e, p=tooltip: messagebox.showinfo("Path", p, parent=self.dialog))

        ttk.Combobox(
            row, textvariable=monitor_var, values=monitor_choices,
            state="readonly", width=4,
        ).grid(row=0, column=2, sticky="w")

        ttk.Combobox(
            row, textvariable=desktop_var, values=list(self._STARTUP_DESKTOP_CHOICES),
            state="readonly", width=4,
        ).grid(row=0, column=3, sticky="w")

        ttk.Combobox(
            row, textvariable=position_var, values=list(self._STARTUP_POSITIONS),
            state="readonly", width=10,
        ).grid(row=0, column=4, sticky="w")

        # How long the launcher waits for this app's window before giving
        # up on placing it — was a hardcoded 2500ms (browsers) / 5000ms
        # (everything else) guess by path pattern; now per-app, 5000ms
        # default for every app regardless of type.
        ttk.Spinbox(
            row, from_=500, to=30000, increment=500, width=7,
            textvariable=timeout_var,
        ).grid(row=0, column=5, sticky="w")

        # Order is implicit (list index within its desktop); show order
        # number for clarity but the buttons drive it.
        tk.Label(
            row, text=str(app.get("launch_order", 0)), anchor="w",
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
        ).grid(row=0, column=6, sticky="w")

        # Right-side action buttons
        actions = tk.Frame(row, bg=COLORS["bg_card"])
        actions.grid(row=0, column=7, sticky="e")
        for text, fg, cmd, size in (
            ("↑", COLORS["text_secondary"], lambda i=idx: self._startup_move(i, -1), 10),
            ("↓", COLORS["text_secondary"], lambda i=idx: self._startup_move(i, +1), 10),
            ("×", "#ef4444", lambda i=idx: self._startup_remove(i), 11),
        ):
            make_button(
                actions, text=text, command=cmd,
                bg=COLORS["bg_card"], fg=fg,
                activebackground=COLORS["bg_card"], activeforeground=fg,
                font=font.Font(family="Segoe UI", size=size,
                               weight="bold" if text == "×" else "normal"),
                relief=tk.FLAT, cursor="hand2", width=2, padx=0, pady=0,
            ).pack(side=tk.LEFT)

    # ---------- List mutations ----------

    def _startup_remove(self, idx):
        try:
            removed = self._startup_cfg["apps"].pop(idx)
        except IndexError:
            return
        self._startup_renumber_orders()
        self._startup_render_list()
        logger.info("Removed startup app: %s", removed.get("label"))

    def _startup_move(self, idx, delta):
        apps = self._startup_cfg.get("apps", [])
        new_idx = idx + delta
        if new_idx < 0 or new_idx >= len(apps):
            return
        apps[idx], apps[new_idx] = apps[new_idx], apps[idx]
        self._startup_renumber_orders()
        self._startup_render_list()

    def _startup_renumber_orders(self):
        """Renumber launch_order within each virtual_desktop based on
        list position. Keeps the JSON tidy + the launcher deterministic."""
        per_desktop_counter: dict = {}
        for app in self._startup_cfg.get("apps", []):
            vd = int(app.get("virtual_desktop") or 1)
            per_desktop_counter.setdefault(vd, 0)
            app["launch_order"] = per_desktop_counter[vd]
            per_desktop_counter[vd] += 1

    def _startup_add_workstation(self):
        label = self._startup_add_combo.get()
        if not label:
            return
        name = self._startup_choice_map.get(label)
        if not name:
            return
        sam = self._sam
        resolved = sam.resolve_workstation_app(name) or ""
        entry = sam.new_app_entry(
            label=name,
            source="workstation_app",
            workstation_name=name,
            resolved_path=resolved,
            monitor=1,
            virtual_desktop=1,
            position="maximize",
            launch_order=len(self._startup_cfg.get("apps", [])),
            enabled=True,
        )
        self._startup_cfg.setdefault("apps", []).append(entry)
        self._startup_renumber_orders()
        self._startup_render_list()
        self._startup_add_combo.set("")

    def _startup_browse_custom(self):
        path = filedialog.askopenfilename(
            parent=self.dialog,
            title="Pick an .exe, .lnk, .bat, or .url to launch at startup",
            filetypes=[
                ("Launchable", "*.exe *.lnk *.bat *.url *.cmd *.vbs"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return
        sam = self._sam
        label = os.path.splitext(os.path.basename(path))[0]
        if path.lower().endswith(".lnk"):
            target, args = sam.resolve_shortcut(path)
        else:
            target, args = path, ""
        entry = sam.new_app_entry(
            label=label,
            source="custom_path",
            custom_path=path,
            resolved_path=target,
            args=args,
            monitor=1,
            virtual_desktop=1,
            position="maximize",
            launch_order=len(self._startup_cfg.get("apps", [])),
            enabled=True,
        )
        self._startup_cfg.setdefault("apps", []).append(entry)
        self._startup_renumber_orders()
        self._startup_render_list()

    def _startup_attach_tooltip(self, widget, title, body, delay_ms=400):
        """Small dark info card that appears under ``widget`` after a short
        hover and disappears on leave/click."""
        state = {"job": None, "tip": None}

        def hide(_e=None):
            if state["job"]:
                widget.after_cancel(state["job"])
                state["job"] = None
            if state["tip"]:
                state["tip"].destroy()
                state["tip"] = None

        def show():
            state["job"] = None
            tip = tk.Toplevel(widget)
            tip.wm_overrideredirect(True)
            tip.attributes("-topmost", True)
            card = tk.Frame(
                tip, bg=COLORS["bg_primary"],
                highlightbackground=COLORS["border"], highlightthickness=1,
                padx=12, pady=10 if body else 5,
            )
            card.pack()
            tk.Label(
                card, text=title, anchor="w", justify="left",
                font=font.Font(family="Segoe UI", size=9, weight="bold"),
                fg=COLORS["text_primary"], bg=COLORS["bg_primary"],
            ).pack(anchor="w")
            if body:
                tk.Label(
                    card, text=body, anchor="w", justify="left", wraplength=340,
                    font=font.Font(family="Segoe UI", size=9),
                    fg=COLORS["text_secondary"], bg=COLORS["bg_primary"],
                ).pack(anchor="w", pady=(4, 0))
            tip.update_idletasks()
            # Right-align under the widget so it stays inside the dialog.
            x = widget.winfo_rootx() + widget.winfo_width() - tip.winfo_reqwidth()
            y = widget.winfo_rooty() + widget.winfo_height() + 6
            tip.wm_geometry(f"+{max(0, x)}+{y}")
            state["tip"] = tip

        def schedule(_e=None):
            hide()
            state["job"] = widget.after(delay_ms, show)

        widget.bind("<Enter>", schedule, add="+")
        widget.bind("<Leave>", hide, add="+")
        widget.bind("<ButtonPress>", hide, add="+")

    def _startup_import_legacy(self):
        sam = self._sam
        root = str(sam._legacy_startup_root())
        discovered = sam.find_importable_shortcuts()
        if not discovered:
            messagebox.showinfo(
                "Nothing to import",
                f"No shortcuts found to import.\n\n"
                f"Expected a folder layout like:\n"
                f"  {root}\\Desktop1\\MyApp.lnk\n"
                f"  {root}\\Desktop2\\Other.lnk\n\n"
                "Each DesktopN subfolder maps to virtual desktop N.",
                parent=self.dialog,
            )
            return
        choice = self._startup_import_dialog(root, discovered)
        if choice is None:
            return
        sam.import_existing_shortcuts(self._startup_cfg, replace=(choice == "replace"))
        self._startup_renumber_orders()
        self._startup_render_list()

    def _startup_import_dialog(self, root, discovered):
        """Explains what the import does, previews what was found per
        desktop, and offers Add / Replace / Cancel as labelled buttons
        (instead of a Yes/No/Cancel that needs reading the fine print).
        Returns "append", "replace" or None."""
        existing = len(self._startup_cfg.get("apps", []))
        result = {"value": None}

        dlg = tk.Toplevel(self.dialog)
        dlg.title("Import legacy Startup folder")
        dlg.configure(bg=COLORS["bg_primary"])
        dlg.transient(self.dialog)
        dlg.resizable(False, False)

        body = tk.Frame(dlg, bg=COLORS["bg_primary"], padx=20, pady=16)
        body.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            body, text="Import from your old Startup folder",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"], bg=COLORS["bg_primary"],
        ).pack(anchor="w")
        tk.Label(
            body, justify="left", anchor="w", wraplength=420,
            text=f"Found {len(discovered)} shortcut(s) in {root}. "
                 "Each DesktopN subfolder becomes virtual desktop N; "
                 "you can fine-tune monitor, position and timeout afterwards.",
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_primary"],
        ).pack(anchor="w", pady=(4, 10))

        preview = tk.Frame(body, bg=COLORS["bg_card"], padx=12, pady=8)
        preview.pack(fill=tk.X)
        by_desktop: dict = {}
        for entry in discovered:
            by_desktop.setdefault(int(entry.get("virtual_desktop") or 1), []).append(
                entry.get("label") or "(unnamed)")
        for vd in sorted(by_desktop):
            row = tk.Frame(preview, bg=COLORS["bg_card"])
            row.pack(fill=tk.X, pady=1)
            tk.Label(
                row, text=f"Desktop {vd}", width=10, anchor="w",
                font=font.Font(family="Segoe UI", size=9, weight="bold"),
                fg=COLORS["text_primary"], bg=COLORS["bg_card"],
            ).pack(side=tk.LEFT, anchor="n")
            tk.Label(
                row, text=", ".join(by_desktop[vd]), anchor="w",
                justify="left", wraplength=320,
                font=font.Font(family="Segoe UI", size=9),
                fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
            ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        def finish(value):
            result["value"] = value
            dlg.destroy()

        btns = tk.Frame(body, bg=COLORS["bg_primary"])
        btns.pack(fill=tk.X, pady=(14, 0))
        self._startup_btn(
            btns, "Cancel", lambda: finish(None),
        ).pack(side=tk.RIGHT)
        self._startup_btn(
            btns, f"Replace current list ({existing})" if existing else "Replace current list",
            lambda: finish("replace"), COLORS["error"],
        ).pack(side=tk.RIGHT, padx=(0, 6))
        self._startup_btn(
            btns, "Add to current list", lambda: finish("append"),
            COLORS["accent_dark"],
        ).pack(side=tk.RIGHT, padx=(0, 6))

        dlg.protocol("WM_DELETE_WINDOW", lambda: finish(None))
        dlg.update_idletasks()
        x = self.dialog.winfo_rootx() + (self.dialog.winfo_width() - dlg.winfo_reqwidth()) // 2
        y = self.dialog.winfo_rooty() + (self.dialog.winfo_height() - dlg.winfo_reqheight()) // 3
        dlg.geometry(f"+{max(0, x)}+{max(0, y)}")
        dlg.grab_set()
        dlg.focus_set()
        self.dialog.wait_window(dlg)
        return result["value"]

    def _startup_refresh_paths(self):
        """Re-resolve every entry's resolved_path. Useful after installing
        an app or moving a custom file."""
        self._sam.refresh_resolved_paths(self._startup_cfg)
        self._startup_render_list()

    # ---------- Scheduled task ----------

    def _startup_update_task_button(self):
        """Show 'Checking...' now; the Task Scheduler query (a PowerShell
        launch) runs in the background and sets the real label."""
        self._startup_task_btn.config(text="Checking scheduled task...")
        self._run_async(self._sam.is_task_installed, self._startup_apply_task_state)

    def _startup_apply_task_state(self, installed, exc):
        if exc is not None:
            self._startup_task_btn.config(text="Scheduled task: check failed")
            return
        # Green = safe/constructive (nothing installed yet); red = this
        # click removes the logon automation. Both dimmed to sit quietly.
        if installed:
            text, color = "Uninstall scheduled task", COLORS["error"]
        else:
            text, color = "Install scheduled task", COLORS["success"]
        self._startup_task_btn.config(
            text=text, bg=self._startup_dim(color),
            activebackground=self._startup_dim(color, 0.75),
        )

    def _startup_toggle_task(self):
        sam = self._sam
        if sam.is_task_installed():
            if not messagebox.askyesno(
                "Uninstall scheduled task?",
                "This removes the FastRack_StartupLauncher entry from Task Scheduler.\n"
                "The launcher will no longer run automatically on logon.\n\n"
                "Continue?",
                parent=self.dialog,
            ):
                return
            ok, detail = sam.uninstall_scheduled_task()
        else:
            # Make sure the launcher is deployed before we register a task
            # that points at it.
            deploy_ok, deploy_detail = sam.deploy_launcher_script()
            if not deploy_ok:
                messagebox.showerror(
                    "Could not deploy launcher",
                    f"Cannot install scheduled task because the launcher "
                    f"could not be copied to your AppData folder:\n\n{deploy_detail}",
                    parent=self.dialog,
                )
                return
            ok, detail = sam.install_scheduled_task()
        if ok:
            messagebox.showinfo("Done", detail, parent=self.dialog)
        else:
            messagebox.showerror("Scheduled task error", detail, parent=self.dialog)
        self._startup_update_task_button()

    def _startup_test_now(self):
        """Save current settings first, then invoke the launcher in a
        visible console so the user can watch."""
        sam = self._sam
        self._startup_cfg["enabled"] = bool(self._startup_enabled_var.get())
        try:
            sam.save_config(self._startup_cfg)
        except OSError as e:
            messagebox.showerror("Save failed", str(e), parent=self.dialog)
            return
        ok, detail = sam.run_launcher_now()
        if not ok:
            messagebox.showerror("Could not run launcher", detail, parent=self.dialog)

    def _startup_arrange_now(self):
        """Save, then move the already-open startup apps to their
        configured monitor/desktop (for a display that was off at logon).
        Nothing is launched."""
        sam = self._sam
        self._startup_cfg["enabled"] = bool(self._startup_enabled_var.get())
        try:
            sam.save_config(self._startup_cfg)
        except OSError as e:
            messagebox.showerror("Save failed", str(e), parent=self.dialog)
            return
        ok, detail = sam.arrange_windows_now()
        if not ok:
            messagebox.showerror("Could not move apps", detail, parent=self.dialog)

    # ============================================================
    # Workstation Apps tab
    # ============================================================
    #
    # Status viewer + thin launcher over modules/workstation_apps.py.
    # Per-app install runs winget in a new console (so the dialog stays
    # responsive); "Install All Missing" hands off to install.py --step
    # apps so the user gets the full picker UI in a console.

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

    def _build_workstation_apps_tab(self, parent):
        """Build the Workstation Apps tab: status overview + install actions."""
        try:
            import workstation_apps as wa  # noqa: WPS433
        except ImportError as e:
            tk.Label(
                parent,
                text=f"workstation_apps module not available:\n{e}",
                font=font.Font(family="Segoe UI", size=10),
                fg=COLORS["text_secondary"],
                bg=COLORS["bg_primary"],
                justify="left",
            ).pack(padx=20, pady=20, anchor="nw")
            return

        self._wa = wa  # cached for action callbacks

        # Header: summary line + action buttons
        header = tk.Frame(parent, bg=COLORS["bg_primary"])
        header.pack(fill=tk.X, padx=20, pady=(10, 5))

        self._apps_summary_var = tk.StringVar(value="Loading...")
        tk.Label(
            header,
            textvariable=self._apps_summary_var,
            font=font.Font(family="Segoe UI", size=10, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_primary"],
        ).pack(side=tk.LEFT)

        actions = tk.Frame(parent, bg=COLORS["bg_primary"])
        actions.pack(fill=tk.X, padx=20, pady=(0, 10))

        make_button(
            actions, text="Install Missing...",
            command=self._apps_install_missing_console,
            bg=COLORS["bg_secondary"], fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=10),
            relief=tk.FLAT, cursor="hand2", padx=15, pady=6,
        ).pack(side=tk.LEFT)

        make_button(
            actions, text="Refresh",
            command=lambda: self._apps_refresh(fresh=True),
            bg=COLORS["bg_secondary"], fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=10),
            relief=tk.FLAT, cursor="hand2", padx=15, pady=6,
        ).pack(side=tk.LEFT, padx=(10, 0))


        # Scrollable body for the per-category app lists
        body = tk.Frame(parent, bg=COLORS["bg_primary"])
        body.pack(fill=tk.BOTH, expand=True, padx=20, pady=(0, 10))

        canvas = tk.Canvas(body, bg=COLORS["bg_primary"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        self._apps_list_frame = tk.Frame(canvas, bg=COLORS["bg_primary"])

        self._apps_list_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        win_id_apps = canvas.create_window((0, 0), window=self._apps_list_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind("<Configure>", lambda e, wid=win_id_apps: canvas.itemconfig(wid, width=e.width))


        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self._apps_refresh()

    def _apps_refresh(self, fresh=False):
        """Re-read app status and rebuild the per-category rows.

        The probe (which also invalidates the install-detection cache, so
        apps installed since the dialog opened show up) runs in the
        background; the list shows 'Checking...' meanwhile. ``fresh``
        forces a new probe instead of reusing the one from dialog open."""
        if not hasattr(self, "_apps_list_frame"):
            return
        for child in self._apps_list_frame.winfo_children():
            child.destroy()
        self._apps_summary_var.set("Checking installed apps...")
        self._request_ws_probe(self._apps_show, fresh=fresh)

    def _apps_show(self, rows):
        wa = self._wa
        for child in self._apps_list_frame.winfo_children():
            child.destroy()
        if rows is None:
            self._apps_summary_var.set("Could not check installed apps")
            return
        apps = [a for a, _path, _inst in rows]
        installed_by_id = {id(a): inst for a, _path, inst in rows}
        if not apps:
            tk.Label(
                self._apps_list_frame,
                text="No workstation_apps configured in setup_config.json.",
                font=font.Font(family="Segoe UI", size=10, slant="italic"),
                fg=COLORS["text_secondary"], bg=COLORS["bg_primary"],
            ).pack(anchor="nw", pady=10)
            self._apps_summary_var.set("No apps configured")
            return

        n_installed = sum(1 for inst in installed_by_id.values() if inst)
        self._apps_summary_var.set(
            f"{n_installed}/{len(apps)} installed, "
            f"{len(apps) - n_installed} missing"
        )

        grouped = wa.apps_by_category(apps)
        for cat, cat_apps in grouped.items():
            section = tk.LabelFrame(
                self._apps_list_frame,
                text=f" {cat} ",
                font=font.Font(family="Segoe UI", size=10, weight="bold"),
                fg=COLORS["text_primary"], bg=COLORS["bg_card"],
                padx=10, pady=6,
            )
            section.pack(fill=tk.X, pady=(0, 8), anchor="nw")

            for a in cat_apps:
                self._build_app_row(section, a, wa, installed_by_id.get(id(a), False))

    def _build_app_row(self, parent, app, wa, installed):
        """One row per app: status icon, name, description, download button."""
        row = tk.Frame(parent, bg=COLORS["bg_card"])
        row.pack(fill=tk.X, pady=2)

        if installed:
            icon, icon_color = "✓", "#22c55e"
            status_text = app.why
        else:
            icon, icon_color = "✗", "#ef4444"
            method = "winget" if app.install_method == "winget" else "manual"
            status_text = f"missing ({method}) — {app.why}"

        # Pack the download button first (side=RIGHT) so it is always
        # visible; the status label fills whatever space remains and wraps.
        if app.url:
            make_button(
                row, text="Download",
                command=lambda a=app: self._wa.open_download_page(a),
                bg=COLORS["bg_secondary"], fg=COLORS["text_primary"],
                font=font.Font(family="Segoe UI", size=9),
                relief=tk.FLAT, cursor="hand2", padx=8, pady=2,
            ).pack(side=tk.RIGHT, padx=(4, 0))

        tk.Label(
            row, text=icon,
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=icon_color, bg=COLORS["bg_card"], width=2,
        ).pack(side=tk.LEFT)

        tk.Label(
            row, text=app.name,
            font=font.Font(family="Segoe UI", size=10, weight="bold"),
            fg=COLORS["text_primary"], bg=COLORS["bg_card"],
            width=20, anchor="w",
        ).pack(side=tk.LEFT)

        status_label = tk.Label(
            row, text=status_text,
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
            anchor="w", justify="left",
        )
        status_label.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))

        # Keep wraplength in sync with the label's actual width so text
        # wraps instead of being clipped when the dialog is narrow.
        def _update_wrap(e, lbl=status_label):
            w = e.width - 4
            if w > 10:
                lbl.config(wraplength=w)

        status_label.bind("<Configure>", _update_wrap)

    def _apps_install_one(self, app):
        """Install one app. winget = new console; manual = open URL."""
        wa = self._wa
        if app.install_method == "winget" and app.winget_id:
            if sys.platform != "win32" or not wa.winget_available():
                messagebox.showwarning(
                    "winget unavailable",
                    f"winget is not available on this machine.\n\n"
                    f"Install {app.name} manually from:\n{app.url}",
                    parent=self.dialog,
                )
                return
            try:
                # Open a new console so winget can show progress and the
                # user can confirm UAC prompts. cmd /k keeps the window
                # up after winget finishes so success/failure stays
                # visible.
                subprocess.Popen(
                    ["cmd", "/k", "winget", "install", "--id", app.winget_id,
                     "--accept-source-agreements",
                     "--accept-package-agreements"],
                    creationflags=subprocess.CREATE_NEW_CONSOLE,
                )
                logger.info("Launched winget install for %s", app.name)
                messagebox.showinfo(
                    "Install Started",
                    f"winget is installing {app.name} in a new console.\n\n"
                    "Click Refresh after it finishes to update the status.",
                    parent=self.dialog,
                )
            except Exception as e:
                logger.exception("winget install failed to launch")
                messagebox.showerror(
                    "Launch Failed",
                    f"Could not start winget:\n{e}",
                    parent=self.dialog,
                )
            return

        # Manual install: open the vendor download page
        if not app.url:
            messagebox.showinfo(
                app.name,
                "No download URL configured for this app.",
                parent=self.dialog,
            )
            return
        if not wa.open_download_page(app):
            messagebox.showwarning(
                "Could not open browser",
                f"Open this URL manually:\n{app.url}",
                parent=self.dialog,
            )

    def _apps_install_missing_console(self):
        """Hand off to install.py --step apps for the full picker UI. Needs a
        real, visible, interactive terminal (the picker reads input()) - a
        plain background Popen on macOS/Linux would inherit no usable stdin
        and just hang, so each platform opens its own kind of console."""
        project_root = self._project_root()
        script_path = os.path.join(project_root, "install.py")
        if not os.path.isfile(script_path):
            messagebox.showerror(
                "install.py Not Found",
                f"Could not locate:\n{script_path}",
                parent=self.dialog,
            )
            return
        exe = self._console_python()
        try:
            if sys.platform == "win32":
                subprocess.Popen(
                    ["cmd", "/k", exe, script_path, "--step", "apps"],
                    cwd=project_root,
                    creationflags=subprocess.CREATE_NEW_CONSOLE,
                )
            elif sys.platform == "darwin":
                import shlex
                import tempfile
                script_body = (
                    "#!/bin/bash\n"
                    f"cd {shlex.quote(project_root)}\n"
                    f"{shlex.quote(exe)} {shlex.quote(script_path)} --step apps\n"
                    'echo\necho "Press Enter to close..."\nread\n'
                )
                fd, tmp_path = tempfile.mkstemp(suffix=".command")
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(script_body)
                os.chmod(tmp_path, 0o755)
                subprocess.Popen(["open", tmp_path])
            else:
                messagebox.showwarning(
                    "Not Supported",
                    "No interactive-console launcher for this platform yet.\n"
                    f"Run manually: {exe} {script_path} --step apps",
                    parent=self.dialog,
                )
                return
            logger.info("Launched install.py --step apps in new console")
        except Exception as e:
            logger.exception("Failed to launch install.py")
            messagebox.showerror(
                "Launch Failed",
                f"Could not start install.py:\n{e}",
                parent=self.dialog,
            )

    def _build_button_row(self):
        """Build the button row at the bottom of the dialog."""
        button_frame = tk.Frame(self.dialog, bg=COLORS["bg_primary"])
        button_frame.pack(side=tk.BOTTOM, fill=tk.X, padx=20, pady=15)

        # Reset button (left side)
        reset_btn = make_button(
            button_frame,
            text="Reset Defaults",
            command=self._reset_defaults,
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=10),
            relief=tk.FLAT,
            cursor="hand2",
            padx=15,
            pady=8
        )
        reset_btn.pack(side=tk.LEFT)

        # Cancel button (right side)
        cancel_btn = make_button(
            button_frame,
            text="Cancel",
            command=self._cancel,
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=10),
            relief=tk.FLAT,
            cursor="hand2",
            padx=15,
            pady=8
        )
        cancel_btn.pack(side=tk.RIGHT, padx=(10, 0))

        # Save button (right side)
        save_btn = self._save_btn = make_button(
            button_frame,
            text="Save",
            command=self._save,
            bg=COLORS["accent_dark"],
            fg="#ffffff",
            font=font.Font(family="Segoe UI", size=10, weight="bold"),
            relief=tk.FLAT,
            cursor="hand2",
            padx=20,
            pady=8
        )
        save_btn.pack(side=tk.RIGHT)

    def _validate_paths(self):
        """Validate current path entries and update status labels."""
        # Validate work drive
        work_drive = self.work_drive_var.get()
        work_valid, work_msg = self.settings.validate_drive(work_drive)

        if work_valid:
            self.work_status_label.config(text=f"OK {work_msg}", fg=COLORS["success"])
        else:
            self.work_status_label.config(text=f"! {work_msg}", fg=COLORS["warning"])

        # Validate active base
        active_base = self.active_base_var.get()
        active_valid, active_msg = self.settings.validate_drive(active_base)

        if active_valid:
            self.active_status_label.config(text=f"OK {active_msg}", fg=COLORS["success"])
        else:
            self.active_status_label.config(text=f"! {active_msg}", fg=COLORS["warning"])

        # Validate archive base
        archive_base = self.archive_base_var.get()
        archive_valid, archive_msg = self.settings.validate_drive(archive_base)

        if archive_valid:
            self.archive_status_label.config(text=f"OK {archive_msg}", fg=COLORS["success"])
        else:
            self.archive_status_label.config(text=f"! {archive_msg}", fg=COLORS["warning"])

        # Validate mapped software path
        mapped_sw = self.mapped_sw_var.get()
        sw_valid, sw_msg = self.settings.validate_drive(mapped_sw)

        if sw_valid:
            self.mapped_sw_status_label.config(text=f"OK {sw_msg}", fg=COLORS["success"])
        else:
            self.mapped_sw_status_label.config(text=f"! {sw_msg}", fg=COLORS["warning"])

        # Validate launchers path
        launchers = self.launchers_var.get()
        launch_valid, launch_msg = self.settings.validate_drive(launchers)

        if launch_valid:
            self.launchers_status_label.config(text=f"OK {launch_msg}", fg=COLORS["success"])
        else:
            self.launchers_status_label.config(text=f"! {launch_msg}", fg=COLORS["warning"])

        # Validate boekhouding base (blank = derived default, always OK)
        boek_explicit = self.boekhouding_base_var.get().strip()
        if not boek_explicit:
            self.boekhouding_status_label.config(
                text=f"(default: {self.settings.get_boekhouding_base()})",
                fg=COLORS["text_secondary"])
        else:
            boek_valid, boek_msg = self.settings.validate_drive(boek_explicit)
            if boek_valid:
                self.boekhouding_status_label.config(text=f"OK {boek_msg}", fg=COLORS["success"])
            else:
                self.boekhouding_status_label.config(text=f"! {boek_msg}", fg=COLORS["warning"])

        # Update category path labels
        self._update_category_paths()

    def _update_category_paths(self):
        """Update category path labels based on current drive settings."""
        work_drive = self.work_drive_var.get()
        archive_base = self.archive_base_var.get()

        for category, labels in self.category_labels.items():
            cat_config = self.settings.get_category_config(category)
            work_subpath = cat_config.get("work_subpath", category)
            archive_subpath = cat_config.get("archive_subpath", category)

            work_path = f"{work_drive}\\{work_subpath}".replace('\\', '/')
            archive_path = f"{archive_base}\\{archive_subpath}".replace('\\', '/')

            labels["work"].config(text=work_path)
            labels["archive"].config(text=archive_path)

    def _browse_archive(self):
        """Open folder browser for archive base."""
        current = self.archive_base_var.get()
        initial_dir = current if os.path.isdir(current) else None

        folder = filedialog.askdirectory(
            parent=self.dialog,
            title="Select Archive Base Directory",
            initialdir=initial_dir
        )

        if folder:
            # Normalize to Windows path format
            folder = folder.replace('/', '\\')
            self.archive_base_var.set(folder)
            self._validate_paths()

    def _browse_active(self):
        """Open folder browser for active base."""
        current = self.active_base_var.get()
        initial_dir = current if os.path.isdir(current) else None

        folder = filedialog.askdirectory(
            parent=self.dialog,
            title="Select Active Base Directory",
            initialdir=initial_dir
        )

        if folder:
            folder = folder.replace('/', '\\')
            self.active_base_var.set(folder)
            self._validate_paths()

    def _clear_boekhouding_base(self):
        """Clear the Boekhouding override so it falls back to the derived default."""
        self.boekhouding_base_var.set("")
        self._validate_paths()

    def _browse_to_var(self, var, title):
        """Open folder browser and set the result to a StringVar."""
        current = var.get()
        initial_dir = current if os.path.isdir(current) else None
        folder = filedialog.askdirectory(
            parent=self.dialog,
            title=title,
            initialdir=initial_dir
        )
        if folder:
            var.set(folder.replace('/', '\\'))

    def _reset_defaults(self):
        """Reset to default values."""
        if messagebox.askyesno(
            "Reset Defaults",
            "Reset all settings to default values?\n\n"
            "This will reset:\n"
            "- Active Drive: I:\n"
            "- Active Base: D:\\_work\\Active\n"
            "- Archive Base: D:\\_work\\Archive\n"
            "- All software version defaults",
            parent=self.dialog
        ):
            # Reset paths from DEFAULT_CONFIG
            defaults = self.settings.DEFAULT_CONFIG
            self.work_drive_var.set(defaults["drives"]["work"])
            self.active_base_var.set(defaults["drives"]["active_base"])
            self.archive_base_var.set(defaults["drives"]["archive_base"])
            self.mapped_sw_var.set(defaults["software_sync"]["mapped_software_path"])
            self.mapped_hw_var.set("")
            self.launchers_var.set(defaults["software_sync"]["launchers_base_path"])
            self.boekhouding_base_var.set(defaults.get("business", {}).get("boekhouding_base", ""))
            self._validate_paths()

            # Reset software defaults in UI
            if hasattr(self, 'software_entries'):
                defaults = self.settings.DEFAULT_CONFIG.get("software_defaults", {})
                for software, var in self.software_entries.items():
                    var.set(defaults.get(software, ""))

    def _save(self):
        """Save settings and close dialog."""
        work_drive = self.work_drive_var.get()
        active_base = self.active_base_var.get()
        archive_base = self.archive_base_var.get()

        # Validate before saving
        work_valid, _ = self.settings.validate_drive(work_drive)
        active_valid, _ = self.settings.validate_drive(active_base)
        archive_valid, _ = self.settings.validate_drive(archive_base)

        if not work_valid or not active_valid or not archive_valid:
            if not messagebox.askyesno(
                "Invalid Paths",
                "Some paths could not be validated.\n\n"
                "Save anyway? (You can fix this later)",
                parent=self.dialog
            ):
                return

        # Save path config
        self.settings.set_work_drive(work_drive)
        self.settings.set_active_base(active_base)
        self.settings.set_archive_base(archive_base)
        self.settings.set_mapped_software_path(self.mapped_sw_var.get())
        self.settings.set_mapped_hardware_path(self.mapped_hw_var.get())
        self.settings.set_launchers_base_path(self.launchers_var.get())
        self.settings.set_boekhouding_base(self.boekhouding_base_var.get().strip())

        # Save software defaults
        if hasattr(self, 'software_entries'):
            versions = {software: var.get() for software, var in self.software_entries.items()}
            self.settings.set_software_defaults(**versions)

        # Save general settings
        self.settings.set_start_fullscreen(self.start_fullscreen_var.get())
        self.settings.set_always_on_bottom(self.always_on_bottom_var.get())
        if hasattr(self, "profile_backup_enabled_var"):
            self.settings.set_profile_backup(
                self.profile_backup_enabled_var.get(),
                self.profile_backup_folder_var.get().strip(),
                self.profile_backup_keep_var.get())

        # Sync drive_mappings + wait_for_drives into the startup-apps
        # config from the Drives tab's current mappings. The launcher
        # uses drive_mappings to run `subst` itself at logon — HKCU\Run
        # subst entries on cold boot regularly take 30+ seconds (or
        # never fire within the wait window). wait_for_drives stays as
        # a belt-and-suspenders verification. The Drives tab is the
        # single knob; no separate UI for either.
        if hasattr(self, "_drives_cfg") and hasattr(self, "_startup_cfg"):
            letters = []
            seen = set()
            drive_mappings = []
            for m in self._drives_cfg.get("drive_mappings", []) or []:
                raw = (m.get("drive_letter") or "").strip().upper()
                raw = raw.rstrip("\\").rstrip(":")
                if raw and raw[0].isalpha():
                    norm = f"{raw[0]}:"
                    if norm not in seen:
                        seen.add(norm)
                        letters.append(norm)
                    target = (m.get("target_path") or "").strip().replace("/", "\\")
                    if target:
                        drive_mappings.append({"letter": norm, "target": target})
            self._startup_cfg["wait_for_drives"] = letters
            self._startup_cfg["drive_mappings"] = drive_mappings

        # Save startup apps sidecar (if the tab was built — guard so the
        # save doesn't fail when the module wasn't importable).
        if hasattr(self, "_sam") and hasattr(self, "_startup_cfg"):
            try:
                self._startup_cfg["enabled"] = bool(self._startup_enabled_var.get())
                self._sam.save_config(self._startup_cfg)
                # Switched on: start it. Already running: it restarts
                # itself on the new config (and exits if switched off).
                self._sam.start_reopen_watch()
            except OSError as e:
                messagebox.showerror(
                    "Startup apps save failed",
                    f"Could not write startup_apps.json:\n{e}",
                    parent=self.dialog,
                )
                return

        # Save drive mappings to setup_config.json (only if the tab was
        # built — same guard pattern as startup apps above).
        if hasattr(self, "_drives_cfg") and hasattr(self, "_drives_config_path"):
            try:
                self._drives_save_config()
            except OSError as e:
                messagebox.showerror(
                    "Drive mappings save failed",
                    f"Could not write setup_config.json:\n{e}",
                    parent=self.dialog,
                )
                return

        # Pipeline layout (only if the tab was built and something changed)
        if getattr(self, "_layout_dirty", False):
            try:
                self._layout = self._pl.save_layout(self._layout)
            except OSError as e:
                messagebox.showerror("Pipeline save failed",
                                     f"Could not write the pipeline layout:\n{e}", parent=self.dialog)
                return
            self._layout_dirty = False
            if self._on_pipeline_saved is not None:
                try:
                    self._on_pipeline_saved()
                except Exception:
                    logger.exception("Applying the pipeline layout failed")

        self._persist_geometry()
        self.result = True
        self._flash_saved()
        logger.info("Settings saved")

    def _flash_saved(self):
        """Save no longer closes the dialog (it stays open until the
        caller's Settings toggle or Cancel/X closes it), so relabel the
        button briefly as the only feedback that the click landed."""
        btn = self._save_btn
        btn.config(text="Saved", bg=COLORS["success"])
        btn.after(900, lambda: btn.winfo_exists() and btn.config(text="Save", bg=COLORS["accent_dark"]))

    def _cancel(self):
        """Close the dialog without saving pending edits. Does not clear
        self.result — an earlier Save this session should still be
        reported to the caller even if this later close is a Cancel/X."""
        self._persist_geometry()
        self.dialog.destroy()

    def _persist_geometry(self):
        """Save the dialog's current WxH+X+Y so the next open restores
        it. Swallows errors so a missing geometry never blocks close."""
        try:
            geo = self.dialog.geometry()  # "WxH+X+Y"
            if geo:
                self.settings.set_settings_dialog_geometry(geo)
        except (tk.TclError, OSError) as e:
            logger.debug("Could not persist settings dialog geometry: %s", e)

    def show(self) -> bool:
        """
        Show the dialog and wait for it to close.

        Returns:
            True if settings were saved, False if cancelled
        """
        self.dialog.wait_window()
        return self.result
