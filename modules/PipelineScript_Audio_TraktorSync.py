#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PipelineScript_Traktor_SyncPlaylists.py
Description: UI wrapper for iTunes/Music Playlist Sync functionality with improved playlist selection and FLAC conversion with album art
"""

import os
import sys
import time
import argparse
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from shared_window_icon import apply_category_icon
from shared_scrollable_frame import ScrollableFrame
from shared_color_button import ColorButton
import subprocess

# Setup logging using shared utility
from shared_logging import get_logger, setup_logging as setup_shared_logging
from shared_mode_lock import make_header_title, add_header_lock
from shared_action_bar import ActionBar
from shared_playlist_doctor_dialog import run_preflight as run_doctor_preflight
from traktor_sync_config import ConfigManager
from traktor_sync_import import ImportTabMixin
from traktor_sync_playlists import PlaylistSelectionMixin
from traktor_sync_changes import LibraryChangesMixin
from traktor_sync_audio import AudioFilesMixin
from traktor_sync_library import LibraryUpdateMixin
from traktor_sync_xml import ExportXmlMixin

# Get logger reference (configured in main())
logger = get_logger("traktor_sync")


class PlaylistSyncUI(
    ImportTabMixin, PlaylistSelectionMixin, LibraryChangesMixin, AudioFilesMixin,
    LibraryUpdateMixin, ExportXmlMixin,
):
    def __init__(self, root):
        self.root = root
        self.root.title("Traktor Music Sync")
        self.root.geometry("900x850")
        self.root.minsize(900, 500)

        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(2, weight=1)

        header_frame = tk.Frame(self.root, bg="#2c3e50", height=60)
        header_frame.grid(row=0, column=0, sticky="ew", padx=0, pady=0)
        header_frame.grid_propagate(False)

        header_title_box = make_header_title(header_frame, "Traktor Music Sync")

        # Save Settings + the main buttons live under the header, outside the scrolling body.
        self.action_bar = ActionBar(self.root)
        self.action_bar.grid(row=1, column=0, sticky="ew")

        # Wrapped in a ScrollableFrame rather than gridded directly onto
        # root: this window's natural content height (config panel + the
        # analysis/sync/XML results tabs) can exceed a laptop's usable
        # screen height, which would otherwise strand the sync buttons and
        # results off-screen with no way to reach them.
        scroll = ScrollableFrame(self.root)
        scroll.grid(row=2, column=0, sticky="nsew")
        self._body_scroll = scroll

        main_frame = ttk.Frame(scroll.get_frame())
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(0, weight=1)

        self.config_manager = ConfigManager()
        self.mode_locked_var = add_header_lock(header_title_box, self.config_manager)

        notebook = ttk.Notebook(main_frame)
        notebook.grid(row=0, column=0, sticky="nsew")
        self._main_notebook = notebook
        # Wheel/trackpad over the notebook scrolls the page, never flips tabs (shared_wheel_scroll).
        notebook.bind("<<NotebookTabChanged>>", lambda e: self._update_import_destination_info())

        export_tab = ttk.Frame(notebook)
        notebook.add(export_tab, text="Export")
        export_tab.columnconfigure(0, weight=1)
        export_tab.rowconfigure(2, weight=1)
        self.create_config_panel(export_tab)
        self.create_results_panel(export_tab)

        import_tab = ttk.Frame(notebook)
        notebook.add(import_tab, text="Import")
        self.create_import_tab(import_tab)
        self.action_bar.follow(notebook, ["export", "import"])


        self.status_var = tk.StringVar()
        self.status_var.set("Ready")
        self.status_bar = tk.Label(self.root, textvariable=self.status_var, bd=1,
                                 relief=tk.SUNKEN, anchor=tk.W)
        self.status_bar.grid(row=3, column=0, sticky="ew")

        self.syncing = False
        self.importing = False
        self.headless = False
        self._doctor_extras = {}
        self._traktor_refs_cache = None
        self._keep_expected = {}
        self._import_detected_dj_library_dir = None
        self._import_detected_xml_path = None
        self.initialize_default_paths()
        self.all_playlists = []  # Will be populated when analyzing XML
        self.playlist_data = {}  # Store playlist metadata
        self.itunes_root = None  # Store the XML root for reuse

        # Reload playlists when the iTunes XML changes on disk (e.g. iTunes rewrote it).
        self.root.bind("<FocusIn>", self._on_window_focus, add="+")

    def initialize_default_paths(self):
        """Initialize paths from saved settings or use defaults."""
        settings = self.config_manager.settings

        # Try to load iTunes XML from saved settings first
        if settings.itunes_xml_path and os.path.exists(settings.itunes_xml_path):
            self.itunes_xml_var.set(settings.itunes_xml_path)
        else:
            # Fall back to default paths - "~" resolves to the right home
            # directory on both Windows and macOS, so the same candidate
            # list works cross-platform without an OS branch. Includes both
            # the legacy iTunes export and modern macOS Music.app's XML
            # (only written if "Share Library XML with other apps" is on).
            possible_itunes_paths = [
                "~/Music/iTunes/iTunes Music Library.xml",
                "~/Music/iTunes/iTunes Library.xml",
                "~/Music/Music/Music Library.xml",
                "~/My Music/iTunes/iTunes Music Library.xml",
                "M:\\iTunes Music Library.xml",
            ]

            for path in possible_itunes_paths:
                expanded_path = os.path.expanduser(path)
                if os.path.exists(expanded_path):
                    self.itunes_xml_var.set(expanded_path)
                    break

        # Load DJ Library and Export XML paths - default to "~/Music/DJ
        # Library" on any OS, matching the External-mode Mac path already
        # hardcoded below (mac_dj_library_path) for the shared-folder setup.
        # Local and External each keep their own pair of paths (e.g. a local
        # Traktor library folder vs. a USB staging folder), cached here and
        # swapped in/out as the Destination radio button is switched - see
        # on_target_os_changed().
        default_dj_path = os.path.join(os.path.expanduser("~"), "Music")
        default_dj_library = os.path.join(default_dj_path, 'DJ Library')
        default_export_xml = os.path.join(default_dj_path, 'DJ Library.xml')

        self._dest_by_mode = {
            "Local": {
                "dj_library": settings.dj_library_path_local or default_dj_library,
                "export_xml": settings.export_xml_path_local or default_export_xml,
            },
            "External": {
                "dj_library": settings.dj_library_path_external or default_dj_library,
                "export_xml": settings.export_xml_path_external or default_export_xml,
            },
        }
        self._active_dest_mode = settings.target_os if settings.target_os in self._dest_by_mode else "Local"
        self.dj_library_var.set(self._dest_by_mode[self._active_dest_mode]["dj_library"])
        self.export_xml_var.set(self._dest_by_mode[self._active_dest_mode]["export_xml"])

        # Load other settings
        self.target_os_var.set(settings.target_os)
        self.mac_dj_library_var.set(settings.mac_dj_library_path)
        self.debug_var.set(settings.debug_mode)
        self.skip_existing_var.set(settings.skip_existing)
        self.overwrite_all_var.set(settings.overwrite_all)
        self.delete_removed_var.set(settings.delete_removed)
        self.selection_mode.set(settings.selection_mode)

        # Update Mac paths visibility based on loaded target_os
        self.on_target_os_changed()

        # Load Import tab settings and refresh its auto-detected info.
        self.import_source_dir_var.set(settings.import_source_dir)
        self.import_skip_existing_var.set(settings.import_skip_existing)
        self.import_overwrite_all_var.set(settings.import_overwrite_all)
        self._run_import_autodetect()
        self._update_import_destination_info()

    def create_config_panel(self, parent):
        # === OPTIONS (first, before configuration) ===
        options_frame = ttk.LabelFrame(parent, text="Options")
        options_frame.grid(row=0, column=0, sticky="ew", padx=5, pady=5)

        # Destination Selection
        dest_row = ttk.Frame(options_frame)
        dest_row.grid(row=0, column=0, columnspan=3, sticky="w", padx=10, pady=5)

        ttk.Label(dest_row, text="Destination:").pack(side=tk.LEFT, padx=(0, 10))
        self.target_os_var = tk.StringVar(value="Local")
        ttk.Radiobutton(dest_row, text="Local", variable=self.target_os_var,
                        value="Local", command=self.on_target_os_changed).pack(side=tk.LEFT, padx=(0, 20))
        ttk.Radiobutton(dest_row, text="External", variable=self.target_os_var,
                        value="External", command=self.on_target_os_changed).pack(side=tk.LEFT)

        self.os_info_label = ttk.Label(dest_row, text="", foreground="blue", font=("Arial", 9))
        self.os_info_label.pack(side=tk.LEFT, padx=(15, 0))

        self.debug_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(options_frame, text="Show detailed info for missing tracks", variable=self.debug_var).grid(row=1, column=0, sticky="w", padx=10, pady=5)

        # File handling mode - using mutually exclusive checkboxes
        file_mode_label = ttk.Label(options_frame, text="For files that already exist:", font=('', 9, 'bold'))
        file_mode_label.grid(row=2, column=0, columnspan=3, sticky="w", padx=10, pady=(10, 2))

        # Frame to hold checkboxes side by side
        file_mode_frame = ttk.Frame(options_frame)
        file_mode_frame.grid(row=3, column=0, columnspan=3, sticky="w", padx=30, pady=2)

        self.skip_existing_var = tk.BooleanVar(value=True)
        self.overwrite_all_var = tk.BooleanVar(value=False)

        def on_skip_toggle():
            if self.skip_existing_var.get():
                self.overwrite_all_var.set(False)
            elif not self.overwrite_all_var.get():
                self.skip_existing_var.set(True)

        def on_overwrite_toggle():
            if self.overwrite_all_var.get():
                self.skip_existing_var.set(False)
            elif not self.skip_existing_var.get():
                self.overwrite_all_var.set(True)

        skip_checkbox = ttk.Checkbutton(
            file_mode_frame,
            text="\u23ed  Skip copying",
            variable=self.skip_existing_var,
            command=on_skip_toggle
        )
        skip_checkbox.grid(row=0, column=0, sticky="w", padx=(0, 20))

        overwrite_checkbox = ttk.Checkbutton(
            file_mode_frame,
            text="\u267b  Overwrite files",
            variable=self.overwrite_all_var,
            command=on_overwrite_toggle
        )
        overwrite_checkbox.grid(row=0, column=1, sticky="w")

        # Convert to FLAC is now always enabled (no checkbox)
        self.convert_flac_var = tk.BooleanVar(value=True)

        # Embed album art is now always enabled (no checkbox)
        self.preserve_album_art_var = tk.BooleanVar(value=True)

        self.delete_removed_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(options_frame, text="Delete removed tracks (tracks no longer in any playlists)", variable=self.delete_removed_var).grid(row=4, column=0, columnspan=3, sticky="w", padx=10, pady=5)

        # === CONFIGURATION (file paths) ===
        config_frame = ttk.LabelFrame(parent, text="Configuration")
        config_frame.grid(row=1, column=0, sticky="ew", padx=5, pady=5)
        config_frame.columnconfigure(1, weight=1)

        current_row = 0

        # --- Source ---
        source_label = ttk.Label(config_frame, text="Source", font=("Arial", 9, "bold"))
        source_label.grid(row=current_row, column=0, columnspan=3, sticky="w", padx=10, pady=(10, 0))

        current_row += 1

        # iTunes XML path (source)
        ttk.Label(config_frame, text="iTunes XML:").grid(row=current_row, column=0, sticky="w", padx=10, pady=10)
        self.itunes_xml_var = tk.StringVar()
        self._itunes_autoload_after_id = None
        self._loaded_xml_path = None
        self._loaded_xml_mtime = None
        self.itunes_xml_var.trace_add('write', lambda *args: self._schedule_autoload_playlists())
        ttk.Entry(config_frame, textvariable=self.itunes_xml_var, width=50).grid(row=current_row, column=1, sticky="ew", padx=5, pady=10)
        ttk.Button(config_frame, text="Browse", command=self.browse_itunes_xml).grid(row=current_row, column=2, padx=5, pady=10)

        current_row += 1

        ttk.Separator(config_frame, orient="horizontal").grid(row=current_row, column=0, columnspan=3, sticky="ew", padx=10, pady=5)

        current_row += 1

        # --- Destination ---
        dest_label = ttk.Label(config_frame, text="Destination", font=("Arial", 9, "bold"))
        dest_label.grid(row=current_row, column=0, columnspan=3, sticky="w", padx=10, pady=(5, 0))

        current_row += 1

        # DJ Library path (destination)
        ttk.Label(config_frame, text="DJ Library Folder:").grid(row=current_row, column=0, sticky="w", padx=10, pady=10)
        self.dj_library_var = tk.StringVar()
        ttk.Entry(config_frame, textvariable=self.dj_library_var, width=50).grid(row=current_row, column=1, sticky="ew", padx=5, pady=10)
        ttk.Button(config_frame, text="Browse", command=self.browse_dj_library).grid(row=current_row, column=2, padx=5, pady=10)

        current_row += 1

        # Export XML path (destination)
        ttk.Label(config_frame, text="Export XML:").grid(row=current_row, column=0, sticky="w", padx=10, pady=10)
        self.export_xml_var = tk.StringVar()
        ttk.Entry(config_frame, textvariable=self.export_xml_var, width=50).grid(row=current_row, column=1, sticky="ew", padx=5, pady=10)
        ttk.Button(config_frame, text="Browse", command=self.browse_export_xml).grid(row=current_row, column=2, padx=5, pady=10)

        current_row += 1

        # External-specific paths frame (initially hidden)
        self.mac_paths_frame = ttk.LabelFrame(config_frame, text="External Destination Paths (for XML references)")
        self.mac_paths_frame.grid(row=current_row, column=0, columnspan=3, sticky="ew", padx=10, pady=10)
        self.mac_paths_frame.columnconfigure(1, weight=1)
        self.mac_paths_frame.grid_remove()  # Hidden by default

        # External DJ Library path
        ttk.Label(self.mac_paths_frame, text="External DJ Library:").grid(row=0, column=0, sticky="w", padx=10, pady=10)
        self.mac_dj_library_var = tk.StringVar(value="/Users/flori/Music/DJ Library")
        ttk.Entry(self.mac_paths_frame, textvariable=self.mac_dj_library_var, width=50).grid(row=0, column=1, sticky="ew", padx=5, pady=10)

        ttk.Label(self.mac_paths_frame, text="Example: /Users/flori/Music/DJ Library",
                 foreground="gray", font=("Arial", 8)).grid(row=1, column=1, sticky="w", padx=5, pady=0)

        current_row += 1

        # IMPROVED Playlist selection section
        playlist_frame = ttk.LabelFrame(config_frame, text="Playlist Selection")
        playlist_frame.grid(row=current_row, column=0, columnspan=3, sticky="nsew", padx=10, pady=10)
        playlist_frame.columnconfigure(0, weight=1)
        playlist_frame.rowconfigure(2, weight=1)
        
        # Selection mode
        mode_frame = ttk.Frame(playlist_frame)
        mode_frame.grid(row=0, column=0, sticky="ew", padx=5, pady=5)
        
        ttk.Label(mode_frame, text="Selection Mode:").grid(row=0, column=0, sticky="w", padx=5)
        self.selection_mode = tk.StringVar(value="include")
        ttk.Radiobutton(mode_frame, text="Include Selected", variable=self.selection_mode, 
                       value="include", command=self.update_selection_mode).grid(row=0, column=1, padx=10)
        ttk.Radiobutton(mode_frame, text="Exclude Selected", variable=self.selection_mode, 
                       value="exclude", command=self.update_selection_mode).grid(row=0, column=2, padx=10)
        
        # Filter and stats
        filter_frame = ttk.Frame(playlist_frame)
        filter_frame.grid(row=1, column=0, sticky="ew", padx=5, pady=5)
        filter_frame.columnconfigure(1, weight=1)
        
        ttk.Label(filter_frame, text="Filter:").grid(row=0, column=0, sticky="w", padx=5)
        self.filter_var = tk.StringVar()
        self.filter_var.trace_add('write', self.filter_playlists)
        ttk.Entry(filter_frame, textvariable=self.filter_var).grid(row=0, column=1, sticky="ew", padx=5)
        
        # Selection summary label
        self.selection_summary = tk.StringVar()
        self.selection_summary.set("No playlists loaded")
        ttk.Label(filter_frame, textvariable=self.selection_summary, font=("Arial", 9), 
                 foreground="blue").grid(row=0, column=2, padx=10, sticky="e")
        
        # Single listbox with checkboxes (simulated with selection)
        list_frame = ttk.Frame(playlist_frame)
        list_frame.grid(row=2, column=0, sticky="nsew", padx=5, pady=5)
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)
        
        # Create Treeview for better playlist display
        self.playlist_tree = ttk.Treeview(list_frame, columns=("tracks", "new_tracks", "type"), show="tree headings", height=10)
        self.playlist_tree.grid(row=0, column=0, sticky="nsew")

        # Configure columns
        self.playlist_tree.heading("#0", text="Playlist Name")
        self.playlist_tree.heading("tracks", text="Tracks")
        self.playlist_tree.heading("new_tracks", text="New")
        self.playlist_tree.heading("type", text="Type")

        self.playlist_tree.column("#0", width=300)
        self.playlist_tree.column("tracks", width=80, anchor="center")
        self.playlist_tree.column("new_tracks", width=80, anchor="center")
        self.playlist_tree.column("type", width=100, anchor="center")
        
        # Scrollbar for treeview
        tree_scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.playlist_tree.yview)
        tree_scroll.grid(row=0, column=1, sticky="ns")
        self.playlist_tree.config(yscrollcommand=tree_scroll.set)
        
        # Presets frame
        preset_frame = ttk.Frame(playlist_frame)
        preset_frame.grid(row=3, column=0, sticky="ew", padx=5, pady=5)
        preset_frame.columnconfigure(1, weight=1)

        ttk.Label(preset_frame, text="Preset:").grid(row=0, column=0, sticky="w", padx=5)
        self.preset_var = tk.StringVar(value=self.config_manager.settings.active_preset)
        self.preset_combo = ttk.Combobox(preset_frame, textvariable=self.preset_var, state="readonly")
        self.preset_combo.grid(row=0, column=1, sticky="ew", padx=5)
        self.preset_combo.bind("<<ComboboxSelected>>", lambda e: self._load_preset())
        ttk.Button(preset_frame, text="Save As", command=self._save_preset_as).grid(row=0, column=2, padx=2)
        ttk.Button(preset_frame, text="Save", command=self._overwrite_preset).grid(row=0, column=3, padx=2)
        ttk.Button(preset_frame, text="Delete", command=self._delete_preset).grid(row=0, column=4, padx=2)
        self._refresh_preset_combo()

        # Buttons frame
        btn_frame = ttk.Frame(playlist_frame)
        btn_frame.grid(row=4, column=0, sticky="ew", pady=5)
        btn_frame.columnconfigure(4, weight=1)

        ttk.Button(btn_frame, text="Select All", command=self.select_all_playlists).grid(row=0, column=0, padx=5)
        ttk.Button(btn_frame, text="Clear All", command=self.clear_all_playlists).grid(row=0, column=1, padx=5)
        ttk.Button(btn_frame, text="Auto Select", command=self.auto_select_playlists).grid(row=0, column=2, padx=5)
        ttk.Button(btn_frame, text="Calculate New Tracks", command=self.calculate_new_tracks_for_selected).grid(row=0, column=3, padx=5)
        ttk.Button(btn_frame, text="Preview Selection", command=self.preview_selection).grid(row=0, column=4, padx=5)
        ttk.Button(btn_frame, text="Check Playlists", command=self.check_playlists).grid(row=0, column=5, padx=5)

        # Main action buttons - in the action bar under the header
        self.save_settings_btn = self.action_bar.add_save_button(self._save_settings)
        action_btns = self.action_bar.group("export")

        self.export_xml_btn = ColorButton(action_btns, text="Export XML", command=self.export_xml_only, width=15, bg="yellow", fg="black", font=('', 9, 'bold'))
        self.export_xml_btn.pack(side=tk.LEFT, padx=(0, 5))

        self.sync_btn = ColorButton(action_btns, text="Start Sync", command=self.start_sync, width=15, bg="green", fg="white", font=('', 9, 'bold'))
        self.sync_btn.pack(side=tk.LEFT, padx=(0, 5))

        self.cancel_btn = ColorButton(action_btns, text="Cancel", command=self._cancel_sync, width=15, bg="red", fg="white", font=('', 9, 'bold'), state=tk.DISABLED)
        self.cancel_btn.pack(side=tk.LEFT)

        # Initialize Mac paths visibility
        self.on_target_os_changed()

    def on_target_os_changed(self, event=None):
        """Handle target OS selection change"""
        target_os = self.target_os_var.get()

        # Local and External keep independent DJ Library/Export XML paths.
        # Stash whatever's currently in the entry fields under the mode
        # we're leaving, then swap in the new mode's own values.
        if hasattr(self, "_dest_by_mode"):
            old_mode = getattr(self, "_active_dest_mode", None)
            if old_mode and old_mode != target_os:
                self._dest_by_mode[old_mode] = {
                    "dj_library": self.dj_library_var.get(),
                    "export_xml": self.export_xml_var.get(),
                }
            dest = self._dest_by_mode.get(target_os, {})
            if "dj_library" in dest:
                self.dj_library_var.set(dest["dj_library"])
            if "export_xml" in dest:
                self.export_xml_var.set(dest["export_xml"])
            self._active_dest_mode = target_os

        if target_os == "External":
            self.mac_paths_frame.grid()
            self.os_info_label.config(text="Export to USB/local, then copy to external device")
        else:
            self.mac_paths_frame.grid_remove()
            self.os_info_label.config(text="")

    def _save_settings(self):
        """Save current UI settings to config file (button handler - shows a confirmation)."""
        self._save_settings_silent()
        self.status_var.set("Settings saved")
        messagebox.showinfo("Settings Saved", "Configuration saved successfully!")

    def _save_settings_silent(self):
        """Save current UI settings to config file with no confirmation popup -
        used after a successful Export/Sync/Import so direct-run from the
        FastRack hub always replays the most recently used settings."""
        # Collect selected playlists
        selected = [
            self.playlist_tree.item(item, "text")
            for item in self.playlist_tree.selection()
        ]

        # Make sure the mode currently shown in the entry fields is folded
        # back into the per-mode cache before persisting, in case the user
        # edited it without switching the Destination radio away and back.
        if hasattr(self, "_dest_by_mode"):
            self._dest_by_mode[self.target_os_var.get()] = {
                "dj_library": self.dj_library_var.get(),
                "export_xml": self.export_xml_var.get(),
            }
        local_dest = self._dest_by_mode.get("Local", {}) if hasattr(self, "_dest_by_mode") else {}
        external_dest = self._dest_by_mode.get("External", {}) if hasattr(self, "_dest_by_mode") else {}

        self.config_manager.update_settings(
            itunes_xml_path=self.itunes_xml_var.get(),
            dj_library_path_local=local_dest.get("dj_library", self.dj_library_var.get()),
            export_xml_path_local=local_dest.get("export_xml", self.export_xml_var.get()),
            dj_library_path_external=external_dest.get("dj_library", ""),
            export_xml_path_external=external_dest.get("export_xml", ""),
            target_os=self.target_os_var.get(),
            mac_dj_library_path=self.mac_dj_library_var.get(),
            debug_mode=self.debug_var.get(),
            skip_existing=self.skip_existing_var.get(),
            overwrite_all=self.overwrite_all_var.get(),
            delete_removed=self.delete_removed_var.get(),
            selected_playlists=selected,
            selection_mode=self.selection_mode.get(),
            playlist_presets=self.config_manager.settings.playlist_presets,
            active_preset=self.preset_var.get(),
            import_source_dir=self.import_source_dir_var.get(),
            import_skip_existing=self.import_skip_existing_var.get(),
            import_overwrite_all=self.import_overwrite_all_var.get(),
        )

    def check_ffmpeg_for_flac_conversion(self, *args):
        """Check if FFmpeg is available when FLAC conversion is enabled"""
        if self.convert_flac_var.get():  # If the checkbox was checked
            has_ffmpeg = self.check_ffmpeg()
            if not has_ffmpeg:
                messagebox.showwarning(
                    "FFmpeg Not Found", 
                    "FFmpeg is not installed or not in your PATH. FLAC conversion will not work.\n\n"
                    "To enable FLAC conversion, please install FFmpeg:\n"
                    "- Windows: https://ffmpeg.org/download.html\n"
                    "- macOS: brew install ffmpeg\n"
                    "- Linux: apt-get install ffmpeg or equivalent\n\n"
                    "The FLAC conversion option has been disabled."
                )
                # Disable the checkbox without triggering this function again
                self.root.after(100, lambda: self.convert_flac_var.set(False))

    def create_results_panel(self, parent):
        results_frame = ttk.LabelFrame(parent, text="Sync Progress and Results")
        results_frame.grid(row=2, column=0, sticky="nsew", padx=5, pady=5)
        results_frame.columnconfigure(0, weight=1)
        results_frame.rowconfigure(0, weight=1)
        
        self.results_notebook = ttk.Notebook(results_frame)
        self.results_notebook.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        # Wheel/trackpad over the notebook scrolls the page, never flips tabs (shared_wheel_scroll).

        self.analysis_frame = ttk.Frame(self.results_notebook)
        self.results_notebook.add(self.analysis_frame, text="Library Analysis")
        self.analysis_frame.columnconfigure(0, weight=1)
        self.analysis_frame.rowconfigure(0, weight=1)
        
        self.analysis_text = tk.Text(self.analysis_frame, wrap=tk.WORD)
        self.analysis_text.grid(row=0, column=0, sticky="nsew")
        
        analysis_scrollbar = ttk.Scrollbar(self.analysis_frame, command=self.analysis_text.yview)
        analysis_scrollbar.grid(row=0, column=1, sticky="ns")
        self.analysis_text.config(yscrollcommand=analysis_scrollbar.set)
        
        self.sync_frame = ttk.Frame(self.results_notebook)
        self.results_notebook.add(self.sync_frame, text="Sync Progress")
        self.sync_frame.columnconfigure(0, weight=1)
        self.sync_frame.rowconfigure(0, weight=1)
        
        self.sync_text = tk.Text(self.sync_frame, wrap=tk.WORD)
        self.sync_text.grid(row=0, column=0, sticky="nsew")
        
        sync_scrollbar = ttk.Scrollbar(self.sync_frame, command=self.sync_text.yview)
        sync_scrollbar.grid(row=0, column=1, sticky="ns")
        self.sync_text.config(yscrollcommand=sync_scrollbar.set)
        
        self.xml_frame = ttk.Frame(self.results_notebook)
        self.results_notebook.add(self.xml_frame, text="XML Export")
        self.xml_frame.columnconfigure(0, weight=1)
        self.xml_frame.rowconfigure(0, weight=1)

        self.xml_text = tk.Text(self.xml_frame, wrap=tk.WORD)
        self.xml_text.grid(row=0, column=0, sticky="nsew")

        xml_scrollbar = ttk.Scrollbar(self.xml_frame, command=self.xml_text.yview)
        xml_scrollbar.grid(row=0, column=1, sticky="ns")
        self.xml_text.config(yscrollcommand=xml_scrollbar.set)

    def browse_itunes_xml(self):
        filename = filedialog.askopenfilename(
            title="Select iTunes XML Library",
            filetypes=[("XML Files", "*.xml"), ("All Files", "*.*")]
        )
        if filename:
            self.itunes_xml_var.set(filename)

    def _schedule_autoload_playlists(self, delay=400):
        """Debounced auto-load of playlists when iTunes XML path changes."""
        if self._itunes_autoload_after_id is not None:
            try:
                self.root.after_cancel(self._itunes_autoload_after_id)
            except Exception:
                pass
        self._itunes_autoload_after_id = self.root.after(delay, self._auto_load_playlists)

    def _auto_load_playlists(self):
        self._itunes_autoload_after_id = None
        xml_path = self.itunes_xml_var.get()
        if not xml_path or not os.path.exists(xml_path):
            return
        if xml_path == self._loaded_xml_path:
            return
        self.load_playlists(silent=True)

    def _on_window_focus(self, event):
        # FocusIn fires for child widgets too — only react to the root window.
        if event.widget is not self.root:
            return
        self._check_xml_mtime()

    def _check_xml_mtime(self):
        """Reload playlists if the loaded iTunes XML changed on disk (e.g. iTunes rewrote it)."""
        xml_path = self._loaded_xml_path
        if not xml_path or not os.path.exists(xml_path):
            return
        try:
            current_mtime = os.path.getmtime(xml_path)
        except OSError:
            return
        if self._loaded_xml_mtime is not None and current_mtime != self._loaded_xml_mtime:
            self._loaded_xml_path = None  # force the dedup check to pass
            self._schedule_autoload_playlists(delay=0)
    
    def browse_dj_library(self):
        directory = filedialog.askdirectory(title="Select DJ Library Folder")
        if directory:
            self.dj_library_var.set(directory)
            # Set export XML in the parent directory of the DJ Library folder
            parent_dir = os.path.dirname(directory)
            self.export_xml_var.set(os.path.join(parent_dir, 'DJ Library.xml'))
    
    def browse_export_xml(self):
        filename = filedialog.asksaveasfilename(
            title="Select Export XML Location",
            defaultextension=".xml",
            filetypes=[("XML Files", "*.xml"), ("All Files", "*.*")]
        )
        if filename:
            self.export_xml_var.set(filename)

    def get_subprocess_args(self):
        """Get platform-specific arguments for subprocess to hide console windows"""
        process_args = {
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE
        }
        
        # On Windows, add creationflags to hide the console window
        if sys.platform == "win32":
            process_args["creationflags"] = 0x08000000  # CREATE_NO_WINDOW flag
            
        return process_args

    def check_ffmpeg_ui(self):
        self.status_var.set("Checking for FFmpeg...")
        
        self.analysis_text.delete(1.0, tk.END)
        self.analysis_text.insert(tk.END, "Checking for FFmpeg...\n\n")
        self.root.update_idletasks()
        
        try:
            process_args = self.get_subprocess_args()
            result = subprocess.run(["ffmpeg", "-version"], **process_args)
            version_output = result.stdout.decode()
            version_info = version_output.split('\n')[0] if version_output else "Unknown version"
            
            self.analysis_text.insert(tk.END, f"✓ FFmpeg is installed and available\n\n")
            self.analysis_text.insert(tk.END, f"Version information:\n{version_info}\n\n")
            self.analysis_text.insert(tk.END, "You can enable FLAC conversion with album art embedding in the options.")
            
            self.status_var.set("FFmpeg check complete - Available")
        except FileNotFoundError:
            self.analysis_text.insert(tk.END, "✗ FFmpeg is NOT installed or not in your PATH.\n\n")
            self.analysis_text.insert(tk.END, "Audio conversion to FLAC will be disabled.\n\n")
            self.analysis_text.insert(tk.END, "To enable FLAC conversion, please install FFmpeg:\n")
            self.analysis_text.insert(tk.END, "- Windows: https://ffmpeg.org/download.html\n")
            self.analysis_text.insert(tk.END, "- macOS: brew install ffmpeg\n")
            self.analysis_text.insert(tk.END, "- Linux: apt-get install ffmpeg or equivalent\n")
            
            self.convert_flac_var.set(False)
            self.status_var.set("FFmpeg check complete - Not available")
        except Exception as e:
            self.analysis_text.insert(tk.END, f"Error checking for FFmpeg: {e}\n")
            self.status_var.set("Error checking for FFmpeg")

    def check_flac_ui(self):
        self.status_var.set("Checking for FLAC...")

        self.analysis_text.delete(1.0, tk.END)
        self.analysis_text.insert(tk.END, "Checking for FLAC encoder/decoder...\n\n")
        self.root.update_idletasks()

        try:
            process_args = self.get_subprocess_args()
            result = subprocess.run(["flac", "--version"], **process_args)
            version_output = result.stdout.decode()
            version_info = version_output.strip() if version_output else "Unknown version"

            self.analysis_text.insert(tk.END, f"✓ FLAC is installed and available\n\n")
            self.analysis_text.insert(tk.END, f"Version information:\n{version_info}\n\n")
            self.analysis_text.insert(tk.END, "FLAC encoder/decoder is available for audio processing.")

            self.status_var.set("FLAC check complete - Available")
        except FileNotFoundError:
            self.analysis_text.insert(tk.END, "✗ FLAC is NOT installed or not in your PATH.\n\n")
            self.analysis_text.insert(tk.END, "Note: This application uses FFmpeg for FLAC conversion, so a standalone FLAC encoder is optional.\n\n")
            self.analysis_text.insert(tk.END, "To install FLAC encoder/decoder:\n")
            self.analysis_text.insert(tk.END, "- Windows: Download from https://xiph.org/flac/download.html\n")
            self.analysis_text.insert(tk.END, "- macOS: brew install flac\n")
            self.analysis_text.insert(tk.END, "- Linux: apt-get install flac or equivalent\n")

            self.status_var.set("FLAC check complete - Not available")
        except Exception as e:
            self.analysis_text.insert(tk.END, f"Error checking for FLAC: {e}\n")
            self.status_var.set("Error checking for FLAC")

    def export_xml_only(self):
        """Export XML without copying files"""
        # Set export_xml_only mode to True
        self.export_xml_only_var = tk.BooleanVar(value=True)
        # Call the regular sync process
        self.start_sync()

    def start_sync(self):
        if self.importing:
            messagebox.showerror("Error", "An import is currently running - wait for it to finish first.")
            return

        # Initialize export_xml_only_var if it doesn't exist (for normal sync)
        if not hasattr(self, 'export_xml_only_var'):
            self.export_xml_only_var = tk.BooleanVar(value=False)

        itunes_xml = self.itunes_xml_var.get()
        dj_library = self.dj_library_var.get()
        export_xml = self.export_xml_var.get()

        if not itunes_xml or not os.path.exists(itunes_xml):
            messagebox.showerror("Error", "iTunes XML file not found!")
            return

        if not dj_library:
            messagebox.showerror("Error", "Please specify a DJ Library folder!")
            return

        if not export_xml:
            messagebox.showerror("Error", "Please specify an export XML path!")
            return

        # Check playlist selection
        selected_playlists = self.get_selected_playlists()
        if not selected_playlists:
            messagebox.showerror("Error", "No playlists selected for sync!")
            return

        # Dead playlist entries are invisible in the iTunes XML; let the doctor resolve them for this run.
        doctor_extras = run_doctor_preflight(
            self.root, self.itunes_root, itunes_xml, selected_playlists, self.config_manager.settings,
            interactive=not self.headless)
        if doctor_extras is None:
            return
        self._doctor_extras = doctor_extras

        # Make sure the export_xml path is a file, not a directory
        if os.path.isdir(export_xml):
            export_xml = os.path.join(export_xml, "DJ Library.xml")
            self.export_xml_var.set(export_xml)
            messagebox.showinfo("XML Path Updated",
                               f"Export path was a directory. Updated to: {export_xml}")

        # Check if we have write permissions for the XML file's directory
        export_dir = os.path.dirname(export_xml)
        if export_dir and not os.access(export_dir, os.W_OK):
            alt_path = os.path.join(os.path.expanduser("~"), "Documents", "DJ Library.xml")
            response = messagebox.askquestion("Permission Issue",
                                            f"No write permission for {export_dir}. Would you like to save to {alt_path} instead?")
            if response == 'yes':
                self.export_xml_var.set(alt_path)
                export_xml = alt_path
            else:
                messagebox.showinfo("Sync Cancelled", "Please select a writable location for the XML export.")
                return

        if not os.path.exists(dj_library):
            try:
                os.makedirs(dj_library)
                self.analysis_text.insert(tk.END, f"Created DJ Library folder: {dj_library}\n")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to create DJ Library folder: {e}")
                return

        self.sync_btn.config(state=tk.DISABLED)
        self.export_xml_btn.config(state=tk.DISABLED)
        self.cancel_btn.config(state=tk.NORMAL)
        self.syncing = True

        self.analysis_text.delete(1.0, tk.END)
        self.sync_text.delete(1.0, tk.END)
        self.xml_text.delete(1.0, tk.END)

        thread = threading.Thread(target=self.sync_process, daemon=True)
        thread.start()

    def sync_process(self):
        try:
            itunes_xml = self.itunes_xml_var.get()
            dj_library = self.dj_library_var.get()
            export_xml = self.export_xml_var.get()

            debug_missing = self.debug_var.get()
            skip_existing = self.skip_existing_var.get()  # True = skip existing files, False = overwrite all
            convert_to_flac = self.convert_flac_var.get()
            preserve_album_art = self.preserve_album_art_var.get()
            export_xml_only = self.export_xml_only_var.get()
            
            # Check for FFmpeg at the beginning if FLAC conversion is enabled
            if convert_to_flac:
                self.append_to_text_widget(self.analysis_text, "Checking for FFmpeg...\n")
                has_ffmpeg = self.check_ffmpeg()
                if not has_ffmpeg:
                    # Show a warning dialog
                    self.root.after(0, lambda: messagebox.showwarning(
                        "FFmpeg Not Found", 
                        "FLAC conversion is enabled but FFmpeg is not installed.\n"
                        "FLAC conversion will be disabled for this sync."
                    ))
                    
                    self.append_to_text_widget(self.analysis_text, "FLAC conversion disabled due to missing FFmpeg.\n")
                    convert_to_flac = False
                    self.root.after(0, lambda: self.convert_flac_var.set(False))
            
            start_time = time.time()
            self._traktor_refs_cache = None
            self._keep_expected = {}

            self.status_var.set("Step 1: Analyzing iTunes Library...")
            self.append_to_text_widget(self.analysis_text, "===== STEP 1: ANALYZING ITUNES LIBRARY =====\n")
            self.results_notebook.select(0)
            
            # Modified to return more detailed information including ALL playlist memberships
            selected_playlist_data, tracks_to_copy, tracks_metadata, source_path_to_playlists = self.analyze_library(
                itunes_xml, debug_missing)

            step1_time = time.time() - start_time
            self.append_to_text_widget(self.analysis_text, f"Step 1 completed in {step1_time:.2f} seconds\n\n")

            if tracks_to_copy:
                if export_xml_only:
                    # Skip file copying, but create path mapping to destination paths
                    self.append_to_text_widget(self.sync_text, "===== STEP 2: CREATING PATH MAPPING (Export XML Only Mode) =====\n")
                    self.append_to_text_widget(self.sync_text, "File copying skipped - creating path mappings to destination library\n\n")
                    self.results_notebook.select(1)

                    # Create path mapping (original path -> destination DJ library path)
                    file_mapping = self.create_path_mapping(tracks_to_copy, dj_library, convert_to_flac)
                    synced_tracks = True  # Set to True to proceed with XML creation

                    self.append_to_text_widget(self.sync_text,
                        f"Created path mappings for {len(file_mapping)} tracks pointing to destination library\n\n")
                else:
                    self.status_var.set("Step 2: Updating DJ Library...")
                    self.append_to_text_widget(self.sync_text, "===== STEP 2: UPDATING DJ LIBRARY =====\n")
                    self.results_notebook.select(1)

                    step2_start = time.time()
                    synced_tracks, file_mapping = self.update_dj_library(
                        tracks_to_copy, dj_library, skip_existing, convert_to_flac, preserve_album_art, source_path_to_playlists)

                    step2_time = time.time() - step2_start
                    self.append_to_text_widget(self.sync_text, f"Step 2 completed in {step2_time:.2f} seconds\n\n")
                    self._report_keep_names(file_mapping)

                if synced_tracks:
                    self.status_var.set("Step 3: Creating updated XML...")
                    self.append_to_text_widget(self.xml_text, "===== STEP 3: CREATING UPDATED XML =====\n")
                    self.results_notebook.select(2)

                    step3_start = time.time()
                    self.create_new_xml(
                        itunes_xml, export_xml, selected_playlist_data, tracks_metadata, file_mapping, dj_library, export_xml_only)

                    step3_time = time.time() - step3_start
                    self.append_to_text_widget(self.xml_text, f"Step 3 completed in {step3_time:.2f} seconds\n\n")

            # Delete removed tracks if option is enabled
            if self.delete_removed_var.get() and not export_xml_only:
                delete_start = time.time()
                self.append_to_text_widget(self.sync_text, "\nStep 4: Deleting removed tracks...\n")
                self.status_var.set("Deleting removed tracks...")

                deleted_count = self.delete_removed_tracks(dj_library, export_xml)

                delete_time = time.time() - delete_start
                self.append_to_text_widget(self.sync_text, f"Step 4 completed in {delete_time:.2f} seconds - Deleted {deleted_count} file(s)\n\n")

            total_time = time.time() - start_time
            self.append_to_text_widget(self.xml_text, f"\nTotal sync process completed in {total_time:.2f} seconds\n")
            self.status_var.set("Sync complete!")

            self.root.after(0, lambda: messagebox.showinfo("Sync Complete",
                f"Playlist Sync completed in {total_time:.2f} seconds."))
            self.config_manager.update_settings(last_mode="export")
            self.root.after(0, self._save_settings_silent)

        except Exception as e:
            error_msg = f"Error during sync process: {str(e)}"
            logger.error(error_msg)
            self.append_to_text_widget(self.sync_text, f"\n{error_msg}\n")
            self.status_var.set("Error during sync")
            self.root.after(0, lambda: messagebox.showerror("Sync Error", error_msg))
        
        finally:
            self.root.after(0, self.enable_buttons)
            self.syncing = False
    
    def enable_buttons(self):
        self.sync_btn.config(state=tk.NORMAL)
        self.export_xml_btn.config(state=tk.NORMAL)
        self.cancel_btn.config(state=tk.DISABLED)

    def _cancel_sync(self):
        """Cancel the current sync operation."""
        self.syncing = False
        self.status_var.set("Cancelling...")
    
    def append_to_text_widget(self, text_widget, message):
        if self.headless:
            # Direct run has no visible window: send the progress to the log/stdout instead.
            for line in message.splitlines():
                if line.strip():
                    logger.info(line)

        def update_text():
            text_widget.insert(tk.END, message)
            text_widget.see(tk.END)
            text_widget.update_idletasks()
        self.root.after(0, update_text)
    
    def check_ffmpeg(self):
        try:
            process_args = self.get_subprocess_args()
            subprocess.run(["ffmpeg", "-version"], **process_args)
            return True
        except:
            return False

    def check_flac(self):
        try:
            process_args = self.get_subprocess_args()
            subprocess.run(["flac", "--version"], **process_args)
            return True
        except:
            return False

def run_headless_sync(args=None) -> bool:
    """Run a full sync with no visible window, using saved settings from
    ConfigManager. Returns True on success, False on failure/abort."""
    outcome = {"success": True}

    def _showerror(title="", message="", *a, **kw):
        logger.error(f"{title}: {message}")
        outcome["success"] = False

    def _showwarning(title="", message="", *a, **kw):
        logger.warning(f"{title}: {message}")

    def _showinfo(title="", message="", *a, **kw):
        logger.info(f"{title}: {message}")

    def _askquestion(title="", message="", *a, **kw):
        logger.error(f"{title}: {message} (no one to confirm in direct-run mode — "
                      f"aborting; open the tool via the gear icon to resolve this).")
        return "no"

    messagebox.showerror = _showerror
    messagebox.showwarning = _showwarning
    messagebox.showinfo = _showinfo
    messagebox.askquestion = _askquestion

    root = tk.Tk()
    root.withdraw()
    app = PlaylistSyncUI(root)
    app.headless = True

    if args:
        if args.itunes_xml:
            app.itunes_xml_var.set(args.itunes_xml)
        if args.dj_library:
            app.dj_library_var.set(args.dj_library)
        if args.export_xml:
            app.export_xml_var.set(args.export_xml)

    if not app.itunes_xml_var.get() or not os.path.exists(app.itunes_xml_var.get()):
        logger.error("No iTunes XML library configured — open the tool (gear icon) to set it up first.")
        root.destroy()
        return False

    app.load_playlists()

    orig_enable_buttons = app.enable_buttons
    def _finish():
        orig_enable_buttons()
        root.quit()
    app.enable_buttons = _finish

    app.start_sync()
    if not app.syncing:
        # start_sync() bailed out synchronously (validation error) before
        # spawning the worker thread - nothing left to wait for.
        root.destroy()
        return outcome["success"]

    root.mainloop()
    root.destroy()
    return outcome["success"]


def run_headless_import(args=None) -> bool:
    """Run a folder import with no visible window, using saved settings from
    ConfigManager (the Import source folder, and the Export tab's DJ Library
    Folder / Export XML as the destination). Returns True on success."""
    outcome = {"success": True}

    def _showerror(title="", message="", *a, **kw):
        logger.error(f"{title}: {message}")
        outcome["success"] = False

    def _showwarning(title="", message="", *a, **kw):
        logger.warning(f"{title}: {message}")

    def _showinfo(title="", message="", *a, **kw):
        logger.info(f"{title}: {message}")

    messagebox.showerror = _showerror
    messagebox.showwarning = _showwarning
    messagebox.showinfo = _showinfo

    root = tk.Tk()
    root.withdraw()
    app = PlaylistSyncUI(root)
    app.headless = True

    if not app.import_source_dir_var.get() or not os.path.isdir(app.import_source_dir_var.get()):
        logger.error("No import source folder configured — open the tool (gear icon) to set it up first.")
        root.destroy()
        return False

    app._run_import_autodetect()
    if not app._import_detected_dj_library_dir or not app._import_detected_xml_path:
        logger.error("Could not detect a DJ Library folder/XML in the configured import source folder.")
        root.destroy()
        return False

    orig_enable_import_button = app._enable_import_button
    def _finish():
        orig_enable_import_button()
        root.quit()
    app._enable_import_button = _finish

    app.start_import()
    if not app.importing:
        # start_import() bailed out synchronously (validation error) before
        # spawning the worker thread - nothing left to wait for.
        root.destroy()
        return outcome["success"]

    root.mainloop()
    root.destroy()
    return outcome["success"]


def run_headless(args=None) -> bool:
    """Replay whichever mode (export or import) was last used, with saved
    settings - the FastRack hub's direct-run entry point. Mirrors the same
    dispatch pattern as Traktor Playlist Sync's run_headless()."""
    config_manager = ConfigManager()
    if config_manager.settings.last_mode == "import":
        logger.info("Direct run: IMPORT (the mode last used in this tool) - copies a DJ Library folder + XML into place")
        return run_headless_import(args)
    logger.info("Direct run: EXPORT (the mode last used in this tool) - syncs the selected playlists to the DJ Library")
    return run_headless_sync(args)


def main():
    # Setup logging when the app actually runs (not at import time)
    setup_shared_logging("traktor_sync")

    parser = argparse.ArgumentParser(description="iTunes Playlist Sync Tool")
    parser.add_argument("--itunes-xml", help="Path to iTunes XML library file (overrides saved settings)")
    parser.add_argument("--dj-library", help="Path to DJ Library folder (overrides saved settings)")
    parser.add_argument("--export-xml", help="Path for exported XML file (overrides saved settings)")
    parser.add_argument("--auto-run", action="store_true",
                         help="Run export or import (whichever was last used) immediately with saved settings, no window")
    args = parser.parse_args()

    if args.auto_run:
        try:
            return 0 if run_headless(args) else 1
        except Exception:
            # Headless runs have no window to show a messagebox in, and an
            # uncaught exception here would otherwise just exit 1 with the
            # traceback wherever Python's default handler happens to put it -
            # log it explicitly (goes to the same stdout stream the hub
            # already tails) so a failure like this is diagnosable from the
            # hub's log instead of a bare "exit code 1".
            logger.exception("Unhandled error during headless run")
            return 1

    root = tk.Tk()
    apply_category_icon(root)
    app = PlaylistSyncUI(root)
    if args.itunes_xml:
        app.itunes_xml_var.set(args.itunes_xml)
    if args.dj_library:
        app.dj_library_var.set(args.dj_library)
    if args.export_xml:
        app.export_xml_var.set(args.export_xml)
    root.mainloop()
    return 0

if __name__ == "__main__":
    sys.exit(main())
