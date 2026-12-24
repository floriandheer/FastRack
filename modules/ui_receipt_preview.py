"""
Receipt preview - a paper-white strip that shows a receipt exactly as the
TM-T70II will print it (same wrapping, bold, double-size lines), plus a
small print dialog built on it for one-off receipts such as a project's
details.
"""

import threading
import tkinter as tk
from tkinter import ttk
from typing import Callable, List, Optional, Sequence

import shared_receipt_printer as rp
from shared_color_button import make_button
from shared_colors import (
    ACCENT_DARK, ACCENT, BG_DARKEST, BG_RAISED_1, BORDER, ERROR, SUCCESS,
    TEXT_PRIMARY, TEXT_SECONDARY,
)

_PAPER = "#fbfaf5"
_INK = "#1b1b1b"
_FONT = "Consolas"
_SIZE = 10


class ReceiptPreview(tk.Frame):
    """Scrollable receipt preview, ``columns`` characters wide."""

    def __init__(self, parent, columns: int = rp.DEFAULT_COLUMNS, **kw):
        super().__init__(parent, bg=kw.pop("bg", BG_DARKEST), **kw)
        self.text = tk.Text(self, width=columns + 2, bg=_PAPER, fg=_INK, relief="flat",
                            font=(_FONT, _SIZE), padx=12, pady=12, wrap="none",
                            cursor="arrow", highlightthickness=0, borderwidth=0)
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        self.text.pack(side=tk.LEFT, fill=tk.Y)
        scroll.pack(side=tk.LEFT, fill=tk.Y)
        self.text.tag_configure("bold", font=(_FONT, _SIZE, "bold"))
        self.text.tag_configure("tall", font=(_FONT, _SIZE, "bold"), spacing1=4, spacing3=4)
        self.text.tag_configure("big", font=(_FONT, _SIZE * 2, "bold"))
        self.text.tag_configure("center", justify="center")
        self.text.tag_configure("muted", foreground="#9a9a9a")
        self.text.configure(state=tk.DISABLED)

    def set_columns(self, columns: int) -> None:
        self.text.configure(width=columns + 2)

    def show(self, lines: Sequence[rp.Line], message: str = "") -> None:
        t = self.text
        t.configure(state=tk.NORMAL)
        t.delete("1.0", tk.END)
        if not lines:
            t.insert(tk.END, message or "Nothing selected.", ("muted",))
        for line in lines:
            tags = []
            if line.size == rp.BIG:
                tags.append("big")
            elif line.size == rp.TALL:
                tags.append("tall")
            elif line.bold:
                tags.append("bold")
            if line.center:
                tags.append("center")
            if line.text.startswith("✂") or line.text.startswith("- - "):
                tags.append("muted")
            t.insert(tk.END, line.text + "\n", tuple(tags))
        t.configure(state=tk.DISABLED)
        t.yview_moveto(0)


def printer_picker(parent, settings: dict, bg=BG_RAISED_1) -> ttk.Combobox:
    """A readonly combobox of installed printers, receipt printer preselected."""
    printers = rp.list_printers()
    var = tk.StringVar(value=rp.resolve_printer(settings))
    box = ttk.Combobox(parent, textvariable=var, values=printers, state="readonly", width=30)
    box.var = var
    return box


# After a print has been handed to the spooler, further print requests from
# the same window are ignored this long. Spooling takes a few milliseconds,
# so without it a held Enter key (Windows auto-repeat, ~30 ms) or a double
# click prints the same receipt again and again.
PRINT_COOLDOWN_MS = 2000


def print_busy(widget: tk.Misc) -> bool:
    """True while this window is printing or just printed (cooldown)."""
    return bool(getattr(widget.winfo_toplevel(), "_receipt_print_busy", False))


def print_in_background(widget: tk.Misc, receipts: List[rp.Receipt], settings: dict,
                        printer: str, on_done: Callable[[Optional[str]], None]) -> bool:
    """Spool on a worker thread (the spooler can stall on an offline
    printer) and report back on the Tk thread: on_done(None) or an error.

    Returns False, and prints nothing, while the window is still busy with
    a previous print or within PRINT_COOLDOWN_MS after it."""
    top = widget.winfo_toplevel()
    if print_busy(top):
        return False
    top._receipt_print_busy = True

    def release():
        top._receipt_print_busy = False

    def finish(err):
        try:
            top.after(PRINT_COOLDOWN_MS, release)
        except tk.TclError:  # window already closed
            pass
        on_done(err)

    result = []  # filled by the worker; only the Tk thread touches widgets

    def work():
        try:
            rp.print_receipts(receipts, settings, printer)
            result.append(None)
        except Exception as e:  # PrintError, or a ctypes surprise
            result.append(str(e))

    def poll():
        if result:
            finish(result[0])
            return
        try:
            top.after(50, poll)
        except tk.TclError:  # window closed while printing
            pass

    threading.Thread(target=work, daemon=True).start()
    top.after(50, poll)
    return True


def bind_key_once(widget: tk.Misc, sequence: str, command: Callable[[], None]) -> None:
    """Bind a key so holding it down fires ``command`` once, not on every
    auto-repeat: it fires again only after the key has been released."""
    held = {"down": False}
    key = sequence.strip("<>").split("-")[-1]

    def press(event):
        if held["down"]:
            return "break"
        held["down"] = True
        command()
        return "break"

    def release(event):
        held["down"] = False

    widget.bind(sequence, press)
    widget.bind(f"<KeyRelease-{key}>", release, add="+")


class ReceiptPrintDialog(tk.Toplevel):
    """Preview a ready-made receipt and print it."""

    def __init__(self, parent, receipt_factory: Callable[[int], rp.Receipt], title: str = "Print"):
        super().__init__(parent)
        self.title(title)
        self.configure(bg=BG_DARKEST)
        self.transient(parent.winfo_toplevel())
        self._factory = receipt_factory
        self.settings = rp.load_settings()

        self.preview = ReceiptPreview(self, self.settings["columns"])
        self.preview.pack(side=tk.TOP, fill=tk.Y, expand=True, padx=12, pady=(12, 6))

        bar = tk.Frame(self, bg=BG_DARKEST)
        bar.pack(fill=tk.X, padx=12, pady=(0, 12))
        tk.Label(bar, text="Printer", bg=BG_DARKEST, fg=TEXT_SECONDARY).pack(side=tk.LEFT)
        self.printer = printer_picker(bar, self.settings)
        self.printer.pack(side=tk.LEFT, padx=(6, 0))
        self.status = tk.Label(bar, text="", bg=BG_DARKEST, fg=TEXT_SECONDARY)
        self.status.pack(side=tk.LEFT, padx=10)

        self.print_btn = make_button(bar, text="🖨  Print", command=self._print, bg=ACCENT_DARK,
                                   fg="white", activebackground=ACCENT, activeforeground="white",
                                   relief="flat", padx=14, pady=4, cursor="hand2")
        self.print_btn.pack(side=tk.RIGHT)
        make_button(bar, text="Close", command=self.destroy, bg=BG_RAISED_1, fg=TEXT_PRIMARY,
                  activebackground=BORDER, activeforeground=TEXT_PRIMARY, relief="flat",
                  padx=12, pady=4, cursor="hand2").pack(side=tk.RIGHT, padx=(0, 6))

        self.receipt = receipt_factory(self.settings["columns"])
        self.preview.text.configure(height=max(24, min(44, len(self.receipt.lines) + 3)))   # all of it in view, unless it is long
        self.preview.show(self.receipt.lines)
        bind_key_once(self, "<Return>", self._print)
        self.bind("<Escape>", lambda e: self.destroy())
        self.geometry(f"+{parent.winfo_rootx() + 80}+{max(0, parent.winfo_rooty() + 40)}")
        self.minsize(0, 420)
        self.focus_set()

    def _print(self):
        if print_busy(self):
            return
        printer = self.printer.var.get()
        if not printer:
            self.status.configure(text="Pick a printer first.", fg=ERROR)
            return
        self.settings["printer"] = printer
        rp.save_settings(self.settings)

        def enable():
            if self.winfo_exists():
                self.print_btn.configure(state=tk.NORMAL)

        def done(err):
            if not self.winfo_exists():
                return
            self.after(PRINT_COOLDOWN_MS, enable)
            if err:
                self.status.configure(text=err, fg=ERROR)
            else:
                self.status.configure(text=f"Sent to {printer}", fg=SUCCESS)
        if print_in_background(self, [self.receipt], self.settings, printer, done):
            self.print_btn.configure(state=tk.DISABLED)
            self.status.configure(text="Printing…", fg=TEXT_SECONDARY)
