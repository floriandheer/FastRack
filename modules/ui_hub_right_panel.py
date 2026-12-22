"""
UI Hub Right Panel - what the right-hand area shows: tracker, overview, invoices, sandbox, data apps.
"""

import tkinter as tk
from tkinter import messagebox
from typing import Dict, Optional
import threading

from rack_settings import get_rack_settings, join_native_path
from ui_theme import COLORS, CATEGORY_COLORS
from ui_pipeline_categories import CREATIVE_CATEGORIES, resolve_tool_ref, all_tool_refs
from pipeline_categories import archive_category as archive_category_for
from ui_project_overview import ProjectOverviewPanel
from ui_sandbox_browser import SandboxBrowserPanel
from ui_data_map_panel import DataMapPanel
from workstation_apps import (
    app_folders as workstation_app_folders, launch_app as launch_workstation_app,
    load_apps as load_workstation_apps,
)
from shared_logging import get_logger

logger = get_logger("pipeline")


# Invoice Manager is embedded in the right panel when the Business
# category is selected (in place of the project tracker). Imported on first
# use -- it pulls in invoice2data/yaml/PIL and costs ~0.3 s of startup that
# most launches never need.
def _invoice_manager_class():
    from invoice_manager.app import InvoiceManager
    return InvoiceManager


class HubRightPanelMixin:
    """Creates the right-hand panels on first use and swaps between them."""

    # ----- right-panel swap helpers ---------------------------------

    def _ensure_invoice_manager(self, start_workers=True):
        """Lazy-create the embedded InvoiceManager on first Business select.

        If creation fails (typically a missing/invalid global_invoice
        config.json), show a placeholder in the right panel instead of
        propagating — otherwise startup would crash because session
        restore opens the Business tab automatically.
        """
        if self.invoice_manager is None and not self._invoice_manager_failed:
            try:
                self.invoice_manager = _invoice_manager_class()(
                    self.invoice_manager_panel, embedded=True,
                    on_detach=self._detach_invoice_manager,
                    start_workers=False,
                )
            except Exception as exc:
                logger.exception("Failed to start embedded Invoice Manager")
                self._invoice_manager_failed = True
                self._show_invoice_manager_error(exc)
                return
        # A preloaded instance has no WooCommerce monitor / invoice scan yet:
        # those start the first time Business is actually shown.
        if start_workers and self.invoice_manager is not None:
            self.invoice_manager.start_workers()

    def _show_invoice_manager_error(self, exc: Exception):
        """Render a placeholder inside the invoice panel when startup fails."""
        for w in self.invoice_manager_panel.winfo_children():
            w.destroy()
        wrap = tk.Frame(self.invoice_manager_panel, bg=COLORS["bg_primary"])
        wrap.pack(fill=tk.BOTH, expand=True, padx=24, pady=24)
        tk.Label(
            wrap, text="Invoice Manager unavailable",
            bg=COLORS["bg_primary"], fg=COLORS.get("fg_primary", "#fff"),
            font=("Segoe UI", 14, "bold"),
            anchor="w", justify="left",
        ).pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            wrap, text=str(exc),
            bg=COLORS["bg_primary"], fg=COLORS.get("fg_secondary", "#bbb"),
            font=("Consolas", 10),
            wraplength=600, anchor="w", justify="left",
        ).pack(fill=tk.X, pady=(0, 12))
        tk.Label(
            wrap,
            text=("Fix the issue above (typically: copy "
                  "modules/invoice_manager/core/config.json.example into "
                  "%LOCALAPPDATA%\\PipelineManager\\global_invoice\\config.json "
                  "and edit it) then restart the hub."),
            bg=COLORS["bg_primary"], fg=COLORS.get("fg_secondary", "#bbb"),
            font=("Segoe UI", 10),
            wraplength=600, anchor="w", justify="left",
        ).pack(fill=tk.X)

    def _ensure_sandbox_browser(self, quiet=False):
        """Lazy-create the embedded Sandbox Browser on first Sandbox select
        (or preload). quiet: don't log its initial "Sandbox refreshed"."""
        if self.sandbox_browser is not None:
            return
        root_path = join_native_path(get_rack_settings().get_work_drive(), "_Sandbox")
        self.sandbox_browser = SandboxBrowserPanel(
            self.sandbox_browser_panel, root_path,
            status_callback=None if quiet else self.update_status,
            hint_callback=self._show_hint,
            # One folded state for every category's side panel: the
            # tracker's setting is the source of truth.
            details_collapsed=self._shared_details_collapsed(),
            on_details_collapsed=self._set_shared_details_collapsed,
        )
        self.sandbox_browser.pack(fill=tk.BOTH, expand=True)
        self.sandbox_browser.status_callback = self.update_status

    def _ensure_data_apps(self):
        """Lazy-create the Data Manager's data map (or finish the preload
        that is building it)."""
        if self.data_apps is not None:
            return
        self._finish_pending_preload(("data",))
        if self.data_apps is None:
            self._run_to_end(self._data_apps_builder())

    def _data_apps_builder(self):
        """Build the data map in slices (a generator); self.data_apps is
        only set once it is complete."""
        def app_names():
            try:
                return sorted(a.name for a in load_workstation_apps())
            except Exception:
                logger.exception("Could not read the workstation apps catalog")
                return []

        panel = DataMapPanel(
            self.data_apps_panel, self._make_data_app_tool_row, resolve_tool_ref,
            launch_app=self._launch_data_app, app_names=app_names,
            tool_refs=all_tool_refs, status=self.update_status,
            accent=CATEGORY_COLORS.get("DATA", COLORS["accent"]),
            # One folded state for every category's side panel: the
            # tracker's setting is the source of truth.
            details_collapsed=self._shared_details_collapsed(),
            on_details_collapsed=self._set_shared_details_collapsed,
            hint=self._show_hint,
            build_now=False,
            # Each folder in the mapped software path (P:\Software) is a
            # software setup: its pipeline files
            pipeline_root=self.settings.get_mapped_software_path,
            app_folders=workstation_app_folders,
            # One folder per device (P:\Hardware): listed for the hardware
            # datasets the user adds, never scanned into datasets
            hardware_root=self.settings.get_mapped_hardware_path,
        )
        panel.pack(fill=tk.BOTH, expand=True)
        try:
            yield
            yield from panel.refresh_steps()
        except BaseException:
            panel.destroy()  # closed part-way: start again next time
            raise
        panel.on_details_changed = self._refresh_details_focus
        self.data_apps = panel

    def _launch_data_app(self, name):
        """Start a catalog app from the data map. Locating the exe can hit
        the registry, so it runs off the UI thread."""
        self.update_status(f"Launching {name}...")

        def work():
            try:
                error = launch_workstation_app(name)
            except Exception as e:
                logger.exception(f"Could not launch {name}")
                error = f"Could not launch {name}: {e}"
            if error:
                self.root.after(0, lambda: self.update_status(error, "error"))
            else:
                self.root.after(0, lambda: self.update_status(f"{name} launched.", "success"))

        threading.Thread(target=work, daemon=True).start()

    def _make_data_app_tool_row(self, parent, category_key, script_key, subcat_key, script_data):
        """A sidebar-style tool row for an app card. Kept out of the
        sidebar's keyboard-navigation list (self.tool_buttons)."""
        saved, self.tool_buttons = self.tool_buttons, []
        try:
            self._create_tool_button(parent, category_key, script_key, subcat_key, script_data)
        finally:
            self.tool_buttons = saved

    # ---- Overview board ----------------------------------------------------

    def _ensure_overview(self):
        if self.overview is None:
            self.overview = ProjectOverviewPanel(
                self.overview_panel, self.project_tracker,
                on_show_project=self._show_project_from_overview,
                categories=self._overview_categories,
                status_callback=self.update_status,
                hint_callback=self._show_hint,
            )
            self.overview.pack(fill=tk.BOTH, expand=True)
            # D can step into its Selected Project panel; keep that focus
            # lit when the panel's contents change.
            self.overview.on_details_changed = self._refresh_details_focus
        return self.overview

    def _overview_categories(self):
        """The board's columns: the project categories on the sidebar, in
        its order."""
        keys = [k for k in self.CATEGORY_ORDER + self.OPERATIONS_ORDER if k in CREATIVE_CATEGORIES]
        return [CREATIVE_CATEGORIES[k].get("category_key", k) for k in keys]

    def _show_overview_panel(self):
        """Swap the right-hand slot to the Overview board."""
        self._ensure_overview()
        self._raise_right_panel("overview")
        self.overview.on_shown()

    def _active_overview(self):
        overview = getattr(self, "overview", None)
        if overview is not None and self.right_panel_showing("overview"):
            return overview
        return None

    def _refresh_overview_if_showing(self):
        overview = self._active_overview()
        if overview is not None:
            overview.refresh()

    def _show_project_from_overview(self, project_id):
        """Double-click / Enter on a card: the project in its category,
        selected, with keyboard focus on the list."""
        tracker = self.project_tracker
        project = tracker.db.get_project_by_id(project_id)
        if project is None:
            return
        tracker.focus_project(project_id)
        key = self._project_category_key(project)
        if key:
            self.session.set_categories([key])
            self._flush_category_apply()
            tracker.select_project_by_id(project_id)
        self.focused_panel = "tracker"
        self._update_panel_focus()
        self._focus_tracker_widget()

    def toggle_star(self):
        """F: star or unstar the selected project(s), on the board or in
        the project list."""
        if not self._should_handle_keyboard():
            return
        overview = self._active_overview()
        if overview is not None:
            overview.toggle_star()
        elif self.right_panel_showing("tracker") and getattr(self, "project_tracker", None):
            self.project_tracker.toggle_star()

    def _show_data_apps_panel(self):
        """Swap the right-hand slot to the Data Manager's data map."""
        self._ensure_data_apps()
        self.data_apps.sync_details_collapsed(self._shared_details_collapsed())
        self._raise_right_panel("data")

    def _shared_details_collapsed(self):
        tracker = getattr(self, "project_tracker", None)
        return bool(getattr(tracker, "_details_collapsed", False))

    def _set_shared_details_collapsed(self, collapsed):
        """The Sandbox panel was folded/unfolded: apply it to the tracker's
        panel too (which also saves it)."""
        tracker = getattr(self, "project_tracker", None)
        if tracker is not None and tracker._details_collapsed != collapsed:
            tracker._set_details_collapsed(collapsed)

    def _show_sandbox_browser_panel(self):
        """Swap the right-hand slot to the Sandbox Browser."""
        just_created = self.sandbox_browser is None
        self._ensure_sandbox_browser()
        self.sandbox_browser.sync_details_collapsed(self._shared_details_collapsed())
        self._raise_right_panel("sandbox")
        if just_created:
            return  # it read the folder while being built
        # Re-read the folder from disk shortly after the panel is on screen,
        # not before: the switch itself stays instant, and flicking past
        # Sandbox with the keyboard skips the disk read altogether.
        job = getattr(self, "_sandbox_refresh_job", None)
        if job is not None:
            self.root.after_cancel(job)
        self._sandbox_refresh_job = self.root.after(60, self._refresh_sandbox_if_showing)

    def _refresh_sandbox_if_showing(self):
        self._sandbox_refresh_job = None
        if self.sandbox_browser is not None and self.right_panel_showing("sandbox"):
            self.sandbox_browser.refresh()

    def _show_invoice_manager_panel(self):
        """Swap the right-hand slot to the Invoice Manager.

        If the user has popped the Invoice Manager into its own
        floating window, raise that instead of re-embedding — we never
        want two copies running with separate AppState/monitors.
        """
        if self._detached_invoice_window is not None \
                and self._detached_invoice_window.winfo_exists():
            self._raise_right_panel("blank")
            self._detached_invoice_window.deiconify()
            self._detached_invoice_window.lift()
            self._detached_invoice_window.focus_set()
            return
        self._ensure_invoice_manager()
        self._raise_right_panel("invoice")
        self._update_business_context()

    # ---- the project you came from ----------------------------------------

    def _update_business_context(self):
        """Business shows the current project (the one last selected in the
        tracker) with what applies to it: a new invoice for it, its record,
        and the way back to it."""
        manager = self.invoice_manager
        if manager is None or not hasattr(manager, "set_project_context"):
            return
        project = self.session.project
        if not project:
            manager.set_project_context(None)
            return
        pid = project["id"]
        tracker = self.project_tracker
        on_invoice = None
        if project.get("client_work"):
            def on_invoice():
                row = tracker.db.get_project_by_id(pid)
                if row is not None and not tracker._open_project_invoice(row, state=manager.state):
                    messagebox.showinfo("Invoice", "This project can't be invoiced from here.",
                                        parent=self.root)
        manager.set_project_context(
            project, on_invoice=on_invoice,
            on_record=lambda: tracker.open_project_record(pid),
            on_back=lambda: self._back_to_project(pid))

    def _project_category_key(self, project: Dict) -> Optional[str]:
        category = archive_category_for(project.get("project_type", "")) or project.get("category")
        key = (category or "").upper()
        return key if key in CREATIVE_CATEGORIES else None

    def _back_to_project(self, project_id: str):
        """Leave Business for the project's category, with it selected."""
        tracker = self.project_tracker
        project = tracker.db.get_project_by_id(project_id)
        if project is None:
            return
        tracker.focus_project(project_id)
        self._show_project_category(project)

    def _show_project_category(self, project: Optional[Dict]):
        key = self._project_category_key(project or {})
        if key and key not in self.selected_categories:
            self.session.set_categories([key])
            self._flush_category_apply()

    def _detach_invoice_manager(self):
        """Pop the embedded Invoice Manager out into its own Toplevel.

        Tears down the embedded instance (stopping its WC monitor
        thread) so the floating copy is the sole owner of the
        AppState — otherwise both would poll WooCommerce in parallel.
        """
        # Stop the embedded WC monitor before we drop the reference.
        if self.invoice_manager is not None:
            try:
                monitor = self.invoice_manager.state.wc_monitor()
                if monitor is not None:
                    monitor.stop_monitoring()
            except Exception:
                logger.exception("Failed to stop embedded WC monitor")

        # Destroy embedded widgets and hide the slot.
        for w in self.invoice_manager_panel.winfo_children():
            w.destroy()
        self._raise_right_panel("blank")
        self.invoice_manager = None

        # Reopen as a floating Toplevel — standalone path applies its
        # own title/geometry/icon.
        win = tk.Toplevel(self.root)
        self._detached_invoice_window = win
        win.protocol("WM_DELETE_WINDOW", self._on_detached_invoice_closed)
        self._detached_invoice_manager = _invoice_manager_class()(win)
        win.lift()
        win.focus_set()

    def _on_detached_invoice_closed(self):
        """Clean up after the floating Invoice Manager window is closed.

        Stops the WC monitor so its polling thread doesn't outlive
        the window. Next Business click will lazy-create a fresh
        embedded instance via `_ensure_invoice_manager`.
        """
        if self._detached_invoice_manager is not None:
            try:
                monitor = self._detached_invoice_manager.state.wc_monitor()
                if monitor is not None:
                    monitor.stop_monitoring()
            except Exception:
                logger.exception("Failed to stop detached WC monitor")
        win = self._detached_invoice_window
        self._detached_invoice_window = None
        self._detached_invoice_manager = None
        if win is not None:
            try:
                win.destroy()
            except tk.TclError:
                pass

    def _show_tracker_panel(self):
        """Swap the right-hand slot back to the Project Tracker."""
        self._raise_right_panel("tracker")

    def _hide_right_panels(self):
        """Hide all right-hand slots (operations-only selection)."""
        self._raise_right_panel("blank")

    def _raise_right_panel(self, name):
        """Bring one stacked right-hand panel to the front."""
        if self._right_panel == name:
            return
        previous = self._right_panels.get(self._right_panel)
        self._right_panel = name
        self._right_panels[name].tkraise()
        # Keyboard focus must not stay on a widget that is now hidden behind
        # the new panel (keys and the Windows wheel go to the focus widget).
        if previous is not None:
            try:
                focused = self.root.focus_get()
            except (tk.TclError, KeyError):
                focused = None
            if focused is not None and str(focused).startswith(str(previous) + "."):
                self.root.focus_set()
        # The side panel that had keyboard focus may be gone with it.
        self._refresh_details_focus()

    def right_panel_showing(self, name):
        """True while the stacked right-hand panel `name` ("tracker",
        "invoice", "sandbox", "data" or "blank") is the one in front."""
        return self._right_panel == name

    def _restore_session_state(self):
        """Restore saved state from last session (category, scope, etc.).

        Scopes now live in the shared session (seeded from config at
        construction). If the hub's config has no scope key yet, migrate
        from the tracker's legacy per-tracker settings once.
        """
        if self.config_manager.config.get("filter_scopes") is None and \
                hasattr(self, 'project_tracker') and self.project_tracker is not None:
            legacy = getattr(self.project_tracker, 'filter_scopes', None)
            if legacy:
                self.session.set_scopes(legacy)
                self.config_manager.config["filter_scopes"] = sorted(legacy)
                self.config_manager._save_config()

        self._update_scope_button_styles()

        # Restore last selected categories (multi) from config, falling back
        # to the legacy single-category key.
        saved_list = self.config_manager.config.get("last_selected_categories")
        if saved_list is None:
            legacy = self.config_manager.config.get("last_selected_category")
            saved_list = [legacy] if legacy else []
        # Something is always selected: on a first run (or when the saved
        # category no longer exists) that is the first category.
        valid = [k for k in saved_list if k in self.NAV_ORDER] or [self._fallback_category()]
        self.session.set_categories(valid)
        # The session was seeded with these same values at __init__, so
        # set_categories may no-op and listeners never fire. Sync the UI
        # (button styles, tracker filter) explicitly so the saved
        # selection is visibly restored.
        self._apply_categories()
        self._flush_category_apply()

        # Restoring the category usually refreshed the tracker already; if it
        # didn't (Business/Sandbox selected), build the list once now.
        if getattr(self, 'project_tracker', None) is not None:
            self.project_tracker.flush_initial_refresh()

        # Ensure categories panel is focused by default, the arrow cursor on
        # the restored selection
        self.focused_panel = "categories"
        self.category_focus_index = 0
        self._sync_focus_to_selection()
        self._update_panel_focus()

    def _show_hint(self, text):
        """Show a hint in the status bar header."""
        if hasattr(self, 'header_hint_label'):
            self.header_hint_label.config(text=text)
