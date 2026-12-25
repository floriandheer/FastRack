"""InvoiceManager — top-level window composing shell + sections.

In the hub (embedded) there are only the sections: their names are in the hub's sidebar, year and company
beside the title of the page (qml_hub/business.py), and its settings on the Settings page. By itself:

  ┌──────────────────────────────────────────────────────────────┐
  │  DebugBanner (only when active)                              │
  ├──────────────────────────────────────────────────────────────┤
  │  TopBar — title + year/company filters + reload              │
  ├──────────┬───────────────────────────────────────────────────┤
  │ Sidebar  │  Active section frame                              │
  │  nav     │                                                    │
  ├──────────┴───────────────────────────────────────────────────┤
  │  StatusBar — section-specific summary                         │
  └──────────────────────────────────────────────────────────────┘

The WC OrderMonitor and the legacy invoice scanner are kicked off in
background threads as soon as AppState is constructed — the user never
has to click Start. The sidebar Orders entry gets a red badge whenever
there are orders in `processing` status that need shipping.
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable, Dict, List, Optional

from shared_window_icon import apply_category_icon

from pathlib import Path

from invoice_manager.core import debug_mode as test_mode
from invoice_manager.core.debug_mode import (
    debug_boekhouding_base, perform_rollback, real_changes,
)
from invoice_manager.dialogs import ask_yes_no, show_error, show_info
from invoice_manager.shell.debug_banner import DebugBanner
from invoice_manager.shell.sidebar import Sidebar
from invoice_manager.shell.statusbar import StatusBar
from invoice_manager.shell.topbar import TopBar
from invoice_manager.state import AppState
from invoice_manager.theme import PALETTE, install_styles
from invoice_manager.sections.base import Section
from invoice_manager.sections.companies import CompaniesSection
from invoice_manager.sections.compose import ComposeSection
from invoice_manager.sections.dashboard import DashboardSection
from invoice_manager.sections.incoming import IncomingSection
from invoice_manager.sections.orders import OrdersSection
from invoice_manager.sections.outgoing import OutgoingSection
from invoice_manager.sections.settings import SettingsSection


class InvoiceManager:
    """Wires the shell + every section together. Owns the AppState.

    Can run as a standalone window OR be embedded inside another
    Tk app's frame (fastrack_hub mounts it inside the Business panel).
    """

    def __init__(self, parent, *, embedded: bool = False,
                 on_change: Optional[Callable[[], None]] = None,
                 on_settings: Optional[Callable[[], None]] = None,
                 start_workers: bool = True):
        """
        Args:
            parent: Tk root (standalone) or a Frame (embedded).
            embedded: If True, skip window-level configuration
                (title, geometry, icon, ttk theme) so the app renders
                inside the caller's parent frame without taking over
                window state.
            on_change: called when what the host shows around the sections
                may be different: section, summary, badges, years, company.
            on_settings: the host's own page for the settings, when embedded.
        """
        self.embedded = embedded
        self._on_change = on_change or (lambda: None)
        self._on_settings = on_settings
        self.badges: Dict[str, int] = {}
        self.topbar = self.sidebar = self.statusbar = None
        if embedded:
            # parent is a Frame inside the host app — derive the real
            # root for after()-marshalling but draw everything into
            # `container`, a Frame we own.
            self.root = parent.winfo_toplevel()
            self.container = tk.Frame(parent, bg=PALETTE["bg"])
            self.container.pack(fill="both", expand=True)
        else:
            self.root = parent
            self.root.title("Invoice Manager")
            self.root.geometry("1280x820")
            self.root.minsize(1100, 700)
            self.root.configure(bg=PALETTE["bg"])
            apply_category_icon(self.root, "Business")
            self.container = self.root

        # Only switch the global ttk theme when standalone — the host
        # picks its own. Named ``InvApp.*`` styles get registered
        # either way and don't conflict with the host's widgets.
        install_styles(self.root, set_theme=not embedded)

        self.state = AppState()
        self.state.on_year_change(self._broadcast_year)
        self.state.on_company_change(self._broadcast_company)

        # ----- chrome -----
        self.debug_banner = DebugBanner(
            self.container, self.state,
            on_exit_debug=self._request_exit_debug,
            on_open_folder=self._open_debug_folder,
        )
        if not embedded:
            self.topbar = TopBar(self.container, self.state, self._reload_active)
            self.topbar.pack(side="top", fill="x")
        # The project you came from (set by the host, see set_project_context).
        self.project_bar = tk.Frame(self.container, bg=PALETTE["card_bg"])
        self._project_bar_dismissed = None

        self.body = body = tk.Frame(self.container, bg=PALETTE["bg"])
        body.pack(side="top", fill="both", expand=True)

        if not embedded:
            self.sidebar = Sidebar(body, on_select=self.navigate)
            self.sidebar.pack(side="left", fill="y")
            if self.has_clients():
                from invoice_manager.widgets.buttons import secondary_button
                secondary_button(self.topbar, "Clients", self.open_clients).pack(side="right")

        self.content = tk.Frame(body, bg=PALETTE["bg"])
        self.content.pack(side="left", fill="both", expand=True)

        if not embedded:
            self.statusbar = StatusBar(self.container)
            self.statusbar.pack(side="bottom", fill="x")

        # ----- sections -----
        self.sections: Dict[str, Section] = {}
        self._mount_sections()
        for sec in self.sections.values():
            sec.set_status_dirty_callback(self._refresh_status)
        if not embedded:
            self._mount_sidebar()
        self._refresh_debug_banner()
        test_mode.on_change(self._test_mode_changed)

        # ----- background workers — start AFTER sections subscribe -----
        # Orders section + AppState observers are already registered, so
        # the monitor's first callback will land on a live listener.
        self.state.on_wc_orders(self._on_orders_for_badge)
        # When the legacy scan finishes it usually expands the set of
        # years the user can pick from — refresh the top-bar dropdown.
        self.state.on_legacy_scan(self._refresh_years)
        # start_workers=False builds the UI only (the hub preloads it behind
        # another panel); the host calls start_workers() when it is shown.
        self._workers_started = False
        if start_workers:
            self.start_workers()

        self.navigate("dashboard")

    def start_workers(self) -> None:
        """Start the WooCommerce monitor and the legacy invoice scan (once)."""
        if self._workers_started:
            return
        self._workers_started = True
        self.state.start_wc_monitor(self.root)
        self.state.start_legacy_scan(self.root)

    # ----- section setup ----------------------------------------------

    def _mount_sections(self) -> None:
        # Contacts lives in its own Business Tools window (see
        # PipelineScript_Business_Contacts.py) so it isn't mounted here —
        # both apps write to the same SQLite contacts table.
        self.sections["dashboard"] = DashboardSection(
            self.content, self.state, nav_to=self.navigate,
        )
        self.sections["compose"]   = ComposeSection(self.content, self.state)
        self.sections["outgoing"]  = OutgoingSection(self.content, self.state)
        self.sections["incoming"]  = IncomingSection(self.content, self.state)
        self.sections["orders"]    = OrdersSection(self.content, self.state)
        self.sections["companies"] = CompaniesSection(self.content, self.state)
        if self._on_settings is None:
            self.sections["settings"] = SettingsSection(
                self.content, self.state, on_debug_toggle=self._refresh_debug_banner,
            )

    @staticmethod
    def has_clients() -> bool:
        from contact_roles import enabled
        return enabled()

    def open_clients(self) -> None:
        from ui_contact_roles import open_roles
        open_roles(self.container, state=self.state)

    def _refresh_years(self) -> None:
        if self.topbar is not None:
            self.topbar.refresh_years()
        self._on_change()

    def _mount_sidebar(self) -> None:
        # Primary nav — Legacy import is merged into Outgoing via a toggle.
        for key in ("dashboard", "compose", "outgoing", "incoming", "orders"):
            sec = self.sections[key]
            self.sidebar.add(sec.sidebar_key, sec.title, sec.sidebar_icon)
        self.sidebar.add_separator()
        for key in ("companies", "settings"):
            sec = self.sections[key]
            self.sidebar.add(sec.sidebar_key, sec.title, sec.sidebar_icon)

    # ----- nav ---------------------------------------------------------

    _active: Optional[str] = None

    def set_project_context(self, project, *, on_invoice=None, on_record=None, on_back=None) -> None:
        """Show (or hide, project=None) a bar under the top bar for the
        project you came from: its name and what you can do for it here.
        `project` is the session's summary dict (ui_session_state)."""
        bar = self.project_bar
        for child in bar.winfo_children():
            child.destroy()
        pid = (project or {}).get("id")
        self.sections["compose"].suggest_project(project)
        if pid != self._project_bar_dismissed:
            self._project_bar_dismissed = None
        if not project or pid == self._project_bar_dismissed:
            bar.pack_forget()
            return
        bg = bar.cget("bg")
        from invoice_manager.widgets.buttons import primary_button, secondary_button
        text = " \u00b7 ".join(p for p in (project.get("name"), project.get("client"),
                                           project.get("category")) if p)
        tk.Label(bar, text="\U0001F4C1  " + text, bg=bg, fg=PALETTE["text"],
                 font=("Arial", 10, "bold"), anchor="w").pack(side="left", padx=(14, 10), pady=6)
        if not project.get("client_work"):
            tk.Label(bar, text="personal \u2014 not invoiced", bg=bg,
                     fg=PALETTE["text_dim"], font=("Arial", 9)).pack(side="left")

        def dismiss():
            self._project_bar_dismissed = pid
            bar.pack_forget()
        close = tk.Label(bar, text="\u2715", bg=bg, fg=PALETTE["text_dim"],
                         cursor="hand2", font=("Arial", 10))
        close.pack(side="right", padx=(6, 12))
        close.bind("<Button-1>", lambda _e: dismiss())
        if on_back:
            secondary_button(bar, "\u2190 Back to project", on_back).pack(side="right", padx=4, pady=4)
        if on_record:
            secondary_button(bar, "Project record", on_record).pack(side="right", padx=4, pady=4)
        if on_invoice and project.get("client_work"):
            primary_button(bar, "New invoice for this project", on_invoice).pack(side="right", padx=4, pady=4)
        bar.pack(side="top", fill="x", **({"after": self.topbar} if self.topbar else {"before": self.body}))

    def navigate(self, key: str) -> None:
        if key == "settings" and self._on_settings is not None:
            self._on_settings()
            return
        if key not in self.sections:
            return
        if self._active == key:
            return
        if self._active and self._active in self.sections:
            self.sections[self._active].unmount()
        self._active = key
        sec = self.sections[key]
        sec.mount()
        if not self.embedded:
            self.sidebar.set_active(key)
            self.topbar.set_title(sec.title)
        self._refresh_status()

    def _reload_active(self) -> None:
        if self._active:
            self.sections[self._active].reload()
            self._refresh_status()

    def _refresh_status(self) -> None:
        if self._active and self.statusbar is not None:
            self.statusbar.set(self.sections[self._active].summary())
        self._on_change()

    # ----- broadcasts -------------------------------------------------

    def _broadcast_year(self, year: int) -> None:
        for sec in self.sections.values():
            try:
                sec.on_year_change(year)
            except Exception:
                pass
        self._refresh_years()
        self._refresh_status()

    def _broadcast_company(self, company: str) -> None:
        for sec in self.sections.values():
            try:
                sec.on_company_change(company)
            except Exception:
                pass
        self._refresh_status()

    # ----- sidebar badge ----------------------------------------------

    def _on_orders_for_badge(self, orders: List[dict]) -> None:
        """Count of orders in 'processing' status — these are the ones
        that need shipping action. Renders as a red pill next to the
        Orders nav item; hidden when zero.
        """
        n = sum(1 for o in orders if o.get("status") == "processing")
        self.badges = {"orders": n} if n else {}
        if self.sidebar is not None:
            self.sidebar.set_badge("orders", n if n else None)
        self._on_change()

    # ----- debug banner -----------------------------------------------

    def _refresh_debug_banner(self) -> None:
        active = self.state.debug_session.is_active()
        self.debug_banner.refresh()
        self.debug_banner.pack_forget()
        if active:
            self.debug_banner.pack(side="top", fill="x", before=self.topbar or self.body)

    def _test_mode_changed(self) -> None:
        """It went on or off, or counts another file: here or in another window."""
        if self.container.winfo_exists():
            self._refresh_debug_banner()
            self._reload_active()

    def _on_debug_toggle(self) -> None:
        """Called by the Settings panel after it enters or exits debug
        mode (its own button paths). The banner has its own exit path.
        """
        self._refresh_debug_banner()

    def _open_debug_folder(self) -> None:
        """Banner "Open _DEBUG folder" button.

        Resolves Boekhouding/_DEBUG/ for the current config, creates it
        if it doesn't exist yet (so the user can open it even before any
        test PDFs have been generated), and hands it to the OS.
        """
        if not self.state.debug_session.is_active():
            return
        try:
            real = self.state.config.resolve_boekhouding_base()
            debug_dir = debug_boekhouding_base(Path(real))
            debug_dir.mkdir(parents=True, exist_ok=True)
            self.state.resolve_pdf_open(debug_dir)
        except Exception as e:
            show_error(self.container, "Open _DEBUG folder",
                       f"Could not open folder:\n{e}")

    def _request_exit_debug(self) -> None:
        """Banner Exit button: confirm, roll back DB + test PDFs, refresh
        both the banner and the Settings panel so they agree on state.
        """
        ds = self.state.debug_session
        if not ds.is_active():
            self._refresh_debug_banner()
            return
        pdf_count = len(test_mode.test_files(ds, self.state.registry))
        real = real_changes(ds, self.state.registry)
        if not ask_yes_no(
            self.container,
            "Switch off test mode",
            f"Switch off test mode?\n\n"
            f"  • Restore the invoice DB from snapshot\n"
            f"  • Delete {pdf_count} test PDF(s)\n\n"
            + (f"This is lost too, and is probably real:\n\n{real}\n\n" if real else "")
            + "Continue?",
        ):
            return
        report = perform_rollback(ds, self.state.registry, self.state.config.resolve_boekhouding_base())
        self._refresh_debug_banner()
        settings = self.sections.get("settings")
        if settings is not None and getattr(settings, "_built", False):
            try:
                settings._refresh_debug_status()
            except Exception:
                pass
        show_info(self.container, "Switch off test mode", report)


def main():
    root = tk.Tk()
    InvoiceManager(root)
    root.mainloop()


if __name__ == "__main__":
    main()
