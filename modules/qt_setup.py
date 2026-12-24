"""Puts PySide6, which draws FastRack's windows, in a folder of FastRack's own (.venv-qml). Needs nothing but Python.

fastrack_hub.py asks ready() first. If it isn't, show() opens this file's window: that installs PySide6, once, and starts
FastRack again. The same window says why FastRack could not start. It is a process of its own, because on a Mac Tk (this
window) and Qt (FastRack) can't be in one.

    python modules/qt_setup.py [--failed <why>] <what to start afterwards> [its args...]
"""
import importlib
import importlib.metadata
import importlib.util
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NEEDS = ROOT / "requirements-qml.txt"
OLD_HUB = ROOT / "fastrack_hub_tk.py"
VENV = ROOT / ".venv-qml"
WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
FIRST_USE = """import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6 import QtQuickControls2, QtSvg, QtWidgets
from PySide6.QtQml import QQmlApplicationEngine
app = QtWidgets.QApplication([])
QQmlApplicationEngine().loadData(b"import QtQuick.Controls.Basic\\nimport QtQuick.Layouts\\nItem {}")
"""
PACKAGES = VENV / ("Lib/site-packages" if WINDOWS else "lib/python{}.{}/site-packages".format(*sys.version_info))


class Failed(Exception):
    """(what is wrong, pip's own words)"""


# ----- is it there?

def add_path():
    """From here on PySide6 can be imported; False if it isn't there. FastRack runs in the Python that started it, and only
    takes the packages from .venv-qml."""
    if importlib.util.find_spec("PySide6") is None and PACKAGES.is_dir() and str(PACKAGES) not in sys.path:
        sys.path.append(str(PACKAGES))
        importlib.invalidate_caches()
    return importlib.util.find_spec("PySide6") is not None


def _numbers(version):
    return tuple(int(n) for n in re.findall(r"\d+", version)[:3])


def ready():
    """Is PySide6 there, whole, and as new as requirements-qml.txt asks?"""
    if not add_path():
        return False
    try:
        found = importlib.metadata.distribution("PySide6-Essentials")
    except importlib.metadata.PackageNotFoundError:
        return False
    if not found.read_text("RECORD"):       # the last file pip writes: it was stopped halfway
        return False
    return _numbers(found.version) >= _numbers(NEEDS.read_text(encoding="utf-8").partition(">=")[2])


# ----- put it there

def install(say, running=lambda process: None):
    """Installs it, or repairs it. say(text, part): what it is doing, and how far that is from 0 to 1 (None: no idea).
    running(process) gets what is running, so it can be stopped. Raises Failed."""
    python = Path(sys.executable)
    if WINDOWS:
        python = python.with_name("python.exe")         # pythonw.exe can't say what went wrong
    inside = VENV / ("Scripts/python.exe" if WINDOWS else "bin/python3")
    said, now = [], ""

    def run(*command):
        nonlocal now
        process = subprocess.Popen([str(c) for c in command], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                   env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"},
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        running(process)
        for line in process.stdout:
            far = re.match(r"Progress (\d+) of (\d+)", line)
            if far:
                say(now, int(far[1]) / max(1, int(far[2])))
                continue
            said.append(line.strip())
            load = re.match(r"\s*Downloading (?:\S+/)?(\w+)-[\d.]+-\S+\.whl \((.+)\)", line)
            if load:
                now = f"Downloading {load[1]} ({load[2]})"
                say(now, None)
            elif line.startswith("Installing"):
                now = "Unpacking it"
                say(now, None)
        if process.wait():
            raise _why(said)

    if not (inside.is_file() and PACKAGES.is_dir()):
        say("Making a folder for it", None)
        run(python, "-m", "venv", "--system-site-packages", VENV)
    say("Looking it up", None)
    import ensurepip                        # its version is the oldest that can be in there
    counts = ["--progress-bar", "raw"] if _numbers(ensurepip.version()) >= (24, 1) else []
    run(inside, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", *counts, "-r", NEEDS)
    if not ready():
        raise Failed("PySide6 was installed, but this Python doesn't find it.", str(PACKAGES))
    if MAC:             # it checks each of these files on its first use: 10 seconds or more, without a window otherwise
        say("Opening it for the first time", None)
        try:
            run(inside, "-c", FIRST_USE)
        except Failed:
            pass                            # if it doesn't work, FastRack says so itself


def _why(said):
    text, errors = "\n".join(said), [s for s in said if s.upper().startswith("ERROR")]
    detail = "\n".join((errors or [s for s in said if s])[-2:])
    broken = re.findall(r"Retrying \(Retry.* broken by '(.+)': /", text)
    if broken:
        return Failed("pypi.org could not be reached. Is there an internet connection?", broken[-1].rpartition(">: ")[2].rstrip("')"))
    if "No matching distribution" in text:
        where = "macOS: it needs macOS 13 or newer" if sys.platform == "darwin" else "this computer"
        return Failed("There is no PySide6 for Python {}.{} on {}.".format(*sys.version_info[:2], where), detail)
    return Failed("PySide6 could not be installed.", detail)


# ----- what runs after what

def start(args):
    """Python with these args: in place of this process where the system can do that."""
    command = [sys.executable, *(str(a) for a in args)]
    os.environ.pop("FASTRACK_UI", None)         # each hub says for itself what its tools look like
    if WINDOWS:
        subprocess.Popen(command)
    else:
        os.execv(command[0], command)


def show(then, failed=""):
    """The window, in place of the FastRack that called this. then: what starts FastRack again. The exit code."""
    start([os.path.abspath(__file__), *(["--failed", failed] if failed else []), os.path.abspath(then[0]), *then[1:]])
    return 1 if failed else 0


class Window:
    WIDTH = 500

    def __init__(self, failed, then):
        import tkinter as tk
        from tkinter import font, ttk
        import shared_colors as colors
        if WINDOWS:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)      # else Windows blows it up, blurred
        self.then, self.process, self.news = then, None, queue.SimpleQueue()
        self.root = root = tk.Tk()
        root.withdraw()
        root.title("FastRack")
        root.configure(bg=colors.BG_DARKEST)
        root.resizable(False, False)
        icon = ROOT / "assets/Favicon_FlorianDheer.ico"
        if WINDOWS and icon.is_file():
            root.iconbitmap(str(icon))
        scale = root.winfo_fpixels("1i") / 96 if WINDOWS else 1
        px = self.px = lambda n: round(n * scale)
        plain = font.nametofont("TkDefaultFont")
        size = max(10, abs(plain.actual("size")))
        big, small = plain.copy(), plain.copy()
        big.configure(size=size + 6, weight="bold")
        plain = plain.copy()
        plain.configure(size=size + 1)
        self.fonts = big, plain, small      # Tk drops a font nobody holds
        box = tk.Frame(root, bg=colors.BG_DARKEST, padx=px(26), pady=px(22))
        box.pack()
        tk.Frame(box, width=px(self.WIDTH), height=1, bg=colors.BG_DARKEST).pack()      # as wide in every state

        def label(font, fg):
            out = tk.Label(box, bg=colors.BG_DARKEST, fg=fg, font=font, justify="left", anchor="w", wraplength=px(self.WIDTH))
            out.pack(anchor="w", fill="x")
            return out
        self.title, self.text = label(big, colors.TEXT_PRIMARY), label(plain, colors.TEXT_PRIMARY)
        self.text.pack_configure(pady=(px(8), px(14)))
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Setup.Horizontal.TProgressbar", background=colors.ACCENT, troughcolor=colors.BG_RAISED_2,
                        bordercolor=colors.BG_RAISED_2, lightcolor=colors.ACCENT, darkcolor=colors.ACCENT, thickness=px(6))
        self.bar = ttk.Progressbar(box, style="Setup.Horizontal.TProgressbar", length=px(self.WIDTH), maximum=1)
        self.bar.pack(fill="x")
        self.now = label(small, colors.TEXT_SECONDARY)
        self.now.pack_configure(pady=(px(8), 0))
        self.row = tk.Frame(box, bg=colors.BG_DARKEST)
        self.row.pack(anchor="w", pady=(px(18), 0))
        root.protocol("WM_DELETE_WINDOW", self.close)
        if failed:
            self.stopped("FastRack could not start", failed, "More about it is in the log.", self.again, log=True)
        else:
            self.work()
        root.update_idletasks()
        w, h = root.winfo_reqwidth(), root.winfo_reqheight()
        root.geometry(f"+{(root.winfo_screenwidth() - w) // 2}+{(root.winfo_screenheight() - h) // 3}")
        root.deiconify()

    def buttons(self, *buttons):
        from shared_color_button import make_button
        import shared_colors as colors
        for old in self.row.winfo_children():
            old.destroy()
        for text, command in filter(None, buttons):
            main = text == "Try again"
            make_button(self.row, text=text, command=command, bg=colors.ACCENT_DARK if main else colors.BG_HOVER, fg=colors.TEXT_PRIMARY,
                        activebackground=colors.ACCENT if main else colors.BORDER, activeforeground=colors.TEXT_PRIMARY, relief="flat",
                        bd=0, font=self.fonts[1], padx=self.px(14), pady=self.px(6)).pack(side="left", padx=(0, self.px(8)))

    def work(self):
        self.title["text"] = "Getting FastRack ready"
        self.text["text"] = "Its windows are drawn by PySide6. That is installed once: about 100 MB, from pypi.org."
        self.bar.pack(fill="x", before=self.now)
        self.buttons(self.old())

        def run():
            try:
                install(lambda *news: self.news.put(news), self.runs)
                self.news.put(None)
            except Failed as why:
                self.news.put(why)
            except Exception as why:            # the disk is full, or the folder can't be written
                self.news.put(Failed("PySide6 could not be installed.", f"{type(why).__name__}: {why}"))
        threading.Thread(target=run, daemon=True).start()
        self.look()

    def runs(self, process):
        self.process = process

    def look(self):
        news = ()
        while not self.news.empty():
            news = self.news.get()
            if not isinstance(news, tuple):
                break
        if news is None:
            return self.leave(self.then)
        if isinstance(news, Failed):
            return self.stopped("That did not work", *news.args, self.work)
        if news:
            self.now["text"], part = news
            moving = str(self.bar["mode"]) == "indeterminate"
            if part is not None:
                if moving:
                    self.bar.stop()
                self.bar.configure(mode="determinate", value=part)
            elif not moving:
                self.bar.configure(mode="indeterminate")
                self.bar.start(15)
        self.root.after(80, self.look)

    def stopped(self, title, text, detail, again, log=False):
        self.bar.stop()
        self.bar.pack_forget()
        self.title["text"], self.text["text"], self.now["text"] = title, text, detail
        self.buttons(("Try again", again), log and ("Open the log", self.log), self.old(), ("Close", self.close))

    def old(self):
        return OLD_HUB.is_file() and ("Open the old FastRack", lambda: self.leave([OLD_HUB]))

    def log(self):
        from shared_logging import LOG_DIR
        from shared_open_path import open_path
        open_path(LOG_DIR)

    def again(self):
        self.leave(self.then)

    def leave(self, args):
        """Ends this window, and starts that."""
        self.close()
        start(args)

    def close(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
        self.root.destroy()


def _alone():
    """False while another of these windows is installing. The lock ends with the process."""
    global _lock
    _lock = open(Path(tempfile.gettempdir()) / "fastrack_qt_setup.lock", "w")
    try:
        if WINDOWS:
            import msvcrt
            msvcrt.locking(_lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def main(args):
    failed = ""
    if args[:1] == ["--failed"]:
        failed, args = args[1], args[2:]
    if failed or _alone():
        Window(failed, args or [ROOT / "fastrack_hub.py"]).root.mainloop()


if __name__ == "__main__":
    main(sys.argv[1:])
