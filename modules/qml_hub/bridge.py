"""Windows that are still Tk, opened in their own process: a Tk root can't share the QML hub's event loop.

open_window() is the hub's side. Run as a script, this file is the other side.
"""
import os
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_open = {}      # (name, args) -> process, so a second click doesn't open a second window


def open_window(loop, name, *args, status=None, done=None):
    key = (name, args)
    running = _open.get(key)
    if running is not None and running.poll() is None:
        if status:
            status("That window is already open")
        return running
    process = _open[key] = subprocess.Popen([sys.executable, os.path.abspath(__file__), name, *args], cwd=str(ROOT))

    def wait():
        code = process.wait()
        if code and status:
            loop.after(0, lambda: status(f"The {name} window stopped with an error (see Logs)", "error"))
        if done:
            loop.after(0, done)

    threading.Thread(target=wait, daemon=True, name=f"window-{name}").start()
    return process


def main(name, *args):
    sys.path[:0] = [str(ROOT), str(ROOT / "modules")]
    import tkinter as tk
    from shared_logging import get_logger, setup_logging
    setup_logging("pipeline")
    root = tk.Tk()
    root.withdraw()
    from ui_theme import COLORS
    root.configure(bg=COLORS["bg_primary"])
    from tkinter import ttk
    ttk.Style().theme_use("clam")
    from shared_scrollbar_style import apply_clean_scrollbars
    from shared_wheel_scroll import install_wheel_scrolling
    apply_clean_scrollbars(root)
    install_wheel_scrolling(root)

    def until_closed():
        """End once the last window is gone."""
        if any(isinstance(w, tk.Toplevel) and w.winfo_exists() for w in root.winfo_children()):
            root.after(200, until_closed)
        else:
            root.destroy()

    if name == "settings":
        from rack_settings import get_rack_settings
        from ui_settings_dialog import SettingsDialog
        SettingsDialog(root, get_rack_settings()).show()
        return
    if name == "category-settings":
        from rack_settings import get_rack_settings
        from ui_category_settings import CategorySettingsDialog
        CategorySettingsDialog(root, get_rack_settings(), args[0], title=args[0].title()).show()
        return
    if name in ("record", "invoice", "print"):
        import fastrack_project_explorer as fpe
        holder = tk.Frame(root)
        app = fpe.ProjectTrackerApp(holder, embedded=True, defer_initial_refresh=True)
        project = app.db.get_project_by_id(args[0])
        if project is None:
            sys.exit(f"No project {args[0]}")
        app.selected_project = project
        if name == "record":
            app.open_project_record(args[0])
        elif name == "invoice":
            app._open_project_invoice(project)
        else:
            app._display_project_details(project)
            app._print_project_details()
        root.after(300, until_closed)
        root.mainloop()
        return
    get_logger("pipeline").error("Unknown window %s", name)
    sys.exit(2)


if __name__ == "__main__":
    main(*sys.argv[1:])
