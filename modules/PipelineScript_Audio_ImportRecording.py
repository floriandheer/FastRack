#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PipelineScript_Audio_ImportRecording.py
Author: Florian Dheer
Description: Move a DJ recording from <Audio>/_REC into a DJ project - a new
one (<date>_DJ_<Name>, made from the DJ folder template) or an existing one -
and, for a web-ready set, publish it to HYPHEN-V in the same step.

Where it goes in the project (shared_recordings):
    mp3 / m4a           -> _publish/            (what HYPHEN-V publishes)
    wav / aiff / flac   -> 02_Recordings/<date>/ (the master)
    a session folder    -> 02_Recordings/<date>/<folder>/
It is moved, not copied (same drive: a rename), with its Ableton .asd file.

Usage:
    PipelineScript_Audio_ImportRecording.py [dj_project_folder]
"""

import argparse
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).parent))

import shared_channels as ch
import shared_job
import shared_recordings as sr
from shared_color_button import make_button
from shared_colors import (
    ACCENT_DARK, BG_DARKEST, BG_HOVER, BG_RAISED_1, BG_RAISED_2, BORDER,
    ERROR, SUCCESS, TEXT_PRIMARY, TEXT_SECONDARY, WARNING,
)
from shared_logging import get_logger, setup_logging as setup_shared_logging
from shared_open_path import open_path
from shared_project_db import ProjectDatabase
from shared_window_icon import apply_category_icon

logger = get_logger("audio_import_recording")

KIND_LABELS = {"web": "Set (web-ready)", "master": "Master (lossless)", "session": "Session folder"}
NEW, EXISTING = "new", "existing"


def audio_root() -> Path:
    from rack_settings import get_rack_settings
    return Path(get_rack_settings().get_work_path("Audio"))


class ImportRecordingApp:
    def __init__(self, root: tk.Tk, project_folder: Optional[str] = None,
                 audio: Optional[Path] = None, projects: Optional[List[Dict]] = None):
        self.root = root
        root.title("Import recording")
        root.configure(bg=BG_DARKEST)
        root.geometry("900x620")
        root.minsize(720, 480)

        self.audio = audio or audio_root()
        self.rec = sr.rec_folder(self.audio)
        self.recordings: Dict[str, sr.Recording] = {}
        self.target_mode = tk.StringVar(value=EXISTING if project_folder else NEW)
        self.date_var = tk.StringVar()
        self.name_var = tk.StringVar()
        self.existing_var = tk.StringVar()
        self.publish_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar()

        self.projects = self._dj_projects(projects)
        if project_folder:
            folder = Path(project_folder)
            if folder.name not in self.projects:
                self.projects[folder.name] = folder
            self.existing_var.set(folder.name)
        elif self.projects:
            self.existing_var.set(next(iter(self.projects)))

        self._style()
        self._build()
        for var in (self.target_mode, self.date_var, self.name_var, self.existing_var):
            var.trace_add("write", lambda *a: self._update_plan())
        self.root.bind("<F5>", lambda e: self.refresh())
        self.refresh()

    # ------------------------------------------------------------- data

    def _dj_projects(self, projects: Optional[List[Dict]]) -> Dict[str, Path]:
        """Existing DJ projects, newest first: {folder name: folder}."""
        return dj_projects(projects)

    # ------------------------------------------------------------- layout

    def _style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Rec.Treeview", background=BG_RAISED_1, fieldbackground=BG_RAISED_1,
                        foreground=TEXT_PRIMARY, bordercolor=BORDER, rowheight=24)
        style.configure("Rec.Treeview.Heading", background=BG_RAISED_2, foreground=TEXT_SECONDARY,
                        bordercolor=BORDER, relief="flat")
        style.map("Rec.Treeview", background=[("selected", ACCENT_DARK)],
                  foreground=[("selected", "white")])
        style.configure("Rec.TCombobox", fieldbackground=BG_RAISED_1, background=BG_RAISED_2,
                        foreground=TEXT_PRIMARY, arrowcolor=TEXT_PRIMARY, bordercolor=BORDER)
        style.map("Rec.TCombobox",
                  fieldbackground=[("readonly", BG_RAISED_1)],
                  foreground=[("readonly", TEXT_PRIMARY)],
                  selectbackground=[("readonly", BG_RAISED_1)],
                  selectforeground=[("readonly", TEXT_PRIMARY)])
        self.root.option_add("*TCombobox*Listbox.background", BG_RAISED_1)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT_PRIMARY)

    def _button(self, parent, text, command, primary=False):
        return make_button(parent, text=text, command=command,
                           bg=ACCENT_DARK if primary else BG_RAISED_2, fg="white",
                           activebackground=BG_HOVER, activeforeground="white",
                           font=("Segoe UI", 9, "bold" if primary else "normal"),
                           relief=tk.FLAT, cursor="hand2", padx=12, pady=5, bd=0)

    def _label(self, parent, text="", fg=TEXT_SECONDARY, size=9, bold=False, **kw):
        return tk.Label(parent, text=text, bg=BG_DARKEST, fg=fg, anchor="w", justify="left",
                        font=("Segoe UI", size, "bold" if bold else "normal"), **kw)

    def _entry(self, parent, var, width):
        return tk.Entry(parent, textvariable=var, width=width, bg=BG_RAISED_1, fg=TEXT_PRIMARY,
                        insertbackground=TEXT_PRIMARY, relief=tk.FLAT, font=("Segoe UI", 10),
                        highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT_DARK)

    def _radio(self, parent, text, value):
        return tk.Radiobutton(parent, text=text, variable=self.target_mode, value=value,
                              bg=BG_DARKEST, fg=TEXT_PRIMARY, selectcolor=BG_RAISED_1,
                              activebackground=BG_DARKEST, activeforeground=TEXT_PRIMARY,
                              font=("Segoe UI", 9))

    def _build(self):
        status = tk.Label(self.root, textvariable=self.status_var, bg=BG_RAISED_1, fg=TEXT_SECONDARY,
                          anchor="w", font=("Segoe UI", 9), padx=16, pady=4)
        status.pack(fill=tk.X, side=tk.BOTTOM)
        outer = tk.Frame(self.root, bg=BG_DARKEST)
        outer.pack(fill=tk.BOTH, expand=True, padx=16, pady=12)

        self._label(outer, "🎙️  Import recording", fg=TEXT_PRIMARY, size=13, bold=True).pack(fill=tk.X)
        self._label(outer, (f"From {self.rec} into a DJ project. It is moved, not copied. A web-ready "
                            f"set (mp3) goes to the project's _publish folder, so it can go on HYPHEN-V "
                            f"as it is; a lossless master or a session folder goes to 02_Recordings."),
                    wraplength=860).pack(fill=tk.X, pady=(2, 10))

        # Bottom part first, so a short window squeezes the list instead.
        actions = tk.Frame(outer, bg=BG_DARKEST)
        actions.pack(fill=tk.X, side=tk.BOTTOM, pady=(10, 0))
        self._button(actions, "Import", self.do_import, primary=True).pack(side=tk.LEFT)
        self._button(actions, "Open _REC", lambda: open_path(str(self.rec))).pack(side=tk.LEFT, padx=(6, 0))
        self._button(actions, "Refresh (F5)", self.refresh).pack(side=tk.RIGHT)

        target = tk.Frame(outer, bg=BG_DARKEST)
        target.pack(fill=tk.X, side=tk.BOTTOM, pady=(10, 0))
        self._label(target, "INTO", bold=True, size=8).grid(row=0, column=0, sticky="w", pady=(0, 4))
        self._radio(target, "New DJ project", NEW).grid(row=1, column=0, sticky="w")
        new_row = tk.Frame(target, bg=BG_DARKEST)
        new_row.grid(row=1, column=1, sticky="w", padx=(8, 0))
        self._label(new_row, "Date").pack(side=tk.LEFT)
        self._entry(new_row, self.date_var, 12).pack(side=tk.LEFT, padx=(6, 12))
        self._label(new_row, "Name").pack(side=tk.LEFT)
        self._entry(new_row, self.name_var, 30).pack(side=tk.LEFT, padx=(6, 0))
        self._radio(target, "Existing DJ project", EXISTING).grid(row=2, column=0, sticky="w", pady=(4, 0))
        self.existing_box = ttk.Combobox(target, textvariable=self.existing_var, state="readonly",
                                         values=list(self.projects), width=48, style="Rec.TCombobox")
        self.existing_box.grid(row=2, column=1, sticky="w", padx=(8, 0), pady=(4, 0))
        self.plan_label = self._label(target, fg=TEXT_PRIMARY, wraplength=840)
        self.plan_label.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.publish_check = tk.Checkbutton(
            target, text="Publish to HYPHEN-V after importing", variable=self.publish_var,
            bg=BG_DARKEST, fg=TEXT_PRIMARY, selectcolor=BG_RAISED_1, activebackground=BG_DARKEST,
            activeforeground=TEXT_PRIMARY, disabledforeground=TEXT_SECONDARY, font=("Segoe UI", 9))
        self.publish_check.grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 0))

        self._label(outer, "RECORDINGS", bold=True, size=8).pack(fill=tk.X, pady=(0, 4))
        frame = tk.Frame(outer, bg=BG_DARKEST)
        frame.pack(fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(frame, style="Rec.Treeview", columns=("kind", "date", "size"),
                                 selectmode="browse")
        for col, text, width, stretch in (("#0", "Recording", 400, True), ("kind", "Kind", 150, False),
                                          ("date", "Date", 100, False), ("size", "Size", 90, False)):
            self.tree.heading(col, text=text, anchor="w")
            self.tree.column(col, width=width, stretch=stretch)
        scroll = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._on_select())

    # ------------------------------------------------------------- behaviour

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        self.recordings = {}
        recordings = sr.list_recordings(self.rec)
        for n, rec in enumerate(recordings):
            iid = str(n)
            size = "" if rec.is_folder else f"{rec.size / 2**20:.0f} MB"
            self.tree.insert("", tk.END, iid=iid, text=rec.name,
                             values=(KIND_LABELS[rec.kind], rec.date, size))
            self.recordings[iid] = rec
        if recordings:
            self.tree.selection_set("0")
        else:
            self.status_var.set(f"No recordings in {self.rec}.")
        self._update_plan()

    def _selected(self) -> Optional[sr.Recording]:
        sel = self.tree.selection()
        return self.recordings.get(sel[0]) if sel else None

    def _on_select(self):
        rec = self._selected()
        if rec is not None:
            self.date_var.set(rec.date)
            self.name_var.set(rec.suggested_name())
        self._update_plan()

    def _target_folder(self) -> Optional[Path]:
        if self.target_mode.get() == NEW:
            name = sr.clean_name(self.name_var.get())
            date = self.date_var.get().strip()
            return self.audio / sr.project_folder_name(date, name) if name and date else None
        return self.projects.get(self.existing_var.get())

    def _update_plan(self):
        rec = self._selected()
        folder = self._target_folder()
        if rec is None or folder is None:
            self.plan_label.configure(text="Pick a recording and where it goes.", fg=TEXT_SECONDARY)
            self.publish_check.configure(state=tk.DISABLED)
            return
        dest = sr.destination(rec, folder)
        exists = folder.exists()
        if self.target_mode.get() == NEW and exists:
            self.plan_label.configure(text=f"{folder.name} already exists: pick 'Existing DJ project' for it.",
                                      fg=WARNING)
        else:
            new = "" if exists else "  (new project)"
            self.plan_label.configure(text=f"Goes to  {dest}{new}", fg=TEXT_PRIMARY)
        if rec.kind == "web":
            self.publish_check.configure(state=tk.NORMAL, text="Publish to HYPHEN-V after importing")
        else:
            self.publish_check.configure(
                state=tk.DISABLED,
                text="Publish to HYPHEN-V: put an mp3 of it in the project's _publish folder first")

    def do_import(self):
        rec = self._selected()
        if rec is None:
            self.status_var.set("Pick a recording first.")
            return
        try:
            if self.target_mode.get() == NEW:
                date = self.date_var.get().strip()
                if not sr.is_date(date):
                    raise sr.RecordingImportError("The date must look like 2025-12-23.")
                folder = sr.create_project(self.audio, date, self.name_var.get())
                created = True
            else:
                folder = self.projects.get(self.existing_var.get())
                if folder is None or not folder.is_dir():
                    raise sr.RecordingImportError("Pick an existing DJ project.")
                created = False
            dest = sr.import_recording(rec, folder)
        except (sr.RecordingImportError, OSError) as e:
            messagebox.showerror("Import recording", str(e), parent=self.root)
            return
        logger.info(f"Imported {rec.path} -> {dest}")
        message = f"Moved to {dest}."

        if rec.kind == "web" and self.publish_var.get():
            wrong = publish(folder)
            message += f" Not published: {wrong}" if wrong else " Linked to local HYPHEN-V (open wp-admin to see it in the Media Library)."
        if created:
            message += " FastRack lists the new project when you switch back to it."
            self.projects = {folder.name: folder, **self.projects}
            self.existing_box.configure(values=list(self.projects))
        self.refresh()
        self.status_var.set(message)


def dj_projects(projects: Optional[List[Dict]] = None) -> Dict[str, Path]:
    """Existing DJ projects, newest first: {folder name: folder}."""
    if projects is None:
        try:
            projects = ProjectDatabase().get_all_projects("active")
        except Exception as e:
            logger.warning(f"Could not read the projects: {e}")
            projects = []
    found = {}
    for p in projects:
        if p.get("project_type") == "Audio-DJ":
            folder = ch.project_folder(p)
            if folder is not None:
                found[folder.name] = folder
    return dict(sorted(found.items(), reverse=True))


def publish(folder: Path) -> str:
    """Link the set to the local HYPHEN-V site. Returns why that didn't work, or ""."""
    try:
        ch.publish(ch.item_for("hyphenv", sr.project_dict(folder), folder=folder))
    except (ch.PublishError, OSError) as e:
        return str(e)
    logger.info(f"Published {folder} to HYPHEN-V")
    return ""


def run_order(recording: str, project: str, date: str, name: str, publish_it: bool) -> int:
    """What the page in FastRack shows (qml_hub/audio_tools.py). project: "" for a new one, with this date and name."""
    try:
        rec = sr.Recording(Path(recording))
        if not rec.path.exists():
            raise sr.RecordingImportError(f"{rec.path} isn't there any more.")
        folder = Path(project) if project else sr.create_project(audio_root(), date, name)
        dest = sr.import_recording(rec, folder)
    except (sr.RecordingImportError, OSError) as e:
        shared_job.problem(str(e))
        return 1
    logger.info(f"Imported {rec.path} -> {dest}")
    print(f"Moved to {dest}")
    wrong = publish(folder) if publish_it and rec.kind == "web" else ""
    shared_job.result(f"{rec.name} is in {folder.name}" + (f", but not on HYPHEN-V: {wrong}" if wrong else
                      " and on the local HYPHEN-V" if publish_it and rec.kind == "web" else ""), attention=bool(wrong))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    order = shared_job.order() if argv is None else None
    if order is not None:
        setup_shared_logging("audio_import_recording")
        return run_order(**order)
    parser = argparse.ArgumentParser(description="Import a DJ recording into a DJ project.")
    parser.add_argument("project_folder", nargs="?", help="import into this DJ project")
    args = parser.parse_args(argv)
    setup_shared_logging("audio_import_recording")
    root = tk.Tk()
    apply_category_icon(root, "Audio")
    ImportRecordingApp(root, project_folder=args.project_folder)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
