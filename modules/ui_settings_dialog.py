"""
UI Settings Dialog - Multi-tab settings window for FastRack.
"""

import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, font

from shared_logging import get_logger
from rack_settings import RackSettings
from ui_theme import COLORS
from shared_color_button import make_button
from shared_wheel_scroll import install_wheel_scrolling
from ui_settings_general import GeneralSettingsMixin
from ui_settings_environment import EnvironmentSettingsMixin
from ui_settings_paths import PathsSettingsMixin
from ui_settings_drives import DrivesSettingsMixin
from ui_settings_startup import StartupSettingsMixin
from ui_settings_pipeline import PipelineSettingsMixin
from ui_settings_workstation import WorkstationSettingsMixin

logger = get_logger("pipeline")


class SettingsDialog(
    GeneralSettingsMixin, EnvironmentSettingsMixin, PathsSettingsMixin, DrivesSettingsMixin,
    StartupSettingsMixin, PipelineSettingsMixin, WorkstationSettingsMixin,
):
    """Settings dialog for configuring pipeline paths and preferences."""

    def __init__(self, parent, settings: RackSettings, on_pipeline_saved=None, on_open_old=None):
        """
        Initialize the settings dialog.

        Args:
            parent: Parent window
            settings: RackSettings instance
            on_pipeline_saved: called after Save wrote a changed pipeline
                layout (the hub rebuilds its sidebar)
            on_open_old: opens the Tk hub instead (the Qt hub has this until
                the Tk one is removed)
        """
        self.parent = parent
        self.settings = settings
        self._on_pipeline_saved = on_pipeline_saved
        self._on_open_old = on_open_old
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

    def _scrolling(self, parent):
        """The inside of a tab that scrolls when it doesn't fit."""
        canvas = tk.Canvas(parent, bg=COLORS["bg_primary"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        inside = tk.Frame(canvas, bg=COLORS["bg_primary"])
        inside.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        window = canvas.create_window((0, 0), window=inside, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(window, width=e.width))
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, pady=10)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, pady=10)
        return inside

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
        if sys.platform == "win32":     # it's about Windows' own start; elsewhere there is nothing to set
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

    def show_tab(self, title):
        for tab in self.notebook.tabs():
            if self.notebook.tab(tab, "text") == title:
                self.notebook.select(tab)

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
        defaults = self.settings.DEFAULT_CONFIG
        if messagebox.askyesno(
            "Reset Defaults",
            "Reset all settings to default values?\n\n"
            "This will reset:\n"
            f"- Active Drive: {defaults['drives']['work']}\n"
            f"- Active Base: {defaults['drives']['active_base']}\n"
            f"- Archive Base: {defaults['drives']['archive_base']}\n"
            "- All software version defaults",
            parent=self.dialog
        ):
            # Reset paths from DEFAULT_CONFIG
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
