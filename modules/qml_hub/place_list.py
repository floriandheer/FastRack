"""The list of Business and of the Data Manager, beside the strip while you are in one of them (Sidebar.qml).

Both lists are made the same way: the pages, then the tools. Their own first page (the dashboard in
the code; "Business" and "Data" on screen) has no row: it is what Business or the Data Manager on the
strip itself shows, and a click there goes back to it. A headed group of tools (Channels, Inventory)
is one row that folds open, so the list stays short enough not to scroll. Last in the Data Manager come the
two buttons of the NAS, under a heading. The other places have only tools (Hub.tools).
"""
from PySide6.QtCore import Property, QObject, Signal, Slot

from category_settings import has_settings
from pipeline_categories import category_color
from ui_pipeline_categories import PIPELINE_CATEGORIES

from .datamap import COLLECTIONS, HARDWARE, GLANCE, SETUP, SOFTWARE

LISTED = ("BUSINESS", "DATA")           # the last ones on the strip, wherever Settings > Sidebar has them
DASHBOARD = "dashboard"                 # that of Business
ON_PAGE = {"software_sync": SOFTWARE, "software_launcher": SOFTWARE}       # tools that are buttons on a page, not rows
GROUP = "group-"                        # and its name: the row of a group
NAS = "nas-"                            # and what it opens: see DataMap.openNas


class PlaceList(QObject):
    changed = Signal()
    activeChanged = Signal()
    foldedChanged = Signal()
    pageChanged = Signal()

    def __init__(self, hub):
        super().__init__(hub)
        self._hub = hub
        self._tools = {key: hub.tool_rows(key) for key in LISTED}
        config = hub.config_manager.config
        self._open_groups, self._folded = list(config.get("sidebar_groups") or []), bool(config.get("sidebar_folded"))
        self._shown, self._page_of_data, self._before_setup = None, GLANCE, GLANCE
        hub.selectionChanged.connect(self.look)
        hub.frames.changed.connect(self.activeChanged)
        hub.business.drawn.connect(self.look)
        hub.business.apartChanged.connect(self.activeChanged)

    @property
    def place(self):
        return self._hub.primary if self._hub.primary in LISTED else ""

    def look(self):
        """What is shown is only drawn again when it is something else: a row that is made again loses the mouse."""
        if self.place != "DATA" and self._page_of_data != GLANCE:
            self._page_of_data = GLANCE
            self._hub.dataMap.turn_to(GLANCE)
            self.pageChanged.emit()
        now = self.rows_()
        if now != self._shown:
            self._shown = now
            self.changed.emit()
        self.activeChanged.emit()

    @Slot(str)
    def press(self, key):
        """A click on Business or the Data Manager on the strip: its Dashboard. The selected project stays, so Compose starts with it."""
        if key == "DATA":
            self.show_data(GLANCE)
        else:
            self._page(DASHBOARD)

    def show_data(self, page):
        """A page of the Data Manager."""
        if self._hub.view != "data" or self._hub.frames.current is not None:
            self._hub.select("DATA", False)
        self.turn_to(page)

    @Slot(str)
    def showPage(self, page):
        self.show_data(page)

    def turn_to(self, page):
        self._hub.dataMap.turn_to(page)
        if page != self._page_of_data and self.place == "DATA":
            self._page_of_data = page
            self.pageChanged.emit()
            self.activeChanged.emit()
            self._hub.scopesChanged.emit()          # the folder button's text

    @Slot()
    def setUp(self):
        """The map with all places, and back to the page it was opened from."""
        if self._page_of_data == SETUP:
            self.show_data(self._before_setup)
        else:
            self._before_setup = self._page_of_data
            self.show_data(SETUP)

    def go(self, key):
        """A page of Business, by a key."""
        self._page(key)

    def _page(self, key):
        if self._hub.business.front():                  # in its own window: the hub stays where it is
            self._hub.business.open(key)
        else:
            self._hub.business.go(key)

    @Slot(bool)
    def fold(self, folded):
        """The list beside the strip, of every place: folded away it stays so, also the next time."""
        if folded != self._folded:
            self._folded = self._hub.config_manager.config["sidebar_folded"] = folded
            self._hub.config_manager._save_config()
            self.foldedChanged.emit()

    @Slot(str)
    def openSettings(self, key):
        """A right-click on the strip."""
        if has_settings(key):
            self._hub.openSettings(key)

    def rows_(self):
        if not self.place:
            return []
        if self.place == "BUSINESS":
            pages = [page for page in self._hub.business.places if page["key"] != DASHBOARD]
        else:
            pages = [{"key": COLLECTIONS, "name": "Collections", "icon": "\U0001f4da", "count": 0, "hint": "What is yours: your music, notes, books and websites, and when they were last copied"},
                     {"key": SOFTWARE, "name": "Software", "icon": "\u2699\ufe0f", "count": 0, "hint": "What your programs work from: presets, settings, plugins"},
                     {"key": HARDWARE, "name": "Hardware", "icon": "\U0001f50c", "count": 0, "hint": "Your devices: their drivers, manuals and mappings"}]
        rows, group = [{**page, "group": "", "open": False} for page in pages], ""
        for tool in self._tools[self.place]:
            if tool["header"]:
                group = tool["header"]
                sub = PIPELINE_CATEGORIES[self.place]["subcategories"][tool["sub"]]
                rows.append({"key": GROUP + group, "name": group, "icon": sub["icon"], "count": 0, "hint": sub["description"],
                             "group": "", "open": group in self._open_groups})
            if not group or group in self._open_groups:
                rows.append({"key": tool["key"], "name": tool["name"], "icon": tool["icon"], "count": 0, "hint": tool["hint"], "group": group, "open": False})
        if self.place == "DATA":
            for what, name, icon, hint in self._hub.dataMap.nas_rows():
                rows.append({"key": NAS + what, "name": name, "icon": icon, "count": 0, "hint": hint, "group": "", "open": False,
                             "heading": "" if rows[-1]["key"].startswith(NAS) else "NAS"})
        return rows

    def _turn(self, group):
        """A group opens or folds, and stays so."""
        self._open_groups = [g for g in self._open_groups if g != group] if group in self._open_groups else [*self._open_groups, group]
        self._hub.config_manager.config["sidebar_groups"] = self._open_groups
        self._hub.config_manager._save_config()
        self.look()

    @Slot(int, bool)
    def open(self, index, window):
        rows = self.rows_()
        if not 0 <= index < len(rows):
            return
        key = rows[index]["key"]
        tool = next((t for t in self._tools[self.place] if t["key"] == key), None)
        if key.startswith(GROUP):
            self._turn(key.removeprefix(GROUP))
        elif key.startswith(NAS):
            self._hub.dataMap.openNas("settings" if window else key.removeprefix(NAS))
        elif tool:
            self._hub.run_script(self.place, key, tool["sub"] or None, direct_run=tool["direct"] and not window)
        elif self.place == "BUSINESS":
            self._page(key)
        else:
            self.show_data(key)

    def look_at(self, index):
        """See Hub.look."""
        rows = self.rows_()
        if not 0 <= index < len(rows):
            return {}
        row = rows[index]
        tool = next((t for t in self._tools[self.place] if t["key"] == row["key"]), None)
        if tool:
            return self._hub.look_at(tool)
        self._hub.frames.leave()
        if row["key"].startswith(GROUP):
            sub = next(t["sub"] for t in self._tools[self.place] if t["header"] == row["name"])
            names = [t["name"] for t in self._tools[self.place] if t["sub"] == sub]
            return {"name": row["name"], "icon": row["icon"], "color": self._tools[self.place][0]["color"],
                    "says": f"{row['hint']}\n{', '.join(names)}", "button": "Fold" if row["open"] else "Fold open"}
        if row["key"].startswith(NAS):
            return {"name": "NAS", "icon": row["icon"], "color": category_color("Data"), "says": row["hint"], "button": row["name"]}
        if self.place == "BUSINESS":
            self._hub.business.open(row["key"])         # also in its own window, which stays where it is
        else:
            self.turn_to(row["key"])
        return {}

    @Slot()
    def home(self):
        """From the list back to the strip, or to the place by a key: its own page shows, of Business and the Data Manager the Dashboard."""
        self._hub.frames.leave()
        if self.place == "BUSINESS" and not self._hub.business.apart:
            self._hub.business.open(DASHBOARD)
        elif self.place == "DATA":
            self.turn_to(GLANCE)

    def shown_row(self):
        key = self.active or (self._hub.business.active if self.place == "BUSINESS" else "")
        return next((i for i, row in enumerate(self.rows_()) if row["key"] == key), -1)

    @Property(str, notify=activeChanged)
    def active(self):
        """The row you are in, if it is in the list that shows."""
        hub, frame = self._hub, self._hub.frames.current
        if not self.place:
            return ""
        if frame is not None:
            ref = getattr(frame, "ref", None)
            if not ref or ref[0] != self.place:
                return ""
            row = next((r for r in self.rows_() if r["key"] == ref[2]), None)
            group = next((t["header"] for t in self._tools[self.place] if t["header"] and t["sub"] == (ref[1] or "").upper()), "")
            if ref[2] in ON_PAGE:
                return ON_PAGE[ref[2]]
            return ref[2] if row or not group else GROUP + group            # in a folded group: that
        return self._page_of_data if self.place == "DATA" else "" if hub.business.apart else hub.business.active

    @Property(bool, notify=activeChanged)
    def away(self):
        """Another page than the Dashboard shows: a click on the place itself goes back to it."""
        return self.active not in ("", GLANCE, DASHBOARD)

    rows = Property("QVariantList", rows_, notify=changed)
    dataPage = Property(str, lambda s: s._page_of_data, notify=pageChanged)
    folded = Property(bool, lambda s: s._folded, notify=foldedChanged)
