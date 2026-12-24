"""How a tool's script is started: as the Tk window it is, or in the look of the QML hub if that one started it.

fastrack_hub.py sets FASTRACK_UI=qml; what it starts inherits that, so a tool that opens another tool does the same.
"""
import os
import sys
from pathlib import Path

import qt_setup

ENV = "FASTRACK_UI"
HOST = Path(__file__).resolve().parent / "qml_hub" / "tool.py"


def find_homebrew():
    """On a Mac: from here on, this process and what it starts find the programs from Homebrew (rclone, ffmpeg). A Mac only
    tells a terminal where those are, not what is started from the Dock."""
    if sys.platform == "darwin":
        paths = os.environ.get("PATH", os.defpath).split(os.pathsep)
        os.environ["PATH"] = os.pathsep.join(paths + [p for p in ("/opt/homebrew/bin", "/usr/local/bin") if p not in paths])


def use_qml():
    """From here on, this process and what it starts open tools in the look of the QML hub."""
    os.environ[ENV] = "qml"


def tool_command(script, *args, python=None):
    """The command line for subprocess. python: another interpreter than the running one (a console's)."""
    host = [str(HOST)] if os.environ.get(ENV) == "qml" and qt_setup.add_path() else []
    return [python or sys.executable, *host, str(script), *args]
