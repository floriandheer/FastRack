"""
UI Hub Notes - the notes button of the selected category.
"""

import os
import tkinter as tk
from tkinter import font

from ui_theme import COLORS
from ui_pipeline_categories import PIPELINE_CATEGORIES
from category_settings import has_settings as has_category_settings


class HubNotesMixin:
    """The notes button under the Tools list."""

    def _create_persistent_notes_button(self):
        """Create persistent Open Directory and Open Notes buttons (called once during setup)."""
        parent = self.notes_button_container

        # Notepad yellow colors (store for hover effects)
        self._notepad_bg = "#FFF9C4"  # Light yellow (notepad color)
        self._notepad_hover = "#E6E0B0"  # Darker yellow for hover (less bright, not more saturated)
        notepad_accent = "#FFD54F"  # Golden accent
        self._notepad_text_color = "#5D4037"  # Brown text for notepad feel

        # Folder button colors (blue theme)
        self._folder_bg = "#E3F2FD"  # Light blue
        self._folder_hover = "#C5D9E8"  # Darker blue for hover (less bright, not more saturated)
        folder_accent = "#2196F3"  # Blue accent
        self._folder_text_color = "#1565C0"  # Dark blue text

        # Store current category for click handler
        self._notes_category = None
        self._folder_path = None
        self._folder_category = None

        # === TOP BUTTON: Open Directory ===
        self._folder_btn_frame = tk.Frame(parent, bg=self._folder_bg, cursor="hand2")
        self._folder_btn_frame.pack(fill=tk.X, pady=(0, 4))

        # Left accent bar (blue)
        folder_accent_bar = tk.Frame(self._folder_btn_frame, bg=folder_accent, width=4)
        folder_accent_bar.pack(side=tk.LEFT, fill=tk.Y)

        # Content area
        self._folder_content = tk.Frame(self._folder_btn_frame, bg=self._folder_bg)
        self._folder_content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=10, pady=8)

        # Folder icon
        self._folder_icon = tk.Label(
            self._folder_content,
            text="📂",
            font=font.Font(family="Segoe UI Emoji", size=12),
            fg=self._folder_text_color,
            bg=self._folder_bg
        )
        self._folder_icon.pack(side=tk.LEFT)

        # Text label
        self._folder_label = tk.Label(
            self._folder_content,
            text="Open Directory",
            font=font.Font(family="Segoe UI", size=9),
            fg=self._folder_text_color,
            bg=self._folder_bg,
            anchor="w"
        )
        self._folder_label.pack(side=tk.LEFT, padx=(6, 0), fill=tk.X, expand=True)

        # Folder button hover effects
        def on_folder_enter(e):
            self._folder_btn_frame.configure(bg=self._folder_hover)
            self._folder_content.configure(bg=self._folder_hover)
            self._folder_icon.configure(bg=self._folder_hover)
            self._folder_label.configure(bg=self._folder_hover)
            # Show shortcut hint in status bar
            if hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text="Shortcut: G or 0")

        def on_folder_leave(e):
            self._folder_btn_frame.configure(bg=self._folder_bg)
            self._folder_content.configure(bg=self._folder_bg)
            self._folder_icon.configure(bg=self._folder_bg)
            self._folder_label.configure(bg=self._folder_bg)
            # Clear shortcut hint
            if hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text="")

        def on_folder_click(e):
            if self._folder_category:
                # Check if project tracker is in archive mode
                is_archive_mode = False
                if hasattr(self, 'project_tracker') and self.project_tracker:
                    if hasattr(self.project_tracker, 'filter_toggles'):
                        statuses = self.project_tracker._get_active_statuses()
                        is_archive_mode = statuses == {"archived"}

                if is_archive_mode:
                    # Open archive directory
                    archive_path = self.settings.get_archive_path(self._folder_category)
                    self.open_folder(archive_path)
                elif self._folder_path:
                    # Open active directory
                    self.open_folder(self._folder_path)

        for widget in [self._folder_btn_frame, self._folder_content, self._folder_icon, self._folder_label]:
            widget.bind("<Enter>", on_folder_enter)
            widget.bind("<Leave>", on_folder_leave)
            widget.bind("<Button-1>", on_folder_click)

        # === BOTTOM BUTTON: Open Notes ===
        self._notes_btn_frame = tk.Frame(parent, bg=self._notepad_bg, cursor="hand2")
        self._notes_btn_frame.pack(fill=tk.X, pady=(0, 5))

        # Left accent bar (golden)
        accent_bar = tk.Frame(self._notes_btn_frame, bg=notepad_accent, width=4)
        accent_bar.pack(side=tk.LEFT, fill=tk.Y)

        # Content area
        self._notes_content = tk.Frame(self._notes_btn_frame, bg=self._notepad_bg)
        self._notes_content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=10, pady=8)

        # Notepad icon
        self._notes_icon = tk.Label(
            self._notes_content,
            text="📝",
            font=font.Font(family="Segoe UI Emoji", size=12),
            fg=self._notepad_text_color,
            bg=self._notepad_bg
        )
        self._notes_icon.pack(side=tk.LEFT)

        # Text label (will be updated when category changes)
        self._notes_label = tk.Label(
            self._notes_content,
            text="Open Notes",
            font=font.Font(family="Segoe UI", size=9),
            fg=self._notepad_text_color,
            bg=self._notepad_bg,
            anchor="w"
        )
        self._notes_label.pack(side=tk.LEFT, padx=(6, 0), fill=tk.X, expand=True)

        # Notes button hover effects
        def on_notes_enter(e):
            self._notes_btn_frame.configure(bg=self._notepad_hover)
            self._notes_content.configure(bg=self._notepad_hover)
            self._notes_icon.configure(bg=self._notepad_hover)
            self._notes_label.configure(bg=self._notepad_hover)
            # Show shortcut hint in status bar
            if hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text="Shortcut: N or .")

        def on_notes_leave(e):
            self._notes_btn_frame.configure(bg=self._notepad_bg)
            self._notes_content.configure(bg=self._notepad_bg)
            self._notes_icon.configure(bg=self._notepad_bg)
            self._notes_label.configure(bg=self._notepad_bg)
            # Clear shortcut hint
            if hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text="")

        def on_notes_click(e):
            if self._notes_category:
                self.open_note(self._notes_category)

        for widget in [self._notes_btn_frame, self._notes_content, self._notes_icon, self._notes_label]:
            widget.bind("<Enter>", on_notes_enter)
            widget.bind("<Leave>", on_notes_leave)
            widget.bind("<Button-1>", on_notes_click)

        # === Category settings (only for categories that have any) ===
        self._cat_settings_bg = COLORS["bg_card"]
        self._cat_settings_btn = tk.Frame(parent, bg=self._cat_settings_bg, cursor="hand2")
        tk.Frame(self._cat_settings_btn, bg=COLORS["text_secondary"], width=4).pack(side=tk.LEFT, fill=tk.Y)
        cat_settings_content = tk.Frame(self._cat_settings_btn, bg=self._cat_settings_bg)
        cat_settings_content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=10, pady=8)
        cat_settings_icon = tk.Label(cat_settings_content, text="⚙️",
                                     font=font.Font(family="Segoe UI Emoji", size=12),
                                     fg=COLORS["text_primary"], bg=self._cat_settings_bg)
        cat_settings_icon.pack(side=tk.LEFT)
        self._cat_settings_label = tk.Label(cat_settings_content, text="Settings",
                                            font=font.Font(family="Segoe UI", size=9),
                                            fg=COLORS["text_primary"], bg=self._cat_settings_bg, anchor="w")
        self._cat_settings_label.pack(side=tk.LEFT, padx=(6, 0), fill=tk.X, expand=True)
        cat_settings_widgets = [self._cat_settings_btn, cat_settings_content,
                                cat_settings_icon, self._cat_settings_label]

        def on_cat_settings_hover(bg):
            for w in cat_settings_widgets:
                w.configure(bg=bg)

        def on_cat_settings_click(e):
            if self._notes_category:
                self.open_category_settings(self._notes_category)

        for widget in cat_settings_widgets:
            widget.bind("<Enter>", lambda e: on_cat_settings_hover(COLORS["bg_hover"]))
            widget.bind("<Leave>", lambda e: on_cat_settings_hover(self._cat_settings_bg))
            widget.bind("<Button-1>", on_cat_settings_click)

    def _update_notes_button(self, category_key):
        """Update the notes and folder buttons for the current category."""
        self._notes_category = category_key
        self._notes_label.configure(text=f"{category_key.title()} Notes")
        if has_category_settings(category_key):
            self._cat_settings_label.configure(text=f"{category_key.title()} Settings")
            self._cat_settings_btn.pack(fill=tk.X, pady=(0, 5), after=self._notes_btn_frame)
        else:
            self._cat_settings_btn.pack_forget()

        # Update folder button based on category's folder_path
        category_data = PIPELINE_CATEGORIES.get(category_key, {})
        folder_path = category_data.get('folder_path')

        if folder_path:
            # Categories that support _Personal subfolder
            categories_with_personal = ["visual", "realtime", "web", "photo"]

            # Treat "personal only" (just {"personal"}) as the personal-folder scope.
            personal_only = getattr(self, "current_scopes", set()) == {"personal"}

            # Adjust path based on current scope
            if personal_only and category_key.lower() in categories_with_personal:
                folder_path = os.path.join(folder_path, "_Personal")

            self._folder_path = folder_path
            self._folder_category = category_key
            # Show _Personal in label when in personal scope
            if personal_only and category_key.lower() in categories_with_personal:
                self._folder_label.configure(text=f"{category_key.title()} Personal")
            else:
                self._folder_label.configure(text=f"{category_key.title()} Directory")
            # Re-pack in correct order: folder button first, then notes button
            self._folder_btn_frame.pack(fill=tk.X, pady=(0, 4), before=self._notes_btn_frame)
        else:
            # Hide folder button for categories without folder_path (e.g., Data Manager)
            self._folder_path = None
            self._folder_category = None
            self._folder_btn_frame.pack_forget()
