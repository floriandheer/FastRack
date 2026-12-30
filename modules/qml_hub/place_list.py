"""The list of Business and of the Data Manager, beside the strip while you are in one of them (Sidebar.qml).

Both lists are made the same way: the Dashboard first, then the other pages and the tools. A headed group of tools (Channels, Inventory)
is one row that folds open, so the list stays short enough not to scroll. The other places have only tools (Hub.tools).
"""
from PySide6.QtCore import Property, QObject, Signal, Slot

from category_settings import has_settings
from ui_pipeline_categories import PIPELINE_CATEGORIES

from .finder import SECTIONS

LISTED = ("BUSINESS", "DATA")           # the last ones on the strip, wherever Settings > Sidebar has them
MAP = "map"                             # the Data Manager's Dashboard
GROUP = "group-"                        # and its name: the row of a group


class PlaceList(QObject):
    changed = Signal()
    activeChanged = Signal()
    foldedChanged = Signal()

    def __init__(self, hub):
        super().__init__(hub)
        self._hub = hub
        self._tools = {key: hub.tool_rows(key) for key in LISTED}
        config = hub.config_manager.config
        self._open_groups, self._folded = list(config.get("sidebar_groups") or []), bool(config.get("sidebar_folded"))
        self._shown = None
        hub.selectionChanged.connect(self.look)
        hub.frames.changed.connect(self.activeChanged)
        hub.business.drawn.connect(self.look)
        hub.business.apartChanged.connect(self.activeChanged)

    @property
    def place(self):
        return self._hub.primary if self._hub.primary in LISTED else ""

    def look(self):
        """What is shown is only drawn again when it is something else: a row that is made again loses the mouse."""
        now = self.rows_()
        if now != self._shown:
            self._shown = now
            self.changed.emit()
        self.activeChanged.emit()

    @Slot(str)
    def press(self, key):
        """A click on Business or the Data Manager on the strip: its Dashboard. The selected project stays, so Compose starts with it."""
        if key == "DATA":
            self._hub.select(key, False)
        else:
            self._page("dashboard")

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
            pages = self._hub.business.places
        else:
            name, icon, _hint = SECTIONS["dashboard"]
            pages = [{"key": MAP, "name": name, "icon": icon, "count": 0, "hint": "Where everything is kept, and its copies"}]
        rows, group = [{**page, "group": "", "open": False} for page in pages], ""
        for tool in self._tools[self.place]:
            if tool["header"]:
                group = tool["header"]
                sub = PIPELINE_CATEGORIES[self.place]["subcategories"][tool["sub"]]
                rows.append({"key": GROUP + group, "name": group, "icon": sub["icon"], "count": 0, "hint": sub["description"],
                             "group": "", "open": group in self._open_groups})
            if not group or group in self._open_groups:
                rows.append({"key": tool["key"], "name": tool["name"], "icon": tool["icon"], "count": 0, "hint": tool["hint"], "group": group, "open": False})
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
        elif tool:
            self._hub.run_script(self.place, key, tool["sub"] or None, direct_run=tool["direct"] and not window)
        elif self.place == "BUSINESS":
            self._page(key)
        else:
            self._hub.select("DATA", False)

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
        if self.place == "BUSINESS":
            self._hub.business.open(row["key"])         # also in its own window, which stays where it is
        return {}

    @Slot()
    def home(self):
        """From the list back to the strip: the place's own page shows again, of Business and the Data Manager the Dashboard."""
        self._hub.frames.leave()
        if self.place == "BUSINESS" and not self._hub.business.apart:
            self._hub.business.open("dashboard")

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
            return ref[2] if row or not group else GROUP + group            # in a folded group: that
        return MAP if self.place == "DATA" else "" if hub.business.apart else hub.business.active

    rows = Property("QVariantList", rows_, notify=changed)
    folded = Property(bool, lambda s: s._folded, notify=foldedChanged)
