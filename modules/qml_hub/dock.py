"""Business and the Data Manager, at the bottom of the sidebar on every page (Dock.qml).

Two buttons that work as one switch: one of them opens its Dashboard and has its list above them. Pressing it again folds only that
list away. The selected project stays, so Compose starts with it. A page of Business or the Data Manager that opens in
another way (Shift+B, Ctrl+K, an invoice) brings its own list along.

Both lists are made the same way: the name of the button above it, the Dashboard first, then its other pages and its tools. A headed
group of tools (Channels, Inventory) is one row that folds open, so the list stays short enough not to scroll.
"""
from PySide6.QtCore import Property, QObject, Signal, Slot

from category_settings import has_settings
from ui_pipeline_categories import PIPELINE_CATEGORIES

from .finder import SECTIONS

BELOW = ("BUSINESS", "DATA")            # not among the tiles above, wherever Settings > Sidebar has them
MAP = "map"                             # the Data Manager's Dashboard
GROUP = "group-"                        # and its name: the row of a group


class Dock(QObject):
    changed = Signal()
    activeChanged = Signal()

    def __init__(self, hub):
        super().__init__(hub)
        self._hub, self.tiles_, self.chosen_ = hub, [], hub.config_manager.config.get("sidebar_list")       # "": folded away
        self._tools = {key: hub.tool_rows(key) for key in BELOW}
        self._open_groups = list(hub.config_manager.config.get("sidebar_groups") or [])
        self._shown = None
        hub.selectionChanged.connect(self._look)
        hub.frames.changed.connect(self.activeChanged)
        hub.business.drawn.connect(self._look)
        hub.business.apartChanged.connect(self.activeChanged)

    def put(self, tiles):
        """The buttons, without what Settings took off the sidebar."""
        self.tiles_ = tiles
        if self.chosen_ != "" and self.chosen_ not in [t["key"] for t in tiles]:
            self.chosen_ = tiles[0]["key"] if tiles else None
        self._look()

    def _look(self):
        """What is shown is only drawn again when it is something else: a row that is made again loses the mouse."""
        now = (self.tiles_, self.chosen_, self.rows_())
        if now != self._shown:
            self._shown = now
            self.changed.emit()
        self.activeChanged.emit()

    @Slot(str)
    def choose(self, key):
        if key != self.chosen_ and key in [t["key"] for t in self.tiles_]:
            self._keep(key)

    @Slot(str)
    def press(self, key):
        """A click on its button: its first page with its list, or that list folded away when it shows already."""
        if key == self.chosen_:
            self.fold()
        elif key in [t["key"] for t in self.tiles_]:
            self.choose(key)
            self.open(0, False)

    @Slot()
    def fold(self):
        self._keep("")

    def _keep(self, key):
        self.chosen_ = self._hub.config_manager.config["sidebar_list"] = key
        self._hub.config_manager._save_config()
        self._look()

    @Slot(int)
    def step(self, by):
        """Left / Right in the list: the other one."""
        keys = [t["key"] for t in self.tiles_]
        if self.chosen_ in keys:
            self.choose(keys[max(0, min(len(keys) - 1, keys.index(self.chosen_) + by))])

    @Slot(str)
    def openSettings(self, key):
        """A right-click, as on the tiles."""
        if has_settings(key):
            self._hub.openSettings(key)

    def rows_(self):
        if not self.tiles_ or not self.chosen_:
            return []
        if self.chosen_ == "BUSINESS":
            pages = self._hub.business.places
        else:
            name, icon, _hint = SECTIONS["dashboard"]
            pages = [{"key": MAP, "name": name, "icon": icon, "count": 0, "hint": "Where everything is kept, and its copies"}]
        rows, group = [{**page, "group": "", "open": False} for page in pages], ""
        for tool in self._tools[self.chosen_]:
            if tool["header"]:
                group = tool["header"]
                sub = PIPELINE_CATEGORIES[self.chosen_]["subcategories"][tool["sub"]]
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
        self._look()

    @Slot(int, bool)
    def open(self, index, window):
        rows = self.rows_()
        if not 0 <= index < len(rows):
            return
        key = rows[index]["key"]
        tool = next((t for t in self._tools[self.chosen_] if t["key"] == key), None)
        if key.startswith(GROUP):
            self._turn(key.removeprefix(GROUP))
        elif tool:
            self._hub.run_script(self.chosen_, key, tool["sub"] or None, direct_run=tool["direct"] and not window)
        elif self.chosen_ == "BUSINESS":
            if self._hub.business.front():              # in its own window: the hub stays where it is
                self._hub.business.open(key)
            else:
                self._hub.business.go(key)
        else:
            self._hub.select("DATA", False)

    @Property(str, notify=activeChanged)
    def active(self):
        """The row you are in, if it is in the list that shows."""
        hub, frame = self._hub, self._hub.frames.current
        if frame is not None:
            ref = getattr(frame, "ref", None)
            if not ref or ref[0] != self.chosen_:
                return ""
            row = next((r for r in self.rows_() if r["key"] == ref[2]), None)
            group = next((t["header"] for t in self._tools[self.chosen_] if t["header"] and t["sub"] == (ref[1] or "").upper()), "")
            return ref[2] if row or not group else GROUP + group            # in a folded group: that
        if not self.chosen_ or hub.view != self.chosen_.lower():
            return ""
        return MAP if self.chosen_ == "DATA" else "" if hub.business.apart else hub.business.active

    tiles = Property("QVariantList", lambda s: s.tiles_, notify=changed)
    chosen = Property(str, lambda s: s.chosen_ or "", notify=changed)
    title = Property(str, lambda s: next((t["name"].upper() for t in s.tiles_ if t["key"] == s.chosen_), ""), notify=changed)
    rows = Property("QVariantList", rows_, notify=changed)
