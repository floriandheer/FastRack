"""Project Explorer side panel, document controls and workflow presentation."""
import os
import sys
import threading
import tkinter as tk
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from tkinter import messagebox, simpledialog
from typing import Dict, Optional

import project_focus
import project_workflow
import shared_receipt_printer as receipt_printer
from invoice_manager.order_project_linker import (
    ensure_project_details, get_website_url, project_details_exists,
    resolve_or_fetch_invoice, resolve_or_fetch_order_details, resolve_or_migrate_project_details,
    set_website_url,
)
from pipeline_categories import archive_category as archive_category_for, category_color, project_type_info
from project_listing import physical_kind
from project_reads import SelectionReader
from shared_logging import get_logger
from shared_scrollable_frame import ScrollableFrame
from shared_side_panel import (
    SIDE_PANEL_BG, SIDE_PANEL_MIN_WIDTH, SIDE_PANEL_PAD, SIDE_PANEL_RAIL_WIDTH,
    ToggleBar, side_panel_width,
)
from ui_pipeline_categories import PIPELINE_CATEGORIES
from ui_receipt_preview import ReceiptPrintDialog
from ui_theme import make_flat_button, make_icon_button, run_without_flicker

logger = get_logger("project_tracker")


@dataclass(frozen=True)
class ProjectDetails:
    """What a worker read from disk for the selected project (the tracker's
    read function returns one; _apply_details shows it)."""
    has_details: bool
    can_invoice: bool
    website: str
    wordpress: Optional[bool]
    workflow: Optional[project_workflow.WorkflowState]
    actions: list


class ProjectDetailsMixin:
    """Selected Project panel. The tracker supplies data reads and action commands."""

    def _init_details(self):
        self._detail_data = None
        self._details_shown_for = None  # the project dict the side panel shows
        # Path tracking for clipboard copy
        self._current_active_path = None
        self._current_raw_path = None

    def _build_details_frame(self, outer):
        self.details_frame = tk.Frame(outer, bg=SIDE_PANEL_BG, width=SIDE_PANEL_MIN_WIDTH,
                                      highlightthickness=0, bd=0)
        self.details_frame.pack_propagate(False)
        self.details_frame.pack(**self._details_pack())

    def _details_pack(self):
        """Pack options for the side panel: flush with the tracker's edges
        when embedded (matching the hub's sidebar), inset when standalone."""
        if self.embedded:
            return dict(side=tk.RIGHT, fill=tk.Y, padx=0, pady=0)
        return dict(side=tk.RIGHT, fill=tk.Y, padx=(0, 10), pady=10)

    def _build_details_panel(self, read_details):
        """Build the collapsible Selected Project panel inside details_frame.

        One vertical column: title, a few facts, the project's progress
        through its workflow, the primary action (its next step, or Open
        Folder), then Paths / Documents / Actions / Manage sections. Rows
        and buttons that don't apply to the selected project are hidden
        rather than shown disabled, and the body scrolls when the window is
        too short for it.
        """
        bg = SIDE_PANEL_BG
        muted = "#8b949e"
        pad = SIDE_PANEL_PAD

        self._details_collapsed = bool(self.settings.get("details_collapsed", False))
        self._details_width = None
        self._details_wrap_labels = []

        # Fold handle: a full-height bar down the panel's outer (right) edge,
        # so it stays put when the panel folds; folded,
        # the panel is just this bar. Clicking anywhere on it toggles (E).
        self.details_bar = ToggleBar(
            self.details_frame, on_toggle=self.toggle_details_panel,
            fold_glyph="»", unfold_glyph="«",
            hint="Show/Hide Project Panel: E", hint_callback=self.hint_callback)
        self.details_bar.frame.pack(side=tk.RIGHT, fill=tk.Y)

        # Expanded state
        self.details_content = tk.Frame(self.details_frame, bg=bg)

        # Top padding lines the title up with the bar's glyph.
        header = tk.Frame(self.details_content, bg=bg)
        header.pack(fill=tk.X, padx=pad, pady=(10, 0))
        tk.Label(header, text="SELECTED PROJECT", bg=bg, fg=muted,
                 font=("Arial", 8, "bold")).pack(side=tk.LEFT)

        # Scrollable body; its scrollbar only appears when the content is
        # taller than the panel (see _sync_details_scrollbar).
        self.details_scroll = ScrollableFrame(self.details_content, bg=bg)
        self.details_scroll.pack(fill=tk.BOTH, expand=True)
        self._details_scrollbar_shown = True
        body = self.details_scroll.get_frame()
        body.bind("<Configure>", self._sync_details_scrollbar, add="+")
        self.details_scroll.canvas.bind("<Configure>", self._sync_details_scrollbar, add="+")

        self.details_empty_label = tk.Label(
            body, text="Select a project to see its details.", bg=bg, fg=muted,
            font=("Arial", 9), anchor="w", justify="left",
        )
        self._details_wrap_labels.append(self.details_empty_label)

        # Everything below is only shown while a project is selected.
        self.details_sections = sections = tk.Frame(body, bg=bg)

        # Title block: project name (with the Pop out button beside it),
        # client underneath.
        self.detail_labels = {}
        title_row = tk.Frame(sections, bg=bg)
        title_row.pack(fill=tk.X, padx=pad, pady=(8, 0))
        # Pop out: the project in a small always-on-top window (the deck:
        # its Open Folder and actions, ui_project_deck). Beside the name
        # because it is about the project as a whole; ⧉ is the app's
        # "pop out into its own window" icon (the Invoice Manager's too).
        self.deck_btn = make_flat_button(
            title_row, "\u29c9  Pop out", self.open_deck_for_selected,
            bg=bg, fg=muted, hover_bg="#262c36", hover_fg="white",
            font=("Arial", 9), padx=8, pady=3,
        )
        self.deck_btn.pack(side=tk.RIGHT, anchor="n", padx=(8, 0))

        def _deck_hint(text):
            if self.hint_callback:
                self.hint_callback(text)
        self.deck_btn.bind(
            "<Enter>", lambda e: _deck_hint("Pop out in a small always-on-top window: Ctrl+D"),
            add="+")
        self.deck_btn.bind("<Leave>", lambda e: _deck_hint(""), add="+")
        self._set_deck_btn_state = lambda state: self.deck_btn.config(state=state)
        self._set_deck_btn_state(tk.DISABLED)

        # Star: keep the project on the Overview board (F). Beside Pop out,
        # since it is about the project as a whole too.
        self.star_btn = make_flat_button(
            title_row, self._STAR_TEXT[False], lambda: self.toggle_star(),
            bg=bg, fg=muted, hover_bg="#262c36", hover_fg="white",
            font=("Arial", 9), padx=8, pady=3, state=tk.DISABLED,
        )
        self.star_btn.pack(side=tk.RIGHT, anchor="n", padx=(8, 0))
        self.star_btn.bind(
            "<Enter>", lambda e: _deck_hint("Star: keep it on the Overview board: F"), add="+")
        self.star_btn.bind("<Leave>", lambda e: _deck_hint(""), add="+")

        title_label = tk.Label(title_row, text="", bg=bg, fg="white",
                               font=("Arial", 13, "bold"), anchor="w", justify="left")
        title_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._details_title_label = title_label
        client_label = tk.Label(sections, text="", bg=bg, fg=muted,
                                font=("Arial", 10), anchor="w", justify="left")
        client_label.pack(fill=tk.X, padx=pad, pady=(2, 0))
        self.detail_labels["project_name"] = title_label
        self.detail_labels["client_name"] = client_label
        # The title wraps narrower, beside the Pop out button
        # (_apply_details_width).
        self._details_wrap_labels.append(client_label)

        # Facts. A row whose value is empty for this project is hidden.
        meta = tk.Frame(sections, bg=bg)
        meta.pack(fill=tk.X, padx=pad, pady=(10, 0))
        self._detail_meta_rows = {}
        for i, (label, key) in enumerate([
            ("Type", "project_type"),
            ("Date", "date_created"),
            ("Order", "order_number"),
            ("Location", "location"),
        ]):
            caption = tk.Label(meta, text=label, bg=bg, fg=muted, font=("Arial", 8),
                               width=8, anchor="w")
            caption.grid(row=i, column=0, sticky="nw", pady=2)
            value_label = tk.Label(meta, text="", bg=bg, fg="white", font=("Arial", 9),
                                   anchor="w", justify="left")
            value_label.grid(row=i, column=1, sticky="w", pady=2)
            self.detail_labels[key] = value_label
            self._detail_meta_rows[key] = (caption, value_label)

        # Progress: where the project is in its workflow (project_workflow),
        # read from its folder each time - a checklist of the steps, each
        # with what the folder showed. Only for types that have a workflow.
        self.progress_frame = tk.Frame(sections, bg=bg)
        progress_head = tk.Frame(self.progress_frame, bg=bg)
        progress_head.pack(fill=tk.X, pady=(0, 6))
        tk.Label(progress_head, text="PROGRESS", bg=bg, fg=muted,
                 font=("Arial", 8, "bold"), anchor="w").pack(side=tk.LEFT)
        self.progress_count_label = tk.Label(progress_head, text="", bg=bg, fg=muted,
                                             font=("Arial", 8))
        self.progress_count_label.pack(side=tk.RIGHT)
        self.progress_rows = tk.Frame(self.progress_frame, bg=bg)
        self.progress_rows.pack(fill=tk.X)
        self._detail_reader = SelectionReader(self.details_sections, read_details, self._accept_details)
        self._workflow = None

        # Primary action: the next step of the workflow when there is one
        # (Open Folder then steps back to a secondary button), else Open
        # Folder. Full width.
        primary = tk.Frame(sections, bg=bg)
        primary.pack(fill=tk.X, padx=pad, pady=(14, 0))
        self._primary_frame = primary

        # The next step, with a small ✓ beside it that ticks the step by
        # hand, for work the folder can't show (an invoice sent by mail).
        self.next_step_row = tk.Frame(primary, bg=bg)
        self.tick_btn = make_flat_button(
            self.next_step_row, "✓", self._tick_next_step,
            bg=self._SECONDARY_BG, fg="white", hover_bg=self._SECONDARY_HOVER,
            font=("Arial", 10, "bold"), padx=10, pady=6,
        )
        self.next_step_btn = make_icon_button(
            self.next_step_row, "", "", self._run_next_step,
            bg=self._PRIMARY_BG, fg="white", hover_bg=self._PRIMARY_HOVER,
            font=("Arial", 10, "bold"), icon_font=("Segoe UI Emoji", 11),
            padx=12, pady=6, icon_width=22, gap=6,
        )
        self.next_step_btn.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._hint_on_hover(self.tick_btn, lambda: (
            f"Mark \u201c{self._workflow.next_step.name}\u201d as done"
            if self._workflow and self._workflow.next_step else ""))
        self._hint_on_hover(self.next_step_btn, self._next_step_hint)

        self.open_btn = make_flat_button(
            primary, "📂 Open Folder", self._open_folder,
            bg=self._PRIMARY_BG, fg="white", hover_bg=self._PRIMARY_HOVER,
            font=("Arial", 10, "bold"), state=tk.DISABLED, padx=12, pady=6,
        )
        self.open_btn.pack(side=tk.TOP, fill=tk.X)

        def add_section(title):
            """A titled block under a hairline divider. Returns (frame, pack
            options); the caller packs it, since Actions comes and goes."""
            frame = tk.Frame(sections, bg=bg)
            tk.Frame(frame, bg="#30363d", height=1).pack(fill=tk.X, pady=(0, 10))
            tk.Label(frame, text=title, bg=bg, fg=muted, font=("Arial", 8, "bold"),
                     anchor="w").pack(fill=tk.X, pady=(0, 8))
            return frame

        self._details_section_pack = dict(fill=tk.X, padx=pad, pady=(14, 0))

        def side_button(parent, icon, text, command):
            return self._details_button(parent, icon, text, command,
                                        bg="#262c36", hover_bg="#30363d",
                                        state=tk.DISABLED)

        # --- Paths: caption above a clickable, wrapping value ---
        paths = add_section("PATHS")
        paths.pack(**self._details_section_pack)

        def link_row(caption, on_click, on_right_click, hint):
            row = tk.Frame(paths, bg=bg)
            tk.Label(row, text=caption, bg=bg, fg=muted, font=("Arial", 8),
                     anchor="w").pack(fill=tk.X)
            value = tk.Label(row, text="-", bg=bg, fg="#58a6ff", font=("Arial", 9),
                             cursor="hand2", anchor="w", justify="left")
            value.pack(fill=tk.X)
            value.bind("<Button-1>", lambda e: on_click())
            value.bind("<Button-3>", lambda e: on_right_click())

            def on_enter(e):
                value.configure(fg="#79c0ff")
                if self.hint_callback:
                    self.hint_callback(hint)

            def on_leave(e):
                value.configure(fg="#58a6ff")
                if self.hint_callback:
                    self.hint_callback("")

            value.bind("<Enter>", on_enter)
            value.bind("<Leave>", on_leave)
            self._details_wrap_labels.append(value)
            return row, value

        # Active path (only shown for active projects)
        self.active_path_frame, self.active_path_label = link_row(
            "Active", lambda: self._open_path_in_explorer("active"),
            lambda: self._copy_path_to_clipboard("active"),
            "Click: open  ·  Right-click: copy path",
        )
        self.active_path_frame.pack(**self._DETAILS_ROW_PACK)

        # RAW path (always shown)
        self.raw_path_frame, self.raw_path_label = link_row(
            "RAW", lambda: self._open_path_in_explorer("raw"),
            lambda: self._copy_path_to_clipboard("raw"),
            "Click: open  ·  Right-click: copy path",
        )
        self.raw_path_frame.pack(**self._DETAILS_ROW_PACK)

        # Website URL — read from/written to the project's own
        # Project_Details.txt (a "Website: <url>" line), normally filled in
        # once at project creation; that file is the single source of
        # truth, so hand-editing it there works too. Left-click opens it,
        # or prompts to set one if it's still empty; right-click always
        # opens the edit prompt.
        # Only Web projects have a website, so the row is shown for those
        # only (_display_project_details).
        self.website_frame, self.website_label = link_row(
            "Website", self._open_website, self._edit_website_url,
            "Click: open  ·  Right-click: edit URL",
        )

        # --- Documents ---
        # Every category has Project Details (in _LIBRARY, or the root without one), so it is always
        # listed (disabled until a details file exists). Order Details /
        # Invoice only exist once a project is linked to a WooCommerce order
        # (Physical), so they are hidden for every other project.
        documents = add_section("DOCUMENTS")
        documents.pack(**self._details_section_pack)

        # Project Details shares its row with a small Print button, which
        # prints the project's facts, Project_Details.txt and tracker notes
        # on the receipt printer (available for every project).
        # Everything about the project in one window (Ctrl+I): progress,
        # invoices and drafts, contacts, order, publishing, notes.
        self.record_btn = side_button(documents, "\U0001F4CB", "Project record  (Ctrl+I)",
                                      lambda: self.open_project_record())
        self.record_btn.pack(side=tk.TOP, fill=tk.X, pady=2)
        self.project_details_row = tk.Frame(documents, bg=bg)
        self.print_details_btn = make_flat_button(
            self.project_details_row, "Print", self._print_project_details,
            bg="#262c36", fg="white", hover_bg="#30363d", font=("Arial", 9),
            state=tk.DISABLED, padx=10, pady=5,
        )
        self.print_details_btn.pack(side=tk.RIGHT, fill=tk.Y, padx=(4, 0))
        self.project_details_btn = side_button(self.project_details_row, "📄", "Project Details",
                                               self._open_project_details)
        self.project_details_btn.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.order_details_btn = side_button(documents, "🧾", "Order Details", self._open_order_details)
        self.invoice_btn = side_button(documents, "💳", "Invoice", self._invoice_clicked)

        # --- Actions: project-context scripts ---
        # Populated in _populate_actions_section from the selected project's
        # project_type; the whole section is hidden when nothing applies.
        self.actions_frame = add_section("ACTIONS")
        self.actions_container = tk.Frame(self.actions_frame, bg=bg)
        self.actions_container.pack(fill=tk.X)
        # Buttons created on the fly per project; track them so we can clear.
        self._action_buttons = []

        # --- Manage ---
        self.manage_frame = add_section("MANAGE")
        self.manage_frame.pack(**self._details_section_pack)

        self.rename_btn = side_button(self.manage_frame, "✏️", "Rename", self._rename_project)
        self.archive_btn = side_button(self.manage_frame, "📦", "Archive", self._archive_project)
        self.unarchive_btn = side_button(self.manage_frame, "📤", "Un-Archive", self._unarchive_project)
        self.promote_btn = side_button(self.manage_frame, "🚀", "Promote to Active", self._promote_project)
        # Append a timestamped, project-tagged entry to the category-level
        # notes/<category>_notes.txt scratchpad. Per-project notes still live
        # in the project DB; this button is for the running category log.
        self.log_note_btn = side_button(self.manage_frame, "📝", "Log to Notes", self._log_to_category_notes)

        tk.Frame(sections, bg=bg, height=pad).pack(fill=tk.X)  # bottom breathing room

        self._clear_details()
        self._set_details_collapsed(self._details_collapsed, save=False)
        self.tracker_outer.bind("<Configure>", self._on_tracker_outer_resize, add="+")

    _DETAILS_ROW_PACK = dict(fill=tk.X, pady=(0, 6))
    _STAR_TEXT = {False: "\u2606  Star", True: "\u2605  Starred"}
    # The side panel has one primary (green) button; the rest are secondary.
    _PRIMARY_BG, _PRIMARY_HOVER = "#238636", "#2ea043"
    _SECONDARY_BG, _SECONDARY_HOVER = "#262c36", "#30363d"
    # Progress checklist: (glyph, glyph colour, name colour) per step state.
    _STEP_LOOK = {
        project_workflow.DONE: ("✓", "#3fb950", "#c9d1d9"),
        project_workflow.SKIPPED: ("–", "#6e7681", "#6e7681"),
        project_workflow.NEXT: ("●", "white", "white"),
        project_workflow.TODO: ("○", "#6e7681", "#8b949e"),
        project_workflow.BLOCKED: ("⊘", "#d29922", "#8b949e"),
        project_workflow.UNKNOWN: ("?", "#d29922", "#8b949e"),
    }
    _STEP_NOTE_MAX = 30

    def details_nav_area(self):
        """(frame holding the side panel's clickables, its scroll canvas,
        the scrolled frame) for the hub's keyboard navigation (D)."""
        scroll = self.details_scroll
        return scroll.scrollable_frame, scroll.canvas, scroll.scrollable_frame

    def _notify_details_changed(self):
        """Tell the hub the side panel's contents changed (it re-lights its
        keyboard focus there)."""
        callback = getattr(self, "on_details_changed", None)
        if callback is not None:
            self.root.after_idle(callback)

    @staticmethod
    def _details_button(parent, icon, text, command, bg, hover_bg=None, state=tk.NORMAL):
        """One row button of the side panel (Documents / Actions / Manage).
        Every one goes through here so icons sit in the same fixed-width
        column and all labels start at the same x, whatever the emoji."""
        return make_icon_button(
            parent, icon, text, command,
            bg=bg, fg="white", hover_bg=hover_bg, font=("Arial", 9),
            padx=10, pady=5, icon_width=20, gap=6, state=state,
        )

    @staticmethod
    def _stack_buttons(buttons):
        """Re-pack a vertical stack of (button, visible) pairs in order,
        leaving out the ones that don't apply."""
        if all(bool(btn.winfo_manager()) == bool(visible) for btn, visible in buttons):
            return
        for btn, _visible in buttons:
            btn.pack_forget()
        for btn, visible in buttons:
            if visible:
                btn.pack(side=tk.TOP, fill=tk.X, pady=2)

    def _sync_details_scrollbar(self, _event=None):
        """Show the panel's scrollbar only while its content overflows."""
        scroll = self.details_scroll
        if scroll.scrollbar is None:
            return
        view_height = scroll.canvas.winfo_height()
        if view_height <= 1:  # not laid out yet
            return
        needed = scroll.scrollable_frame.winfo_reqheight() > view_height
        if needed == self._details_scrollbar_shown:
            return
        self._details_scrollbar_shown = needed
        if needed:
            scroll.scrollbar.pack(side="right", fill="y", before=scroll.canvas)
        else:
            scroll.scrollbar.pack_forget()
            scroll.canvas.yview_moveto(0)

    def _on_tracker_outer_resize(self, event):
        if event.widget is self.tracker_outer:
            self._apply_details_width(event.width)

    def _apply_details_width(self, outer_width=None):
        """Size the side panel for the tracker's current width (or to the
        collapsed rail) and re-wrap its text to fit."""
        if outer_width is None:
            outer_width = self.tracker_outer.winfo_width()
        width = side_panel_width(outer_width, self._details_collapsed)
        if width == self._details_width:
            return
        self._details_width = width
        self.details_frame.configure(width=width)
        if not self._details_collapsed:
            # Room for the side padding and the (sometimes shown) scrollbar,
            # so showing it never re-wraps the text.
            wrap = width - SIDE_PANEL_RAIL_WIDTH - 2 * SIDE_PANEL_PAD - 18
            for label in self._details_wrap_labels:
                label.configure(wraplength=wrap)
            self._details_title_label.configure(
                wraplength=max(60, wrap - self.deck_btn.winfo_reqwidth()
                               - self.star_btn.winfo_reqwidth() - 16))
            for _caption, value_label in self._detail_meta_rows.values():
                value_label.configure(wraplength=wrap - 70)

    def _set_details_collapsed(self, collapsed, save=True):
        self._details_collapsed = bool(collapsed)
        if self._details_collapsed:
            self.details_content.pack_forget()
        else:
            self.details_content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.details_bar.set_collapsed(self._details_collapsed)
        self._apply_details_width()
        if save:
            self.settings.set("details_collapsed", self._details_collapsed)

    def toggle_details_panel(self):
        """Collapse the Selected Project panel to a thin rail, or bring it back."""
        run_without_flicker(self.details_frame,
                            lambda: self._set_details_collapsed(not self._details_collapsed))

    def _show_details_panel(self):
        """Re-pack the side panel after it was hidden for a creation form."""
        self.details_frame.pack(before=self.right_frame, **self._details_pack())

    def _show_star(self, project: Optional[Dict]):
        """The side panel's Star button for `project` (None: nothing selected)."""
        if project is None:
            self.star_btn.config(state=tk.DISABLED, text=self._STAR_TEXT[False])
            self.star_btn.configure(fg="#8b949e")
            return
        starred = project_focus.is_starred(project)
        self.star_btn.config(state=tk.NORMAL, text=self._STAR_TEXT[starred])
        self.star_btn.configure(fg=self._STAR_FG if starred else "#8b949e")

    def _clear_details(self):
        """Clear detail panel (nothing selected): just a one-line prompt."""
        self._invalidate_details()
        self._details_shown_for = None
        self.details_sections.pack_forget()
        self.details_empty_label.pack(fill=tk.X, padx=SIDE_PANEL_PAD, pady=(10, SIDE_PANEL_PAD))

        for label in self.detail_labels.values():
            label.config(text="")

        # Clear path labels and tracking variables
        self.active_path_label.config(text="-")
        self.raw_path_label.config(text="-")
        self.website_label.config(text="-")
        self._current_active_path = None
        self._current_raw_path = None

        self.open_btn.config(state=tk.DISABLED)
        self.rename_btn.config(state=tk.DISABLED)
        self._set_deck_btn_state(tk.DISABLED)
        self._show_star(None)
        self.archive_btn.config(state=tk.DISABLED)
        self.unarchive_btn.config(state=tk.DISABLED)
        self.promote_btn.config(state=tk.DISABLED)
        self.log_note_btn.config(state=tk.DISABLED)
        self.project_details_btn.config(state=tk.DISABLED)
        self.order_details_btn.config(state=tk.DISABLED)
        self.invoice_btn.config(state=tk.DISABLED)
        self.print_details_btn.config(state=tk.DISABLED)
        self.record_btn.config(state=tk.DISABLED)

        # Hide the progress and the next step; Open Folder is primary again.
        self._show_workflow(None)
        # Hide and clear the project-context Actions section.
        self._populate_actions_section(None)
        self._notify_details_changed()

    def _invalidate_details(self):
        self._detail_reader.cancel()
        self._detail_data = None

    def _request_details(self, project):
        self._detail_reader.request(project, self._folder_candidates(project))

    def _accept_details(self, snapshot, details):
        project = self.selected_project
        if not project or project is not self._details_shown_for:
            return
        if snapshot != project:
            # The database may have updated the same dict in place.
            self._display_project_details(project)
        elif details != self._detail_data:
            self._apply_details(project, details)

    def _apply_details(self, project, details):
        self._detail_data = details
        if details.wordpress is not None:
            variant = "WordPress" if details.wordpress else "Static"
            name = project_type_info(project["project_type"])["name"]
            self.detail_labels["project_type"].config(text=f"{name} — {variant}")
            self.website_label.config(text=details.website or "Click to set")
        self.project_details_btn.configure(
            text="Project Details" if details.has_details else "Add Project Details")
        self._show_document_buttons(project, details.can_invoice)
        self._show_workflow(project, details.workflow)
        self._populate_actions_section(project, actions=details.actions)
        self._notify_details_changed()

    def _show_document_buttons(self, project, can_invoice):
        has_order_link = bool(project.get("metadata", {}).get("woo_order_number"))
        self.order_details_btn.config(state=tk.NORMAL if has_order_link else tk.DISABLED)
        self.invoice_btn.config(state=tk.NORMAL if can_invoice else tk.DISABLED)
        self._stack_buttons([
            (self.project_details_row, True),
            (self.order_details_btn, has_order_link),
            (self.invoice_btn, can_invoice),
        ])

    def _display_project_details(self, project: Dict):
        """Display project details in the side panel."""
        self._details_shown_for = project
        self._request_details(project)
        self._remember_project(project)
        self.details_empty_label.pack_forget()
        self.details_sections.pack(fill=tk.X)

        # Update detail labels
        for key, label in self.detail_labels.items():
            if key == "location":
                location = project.get("metadata", {}).get("location", "")
                if location:
                    value = f"📍 {location}"
                else:
                    value = "-"
            elif key == "order_number":
                order_num = project.get("metadata", {}).get("woo_order_number", "")
                value = f"#{order_num}" if order_num else "-"
            elif key == "project_type":
                raw_type = project.get(key, "")
                type_info = project_type_info(raw_type)
                value = type_info["name"]
                if type_info.get("category") == "Physical":
                    value = f"Physical - {physical_kind(project)}"
            else:
                value = project.get(key, "")

            label.config(text=str(value))

            # Facts with nothing to say for this project don't get a row.
            if key in self._detail_meta_rows:
                has_value = str(value).strip() not in ("", "-")
                for widget in self._detail_meta_rows[key]:
                    if has_value:
                        widget.grid()
                    else:
                        widget.grid_remove()

        # Get status and stored path
        status = project.get("status", "active")
        stored_path = project.get("path", "")

        # Store paths for clipboard copy
        self._current_raw_path = stored_path
        self._current_active_path = None

        # Handle paths based on project status
        if status == "active":
            # Show Active Path row (above RAW)
            self.active_path_frame.pack(before=self.raw_path_frame, **self._DETAILS_ROW_PACK)

            active_path, raw_path = self._project_paths(project)
            self._current_active_path = active_path
            self.active_path_label.config(text=active_path)
            self._current_raw_path = raw_path
            self.raw_path_label.config(text=raw_path)
        else:
            # Archived: there is no active path, so drop the row
            self.active_path_frame.pack_forget()
            self.active_path_label.config(text="-")
            self._current_active_path = None
            self.raw_path_label.config(text=stored_path)
            self._current_raw_path = stored_path

        if project_type_info(project.get("project_type", "")).get("category") == "Web":
            self.website_label.config(text="")
            self.website_frame.pack(after=self.raw_path_frame, **self._DETAILS_ROW_PACK)
        else:
            self.website_frame.pack_forget()

        # Enable buttons
        self.open_btn.config(state=tk.NORMAL)
        self.rename_btn.config(state=tk.NORMAL)
        self._set_deck_btn_state(tk.NORMAL)
        self._show_star(project)

        # Until the read finishes, expose only actions known from this row.
        # Opening Project Details itself always checks the live file.
        self.project_details_btn.config(state=tk.NORMAL, text="Project Details")
        self._show_document_buttons(project, bool(project.get("metadata", {}).get("woo_order_number")))
        self.print_details_btn.config(state=tk.NORMAL)
        self.record_btn.config(state=tk.NORMAL)

        # Enable archive/unarchive/promote based on status. Promote is offered
        # for active projects whose sandbox flag is set, to clear the flag.
        is_sandbox_flag = bool(self.selected_project.get("metadata", {}).get("is_sandbox", False))
        if status == "active":
            self.archive_btn.config(state=tk.NORMAL)
            self.unarchive_btn.config(state=tk.DISABLED)
            self.promote_btn.config(state=tk.NORMAL if is_sandbox_flag else tk.DISABLED)
        elif status == "archived":
            self.archive_btn.config(state=tk.DISABLED)
            self.unarchive_btn.config(state=tk.NORMAL)
            self.promote_btn.config(state=tk.DISABLED)

        # Only the status changes that apply to this project are listed.
        self._stack_buttons([
            (self.rename_btn, True),
            (self.archive_btn, status == "active"),
            (self.unarchive_btn, status == "archived"),
            (self.promote_btn, status == "active" and is_sandbox_flag),
            (self.log_note_btn, True),
        ])

        self._detail_data = None
        self._show_workflow(None)
        # Hide pending controls immediately, keeping the previous set for
        # reuse only after the new project's predicates have been checked.
        self.actions_frame.pack_forget()

        # The note-log button is enabled whenever a project is selected; the
        # target category file is derived from the project's archive_category.
        self.log_note_btn.config(state=tk.NORMAL)
        self._notify_details_changed()

    def _populate_actions_section(self, project: Optional[Dict], *, actions=None):
        """Rebuild the Actions section for the selected project, or hide it."""
        if actions is None:
            actions = self._project_actions(project) if project else []
        # Visit Website isn't a category script — it's a fixed action shown
        # for every Web project (the URL lives in the project's own
        # Project_Details.txt, via the Website field above), so it's
        # appended here rather than going through _project_actions. Shown
        # even before a URL is set: pressing it then prompts for one.
        project_category = archive_category_for(project.get("project_type", "")) if project else None
        show_website_btn = project_category == "Web"
        secondary = self._has_next_step()
        # Button commands look up the current selection on click. Only the
        # script, website button and primary/secondary styling are bound.
        layout = (actions, show_website_btn, secondary)
        if self._action_buttons and layout == getattr(self, "_action_layout", None):
            self.actions_frame.pack(before=self.manage_frame, **self._details_section_pack)
            return
        self._action_layout = layout
        for btn in self._action_buttons:
            btn.destroy()
        self._action_buttons = []
        if not actions and not show_website_btn:
            self.actions_frame.pack_forget()
            return

        self.actions_frame.pack(before=self.manage_frame, **self._details_section_pack)

        for category_key, script_key, subcat_key, script_data in actions:
            color = category_color(category_key.capitalize()) or "#238636"
            btn = self._details_button(
                self.actions_container, script_data.get("icon", ""),
                script_data.get("name", script_key),
                lambda sd=script_data: self._run_project_action(sd),
                **self._action_colors(color, secondary),
            )
            btn.pack(side=tk.TOP, fill=tk.X, pady=2)
            self._action_buttons.append(btn)

        if show_website_btn:
            website_btn = self._details_button(
                self.actions_container, "🌐", "Visit Website", self._open_website,
                **self._action_colors("#ea580c", secondary),
            )
            website_btn.pack(side=tk.TOP, fill=tk.X, pady=2)
            self._action_buttons.append(website_btn)

    def _action_colors(self, color: str, secondary: bool) -> Dict[str, str]:
        if secondary:
            return {"bg": self._SECONDARY_BG, "hover_bg": self._SECONDARY_HOVER}
        return {"bg": color}

    # --- Paths, website and documents: what the panel's rows and buttons open ---

    def _project_paths(self, project: Dict):
        """(its folder on the work drive, where that really is on disk). An archived project has no first one."""
        stored = project.get("path", "")
        if project.get("status", "active") != "active":
            return None, stored
        active = raw = stored
        try:
            settings = self._rack_settings()
            active = settings.convert_to_work_drive_path(stored)
            work_drive = settings.get_work_drive()
            if stored.upper().startswith(work_drive.upper()):
                raw = settings.get_active_base() + stored[len(work_drive):]
        except Exception:
            logger.debug("Could not translate project paths", exc_info=True)
        return active, raw

    def _copy_path_to_clipboard(self, path_type: str):
        """Copy the specified path to clipboard."""
        if path_type == "active" and self._current_active_path:
            path = self._current_active_path
        elif path_type == "raw" and self._current_raw_path:
            path = self._current_raw_path
        else:
            return

        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(path)
            self._update_status(f"Copied: {path}")
            logger.debug(f"Copied path to clipboard: {path}")
        except Exception as e:
            logger.error(f"Failed to copy to clipboard: {e}")

    def _get_path_for_type(self, path_type: str) -> Optional[str]:
        """Get the path string for a given path type."""
        if path_type == "active" and self._current_active_path:
            return self._current_active_path
        elif path_type == "raw" and self._current_raw_path:
            return self._current_raw_path
        return None

    def _open_path_in_explorer(self, path_type: str):
        """Open the specified path in the system file explorer."""
        path_str = self._get_path_for_type(path_type)
        if not path_str:
            return

        path = Path(path_str)

        # On WSL, convert to Windows path for Windows file managers
        try:
            custom_file_manager = self.settings.get("file_manager", "")

            if custom_file_manager:
                import subprocess
                open_path = str(path)

                if sys.platform != "win32" and custom_file_manager.lower().endswith(".exe"):
                    if open_path.startswith("/mnt/"):
                        parts = open_path.split("/")
                        if len(parts) >= 3:
                            drive_letter = parts[2].upper()
                            rest = "/".join(parts[3:])
                            open_path = f"{drive_letter}:\\{rest}".replace("/", "\\")

                subprocess.Popen([custom_file_manager, open_path])
            elif sys.platform == "win32":
                os.startfile(path)
            elif sys.platform == "darwin":
                os.system(f'open "{path}"')
            else:
                os.system(f'xdg-open "{path}"')

            self._update_status(f"Opened: {path}")
            logger.info(f"Opened path from label: {path}")

        except Exception as e:
            logger.error(f"Failed to open path: {e}")
            messagebox.showerror("Error", f"Failed to open folder:\n{str(e)}")

    def _open_website(self):
        """Open the selected project's live website URL in the default
        browser, or prompt to set one if it hasn't been set yet. The URL
        lives in the project's own Project_Details.txt (a "Website: <url>"
        line) — normally filled in at project creation, but this is the
        fallback for projects that don't have one yet."""
        if not self.selected_project:
            return
        url = get_website_url(self.selected_project)
        if url:
            webbrowser.open(url)
            self._update_status(f"Opened: {url}")
        else:
            self._edit_website_url()

    def _edit_website_url(self):
        """Set, change, or clear the selected project's live website URL by
        rewriting the "Website: <url>" line in Project_Details.txt — that
        file is the single source of truth for this field, so hand-editing
        it there also works and is picked up the next time it's read."""
        if not self.selected_project:
            return
        project = self.selected_project
        current = get_website_url(project)
        new_url = simpledialog.askstring(
            "Website URL",
            "Live website URL (leave blank to clear):",
            initialvalue=current,
            parent=self.root,
        )
        if new_url is None:
            return
        new_url = new_url.strip()
        if new_url == current:
            return
        set_website_url(project, new_url)
        self._display_project_details(project)

    def _open_document(self, path: Path):
        """Open a single file with the OS-default application."""
        try:
            if sys.platform == "win32":
                os.startfile(str(path))
            elif sys.platform == "darwin":
                os.system(f'open "{path}"')
            else:
                os.system(f'xdg-open "{path}"')
            logger.info(f"Opened document: {path}")
        except Exception as e:
            logger.error(f"Failed to open document {path}: {e}")
            messagebox.showerror("Error", f"Failed to open file:\n{str(e)}")

    def _open_project_details(self):
        """Open the selected project's own details file, creating it first
        when the project has none yet (ensure_project_details), migrating
        one from an older location if found. Works for any category — pure
        local file I/O, no network."""
        project = self.selected_project
        if not project:
            return
        existed = project_details_exists(project)
        try:
            path = ensure_project_details(project)
        except Exception as e:
            logger.error(f"Failed to resolve project details: {e}")
            messagebox.showerror("Project Details", f"Could not open project details:\n{str(e)}")
            return
        if not existed:
            self._update_status(f"Created project details: {path}")
            self._display_project_details(project)
        self._open_document(path)

    def _print_project_details(self):
        """Preview the selected project as a receipt (facts as shown in the
        side panel, Project_Details.txt, tracker notes) and print it."""
        project = self.selected_project
        if not project:
            return
        details_text = ""
        try:
            path = resolve_or_migrate_project_details(project)
            if path:
                details_text = Path(path).read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            logger.warning(f"Could not read project details for printing: {e}")

        def label(key):
            widget = self.detail_labels.get(key)
            text = widget.cget("text") if widget else ""
            return "" if text.strip() == "-" else text.lstrip("📍 ")

        status = project.get("status", "active")
        facts = [
            ("Type", label("project_type")),
            ("Date", project.get("date_created", "")),
            ("Status", status.capitalize() if status else ""),
            ("Order", label("order_number")),
            ("Location", label("location")),
            ("Website", get_website_url(project)),
            ("Path", self._current_active_path or self._current_raw_path or project.get("path", "")),
        ]
        ReceiptPrintDialog(
            self.tracker_outer,
            lambda columns: receipt_printer.project_receipt(project, details_text, columns, facts),
            title=f"Print - {project.get('project_name', 'Project')}",
        )

    def _fetch_and_open_document(self, fetch_fn, title: str, not_found_message: str,
                                 project: Optional[Dict] = None):
        """Run fetch_fn(project) — may hit the network — in a background
        thread, then open the resulting path on the main thread. Shared by
        Order Details and Invoice, which both fetch from WooCommerce."""
        project = project or self.selected_project
        if not project:
            return

        def on_done(path=None, error=None):
            self._update_status("")
            if error is not None:
                messagebox.showerror(title, f"Could not open {title.lower()}:\n{error}")
            elif not path:
                messagebox.showinfo(title, not_found_message)
            else:
                self._open_document(path)

        def go():
            try:
                path = fetch_fn(project, db=self.db)
            except Exception as e:
                logger.error(f"Failed to resolve {title.lower()}: {e}")
                self.root.after(0, lambda e=e: on_done(error=str(e)))
                return
            self.root.after(0, lambda: on_done(path=path))

        threading.Thread(target=go, daemon=True).start()

    def _open_order_details(self):
        """Open the selected project's linked WooCommerce order details,
        fetching them in the background if not already cached locally."""
        self._update_status("Fetching order details...")
        self._fetch_and_open_document(
            resolve_or_fetch_order_details, "Order Details",
            "No order details available for this project (order not "
            "reachable, or WooCommerce credentials aren't configured)."
        )

    def _invoice_clicked(self):
        """The Invoice button: a WooCommerce order's invoice, else a draft
        invoice tied to the project."""
        project = self.selected_project
        if not project:
            return
        if project.get("metadata", {}).get("woo_order_number"):
            self._open_invoice()
        else:
            self._open_project_invoice(project)

    def _open_invoice(self, project: Optional[Dict] = None):
        """Open the linked WooCommerce invoice of the selected project (or
        `project`), downloading and caching it in the background if not
        already local."""
        self._update_status("Fetching invoice...")
        self._fetch_and_open_document(
            resolve_or_fetch_invoice, "Invoice",
            "No invoice available for this project yet (not generated "
            "on WooCommerce, or credentials aren't configured).",
            project=project,
        )

    # --- Workflow: where the project is, and its next step ---------------

    def _assess_workflow(self, project: Optional[Dict], folder=None):
        """project_workflow.assess for the project's folder on disk, or None
        (no project, a type without a workflow, or the probe failed)."""
        if not project:
            return None
        try:
            return project_workflow.assess(project, folder if folder is not None else self._resolve_project_folder(project))
        except Exception as e:
            logger.warning(f"Could not read the workflow of {project.get('path')}: {e}")
            return None

    def _has_next_step(self) -> bool:
        state = getattr(self, "_workflow", None)
        return bool(state and state.next_step)

    @staticmethod
    def _workflow_signature(state):
        if state is None:
            return None
        return tuple((s.key, s.state, s.note, s.reason, s.ticked, s.optional) for s in state.steps)

    def _show_workflow(self, project: Optional[Dict], state=None):
        """Show `state` (a project_workflow.WorkflowState, None for none):
        the Progress checklist, the next step as the primary button with
        Open Folder secondary - or, without a next step, Open Folder
        primary again."""
        self._workflow = state
        if state is None or not state.steps:
            self.progress_frame.pack_forget()
        else:
            self.progress_frame.pack(before=self._primary_frame, **self._details_section_pack)
            total = state.required_count
            self.progress_count_label.configure(
                text="Required steps done" if state.complete else f"{state.done_count} of {total}")
            # Rows capture step keys and hints only. Compare every field,
            # including evidence and manual ticks, before reusing them.
            if state != getattr(self, "_rendered_workflow", None):
                for child in self.progress_rows.winfo_children():
                    child.destroy()
                for step in state.steps:
                    self._add_progress_row(step)
                self._rendered_workflow = state

        step = state.next_step if state else None
        if step is not None:
            self.next_step_btn.configure(icon=step.icon, text=step.name)
            if step.allow_tick and step.action != "confirm":
                self.tick_btn.pack(side=tk.RIGHT, fill=tk.Y, padx=(4, 0), before=self.next_step_btn)
            else:
                self.tick_btn.pack_forget()
            self.next_step_row.pack(side=tk.TOP, fill=tk.X, pady=(0, 4), before=self.open_btn)
            self.open_btn.configure(bg=self._SECONDARY_BG, hover_bg=self._SECONDARY_HOVER,
                                    font=("Arial", 10))
        else:
            self.next_step_row.pack_forget()
            self.open_btn.configure(bg=self._PRIMARY_BG, hover_bg=self._PRIMARY_HOVER,
                                    font=("Arial", 10, "bold"))

    def _add_progress_row(self, step):
        """One checklist row: glyph, step name, and on the right what the
        folder showed. A step the folder doesn't show as done can be ticked
        (and a ticked one unticked) by clicking its row."""
        bg = SIDE_PANEL_BG
        glyph, glyph_fg, name_fg = self._STEP_LOOK[step.state]
        full_note = step.reason or step.note
        if step.optional and step.state in (project_workflow.NEXT, project_workflow.TODO):
            full_note = f"Optional · {full_note}" if full_note else "Optional"
        note = full_note
        if len(note) > self._STEP_NOTE_MAX:
            note = note[:self._STEP_NOTE_MAX - 1] + "…"

        row = tk.Frame(self.progress_rows, bg=bg)
        row.pack(fill=tk.X, pady=1)
        parts = [row]
        glyph_lbl = tk.Label(row, text=glyph, bg=bg, fg=glyph_fg, font=("Segoe UI Symbol", 9),
                             width=2, anchor="w", padx=0)
        glyph_lbl.pack(side=tk.LEFT)
        weight = "bold" if step.state == project_workflow.NEXT else "normal"
        name_lbl = tk.Label(row, text=step.name, bg=bg, fg=name_fg, font=("Arial", 9, weight),
                            anchor="w", padx=0)
        name_lbl.pack(side=tk.LEFT)
        parts += [glyph_lbl, name_lbl]
        if note:
            note_lbl = tk.Label(row, text=note, bg=bg, fg="#6e7681", font=("Arial", 8),
                                anchor="e", padx=0)
            note_lbl.pack(side=tk.RIGHT, padx=(6, 0))
            parts.append(note_lbl)

        if full_note:
            self._hint_on_hover(row, lambda: full_note)
        if not step.allow_tick or (not step.ticked and step.state not in (
                project_workflow.NEXT, project_workflow.TODO)):
            return
        tick = not step.ticked
        hint = (f"Click: mark \u201c{step.name}\u201d as done" if tick
                else f"Click: untick \u201c{step.name}\u201d")

        def on_click(_e=None, key=step.key, value=tick):
            self._set_step_ticked(key, value)

        def on_enter(_e=None):
            for w in parts:
                w.configure(bg=self._SECONDARY_BG)
            if self.hint_callback:
                self.hint_callback(hint)

        def on_leave(_e=None):
            x, y = row.winfo_pointerxy()
            if row.winfo_containing(x, y) in parts:
                return
            for w in parts:
                w.configure(bg=bg)
            if self.hint_callback:
                self.hint_callback("")

        for w in parts:
            w.configure(cursor="hand2")
            w.bind("<Button-1>", on_click)
            w.bind("<Enter>", on_enter, add="+")
            w.bind("<Leave>", on_leave, add="+")

    def refresh_progress(self):
        """Read the selected project's folder again and update its progress
        when it changed (the hub calls this when the window comes back to
        the front: an export made in Darktable meanwhile shows up)."""
        project = getattr(self, "selected_project", None)
        if not project or not self.details_sections.winfo_manager():
            return
        self._request_details(project)

    def _recheck_step_for_launch(self, project):
        # A click must validate the exact step before running a tool.
        state = self._assess_workflow(project)
        if self._workflow_signature(state) == self._workflow_signature(self._workflow):
            return
        self._invalidate_details()
        had_next = self._has_next_step()
        self._show_workflow(project, state)
        if had_next != self._has_next_step():
            self._populate_actions_section(project)  # primary <-> secondary
        self._notify_details_changed()

    def _set_step_ticked(self, key: str, ticked: bool, project: Optional[Dict] = None) -> bool:
        """Tick (or untick) a workflow step by hand, for the selected project
        or `project` (the Overview's); saved in its metadata, so it sticks.
        True when saved."""
        project = project or self.selected_project
        if not project:
            return False
        shown_here = (self.selected_project or {}).get("id") == project.get("id")
        state = self._assess_workflow(project)
        step = next((s for s in state.steps if s.key == key), None) if state else None
        if not step or not step.allow_tick or (ticked and step.state not in (
                project_workflow.NEXT, project_workflow.TODO)) or (not ticked and not step.ticked):
            if shown_here:
                self.refresh_progress()
            return False
        keys = project_workflow.with_tick(project, key, ticked)
        try:
            self.db.update_project_metadata(project["id"], {project_workflow.TICKED_KEY: keys})
        except Exception as e:
            logger.error(f"Could not save the step tick: {e}")
            messagebox.showerror("Progress", f"Could not save:\n{e}")
            return False
        project.setdefault("metadata", {})[project_workflow.TICKED_KEY] = keys
        if ticked:
            project_focus.note_activity(project, f"Ticked {step.name}")
        if self.hint_callback:
            self.hint_callback("")
        if shown_here:
            self._invalidate_details()
            self._show_workflow(self.selected_project, self._assess_workflow(self.selected_project))
            self._populate_actions_section(self.selected_project)
            self._notify_details_changed()
        return True

    def _tick_next_step(self):
        step = self._workflow.next_step if self._workflow else None
        if step is not None:
            self._set_step_ticked(step.key, True)

    def _find_project_script(self, project: Dict, script_key: str) -> Optional[Dict]:
        """The script entry `script_key` of the project's category (also when
        its applies_when would hide it from Actions), or None."""
        cat = archive_category_for(project.get("project_type", ""))
        cat_data = PIPELINE_CATEGORIES.get((cat or "").upper(), {})
        if script_key in cat_data.get("scripts", {}):
            return cat_data["scripts"][script_key]
        for subcat_data in cat_data.get("subcategories", {}).values():
            if script_key in subcat_data.get("scripts", {}):
                return subcat_data["scripts"][script_key]
        return None

    def _next_step_hint(self) -> str:
        step = self._workflow.next_step if self._workflow else None
        project = self.selected_project
        if step is None or not project:
            return ""
        if step.action == "confirm":
            return f"Click: confirm {step.name.lower()}"
        if step.action == "invoice":
            if project.get("metadata", {}).get("woo_order_number"):
                return "Click: fetch and open the WooCommerce invoice"
            if self.invoice_btn.winfo_manager():
                return "Click: make this project's invoice  ·  ✓ when it's sent"
            return "Click: open the Invoice Manager  ·  ✓ when it's sent"
        if step.action == "open_folder":
            return f"Click: open {step.folder or 'the project folder'}"
        script = self._find_project_script(project, step.action)
        return f"Click: {script.get('name')}" if script else ""

    def _hint_on_hover(self, widget, text_fn):
        """Show text_fn() in the hint line while the pointer (or the keyboard
        cursor) is on widget."""
        def on_enter(_e=None):
            if self.hint_callback:
                self.hint_callback(text_fn())

        def on_leave(_e=None):
            if self.hint_callback:
                self.hint_callback("")

        for w in [widget, *widget.winfo_children()]:
            w.bind("<Enter>", on_enter, add="+")
            w.bind("<Leave>", on_leave, add="+")

    def _run_next_step(self):
        step = self._workflow.next_step if self._workflow else None
        if step is not None and self.selected_project:
            self._recheck_step_for_launch(self.selected_project)
            current = self._workflow.next_step if self._workflow else None
            if current is not None and current.key == step.key:
                self._run_workflow_step(self.selected_project, current)
