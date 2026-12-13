"""
Shared ScrollableFrame widget - a plain-Tkinter scrollable container used by
any tool whose content can grow taller than the window (or the screen).

Mouse wheel and trackpad scrolling come from shared_wheel_scroll, which
scrolls any overflowing Canvas under the pointer - this frame included -
so nothing here binds wheel events itself.
"""

import tkinter as tk
from tkinter import ttk

from shared_scrollbar_style import clean_scrollbar_style
from shared_wheel_scroll import install_wheel_scrolling


class ScrollableFrame(tk.Frame):
    """A scrollable frame; wheel/trackpad scrolling via shared_wheel_scroll."""

    def __init__(self, parent, bg=None, show_scrollbar=True, scrollbar_style=None):
        """`scrollbar_style` names a ttk scrollbar style to use instead of
        the shared clean one (see shared_scrollbar_style)."""
        super().__init__(parent, bg=bg)

        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0)
        self.scrollbar = None
        if show_scrollbar:
            # The shared clean bar (never the native one) - its trough
            # matches this frame's background unless a style is given.
            self.scrollbar = ttk.Scrollbar(
                self, orient="vertical", command=self.canvas.yview,
                style=scrollbar_style or clean_scrollbar_style(self, bg or "#0d1117"),
            )
        self.scrollable_frame = tk.Frame(self.canvas, bg=bg)

        # Never itemconfig the embedded window's height explicitly — leave
        # it at its natural size so it keeps growing/shrinking as content
        # changes later (e.g. tool buttons on a category switch). Pinning
        # it once (even just to fill a short initial view) freezes the
        # scrollregion at that size forever, making anything added
        # afterward unreachable by any scroll method.
        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        self.canvas_window = self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        if self.scrollbar is not None:
            self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.bind(
            '<Configure>',
            lambda e: self.canvas.itemconfig(self.canvas_window, width=e.width)
        )

        # Wheel/trackpad scrolling is app-wide; make sure it's on for this
        # window (a no-op once the root has it).
        install_wheel_scrolling(self)

        # Pack the scrollbar BEFORE the canvas: pack reserves space for
        # widgets in the order they're packed, so an expand=True widget
        # (the canvas) packed first can claim the whole cavity before a
        # fixed-width sibling packed after it gets a turn — measured here
        # as the scrollbar collapsing to 1px wide when the order was
        # reversed.
        if self.scrollbar is not None:
            self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

    def get_frame(self):
        """Get the scrollable frame."""
        return self.scrollable_frame
