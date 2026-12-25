import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import shared_job
from shared_logging import setup_logging
from shared_raw_cleanup import find_orphans
from shared_trash import BIN, TrashError, to_trash
from shared_window_icon import apply_category_icon


class PhotoRawCleanup:
    def __init__(self, root, initial_dir=None):
        self.root = root
        self.root.title("RAW Cleanup")
        self.root.geometry("800x600")
        self.root.minsize(700, 500)

        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        # Orphaned RAW files found by scan
        self.orphaned_files = []

        # Header
        header_frame = tk.Frame(self.root, bg="#2c3e50", height=60)
        header_frame.grid(row=0, column=0, sticky="ew")
        header_frame.grid_propagate(False)

        title_label = tk.Label(header_frame, text="RAW Cleanup",
                               font=("Arial", 16, "bold"), fg="white", bg="#2c3e50")
        title_label.place(relx=0.5, rely=0.5, anchor=tk.CENTER)

        # Main frame
        main_frame = ttk.Frame(self.root)
        main_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=10)
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(1, weight=1)

        # Controls frame
        controls_frame = ttk.LabelFrame(main_frame, text="Folder")
        controls_frame.grid(row=0, column=0, sticky="ew", padx=5, pady=5)
        controls_frame.columnconfigure(1, weight=1)

        ttk.Label(controls_frame, text="Directory:").grid(row=0, column=0, sticky="w", padx=10, pady=10)
        default_dir = initial_dir if initial_dir and os.path.isdir(initial_dir) else "E:/_photo"
        self.dir_var = tk.StringVar(value=default_dir)
        dir_entry = ttk.Entry(controls_frame, textvariable=self.dir_var, width=60)
        dir_entry.grid(row=0, column=1, sticky="ew", padx=5, pady=10)

        browse_btn = ttk.Button(controls_frame, text="Browse...", command=self.browse_folder)
        browse_btn.grid(row=0, column=2, padx=5, pady=10)

        self.recursive_var = tk.BooleanVar(value=True)
        recursive_check = ttk.Checkbutton(controls_frame, text="Include subfolders",
                                          variable=self.recursive_var)
        recursive_check.grid(row=1, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 10))

        btn_frame = ttk.Frame(controls_frame)
        btn_frame.grid(row=1, column=2, padx=5, pady=(0, 10))

        scan_btn = ttk.Button(btn_frame, text="Scan", command=self.scan_folder, padding=(20, 5))
        scan_btn.pack(side=tk.LEFT)

        # Results frame
        results_frame = ttk.LabelFrame(main_frame, text="Orphaned RAW Files (no matching JPG beside them, or above a RAW folder)")
        results_frame.grid(row=1, column=0, sticky="nsew", padx=5, pady=5)
        results_frame.rowconfigure(0, weight=1)
        results_frame.columnconfigure(0, weight=1)

        scrollbar = ttk.Scrollbar(results_frame)
        scrollbar.grid(row=0, column=1, sticky="ns")

        self.results_text = tk.Text(results_frame, wrap=tk.WORD,
                                    yscrollcommand=scrollbar.set, state=tk.DISABLED)
        self.results_text.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        scrollbar.config(command=self.results_text.yview)

        # Bottom buttons
        bottom_frame = ttk.Frame(main_frame)
        bottom_frame.grid(row=2, column=0, sticky="ew", padx=5, pady=5)

        self.delete_btn = ttk.Button(bottom_frame, text="Delete Orphaned RAW Files",
                                     command=self.delete_orphaned, state=tk.DISABLED,
                                     padding=(20, 10))
        self.delete_btn.pack(side=tk.RIGHT)

        # Status bar
        self.status_var = tk.StringVar(value="Ready — choose a folder and click Scan")
        self.status_bar = tk.Label(self.root, textvariable=self.status_var, bd=1,
                                   relief=tk.SUNKEN, anchor=tk.W)
        self.status_bar.grid(row=2, column=0, sticky="ew")

    def browse_folder(self):
        initial = self.dir_var.get()
        if not os.path.isdir(initial):
            initial = ""
        folder = filedialog.askdirectory(initialdir=initial, title="Select Photo Folder")
        if folder:
            self.dir_var.set(folder)

    def scan_folder(self):
        folder = self.dir_var.get().strip()
        if not os.path.isdir(folder):
            messagebox.showerror("Error", f"Directory does not exist:\n{folder}")
            return

        self.status_var.set("Scanning...")
        self.root.update_idletasks()

        self.orphaned_files = find_orphans(folder, self.recursive_var.get()).files

        # Display results
        self.results_text.config(state=tk.NORMAL)
        self.results_text.delete(1.0, tk.END)

        if self.orphaned_files:
            total_size = 0
            for f in self.orphaned_files:
                try:
                    total_size += os.path.getsize(f)
                except OSError:
                    pass
                rel = os.path.relpath(f, folder)
                self.results_text.insert(tk.END, f"{rel}\n")

            size_mb = total_size / (1024 * 1024)
            self.status_var.set(
                f"Found {len(self.orphaned_files)} orphaned RAW file(s) "
                f"({size_mb:.1f} MB) that can be deleted"
            )
            self.delete_btn.config(state=tk.NORMAL)
        else:
            self.results_text.insert(tk.END, "No orphaned RAW files found — all RAW files have a matching JPG.")
            self.status_var.set("Scan complete — nothing to clean up")
            self.delete_btn.config(state=tk.DISABLED)

        self.results_text.config(state=tk.DISABLED)

    def delete_orphaned(self):
        if not self.orphaned_files:
            return

        count = len(self.orphaned_files)
        if not messagebox.askyesno("RAW Cleanup", f"Move {count} RAW file(s) to the {BIN}?"):
            return

        try:
            errors = [f"{path}: {why}" for path, why in to_trash(self.orphaned_files)]
        except TrashError as e:
            messagebox.showerror("RAW Cleanup", str(e))
            return
        deleted = count - len(errors)

        self.orphaned_files.clear()
        self.delete_btn.config(state=tk.DISABLED)

        self.results_text.config(state=tk.NORMAL)
        self.results_text.delete(1.0, tk.END)

        if errors:
            self.results_text.insert(tk.END, f"Deleted {deleted} file(s). Errors:\n\n")
            for err in errors:
                self.results_text.insert(tk.END, f"{err}\n")
            self.status_var.set(f"Deleted {deleted}, {len(errors)} error(s)")
        else:
            self.results_text.insert(tk.END, f"Successfully deleted {deleted} RAW file(s).")
            self.status_var.set(f"Done — deleted {deleted} file(s)")

        self.results_text.config(state=tk.DISABLED)


def run_order(wanted):
    """Without a window: what was chosen on its page in FastRack, as far as those files still have no picture."""
    logger = setup_logging("photo_raw_cleanup")
    shared_job.on_stop(seconds=60)
    there = set(find_orphans(wanted["folder"], wanted["recursive"]).files)
    files = [f for f in wanted["files"] if f in there]
    try:
        failed = to_trash(files, lambda done, total: shared_job.progress(done, total))
    except TrashError as e:
        shared_job.problem(str(e))
        return 1
    except shared_job.Stopped:
        shared_job.result(f"Stopped. What was deleted is in the {BIN}")
        return 1
    left = {path for path, _why in failed}
    for path in files:
        if path not in left:
            logger.info(f"To the {BIN}: {path}")
    for path, why in failed:
        logger.warning(f"{path}: {why}")
    skipped = len(wanted["files"]) - len(files)
    shared_job.result(f"{shared_job.many(len(files) - len(failed), 'RAW file')} moved to the {BIN}"
                      + (f", {len(failed)} could not be moved" if failed else "")
                      + (f", {skipped} left alone: changed since you chose" if skipped else ""), attention=bool(failed or skipped))
    return 0


if __name__ == "__main__":
    chosen = shared_job.order()
    if chosen is not None:
        sys.exit(run_order(chosen))
    initial_dir = sys.argv[1] if len(sys.argv) > 1 else None
    root = tk.Tk()
    apply_category_icon(root)
    app = PhotoRawCleanup(root, initial_dir=initial_dir)
    root.mainloop()
