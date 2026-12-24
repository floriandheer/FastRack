"""
Photo extension for GenericFolderStructureCreator.

Photo projects are named by date/location/activity rather than client/project,
so this extension replaces the primary input row entirely and provides a
custom folder-name builder. There are no software chips and no specs file.

A photography project done for someone records that client in the project
database (the folder name stays Date_Location_Activity), so the project, its
contacts and its invoices share one client. Personal projects use "Personal".
"""

import os
import re
import sys
import tkinter as tk
from tkinter import messagebox

from shared_form_keyboard import (
    FORM_COLORS, add_name_validation,
    create_styled_checkbox, create_styled_entry, create_styled_label,
)
from shared_photo_import import (
    find_card_dcim, import_with_progress_window, load_delete_from_card,
    plan_import, save_delete_from_card,
)
from . import FolderStructureExtension

DEFAULT_SD_PATH = "" if sys.platform == "darwin" else r"G:\DCIM"      # a Mac's cards have a name, not a letter


def _sanitize(name):
    """Strip path-illegal characters and collapse whitespace."""
    cleaned = re.sub(r'[<>:"/\\|?*]', '', name)
    cleaned = re.sub(r'[^\w\s\-_.,&()]+', '', cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned)
    return cleaned.strip()


class PhotoExtension(FolderStructureExtension):
    def __init__(self, creator):
        super().__init__(creator)
        self.client_var = None
        self.location_var = None
        self.activity_var = None

    def build_main_inputs(self, parent_frame):
        parent_frame.columnconfigure(3, weight=1)
        parent_frame.columnconfigure(5, weight=1)
        parent_frame.columnconfigure(7, weight=1)

        create_styled_label(parent_frame, "Date:").grid(row=0, column=0, sticky="e", padx=(0, 5))
        date_entry = create_styled_entry(parent_frame, textvariable=self.creator.date_var, width=12)
        date_entry.grid(row=0, column=1, sticky="w", padx=(0, 20))

        create_styled_label(parent_frame, "Client:").grid(row=0, column=2, sticky="e", padx=(0, 5))
        self.client_var = tk.StringVar()
        add_name_validation(self.client_var)
        client_entry = None
        if getattr(self.creator, "project_db", None) is not None:
            try:
                from shared_autocomplete_widget import AutocompleteEntry
                client_entry = AutocompleteEntry(
                    parent_frame, db=self.creator.project_db, category="Photo",
                    textvariable=self.client_var, width=18, bg=FORM_COLORS["bg"],
                )
            except Exception:
                client_entry = None
        if client_entry is None:
            client_entry = create_styled_entry(parent_frame, textvariable=self.client_var, width=18)
        client_entry.grid(row=0, column=3, sticky="ew", padx=(0, 20))
        # Shared with the creator so its Personal checkbox fills in "Personal"
        # and restores the typed client, as in the other categories.
        self.creator.client_name_var = self.client_var
        self.creator.client_entry = client_entry

        create_styled_label(parent_frame, "Location:").grid(row=0, column=4, sticky="e", padx=(0, 5))
        self.location_var = tk.StringVar()
        location_entry = create_styled_entry(parent_frame, textvariable=self.location_var, width=18)
        location_entry.grid(row=0, column=5, sticky="ew", padx=(0, 20))

        create_styled_label(parent_frame, "Activity/People:").grid(row=0, column=6, sticky="e", padx=(0, 5))
        self.activity_var = tk.StringVar()
        activity_entry = create_styled_entry(parent_frame, textvariable=self.activity_var, width=18)
        activity_entry.grid(row=0, column=7, sticky="ew")

        for var in (self.location_var, self.activity_var):
            var.trace_add("write", lambda *a: self.creator.update_preview())

        # Photo doesn't have a project_name in the standard sense; use activity
        # so DB writes still get a useful project name. We synthesize via project
        # data overrides rather than sharing a StringVar.
        return [date_entry, client_entry, location_entry, activity_entry]

    def _is_personal(self):
        return self.creator.personal_var is not None and self.creator.personal_var.get()

    def _client(self):
        """The client as stored in the project database: "Personal" for a
        personal project, else the typed name resolved to the contact's
        abbreviation (the same key the other categories use)."""
        if self._is_personal():
            return "Personal"
        return self.creator._resolved_client_value().strip()

    def build_extra_widgets(self, parent_frame):
        card = find_card_dcim(DEFAULT_SD_PATH)
        self.import_var = tk.BooleanVar(value=card is not None)
        self.import_check = create_styled_checkbox(
            parent_frame, text="Import from card:", variable=self.import_var,
        )
        self.import_check.pack(side=tk.LEFT, padx=(0, 5))
        self.import_check.bind(
            "<Return>", lambda e: self.import_var.set(not self.import_var.get())
        )

        self.import_path_var = tk.StringVar(value=card or DEFAULT_SD_PATH)
        import_entry = create_styled_entry(parent_frame, textvariable=self.import_path_var, width=14)
        import_entry.pack(side=tk.LEFT)

        self.delete_var = tk.BooleanVar(value=load_delete_from_card())
        self.delete_check = create_styled_checkbox(
            parent_frame, text="Delete from card after copying", variable=self.delete_var,
        )
        self.delete_check.pack(side=tk.LEFT, padx=(10, 0))
        self.delete_check.bind(
            "<Return>", lambda e: self.delete_var.set(not self.delete_var.get())
        )
        return [self.import_check, import_entry, self.delete_check]

    def after_structure_created(self, project_dir):
        if not self.import_var.get():
            return
        source = self.import_path_var.get().strip()
        if not os.path.isdir(source):
            messagebox.showwarning("Import skipped", f"Source folder not found:\n{source}")
            return
        delete = self.delete_var.get()
        save_delete_from_card(delete)
        plan = plan_import(source, project_dir)
        if not plan.copies and not (delete and plan.in_project):
            messagebox.showinfo("Import", plan.summary())
            return
        result = import_with_progress_window(self.creator.root, plan, delete_from_card=delete)
        if result.errors:
            messagebox.showwarning(
                "Import finished with errors",
                result.summary() + "\n\n" + "\n".join(result.errors[:10]),
            )
        elif delete and (result.protected or result.write_protected):
            messagebox.showinfo("Import", result.summary())

    def build_folder_name(self):
        date = _sanitize(self.creator.date_var.get())
        location = _sanitize(self.location_var.get() if self.location_var else "")
        activity = _sanitize(self.activity_var.get() if self.activity_var else "")
        return f"{date}_{location}_{activity}"

    def validate_inputs(self):
        if not self.creator.date_var.get().strip():
            return "Please enter a date."
        if not self._is_personal():
            client = (self.client_var.get() if self.client_var else "").strip()
            if not client:
                return "Please enter the client, or tick Personal."
            if client.casefold() == "personal":
                return "Tick Personal for a personal project."
        if not self.location_var or not self.location_var.get().strip():
            return "Please enter a location."
        if not self.activity_var or not self.activity_var.get().strip():
            return "Please enter activity & people information."
        return None

    def build_metadata(self):
        return {
            "location": self.location_var.get().strip() if self.location_var else "",
            "activity": self.activity_var.get().strip() if self.activity_var else "",
        }

    def build_project_data_overrides(self):
        return {
            "client_name": self._client(),
            "project_name": self.activity_var.get().strip() if self.activity_var else "",
        }
