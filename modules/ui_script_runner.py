"""
UI Script Runner - Subprocess management for running pipeline scripts.
"""

import os
import sys
import subprocess
import threading

from shared_logging import get_logger
from shared_tool_command import tool_command

logger = get_logger("pipeline")


CONSOLE_CLOSE_AFTER_SECONDS = 10  # console window lingers this long after a successful run; errors wait for a key
CONSOLE_RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shared_console_runner.py")


def _console_python() -> str:
    """python.exe next to the (possibly windowless pythonw.exe) interpreter, so the task has a console."""
    exe = sys.executable
    if os.path.basename(exe).lower() == "pythonw.exe":
        candidate = os.path.join(os.path.dirname(exe), "python.exe")
        if os.path.exists(candidate):
            return candidate
    return exe


class ScriptRunner:
    """Handles running external scripts."""

    @staticmethod
    def run_in_console(script_path, args=None, env_vars=None, callback=None, title=None,
                       close_after=CONSOLE_CLOSE_AFTER_SECONDS):
        """Run a script in its own console window (Windows) so its live progress is not mixed with other
        tasks. Output is not piped to the hub; the hub only reports start and finish from the exit code."""
        if not os.path.exists(script_path):
            error_msg = f"Script not found: {script_path}"
            logger.error(error_msg)
            if callback:
                callback(error_msg, "error")
            return False

        name = os.path.basename(script_path)
        cmd = [_console_python(), CONSOLE_RUNNER, title or name, str(close_after), script_path] + (args or [])
        env = os.environ.copy()
        if env_vars:
            env.update(env_vars)

        logger.info(f"Running script in its own console window: {' '.join(cmd)}")
        if callback:
            callback(f"Running: {title or name} (own window)", "info")

        try:
            process = subprocess.Popen(cmd, env=env, creationflags=subprocess.CREATE_NEW_CONSOLE)
        except Exception as e:
            error_msg = f"Error running script: {e}"
            logger.error(error_msg)
            if callback:
                callback(error_msg, "error")
            return False

        def monitor():
            exit_code = process.wait()
            if exit_code == 0:
                msg, level = f"✓ Completed: {name}", "success"
                logger.info(msg)
            else:
                msg, level = f"✗ Failed (exit code {exit_code}): {name}", "error"
                logger.error(msg)
            if callback:
                callback(msg, level)

        threading.Thread(target=monitor, daemon=True).start()
        return True

    @staticmethod
    def run_script(script_path, args=None, env_vars=None, callback=None):
        """Run a Python script as a subprocess."""
        if not os.path.exists(script_path):
            error_msg = f"Script not found: {script_path}"
            logger.error(error_msg)
            if callback:
                callback(error_msg, "error")
            return False

        cmd = tool_command(script_path, *(args or []))
        env = os.environ.copy()
        # The tool writes UTF-8 and the hub reads UTF-8. Left to the locale
        # (cp1252 on Windows), the tool fails to print an emoji into the pipe,
        # and a byte cp1252 lacks would stop the hub's reader.
        env.setdefault("PYTHONIOENCODING", "utf-8")
        if env_vars:
            env.update(env_vars)

        logger.info(f"Running script: {' '.join(cmd)}")
        if callback:
            callback(f"Running: {os.path.basename(script_path)}", "info")

        try:
            process = subprocess.Popen(
                cmd,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1
            )

            def read_errors():
                # Filter out Python warnings from stderr
                warning_indicators = ['Warning:', 'SyntaxWarning', 'DeprecationWarning', 'FutureWarning', 'UserWarning']
                in_warning = False  # inside a warning's indented source lines

                for line in iter(process.stderr.readline, ''):
                    if line.strip():
                        stripped_line = line.strip()

                        # Check if this line contains a Python warning
                        is_warning_line = any(indicator in stripped_line for indicator in warning_indicators)

                        if is_warning_line:
                            # "file.py:12: DeprecationWarning: ..." is followed by
                            # its source line, indented. Skip both, not the next
                            # line after that, which may be a real error.
                            in_warning = True
                            continue

                        if in_warning and line[:1].isspace():
                            continue
                        in_warning = False

                        # This is a real error - show it
                        logger.error(stripped_line)
                        if callback:
                            callback(stripped_line, "error")

            def monitor_output():
                # Both pipes are read at the same time. Reading stderr only
                # after stdout closed froze any tool that wrote more to stderr
                # than the pipe holds (a few KB of tracebacks) while running.
                errors = threading.Thread(target=read_errors, daemon=True)
                errors.start()
                for line in iter(process.stdout.readline, ''):
                    if line.strip():
                        logger.info(line.strip())
                        if callback:
                            callback(line.strip(), "info")
                errors.join()

                exit_code = process.wait()

                if exit_code == 0:
                    success_msg = f"✓ Completed: {os.path.basename(script_path)}"
                    logger.info(success_msg)
                    if callback:
                        callback(success_msg, "success")
                else:
                    error_msg = f"✗ Failed (exit code {exit_code}): {os.path.basename(script_path)}"
                    logger.error(error_msg)
                    if callback:
                        callback(error_msg, "error")

            threading.Thread(target=monitor_output, daemon=True).start()
            return True

        except Exception as e:
            error_msg = f"Error running script: {e}"
            logger.error(error_msg)
            if callback:
                callback(error_msg, "error")
            return False
