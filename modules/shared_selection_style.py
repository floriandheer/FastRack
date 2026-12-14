"""How a selected item looks, in every browser of the app.

One rule for the project explorer (every creative category) and the Sandbox
browser alike, grid and list view:

    A selected card or row only changes its surface, from ITEM_BG to
    ITEM_BG_SELECTED. No border, no accent outline, no other colour change.

The keyboard cursor (where the arrow keys are, in lists that only the
keyboard walks: the Tools list, its Directory/Notes buttons, the side panel's
buttons and links) is the other look defined here:

    The item shows its own hover look, and a FOCUS_RING_WIDTH accent outline
    is drawn just inside its edges (FocusRing). A bare text item (a link:
    a label without a surface of its own) gets FOCUS_RING_TEXT_GAP of room
    around it instead, so the outline never touches the text.

Accent blue means keyboard focus only (this outline, and the bar beside the
panel that has focus), never selection, so the two never look alike.

Views do not spell this out themselves: they paint through the helpers below
(a canvas-drawn card, a card made of widgets, a ttk.Treeview style, the
FocusRing), so a change here changes every view at once.
"""

ITEM_BG = "#1c2128"            # a card at rest (grid view)
ITEM_BG_SELECTED = "#2d333b"   # a selected card or list row
ITEM_FG_SELECTED = "white"

FOCUS_RING = "#58a6ff"         # the keyboard cursor's outline (the app's accent)
FOCUS_RING_WIDTH = 2
FOCUS_RING_TEXT_GAP = (5, 2)   # (left/right, top/bottom) around a bare text item


def item_bg(selected: bool) -> str:
    """The surface colour of a card or row."""
    return ITEM_BG_SELECTED if selected else ITEM_BG


def paint_canvas_card(canvas, item, selected: bool) -> None:
    """Paint a card drawn on a canvas: `item` is its background rectangle."""
    canvas.itemconfigure(item, fill=item_bg(selected))


def paint_widget_card(widgets, selected: bool) -> None:
    """Paint a card made of widgets: every widget that shows the card's
    surface (the frame and the labels on it, not coloured accents)."""
    bg = item_bg(selected)
    for w in widgets:
        w.configure(bg=bg)


def style_treeview_selection(style, name: str) -> None:
    """Give the ttk.Treeview style `name` the selected-row look."""
    style.map(name, background=[("selected", ITEM_BG_SELECTED)],
              foreground=[("selected", ITEM_FG_SELECTED)])


def _is_bare_text(widget) -> bool:
    """A label drawn straight on its parent's background (a text link)."""
    try:
        return widget.winfo_class() == "Label" and widget.cget("bg") == widget.master.cget("bg")
    except Exception:
        return False


def _ring_host(widget, gx, gy):
    """The widget the outline's strips belong to: the nearest container that
    holds the outline whole (a widget clips its children, so strips sticking
    out of the item's own row would be cut off). Usually the item's parent."""
    host = widget.master
    if not (gx or gy):
        return host
    try:
        widget.update_idletasks()
        x0, y0 = widget.winfo_rootx() - gx, widget.winfo_rooty() - gy
        x1, y1 = x0 + widget.winfo_width() + 2 * gx, y0 + widget.winfo_height() + 2 * gy
        while host.master is not None:
            hx, hy = host.winfo_rootx(), host.winfo_rooty()
            if hx <= x0 and hy <= y0 and hx + host.winfo_width() >= x1 \
                    and hy + host.winfo_height() >= y1:
                break
            host = host.master
    except Exception:
        return widget.master
    return host


class FocusRing:
    """The keyboard cursor's outline: four thin accent strips placed over the
    edges of one widget at a time. They are overlays (place), so showing or
    moving the ring never shifts the layout. One ring per keyboard cursor;
    show() moves it to another widget, hide() takes it away."""

    def __init__(self):
        self._lines = []
        self._target = None

    def show(self, widget) -> None:
        import tkinter as tk

        gx, gy = FOCUS_RING_TEXT_GAP if _is_bare_text(widget) else (0, 0)
        master = _ring_host(widget, gx, gy)
        if not self._lines or not self._lines[0].winfo_exists() \
                or self._lines[0].master is not master:
            self._destroy()
            self._lines = [tk.Frame(master, bg=FOCUS_RING, bd=0, highlightthickness=0)
                           for _ in range(4)]
        w = FOCUS_RING_WIDTH
        top, bottom, left, right = self._lines
        top.place(in_=widget, x=-gx, y=-gy, relwidth=1.0, width=2 * gx, height=w)
        bottom.place(in_=widget, x=-gx, rely=1.0, y=gy - w, relwidth=1.0, width=2 * gx, height=w)
        left.place(in_=widget, x=-gx, y=-gy, width=w, relheight=1.0, height=2 * gy)
        right.place(in_=widget, relx=1.0, x=gx - w, y=-gy, width=w, relheight=1.0, height=2 * gy)
        for line in self._lines:
            line.lift()
        self._target = widget

    def hide(self) -> None:
        for line in self._lines:
            try:
                line.place_forget()
            except Exception:  # destroyed along with a rebuilt list
                pass
        self._target = None

    @property
    def target(self):
        return self._target

    def _destroy(self):
        for line in self._lines:
            try:
                line.destroy()
            except Exception:
                pass
        self._lines = []
