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
SIDE_PANEL_RAIL_WIDTH = 34   # folded: just the expand handle
SIDE_PANEL_PAD = 14          # left/right padding of its content


def side_panel_width(outer_width: int, collapsed: bool = False) -> int:
    """The panel's width for a view `outer_width` pixels wide."""
    if collapsed:
        return SIDE_PANEL_RAIL_WIDTH
    return max(SIDE_PANEL_MIN_WIDTH,
               min(SIDE_PANEL_MAX_WIDTH, int(outer_width * SIDE_PANEL_WIDTH_FRACTION)))
