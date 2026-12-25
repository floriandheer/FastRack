#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PipelineScript_Sandbox_Receipts.py
Author: Florian Dheer
Description: Launcher for the fun receipts in modules/receipts/ - pick one,
see exactly what will come out, and print it on the receipt printer
(Epson TM-T70II). Receipts that change every time (dice button / R) can be
re-rolled before printing. Very long ones (the Grondwet) ask first.

Add a receipt by dropping a module in modules/receipts/ (see its __init__).
"""

import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox
from typing import List, Optional

import receipts
import shared_job
import shared_receipt_printer as rp
from shared_color_button import make_button
from shared_colors import (
    ACCENT, ACCENT_DARK, BG_DARKEST, BG_HOVER, BG_RAISED_1, BORDER, ERROR, SUCCESS,
    TEXT_PRIMARY, TEXT_SECONDARY, WARNING,
)
from shared_open_path import open_path
from shared_logging import get_logger, setup_logging as setup_shared_logging
from shared_window_icon import apply_category_icon
from ui_receipt_preview import (
    PRINT_COOLDOWN_MS, ReceiptPreview, bind_key_once, print_busy, print_in_background,
    printer_picker,
)

logger = get_logger("sandbox_receipts")

_ASK_ABOVE_M = 2.0


def paper_length_m(receipt: rp.Receipt) -> float:
    return rp.paper_length_m([receipt])


class ReceiptLauncher:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Receipts - Receipt Printer")
        root.configure(bg=BG_DARKEST)
        root.geometry("920x720")
        root.minsize(720, 480)

        self.settings = rp.load_settings()
        self.scripts, self.load_errors = receipts.discover()
        self.current: Optional[receipts.ReceiptScript] = None
        self.receipt: Optional[rp.Receipt] = None
        self.rows: List[tk.Frame] = []

        self._build()
        self._fill_list()
        if self.scripts:
            self._select(0)
        self._report_load_errors()

    # ------------------------------------------------------------- layout

    def _build(self):
        left = tk.Frame(self.root, bg=BG_DARKEST)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(12, 6), pady=12)
        tk.Label(left, text="Receipts", bg=BG_DARKEST, fg=TEXT_PRIMARY,
                 font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(0, 8))

        self.list_frame = tk.Frame(left, bg=BG_DARKEST)
        self.list_frame.pack(fill=tk.X)

        tk.Label(left, text="↑/↓ choose   R re-roll   Enter print   O folder   F5 refresh",
                 bg=BG_DARKEST, fg=TEXT_SECONDARY, font=("Segoe UI", 8)).pack(side=tk.BOTTOM, anchor="w")
        tools = tk.Frame(left, bg=BG_DARKEST)
        tools.pack(side=tk.BOTTOM, fill=tk.X, pady=(0, 6))
        for text, command in (("📂  Open folder", self._open_folder), ("🔄  Refresh", self._refresh)):
            make_button(tools, text=text, command=command, bg=BG_RAISED_1, fg=TEXT_PRIMARY,
                        activebackground=BORDER, activeforeground=TEXT_PRIMARY, relief="flat",
                        padx=12, pady=4, cursor="hand2").pack(side=tk.LEFT, fill=tk.X,
                                                              expand=True, padx=(0, 3))
        self._build_right()

    def _fill_list(self):
        """(Re)draw the receipt rows from self.scripts."""
        for child in self.list_frame.winfo_children():
            child.destroy()
        self.rows = []
        left = self.list_frame
        for i, script in enumerate(self.scripts):
            row = tk.Frame(left, bg=BG_RAISED_1, cursor="hand2", width=300, height=58)
            row.pack_propagate(False)
            row.pack(fill=tk.X, pady=3)
            title = tk.Label(row, text=f"{script.icon}  {script.name}", bg=BG_RAISED_1,
                             fg=TEXT_PRIMARY, font=("Segoe UI", 11, "bold"), anchor="w")
            title.pack(fill=tk.X, padx=10, pady=(7, 0))
            desc = tk.Label(row, text=script.description, bg=BG_RAISED_1, fg=TEXT_SECONDARY,
                            font=("Segoe UI", 8), anchor="w")
            desc.pack(fill=tk.X, padx=10)
            for w in (row, title, desc):
                w.bind("<Button-1>", lambda e, i=i: self._select(i))
            self.rows.append(row)

        if not self.scripts:
            tk.Label(left, text="No receipts in modules/receipts/", bg=BG_DARKEST,
                     fg=TEXT_SECONDARY).pack(anchor="w")

    def _build_right(self):
        right = tk.Frame(self.root, bg=BG_DARKEST)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 12), pady=12)

        self.preview = ReceiptPreview(right, self.settings["columns"])
        self.preview.pack(side=tk.TOP, fill=tk.Y, expand=True, anchor="w")

        bar = tk.Frame(right, bg=BG_DARKEST)
        bar.pack(side=tk.TOP, fill=tk.X, pady=(8, 0))
        tk.Label(bar, text="Printer", bg=BG_DARKEST, fg=TEXT_SECONDARY).pack(side=tk.LEFT)
        self.printer = printer_picker(bar, self.settings)
        self.printer.pack(side=tk.LEFT, padx=(6, 10))
        self.upside_down = tk.BooleanVar(value=bool(self.settings.get("upside_down", True)))
        tk.Checkbutton(bar, text="Upside down", variable=self.upside_down,
                       command=self._flip_changed, bg=BG_DARKEST, fg=TEXT_SECONDARY,
                       selectcolor=BG_RAISED_1, activebackground=BG_DARKEST,
                       activeforeground=TEXT_PRIMARY, highlightthickness=0,
                       cursor="hand2").pack(side=tk.LEFT)

        self.print_btn = make_button(bar, text="🖨  Print", command=self._print, bg=ACCENT_DARK,
                                     fg="white", activebackground=ACCENT, activeforeground="white",
                                     relief="flat", padx=14, pady=4, cursor="hand2")
        self.print_btn.pack(side=tk.RIGHT)
        self.reroll_btn = make_button(bar, text="🎲  Re-roll", command=self._rebuild,
                                      bg=BG_RAISED_1, fg=TEXT_PRIMARY, activebackground=BORDER,
                                      activeforeground=TEXT_PRIMARY, relief="flat", padx=12,
                                      pady=4, cursor="hand2")
        self.reroll_btn.pack(side=tk.RIGHT, padx=(0, 6))

        self.status = tk.Label(right, text="", bg=BG_DARKEST, fg=TEXT_SECONDARY, anchor="w")
        self.status.pack(side=tk.TOP, fill=tk.X, pady=(6, 0))

        self.root.bind("<Up>", lambda e: self._move(-1))
        self.root.bind("<Down>", lambda e: self._move(1))
        bind_key_once(self.root, "<Return>", self._print)
        self.root.bind("<Key-r>", lambda e: self._rebuild())
        self.root.bind("<Key-o>", lambda e: self._open_folder())
        self.root.bind("<F5>", lambda e: self._refresh())
        self.root.bind("<Escape>", lambda e: self.root.destroy())

    # ------------------------------------------------------------- actions

    def _move(self, step: int):
        if self.scripts and self.current:
            i = self.scripts.index(self.current)
            self._select((i + step) % len(self.scripts))

    def _select(self, index: int):
        self.current = self.scripts[index]
        for i, row in enumerate(self.rows):
            bg = BG_HOVER if i == index else BG_RAISED_1
            row.configure(bg=bg, highlightthickness=1 if i == index else 0,
                          highlightbackground=ACCENT)
            for child in row.winfo_children():
                child.configure(bg=bg)
        if self.current.reroll:
            self.reroll_btn.pack(side=tk.RIGHT, padx=(0, 6))
        else:
            self.reroll_btn.pack_forget()
        self._rebuild()

    def _rebuild(self):
        if not self.current:
            return
        try:
            self.receipt = self.current.build(self.settings["columns"])
        except Exception as e:
            logger.exception(f"Building {self.current.key} failed")
            self.receipt = None
            self.preview.show([], f"Could not build this receipt:\n{e}")
            self._set_status(str(e), ERROR)
            return
        self.preview.show(self.receipt.lines)
        length = paper_length_m(self.receipt)
        self._set_status(f"{len(self.receipt.lines)} lines  ·  about {rp.length_words(length)} of paper")

    def _refresh(self):
        """Re-scan modules/receipts/ and reload every receipt, so new files
        and edits show up without restarting. Keeps the selected receipt."""
        keep = self.current.key if self.current else None
        self.scripts, self.load_errors = receipts.discover(reload=True)
        self.current = None
        self.receipt = None
        self._fill_list()
        if not self.scripts:
            self.preview.show([], "No receipts in modules/receipts/.")
            self._report_load_errors()
            return
        keys = [s.key for s in self.scripts]
        self._select(keys.index(keep) if keep in keys else 0)
        if not self._report_load_errors():
            n = len(self.scripts)
            self._set_status(f"Refreshed: {n} receipt{'s' if n != 1 else ''}  ·  "
                             + self.status.cget("text"), SUCCESS)

    def _report_load_errors(self) -> bool:
        for err in self.load_errors:
            logger.error(f"Could not load receipt {err}")
        if self.load_errors:
            self._set_status("Could not load " + " | ".join(self.load_errors), ERROR)
        return bool(self.load_errors)

    def _flip_changed(self):
        """Saved for every receipt tool (Print Notes uses the same setting)."""
        self.settings["upside_down"] = self.upside_down.get()
        rp.save_settings(self.settings)
        self._set_status("Prints flipped so they read right way up from the front"
                         if self.upside_down.get() else "Prints in the printer's normal direction")

    def _open_folder(self):
        """Open modules/receipts/ in Explorer: one .py per receipt lives there."""
        folder = str(Path(receipts.__file__).parent)
        if not open_path(folder):
            self._set_status(f"Could not open {folder}", ERROR)

    def _set_status(self, text, color=TEXT_SECONDARY):
        self.status.configure(text=text, fg=color)

    def _print(self):
        if not self.receipt or print_busy(self.root):
            return
        printer = self.printer.var.get()
        if not printer:
            self._set_status("Pick the receipt printer in the Printer list.", WARNING)
            return
        length = paper_length_m(self.receipt)
        if length > _ASK_ABOVE_M and not messagebox.askyesno(
                "Long receipt",
                f"'{self.receipt.title}' is about {length:.0f} m of paper.\n\n"
                "Make sure the roll is full enough. Print it?", parent=self.root):
            return
        self.settings["printer"] = printer
        rp.save_settings(self.settings)
        receipt = self.receipt

        def done(err):
            # Stays disabled through the cooldown, so a second click can't reprint.
            self.root.after(PRINT_COOLDOWN_MS, lambda: self.print_btn.configure(state=tk.NORMAL))
            if err:
                logger.error(f"Print failed: {err}")
                self._set_status(f"Print failed: {err}", ERROR)
            else:
                logger.info(f"Printed {receipt.title} on {printer}")
                self._set_status(f"Sent {receipt.title} to {printer}", SUCCESS)
        # One receipt per job: always cut at the end.
        if print_in_background(self.root, [receipt], dict(self.settings, cut_between=True),
                               printer, done):
            self.print_btn.configure(state=tk.DISABLED)
            self._set_status(f"Printing {receipt.title} on {printer}…")


def run_order(title: str, lines: list, printer: str) -> int:
    """Prints exactly what the page in FastRack showed (qml_hub/paper_tools.py): building it again could give another one."""
    settings = dict(rp.load_settings(), cut_between=True)
    return rp.print_job([rp.Receipt(title, [rp.Line(**line) for line in lines])], settings, printer)


def main() -> int:
    setup_shared_logging("sandbox_receipts")
    order = shared_job.order()
    if order is not None:
        return run_order(**order)
    root = tk.Tk()
    apply_category_icon(root)
    ReceiptLauncher(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
