#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PipelineScript_Global_DisplayProfiles.py
Description: Keep track of display calibration (ICC) profiles: which profile each monitor uses, how old
it is, save each new Spyder calibration under a dated name, and switch back to an earlier one.

FastRack has a page for it (qml_hub/display_tools.py) and starts this with what was chosen there (shared_job.order).
Started in another way it opens its own window.
"""

import datetime
import os
import subprocess
import sys
import tkinter as tk
from tkinter import ttk, filedialog
from typing import Dict, List, Optional

from shared_window_icon import apply_category_icon
from shared_logging import get_logger, setup_logging as setup_shared_logging
from shared_form_keyboard import FormKeyboardMixin, FORM_COLORS
from shared_color_button import make_button
from shared_dialogs import show_dialog, show_error, show_info
from shared_open_path import open_path, reveal_path
import shared_display_profiles as dp
import shared_job
from shared_job import many

logger = get_logger("display_profiles")

STATUS_LABELS = {
    "saved": "Saved",
    "unsaved": "Not saved yet",
    "none": "No profile",
    "wrong monitor": "Wrong monitor",
}


class DisplayProfilesManager(FormKeyboardMixin):
    """Tkinter window listing each monitor and its calibration profiles."""

    def __init__(self, root, embedded=False):
        self.root = root
        self.embedded = embedded
        self.store = dp.ProfileStore.load()
        self.displays: List[dp.Display] = []
        self.active: Dict[str, str] = {}          # stable_id -> active profile filename

        if not embedded:
            self.root.title("Display Profiles")
            self.root.geometry("1040x660")
            self.root.minsize(820, 520)
            self.root.configure(bg=FORM_COLORS["bg"])

        self._build_form()
        self.refresh()

    # ------------------------------------------------------------------ UI
    def _build_form(self):
        c = self.root
        hdr = tk.Frame(c, bg=FORM_COLORS["accent_dark"], height=44)
        hdr.pack(fill=tk.X)
        hdr.pack_propagate(False)
        tk.Label(hdr, text="Display Profiles", font=("Segoe UI", 13, "bold"),
                 fg=FORM_COLORS["text"], bg=FORM_COLORS["accent_dark"]).pack(side=tk.LEFT, padx=12)
        tk.Label(hdr, text="Monitor calibration (ICC) profiles", font=("Segoe UI", 9),
                 fg=FORM_COLORS["text"], bg=FORM_COLORS["accent_dark"]).pack(side=tk.LEFT, padx=4)

        self.btn_style = dict(font=("Segoe UI", 9), bg=FORM_COLORS["bg_input"], fg=FORM_COLORS["text"],
                              activebackground=FORM_COLORS["bg_hover"], activeforeground=FORM_COLORS["text"],
                              bd=0, padx=10, pady=4)
        bar = tk.Frame(c, bg=FORM_COLORS["bg"])
        bar.pack(fill=tk.X, padx=8, pady=(6, 2))
        for text, cmd in (("Save new calibration…", self._save_calibration),
                          ("Identify", self._identify),
                          ("Rename…", self._edit_display),
                          ("Load curves again", self._reload_curves),
                          ("Clean up…", self._cleanup),
                          ("Refresh", self.refresh)):
            make_button(bar, text=text, command=cmd, **self.btn_style).pack(side=tk.LEFT, padx=2)
        for text, cmd in (("Open folder", lambda: open_path(dp.color_directory())),
                          ("Windows color settings", self._open_colorcpl),
                          ("Start Spyder", self._run_spyder)):
            make_button(bar, text=text, command=cmd, **self.btn_style).pack(side=tk.RIGHT, padx=2)

        self._configure_tree_style()

        # Displays
        self._section_label(c, "Displays")
        disp_frame = tk.Frame(c, bg=FORM_COLORS["bg"])
        disp_frame.pack(fill=tk.X, padx=8)
        cols = ("display", "monitor", "profile", "calibrated", "age", "status")
        self.disp_tree = ttk.Treeview(disp_frame, columns=cols, show="headings", height=4,
                                      selectmode="browse", style="Dark.Treeview")
        for col, title, width in (("display", "Display", 170), ("monitor", "Monitor", 250),
                                  ("profile", "Active profile", 260), ("calibrated", "Calibrated", 95),
                                  ("age", "Age", 80), ("status", "Status", 110)):
            self.disp_tree.heading(col, text=title)
            self.disp_tree.column(col, width=width, minwidth=60)
        self.disp_tree.pack(fill=tk.X)
        self.disp_tree.bind("<<TreeviewSelect>>", lambda e: self._fill_profiles())
        self.disp_tree.bind("<Double-1>", lambda e: self._edit_display())
        for tag, colour in (("saved", "success"), ("unsaved", "warning"), ("none", "text_dim"),
                            ("wrong_monitor", "error")):
            self.disp_tree.tag_configure(tag, foreground=FORM_COLORS[colour])

        # Profiles of the selected display
        self.profiles_title = self._section_label(c, "Profiles")
        prof_frame = tk.Frame(c, bg=FORM_COLORS["bg"])
        prof_frame.pack(fill=tk.BOTH, expand=True, padx=8)
        cols = ("profile", "calibrated", "state", "source")
        self.prof_tree = ttk.Treeview(prof_frame, columns=cols, show="headings", selectmode="browse",
                                      style="Dark.Treeview")
        for col, title, width in (("profile", "Profile", 320), ("calibrated", "Calibrated", 110),
                                  ("state", "State", 160), ("source", "Saved from", 260)):
            self.prof_tree.heading(col, text=title)
            self.prof_tree.column(col, width=width, minwidth=60)
        vsb = ttk.Scrollbar(prof_frame, orient=tk.VERTICAL, command=self.prof_tree.yview)
        self.prof_tree.configure(yscrollcommand=vsb.set)
        self.prof_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.prof_tree.bind("<Double-1>", lambda e: self._use_profile())
        self.prof_tree.tag_configure("active", foreground=FORM_COLORS["success"])
        self.prof_tree.tag_configure("unsaved", foreground=FORM_COLORS["warning"])
        self.prof_tree.tag_configure("archived", foreground=FORM_COLORS["text_dim"])

        pbar = tk.Frame(c, bg=FORM_COLORS["bg"])
        pbar.pack(fill=tk.X, padx=8, pady=8, side=tk.BOTTOM, before=prof_frame)
        green = {**self.btn_style, "bg": "#238636", "fg": "#ffffff", "activebackground": "#2ea043", "activeforeground": "#ffffff",
                 "font": ("Segoe UI", 10, "bold"), "padx": 14, "pady": 7}
        make_button(pbar, text="Use this profile", command=self._use_profile, **green).pack(side=tk.RIGHT, padx=2)
        make_button(pbar, text="Show in folder", command=self._show_profile, **self.btn_style).pack(side=tk.RIGHT, padx=8)

        log_frame = tk.LabelFrame(c, text="Log", bg=FORM_COLORS["bg"], fg=FORM_COLORS["text_dim"],
                                  font=("Segoe UI", 9))
        log_frame.pack(fill=tk.X, padx=8, pady=(6, 0), side=tk.BOTTOM, before=prof_frame)
        self.log_text = tk.Text(log_frame, height=6, bg=FORM_COLORS["bg_input"], fg=FORM_COLORS["text"],
                                insertbackground=FORM_COLORS["text"], font=("Consolas", 9), bd=0, wrap=tk.WORD)
        self.log_text.pack(fill=tk.X, padx=4, pady=4)

    def _section_label(self, parent, text):
        label = tk.Label(parent, text=text, font=("Segoe UI", 10, "bold"), fg=FORM_COLORS["text_dim"],
                         bg=FORM_COLORS["bg"], anchor="w")
        label.pack(fill=tk.X, padx=10, pady=(8, 2))
        return label

    def _configure_tree_style(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Dark.Treeview", background=FORM_COLORS["bg_input"], foreground=FORM_COLORS["text"],
                        fieldbackground=FORM_COLORS["bg_input"], borderwidth=0, font=("Segoe UI", 9),
                        rowheight=24)
        style.configure("Dark.Treeview.Heading", background=FORM_COLORS["border"],
                        foreground=FORM_COLORS["text"], font=("Segoe UI", 9, "bold"))
        style.map("Dark.Treeview", background=[("selected", FORM_COLORS["accent_dark"])],
                  foreground=[("selected", FORM_COLORS["text"])])

    def _log(self, msg: str):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.log_text.insert(tk.END, f"[{ts}] {msg}\n")
        self.log_text.see(tk.END)
        logger.info(msg)

    # ------------------------------------------------------------------ data
    def refresh(self):
        selected = self._selected_display()
        keep = selected.stable_id if selected else None
        try:
            self.displays = dp.list_displays()
        except Exception as exc:                      # pragma: no cover - defensive
            self.displays = []
            self._log(f"Could not list displays: {exc}")
        self.disp_tree.delete(*self.disp_tree.get_children())
        self.active.clear()
        for d in self.displays:
            settings = self.store.settings_for(d)
            name = dp.get_default_profile(d)
            self.active[d.stable_id] = name
            info = dp.read_icc_info(os.path.join(dp.color_directory(), name)) if name else None
            created = info.created if info else None
            age = dp.age_in_days(created)
            owner = self.store.owner_of(name) if name else None
            if not name:
                status = "none"
            elif owner is None:
                status = "unsaved"
            elif owner != d.stable_id:
                status = "wrong monitor"
            else:
                status = "saved"
            monitor = " · ".join(p for p in (d.place, d.model, f"…{d.serial[-6:]}" if d.serial else "") if p)
            self.disp_tree.insert("", tk.END, iid=d.stable_id, tags=(status.replace(" ", "_"),), values=(
                settings.label, monitor, name or "-", created.strftime("%Y-%m-%d") if created else "-",
                dp.format_age(age), STATUS_LABELS[status]))
        self.store.save()
        if not self.displays:
            self._log("No displays found.")
            return
        target = keep if keep in self.active else self.displays[0].stable_id
        self.disp_tree.selection_set(target)
        self.disp_tree.focus(target)
        self._fill_profiles()
        self._log_status_summary()

    def _log_status_summary(self):
        for d in self.displays:
            values = self.disp_tree.item(d.stable_id, "values")
            label, status = values[0], values[5]
            if status == "Wrong monitor":
                self._log(f"{label}: its active profile was made for another monitor (cables swapped?). "
                          "Pick this monitor's own profile below.")
            elif status == "Not saved yet":
                self._log(f"{label}: '{self.active[d.stable_id]}' isn't saved yet: use Save new calibration "
                          "so it gets a dated name and an archived copy.")

    def _selected_display(self) -> Optional[dp.Display]:
        sel = self.disp_tree.selection() if hasattr(self, "disp_tree") else ()
        if not sel:
            return None
        return next((d for d in self.displays if d.stable_id == sel[0]), None)

    def _fill_profiles(self):
        self.prof_tree.delete(*self.prof_tree.get_children())
        d = self._selected_display()
        if not d:
            return
        label = self.store.settings_for(d).label
        self.profiles_title.configure(text=f"Profiles for {label}")
        active = self.active.get(d.stable_id, "")
        installed = {i.filename.lower() for i in dp.installed_display_profiles()}
        seen = set()
        if active and not self.store.owner_of(active):
            info = dp.read_icc_info(os.path.join(dp.color_directory(), active))
            self.prof_tree.insert("", tk.END, iid=f"unsaved::{active}", tags=("unsaved",), values=(
                active, info.created.strftime("%Y-%m-%d") if info and info.created else "-",
                "Active · not saved yet", "-"))
            seen.add(active.lower())
        for n, h in enumerate(self.store.history_for(d.stable_id)):
            if h.profile.lower() in seen:
                continue
            seen.add(h.profile.lower())
            if h.profile.lower() == active.lower():
                state, tag = "Active", "active"
            elif h.profile.lower() in installed:
                state, tag = "Installed", ""
            else:
                state, tag = "Archived", "archived"
            self.prof_tree.insert("", tk.END, iid=f"hist::{n}::{h.profile}", tags=(tag,), values=(
                h.profile, h.created, state, h.source))

    def _selected_history(self) -> Optional[dp.HistoryEntry]:
        sel = self.prof_tree.selection()
        d = self._selected_display()
        if not sel or not d or not sel[0].startswith("hist::"):
            return None
        name = sel[0].split("::", 2)[2]
        return next((h for h in self.store.history_for(d.stable_id) if h.profile == name), None)

    # ------------------------------------------------------------------ actions
    def _save_calibration(self):
        d = self._selected_display()
        if not d:
            return
        settings = self.store.settings_for(d)
        active = self.active.get(d.stable_id, "")
        src = ""
        if active and not self.store.owner_of(active):
            path = os.path.join(dp.color_directory(), active)
            info = dp.read_icc_info(path)
            taken = [p.filename for p in dp.installed_display_profiles()] + [h.profile for h in self.store.history]
            new_name = dp.managed_profile_name(settings.label, info.created if info else None,
                                               info.luminance if info else None, taken)
            choice = show_dialog(
                self.root, "Save New Calibration", f"Save the calibration of {settings.label}?",
                text=f"{active} is what Spyder made for this monitor. FastRack keeps a copy in its archive, "
                     f"installs it under a dated name and makes that the monitor's profile.",
                facts=[("Current file", active),
                       ("Calibrated", info.created.strftime("%Y-%m-%d %H:%M") if info and info.created else "-"),
                       ("Saved as", new_name)],
                buttons=[("Save", "save"), ("Pick Another File…", "pick"), ("Cancel", "cancel")],
                default="save", cancel="cancel")
            if choice == "cancel":
                return
            if choice == "save":
                src = path
        if not src:
            src = filedialog.askopenfilename(
                parent=self.root, title=f"Profile for {settings.label}", initialdir=dp.color_directory(),
                filetypes=[("ICC profiles", "*.icm *.icc"), ("All files", "*.*")])
            if not src:
                return
        try:
            entry = dp.save_calibration(self.store, d, src)
        except Exception as exc:
            show_error(self.root, "Save New Calibration", "The profile couldn't be saved", str(exc))
            self._log(f"Save failed: {exc}")
            return
        self._log(f"{settings.label}: saved {entry.profile} (archived at {entry.archived}).")
        self._load_curves(d, os.path.join(dp.color_directory(), entry.profile), settings.label)
        self.refresh()

    def _use_profile(self):
        d = self._selected_display()
        h = self._selected_history()
        if not d or not h:
            self._log("Select a saved profile in the list first.")
            return
        label = self.store.settings_for(d).label
        if h.stable_id != d.stable_id:
            return
        try:
            path = dp.activate_history_entry(d, h)
        except Exception as exc:
            show_error(self.root, "Use Profile", "The profile couldn't be applied", str(exc))
            return
        self._log(f"{label}: now using {h.profile}.")
        self._load_curves(d, path, label)
        self.refresh()

    def _load_curves(self, d: dp.Display, path: str, label: str):
        try:
            has_curves = dp.load_calibration(d, path)
            self._log(f"{label}: calibration curves loaded." if has_curves
                      else f"{label}: profile has no curves — loaded a neutral ramp.")
        except Exception as exc:
            self._log(f"{label}: curves not loaded ({exc}). Windows or Spyder will load them at next sign-in.")

    def _reload_curves(self):
        for d in self.displays:
            name = self.active.get(d.stable_id)
            if name:
                self._load_curves(d, os.path.join(dp.color_directory(), name), self.store.settings_for(d).label)

    def _show_profile(self):
        sel = self.prof_tree.selection()
        if not sel:
            return
        h = self._selected_history()
        name = h.profile if h else sel[0].split("::")[-1]
        path = os.path.join(dp.color_directory(), name)
        if not os.path.isfile(path) and h:
            path = h.archived
        reveal_path(path)

    def _edit_display(self):
        d = self._selected_display()
        if not d:
            return
        settings = self.store.settings_for(d)
        win = tk.Toplevel(self.root)
        win.title("Rename display")
        win.configure(bg=FORM_COLORS["bg"])
        win.transient(self.root)
        win.resizable(False, False)
        lbl = dict(bg=FORM_COLORS["bg"], fg=FORM_COLORS["text"], font=("Segoe UI", 9))
        ent = dict(bg=FORM_COLORS["bg_input"], fg=FORM_COLORS["text"], insertbackground=FORM_COLORS["text"],
                   bd=0, font=("Segoe UI", 10))
        tk.Label(win, text=" · ".join(p for p in (d.place, d.model, f"serial {d.serial or '?'}") if p),
                 bg=FORM_COLORS["bg"], fg=FORM_COLORS["text_dim"], font=("Segoe UI", 9)).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(12, 8))
        tk.Label(win, text="Name", **lbl).grid(row=1, column=0, sticky="w", padx=14, pady=4)
        name_var = tk.StringVar(value=settings.label)
        name_entry = tk.Entry(win, textvariable=name_var, width=30, **ent)
        name_entry.grid(row=1, column=1, sticky="w", padx=(0, 14), pady=4, ipady=3)
        tk.Label(win, text="The name is used in new profile filenames, e.g. Left_2026-12-05.icm",
                 bg=FORM_COLORS["bg"], fg=FORM_COLORS["text_dim"], font=("Segoe UI", 8)).grid(
            row=3, column=0, columnspan=2, sticky="w", padx=14)

        def save(_e=None):
            label = name_var.get().strip()
            if label:
                settings.label = label
            self.store.save()
            win.destroy()
            self.refresh()

        bar = tk.Frame(win, bg=FORM_COLORS["bg"])
        bar.grid(row=4, column=0, columnspan=2, sticky="e", padx=14, pady=12)
        make_button(bar, text="Cancel", command=win.destroy, **self.btn_style).pack(side=tk.RIGHT, padx=2)
        make_button(bar, text="Save", command=save, **self.btn_style).pack(side=tk.RIGHT, padx=2)
        win.bind("<Return>", save)
        win.bind("<Escape>", lambda e: win.destroy())
        name_entry.focus_set()
        name_entry.select_range(0, tk.END)
        win.grab_set()

    def _cleanup(self):
        names = dp.cleanup_candidates(self.store, self.displays)
        if not names:
            show_info(self.root, "Clean Up", "Nothing to clean up",
                      "Only saved profiles older than each monitor's two newest are removed, and none "
                      "of those are installed right now.")
            return
        choice = show_dialog(
            self.root, "Clean Up", f"Remove {len(names)} old profile{'s' if len(names) != 1 else ''} from Windows?",
            text="They stay in FastRack's archive, so you can still switch back to them later. "
                 "Each monitor keeps its two newest profiles installed.",
            items=[(n, "line") for n in names], items_title="Profiles to remove",
            buttons=[(f"Remove {len(names)}", "go"), ("Cancel", "cancel")], default="go", cancel="cancel",
            kind="question")
        if choice != "go":
            return
        for n in names:
            for d in self.displays:
                dp.disassociate_profile(d, n)
            try:
                dp.uninstall_profile(n)
                self._log(f"Removed {n} (still in archive).")
            except Exception as exc:
                self._log(f"Could not remove {n}: {exc}")
        self.refresh()

    def _identify(self, seconds: int = 5):
        """Show each monitor's name and profile in large text on that screen for a few seconds."""
        for w in getattr(self, "_identify_windows", []):
            if w.winfo_exists():
                w.destroy()
        self._identify_windows = []
        for d in self.displays:
            label = self.store.settings_for(d).label
            profile = self.active.get(d.stable_id) or "no profile"
            win = tk.Toplevel(self.root)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.configure(bg=FORM_COLORS["accent_dark"], padx=40, pady=24)
            tk.Label(win, text=label, font=("Segoe UI", 54, "bold"), fg="white",
                     bg=FORM_COLORS["accent_dark"]).pack()
            details = " · ".join(p for p in (d.place, d.model, f"…{d.serial[-6:]}" if d.serial else "") if p)
            tk.Label(win, text=details, font=("Segoe UI", 14), fg="white",
                     bg=FORM_COLORS["accent_dark"]).pack(pady=(4, 0))
            tk.Label(win, text=profile, font=("Segoe UI", 16, "bold"), fg="white",
                     bg=FORM_COLORS["accent_dark"]).pack(pady=(12, 0))
            win.update_idletasks()
            w, h = win.winfo_reqwidth(), win.winfo_reqheight()
            cx = d.x + (d.width or w) // 2
            cy = d.y + (d.height or h) // 2
            win.geometry(f"+{cx - w // 2}+{cy - h // 2}")
            win.bind("<Button-1>", lambda e, t=win: t.destroy())
            win.bind("<Escape>", lambda e, t=win: t.destroy())
            self._identify_windows.append(win)
        if self._identify_windows:
            self.root.after(seconds * 1000, lambda: [w.destroy() for w in self._identify_windows
                                                      if w.winfo_exists()])

    def _open_colorcpl(self):
        try:
            subprocess.Popen(["colorcpl.exe"])
        except OSError as exc:
            self._log(f"Could not open Color Management: {exc}")

    def _run_spyder(self):
        exe = dp.find_spyder_exe()
        if not exe:
            self._log("Spyder software not found under Program Files\\Datacolor.")
            return
        try:
            os.startfile(exe)
            self._log("Started Spyder. When it's done, come back and press Save new calibration "
                      "for each monitor you calibrated.")
        except OSError as exc:
            self._log(f"Could not start Spyder: {exc}")


def _curves(display, path):
    """Loads the curves of this profile. Returns what to add when that went wrong, or ""."""
    try:
        dp.load_calibration(display, path)
    except Exception as exc:
        logger.warning(f"{display.gdi_name}: curves not loaded: {exc}")
        return "its curves could not be loaded: Windows does that when you sign in again"
    return ""


def run_order(do, display="", file="", profile="", profiles=()):
    """What was chosen on the page in FastRack."""
    store, displays = dp.ProfileStore.load(), dp.list_displays()
    folder = dp.color_directory()
    if do in ("save", "use"):
        here = next((d for d in displays if d.stable_id == display), None)
        if here is None:
            shared_job.problem("That monitor is no longer connected")
            return 1
        label = store.settings_for(here).label
        try:
            if do == "save":
                name = dp.save_calibration(store, here, file).profile
                path, said = os.path.join(folder, name), f"Saved as {name}, and {label} uses it"
            else:
                entry = next((h for h in store.history_for(display) if h.profile == profile), None)
                if entry is None:
                    shared_job.problem(f"{profile} is not one of {label}'s profiles any more")
                    return 1
                path, said = dp.activate_history_entry(here, entry), f"{label} uses {profile} now"
        except (dp.ProfileError, OSError) as exc:
            logger.exception("Display Profiles failed")
            shared_job.problem(str(exc))
            return 1
        wrong = _curves(here, path)
        logger.info(said)
        shared_job.result(said + (f", but {wrong}" if wrong else ""), attention=bool(wrong))
        return 0
    if do == "curves":
        used = [(d, dp.get_default_profile(d)) for d in displays]
        failed = [store.settings_for(d).label for d, name in used if name and _curves(d, os.path.join(folder, name))]
        count = sum(1 for _d, name in used if name) - len(failed)
        shared_job.result(f"Curves of {many(count, 'monitor')} loaded" + (f", not of {', '.join(failed)}" if failed else ""), attention=bool(failed))
        return 0
    # Only what can still go: you may have chosen another profile since.
    there, failed = [n for n in dp.cleanup_candidates(store, displays) if n in profiles], []
    for name in there:
        for d in displays:
            dp.disassociate_profile(d, name)
        try:
            dp.uninstall_profile(name)
        except dp.ProfileError as exc:
            logger.warning(str(exc))
            failed.append(name)
    shared_job.result(f"{many(len(there) - len(failed), 'old profile')} removed from Windows" + (f", {len(failed)} could not be removed" if failed else ""), attention=bool(failed))
    return 0


def main():
    setup_shared_logging("display_profiles")
    order = shared_job.order()
    if order is not None:
        return run_order(**order)
    root = tk.Tk()
    apply_category_icon(root)
    DisplayProfilesManager(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
