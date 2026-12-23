"""Business: the Invoice Manager of the Tk hub, drawn by Qt Quick through tkqt.py.

Its sections run as they are (numbering, filing, WooCommerce, debug mode), so there is one set of invoice rules.
"""
import inspect

from PySide6.QtCore import QObject, Slot
from shiboken6 import isValid
from PySide6.QtQuick import QQuickItem

from shared_logging import get_logger
from ui_hub_right_panel import HubRightPanelMixin as RightPanelMixin

from . import tkqt

logger = get_logger("pipeline")


class Business(QObject):
    _update_business_context = inspect.getattr_static(RightPanelMixin, "_update_business_context")
    _show_invoice_manager_error = inspect.getattr_static(RightPanelMixin, "_show_invoice_manager_error")

    def __init__(self, session, tracker, show_project, status, live):
        super().__init__()
        self.session, self.project_tracker, self.live = session, tracker, live
        self._back_to_project, self._status = show_project, status
        self.window = self.root = self.invoice_manager = self._area = None

    # ----- the page

    @Slot(QQuickItem)
    def show(self, area):
        if self.window is None:
            self.window = self.root = tkqt.Tk(bg="#0d1117")
            self.invoice_manager_panel = tkqt.Frame(self.window, bg="#0d1117")
            self.invoice_manager_panel.pack(fill="both", expand=True)
        self._area = area
        self.window._item.setParentItem(area)
        self._open()

    def _open(self):
        if self.invoice_manager is None:
            for kid in self.invoice_manager_panel.winfo_children():
                kid.destroy()
            try:
                app = tkqt.load("invoice_manager.app")
                with tkqt.standing_in():        # it imports helpers while it builds
                    self.invoice_manager = app.InvoiceManager(self.invoice_manager_panel, embedded=True, start_workers=False)
            except Exception as exc:
                logger.exception("Business could not start")
                self._show_error(exc)
                return
        if self.live:
            self.invoice_manager.start_workers()
        self._update_business_context()

    def _show_error(self, exc):
        real, module = inspect.getmodule(RightPanelMixin).tk, inspect.getmodule(RightPanelMixin)
        module.tk = tkqt.tk
        try:
            self._show_invoice_manager_error(exc)
        finally:
            module.tk = real

    @Slot()
    def hide(self):
        if self.window is not None and self.window._item is not None:
            if isValid(self.window._item):      # not when the whole window is closing
                self.window._item.setParentItem(None)
        self._area = None

    @Slot(float, float)
    def resize(self, width, height):
        if self.window is not None:
            self.window.resize(width, height)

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
