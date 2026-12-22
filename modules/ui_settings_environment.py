"""
UI Settings Environment - Environment Setup status and the setup, install and shortcut actions.
"""

import os
import shutil
import subprocess
import sys
import time
from tkinter import messagebox

from ui_theme import COLORS
import environment_status as env_status
from shared_logging import get_logger

logger = get_logger("pipeline")


class EnvironmentSettingsMixin:
    """Which setup steps still need action, and running them in a console."""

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
