"""
Traktor Sync Import - the Import tab: bring an exported DJ Library folder and XML into place.
"""

import os
import datetime
import threading
import shutil
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import shared_job
from shared_color_button import ColorButton
from traktor_sync_config import VALID_EXTENSIONS, detect_import_source
from traktor_sync_names import forget_names
from shared_logging import get_logger

logger = get_logger("traktor_sync")


class ImportTabMixin:
    """Import tab and its background copy."""

    # ------------------------------------------------------------------
    # Import tab: bring a DJ Library folder + XML exported (by this same
    # tool, on another machine) into this machine's own DJ Library.
    # ------------------------------------------------------------------

    def create_import_tab(self, tab):
        tab.columnconfigure(0, weight=1)

        # --- Source ---
        source_frame = ttk.LabelFrame(tab, text="Source: folder to import from (e.g. a USB stick or shared folder)")
        source_frame.grid(row=0, column=0, sticky="ew", padx=5, pady=5)
        source_frame.columnconfigure(1, weight=1)

        ttk.Label(source_frame, text="Folder:").grid(row=0, column=0, sticky="w", padx=10, pady=10)
        self.import_source_dir_var = tk.StringVar()
        self._import_autodetect_after_id = None
        self.import_source_dir_var.trace_add('write', lambda *a: self._schedule_import_autodetect())
        ttk.Entry(source_frame, textvariable=self.import_source_dir_var, width=50).grid(row=0, column=1, sticky="ew", padx=5, pady=10)
        ttk.Button(source_frame, text="Browse", command=self._browse_import_source).grid(row=0, column=2, padx=5, pady=10)

        self.import_info_var = tk.StringVar(value="No folder selected")
        ttk.Label(source_frame, textvariable=self.import_info_var, foreground="gray", wraplength=820, justify="left").grid(
            row=1, column=0, columnspan=3, sticky="w", padx=10, pady=(0, 10)
        )

        # --- Destination ---
        dest_frame = ttk.LabelFrame(tab, text="Destination")
        dest_frame.grid(row=1, column=0, sticky="ew", padx=5, pady=5)
        dest_frame.columnconfigure(0, weight=1)
        self.import_dest_info_var = tk.StringVar()
        ttk.Label(dest_frame, textvariable=self.import_dest_info_var, foreground="gray", wraplength=820, justify="left").grid(
            row=0, column=0, sticky="w", padx=10, pady=(10, 0)
        )
        ttk.Label(
            dest_frame, text="Set on the Export tab (DJ Library Folder / Export XML).",
            foreground="gray", font=("Arial", 8),
        ).grid(row=1, column=0, sticky="w", padx=10, pady=(0, 10))

        # --- Options ---
        options_frame = ttk.LabelFrame(tab, text="Options")
        options_frame.grid(row=2, column=0, sticky="ew", padx=5, pady=5)

        ttk.Label(options_frame, text="For files that already exist:", font=('', 9, 'bold')).grid(
            row=0, column=0, sticky="w", padx=10, pady=(10, 2)
        )

        file_mode_frame = ttk.Frame(options_frame)
        file_mode_frame.grid(row=1, column=0, sticky="w", padx=30, pady=(2, 10))

        self.import_skip_existing_var = tk.BooleanVar(value=True)
        self.import_overwrite_all_var = tk.BooleanVar(value=False)

        def on_import_skip_toggle():
            if self.import_skip_existing_var.get():
                self.import_overwrite_all_var.set(False)
            elif not self.import_overwrite_all_var.get():
                self.import_skip_existing_var.set(True)

        def on_import_overwrite_toggle():
            if self.import_overwrite_all_var.get():
                self.import_skip_existing_var.set(False)
            elif not self.import_skip_existing_var.get():
                self.import_overwrite_all_var.set(True)

        ttk.Checkbutton(
            file_mode_frame, text="⏭  Skip existing files", variable=self.import_skip_existing_var,
            command=on_import_skip_toggle,
        ).grid(row=0, column=0, sticky="w", padx=(0, 20))
        ttk.Checkbutton(
            file_mode_frame, text="♻  Overwrite files", variable=self.import_overwrite_all_var,
            command=on_import_overwrite_toggle,
        ).grid(row=0, column=1, sticky="w")

        # --- Actions (in the action bar under the header) ---
        tab.rowconfigure(4, weight=1)

        self.import_btn = ColorButton(self.action_bar.group("import"), text="Import", command=self.start_import,
                                       width=15, bg="#c0392b", fg="white", font=('', 9, 'bold'), state=tk.DISABLED)
        self.import_btn.pack(side=tk.LEFT)

        # --- Log ---
        log_frame = ttk.LabelFrame(tab, text="Import Log")
        log_frame.grid(row=4, column=0, sticky="nsew", padx=5, pady=(0, 5))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self.import_text = tk.Text(log_frame, wrap=tk.WORD, height=8, font=("Consolas", 9))
        self.import_text.grid(row=0, column=0, sticky="nsew")
        import_log_scroll = ttk.Scrollbar(log_frame, command=self.import_text.yview)
        import_log_scroll.grid(row=0, column=1, sticky="ns")
        self.import_text.config(yscrollcommand=import_log_scroll.set)

    def _browse_import_source(self):
        directory = filedialog.askdirectory(title="Select folder to import from")
        if directory:
            self.import_source_dir_var.set(directory)

    def _schedule_import_autodetect(self, delay=400):
        """Debounced auto-detect of the DJ Library folder/XML when the import
        source folder path changes."""
        if self._import_autodetect_after_id is not None:
            try:
                self.root.after_cancel(self._import_autodetect_after_id)
            except Exception:
                pass
        self._import_autodetect_after_id = self.root.after(delay, self._run_import_autodetect)

    def _run_import_autodetect(self):
        self._import_autodetect_after_id = None
        source_dir = self.import_source_dir_var.get()
        dj_library_dir, xml_path = detect_import_source(source_dir)
        self._import_detected_dj_library_dir = dj_library_dir
        self._import_detected_xml_path = xml_path

        if not source_dir:
            self.import_info_var.set("No folder selected")
            self.import_btn.config(state=tk.DISABLED)
            return
        if not os.path.isdir(source_dir):
            self.import_info_var.set("Folder not found")
            self.import_btn.config(state=tk.DISABLED)
            return

        parts = []
        if dj_library_dir:
            try:
                track_count = sum(
                    1 for f in os.listdir(dj_library_dir)
                    if os.path.isfile(os.path.join(dj_library_dir, f))
                    and os.path.splitext(f)[1].lower() in VALID_EXTENSIONS
                )
            except OSError:
                track_count = 0
            parts.append(f"DJ Library folder: {dj_library_dir} ({track_count} track(s))")
        else:
            parts.append("DJ Library folder: not found")

        parts.append(f"XML: {os.path.basename(xml_path)}" if xml_path else "XML: not found")
        self.import_info_var.set(" | ".join(parts))
        self.import_btn.config(state=tk.NORMAL if (dj_library_dir and xml_path) else tk.DISABLED)

    def _update_import_destination_info(self):
        if not hasattr(self, "import_dest_info_var"):
            return
        dj_library = self.dj_library_var.get() if hasattr(self, "dj_library_var") else ""
        export_xml = self.export_xml_var.get() if hasattr(self, "export_xml_var") else ""
        if dj_library and export_xml:
            self.import_dest_info_var.set(f"Will import into: {dj_library}\nXML target: {export_xml}")
        else:
            self.import_dest_info_var.set("Set the DJ Library Folder and Export XML path on the Export tab first.")

    def start_import(self):
        if self.importing or self.syncing:
            return

        dj_library_dir = self._import_detected_dj_library_dir
        xml_path = self._import_detected_xml_path
        if not dj_library_dir or not os.path.isdir(dj_library_dir):
            messagebox.showerror("Import", "No DJ Library folder detected in that source folder.")
            return
        if not xml_path or not os.path.exists(xml_path):
            messagebox.showerror("Import", "No DJ Library.xml found in that source folder.")
            return

        dest_dj_library = self.dj_library_var.get()
        dest_xml = self.export_xml_var.get()
        if not dest_dj_library or not dest_xml:
            messagebox.showerror("Import", "Set the DJ Library Folder and Export XML path on the Export tab first.")
            return

        self.import_btn.config(state=tk.DISABLED)
        self.importing = True
        self.import_text.delete(1.0, tk.END)

        thread = threading.Thread(
            target=self._import_process,
            args=(dj_library_dir, xml_path, dest_dj_library, dest_xml),
            daemon=True,
        )
        thread.start()

    def _import_process(self, source_dj_library_dir, source_xml_path, dest_dj_library, dest_xml):
        try:
            skip_existing = self.import_skip_existing_var.get()
            os.makedirs(dest_dj_library, exist_ok=True)
            forget_names(dest_dj_library)   # these files were named by another computer's syncs

            self.append_to_text_widget(self.import_text, f"Importing from: {source_dj_library_dir}\n")
            self.append_to_text_widget(self.import_text, f"Into: {dest_dj_library}\n\n")

            try:
                filenames = sorted(os.listdir(source_dj_library_dir))
            except OSError as e:
                self.append_to_text_widget(self.import_text, f"Error reading source folder: {e}\n")
                filenames = []

            copied = 0
            skipped = 0
            errors = 0
            for i, filename in enumerate(filenames):
                if self.cancel_requested:
                    raise shared_job.Stopped
                shared_job.progress(i, len(filenames))
                src_file = os.path.join(source_dj_library_dir, filename)
                if not os.path.isfile(src_file):
                    continue
                dest_file = os.path.join(dest_dj_library, filename)
                if skip_existing and os.path.exists(dest_file):
                    skipped += 1
                    continue
                try:
                    shutil.copy2(src_file, dest_file)
                    copied += 1
                except Exception as e:
                    errors += 1
                    self.append_to_text_widget(self.import_text, f"Error copying {filename}: {e}\n")

            self.counts = {"copied": copied, "unchanged": skipped, "failed": errors}
            self.append_to_text_widget(
                self.import_text, f"\nCopied {copied} file(s), skipped {skipped} existing, {errors} error(s)\n"
            )

            # Bring in the updated XML manifest, backing up whatever was there first.
            if os.path.exists(dest_xml):
                timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
                backup_path = f"{dest_xml}.bak-{timestamp}"
                shutil.copy2(dest_xml, backup_path)
                self.append_to_text_widget(self.import_text, f"Backed up existing XML to: {backup_path}\n")

            shutil.copy2(source_xml_path, dest_xml)
            self.append_to_text_widget(self.import_text, f"Copied XML to: {dest_xml}\n")

            self.status_var.set("Import complete!")
            self.append_to_text_widget(self.import_text, "\nImport complete.\n")
            self.root.after(0, lambda: messagebox.showinfo(
                "Import Complete", f"Copied {copied} file(s) ({skipped} skipped, {errors} error(s))."
            ))
            self.config_manager.update_settings(last_mode="import")
            self.root.after(0, self._save_settings_silent)

        except shared_job.Stopped:
            message = "Files already copied stay in the DJ Library. The XML was not changed."
            self.append_to_text_widget(self.import_text, f"\nStopped. {message}\n")
            self.status_var.set("Import stopped")
            self.root.after(0, lambda: messagebox.showinfo("Import Stopped", message))
        except Exception as e:
            error_msg = f"Error during import: {e}"
            logger.error(error_msg)
            self.append_to_text_widget(self.import_text, f"\n{error_msg}\n")
            self.status_var.set("Error during import")
            self.root.after(0, lambda: messagebox.showerror("Import Error", error_msg))
        finally:
            self.root.after(0, self._enable_import_button)
            self.importing = False

    def _enable_import_button(self):
        self.import_btn.config(state=tk.NORMAL)
