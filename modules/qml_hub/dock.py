"""Business and the Data Manager, at the bottom of the sidebar on every page (Dock.qml).

Two buttons that work as one switch: one of them opens its first page, the Dashboard or the Data map, and has its list above
them. Pressing it again folds only that list away. The selected project stays, so Compose starts with it. A page of Business or the Data Manager that opens in
another way (Shift+B, Ctrl+K, an invoice) brings its own list along.
"""
from PySide6.QtCore import Property, QObject, Signal, Slot

from category_settings import has_settings

BELOW = ("BUSINESS", "DATA")            # not among the tiles above, wherever Settings > Sidebar has them
TITLES = {"BUSINESS": "BUSINESS", "DATA": "TOOLS"}
MAP = "map"


class Dock(QObject):
    changed = Signal()
    activeChanged = Signal()

    def __init__(self, hub):
        super().__init__(hub)
        self._hub, self.tiles_, self.chosen_ = hub, [], hub.config_manager.config.get("sidebar_list")       # "": folded away
        self._data = hub.tool_rows("DATA")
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
            return [{**place, "hint": ""} for place in self._hub.business.places]
        return [{"key": MAP, "name": "Data map", "icon": "\U0001f5c4", "count": 0, "hint": "Where everything is kept, and its copies (Shift+D)"},
                *[{"key": t["key"], "name": t["name"], "icon": t["icon"], "count": 0, "hint": t["hint"]} for t in self._data]]

    @Slot(int, bool)
    def open(self, index, window):
        rows = self.rows_()
        if not 0 <= index < len(rows):
            return
        key = rows[index]["key"]
        if self.chosen_ == "BUSINESS":
            if self._hub.business.front():              # in its own window: the hub stays where it is
                self._hub.business.open(key)
            else:
                self._hub.business.go(key)
        elif key == MAP:
            self._hub.select("DATA", False)
        else:
            tool = self._data[index - 1]
            self._hub.run_script("DATA", key, tool["sub"] or None, direct_run=tool["direct"] and not window)

    @Property(str, notify=activeChanged)
    def active(self):
        """The row you are in, if it is in the list that shows."""
        hub, frame = self._hub, self._hub.frames.current
        if frame is not None:
            ref = getattr(frame, "ref", None)
            return ref[2] if ref and ref[0] == "DATA" and self.chosen_ == "DATA" else ""
        if not self.chosen_ or hub.view != self.chosen_.lower():
            return ""
        return MAP if self.chosen_ == "DATA" else "" if hub.business.apart else hub.business.active

    tiles = Property("QVariantList", lambda s: s.tiles_, notify=changed)
    chosen = Property(str, lambda s: s.chosen_ or "", notify=changed)
    title = Property(str, lambda s: TITLES.get(s.chosen_, ""), notify=changed)
    rows = Property("QVariantList", rows_, notify=changed)
