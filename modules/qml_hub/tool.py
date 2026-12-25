"""Runs a FastRack tool in the look of the QML hub: its own Tk code, unchanged, on the widgets of tkqt.py.

    python modules/qml_hub/tool.py <script> [args...]

The script runs as __main__ in this process. Qt only starts once it imports tkinter, so a tool without a window costs
nothing extra. The QML hub starts its tools through here (shared_tool_command.py); without FASTRACK_UI=qml they are Tk windows.
"""
import importlib.abc
import importlib.util
import os
import runpy
import sys
from pathlib import Path

MODULES = Path(__file__).resolve().parents[1]
host = None         # the Host, once the script wants a window


class _Tkinter(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """The script's first "import tkinter" gives it tkqt's."""

    def find_spec(self, name, _path, _target=None):
        if name != "tkinter":
            return None
        sys.meta_path.remove(self)          # tkqt itself needs the real one
        begin()
        return importlib.util.spec_from_loader(name, self)

    def create_module(self, _spec):
        from qml_hub import tkqt
        return tkqt.tk

    def exec_module(self, _module):
        pass


def begin():
    """Tk's names now mean tkqt's widgets, for as long as this process runs."""
    global host
    from qml_hub import tkqt
    import shared_window_icon as real_icon      # gives the tool its own place on the taskbar
    from qml_hub.toolhost import Host
    host = Host(real_icon)
    tkqt.take_over(host)
    sys.modules.update(tkqt._FAKES)


def run(script, args=()):
    """The script's exit code."""
    script = os.path.abspath(script)
    sys.argv = [script, *args]
    sys.path[:0] = [p for p in (os.path.dirname(script), str(MODULES)) if p not in sys.path]
    finder = _Tkinter()
    sys.meta_path.insert(0, finder)
    try:
        runpy.run_path(script, run_name="__main__")
        return 0
    finally:
        if finder in sys.meta_path:
            sys.meta_path.remove(finder)
        if host is not None:
            host.end()


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    here = str(Path(__file__).resolve().parent)
    sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != here]     # its modules are imported as qml_hub.*
    sys.path.insert(0, str(MODULES))
    import qt_setup
    qt_setup.add_path()
    return run(sys.argv[1], sys.argv[2:])


if __name__ == "__main__":
    sys.exit(main())
