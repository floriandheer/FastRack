"""How a tool's script is started: as the Tk window it is, or in the look of the QML hub if that one started it.

fastrack_hub_qml.py sets FASTRACK_UI=qml; what it starts inherits that, so a tool that opens another tool does the same.
"""
import importlib.util
import os
import sys
from pathlib import Path

ENV = "FASTRACK_UI"
HOST = Path(__file__).resolve().parent / "qml_hub" / "tool.py"


def use_qml():
    """From here on, this process and what it starts open tools in the look of the QML hub."""
    os.environ[ENV] = "qml"


def tool_command(script, *args, python=None):
    """The command line for subprocess. python: another interpreter than the running one (a console's)."""
    host = [str(HOST)] if os.environ.get(ENV) == "qml" and importlib.util.find_spec("PySide6") else []
    return [python or sys.executable, *host, str(script), *args]
