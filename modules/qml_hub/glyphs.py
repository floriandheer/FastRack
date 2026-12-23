"""Emoji as flat shapes in one colour, as Tk draws them: image://glyph/<rrggbb>/<text>. Qt itself only draws them coloured."""
from urllib.parse import unquote

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QRawFont
from PySide6.QtQuick import QQuickImageProvider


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
        font = QFont("Segoe UI Emoji")
        font.setPixelSize(max(1, round(side / 1.3)))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        raw = QRawFont.fromFont(font)
        found = [g for g in raw.glyphIndexesForString(text) if g]
        path = raw.pathForGlyph(found[0]) if found else QPainterPath()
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
