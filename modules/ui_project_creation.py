"""New Project button, keyboard subtype picker and embedded creation forms."""
import tkinter as tk
from tkinter import messagebox
from typing import Optional

import project_focus
from pipeline_categories import category_color
from shared_creator_registry import (
    get_creator_class, get_subtype_display_name, get_subtypes_for_category,
    has_multiple_subtypes, is_creative_category,
)
from shared_logging import get_logger
from ui_theme import make_flat_button

logger = get_logger("project_tracker")


class ProjectCreationMixin:
    """Host the category creator and restore the tracker layout on close."""

    FAB_SIZE = 44      # the green "+" square
    FAB_MARGIN = 16    # its distance from the list's bottom and the scrollbar

    def _init_creation(self):
        # Creation panel state management
        self.view_state = "PROJECT_LIST"  # "PROJECT_LIST", "SUBTYPE_SELECTION", "CREATION_FORM"
        self.creation_panel = None  # Frame for creation panel
        self.active_creator = None  # Current embedded creator instance
        self.fab_button = None  # Floating action button (green "+")

        # Subtype selection state (for keyboard navigation)
        self.subtype_buttons = []
        self.subtype_selected_index = 0
        self.subtype_category = None

    def _create_fab_button(self):
        """Create the floating action button for project creation."""
        # Create FAB as a fixed-size frame with label for precise control
        fab_size = self.FAB_SIZE  # Square size in pixels

        self.fab_button = tk.Frame(
            self.view_container,
            width=fab_size,
            height=fab_size,
            bg="#3fb950",
            cursor="hand2"
        )
        self.fab_button.pack_propagate(False)  # Prevent resizing based on content

        # Label with big plus sign centered in the frame
        self.fab_label = tk.Label(
            self.fab_button,
            text="+",
            font=("Arial", 34, "bold"),
            bg="#3fb950",
            fg="white",
            cursor="hand2"
        )
        self.fab_label.place(relx=0.5, rely=0.5, anchor="center")

        # Bind click events to both frame and label (use ButtonRelease for reliability)
        self.fab_button.bind("<ButtonRelease-1>", lambda e: self._on_fab_clicked())
        self.fab_label.bind("<ButtonRelease-1>", lambda e: self._on_fab_clicked())

        # Hover effects
        def on_enter(e):
            self.fab_button.configure(bg="#2ea043")
            self.fab_label.configure(bg="#2ea043")
            if self.hint_callback:
                self.hint_callback("Create New Project: Ctrl+N")

        def on_leave(e):
            self.fab_button.configure(bg="#3fb950")
            self.fab_label.configure(bg="#3fb950")
            if self.hint_callback:
                self.hint_callback("")

        self.fab_button.bind("<Enter>", on_enter)
        self.fab_button.bind("<Leave>", on_leave)
        self.fab_label.bind("<Enter>", on_enter)
        self.fab_label.bind("<Leave>", on_leave)

        # Fixed footer height (that of a header button), whatever it holds.
        sizer = tk.Label(self.count_bar, text="+", font=("Arial", 9, "bold"), padx=12, pady=4)
        self.count_bar.configure(height=sizer.winfo_reqheight())
        sizer.destroy()
        self.count_bar.pack_propagate(False)

        # Update FAB visibility (and place it) based on current category
        self._update_fab_visibility()

    def _place_fab(self):
        """Bottom-right of the list/grid, a fixed distance in from its edges
        and always left of the scrollbar (a relative 97%/97% position used to
        drift with the window size and overlap the scrollbar)."""
        grid = getattr(self, "view_mode", None) is not None and self.view_mode.get() == "grid"
        scrollbar = getattr(self, "_grid_scrollbar" if grid else "_list_scrollbar", None)
        bar = scrollbar.winfo_reqwidth() if scrollbar is not None else 0
        self.fab_button.place(relx=1.0, rely=1.0, anchor="se",
                              x=-(bar + self.FAB_MARGIN), y=-self.FAB_MARGIN)

    def _can_create_project(self) -> bool:
        """New projects can be made: one creative category, no form open."""
        return self.view_state == "PROJECT_LIST" and self._sole_creative_category() is not None

    def _sole_creative_category(self):
        """Return the single selected creative category, or None if not exactly one."""
        creative = [c for c in self.selected_categories if is_creative_category(c)]
        if len(creative) == 1 and len(self.selected_categories) == 1:
            return creative[0]
        return None

    def _update_fab_visibility(self):
        """Show/hide FAB based on current category and view state."""
        if self.fab_button is None:
            return

        # Only with exactly one creative category selected, and not while a
        # creation form is open.
        if self._can_create_project():
            self._place_fab()
            self.fab_button.lift()  # Ensure FAB stays on top
            self.fab_label.lift()   # Also lift the label
        else:
            self.fab_button.place_forget()

    def _on_fab_clicked(self):
        """Handle FAB button click."""
        # Prevent opening multiple panels - only allow one structure panel at a time
        if self.view_state != "PROJECT_LIST":
            return

        category = self._sole_creative_category()
        if category is None:
            messagebox.showinfo(
                "Select Category",
                "Please select exactly one creative category before creating a project."
            )
            return

        # Notify parent that creation is starting
        if self.creation_start_callback:
            self.creation_start_callback()

        # Check if category has multiple subtypes
        if has_multiple_subtypes(category):
            self._show_subtype_selection(category)
        else:
            # Single subtype - open form directly
            subtypes = get_subtypes_for_category(category)
            if subtypes:
                self._open_creation_form(category, subtypes[0])

    def _show_subtype_selection(self, category):
        """Show panel with subtype selection buttons."""
        self.view_state = "SUBTYPE_SELECTION"
        self._update_fab_visibility()

        # Hide the view container (list/grid views), count bar and details panel
        self.view_container.pack_forget()
        self.count_bar.pack_forget()
        self.details_frame.pack_forget()

        # Create selection panel
        self.creation_panel = tk.Frame(self.right_frame, bg="#1c2128")
        self.creation_panel.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Header with back button and category color
        header_color = category_color(category) or "#1c2128"
        header = tk.Frame(self.creation_panel, bg=header_color, height=50)
        header.pack(fill=tk.X)
        header.pack_propagate(False)

        back_btn = make_flat_button(
            header, "< Back", self._close_creation_panel,
            bg=header_color, fg="white", hover_fg="#cccccc", font=("Arial", 10),
        )
        back_btn.pack(side=tk.LEFT, padx=10, pady=10)

        header_label = tk.Label(
            header,
            text=f"Create New {category} Project",
            font=("Arial", 14, "bold"),
            fg="white",
            bg=header_color
        )
        header_label.pack(pady=15)

        # Buttons container - horizontal layout
        buttons_frame = tk.Frame(self.creation_panel, bg="#1c2128")
        buttons_frame.pack(expand=True, pady=30)

        # Store subtype buttons for keyboard navigation
        self.subtype_buttons = []
        self.subtype_selected_index = 0
        self.subtype_category = category

        # Create buttons for each subtype - horizontally spaced
        subtypes = get_subtypes_for_category(category)
        for idx, subtype in enumerate(subtypes):
            display_name = get_subtype_display_name(subtype)
            btn = make_flat_button(
                buttons_frame, display_name,
                lambda s=subtype: self._open_creation_form(category, s),
                bg="#238636", fg="white", hover_bg="#2ea043", font=("Arial", 12),
                padx=20, pady=10,
            )
            btn.pack(side=tk.LEFT, padx=10)
            self.subtype_buttons.append({"button": btn, "subtype": subtype})

        # Highlight first button by default
        self._update_subtype_selection()

        # Bind keyboard navigation to the creation panel
        self.creation_panel.bind('<Left>', self._on_subtype_left)
        self.creation_panel.bind('<Right>', self._on_subtype_right)
        self.creation_panel.bind('<Return>', self._on_subtype_enter)
        self.creation_panel.focus_set()

    def _update_subtype_selection(self):
        """Update visual highlighting for subtype selection."""
        for idx, item in enumerate(self.subtype_buttons):
            if idx == self.subtype_selected_index:
                # Highlighted - darker green with border
                item["button"].configure(bg="#2ea043", highlightbackground="white", highlightthickness=2)
            else:
                # Normal green
                item["button"].configure(bg="#238636", highlightthickness=0)

    def _on_subtype_left(self, event):
        """Navigate left in subtype selection."""
        if self.subtype_buttons and self.subtype_selected_index > 0:
            self.subtype_selected_index -= 1
            self._update_subtype_selection()
        return "break"  # Stop event propagation

    def _on_subtype_right(self, event):
        """Navigate right in subtype selection."""
        if self.subtype_buttons and self.subtype_selected_index < len(self.subtype_buttons) - 1:
            self.subtype_selected_index += 1
            self._update_subtype_selection()
        return "break"  # Stop event propagation

    def _on_subtype_enter(self, event):
        """Select current subtype and open creation form."""
        if self.subtype_buttons and 0 <= self.subtype_selected_index < len(self.subtype_buttons):
            subtype = self.subtype_buttons[self.subtype_selected_index]["subtype"]
            self._open_creation_form(self.subtype_category, subtype)
        return "break"  # Stop event propagation

    def _open_creation_form(self, category, subtype):
        """Open the embedded creation form for a specific subtype."""
        self.view_state = "CREATION_FORM"
        self._update_fab_visibility()

        # Clear any existing creation panel (subtype selection)
        if self.creation_panel:
            self.creation_panel.destroy()
            self.creation_panel = None

        # Hide the view container (list/grid views), count bar and details panel
        self.view_container.pack_forget()
        self.count_bar.pack_forget()
        self.details_frame.pack_forget()

        # Create form panel
        self.creation_panel = tk.Frame(self.right_frame, bg="#1c2128")
        self.creation_panel.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Header with back button
        header_color = category_color(category) or "#1c2128"
        header = tk.Frame(self.creation_panel, bg=header_color, height=50)
        header.pack(fill=tk.X)
        header.pack_propagate(False)

        back_btn = make_flat_button(
            header, "< Back", self._close_creation_panel,
            bg=header_color, fg="white", hover_fg="#cccccc", font=("Arial", 10),
        )
        back_btn.pack(side=tk.LEFT, padx=10, pady=10)

        display_name = get_subtype_display_name(subtype)
        header_label = tk.Label(
            header,
            text=f"New {display_name} Project",
            font=("Arial", 14, "bold"),
            fg="white",
            bg=header_color
        )
        header_label.pack(pady=15)

        # Form container frame
        form_container = tk.Frame(self.creation_panel, bg="#0d1117")
        form_container.pack(fill=tk.BOTH, expand=True)

        # Get the creator class and instantiate it in embedded mode
        creator_class = get_creator_class(category, subtype)
        if creator_class:
            try:
                self.active_creator = creator_class(
                    form_container,
                    embedded=True,
                    on_project_created=self._on_project_created,
                    on_cancel=self._close_creation_panel,
                    project_db=self.db
                )
            except Exception as e:
                logger.error(f"Failed to create embedded form: {e}")
                messagebox.showerror("Error", f"Failed to open creation form: {e}")
                self._close_creation_panel()
        else:
            logger.error(f"Creator class not found for {category}/{subtype}")
            messagebox.showerror("Error", f"Creator not found for {category}/{subtype}")
            self._close_creation_panel()

    def _close_creation_panel(self, notify_cancel=True):
        """Close the creation panel and return to project list.

        Args:
            notify_cancel: If True, notify parent that creation was cancelled.
                          Set to False when called after successful creation.
        """
        # Clean up creator
        self.active_creator = None

        # Clean up subtype selection state
        self.subtype_buttons = []
        self.subtype_selected_index = 0
        self.subtype_category = None

        # Destroy creation panel
        if self.creation_panel:
            self.creation_panel.destroy()
            self.creation_panel = None

        # Reset state
        self.view_state = "PROJECT_LIST"

        # Show the view container, count bar and details panel again (in correct order)
        self.view_container.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        self.count_bar.pack(before=self.view_container, **self.FOOTER_PACK)
        self._show_details_panel()

        # Update FAB visibility
        self._update_fab_visibility()

        # Notify parent of cancellation
        if notify_cancel and self.creation_cancel_callback:
            self.creation_cancel_callback()

    def _on_project_created(self, project_data):
        """Handle successful project creation from embedded form."""
        logger.info(f"Project created: {project_data.get('project_name')}")

        # Register project in database (centralized for all categories)
        if self.db and project_data:
            try:
                project_id = self.db.register_project(project_data)
                logger.info(f"Registered project in database: {project_id}")
                project_focus.note_activity({"id": project_id}, "Created")
            except Exception as e:
                logger.error(f"Failed to register project in database: {e}")
                messagebox.showerror("Project registration failed",
                                     f"The folder was created, but the project could not be saved.\n"
                                     f"{project_data.get('path')}\n\n{e}")
                self.db.reload()
                return

        self._close_creation_panel(notify_cancel=False)
        self._update_status(f"Created project: {project_data.get('project_name')}")

        # Notify parent that creation is done — parent handles
        # filter switching, refresh, and project selection
        if self.creation_done_callback:
            self.creation_done_callback(project_data)

    def _get_category_for_type(self, project_type: str) -> Optional[str]:
        """Map a project_type string to its tracker category."""
        if project_type in ("GD", "FX", "VFX", "VJ") or project_type.startswith("Visual-"):
            return "Visual"
        elif project_type == "Audio" or project_type.startswith("Audio-"):
            return "Audio"
        elif project_type == "Physical":
            return "Physical"
        elif project_type in ("Godot", "TD", "Resolume", "RealTime"):
            return "RealTime"
        elif project_type == "Photo":
            return "Photo"
        elif project_type == "Web":
            return "Web"
        return None
