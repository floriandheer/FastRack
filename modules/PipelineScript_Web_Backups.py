"""Local backup history for a selected Web project."""
import _thread
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import backup_manager as storage
import project_identity
import shared_job
from shared_open_path import open_path
from shared_window_icon import apply_category_icon
from shared_project_db import ProjectDatabase
import web_backups


class BackupWindow:
    def __init__(self, root, project):
        self.root, self.project = root, project
        self.folder = web_backups.collection(project)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.busy = False
        apply_category_icon(root)
        root.title("Backup Manager")
        root.minsize(720, 390)
        root.geometry("810x490")
        root.protocol("WM_DELETE_WINDOW", self.close)
        body = ttk.Frame(root, padding=18)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=project["project_name"], font=("Segoe UI", 17, "bold")).pack(anchor="w")
        self.summary = ttk.Label(body)
        self.summary.pack(anchor="w", pady=(2, 12))
        actions = ttk.Frame(body)
        actions.pack(fill="x", pady=(0, 10))
        self.buttons = []
        def button(frame, label, command):
            b = ttk.Button(frame, text=label, command=command)
            b.pack(side="left", padx=(0, 6))
            self.buttons.append(b)
        if project["status"] == "active":
            button(actions, "Back up the site", lambda: self.create("dev"))
            button(actions, "Back up publish folder", lambda: self.create("pub"))
        button(actions, "Open folder", self.open_folder)
        button(actions, "Refresh", self.refresh)
        table = ttk.Frame(body)
        table.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(table, columns=("date", "kind", "size", "check"),
                                 show="headings", selectmode="browse")
        for key, title, width in zip(self.tree["columns"],
                                     ("Created", "Contents", "Size", "ZIP check"), (190, 160, 100, 145)):
            self.tree.heading(key, text=title, anchor="w")
            self.tree.column(key, width=width, minwidth=75)
        scroll = ttk.Scrollbar(table, command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(fill="both", expand=True)
        bottom = ttk.Frame(body)
        bottom.pack(fill="x", pady=(12, 0))
        button(bottom, "Check the backup", self.verify)
        button(bottom, "Restore as a copy…", self.extract)
        self.status = ttk.Label(body, wraplength=670)
        self.status.pack(anchor="w", pady=(10, 0))
        self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        dev = storage.history(self.folder, "dev")
        pub = storage.history(self.folder, "pub")
        self.summary.config(text=f"{len(dev)} development   •   {len(pub)} published")
        for stamp, path in sorted(dev + pub, reverse=True):
            info = path.stat()
            kind = "Development" if path.name.lower().startswith("dev_") else "Published"
            state = "Online only" if getattr(info, "st_file_attributes", 0) & 0x1000 else "Unchecked"
            item = self.tree.insert("", "end", values=(stamp.strftime("%Y-%m-%d  %H:%M:%S"),
                                    kind, f"{info.st_size/1048576:.1f} MB", state))
            self.rows[item] = path
        self.status.config(text=str(self.folder) if self.rows else "No backups yet for this website.")

    def open_folder(self):
        if not self.folder.is_dir() or not open_path(str(self.folder)):
            self.status.config(text="Backup folder is unavailable.")

    def run(self, action, completed):
        if self.busy:
            return
        self.busy = True
        for button in self.buttons:
            button.state(["disabled"])
        self.status.config(text="Working… Online files may need to download.")
        future = self.pool.submit(action)
        def poll():
            if not future.done():
                self.root.after(100, poll)
                return
            self.busy = False
            for button in self.buttons:
                button.state(["!disabled"])
            try:
                completed(future.result())
            except Exception as exc:
                self.status.config(text=str(exc))
                messagebox.showerror("Backup operation failed", str(exc), parent=self.root)
        self.root.after(100, poll)

    def create(self, kind):
        def done(result):
            self.refresh()
            self.status.config(text=f"Backup verified. {result}")
        self.run(lambda: web_backups.create(self.project, kind), done)

    def selected(self):
        selection = self.tree.selection()
        if not selection:
            self.status.config(text="Select a backup first.")
            return None
        return selection[0]

    def verify(self):
        item = self.selected()
        if item:
            path = self.rows[item]
            def done(count):
                self.tree.set(item, "check", "Verified")
                self.status.config(text=f"All {count} files passed the ZIP integrity check.")
            self.run(lambda: storage.verify(path), done)

    def extract(self):
        item = self.selected()
        if item:
            parent = filedialog.askdirectory(parent=self.root, title="Choose where to create a new copy")
            if parent:
                path = self.rows[item]
                self.run(lambda: storage.restore_copy(path, parent),
                         lambda dest: self.status.config(text=f"Extracted to {dest}. No database was imported."))

    def close(self):
        if self.busy:
            self.status.config(text="Wait for the current operation to finish before closing.")
            return
        self.pool.shutdown(wait=False)
        self.root.destroy()


def website(folder):
    """The project of this folder."""
    folder = Path(folder)
    project = ProjectDatabase().get_project_by_id(project_identity.read(folder))
    if not project or project["project_type"] != "Web" or not folder.samefile(project_identity.folder_path(project["path"])):
        raise ValueError("Select a registered website and sync its folder first.")
    return project


def run_order(folder, create=(), check="", restore="", into=""):
    """What was chosen on the page in FastRack (qml_hub/web_tools.py). create: "dev", "pub". check, restore: a backup; into: the folder
    that gets the copy."""
    shared_job.on_stop(_thread.interrupt_main, seconds=20)      # like Ctrl+C: a half backup goes too
    try:
        if check:
            shared_job.progress(0, 0, "Reading the whole backup")
            shared_job.result(f"This backup is fine: {shared_job.many(storage.verify(check), 'file')}")
        elif restore:
            shared_job.progress(0, 0, "Unpacking the backup")
            to = storage.restore_copy(restore, into)
            shared_job.result(f"Restored in {to}. No database was imported")
        else:
            project = website(folder)
            for i, kind in enumerate(create):
                shared_job.progress(i, len(create), "Backing up the site" if kind == "dev" else "Backing up what was published")
                print(web_backups.create(project, kind, print))
            shared_job.result(f"{shared_job.many(len(create), 'backup')} made and checked")
    except KeyboardInterrupt:
        shared_job.result("Stopped")
        return 1
    except Exception as why:            # what is wrong is said in words by what these call
        shared_job.problem(str(why))
        return 1
    return 0


def main():
    order = shared_job.order()
    if order is not None:
        return run_order(sys.argv[1], **order)
    root = tk.Tk()
    root.withdraw()
    try:
        BackupWindow(root, website(sys.argv[1]))
    except Exception as exc:
        messagebox.showerror("Cannot open website backups", str(exc), parent=root)
        root.destroy()
        return
    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    sys.exit(main())
