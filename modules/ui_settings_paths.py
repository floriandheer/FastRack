"""
UI Settings Paths - the Paths and Software tabs.
"""

import tkinter as tk
from tkinter import ttk, font

from ui_theme import COLORS, CATEGORY_COLORS
from shared_color_button import make_button


class PathsSettingsMixin:
    """Work drives, category folders and software paths."""

    def _build_paths_tab(self, parent):
        """Build the Paths settings tab."""
        canvas = tk.Canvas(parent, bg=COLORS["bg_primary"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        content_frame = tk.Frame(canvas, bg=COLORS["bg_primary"])

        content_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        win_id_paths = canvas.create_window((0, 0), window=content_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind("<Configure>", lambda e, wid=win_id_paths: canvas.itemconfig(wid, width=e.width))


        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, pady=10)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, pady=10)

        # === DRIVE CONFIGURATION SECTION ===
        drive_section = tk.LabelFrame(
            content_frame,
            text=" Drive Configuration ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            padx=15,
            pady=10
        )
        drive_section.pack(fill=tk.X, padx=20, pady=(0, 15))

        # Active Drive row
        work_frame = tk.Frame(drive_section, bg=COLORS["bg_card"])
        work_frame.pack(fill=tk.X, pady=5)

        tk.Label(
            work_frame,
            text="Active Drive:",
            font=font.Font(family="Segoe UI", size=10),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            width=15,
            anchor="w"
        ).pack(side=tk.LEFT)

        self.work_drive_var = tk.StringVar(value=self.settings.get_work_drive())
        work_entry = tk.Entry(
            work_frame,
            textvariable=self.work_drive_var,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            width=30
        )
        work_entry.pack(side=tk.LEFT, padx=(0, 10))
        work_entry.bind('<KeyRelease>', lambda e: self._validate_paths())

        self.work_status_label = tk.Label(
            work_frame,
            text="",
            font=font.Font(family="Segoe UI", size=9),
            bg=COLORS["bg_card"],
            width=25,
            anchor="w"
        )
        self.work_status_label.pack(side=tk.LEFT)

        # Help text for work drive
        tk.Label(
            drive_section,
            text="Mapped via VisualSubst to your active projects directory",
            font=font.Font(family="Segoe UI", size=9, slant="italic"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"]
        ).pack(anchor="w", padx=(15 * 10, 0), pady=(0, 5))

        # Active Base row
        active_frame = tk.Frame(drive_section, bg=COLORS["bg_card"])
        active_frame.pack(fill=tk.X, pady=5)

        tk.Label(
            active_frame,
            text="Active Base:",
            font=font.Font(family="Segoe UI", size=10),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            width=15,
            anchor="w"
        ).pack(side=tk.LEFT)

        self.active_base_var = tk.StringVar(value=self.settings.get_active_base())
        active_entry = tk.Entry(
            active_frame,
            textvariable=self.active_base_var,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            width=30
        )
        active_entry.pack(side=tk.LEFT, padx=(0, 10))
        active_entry.bind('<KeyRelease>', lambda e: self._validate_paths())

        browse_active_btn = make_button(
            active_frame,
            text="Browse",
            command=self._browse_active,
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT,
            cursor="hand2",
            padx=10
        )
        browse_active_btn.pack(side=tk.LEFT, padx=(0, 10))

        self.active_status_label = tk.Label(
            active_frame,
            text="",
            font=font.Font(family="Segoe UI", size=9),
            bg=COLORS["bg_card"],
            width=20,
            anchor="w"
        )
        self.active_status_label.pack(side=tk.LEFT)

        tk.Label(
            drive_section,
            text="Real path the active drive maps to (e.g. D:\\_work\\Active)",
            font=font.Font(family="Segoe UI", size=9, slant="italic"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"]
        ).pack(anchor="w", padx=(15 * 10, 0), pady=(0, 5))

        # Archive Base row
        archive_frame = tk.Frame(drive_section, bg=COLORS["bg_card"])
        archive_frame.pack(fill=tk.X, pady=5)

        tk.Label(
            archive_frame,
            text="Archive Base:",
            font=font.Font(family="Segoe UI", size=10),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            width=15,
            anchor="w"
        ).pack(side=tk.LEFT)

        self.archive_base_var = tk.StringVar(value=self.settings.get_archive_base())
        archive_entry = tk.Entry(
            archive_frame,
            textvariable=self.archive_base_var,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            width=30
        )
        archive_entry.pack(side=tk.LEFT, padx=(0, 10))
        archive_entry.bind('<KeyRelease>', lambda e: self._validate_paths())

        browse_btn = make_button(
            archive_frame,
            text="Browse",
            command=self._browse_archive,
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT,
            cursor="hand2",
            padx=10
        )
        browse_btn.pack(side=tk.LEFT, padx=(0, 10))

        self.archive_status_label = tk.Label(
            archive_frame,
            text="",
            font=font.Font(family="Segoe UI", size=9),
            bg=COLORS["bg_card"],
            width=20,
            anchor="w"
        )
        self.archive_status_label.pack(side=tk.LEFT)

        tk.Label(
            drive_section,
            text="Root directory for completed and archived projects",
            font=font.Font(family="Segoe UI", size=9, slant="italic"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"]
        ).pack(anchor="w", padx=(15 * 10, 0), pady=(0, 5))

        # === SOFTWARE TOOLS SECTION ===
        tools_section = tk.LabelFrame(
            content_frame,
            text=" Software Tools ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            padx=15,
            pady=10
        )
        tools_section.pack(fill=tk.X, padx=20, pady=(0, 15))

        # Mapped Software Path row
        mapped_sw_frame = tk.Frame(tools_section, bg=COLORS["bg_card"])
        mapped_sw_frame.pack(fill=tk.X, pady=5)

        tk.Label(
            mapped_sw_frame,
            text="Software (NAS):",
            font=font.Font(family="Segoe UI", size=10),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            width=15,
            anchor="w"
        ).pack(side=tk.LEFT)

        self.mapped_sw_var = tk.StringVar(value=self.settings.get_mapped_software_path())
        mapped_sw_entry = tk.Entry(
            mapped_sw_frame,
            textvariable=self.mapped_sw_var,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            width=30
        )
        mapped_sw_entry.pack(side=tk.LEFT, padx=(0, 10))

        make_button(
            mapped_sw_frame,
            text="Browse",
            command=lambda: self._browse_to_var(self.mapped_sw_var, "Select Software Sync Directory"),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT,
            cursor="hand2",
            padx=10
        ).pack(side=tk.LEFT, padx=(0, 10))

        self.mapped_sw_status_label = tk.Label(
            mapped_sw_frame,
            text="",
            font=font.Font(family="Segoe UI", size=9),
            bg=COLORS["bg_card"],
            width=20,
            anchor="w"
        )
        self.mapped_sw_status_label.pack(side=tk.LEFT)

        tk.Label(
            tools_section,
            text="Mapped drive path for software config sync (e.g. P:\\Software)",
            font=font.Font(family="Segoe UI", size=9, slant="italic"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"]
        ).pack(anchor="w", padx=(15 * 10, 0), pady=(0, 5))

        # Hardware path row: one folder per device, for the Data Manager
        hardware_frame = tk.Frame(tools_section, bg=COLORS["bg_card"])
        hardware_frame.pack(fill=tk.X, pady=5)
        tk.Label(
            hardware_frame,
            text="Hardware:",
            font=font.Font(family="Segoe UI", size=10),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            width=15,
            anchor="w"
        ).pack(side=tk.LEFT)
        self.mapped_hw_var = tk.StringVar(value=self.settings.get_mapped_hardware_path())
        tk.Entry(
            hardware_frame,
            textvariable=self.mapped_hw_var,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            width=30
        ).pack(side=tk.LEFT, padx=(0, 10))
        make_button(
            hardware_frame,
            text="Browse",
            command=lambda: self._browse_to_var(self.mapped_hw_var, "Select Hardware Directory"),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT,
            cursor="hand2",
            padx=10
        ).pack(side=tk.LEFT, padx=(0, 10))
        tk.Label(
            tools_section,
            text="One folder per device: drivers, preference backups, manuals (e.g. P:\\Hardware). "
                 "Blank: Hardware next to the software path",
            font=font.Font(family="Segoe UI", size=9, slant="italic"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"]
        ).pack(anchor="w", padx=(15 * 10, 0), pady=(0, 5))

        # Launchers Base Path row
        launchers_frame = tk.Frame(tools_section, bg=COLORS["bg_card"])
        launchers_frame.pack(fill=tk.X, pady=5)

        tk.Label(
            launchers_frame,
            text="Launchers Path:",
            font=font.Font(family="Segoe UI", size=10),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            width=15,
            anchor="w"
        ).pack(side=tk.LEFT)

        self.launchers_var = tk.StringVar(value=self.settings.get_launchers_base_path())
        launchers_entry = tk.Entry(
            launchers_frame,
            textvariable=self.launchers_var,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            width=30
        )
        launchers_entry.pack(side=tk.LEFT, padx=(0, 10))

        make_button(
            launchers_frame,
            text="Browse",
            command=lambda: self._browse_to_var(self.launchers_var, "Select Launchers Directory"),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT,
            cursor="hand2",
            padx=10
        ).pack(side=tk.LEFT, padx=(0, 10))

        self.launchers_status_label = tk.Label(
            launchers_frame,
            text="",
            font=font.Font(family="Segoe UI", size=9),
            bg=COLORS["bg_card"],
            width=20,
            anchor="w"
        )
        self.launchers_status_label.pack(side=tk.LEFT)

        tk.Label(
            tools_section,
            text="Base path for portable software launchers",
            font=font.Font(family="Segoe UI", size=9, slant="italic"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"]
        ).pack(anchor="w", padx=(15 * 10, 0), pady=(0, 5))

        # === BUSINESS / INVOICING SECTION ===
        business_section = tk.LabelFrame(
            content_frame,
            text=" Business / Invoicing ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            padx=15,
            pady=10
        )
        business_section.pack(fill=tk.X, padx=20, pady=(0, 15))

        # Boekhouding base row
        boek_frame = tk.Frame(business_section, bg=COLORS["bg_card"])
        boek_frame.pack(fill=tk.X, pady=5)

        tk.Label(
            boek_frame,
            text="Boekhouding Path:",
            font=font.Font(family="Segoe UI", size=10),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            width=15,
            anchor="w"
        ).pack(side=tk.LEFT)

        self.boekhouding_base_var = tk.StringVar(value=self.settings.get_boekhouding_base_explicit())
        boek_entry = tk.Entry(
            boek_frame,
            textvariable=self.boekhouding_base_var,
            font=font.Font(family="Segoe UI", size=10),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            width=30
        )
        boek_entry.pack(side=tk.LEFT, padx=(0, 10))
        boek_entry.bind('<KeyRelease>', lambda e: self._validate_paths())

        make_button(
            boek_frame,
            text="Browse",
            command=lambda: self._browse_to_var(self.boekhouding_base_var, "Select Boekhouding/Invoices Directory"),
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT,
            cursor="hand2",
            padx=10
        ).pack(side=tk.LEFT, padx=(0, 10))

        make_button(
            boek_frame,
            text="Use default",
            command=self._clear_boekhouding_base,
            bg=COLORS["bg_secondary"],
            fg=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=9),
            relief=tk.FLAT,
            cursor="hand2",
            padx=10
        ).pack(side=tk.LEFT, padx=(0, 10))

        self.boekhouding_status_label = tk.Label(
            boek_frame,
            text="",
            font=font.Font(family="Segoe UI", size=9),
            bg=COLORS["bg_card"],
            anchor="w"
        )
        self.boekhouding_status_label.pack(side=tk.LEFT)

        tk.Label(
            business_section,
            text=("Root folder where invoices are filed/linked from (Invoice Manager, "
                  "WooCommerce order linking). Leave blank to use the default: "
                  "<Active Base>\\_LIBRARY\\Boekhouding"),
            font=font.Font(family="Segoe UI", size=9, slant="italic"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"],
            wraplength=600,
            justify="left",
        ).pack(anchor="w", padx=(15 * 10, 0), pady=(0, 5))

        # === CATEGORY PATHS SECTION ===
        paths_section = tk.LabelFrame(
            content_frame,
            text=" Category Paths ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_card"],
            padx=15,
            pady=10
        )
        paths_section.pack(fill=tk.BOTH, expand=True, padx=20, pady=(0, 15))

        # Header row
        header_row = tk.Frame(paths_section, bg=COLORS["bg_card"])
        header_row.pack(fill=tk.X, pady=(0, 5))

        tk.Label(
            header_row,
            text="Category",
            font=font.Font(family="Segoe UI", size=9, weight="bold"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"],
            width=12,
            anchor="w"
        ).pack(side=tk.LEFT)

        tk.Label(
            header_row,
            text="Active Path",
            font=font.Font(family="Segoe UI", size=9, weight="bold"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"],
            width=25,
            anchor="w"
        ).pack(side=tk.LEFT, padx=(10, 0))

        tk.Label(
            header_row,
            text="Archive Path",
            font=font.Font(family="Segoe UI", size=9, weight="bold"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"],
            width=30,
            anchor="w"
        ).pack(side=tk.LEFT, padx=(10, 0))

        # Separator
        sep = tk.Frame(paths_section, bg=COLORS["border"], height=1)
        sep.pack(fill=tk.X, pady=5)

        # Category rows
        self.category_labels = {}
        for category in self.settings.get_ordered_categories():
            row = tk.Frame(paths_section, bg=COLORS["bg_card"])
            row.pack(fill=tk.X, pady=2)

            # Category name with color indicator
            cat_color = CATEGORY_COLORS.get(category.upper(), COLORS["text_primary"])
            cat_label = tk.Label(
                row,
                text=f"  {category}",
                font=font.Font(family="Segoe UI", size=10),
                fg=cat_color,
                bg=COLORS["bg_card"],
                width=12,
                anchor="w"
            )
            cat_label.pack(side=tk.LEFT)

            # Work path (read-only, computed from drive + subpath)
            work_path = self.settings.get_work_path(category)
            work_label = tk.Label(
                row,
                text=work_path.replace('\\', '/'),
                font=font.Font(family="Consolas", size=9),
                fg=COLORS["text_primary"],
                bg=COLORS["bg_secondary"],
                width=25,
                anchor="w",
                padx=5
            )
            work_label.pack(side=tk.LEFT, padx=(10, 0))

            # Archive path
            archive_path = self.settings.get_archive_path(category)
            archive_label = tk.Label(
                row,
                text=archive_path.replace('\\', '/'),
                font=font.Font(family="Consolas", size=9),
                fg=COLORS["text_primary"],
                bg=COLORS["bg_secondary"],
                width=30,
                anchor="w",
                padx=5
            )
            archive_label.pack(side=tk.LEFT, padx=(10, 0))

            self.category_labels[category] = {
                "work": work_label,
                "archive": archive_label
            }

            # Show subcategories if any
            cat_config = self.settings.get_category_config(category)
            subcats = cat_config.get("subcategories", [])
            if subcats:
                for subcat in subcats:
                    sub_row = tk.Frame(paths_section, bg=COLORS["bg_card"])
                    sub_row.pack(fill=tk.X, pady=1)

                    tk.Label(
                        sub_row,
                        text=f"    {subcat}",
                        font=font.Font(family="Segoe UI", size=9),
                        fg=COLORS["text_secondary"],
                        bg=COLORS["bg_card"],
                        width=12,
                        anchor="w"
                    ).pack(side=tk.LEFT)

                    tk.Label(
                        sub_row,
                        text="(inherits)",
                        font=font.Font(family="Segoe UI", size=9, slant="italic"),
                        fg=COLORS["text_secondary"],
                        bg=COLORS["bg_card"]
                    ).pack(side=tk.LEFT, padx=(10, 0))

    def _build_software_tab(self, parent):
        """Build the Software Defaults settings tab."""
        # Scrollable frame for software settings
        canvas = tk.Canvas(parent, bg=COLORS["bg_primary"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg=COLORS["bg_primary"])

        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        win_id_sw = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind("<Configure>", lambda e, wid=win_id_sw: canvas.itemconfig(wid, width=e.width))


        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, pady=10)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, pady=10)

        # Store software entry widgets for saving
        self.software_entries = {}

        # Get current software defaults (flat dict)
        software_defaults = self.settings.get_software_defaults()

        # Software grouped by section for display (vertical layout)
        software_sections = [
            ("3D", ["houdini", "blender", "freecad", "alibre", "slicer", "printer"]),
            ("2D", ["affinity"]),
            ("FX", ["fusion", "after_effects"]),
            ("Realtime", ["godot", "resolume", "touchdesigner", "python", "platform", "renderer", "resolution"]),
            ("Audio", ["ableton", "reaper", "traktor"]),
        ]

        for section_label, software_list in software_sections:
            section = tk.LabelFrame(
                scrollable_frame,
                text=f" {section_label} ",
                font=font.Font(family="Segoe UI", size=11, weight="bold"),
                fg=COLORS["text_primary"],
                bg=COLORS["bg_card"],
                padx=15,
                pady=10
            )
            section.pack(fill=tk.X, padx=20, pady=(0, 15))

            for software in software_list:
                # Skip if already has an entry (e.g. touchdesigner appears in both)
                if software in self.software_entries:
                    continue

                current_value = software_defaults.get(software, "")
                label_text = software.replace("_", " ").title()

                row = tk.Frame(section, bg=COLORS["bg_card"])
                row.pack(fill=tk.X, pady=2)

                tk.Label(
                    row,
                    text=f"{label_text}:",
                    font=font.Font(family="Segoe UI", size=10),
                    fg=COLORS["text_secondary"],
                    bg=COLORS["bg_card"],
                    width=18,
                    anchor="w"
                ).pack(side=tk.LEFT)

                var = tk.StringVar(value=current_value)
                entry = tk.Entry(
                    row,
                    textvariable=var,
                    font=font.Font(family="Segoe UI", size=10),
                    bg=COLORS["bg_secondary"],
                    fg=COLORS["text_primary"],
                    insertbackground=COLORS["text_primary"],
                    width=20
                )
                entry.pack(side=tk.LEFT)

                self.software_entries[software] = var
