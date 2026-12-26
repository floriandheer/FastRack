"""Emoji as flat shapes in one colour, as Tk draws them: image://glyph/<rrggbb>/<text>. Qt itself only draws them coloured.

And the logo in one colour: image://logo/<rrggbb>.
"""
from urllib.parse import unquote

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPainterPathStroker, QPolygonF, QRawFont, QTransform
from PySide6.QtQuick import QQuickImageProvider

from ui_pipeline_categories import LOGO_PATH

from . import system


def _drawn(text, size):
    """Signs that a font may not have: a tool's own window, a backup, and by name "code", "globe", "grid" and "list". None for any other."""
    line = QPainterPath()
    if text == "\U0001f5d7":
        line.addRect(0, 24, 54, 40)
        line.addPolygon(QPolygonF([QPointF(*at) for at in ((20, 24), (20, 0), (74, 0), (74, 40), (54, 40))]))
        line.addRect(0, 31, 54, 1)          # their title bars
        line.addRect(20, 7, 54, 1)
    elif text == "\u26c1":
        line.addEllipse(0, 0, 76, 26)
        for y in (18, 36):
            line.arcMoveTo(0, y, 76, 26, 180)
            line.arcTo(0, y, 76, 26, 180, 180)
        line.addPolygon(QPolygonF([QPointF(0, 13), QPointF(0, 49)]))
        line.addPolygon(QPolygonF([QPointF(76, 13), QPointF(76, 49)]))
    elif text == "code":                    # </>
        for points in (((24, 14), (0, 38), (24, 62)), ((72, 14), (96, 38), (72, 62)), ((58, 2), (38, 74))):
            line.moveTo(*points[0])
            for at in points[1:]:
                line.lineTo(*at)
    elif text == "globe":
        line.addEllipse(0, 0, 84, 84)
        line.addEllipse(23, 0, 38, 84)
        line.moveTo(0, 42)
        line.lineTo(84, 42)
    elif text == "grid":
        for x in (0, 46):
            for y in (0, 46):
                line.addRect(x, y, 30, 30)
    elif text == "list":
        for y in (0, 34, 68):
            for start, end in ((0, 10), (24, 84)):
                line.moveTo(start, y)
                line.lineTo(end, y)
    else:
        return None
    pen = QPainterPathStroker()
    pen.setWidth(7)
    pen.setJoinStyle(Qt.MiterJoin)
    return QTransform.fromScale(size / 100, size / 100).map(pen.createStroke(line))


class Glyphs(QQuickImageProvider):
    """The image is 1.3 times the font size, with the glyph in its middle."""

    def __init__(self):
        super().__init__(QQuickImageProvider.Image)

    def requestImage(self, name, size, requested):
        color, _, text = unquote(name).partition("/")
        text = text.replace("\ufe0f", "")
        side = requested.width() if requested.width() > 0 else 64
        image = QImage(side, side, QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        font = QFont(system.EMOJI)
        font.setPixelSize(max(1, round(side / 1.3)))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        raw = QRawFont.fromFont(font)
        found = [g for g in raw.glyphIndexesForString(text) if g]
        path = _drawn(text, font.pixelSize()) or (raw.pathForGlyph(found[0]) if found else QPainterPath())
        if path.isEmpty():          # not in this font (or no such font here): as Qt draws it
            painter.setFont(font)
            painter.setPen(QColor(f"#{color}"))
            painter.drawText(QRectF(0, 0, side, side), Qt.AlignCenter, text)
        else:
            box = path.boundingRect()
            painter.translate(QPointF(side / 2, side / 2) - box.center())
            painter.fillPath(path, QColor(f"#{color}"))
        painter.end()
        return image


class Logo(QQuickImageProvider):
    """The logo file is white: in light mode it needs another colour."""

    def __init__(self):
        super().__init__(QQuickImageProvider.Image)

    def requestImage(self, color, size, requested):
        image = QImage(LOGO_PATH).convertToFormat(QImage.Format_ARGB32_Premultiplied)
        if requested.height() > 0 and not image.isNull():
            image = image.scaledToHeight(requested.height(), Qt.SmoothTransformation)
        painter = QPainter(image)
        painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
        painter.fillRect(image.rect(), QColor(f"#{color}"))
        painter.end()
        return image
