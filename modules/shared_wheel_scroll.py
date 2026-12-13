"""App-wide mouse wheel and trackpad scrolling, defined once for every window.

Call install_wheel_scrolling(root) once per Tk root (apply_category_icon, the
hub, the project explorer, the invoice theme and ScrollableFrame already do;
calling it again is a no-op). From then on every Canvas, Text, Listbox and
Treeview whose content overflows scrolls under a mouse wheel *and* under a
two-finger trackpad swipe, on Windows and macOS, with no per-widget wiring -
including canvases built by hand and content added later.

How it works (the same model browsers use):

* One handler on Tk's "all" bind tag receives every wheel/trackpad event.
* It scrolls the scrollable widget under the pointer: the innermost Canvas,
  Text, Listbox or Treeview, walking up from the widget the pointer is on,
  whose content is larger than its view. A wheel over a scrollbar scrolls
  the widget that scrollbar drives. Nothing outside the window under the
  pointer is touched (a dialog never scrolls the window behind it).
* Deltas are turned into pixels, so a trackpad's stream of small deltas
  scrolls smoothly and in both directions instead of rounding to nothing.

Why it has to be one handler: the input differs by platform and Tk version,
and Tk's own per-class bindings get it wrong for trackpads.

* Windows: a wheel notch is delta 120. A precision touchpad sends many small
  deltas (e.g. 8, 15). Tk 8.6's Treeview, Combobox and Spinbox bindings
  compute delta/120 in integer maths, which is 0 one way and -1 the other,
  so a trackpad scrolls those in one direction only, or not at all.
* macOS, Tk 8.6: <MouseWheel> delta is in lines (about 15px), wheel and
  trackpad alike; a horizontal swipe arrives as <Shift-MouseWheel>.
* Tk 8.7+/9 (TIP 474): <MouseWheel> delta is 120 per notch everywhere.
  TIP 684 moves trackpads to a separate <TouchpadScroll> event, which a
  <MouseWheel>-only binding never sees.
* X11: wheel notches are <Button-4>/<Button-5>.

So this module also takes over the wheel class bindings Tk ships for
Text, Listbox, Treeview, scrollbars, Notebook, Combobox and Spinbox: Tk runs
class bindings before "all", so leaving them in place would scroll twice,
or step a Combobox value or a Notebook tab when the user meant to scroll
the page.

Don't bind <MouseWheel>, <Button-4/5> or <TouchpadScroll> on individual
widgets, or bind_all them, to make something scroll: make it a Canvas, Text,
Listbox or Treeview with a scroll region (or use ScrollableFrame) and it
scrolls.
"""

import tkinter as tk

# Pixels one wheel notch scrolls (Windows' default of 3 lines).
WHEEL_NOTCH_PIXELS = 48
# Tk 8.6 on macOS reports <MouseWheel> delta in lines; Tk's own Text
# binding scrolls 15 pixels per unit there, so match it.
AQUA_TK86_PIXELS_PER_DELTA = 15
# Listbox and Treeview scroll by rows/characters, not pixels.
FALLBACK_ROW_PIXELS = 20
FALLBACK_COLUMN_PIXELS = 8

SCROLLABLE_CLASSES = frozenset({"Canvas", "Text", "Listbox", "Treeview"})
_SCROLLBAR_CLASSES = frozenset({"Scrollbar", "TScrollbar"})

# Classes whose built-in wheel bindings this module replaces (see the module
# docstring). TtkScrollable is the tag Treeview copies its bindings from.
_TAKEN_OVER_CLASSES = (
    "Text", "Listbox", "Canvas", "Treeview", "TtkScrollable",
    "Scrollbar", "TScrollbar", "TNotebook", "TCombobox", "TSpinbox", "Spinbox",
)
_WHEEL_EVENT_MARKERS = ("MouseWheel", "TouchpadScroll", "Button-4", "Button-5")

_INSTALLED_ATTR = "_fastrack_wheel_scrolling"


def install_wheel_scrolling(widget):
    """Turn on app-wide wheel/trackpad scrolling for `widget`'s Tk root.
    Safe to call any number of times."""
    root = widget._root()
    if getattr(root, _INSTALLED_ATTR, None) is not None:
        return
    state = _ScrollState(root)
    setattr(root, _INSTALLED_ATTR, state)

    for cls in _TAKEN_OVER_CLASSES:
        try:
            sequences = root.tk.splitlist(root.tk.call("bind", cls))
        except tk.TclError:
            continue
        for seq in sequences:
            if any(marker in seq for marker in _WHEEL_EVENT_MARKERS):
                root.unbind_class(cls, seq)

    root.bind_all("<MouseWheel>", lambda e: state.on_wheel(e, "y"))
    root.bind_all("<Shift-MouseWheel>", lambda e: state.on_wheel(e, "x"))
    if root.tk.call("tk", "windowingsystem") == "x11":
        root.bind_all("<Button-4>", lambda e: state.on_button(e, "y", -1))
        root.bind_all("<Button-5>", lambda e: state.on_button(e, "y", 1))
        root.bind_all("<Shift-Button-4>", lambda e: state.on_button(e, "x", -1))
        root.bind_all("<Shift-Button-5>", lambda e: state.on_button(e, "x", 1))
    try:
        root.bind_all("<TouchpadScroll>", state.on_touchpad)
    except tk.TclError:
        # Tk older than 9 has no such event; trackpads arrive as
        # <MouseWheel> there, handled above.
        pass


def scroll_target(widget, axis="y"):
    """The Tk path of the widget a wheel over `widget` scrolls, or None."""
    state = getattr(widget._root(), _INSTALLED_ATTR, None) or _ScrollState(widget._root())
    return state.target_for(str(widget), axis)


class _ScrollState:
    def __init__(self, root):
        self.root = root
        self.tk = root.tk
        patch = self.tk.call("info", "patchlevel")
        version = tuple(int(p) for p in str(patch).replace("b", ".").replace("a", ".").split(".")[:2])
        # Before TIP 474 (Tk 8.7), macOS <MouseWheel> delta was in lines.
        self.delta_in_lines = (self.tk.call("tk", "windowingsystem") == "aqua"
                               and version < (8, 7))
        # Sub-unit leftovers per (widget path, axis), so slow trackpad
        # movement still adds up to a scroll instead of being dropped.
        self.remainders = {}

    # ── events ──────────────────────────────────────────────────────────

    def on_wheel(self, event, axis):
        if self.delta_in_lines:
            pixels = -event.delta * AQUA_TK86_PIXELS_PER_DELTA
        else:
            pixels = -event.delta * WHEEL_NOTCH_PIXELS / 120.0
        return self._scroll_under_pointer(event, axis, pixels)

    def on_button(self, event, axis, direction):
        return self._scroll_under_pointer(event, axis, direction * WHEEL_NOTCH_PIXELS)

    def on_touchpad(self, event):
        try:
            dx, dy = (float(v) for v in self.tk.splitlist(
                self.tk.call("tk::PreciseScrollDeltas", event.delta)))
        except (tk.TclError, ValueError):
            return "break"
        # Content follows the fingers: a swipe up (negative dy) moves the view down.
        if dy:
            self._scroll_under_pointer(event, "y", -dy)
        if dx:
            self._scroll_under_pointer(event, "x", -dx)
        return "break"

    # ── finding what to scroll ──────────────────────────────────────────

    def _pointer_path(self, event):
        try:
            x, y = int(event.x_root), int(event.y_root)
            if x >= 0 and y >= 0:
                path = str(self.tk.call("winfo", "containing",
                                        "-displayof", str(self.root), x, y))
                if path:
                    return path
        except (tk.TclError, TypeError, ValueError):
            pass
        return str(event.widget)

    def target_for(self, path, axis):
        """Innermost overflowing scrollable at or above `path`, within its window."""
        while path:
            try:
                cls = self.tk.call("winfo", "class", path)
            except tk.TclError:
                return None
            if cls in _SCROLLBAR_CLASSES:
                driven = self._scrollbar_target(path, axis)
                if driven:
                    return driven
            elif cls in SCROLLABLE_CLASSES and self._overflows(path, axis):
                return path
            if path == "." or str(self.tk.call("winfo", "toplevel", path)) == path:
                return None
            path = str(self.tk.call("winfo", "parent", path))
        return None

    def _view(self, path, axis):
        try:
            first, last = (float(v) for v in self.tk.splitlist(
                self.tk.call(path, axis + "view")))
            return first, last
        except (tk.TclError, ValueError):
            return None

    def _overflows(self, path, axis):
        view = self._view(path, axis)
        return view is not None and (view[0] > 1e-9 or view[1] < 1 - 1e-9)

    def _scrollbar_target(self, bar, axis):
        """The sibling a scrollbar drives: the overflowing scrollable next to
        it whose view matches the bar's position. (Its -command is usually a
        Python callback, so it can't be read back directly.)"""
        try:
            orient = str(self.tk.call(bar, "cget", "-orient"))
            if (orient == "vertical") != (axis == "y"):
                return None
            position = [float(v) for v in self.tk.splitlist(self.tk.call(bar, "get"))][:2]
            siblings = self.tk.splitlist(self.tk.call(
                "winfo", "children", self.tk.call("winfo", "parent", bar)))
        except (tk.TclError, ValueError):
            return None
        for sibling in siblings:
            sibling = str(sibling)
            try:
                if self.tk.call("winfo", "class", sibling) not in SCROLLABLE_CLASSES:
                    continue
            except tk.TclError:
                continue
            view = self._view(sibling, axis)
            if (view and self._overflows(sibling, axis) and len(position) == 2
                    and abs(view[0] - position[0]) < 1e-6 and abs(view[1] - position[1]) < 1e-6):
                return sibling
        return None

    # ── scrolling ───────────────────────────────────────────────────────

    def _scroll_under_pointer(self, event, axis, pixels):
        if pixels:
            target = self.target_for(self._pointer_path(event), axis)
            if target:
                try:
                    self._scroll_pixels(target, axis, pixels)
                except tk.TclError:
                    pass
        return "break"

    def _take(self, path, axis, pixels, unit):
        """Add `pixels` to the widget's leftover and return how many whole
        `unit`s to scroll now (a change of direction drops the leftover)."""
        key = (path, axis)
        total = self.remainders.get(key, 0.0)
        if total and (total > 0) != (pixels > 0):
            total = 0.0
        total += pixels
        # The epsilon keeps float drift (47.9999...) from losing a pixel.
        whole = int(total / unit + (1e-6 if total > 0 else -1e-6))
        self.remainders[key] = total - whole * unit
        return whole

    def _scroll_pixels(self, path, axis, pixels):
        cls = self.tk.call("winfo", "class", path)
        view = axis + "view"
        if cls == "Text":
            steps = self._take(path, axis, pixels, 1)
            if steps:
                self.tk.call(path, view, "scroll", steps, "pixels")
        elif cls == "Canvas":
            self._scroll_canvas(path, axis, pixels)
        else:
            unit = self._unit_pixels(path, cls, axis)
            steps = self._take(path, axis, pixels, unit)
            if steps:
                self.tk.call(path, view, "scroll", steps, "units")

    def _scroll_canvas(self, path, axis, pixels):
        # Canvas has no "scroll N pixels"; with a scroll increment set, its
        # units are that many pixels, otherwise move to an exact offset.
        view = axis + "view"
        increment = self.tk.call(path, "cget", "-" + axis + "scrollincrement")
        increment = float(self.tk.call("winfo", "fpixels", path, increment))
        if increment > 0:
            steps = self._take(path, axis, pixels, increment)
            if steps:
                self.tk.call(path, view, "scroll", steps, "units")
            return
        region = [float(v) for v in self.tk.splitlist(self.tk.call(path, "cget", "-scrollregion"))]
        if len(region) != 4:
            return
        low, high = (region[1], region[3]) if axis == "y" else (region[0], region[2])
        if high <= low:
            return
        steps = self._take(path, axis, pixels, 1)
        if not steps:
            return
        offset = float(self.tk.call(path, "canvas" + axis, 0)) - low
        self.tk.call(path, view, "moveto", (offset + steps) / (high - low))

    def _unit_pixels(self, path, cls, axis):
        try:
            if cls == "Treeview" and axis == "y":
                height = self.tk.call("ttk::style", "lookup",
                                      self.tk.call(path, "cget", "-style") or "Treeview",
                                      "-rowheight")
                return max(1.0, float(height)) if height else FALLBACK_ROW_PIXELS
            if cls == "Listbox":
                font = self.tk.call(path, "cget", "-font")
                if axis == "y":
                    return max(1.0, float(self.tk.call("font", "metrics", font, "-linespace")))
                return max(1.0, float(self.tk.call("font", "measure", font, "0")))
        except (tk.TclError, ValueError):
            pass
        return FALLBACK_ROW_PIXELS if axis == "y" else FALLBACK_COLUMN_PIXELS
