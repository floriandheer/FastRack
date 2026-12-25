"""Business: the Invoice Manager of the Tk hub, drawn by Qt Quick through tkqt.py.

Its sections run as they are (numbering, filing, WooCommerce, debug mode), so there is one set of invoice rules. There is one
Invoice Manager: popOut() moves it to a window of its own (BusinessWindow.qml) and back, with whatever was being typed in it.
"""
from PySide6.QtCore import Property, QObject, QPoint, QRect, Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem
from shiboken6 import isValid

from hub_commands import BusinessContext
from shared_appdata import get_appdata_path
from shared_logging import get_logger

from . import tkqt

logger = get_logger("pipeline")


class Business(BusinessContext, QObject):
    apartChanged = Signal()

    def __init__(self, hub):
        super().__init__()
        self._hub, self.session, self.project_tracker, self.live = hub, hub.session, hub.tracker, hub.live
        self.window = self.root = self.invoice_manager = self._own = None
        self._apart = False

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
                                                              on_detach=self.popOut, start_workers=False)
            except Exception as exc:
                logger.exception("Business could not start")
                self._show_error(exc)
                return
            self._name_button()
        if self.live:
            self.invoice_manager.start_workers()
        self._update_business_context()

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
            self.root.after(0, self._move)      # the button that asks for it moves along: let it finish first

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
        self._name_button()
        self.apartChanged.emit()

    def _name_button(self):
        button = self.invoice_manager.topbar.detach_btn
        button.configure(text="Put back" if self._apart else "Pop out")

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
            keys = list(self.invoice_manager.sidebar._items)
            at = keys.index(self.invoice_manager._active) + direction
            self.invoice_manager.navigate(keys[max(0, min(len(keys) - 1, at))])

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

    def stop(self):
        monitor = self.state.wc_monitor() if self.state else None
        if monitor is not None:
            monitor.stop_monitoring()
