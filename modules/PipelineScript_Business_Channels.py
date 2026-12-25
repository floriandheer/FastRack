#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PipelineScript_Business_Channels.py
Author: Florian Dheer
Description: Where finished work leaves its project - one window for every
channel (Business > Channels):

  Webshop     product photos   -> alles3d          (Product_Photo/Publish)
  Portfolio   renders, films   -> floriandheer     (<project>/_publish)
  HYPHEN-V    DJ sets          -> hyphen-v         (<project>/_publish)
  Social post post images, ready to post           (<project>/_aff)

For a website, Publish links the project's publish folder into the site
(wp-content/uploads/fastrack/<channel>/<project>) as a folder junction: the
files stay in the project, nothing is copied, and what you change in the
project is what the site serves. The site's FastRack Media helper (install it
from here once per site) adds the files to the Media Library when wp-admin is
opened. Take off site removes only the link.

For social posts, the queue lists the images Edit in Affinity made in _aff;
mark them posted once they're up (kept in _aff/.fastrack_posted.json).

Usage:
    PipelineScript_Business_Channels.py [project_folder] [--channel KEY]
"""

import argparse
import os
import sys
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).parent))

import shared_channels as ch
import shared_job
from shared_color_button import make_button
from shared_colors import (
    ACCENT, ACCENT_DARK, BG_DARKEST, BG_HOVER, BG_RAISED_1, BG_RAISED_2, BORDER,
    ERROR, SUCCESS, TEXT_PRIMARY, TEXT_SECONDARY, WARNING,
)
from shared_logging import get_logger, setup_logging as setup_shared_logging
from shared_open_path import open_path
from shared_project_db import ProjectDatabase
from shared_window_icon import apply_category_icon

logger = get_logger("business_channels")

STATE_COLORS = {
    ch.NOT_READY: TEXT_SECONDARY,
    ch.READY: WARNING,
    ch.LINKED: SUCCESS,
    ch.BROKEN: ERROR,
}
SOCIAL_LABELS = {ch.READY: "To post", ch.LINKED: "All posted"}


class ChannelsApp:
    def __init__(self, root: tk.Tk, channel: str = "webshop", project_folder: Optional[str] = None):
        self.root = root
        root.title("Channels")
        root.configure(bg=BG_DARKEST)
        root.geometry("980x680")
        root.minsize(760, 480)

        self.channel = channel if channel in ch.CHANNELS else "webshop"
        self.focus_folder = Path(project_folder) if project_folder else None
        self.items: Dict[str, ch.Item] = {}
        self.root_dir: Optional[Path] = None   # the current site's WordPress folder
        self.show_all = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar()

        self._style()
        self._build()
        self.root.bind("<F5>", lambda e: self.refresh())
        self.select_channel(self.channel)

    # ------------------------------------------------------------- layout

    def _style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("Ch.Treeview", background=BG_RAISED_1, fieldbackground=BG_RAISED_1,
                        foreground=TEXT_PRIMARY, bordercolor=BORDER, rowheight=24)
        style.configure("Ch.Treeview.Heading", background=BG_RAISED_2, foreground=TEXT_SECONDARY,
                        bordercolor=BORDER, relief="flat")
        style.map("Ch.Treeview", background=[("selected", ACCENT_DARK)],
                  foreground=[("selected", "white")])

    def _button(self, parent, text, command, primary=False):
        return make_button(parent, text=text, command=command,
                           bg=ACCENT_DARK if primary else BG_RAISED_2, fg="white",
                           activebackground=BG_HOVER, activeforeground="white",
                           font=("Segoe UI", 9, "bold" if primary else "normal"),
                           relief=tk.FLAT, cursor="hand2", padx=12, pady=5, bd=0)

    def _label(self, parent, text="", fg=TEXT_SECONDARY, size=9, bold=False, **kw):
        return tk.Label(parent, text=text, bg=BG_DARKEST, fg=fg, anchor="w", justify="left",
                        font=("Segoe UI", size, "bold" if bold else "normal"), **kw)

    def _build(self):
        # The status bar and the action row are packed first, at the bottom,
        # so a short window squeezes the lists rather than hiding them.
        status = tk.Label(self.root, textvariable=self.status_var, bg=BG_RAISED_1, fg=TEXT_SECONDARY,
                          anchor="w", font=("Segoe UI", 9), padx=16, pady=4)
        status.pack(fill=tk.X, side=tk.BOTTOM)
        outer = tk.Frame(self.root, bg=BG_DARKEST)
        outer.pack(fill=tk.BOTH, expand=True, padx=16, pady=12)
        actions = tk.Frame(outer, bg=BG_DARKEST)
        actions.pack(fill=tk.X, side=tk.BOTTOM, pady=(10, 0))

        # Channel picker
        tabs = tk.Frame(outer, bg=BG_DARKEST)
        tabs.pack(fill=tk.X)
        self.tab_buttons = {}
        for key, spec in ch.CHANNELS.items():
            btn = self._button(tabs, f"{spec['icon']}  {spec['name']}", lambda k=key: self.select_channel(k))
            btn.pack(side=tk.LEFT, padx=(0, 6))
            self.tab_buttons[key] = btn

        # Header: what the channel is, where it goes, the site's helper
        self.title_label = self._label(outer, fg=TEXT_PRIMARY, size=13, bold=True)
        self.title_label.pack(fill=tk.X, pady=(14, 0))
        self.how_label = self._label(outer, wraplength=920)
        self.how_label.pack(fill=tk.X, pady=(2, 0))

        site = tk.Frame(outer, bg=BG_DARKEST)
        site.pack(fill=tk.X, pady=(8, 0))
        self.site_label = self._label(site)
        self.site_label.pack(side=tk.LEFT)
        self.media_btn = self._button(site, "Open Media Library ↗", self.open_media_library)
        self.helper_btn = self._button(site, "", self.install_helper)
        self.note_label = self._label(outer, fg=WARNING, wraplength=920)
        # HYPHEN-V: sets still waiting in Audio/_REC, with a way to import them
        self.rec_row = tk.Frame(outer, bg=BG_DARKEST)
        self.rec_label = self._label(self.rec_row, fg=WARNING)
        self.rec_label.pack(side=tk.LEFT)
        self._button(self.rec_row, "Import recording...", self.open_import).pack(side=tk.LEFT, padx=(10, 0))

        # Queue
        bar = tk.Frame(outer, bg=BG_DARKEST)
        bar.pack(fill=tk.X, pady=(12, 4))
        self._label(bar, "QUEUE", bold=True, size=8).pack(side=tk.LEFT)
        tk.Checkbutton(bar, text="Show projects without a publish folder", variable=self.show_all,
                       command=self.refresh, bg=BG_DARKEST, fg=TEXT_SECONDARY,
                       selectcolor=BG_RAISED_1, activebackground=BG_DARKEST,
                       activeforeground=TEXT_PRIMARY, font=("Segoe UI", 9)).pack(side=tk.RIGHT)

        panes = tk.PanedWindow(outer, orient=tk.VERTICAL, bg=BG_DARKEST, sashwidth=6, bd=0)
        panes.pack(fill=tk.BOTH, expand=True)

        queue_frame = tk.Frame(panes, bg=BG_DARKEST)
        self.tree = ttk.Treeview(queue_frame, style="Ch.Treeview", columns=("state", "files"),
                                 selectmode="browse")
        self.tree.heading("#0", text="Project", anchor="w")
        self.tree.heading("state", text="State", anchor="w")
        self.tree.heading("files", text="Files", anchor="w")
        self.tree.column("#0", width=430)
        self.tree.column("state", width=130, stretch=False)
        self.tree.column("files", width=300)
        for state, color in STATE_COLORS.items():
            self.tree.tag_configure(state, foreground=color)
        scroll = ttk.Scrollbar(queue_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._show_files())
        self.tree.bind("<Double-1>", lambda e: self.open_source())
        panes.add(queue_frame, minsize=160, height=300)

        files_frame = tk.Frame(panes, bg=BG_DARKEST)
        self.files_label = self._label(files_frame, "FILES", bold=True, size=8)
        self.files_label.pack(fill=tk.X, pady=(6, 4))
        self.files = ttk.Treeview(files_frame, style="Ch.Treeview", columns=("mark",),
                                  selectmode="extended", show="tree headings")
        self.files.heading("#0", text="File", anchor="w")
        self.files.heading("mark", text="", anchor="w")
        self.files.column("mark", width=110, stretch=False)
        self.files.tag_configure("posted", foreground=SUCCESS)
        self.files.pack(fill=tk.BOTH, expand=True)
        panes.add(files_frame, minsize=100)

        # Actions
        self.site_actions = [
            self._button(actions, "Publish", self.publish, primary=True),
            self._button(actions, "Take off the site", self.unpublish),
        ]
        self.social_actions = [
            self._button(actions, "Mark posted", lambda: self.mark(True), primary=True),
            self._button(actions, "Mark not posted", lambda: self.mark(False)),
        ]
        self.common_actions = [
            self._button(actions, "Open publish folder", self.open_source),
            self._button(actions, "Create publish folder", self.create_source),
        ]
        self.actions_frame = actions
        self._button(actions, "Refresh", self.refresh).pack(side=tk.RIGHT)

    # ------------------------------------------------------------- channel

    @property
    def spec(self) -> Dict:
        return ch.CHANNELS[self.channel]

    @property
    def is_site(self) -> bool:
        return self.spec["site"] is not None

    def select_channel(self, key: str):
        self.channel = key
        for k, btn in self.tab_buttons.items():
            btn.configure(bg=ACCENT_DARK if k == key else BG_RAISED_2)
        spec = self.spec
        self.title_label.configure(text=f"{spec['icon']}  {spec['name']} - {spec['description']}")
        source = os.path.normpath(spec["source"])
        if self.is_site:
            self.how_label.configure(text=(
                f"Put the finished, web-ready files in the project's {source} folder. Publish links "
                f"that folder into the site - no copy: the project stays the original, and what you "
                f"change there is what the site shows. Take off site removes only the link."))
        else:
            self.how_label.configure(text=(
                f"The post images Edit in Affinity made in the project's {source} folder. Mark them "
                f"posted once they're up; the mark is kept in the project."))

        for w in self.site_actions + self.social_actions + self.common_actions:
            w.pack_forget()
        for w in (self.site_actions if self.is_site else self.social_actions) + self.common_actions:
            w.pack(side=tk.LEFT, padx=(0, 6))
        self.refresh()

    def _update_site_line(self):
        self.media_btn.pack_forget()
        self.helper_btn.pack_forget()
        self.note_label.pack_forget()
        self.rec_row.pack_forget()
        self.root_dir = None
        if not self.is_site:
            self.site_label.configure(text="No website: posted by hand.", fg=TEXT_SECONDARY)
            return
        site = self.spec["site"]
        self.root_dir = ch.site_root(site)
        if self.root_dir is None:
            places = os.path.join("Web", "_Personal", site, "02_Development")
            if sys.platform == "win32":
                places += f" or {ch.laragon_www() / site}"
            self.site_label.configure(text=f"The {site} WordPress folder wasn't found (in {places}).", fg=ERROR)
            return
        helper = ch.helper_state(self.root_dir)
        helper_text = {"installed": "Media Library helper installed",
                       "outdated": "Media Library helper out of date",
                       "missing": "Media Library helper not installed"}[helper]
        self.site_label.configure(text=f"Site: {self.root_dir}   ·   {helper_text}",
                                  fg=TEXT_SECONDARY if helper == "installed" else WARNING)
        if helper != "installed":
            self.helper_btn.configure(text="Update helper" if helper == "outdated" else "Install helper")
            self.helper_btn.pack(side=tk.RIGHT, padx=(6, 0))
        self.media_btn.pack(side=tk.RIGHT, padx=(6, 0))
        if self.channel == "webshop":
            self.note_label.configure(text=(
                f"This is the local alles3d site ({self.root_dir}). Product photos on the live shop "
                f"(alles3d.be) are not changed from here."))
            self.note_label.pack(fill=tk.X, pady=(4, 0), after=self.site_label.master)
        if self.channel == "hyphenv":
            waiting = self._waiting_recordings()
            if waiting:
                self.rec_label.configure(
                    text=f"{waiting} recording{'s' if waiting != 1 else ''} in {self._rec_folder()} "
                         f"{'are' if waiting != 1 else 'is'} not in a DJ project yet.")
                self.rec_row.pack(fill=tk.X, pady=(6, 0), after=self.site_label.master)

    def _rec_folder(self) -> Optional[Path]:
        try:
            from rack_settings import get_rack_settings
            import shared_recordings as sr
            return sr.rec_folder(Path(get_rack_settings().get_work_path("Audio")))
        except Exception:
            return None

    def _waiting_recordings(self) -> int:
        import shared_recordings as sr
        rec = self._rec_folder()
        return len(sr.list_recordings(rec)) if rec is not None else 0

    def open_import(self):
        """Open Import Recording (its own window); come back and refresh."""
        import subprocess
        from shared_tool_command import tool_command
        script = Path(__file__).with_name("PipelineScript_Audio_ImportRecording.py")
        subprocess.Popen(tool_command(script))
        self.status_var.set("Import Recording opened. Refresh (F5) here once the set is imported.")

    # ------------------------------------------------------------- queue

    def refresh(self):
        self._update_site_line()
        try:
            projects = ProjectDatabase().get_all_projects("all")
        except Exception as e:
            logger.exception("Could not read the project database")
            self.status_var.set(f"Could not read the projects: {e}")
            projects = []
        selected = self._selected_item()
        keep = selected.folder if selected else self.focus_folder
        items = ch.queue(self.channel, projects, include_not_ready=True)
        if not self.show_all.get():
            items = [i for i in items if i.state != ch.NOT_READY
                     or (keep is not None and i.folder is not None and _same(i.folder, keep))]

        self.tree.delete(*self.tree.get_children())
        self.items = {}
        focus_iid = None
        for n, item in enumerate(items):
            iid = str(n)
            label = SOCIAL_LABELS.get(item.state) if not self.is_site else None
            self.tree.insert("", tk.END, iid=iid, text=item.name, tags=(item.state,),
                             values=(label or ch.STATE_LABELS[item.state], item.summary()))
            self.items[iid] = item
            if keep is not None and item.folder is not None and _same(item.folder, keep):
                focus_iid = iid
        if focus_iid is not None:
            self.tree.selection_set(focus_iid)
            self.tree.see(focus_iid)
        self.focus_folder = None
        waiting = sum(1 for i in items if i.state in (ch.READY, ch.BROKEN))
        done = sum(1 for i in items if i.state == ch.LINKED)
        done_word = "linked locally" if self.is_site else "all posted"
        self.status_var.set(f"{waiting} waiting, {done} {done_word}")
        self._show_files()

    def _selected_item(self) -> Optional[ch.Item]:
        sel = self.tree.selection() if hasattr(self, "tree") else ()
        return self.items.get(sel[0]) if sel else None

    def _show_files(self):
        self.files.delete(*self.files.get_children())
        item = self._selected_item()
        if item is None:
            self.files_label.configure(text="FILES")
            return
        where = str(item.source) if item.source else "no publish folder yet"
        self.files_label.configure(text=f"FILES   {where}")
        for name in item.files:
            posted = item.posted is not None and name in item.posted
            self.files.insert("", tk.END, iid=name, text=name,
                              values=("✓ posted" if posted else "",), tags=("posted",) if posted else ())

    # ------------------------------------------------------------- actions

    def publish(self):
        item = self._need_item()
        if item is None:
            return
        try:
            link = ch.publish(item)
        except (ch.PublishError, OSError) as e:
            messagebox.showerror("Publish", str(e), parent=self.root)
            return
        logger.info(f"Published {item.source} -> {link}")
        self.refresh()
        installed = self.root_dir is not None and ch.helper_state(self.root_dir) == "installed"
        hint = "" if installed else " Install the helper to see it in the Media Library."
        self.status_var.set(f"{item.name} linked to the local site: {link}.{hint}")

    def unpublish(self):
        item = self._need_item()
        if item is None or item.state not in (ch.LINKED, ch.BROKEN):
            return
        if not messagebox.askyesno(
                "Take off site",
                f"Take {item.name} off the site?\n\nOnly the link is removed; the files stay in the "
                f"project. The site's Media Library drops them the next time wp-admin is opened, so "
                f"pages that use them will miss those files.", parent=self.root):
            return
        try:
            ch.unpublish(item)
        except (ch.PublishError, OSError) as e:
            messagebox.showerror("Take off site", str(e), parent=self.root)
            return
        logger.info(f"Took {item.name} off {self.spec['site']}")
        self.refresh()

    def mark(self, posted: bool):
        item = self._need_item()
        if item is None or item.source is None:
            return
        names = list(self.files.selection()) or list(item.files)
        try:
            ch.mark_posted(item, names, posted)
        except OSError as e:
            messagebox.showerror("Mark posted", str(e), parent=self.root)
            return
        self.refresh()

    def open_source(self):
        item = self._need_item()
        if item is None:
            return
        target = item.source or item.folder
        if target is None or not open_path(str(target)):
            self.status_var.set("That folder isn't there.")

    def create_source(self):
        item = self._need_item()
        if item is None or item.folder is None:
            return
        path = ch.source_path_for(self.channel, item.folder)
        path.mkdir(parents=True, exist_ok=True)
        open_path(str(path))
        self.focus_folder = item.folder
        self.refresh()

    def install_helper(self):
        root = getattr(self, "root_dir", None)
        if root is None:
            return
        target = ch.helper_path(root)
        if not messagebox.askyesno(
                "Media Library helper",
                f"Copy the FastRack Media helper into this site?\n\n{target}\n\nIt's a must-use plugin "
                f"(no activation): opening wp-admin then adds the files FastRack published to the Media "
                f"Library. It never makes resized copies of them and never deletes them.",
                parent=self.root):
            return
        try:
            ch.install_helper(root)
        except OSError as e:
            messagebox.showerror("Media Library helper", str(e), parent=self.root)
            return
        logger.info(f"Installed FastRack Media helper in {target}")
        self.refresh()

    def open_media_library(self):
        webbrowser.open(f"{ch.site_url(self.spec['site'])}/wp-admin/upload.php?fastrack_sync=1")

    def _need_item(self) -> Optional[ch.Item]:
        item = self._selected_item()
        if item is None:
            self.status_var.set("Select a project first.")
        return item


def _same(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(str(a)) == os.path.normcase(str(b))


def run_order(channel, publish=(), off=(), helper=False, files=(), posted=True) -> int:
    """What was chosen on the page in FastRack (qml_hub/channel_tools.py). publish, off: ids of projects. files: [id, file] of each
    image that is posted, or isn't."""
    site, failed, done = ch.CHANNELS[channel]["site"], [], 0
    projects = {p["id"]: p for p in ProjectDatabase().get_all_projects("all")}
    if helper:
        root = ch.site_root(site)
        if root is None:
            shared_job.problem(f"The {site} site isn't on this computer")
            return 1
        ch.install_helper(root)
        shared_job.result(f"The {site} site has FastRack's helper now")
        return 0
    if files:
        for pid in {pid for pid, _name in files}:
            ch.mark_posted(ch.item_for(channel, projects[pid]), [name for p, name in files if p == pid], posted)
        shared_job.result(f"{shared_job.many(len(files), 'image')} marked as {'posted' if posted else 'not posted yet'}")
        return 0
    todo = [*((ch.publish, pid) for pid in publish), *((ch.unpublish, pid) for pid in off)]
    for i, (do, pid) in enumerate(todo):
        shared_job.progress(i, len(todo))
        try:
            item = ch.item_for(channel, projects[pid])
            do(item)
            logger.info(f"{do.__name__}: {item.source} -> {item.link}")
            done += 1
        except (ch.PublishError, OSError, KeyError) as why:
            failed.append(f"{projects[pid]['project_name'] if pid in projects else 'A project that is gone'}: {why}")
    if failed and not done:
        shared_job.problem(failed[0])
        return 1
    shared_job.result(f"{shared_job.many(done, 'project')} {'taken off the site' if off else 'on the site of this computer'}" + "".join(f". {why}" for why in failed),
                      attention=bool(failed))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    setup_shared_logging("business_channels")
    order = shared_job.order()
    if order is not None:
        return run_order(**order)
    parser = argparse.ArgumentParser(description="Publish finished work from a project.")
    parser.add_argument("project_folder", nargs="?", help="select this project")
    parser.add_argument("--channel", default="webshop", choices=sorted(ch.CHANNELS))
    args = parser.parse_args(argv)
    root = tk.Tk()
    apply_category_icon(root, "Business")
    ChannelsApp(root, channel=args.channel, project_folder=args.project_folder)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
