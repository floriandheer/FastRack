"""Emoji as flat shapes in one colour, as Tk draws them: image://glyph/<rrggbb>/<text>. Qt itself only draws them coloured.

And the logo in one colour: image://logo/<rrggbb>.
"""
from urllib.parse import unquote

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QRawFont
from PySide6.QtQuick import QQuickImageProvider

from ui_pipeline_categories import LOGO_PATH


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
