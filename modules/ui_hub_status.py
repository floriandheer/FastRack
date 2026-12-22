"""
UI Hub Status - the status log and the startup checks that report to it.
"""

import sys
import tkinter as tk
from tkinter import ttk, font
import datetime
import threading

from ui_theme import COLORS
from shared_logging import get_logger

logger = get_logger("pipeline")


class HubStatusMixin:
    """Status bar, thread-safe status log, path and dependency checks."""

    def create_status_bar(self):
        """Create professional status bar."""
        status_container = tk.Frame(self.main_container, bg=COLORS["bg_secondary"])
        status_container.pack(fill=tk.X, side=tk.BOTTOM)

        # Collapsible status area - load saved state from config
        self.status_expanded = self.config_manager.config.get("status_log_expanded", True)

        # Status header bar
        header_bar = tk.Frame(status_container, bg=COLORS["border"], height=1)
        header_bar.pack(fill=tk.X)

        header_frame = tk.Frame(status_container, bg=COLORS["bg_secondary"], height=35)
        header_frame.pack(fill=tk.X)
        header_frame.pack_propagate(False)

        # Toggle button
        self.toggle_button = tk.Label(header_frame,
                                     text="▼ Status Log",
                                     font=font.Font(family="Segoe UI", size=10),
                                     fg=COLORS["text_primary"],
                                     bg=COLORS["bg_secondary"],
                                     cursor="hand2")
        self.toggle_button.pack(side=tk.LEFT, padx=30, pady=8)
        self.toggle_button.bind("<Button-1>", self.toggle_status)

        # Hint label for header buttons (right side of status bar)
        self.header_hint_label = tk.Label(header_frame,
                                         text="",
                                         font=font.Font(family="Segoe UI", size=9),
                                         fg=COLORS["text_secondary"],
                                         bg=COLORS["bg_secondary"])
        self.header_hint_label.pack(side=tk.RIGHT, padx=30, pady=8)

        # Status text container
        self.status_text_container = tk.Frame(status_container, bg=COLORS["bg_primary"], height=150)
        self.status_text_container.pack(fill=tk.X, padx=30, pady=(0, 10))
        self.status_text_container.pack_propagate(False)

        # Status text area
        self.status_text = tk.Text(self.status_text_container,
                                  bg=COLORS["bg_primary"],
                                  fg=COLORS["text_primary"],
                                  font=font.Font(family="Consolas", size=9),
                                  relief=tk.FLAT,
                                  wrap=tk.WORD,
                                  height=8,
                                  padx=10,
                                  pady=10)
        # Scrollbar packed before the text widget: a side=LEFT,
        # expand=True widget packed first can crush a fixed-width
        # side=RIGHT sibling packed after it down to ~1px instead of its
        # requested width (same fix as ScrollableFrame above).
        scrollbar = ttk.Scrollbar(self.status_text_container, command=self.status_text.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.status_text.pack(fill=tk.BOTH, expand=True, side=tk.LEFT)
        self.status_text.config(yscrollcommand=scrollbar.set)

        # Configure tags
        self.status_text.tag_configure("error", foreground=COLORS["error"])
        self.status_text.tag_configure("warning", foreground=COLORS["warning"])
        self.status_text.tag_configure("success", foreground=COLORS["success"])
        self.status_text.tag_configure("info", foreground=COLORS["text_primary"])
        self.status_text.tag_configure("timestamp", foreground=COLORS["text_secondary"])

        # Initial message
        self.update_status("FastRack ready", "info")

        # Warn about any missing optional dependencies
        self._check_optional_dependencies()

        # Warn about any configured paths that don't resolve
        self._check_configured_paths()

        # Apply saved collapse state
        if not self.status_expanded:
            self.status_text_container.pack_forget()
            self.toggle_button.config(text="▶ Status Log")

    def _check_configured_paths(self):
        """Validate configured drives/paths; warn in the status log if any are unreachable."""
        checks = [
            ("Active Drive", self.settings.get_work_drive()),
            ("Active Base", self.settings.get_active_base()),
            ("Archive Base", self.settings.get_archive_base()),
            ("Software (NAS)", self.settings.get_mapped_software_path()),
            ("Launchers Path", self.settings.get_launchers_base_path()),
        ]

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

    def toggle_status(self, event=None):
        """Toggle status area visibility."""
        if self.status_expanded:
            self.status_text_container.pack_forget()
            self.toggle_button.config(text="▶ Status Log")
            self.status_expanded = False
        else:
            self.status_text_container.pack(fill=tk.X, padx=30, pady=(0, 10))
            self.toggle_button.config(text="▼ Status Log")
            self.status_expanded = True

        # Save state to config
        self.config_manager.config["status_log_expanded"] = self.status_expanded
        self.config_manager._save_config()

    # The status log keeps this many lines; older ones are dropped so a
    # chatty script can't make every insert slower over a long session.
    STATUS_MAX_LINES = 5000

    # Lines from worker threads are written in batches at most this often.
    STATUS_FLUSH_MS = 100

    def update_status(self, message, status_type="info"):
        """Append a line to the status log.

        Safe to call from worker threads (script runners stream every output
        line through here). Their lines are queued and written by the Tk
        thread in one batch per STATUS_FLUSH_MS, instead of each line
        touching the Text widget from the worker thread and forcing a redraw
        of the whole window. Calls from the Tk thread are written at once, as
        before, so a message shows up before a blocking operation starts.
        """
        entry = (datetime.datetime.now().strftime("%H:%M:%S"), str(message), status_type)
        with self._status_lock:
            self._status_pending.append(entry)
            if threading.current_thread() is not threading.main_thread():
                if self._status_flush_scheduled:
                    return
                self._status_flush_scheduled = True
                schedule = True
            else:
                schedule = False
        if schedule:
            try:
                self.root.after(self.STATUS_FLUSH_MS, self._flush_status)
            except (RuntimeError, tk.TclError):
                # Tk is gone or not running; the next Tk-thread call flushes.
                with self._status_lock:
                    self._status_flush_scheduled = False
            return
        if self._flush_status():
            self.root.update_idletasks()

    def _flush_status(self):
        """Write all queued status lines (Tk thread only). Returns True if
        anything was written."""
        with self._status_lock:
            entries, self._status_pending = self._status_pending, []
            self._status_flush_scheduled = False
        if not entries:
            return False
        text = getattr(self, "status_text", None)
        if text is None:
            # Status bar not built yet (early callbacks during layout):
            # keep the lines for the next flush.
            with self._status_lock:
                self._status_pending[:0] = entries
            return False
        for timestamp, message, status_type in entries:
            text.insert(tk.END, f"[{timestamp}] ", "timestamp")
            text.insert(tk.END, f"{message}\n", status_type)
        lines = int(text.index("end-1c").split(".")[0])
        if lines > self.STATUS_MAX_LINES + 500:  # trim in chunks, not per line
            text.delete("1.0", f"{lines - self.STATUS_MAX_LINES}.0")
        text.see(tk.END)
        return True
