"""The hub's colours for the ones the tools picked themselves (flat blue bars, white fields, black text, a purple theme).

Used by tkqt.py in a tool's own process. These are dark mode's colours; Theme.qml turns them into light mode's.
"""
import functools

from PySide6.QtGui import QColor

from pipeline_categories import CATEGORIES

PAGE, RAISED, CARD, BUTTON, LINE = "#0d1117", "#161b22", "#1c2128", "#262c36", "#30363d"
FG, MUTED = "#f0f6fc", "#8b949e"
HUB = {PAGE, RAISED, CARD, BUTTON, LINE, FG, MUTED, "#ffffff", "#6e7681", "#a5b1c2", "#79c0ff"}
PAPER = "#fbfaf5"                               # a receipt stays white
HEADERS = {"#2c3e50", "#1f6feb"}                # the bar with the tool's name
FILLS = {"green": "#20743b", "blue": "#1f6feb", "red": "#8e2a2a"}
INKS = {"green": "#3fb950", "blue": "#58a6ff", "red": "#f85149", "amber": "#d29922", "violet": "#bc8cff"}


def _own(name):
    """A category's colour stays as it is."""
    return name in {c["color"].lower() for c in CATEGORIES.values()}


def _hue(color):
    """The family of a real colour, "" for a grey or something close to black."""
    h, s, v, _a = color.getHsvF()
    if s < 0.3 or v < 0.42:
        return ""
    h *= 360
    return ("red" if h < 15 or h >= 340 else "amber" if h < 70 else "green" if h < 172 else "blue" if h < 250 else "violet")


def _name(value):
    color = QColor(str(value or ""))
    return (color, color.name()) if color.isValid() and color.alpha() else (None, "")


@functools.lru_cache(None)
def button(value):
    """A button's colour: green, blue and red keep their meaning, the rest are plain buttons."""
    color, name = _name(value)
    return BUTTON if color is None else name if _own(name) else FILLS.get(_hue(color), BUTTON)


def badge(value):
    """The circle with a sign in a message."""
    fill = button(value)
    return "#9e6a03" if fill == BUTTON else fill


@functools.lru_cache(None)
def surface(value):
    """A background. "" (nothing drawn) for what only repeats the page's own colour, so it also fits inside a card."""
    color, name = _name(value)
    if color is None or name == PAGE:
        return ""
    if name in HUB and name != "#ffffff" or name == PAPER:
        return name
    if name in HEADERS:
        return RAISED
    if _hue(color):
        return button(name)
    return "" if color.valueF() < 0.21 or color.valueF() > 0.6 else RAISED


@functools.lru_cache(None)
def ink(value, on=""):
    """Text, on a background that surface() or button() gave."""
    color, name = _name(value)
    if color is None:
        return FG
    if on == PAPER or name in HUB or _own(name):
        return name
    if on in FILLS.values():
        return "#ffffff"
    family = _hue(color)
    return INKS[family] if family else MUTED if 0.28 < color.valueF() < 0.8 else FG


@functools.lru_cache(None)
def ring(value):
    color, name = _name(value)
    return "" if color is None else name if name in HUB else INKS.get(_hue(color), LINE)
