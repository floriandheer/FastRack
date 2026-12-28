#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PipelineScript_Photo_ImportFromCard.py
Author: Florian Dheer
Description: Import the pictures on a camera card (e.g. the Nikon's SD card)
into an existing photo project: JPGs go in the project folder, RAW files
(.NEF) in its RAW subfolder. Shots that are already in the project are
skipped, so the same card can be imported again after shooting more.
Optionally the pictures are deleted from the card once they're copied.

Usage:
    PipelineScript_Photo_ImportFromCard.py <project_folder>
"""

import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import shared_job
from shared_logging import get_logger, setup_logging as setup_shared_logging
from shared_photo_import import (
    RAW_FOLDER_NAME, find_card_dcim, import_with_progress_window, load_delete_from_card,
    group_shots, plan_import, run_import, save_delete_from_card,
)
from shared_window_icon import apply_category_icon

logger = get_logger("photo_import_card")

TITLE = "Import from card"
DEFAULT_SD_PATH = r"G:\DCIM"


class ImportFromCardDialog:
    def __init__(self, root, project_dir):
        self.root = root
        self.project_dir = project_dir
        self.plan = None

        root.title(TITLE)
        root.resizable(False, False)

        frame = ttk.Frame(root, padding=15)
        frame.grid(sticky="nsew")
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="Project:").grid(row=0, column=0, sticky="w")
        ttk.Label(frame, text=os.path.basename(project_dir.rstrip("\\/")),
                  font=("Segoe UI", 10, "bold")).grid(row=0, column=1, columnspan=2, sticky="w")

        ttk.Label(frame, text="Card:").grid(row=1, column=0, sticky="w", pady=(10, 0))
        self.source_var = tk.StringVar(value=find_card_dcim(DEFAULT_SD_PATH) or "")
        entry = ttk.Entry(frame, textvariable=self.source_var, width=45)
        entry.grid(row=1, column=1, sticky="ew", padx=5, pady=(10, 0))
        ttk.Button(frame, text="Browse...", command=self.browse).grid(row=1, column=2, pady=(10, 0))

        self.summary_var = tk.StringVar()
        ttk.Label(frame, textvariable=self.summary_var, justify=tk.LEFT,
                  font=("Consolas", 9)).grid(row=2, column=0, columnspan=3, sticky="w", pady=15)

        self.delete_var = tk.BooleanVar(value=load_delete_from_card())
        ttk.Checkbutton(frame, text="Delete pictures from the card after copying",
                        variable=self.delete_var).grid(row=3, column=0, columnspan=3,
                                                       sticky="w", pady=(0, 15))

        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, columnspan=3, sticky="e")
        ttk.Button(buttons, text="Cancel", command=root.destroy).pack(side=tk.RIGHT)
        self.import_btn = ttk.Button(buttons, text="Import", command=self.do_import)
        self.import_btn.pack(side=tk.RIGHT, padx=(0, 5))

        self.source_var.trace_add("write", lambda *a: self.refresh())
        self.delete_var.trace_add("write", lambda *a: self.refresh())
        root.bind("<Return>", lambda e: self.do_import())
        root.bind("<Escape>", lambda e: root.destroy())
        self.refresh()
        self.import_btn.focus_set()

    def browse(self):
        folder = filedialog.askdirectory(parent=self.root, title="Select the card's DCIM folder",
                                         initialdir=self.source_var.get() or None)
        if folder:
            self.source_var.set(os.path.normpath(folder))

    def refresh(self):
        source = self.source_var.get().strip()
        self.plan = None
        if not source:
            self.summary_var.set("No camera card found.\nInsert the card or browse to its DCIM folder.")
        elif not os.path.isdir(source):
            self.summary_var.set(f"Folder not found:\n{source}")
        else:
            self.plan = plan_import(source, self.project_dir)
            self.summary_var.set(self.plan.summary(self.delete_var.get()))
        self.import_btn.config(state=tk.NORMAL if self._has_work() else tk.DISABLED)

    def _has_work(self):
        # With delete on, a card that's already fully imported can still be cleared.
        return self.plan is not None and bool(
            self.plan.copies or (self.delete_var.get() and self.plan.in_project))

    def do_import(self):
        if not self._has_work():
            return
        plan = self.plan
        delete = self.delete_var.get()
        save_delete_from_card(delete)
        logger.info(f"Importing {len(plan.copies)} file(s) from {plan.source} into {self.project_dir}"
                    f"{' (deleting from card)' if delete else ''}")
        result = import_with_progress_window(self.root, plan, delete_from_card=delete)
        logger.info(f"Imported {result.copied} file(s), deleted {result.deleted} from card, "
                    f"{len(result.errors)} error(s)")
        if result.errors:
            messagebox.showwarning(
                TITLE, result.summary() + "\n\n" + "\n".join(result.errors[:10]),
                parent=self.root,
            )
        else:
            lines = [f"Imported {plan.root_count} picture/video file(s) and "
                     f"{plan.raw_count} RAW file(s) (in {RAW_FOLDER_NAME}\\)."]
            messagebox.showinfo(TITLE, "\n".join(lines + result.card_lines()), parent=self.root)
        self.root.destroy()


def run_order(project_dir, wanted):
    """Without a window: what was chosen on its page in FastRack, or everything on the card (files is None) for a new project.
    What is in the project by now is skipped."""
    shared_job.on_stop(seconds=120)         # after the file it is on: that can be a long video
    if not os.path.isdir(wanted["source"]):
        shared_job.problem(f"There is no card at {wanted['source']}. Put it in, then import once more." if wanted["source"]
                           else "No camera card found. Put it in, then import once more.")
        return 1
    plan = plan_import(wanted["source"], project_dir)
    if wanted["files"] is not None:
        chosen = set(wanted["files"])
        plan.copies = [(src, dest) for src, dest in plan.copies if src in chosen]
    elif not plan.copies and not plan.in_project:
        shared_job.result(f"There are no pictures in {wanted['source']}", attention=True)
        return 0
    shots = len(group_shots(src for src, _dest in plan.copies))
    logger.info(f"Importing {len(plan.copies)} file(s) from {plan.source} into {project_dir}"
                f"{' (deleting from card)' if wanted['delete'] else ''}")
    try:
        done = run_import(plan, lambda i, total, name: (shared_job.progress(i - 1, total), print(name)), wanted["delete"])
    except shared_job.Stopped:
        return 1
    for line in done.errors:
        logger.warning(line)
    said = [f"{shared_job.many(shots, 'shot')} imported ({shared_job.many(done.copied, 'file')})" if done.copied else "Nothing copied"]
    if done.deleted:
        said.append(f"{shared_job.many(done.deleted, 'file')} deleted from the card")
    if done.protected:
        said.append(f"{shared_job.many(done.protected, 'protected file')} left on the card")
    if done.write_protected:
        said.append("The card is locked, so everything is still on it")
    if done.errors:
        said.append(f"{shared_job.many(len(done.errors), 'file')} went wrong: {done.errors[0]}")
    shared_job.result(". ".join(said), attention=bool(done.errors or done.write_protected))
    return 0


def main():
    setup_shared_logging("photo_import_card")
    wanted = shared_job.order()
    if len(sys.argv) < 2 or not os.path.isdir(sys.argv[1]):
        logger.error("Usage: PipelineScript_Photo_ImportFromCard.py <project_folder>")
        sys.exit(1)
    if wanted is not None:
        sys.exit(run_order(os.path.normpath(sys.argv[1]), wanted))

    root = tk.Tk()
    apply_category_icon(root, "Photo")
    ImportFromCardDialog(root, os.path.normpath(sys.argv[1]))
    root.mainloop()


if __name__ == "__main__":
    main()
