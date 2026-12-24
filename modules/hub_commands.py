"""What the hub does around the projects: start tools, open folders and notes, check the setup when it starts.

HubCommands is a mixin without widgets, used by the Qt hub (qml_hub/hub.py) and by the old tkinter hub (fastrack_hub_tk.py)
until that is removed. The class it is mixed into has `settings`, `config_manager`, `root` (for after()), `session` and
update_status().
"""
import datetime
import importlib
import os
import sys
import threading
from tkinter import messagebox
from typing import Dict, Optional

from pipeline_categories import archive_category as archive_category_for
from rack_settings import get_rack_settings, join_native_path
from shared_logging import LOG_DIR, get_logger
from shared_open_path import open_path
from ui_pipeline_categories import CREATIVE_CATEGORIES, PIPELINE_CATEGORIES
from ui_script_runner import ScriptRunner
from workstation_apps import launch_app as launch_workstation_app

logger = get_logger("pipeline")

SCRIPT_FILE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))       # FastRack's own folder


class BusinessContext:
    """The current project in Business, and what applies to it. Mixed into what has `invoice_manager`, `project_tracker`, `session`,
    `root` and _back_to_project(): the Business page of the Qt hub, the window of the old one."""

    def _update_business_context(self):
        """Business shows the current project (the one last selected in the
        tracker) with what applies to it: a new invoice for it, its record,
        and the way back to it."""
        manager = self.invoice_manager
        if manager is None or not hasattr(manager, "set_project_context"):
            return
        project = self.session.project
        if not project:
            manager.set_project_context(None)
            return
        pid = project["id"]
        tracker = self.project_tracker
        on_invoice = None
        if project.get("client_work"):
            def on_invoice():
                row = tracker.db.get_project_by_id(pid)
                if row is not None and not tracker._open_project_invoice(row, state=manager.state):
                    messagebox.showinfo("Invoice", "This project can't be invoiced from here.",
                                        parent=self.root)
        manager.set_project_context(
            project, on_invoice=on_invoice,
            on_record=lambda: tracker.open_project_record(pid),
            on_back=lambda: self._back_to_project(pid))


class HubCommands:
    """Mixed into the window of either hub: see the top of this file."""

    # ----- tools

    def run_script(self, category_key, script_key, subcat_key=None, direct_run=False):
        """Run a script."""
        # Get script data
        category = PIPELINE_CATEGORIES.get(category_key, {})

        if subcat_key:
            script_data = category.get("subcategories", {}).get(subcat_key, {}).get("scripts", {}).get(script_key)
            config_key = f"{subcat_key}_{script_key}"
        else:
            script_data = category.get("scripts", {}).get(script_key)
            config_key = script_key

        if not script_data:
            self.update_status(f"Script not found: {script_key}", "error")
            return

        # Handle URL shortcuts - open in browser
        if "url" in script_data:
            import webbrowser
            webbrowser.open(script_data["url"])
            self.update_status(f"Opened: {script_data['name']}", "info")
            return

        if "path" not in script_data:
            self.update_status(f"Script not found: {script_key}", "error")
            return

        # Get script configuration
        script_config = self.config_manager.get_script_config(category_key, config_key)

        # Update last run timestamp
        script_config["last_run"] = datetime.datetime.now().isoformat()
        self.config_manager.update_script_config(category_key, config_key, script_config)

        # The tool's own fixed arguments (one script behind several tools,
        # e.g. Business > Channels), then any set in its settings.
        args = list(script_data.get("script_args", [])) + list(script_config.get("args", []))
        if direct_run:
            args.append("--auto-run")
        self._start_tool((category_key, script_key, subcat_key), script_data, args, script_config, direct_run)

    def _start_tool(self, _ref, script_data, args, script_config, direct_run):
        """The Qt hub runs one-click tasks in the bar at the bottom instead (qml_hub/hub.py)."""
        script_path = script_data["path"]
        self.update_status(f"Starting: {script_data['name']}", "info")

        # One-click (direct-run) tasks get their own console window on Windows, so each task's live
        # progress stays separate; everything else keeps piping its output into the hub log.
        if direct_run and sys.platform == "win32":
            runner = lambda: ScriptRunner.run_in_console(
                script_path,
                args=args,
                env_vars=script_config.get("env_vars", {}),
                callback=self.update_status,
                title=f"FastRack - {script_data['name']}"
            )
        else:
            runner = lambda: ScriptRunner.run_script(
                script_path,
                args=args,
                env_vars=script_config.get("env_vars", {}),
                callback=self.update_status
            )

        # Run script in a separate thread
        threading.Thread(target=runner, daemon=True).start()

    def _get_script_priority(self, script_key, script_name):
        """Get priority for script ordering (1=highest priority)."""
        # Check both script key and name for folder structure
        if 'folder_structure' in script_key.lower() or 'folder structure' in script_name.lower():
            return 1
        # Check for backup scripts
        elif 'backup' in script_key.lower() or 'backup' in script_name.lower():
            return 2
        # Formatting utilities sort last
        elif 'format' in script_key.lower() or 'format' in script_name.lower():
            return 4
        else:
            return 3

    def _get_traktor_mode(self, module_name):
        """Which mode (export/import) direct-run will replay for a Traktor
        sync tool (Traktor Music, Playlist or Drive Sync) - read straight
        from that script's own saved settings."""
        if not module_name:
            # _compute_sidebar_width()'s probe rows pass no module - they're
            # only measuring chrome width and are never shown or clicked.
            return "export"
        try:
            module = importlib.import_module(module_name)
            mode = module.ConfigManager().settings.last_mode
            return "import" if mode == "import" else "export"
        except Exception as e:
            logger.warning(f"Could not read {module_name} mode: {e}")
            return "export"

    def _is_mode_locked(self, module_name):
        """True when the tool's own settings lock its out/in switch."""
        if not module_name:
            return False
        try:
            module = importlib.import_module(module_name)
            return bool(getattr(module.ConfigManager().settings, "mode_locked", False))
        except Exception as e:
            logger.warning(f"Could not read {module_name} mode lock: {e}")
            return False

    def _set_traktor_mode(self, module_name, mode):
        """Save the mode; False if the tool has it locked (or saving failed)."""
        if not module_name or self._is_mode_locked(module_name):
            return False
        try:
            module = importlib.import_module(module_name)
            module.ConfigManager().update_settings(last_mode=mode)
            return True
        except Exception as e:
            logger.warning(f"Could not save {module_name} mode: {e}")
            return False

    def _launch_data_app(self, name):
        """Start a catalog app from the data map. Locating the exe can hit
        the registry, so it runs off the UI thread."""
        self.update_status(f"Launching {name}...")

        def work():
            try:
                error = launch_workstation_app(name)
            except Exception as e:
                logger.exception(f"Could not launch {name}")
                error = f"Could not launch {name}: {e}"
            if error:
                self.root.after(0, lambda: self.update_status(error, "error"))
            else:
                self.root.after(0, lambda: self.update_status(f"{name} launched.", "success"))

        threading.Thread(target=work, daemon=True).start()

    # ----- folders, notes and help

    def open_folder(self, folder_path):
        """Open a folder in the OS file browser."""
        try:
            # Special handling for Business category - open current quarter folder
            library_path = join_native_path(get_rack_settings().get_work_drive(), "_LIBRARY")
            if folder_path == library_path:
                # Get current year and quarter
                now = datetime.datetime.now()
                current_year = now.year
                current_quarter = (now.month - 1) // 3 + 1

                # Construct the quarterly folder path
                boekhouding_base = get_rack_settings().get_boekhouding_base()
                folder_path = join_native_path(boekhouding_base, str(current_year), f"Q{current_quarter}")

            if os.path.exists(folder_path):
                open_path(folder_path)
                self.update_status(f"Opened folder: {folder_path}", "info")
            else:
                self.update_status(f"Folder not found: {folder_path}", "warning")
        except Exception as e:
            self.update_status(f"Error opening folder: {e}", "error")

    def open_logs_folder(self):
        """Open the centralized logs folder in the OS file browser."""
        logs_folder = LOG_DIR
        try:
            # Create the folder if it doesn't exist
            os.makedirs(logs_folder, exist_ok=True)
            open_path(logs_folder)
            self.update_status(f"Opened logs folder: {logs_folder}", "info")
        except Exception as e:
            self.update_status(f"Error opening logs folder: {e}", "error")

    def open_help(self):
        """Open the keyboard shortcuts documentation."""
        shortcuts_path = os.path.join(SCRIPT_FILE_DIR, "SHORTCUTS.md")
        try:
            if os.path.exists(shortcuts_path):
                open_path(shortcuts_path)
                self.update_status("Opened keyboard shortcuts documentation", "info")
            else:
                self.update_status(f"Shortcuts file not found: {shortcuts_path}", "error")
        except Exception as e:
            self.update_status(f"Error opening shortcuts: {e}", "error")

    def open_note(self, category_key):
        """Open or create a note file for a category."""
        try:
            # Create notes directory if it doesn't exist
            notes_dir = os.path.join(SCRIPT_FILE_DIR, "notes")
            os.makedirs(notes_dir, exist_ok=True)

            # Create note filename based on category key
            note_filename = f"{category_key.lower()}_notes.txt"
            note_path = os.path.join(notes_dir, note_filename)

            # Create the file if it doesn't exist
            if not os.path.exists(note_path):
                with open(note_path, 'w', encoding='utf-8') as f:
                    f.write(f"# Notes for {category_key}\n\n")
                self.update_status(f"Created new note file: {note_filename}", "info")

            # Open the note file with default text editor
            open_path(note_path)
            self.update_status(f"Opened notes: {note_filename}", "info")

        except Exception as e:
            self.update_status(f"Error opening note: {e}", "error")

    def _project_category_key(self, project: Dict) -> Optional[str]:
        category = archive_category_for(project.get("project_type", "")) or project.get("category")
        key = (category or "").upper()
        return key if key in CREATIVE_CATEGORIES else None

    # ----- when the hub starts

    def _check_configured_paths(self):
        """Validate configured drives/paths; warn in the status log if any are unreachable."""
        checks = [
            ("Active Drive", self.settings.get_work_drive()),
            ("Active Base", self.settings.get_active_base()),
            ("Archive Base", self.settings.get_archive_base()),
            ("Software (NAS)", self.settings.get_mapped_software_path()),
        ]
        if sys.platform == "win32":     # for the Software Launcher, which a Mac doesn't have
            checks.append(("Launchers Path", self.settings.get_launchers_base_path()))

        missing = []
        for label, value in checks:
            if not value:
                missing.append((label, "(not set)"))
                continue
            ok, msg = self.settings.validate_drive(value)
            if not ok:
                missing.append((label, f"{value} — {msg}"))

        if not missing:
            return

        self.update_status(
            f"{len(missing)} configured path(s) unreachable — open Settings (Ctrl+,) > Paths to fix",
            "warning",
        )
        for label, detail in missing:
            self.update_status(f"  - {label}: {detail}", "warning")
            logger.warning("Configured path unreachable: %s -> %s", label, detail)

    def _check_optional_dependencies(self):
        """Probe optional third-party deps; warn in the status log for any missing."""
        deps = [
            ("PIL", "Pillow", "logo and image processing"),
            ("requests", "requests", "WooCommerce order monitoring"),
            ("yaml", "PyYAML", "invoice template parsing"),
        ]
        if sys.platform == "win32":
            deps.append(("win32com", "pywin32", "Outlook integration, shortcut creation"))

        # find_spec answers "is it installed?" without importing the package
        # (importing requests/win32com just to check costs startup time).
        import importlib.util
        missing = []
        for module_name, pip_name, purpose in deps:
            try:
                found = importlib.util.find_spec(module_name) is not None
            except (ImportError, ValueError):
                found = False
            if not found:
                missing.append((pip_name, purpose))

        if not missing:
            return

        pip_names = " ".join(p for p, _ in missing)
        self.update_status(
            f"Missing optional dependencies — run: pip install {pip_names}",
            "warning",
        )
        for pip_name, purpose in missing:
            self.update_status(f"  - {pip_name}: needed for {purpose}", "warning")
            logger.warning("Missing optional dependency: %s (%s)", pip_name, purpose)

    def _start_reopen_watch(self):
        def work():
            try:
                import startup_apps_manager as sam
                ok, detail = sam.start_reopen_watch()
                logger.info("Reopen watch: %s", detail)
            except Exception:
                logger.exception("Could not start the reopen watch")

        threading.Thread(target=work, daemon=True).start()

    # ----- shortcuts

    CATEGORY_SHORTCUTS = {
        "VISUAL": "Shift+V",
        "REALTIME": "Shift+R",
        "AUDIO": "Shift+A",
        "PHYSICAL": "Shift+P",
        "PHOTO": "Shift+H",
        "WEB": "Shift+W",
        "BUSINESS": "Shift+B",
        "DATA": "Shift+D",
        "OVERVIEW": "Shift+O",
    }
