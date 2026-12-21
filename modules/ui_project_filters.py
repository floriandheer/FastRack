"""Project Explorer filter bar: search, Personal/Work, Active/Archive/Sandbox
and the Physical type pills."""
import tkinter as tk
from typing import Dict, List

import project_listing


def event_has_shift(event) -> bool:
    """True if a Tk event has the Shift modifier held."""
    return bool(getattr(event, "state", 0) & 0x0001)


class ProjectFiltersMixin:
    """The tracker's filters. Changing one rebuilds the project list."""

    def _init_filters(self):
        # Filter status (load from settings)
        # Status filter toggles — multiple can be active at once
        saved_statuses = self.settings.get("filter_statuses", None)
        # Backwards compat: old single "filter_status" setting
        if saved_statuses is None:
            old = self.settings.get("filter_status", "active")
            saved_statuses = ["active", "sandbox", "archived"] if old == "all" else [old]
        self.filter_toggles = {
            "active": tk.BooleanVar(value="active" in saved_statuses),
            "sandbox": tk.BooleanVar(value="sandbox" in saved_statuses),
            "archived": tk.BooleanVar(value="archived" in saved_statuses),
        }

        # Scope filter — set of enabled scopes (subset of {"personal", "client"}).
        # Empty set is allowed and means "show nothing for scope". Session
        # wins when present; otherwise load from the tracker's own settings.
        if self.session is not None:
            self.filter_scopes = set(self.session.scopes)
            self.session.add_listener(self._on_session_change)
        else:
            saved_scopes = self.settings.get("filter_scopes", None)
            if saved_scopes is None:
                # Backward compat with old single "filter_scope" string setting.
                old = self.settings.get("filter_scope", "all")
                saved_scopes = ["personal", "client"] if old == "all" else [old]
            self.filter_scopes = {s for s in saved_scopes if s in ("personal", "client")}
        self.scope_buttons = {}

        # Search query
        self.search_query = tk.StringVar()
        self.search_query.trace_add('write', self._on_search_changed)

    def _build_filter_bar(self, right_frame):
        # Top: Search and filter
        controls_frame = tk.Frame(right_frame, bg="#0d1117")
        controls_frame.pack(fill=tk.X, padx=10, pady=10)

        # Search
        search_label = tk.Label(controls_frame, text="Search:", bg="#0d1117", fg="white", font=("Arial", 9))
        search_label.grid(row=0, column=0, sticky=tk.W, pady=5)

        self.search_entry = tk.Entry(controls_frame, textvariable=self.search_query, bg="#1c2128", fg="white",
                               insertbackground="white", font=("Arial", 10), width=30)
        self.search_entry.grid(row=0, column=1, sticky=tk.W, padx=(5, 15), pady=5)

        # Search hint on hover
        def on_search_enter(e):
            if self.hint_callback:
                self.hint_callback("Shortcut: Ctrl+F or /")

        def on_search_leave(e):
            if self.hint_callback:
                self.hint_callback("")

        search_label.bind("<Enter>", on_search_enter)
        search_label.bind("<Leave>", on_search_leave)
        self.search_entry.bind("<Enter>", on_search_enter)
        self.search_entry.bind("<Leave>", on_search_leave)

        # Scope toggle buttons (Personal / Work) — moved from the hub so the
        # project-filtering controls live next to the projects they affect.
        scope_frame = tk.Frame(controls_frame, bg="#0d1117")
        scope_frame.grid(row=0, column=2, sticky=tk.W, padx=(15, 0), pady=5)

        for idx, (value, text, shortcut) in enumerate(
            [("personal", "Personal", "1"), ("client", "Work", "2")]
        ):
            btn = tk.Label(
                scope_frame,
                text=text,
                font=("Arial", 9),
                fg="white",
                bg="#1c2128",
                padx=12,
                pady=4,
                cursor="hand2",
            )
            btn.pack(side=tk.LEFT, padx=(0, 2))

            def make_click(v):
                def on_click(e):
                    # Shift+click: toggle (multi-select).
                    # Plain click: select only this scope.
                    if self.session is not None:
                        self.session.toggle_scope(v, additive=event_has_shift(e))
                    else:
                        if event_has_shift(e):
                            new = set(self.filter_scopes)
                            if v in new:
                                new.discard(v)
                            else:
                                new.add(v)
                        else:
                            new = {v}
                        self.set_scopes(new)
                return on_click

            def make_enter(v, b, s):
                def on_enter(e):
                    if v not in self.filter_scopes:
                        b.configure(bg="#2d333b")
                    if self.hint_callback:
                        self.hint_callback(f"Shortcut: {s}")
                return on_enter

            def make_leave(v, b):
                def on_leave(e):
                    if v not in self.filter_scopes:
                        b.configure(bg="#1c2128")
                    if self.hint_callback:
                        self.hint_callback("")
                return on_leave

            btn.bind("<Button-1>", make_click(value))
            btn.bind("<Enter>", make_enter(value, btn, shortcut))
            btn.bind("<Leave>", make_leave(value, btn))

            self.scope_buttons[value] = btn

        self._update_scope_button_styles()

        # Filter buttons frame. Active/Archive are status toggles; Sandbox is
        # an orthogonal flag, so it sits in its own group separated by a thin
        # vertical divider to make the distinction visible at a glance.
        filter_frame = tk.Frame(controls_frame, bg="#0d1117")
        filter_frame.grid(row=0, column=3, sticky=tk.W, padx=(15, 0), pady=5)

        # Status group (Active, Archive)
        status_group = tk.Frame(filter_frame, bg="#0d1117")
        status_group.pack(side=tk.LEFT)

        # Store filter buttons for styling updates
        self.filter_buttons = {}

        # Sandbox uses an amber accent when selected to reinforce that it's
        # a distinct flag, not a status — matches the list-view sandbox tag.
        # Amber instead of purple so it doesn't clash with the Audio category
        # color.
        SANDBOX_SELECTED_BG = "#b45309"
        SANDBOX_SELECTED_FG = "#ffffff"
        SANDBOX_BASE_BG = "#1c2128"
        SANDBOX_HOVER_BG = "#3a2c14"

        def create_filter_toggle(parent, text, value, shortcut):
            """Create a filter toggle button (can be independently on/off)."""
            is_sandbox_btn = value == "sandbox"
            btn = tk.Label(
                parent,
                text=text,
                font=("Arial", 9),
                fg="white",
                bg=SANDBOX_BASE_BG,
                padx=12,
                pady=4,
                cursor="hand2"
            )
            btn.pack(side=tk.LEFT, padx=(0, 2))

            def on_click(e):
                # Sandbox is an extra modifier on top of the Active/Archive
                # status toggles, so it's always additive — clicking it just
                # flips its own state and leaves the rest alone. Shift+click
                # on any toggle is also additive (multi-select). A plain click
                # on Active/Archive collapses the *status* selection to that
                # one, but preserves Sandbox.
                if is_sandbox_btn or event_has_shift(e):
                    var = self.filter_toggles[value]
                    var.set(not var.get())
                else:
                    for k, v in self.filter_toggles.items():
                        if k == "sandbox":
                            continue
                        v.set(k == value)
                self._on_filter_changed()

            def on_enter(e):
                if not self.filter_toggles[value].get():
                    btn.configure(bg=SANDBOX_HOVER_BG if is_sandbox_btn else "#2d333b")
                # Show shortcut hint
                if self.hint_callback:
                    self.hint_callback(f"Toggle: {shortcut}")

            def on_leave(e):
                if not self.filter_toggles[value].get():
                    btn.configure(bg=SANDBOX_BASE_BG)
                # Clear shortcut hint
                if self.hint_callback:
                    self.hint_callback("")

            btn.bind("<Button-1>", on_click)
            btn.bind("<Enter>", on_enter)
            btn.bind("<Leave>", on_leave)

            self.filter_buttons[value] = btn
            return btn

        create_filter_toggle(status_group, "Active", "active", "4")
        create_filter_toggle(status_group, "Archive", "archived", "6")

        # Sandbox flag toggle — same row as the status toggles, with a small
        # gap (matching the gap between Work and Active) to visually group it
        # apart without a label or divider.
        tk.Frame(filter_frame, bg="#0d1117", width=15).pack(side=tk.LEFT)
        create_filter_toggle(filter_frame, "Sandbox", "sandbox", "5")

        # Update initial button styling
        self._update_filter_button_styles()

        # Spacer column that keeps the controls left-aligned (the project
        # count that used to fill it now lives under the project list).
        controls_frame.columnconfigure(4, weight=1)

        # With both side panels open on a small screen the list column is too
        # narrow for search + toggles on one line: drop the toggles to a
        # second row instead of letting them run off the edge.
        self._controls_wrapped = False
        self._controls_parts = (controls_frame, search_label, scope_frame, filter_frame)
        controls_frame.bind("<Configure>", self._reflow_controls, add="+")

    def _build_physical_filter(self, list_header):
        # Physical subtype filter pills: next to the "Projects" label rather
        # than on an extra row, so the header keeps the same height in every
        # category (hidden unless Physical is selected).
        self.physical_subtype_frame = tk.Frame(list_header, bg="#0d1117")
        self.filter_physical_subtype = tk.StringVar(value="all")
        self.physical_subtype_buttons = {}

        subtype_label = tk.Label(
            self.physical_subtype_frame, text="Type:", bg="#0d1117", fg="#8b949e",
            font=("Arial", 9)
        )
        subtype_label.pack(side=tk.LEFT, padx=(0, 5))

        for value, text in [("all", "All"), ("Order", "Order"), ("Product", "Product"), ("Project", "Project")]:
            btn = tk.Label(
                self.physical_subtype_frame,
                text=text,
                font=("Arial", 9),
                fg="white",
                bg="#1c2128",
                padx=10,
                pady=3,
                cursor="hand2"
            )
            btn.pack(side=tk.LEFT, padx=(0, 2))

            def make_click(v):
                def on_click(e):
                    self.filter_physical_subtype.set(v)
                    self._update_physical_subtype_styles()
                    self.refresh_project_list()
                return on_click

            def make_enter(v, b):
                def on_enter(e):
                    if self.filter_physical_subtype.get() != v:
                        b.configure(bg="#2d333b")
                return on_enter

            def make_leave(v, b):
                def on_leave(e):
                    if self.filter_physical_subtype.get() != v:
                        b.configure(bg="#1c2128")
                return on_leave

            btn.bind("<Button-1>", make_click(value))
            btn.bind("<Enter>", make_enter(value, btn))
            btn.bind("<Leave>", make_leave(value, btn))
            self.physical_subtype_buttons[value] = btn

        self._update_physical_subtype_styles()

    def _reflow_controls(self, event=None):
        """Put the scope/status toggles beside the search box when they fit,
        otherwise on their own row underneath it."""
        controls, search_label, scope_frame, filter_frame = self._controls_parts
        if event is not None and event.widget is not controls:
            return
        one_line = (search_label.winfo_reqwidth() + 5 + self.search_entry.winfo_reqwidth() + 15
                    + 15 + scope_frame.winfo_reqwidth() + 15 + filter_frame.winfo_reqwidth())
        wrap = controls.winfo_width() < one_line
        if wrap == self._controls_wrapped:
            return
        self._controls_wrapped = wrap
        if wrap:
            # Both span the whole second row; the status toggles are offset
            # past the scope toggles so the two groups sit side by side.
            scope_frame.grid(row=1, column=0, columnspan=5, sticky=tk.W, padx=0, pady=(0, 5))
            filter_frame.grid(row=1, column=0, columnspan=5, sticky=tk.W,
                              padx=(scope_frame.winfo_reqwidth() + 15, 0), pady=(0, 5))
        else:
            scope_frame.grid(row=0, column=2, columnspan=1, sticky=tk.W, padx=(15, 0), pady=5)
            filter_frame.grid(row=0, column=3, columnspan=1, sticky=tk.W, padx=(15, 0), pady=5)

    def _on_search_changed(self, *args):
        """Handle search query change."""
        self.refresh_project_list()

    def _on_filter_changed(self, event=None):
        """Handle filter status change."""
        # Save filter preference
        self.settings.set("filter_statuses", list(self._get_active_statuses()))
        # Update button styles
        self._update_filter_button_styles()
        self.refresh_project_list()

    def _get_active_statuses(self) -> set:
        """Get the set of currently enabled status filters."""
        return {k for k, v in self.filter_toggles.items() if v.get()}

    def _update_filter_button_styles(self):
        """Update filter button visual states based on current toggles.

        Active / Archive use the blue accent when on. Sandbox uses its own
        orange accent to reinforce that it's an orthogonal flag rather than
        another status option.
        """
        if not hasattr(self, 'filter_buttons'):
            return
        for value, btn in self.filter_buttons.items():
            is_on = self.filter_toggles[value].get()
            if value == "sandbox":
                if is_on:
                    btn.configure(bg="#b45309", fg="#ffffff")
                else:
                    btn.configure(bg="#1c2128", fg="white")
            else:
                if is_on:
                    btn.configure(bg="#58a6ff", fg="white")
                else:
                    btn.configure(bg="#1c2128", fg="white")

    def _update_physical_subtype_styles(self):
        """Update physical subtype button visual states."""
        if not hasattr(self, 'physical_subtype_buttons'):
            return
        current = self.filter_physical_subtype.get()
        for value, btn in self.physical_subtype_buttons.items():
            if value == current:
                btn.configure(bg="#58a6ff", fg="white")
            else:
                btn.configure(bg="#1c2128", fg="white")

    def _update_physical_subtype_visibility(self):
        """Show/hide physical subtype pills based on category and scope."""
        if not hasattr(self, 'physical_subtype_frame'):
            return
        # Physical pills are only meaningful when Physical is the single selection.
        is_physical = self.selected_categories == {"Physical"}
        # Show whenever client scope is enabled (alone or alongside personal).
        is_work_or_all = "client" in self.filter_scopes

        if is_physical and is_work_or_all:
            self.physical_subtype_frame.pack(side=tk.LEFT, padx=(15, 0), after=self._projects_label)
        else:
            self.physical_subtype_frame.pack_forget()
            # Reset filter when hidden so it doesn't silently filter
            if self.filter_physical_subtype.get() != "all":
                self.filter_physical_subtype.set("all")
                self._update_physical_subtype_styles()

    def set_scopes(self, scopes):
        """Set the scope filter set (called from external UI like pipeline).

        When wired to a session, writes through the session (which then
        notifies the listener and updates our cached filter_scopes). Without
        a session, updates the cache directly.
        """
        new_scopes = {s for s in scopes if s in ("personal", "client")}
        if self.session is not None:
            self.session.set_scopes(new_scopes)
        else:
            self.filter_scopes = new_scopes
            self._on_scope_changed()

    def _on_session_change(self, change):
        """Listener for the shared SessionState. Only scopes flow in via
        session today; categories are pushed from the hub through
        `set_categories`."""
        from ui_session_state import CHANGE_SCOPES
        if change == CHANGE_SCOPES:
            self.filter_scopes = set(self.session.scopes)
            self._on_scope_changed(persist=False)

    def _on_scope_changed(self, event=None, persist=True):
        """Handle scope filter change."""
        # Persist scope preference as a list, only when we own persistence
        # (no session). When a session drives us, persistence lives there.
        if persist and self.session is None:
            self.settings.set("filter_scopes", sorted(self.filter_scopes))
        # Update button styles (if buttons exist in this UI)
        self._update_scope_button_styles()
        self._update_physical_subtype_visibility()
        self.refresh_project_list()

    def _update_scope_button_styles(self):
        """Update scope button visual states based on current selection."""
        if not hasattr(self, 'scope_buttons') or not self.scope_buttons:
            return
        for value, btn in self.scope_buttons.items():
            if value in self.filter_scopes:
                # Selected state - highlighted
                btn.configure(bg="#58a6ff", fg="white")
            else:
                # Unselected state
                btn.configure(bg="#1c2128", fg="white")

    # ---- going to a project shows it, whatever the filters were ----------

    _is_personal_project = staticmethod(project_listing.is_personal)

    @staticmethod
    def _status_key(project: Dict) -> str:
        """The status toggle that is the project's own: sandbox (a flag, any
        status), else active or archived."""
        if (project.get("metadata") or {}).get("is_sandbox"):
            return "sandbox"
        return "archived" if project.get("status") == "archived" else "active"

    def _statuses_show(self, project: Dict) -> bool:
        """Do the status toggles list this project (as refresh_project_list)?"""
        enabled = self._get_active_statuses()
        if (project.get("metadata") or {}).get("is_sandbox") and "sandbox" in enabled:
            return True
        if project.get("status") == "archived":
            return "archived" in enabled
        return self._status_key(project) in enabled

    _VIEW_LABELS = {"personal": "Personal", "client": "Work", "active": "Active",
                    "sandbox": "Sandbox", "archived": "Archive"}

    def _show_view_of(self, project: Dict) -> List[str]:
        """Going to a project (from the Overview, or back from Business): when
        the filters hide it, switch them to the project's own: Personal or
        Work, and Active, Sandbox or Archive. Filters that already show it
        stay as they are. Returns the labels switched to."""
        switched = []
        scope = "personal" if self._is_personal_project(project) else "client"
        if scope not in self.filter_scopes:
            self.set_scopes({scope})
            switched.append(self._VIEW_LABELS[scope])
        if not self._statuses_show(project):
            status = self._status_key(project)
            for key, var in self.filter_toggles.items():
                var.set(key == status)
            self._on_filter_changed()
            switched.append(self._VIEW_LABELS[status])
        if switched:
            self._update_status(f"Showing {' '.join(switched)} projects")
        return switched
