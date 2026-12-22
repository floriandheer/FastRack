"""
UI Settings Workstation - the Workstation Apps tab.
"""

import os
import subprocess
import sys
import tkinter as tk
from tkinter import ttk, messagebox, font

from ui_theme import COLORS
from shared_color_button import make_button
from shared_logging import get_logger

logger = get_logger("pipeline")


class WorkstationSettingsMixin:
    """Workstation app status and installs."""

    # ============================================================
    # Workstation Apps tab
    # ============================================================
    #
    # Status viewer + thin launcher over modules/workstation_apps.py.
    # Per-app install runs winget in a new console (so the dialog stays
    # responsive); "Install All Missing" hands off to install.py --step
    # apps so the user gets the full picker UI in a console.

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
