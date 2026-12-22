"""The right-hand side panel (Selected Project / Item / Dataset): one size
and look for every page that has one, so it never changes width when you
switch between categories and operations.

Its width follows the view it sits in (a share of it, clamped), so it stays
readable on a small laptop without eating a wide monitor.
"""

SIDE_PANEL_BG = "#1c2128"
SIDE_PANEL_MIN_WIDTH = 280
SIDE_PANEL_MAX_WIDTH = 400
SIDE_PANEL_WIDTH_FRACTION = 0.26
SIDE_PANEL_RAIL_WIDTH = 34   # folded: just the toggle bar (ToggleBar)
# Left/right padding of its content. The sidebar uses the same inset
# (ui_hub_side_panels LEFT_CONTENT_INSET), so on both sides the keyboard-focus bar
# at the panel's edge sits the same distance from the text.
SIDE_PANEL_PAD = 19


def side_panel_width(outer_width: int, collapsed: bool = False) -> int:
    """The panel's width for a view `outer_width` pixels wide."""
    if collapsed:
        return SIDE_PANEL_RAIL_WIDTH
    # The toggle bar comes on top of the content's width.
    return SIDE_PANEL_RAIL_WIDTH + max(
        SIDE_PANEL_MIN_WIDTH,
        min(SIDE_PANEL_MAX_WIDTH, int(outer_width * SIDE_PANEL_WIDTH_FRACTION)))


# The fold handle: a full-height bar along the panel's outer edge (the side
# it folds toward, so the bar stays put when it folds), as wide as
# the folded panel, so folding leaves exactly this bar. A shade lighter than
# the panel so it reads as one big button.
SIDE_PANEL_BAR_BG = "#262c36"
SIDE_PANEL_BAR_HOVER = "#313844"
_BAR_GLYPH_FG = "#8b949e"
_BAR_GLYPH_HOVER_FG = "#f0f6fc"


class ToggleBar:
    """A full-height bar that folds or unfolds its panel when clicked anywhere.

    `fold_glyph` shows while the panel is open, `unfold_glyph` while it is
    folded. `hint` goes to `hint_callback` on hover (the status bar).
    Pack `.frame` yourself on the panel's outer edge (the left sidebar:
    side=tk.LEFT; the right-hand panels: side=tk.RIGHT), fill=tk.Y.
    """

    def __init__(self, parent, *, on_toggle, fold_glyph, unfold_glyph,
                 hint="", hint_callback=None):
        import tkinter as tk

        self._glyphs = (fold_glyph, unfold_glyph)
        self._hint = hint
        self._hint_callback = hint_callback
        self.frame = tk.Frame(parent, bg=SIDE_PANEL_BAR_BG, width=SIDE_PANEL_RAIL_WIDTH,
                              cursor="hand2", bd=0, highlightthickness=0)
        self.frame.pack_propagate(False)
        self.glyph = tk.Label(self.frame, text=fold_glyph, bg=SIDE_PANEL_BAR_BG,
                              fg=_BAR_GLYPH_FG, font=("Arial", 13), cursor="hand2",
                              bd=0, padx=0)
        self.glyph.pack(fill=tk.X, pady=(6, 0))
        for w in (self.frame, self.glyph):
            w.bind("<Button-1>", lambda _e: on_toggle())
            w.bind("<Enter>", lambda _e: self._paint(True))
            w.bind("<Leave>", self._on_leave)

    def set_collapsed(self, collapsed):
        self.glyph.configure(text=self._glyphs[1] if collapsed else self._glyphs[0])

    def _on_leave(self, event):
        # Moving between the bar and its glyph is not leaving the bar.
        try:
            under = self.frame.winfo_containing(event.x_root, event.y_root)
        except Exception:  # a popup menu or a destroyed widget under the pointer
            under = None
        if under not in (self.frame, self.glyph):
            self._paint(False)

    def _paint(self, hover):
        bg = SIDE_PANEL_BAR_HOVER if hover else SIDE_PANEL_BAR_BG
        self.frame.configure(bg=bg)
        self.glyph.configure(bg=bg, fg=_BAR_GLYPH_HOVER_FG if hover else _BAR_GLYPH_FG)
        if self._hint_callback:
            self._hint_callback(self._hint if hover else "")
