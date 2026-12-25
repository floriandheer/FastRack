"""Business: the sections of the Invoice Manager, drawn by Qt Quick through tkqt.py.

They run as they are (numbering, filing, WooCommerce, test mode), so there is one set of invoice rules. What is around them is the
hub's: their names are at the bottom of the sidebar (dock.py), year and company beside the title (BusinessPage.qml), the selected invoice
in the panel on the right (invoice_panel.py) and the settings on the Settings page (settings_pages.py). There is one
Invoice Manager: popOut() moves it to a window of its own (BusinessWindow.qml) and back, with whatever was being typed in it.
"""
from PySide6.QtCore import Property, QObject, QPoint, QRect, Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem
from shiboken6 import isValid

from hub_commands import BusinessContext
from shared_appdata import get_appdata_path
from shared_logging import get_logger

from . import invoice_panel, tkqt
from .finder import SECTIONS

logger = get_logger("pipeline")


class Business(BusinessContext, QObject):
    apartChanged = Signal()
    drawn = Signal()                    # another section, year or company, or what is said about them
    selectionChanged = Signal()         # another invoice is selected
    menuAsked = Signal()                # a right-click on it

    LEFT = ("dashboard", "compose", "outgoing", "incoming", "orders", "companies")

    def __init__(self, hub):
        super().__init__()
        self._hub, self.session, self.project_tracker, self.live = hub, hub.session, hub.tracker, hub.live
        self.window = self.root = self.invoice_manager = self._own = None
        self._apart, self._details = False, None

    # ----- the page

    @Slot(QQuickItem)
    def show(self, area):
        if self.window is None:
            self.window = self.root = tkqt.Tk(bg="#0d1117")
            self.invoice_manager_panel = tkqt.Frame(self.window, bg="#0d1117")
            self.invoice_manager_panel.pack(fill="both", expand=True)
        self.window._item.setParentItem(area)
        self._open()

    def _open(self):
        if self.invoice_manager is None:
            for kid in self.invoice_manager_panel.winfo_children():
                kid.destroy()
            try:
                app = tkqt.load("invoice_manager.app")
                with tkqt.standing_in():        # it imports helpers while it builds
                    self.invoice_manager = app.InvoiceManager(self.invoice_manager_panel, embedded=True,
                                                              on_change=self._changed, on_settings=lambda: self._hub.openSettings("", "Business"),
                                                              start_workers=False)
                    outgoing = self.invoice_manager.sections["outgoing"]
                    outgoing.on_pick, outgoing.on_menu = self._picked, self.menuAsked.emit
            except Exception as exc:
                logger.exception("Business could not start")
                self._show_error(exc)
                return
            self._changed()
        if self.live:
            self.invoice_manager.start_workers()
        self._update_business_context()

    def settings_changed(self):
        """The Settings page closed: the webshop may be known now."""
        if self.invoice_manager is not None:
            if self.live and self.invoice_manager._workers_started:
                self.state.start_wc_monitor(self.root)      # does nothing when it runs, or when there is no login
            self.reload()

    def shop_changed(self, config):
        """The Settings page saved something about the webshop: the monitor that runs goes on with it."""
        monitor = self.state.wc_monitor() if self.state else None
        if monitor is not None:
            for part in ("woocommerce", "monitoring", "filters"):
                monitor.config.config.setdefault(part, {}).update(config.get(part, {}))

    def banner(self):
        """Test mode was switched on or off."""
        if self.invoice_manager is not None:
            self.invoice_manager._refresh_debug_banner()
            self.reload()

    def _show_error(self, exc):
        """What went wrong, in the page's place."""
        wrap = tkqt.Frame(self.invoice_manager_panel, bg="#0d1117")
        wrap.pack(fill="both", expand=True, padx=24, pady=24)
        for text, color, font, below in (
                ("Business could not start", "#ffffff", ("Segoe UI", 14, "bold"), 8), (str(exc), "#bbbbbb", ("Consolas", 10), 12),
                ("Fix the issue above, then press F5. Usually it is the settings file: copy modules/invoice_manager/core/"
                 f"config.json.example to {get_appdata_path() / 'global_invoice' / 'config.json'} and edit it.",
                 "#bbbbbb", ("Segoe UI", 10), 0)):
            tkqt.Label(wrap, text=text, bg="#0d1117", fg=color, font=font, wraplength=600, anchor="w",
                       justify="left").pack(fill="x", pady=(0, below))

    @Slot()
    def hide(self):
        if self.window is not None and self.window._item is not None:
            if isValid(self.window._item):      # not when the whole window is closing
                self.window._item.setParentItem(None)

    @Slot(float, float)
    def resize(self, width, height):
        if self.window is not None:
            self.window.resize(width, height)

    # ----- a window of its own

    @Slot()
    def popOut(self):
        """Out of the hub, or back into it."""
        if self.invoice_manager is not None:
            self._hub.root.after(0, self._move)     # the button that asks for it moves along: let it finish first

    def _move(self):
        self._hub.set_hint("")
        if self._own is not None:
            self._own.close()                   # closed() does the rest
            self._hub.select("BUSINESS", False)
            tkqt.to_front(tkqt.main_window())
        else:
            self._set_apart(True)

    def _set_apart(self, apart):
        self._apart = apart
        self.apartChanged.emit()

    @Slot(QObject)
    def opened(self, window):
        """Its window is made: show it where it was the last time, if there still is a screen there."""
        self._own = window
        saved = self._hub.config_manager.config.get("business_window") or {}
        box = QRect(*saved["box"]) if saved else self._usual_box(tkqt.main_window().screen())
        if QGuiApplication.screenAt(QPoint(box.center().x(), box.y())) is None:
            box = self._usual_box(tkqt.main_window().screen())
        window.setGeometry(box)
        window.showMaximized() if saved.get("maximized") else window.show()
        window.requestActivate()

    @staticmethod
    def _usual_box(screen):
        room = screen.availableGeometry()
        box = QRect(0, 0, min(1280, room.width() - 40), min(820, room.height() - 80))
        box.moveCenter(room.center())
        return box

    @Slot()
    def closed(self):
        """Its window closes: Business is in the hub again."""
        window, self._own = self._own, None
        if window is None:
            return
        maximized = bool(window.windowStates() & Qt.WindowMaximized)
        box = self._usual_box(window.screen()) if maximized else window.geometry()      # the size before that isn't known
        self._hub.config_manager.config["business_window"] = {"box": list(box.getRect()), "maximized": maximized}
        self._hub.config_manager._save_config()
        self.hide()
        self._set_apart(False)

    @Slot(result=bool)
    def front(self):
        """Its own window in front, with the current project. False when it is in the hub."""
        if self._own is None:
            return False
        self._update_business_context()
        tkqt.to_front(self._own)
        return True

    def go(self, section):
        """To one of its sections, wherever Business is."""
        if section == "settings":
            self._hub.openSettings("", "Business")
            return
        self._hub.select("BUSINESS", False)
        if self.invoice_manager is not None:
            self.invoice_manager.navigate(section)

    def _back_to_project(self, pid):
        self._hub.showProject(pid)
        if self._own is not None:
            tkqt.to_front(tkqt.main_window())

    apart = Property(bool, lambda s: s._apart, notify=apartChanged)

    # ----- keyboard

    @property
    def section(self):
        manager = self.invoice_manager
        return manager.sections.get(manager._active) if manager else None

    def _find(self, *kinds):
        """The first visible widget of these classes in the section on screen."""
        def walk(widget):
            for kid in widget.winfo_children():
                if isinstance(kid, kinds) and kid.winfo_ismapped():
                    return kid
                found = walk(kid)
                if found is not None:
                    return found
        return walk(self.section.frame) if self.section and self.section.frame else None

    @Slot(int)
    def step(self, direction):
        """Left / Right: the previous or next section."""
        if self.invoice_manager:
            at = self.LEFT.index(self.invoice_manager._active) + direction
            self.invoice_manager.navigate(self.LEFT[max(0, min(len(self.LEFT) - 1, at))])

    @Slot()
    def focusList(self):
        tree = self._find(tkqt.Treeview)
        target = tree or self._find(tkqt.Entry, tkqt.Button)
        if target is not None:
            target.focus_set()
            if tree is not None and not tree.selection():
                tree._move(1, False)

    @Slot()
    def focusSearch(self):
        entry = self._find(tkqt.Entry)
        if entry is not None:
            entry.focus_set()

    @Slot()
    def reload(self):
        if self.invoice_manager is not None:
            self.invoice_manager._reload_active()
        else:
            self._open()

    @property
    def state(self):
        return self.invoice_manager.state if self.invoice_manager else None

    # ----- what is around the sections

    def _changed(self):
        if self.invoice_manager is not None:        # not while it builds
            self.drawn.emit()
            self._picked()

    def _picked(self):
        self._details = None
        self.selectionChanged.emit()

    @Slot(str)
    def open(self, key):
        """Another section, where Business is now."""
        if self.invoice_manager is not None:
            self.invoice_manager.navigate(key)

    @Slot(str)
    def setYear(self, year):
        self.state.set_year(int(year))

    @Slot(str)
    def setCompany(self, name):
        keys = self.state.company_keys()
        self.state.set_company(next((k for k in keys if self._company_name(k) == name), "All"))

    def _company_name(self, key):
        return self.state.config.get_company(key).display_name

    @Slot()
    def clients(self):
        self.invoice_manager.open_clients()

    @Slot(str)
    @Slot(str, bool)
    def do(self, command, _other=False):
        """A button of the panel, by name (see panel.py)."""
        if command == "green":
            command = (self.details.get("green") or {}).get("command")
        if command:
            invoice_panel.do(self.section, command, self._hub.copy)

    @Property("QVariantMap", notify=selectionChanged)
    def details(self):
        if self._details is None:
            shown = self.invoice_manager is not None and self.invoice_manager._active == "outgoing"
            self._details = invoice_panel.details(self.section) if shown else {}
        return self._details

    @Property("QVariantList", notify=drawn)
    def places(self):
        """Its sections, also before it is opened."""
        badges = self.invoice_manager.badges if self.invoice_manager else {}
        return [{"key": key, "name": SECTIONS[key][0], "icon": SECTIONS[key][1], "count": badges.get(key, 0)} for key in self.LEFT]

    active = Property(str, lambda s: s.invoice_manager._active or "" if s.invoice_manager else "", notify=drawn)
    title = Property(str, lambda s: s.section.title if s.section else "Business", notify=drawn)
    says = Property(str, lambda s: s.section.summary().removeprefix(f"{s.section.title} \u00b7 ") if s.section else "", notify=drawn)
    years = Property("QStringList", lambda s: [str(y) for y in s.state.available_years()] if s.state else [], notify=drawn)
    year = Property(str, lambda s: str(s.state.year) if s.state else "", notify=drawn)
    companies = Property("QStringList", lambda s: ["All", *map(s._company_name, s.state.company_keys())] if s.state else [], notify=drawn)
    company = Property(str, lambda s: ("All" if s.state.company == "All" else s._company_name(s.state.company)) if s.state else "", notify=drawn)
    hasClients = Property(bool, lambda s: bool(s.invoice_manager and s.invoice_manager.has_clients()), notify=drawn)

    def stop(self):
        monitor = self.state.wc_monitor() if self.state else None
        if monitor is not None:
            monitor.stop_monitoring()
