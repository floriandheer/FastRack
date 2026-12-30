"""A small picture per photo project: a lively one from its exports, else from its folder.

Finding one reads the folder and opens large photos, so find() runs on a thread. What it makes is kept in the profile's
"covers" folder, under a name that changes with the pictures it was picked from.
"""
import hashlib
import os
import threading
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QImage, QImageReader, QPainter, QPainterPath
from PySide6.QtQuick import QQuickImageProvider

import project_workflow
from shared_appdata import get_appdata_path

EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
SIZE = QSize(960, 960)
# Opening it would download it: Windows' file attributes, a Mac's file flag
CLOUD_ONLY, CLOUD_ONLY_MAC = 0x1000 | 0x40000 | 0x400000, 0x40000000
KEPT = 60_000_000           # bytes of finished covers in memory: some 100 of the usual size
CANDIDATES = 6              # spread over the project's pictures, to choose from


def folder():
    return get_appdata_path() / "covers"


def _read(path, size):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    full = reader.size()
    if full.isValid() and (full.width() > size.width() or full.height() > size.height()):
        reader.setScaledSize(full.scaled(size, Qt.KeepAspectRatio))      # a JPEG is then decoded small, which is fast
    return reader.read()


def _liveliness(image):
    """Contrast plus some brightness, so a night shot isn't picked when there is a better one."""
    small = image.scaled(32, 32, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_Grayscale8)
    values = bytes(small.constBits())
    mean = sum(values) / len(values)
    return (sum((v - mean) ** 2 for v in values) / len(values)) ** 0.5 + min(mean, 90)


def pictures(project, root):
    """The project's pictures: its exports, else what is in its own folders."""
    probe = project_workflow.ProjectProbe(project, root)
    exports = [probe.child(probe.root, name) for name in project_workflow.EXPORT_FOLDER_NAMES]
    for group in ([f for f in exports if f], project_workflow._photo_folders(probe)):
        found = sorted(f / name for f in group for name in probe.files(f, EXTENSIONS))
        if found:
            return found
    return []


def find(project, root):
    """The file name of the project's cover in folder(), made now if it isn't there. "" when there is no picture."""
    if not root:
        return ""
    found = [(p, s) for p in pictures(project, root) for s in (p.stat(),)
             if not (getattr(s, "st_file_attributes", 0) & CLOUD_ONLY or getattr(s, "st_flags", 0) & CLOUD_ONLY_MAC)]
    options = found[::max(1, -(-len(found) // CANDIDATES))]
    if not options:
        return ""
    stamps = [(str(p), s.st_mtime_ns, s.st_size) for p, s in options]
    owner = hashlib.sha1(project["id"].encode()).hexdigest()[:12]
    target = folder() / f"{owner}-{hashlib.sha1(repr(stamps).encode()).hexdigest()[:12]}.jpg"
    if target.is_file():
        return target.name
    looks = [(_liveliness(image), p) for p, _ in options for image in (_read(p, QSize(160, 160)),) if not image.isNull()]
    image = _read(max(looks)[1], SIZE) if looks else QImage()
    if image.isNull():
        return ""
    folder().mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(f".{os.getpid()}.part")
    if not image.convertToFormat(QImage.Format_RGB32).save(str(partial), "JPG", 88):
        return ""
    os.replace(partial, target)
    for old in folder().glob(f"{owner}-*.jpg"):
        if old != target:
            old.unlink(missing_ok=True)
    return target.name


class Covers(QQuickImageProvider):
    """image://cover/<width>x<height>/<corner radius>/<file name>: cut to that size, with round corners.

    The last ones are kept, so that a card that shows one again (see ready) has it at once, without a frame with nothing in it.
    """
    _made, _lock, _wanted = OrderedDict(), threading.Lock(), 0      # Qt asks for them on a thread

    def __init__(self):
        super().__init__(QQuickImageProvider.Image)

    @classmethod
    def ready(cls, name):
        with cls._lock:
            return name in cls._made

    @classmethod
    def prepare(cls, names):
        """Draw these on a thread, for the cards just out of view. A next call takes over from this one."""
        names = [name for name in names if not cls.ready(name)]
        cls._wanted += 1
        if names:
            threading.Thread(target=cls._prepare, args=(names, cls._wanted), daemon=True).start()

    @classmethod
    def _prepare(cls, names, turn):
        for name in names:
            if turn != cls._wanted:
                return
            cls._keep(name, cls._draw(name))

    @classmethod
    def _keep(cls, name, image):
        if image.isNull():
            return
        with cls._lock:
            cls._made[name] = image
            while len(cls._made) > 1 and sum(i.sizeInBytes() for i in cls._made.values()) > KEPT:
                cls._made.popitem(last=False)

    def requestImage(self, name, _size, _requested):
        with self._lock:
            if name in self._made:
                self._made.move_to_end(name)
                return self._made[name]
        image = self._draw(name)
        self._keep(name, image)
        return image

    @staticmethod
    def _draw(name):
        size, radius, file = name.split("/", 2)
        requested = QSize(*map(int, size.split("x")))
        source = QImage(str(folder() / Path(file).name))
        if source.isNull():
            return source
        image = QImage(requested, QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        cut = requested.scaled(source.size(), Qt.KeepAspectRatio)
        part = QRect((source.width() - cut.width()) // 2, (source.height() - cut.height()) // 2, cut.width(), cut.height())
        path = QPainterPath()
        path.addRoundedRect(QRectF(image.rect()), float(radius), float(radius))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setClipPath(path)
        painter.drawImage(image.rect(), source.copy(part).scaled(requested, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        painter.end()
        return image
