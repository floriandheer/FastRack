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


def print_in_background(widget: tk.Misc, receipts: List[rp.Receipt], settings: dict,
                        printer: str, on_done: Callable[[Optional[str]], None]) -> None:
    """Spool on a worker thread (the spooler can stall on an offline
    printer) and report back on the Tk thread: on_done(None) or an error."""
    def work():
        try:
            rp.print_receipts(receipts, settings, printer)
            err = None
        except Exception as e:  # PrintError, or a ctypes surprise
            err = str(e)
        widget.after(0, lambda: on_done(err))
    threading.Thread(target=work, daemon=True).start()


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
        self.preview.show(self.receipt.lines)
        self.bind("<Return>", lambda e: self._print())
        self.bind("<Escape>", lambda e: self.destroy())
        self.geometry(f"+{parent.winfo_rootx() + 80}+{max(0, parent.winfo_rooty() + 40)}")
        self.minsize(0, 420)
        self.focus_set()

    def _print(self):
        printer = self.printer.var.get()
        if not printer:
            self.status.configure(text="Pick a printer first.", fg=ERROR)
            return
        self.settings["printer"] = printer
        rp.save_settings(self.settings)
        self.print_btn.configure(state=tk.DISABLED)
        self.status.configure(text="Printing…", fg=TEXT_SECONDARY)

        def done(err):
            if not self.winfo_exists():
                return
            self.print_btn.configure(state=tk.NORMAL)
            if err:
                self.status.configure(text=err, fg=ERROR)
            else:
                self.status.configure(text=f"Sent to {printer}", fg=SUCCESS)
        print_in_background(self, [self.receipt], self.settings, printer, done)
