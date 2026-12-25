#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PipelineScript_Data_PrintNotes.py
Author: Florian Dheer
Description: Pick one or more notes from the Obsidian vault and print them on
the receipt printer (Epson TM-T70II). Made for to-do lists: lists and tasks
print the way Obsidian shows them (bullets, renumbered lists, checkboxes),
finished tasks can be left off, and each note is cut separately.

Click a note (or Space) to tick it, click a folder to tick everything in it.
"Recent" lists the last-edited notes, so today's to-do list is one click away.
"""

import os
import re
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from typing import Dict, List

import shared_job
import shared_receipt_printer as rp
from shared_colors import (
    ACCENT, ACCENT_DARK, BG_DARKEST, BG_HOVER, BG_RAISED_1, BG_RAISED_2, BORDER,
    ERROR, SUCCESS, TEXT_PRIMARY, TEXT_SECONDARY, WARNING,
)
from shared_color_button import make_button
from shared_logging import get_logger, setup_logging as setup_shared_logging
from shared_window_icon import apply_category_icon
from ui_receipt_preview import (
    PRINT_COOLDOWN_MS, ReceiptPreview, bind_key_once, print_busy, print_in_background,
    printer_picker,
)

logger = get_logger("data_print_notes")

RECENT_COUNT = 12
_UNCHECKED, _CHECKED, _PARTIAL = "☐", "☑", "◩"


def _natural_key(text: str):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", text)]


class PrintNotesApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Print Notes - Receipt Printer")
        root.configure(bg=BG_DARKEST)
        root.geometry("1000x700")
        root.minsize(760, 480)

        self.settings = rp.load_settings()
        self.vault = rp.default_vault(self.settings)
        self.checked: List[Path] = []          # in tick order = print order
        self.item_path: Dict[str, Path] = {}   # tree item -> note
        self.items_for: Dict[Path, List[str]] = {}
        self.folder_label: Dict[str, str] = {}
        self.tasks: Dict[Path, Dict[str, int]] = {}
        self.notes: List[Path] = []

        self._style()
        self._build()
        self._load_vault()

    # ------------------------------------------------------------- layout

    def _style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Notes.Treeview", background=BG_RAISED_1, fieldbackground=BG_RAISED_1,
                        foreground=TEXT_PRIMARY, bordercolor=BORDER, rowheight=24,
                        font=("Segoe UI", 10))
        style.map("Notes.Treeview", background=[("selected", BG_HOVER)],
                  foreground=[("selected", TEXT_PRIMARY)])
        style.configure("Notes.Treeview.Heading", background=BG_RAISED_2, foreground=TEXT_SECONDARY,
                        relief="flat")
        style.configure("TCheckbutton", background=BG_DARKEST, foreground=TEXT_PRIMARY)
        style.map("TCheckbutton", background=[("active", BG_DARKEST)])
        style.configure("TCombobox", fieldbackground=BG_RAISED_1, background=BG_RAISED_2,
                        foreground=TEXT_PRIMARY, arrowcolor=TEXT_PRIMARY)
        style.map("TCombobox", fieldbackground=[("readonly", BG_RAISED_1)],
                  foreground=[("readonly", TEXT_PRIMARY)])

    def _button(self, parent, text, command, primary=False):
        bg = ACCENT_DARK if primary else BG_RAISED_2
        return make_button(parent, text=text, command=command, bg=bg, fg="white" if primary else TEXT_PRIMARY,
                         activebackground=ACCENT if primary else BG_HOVER,
                         activeforeground="white" if primary else TEXT_PRIMARY,
                         disabledforeground=TEXT_SECONDARY, relief="flat", padx=12, pady=4,
                         cursor="hand2", font=("Segoe UI", 10, "bold" if primary else "normal"))

    def _build(self):
        top = tk.Frame(self.root, bg=BG_DARKEST)
        top.pack(fill=tk.X, padx=12, pady=(12, 6))
        tk.Label(top, text="Vault", bg=BG_DARKEST, fg=TEXT_SECONDARY,
                 font=("Segoe UI", 9)).pack(side=tk.LEFT)
        self.vault_label = tk.Label(top, text="", bg=BG_DARKEST, fg=ACCENT, cursor="hand2",
                                    font=("Segoe UI", 9))
        self.vault_label.pack(side=tk.LEFT, padx=(6, 0))
        self.vault_label.bind("<Button-1>", lambda e: self._choose_vault())
        self._button(top, "↻ Reload", self._load_vault).pack(side=tk.RIGHT)

        body = tk.PanedWindow(self.root, orient=tk.HORIZONTAL, bg=BG_DARKEST, sashwidth=6,
                              borderwidth=0)
        body.pack(fill=tk.BOTH, expand=True, padx=12)

        # Left: filter + tree
        left = tk.Frame(body, bg=BG_DARKEST)
        filt = tk.Frame(left, bg=BG_DARKEST)
        filt.pack(fill=tk.X, pady=(0, 6))
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *a: self._fill_tree())
        search = tk.Entry(filt, textvariable=self.search_var, bg=BG_RAISED_1, fg=TEXT_PRIMARY,
                          insertbackground=TEXT_PRIMARY, relief="flat", font=("Segoe UI", 10),
                          highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT)
        search.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=3)
        search.bind("<Escape>", lambda e: self.search_var.set(""))
        self.todo_only = tk.BooleanVar(value=False)
        ttk.Checkbutton(filt, text="Only to-do notes", variable=self.todo_only,
                        command=self._fill_tree).pack(side=tk.LEFT, padx=(8, 0))

        tree_frame = tk.Frame(left, bg=BG_DARKEST)
        tree_frame.pack(fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(tree_frame, style="Notes.Treeview", columns=("tasks",),
                                 selectmode="browse")
        self.tree.heading("#0", text="Note", anchor="w")
        self.tree.heading("tasks", text="Open to-dos", anchor="e")
        self.tree.column("tasks", width=90, anchor="e", stretch=False)
        sb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.LEFT, fill=tk.Y)
        self.tree.tag_configure("folder", foreground=TEXT_SECONDARY, font=("Segoe UI", 10, "bold"))
        self.tree.tag_configure("checked", foreground=ACCENT)
        self.tree.bind("<ButtonRelease-1>", self._on_click)
        self.tree.bind("<space>", lambda e: self._toggle(self.tree.focus()))
        bind_key_once(self.tree, "<Return>", self._print)
        search.bind("<Down>", lambda e: (self.tree.focus_set(), self._focus_first()))
        body.add(left, minsize=320, stretch="always")

        # Right: receipt preview
        right = tk.Frame(body, bg=BG_DARKEST)
        self.preview = ReceiptPreview(right, self.settings["columns"])
        self.preview.pack(fill=tk.Y, expand=True, anchor="n")
        body.add(right, minsize=300, stretch="never")

        # Bottom: options + print
        bottom = tk.Frame(self.root, bg=BG_DARKEST)
        bottom.pack(fill=tk.X, padx=12, pady=10)
        self.hide_done = tk.BooleanVar(value=self.settings["hide_done"])
        self.cut_between = tk.BooleanVar(value=self.settings["cut_between"])
        ttk.Checkbutton(bottom, text="Skip finished tasks", variable=self.hide_done,
                        command=self._options_changed).pack(side=tk.LEFT)
        ttk.Checkbutton(bottom, text="Cut between notes", variable=self.cut_between,
                        command=self._options_changed).pack(side=tk.LEFT, padx=(12, 0))
        tk.Label(bottom, text="Printer", bg=BG_DARKEST, fg=TEXT_SECONDARY).pack(side=tk.LEFT, padx=(16, 4))
        self.printer = printer_picker(bottom, self.settings)
        self.printer.pack(side=tk.LEFT)

        self.print_btn = self._button(bottom, "🖨  Print", self._print, primary=True)
        self.print_btn.pack(side=tk.RIGHT)
        self._button(bottom, "Clear", self._clear).pack(side=tk.RIGHT, padx=(0, 6))
        self.status = tk.Label(self.root, text="", bg=BG_DARKEST, fg=TEXT_SECONDARY, anchor="w",
                               font=("Segoe UI", 9))
        self.status.pack(fill=tk.X, padx=12, pady=(0, 8))

        bind_key_once(self.root, "<Control-p>", self._print)
        self.root.bind("<Control-f>", lambda e: (search.focus_set(), search.select_range(0, tk.END)))
        search.focus_set()

    # ------------------------------------------------------------- vault

    def _choose_vault(self):
        chosen = filedialog.askdirectory(title="Choose your Obsidian vault",
                                         initialdir=str(self.vault or Path.home()))
        if chosen:
            self.vault = Path(chosen)
            self.settings["vault"] = str(self.vault)
            rp.save_settings(self.settings)
            self.checked.clear()
            self._load_vault()

    def _load_vault(self):
        if not self.vault or not self.vault.is_dir():
            self.vault_label.configure(text="No vault found - click to choose one")
            self.notes = []
            self._fill_tree()
            return
        self.vault_label.configure(text=str(self.vault))
        self.notes = rp.vault_notes(self.vault)
        self.tasks = {}
        for note in self.notes:
            try:
                self.tasks[note] = rp.count_tasks(note.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                self.tasks[note] = {"open": 0, "done": 0}
        self.checked = [p for p in self.checked if p in self.tasks]
        self._fill_tree()
        self._set_status(f"{len(self.notes)} notes in the vault.")

    # ------------------------------------------------------------- tree

    def _matches(self, note: Path, needle: str) -> bool:
        if self.todo_only.get() and not sum(self.tasks.get(note, {}).values()):
            return False
        if not needle:
            return True
        rel = str(note.relative_to(self.vault)).lower()
        return all(word in rel for word in needle.split())

    def _note_row(self, parent: str, note: Path, label: str) -> None:
        counts = self.tasks.get(note, {"open": 0, "done": 0})
        tasks = str(counts["open"]) if counts["open"] else ("✓" if counts["done"] else "")
        on = note in self.checked
        item = self.tree.insert(parent, tk.END, text=f"{_CHECKED if on else _UNCHECKED}  {label}",
                                values=(tasks,), tags=("checked",) if on else ())
        self.item_path[item] = note
        self.items_for.setdefault(note, []).append(item)

    def _fill_tree(self):
        self.tree.delete(*self.tree.get_children())
        self.item_path.clear()
        self.items_for.clear()
        self.folder_label = {}
        if not self.vault:
            return
        needle = self.search_var.get().strip().lower()
        shown = [n for n in self.notes if self._matches(n, needle)]

        recent = sorted(shown, key=lambda p: p.stat().st_mtime if p.exists() else 0,
                        reverse=True)[:RECENT_COUNT]
        if recent and not needle:
            rec = self.tree.insert("", tk.END, open=True, tags=("folder",))
            self.folder_label[rec] = f"Recent ({len(recent)})"
            for note in recent:
                rel_dir = note.parent.relative_to(self.vault)
                where = "" if str(rel_dir) == "." else f"   ·  {rel_dir.as_posix()}"
                self._note_row(rec, note, note.stem + where)

        folders: Dict[Path, str] = {Path("."): ""}

        def folder_item(rel: Path) -> str:
            if rel in folders:
                return folders[rel]
            parent = folder_item(rel.parent)
            folders[rel] = self.tree.insert(parent, tk.END, open=bool(needle), tags=("folder",))
            self.folder_label[folders[rel]] = f"{rel.name}/"
            return folders[rel]

        def sort_key(p: Path):
            rel = p.relative_to(self.vault)
            # Folders first at each level, then notes, both in natural order.
            return [(0, _natural_key(part)) for part in rel.parts[:-1]] + [(1, _natural_key(rel.stem))]

        for note in sorted(shown, key=sort_key):
            self._note_row(folder_item(note.parent.relative_to(self.vault)), note, note.stem)
        self._refresh_folders()
        self._update_preview()

    def _notes_under(self, item: str) -> List[Path]:
        if item in self.item_path:
            return [self.item_path[item]]
        out = []
        for child in self.tree.get_children(item):
            out.extend(self._notes_under(child))
        return out

    def _refresh_folders(self, item: str = ""):
        """Folder rows show how many of their notes are ticked."""
        for child in self.tree.get_children(item):
            if child in self.item_path:
                continue
            self._refresh_folders(child)
            notes = self._notes_under(child)
            n_on = sum(1 for n in notes if n in self.checked)
            mark = _CHECKED if notes and n_on == len(notes) else _PARTIAL if n_on else " "
            self.tree.item(child, text=f"{mark}  {self.folder_label[child]}",
                           values=(f"{n_on}/{len(notes)}" if n_on else "",),
                           tags=("folder", "checked") if n_on else ("folder",))

    def _on_click(self, event):
        if self.tree.identify_region(event.x, event.y) not in ("tree", "cell"):
            return
        item = self.tree.identify_row(event.y)
        if not item:
            return
        # Clicking a folder's expander arrow only opens/closes it.
        if item not in self.item_path and self.tree.identify_element(event.x, event.y).endswith("indicator"):
            return
        self._toggle(item)

    def _toggle(self, item: str):
        if not item:
            return
        notes = self._notes_under(item)
        if not notes:
            return
        turn_on = not all(n in self.checked for n in notes)
        for note in notes:
            if turn_on and note not in self.checked:
                self.checked.append(note)
            elif not turn_on and note in self.checked:
                self.checked.remove(note)
        for note in notes:
            for it in self.items_for.get(note, []):
                text = self.tree.item(it, "text")
                on = note in self.checked
                self.tree.item(it, text=f"{_CHECKED if on else _UNCHECKED}{text[1:]}",
                               tags=("checked",) if on else ())
        self._refresh_folders()
        self._update_preview()

    def _focus_first(self):
        kids = self.tree.get_children()
        if kids:
            self.tree.focus(kids[0])
            self.tree.selection_set(kids[0])

    def _clear(self):
        self.checked.clear()
        self._fill_tree()

    # ------------------------------------------------------------- output

    def _options_changed(self):
        self.settings["hide_done"] = self.hide_done.get()
        self.settings["cut_between"] = self.cut_between.get()
        rp.save_settings(self.settings)
        self._update_preview()

    def _receipts(self) -> List[rp.Receipt]:
        out = []
        for note in self.checked:
            try:
                out.append(rp.note_receipt(note, self.vault, self.settings["columns"],
                                           self.hide_done.get()))
            except OSError as e:
                logger.error(f"Could not read {note}: {e}")
        return out

    def _update_preview(self):
        receipts = self._receipts()
        lines = rp.preview(receipts, self.settings["columns"], self.cut_between.get())
        self.preview.show(lines, "Tick notes on the left to preview them here.")
        n = len(receipts)
        self.print_btn.configure(text=f"🖨  Print {n} note{'s' if n != 1 else ''}" if n else "🖨  Print",
                                 state=tk.NORMAL if n else tk.DISABLED)

    def _set_status(self, text, color=TEXT_SECONDARY):
        self.status.configure(text=text, fg=color)

    def _print(self):
        if print_busy(self.root):
            return
        receipts = self._receipts()
        if not receipts:
            self._set_status("Tick at least one note first.", WARNING)
            return
        printer = self.printer.var.get()
        if not printer:
            self._set_status("Pick the receipt printer in the Printer list.", WARNING)
            return
        self.settings["printer"] = printer
        rp.save_settings(self.settings)

        def done(err):
            # Stays disabled through the cooldown, so a second click can't reprint.
            self.root.after(PRINT_COOLDOWN_MS, lambda: self.print_btn.configure(state=tk.NORMAL))
            if err:
                logger.error(f"Print failed: {err}")
                self._set_status(f"Print failed: {err}", ERROR)
            else:
                names = ", ".join(r.title for r in receipts)
                logger.info(f"Printed on {printer}: {names}")
                self._set_status(f"Sent to {printer}: {names}", SUCCESS)
        if print_in_background(self.root, receipts, self.settings, printer, done):
            self.print_btn.configure(state=tk.DISABLED)
            self._set_status(f"Printing {len(receipts)} note(s) on {printer}…")


def run_order(notes: List[str], vault: str, printer: str) -> int:
    """Prints these notes, chosen on the page in FastRack (qml_hub/paper_tools.py)."""
    settings, out, gone = rp.load_settings(), [], []
    for note in notes:
        try:
            out.append(rp.note_receipt(Path(note), Path(vault), settings["columns"], settings["hide_done"]))
        except OSError as e:
            logger.error(f"Could not read {note}: {e}")
            gone.append(Path(note).stem)
    if gone:
        shared_job.problem(f"Nothing is printed. This can't be read: {', '.join(gone)}")
        return 1
    return rp.print_job(out, settings, printer)


def main() -> int:
    setup_shared_logging("data_print_notes")
    root = tk.Tk()
    apply_category_icon(root)
    PrintNotesApp(root)
    root.mainloop()
    return 0


# ------------------------------------------------------------- command line
# Headless printing, used by the "FastRack Receipt Printer" Obsidian plugin:
#   python PipelineScript_Data_PrintNotes.py --print NOTE.md [NOTE2.md ...]
#   ... --print NOTE.md --stdin     (print the text on stdin, titled after NOTE)
# Printer, paper width, cut and skip-done come from the same settings as the
# window; --printer / --show-done / --hide-done override them for one run.

def cli(argv: List[str]) -> int:
    import argparse
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="PipelineScript_Data_PrintNotes",
                                 description="Print Obsidian notes on the receipt printer.")
    ap.add_argument("--print", dest="notes", nargs="+", metavar="NOTE", required=True,
                    help="note(s) to print, one receipt each")
    ap.add_argument("--stdin", action="store_true",
                    help="read the note text from stdin (UTF-8) instead of the file")
    ap.add_argument("--vault", help="vault folder, for the folder line under the title")
    ap.add_argument("--printer", help="printer name (default: the one FastRack uses)")
    done = ap.add_mutually_exclusive_group()
    done.add_argument("--hide-done", dest="hide_done", action="store_true", default=None)
    done.add_argument("--show-done", dest="hide_done", action="store_false")
    ap.add_argument("--preview", action="store_true",
                    help="write the receipt as text to stdout instead of printing")
    args = ap.parse_args(argv)
    if args.stdin and len(args.notes) != 1:
        ap.error("--stdin takes exactly one --print note")

    settings = rp.load_settings()
    hide_done = settings["hide_done"] if args.hide_done is None else args.hide_done
    vault = Path(args.vault) if args.vault else rp.default_vault(settings)
    stdin_text = sys.stdin.buffer.read().decode("utf-8", errors="replace") if args.stdin else None

    receipts = []
    for note in args.notes:
        try:
            receipts.append(rp.note_receipt(Path(note), vault, settings["columns"], hide_done,
                                            text=stdin_text))
        except OSError as e:
            print(f"Could not read {note}: {e}", file=sys.stderr)
            return 2

    if args.preview:
        for line in rp.preview(receipts, settings["columns"], settings["cut_between"]):
            print(line.text)
        return 0
    try:
        printer = rp.print_receipts(receipts, settings, args.printer)
    except Exception as e:  # PrintError, or a ctypes surprise
        print(f"Print failed: {e}", file=sys.stderr)
        return 1
    print(f"Sent to {printer}: {', '.join(r.title for r in receipts)}")
    return 0


if __name__ == "__main__":
    order = shared_job.order()
    if order is not None:
        setup_shared_logging("data_print_notes")
        sys.exit(run_order(**order))
    sys.exit(cli(sys.argv[1:]) if len(sys.argv) > 1 else main())
