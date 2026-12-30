"""The photos you rejected in darktable (the red cross), with everything that belongs to them.

Darktable writes what you gave a picture in a small file beside it: IMG_1.NEF.xmp says xmp:Rating="-1" for a rejected one. A shot is
all the pictures with the same name: the RAW file, the JPG, a TIFF, beside each other or with the RAW files in a RAW folder. A reject
on one of them counts for the shot, because only the RAW files of a project may be in darktable.
"""
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from shared_photo_import import RAW_EXTENSIONS, RAW_FOLDER_NAME

PICTURES = RAW_EXTENSIONS | {".jpg", ".jpeg", ".heic", ".heif", ".hif", ".tif", ".tiff", ".png", ".webp", ".avif", ".jxl"}
REJECTED, LIKED = -1, 2         # every picture starts with one star in darktable, so you gave it two or more yourself
NOT_IN = ("darktable_exported",)
RATING = re.compile(rb"""xmp:Rating(?:\s*=\s*["']|>)\s*(-?\d+)""")


@dataclass
class Shot:
    key: str                                            # its folder and name
    others: List[str] = field(default_factory=list)     # its pictures without a reject of their own
    marked: List[str] = field(default_factory=list)     # the rejected ones
    sidecars: List[str] = field(default_factory=list)
    keep: str = ""                                      # why it is left alone unless you choose it

    @property
    def pictures(self):
        return self.marked + self.others


def rating(entry, _cache: Dict[str, Tuple] = {}) -> Optional[int]:
    """What this sidecar says; None: nothing. Raises OSError. It is only read again when it changed: a trip has hundreds."""
    stat = entry.stat()
    stamp = (stat.st_mtime_ns, stat.st_size)
    if _cache.get(entry.path, (None,))[0] != stamp:
        with open(entry.path, "rb") as file:
            found = RATING.search(file.read())
        _cache[entry.path] = (stamp, int(found.group(1)) if found else None)
    return _cache[entry.path][1]


def _folders(folder):
    """The folder and those inside it, without _export and other folders that aren't the shoot itself."""
    todo = [folder]
    while todo:
        here, files = todo.pop(), {}
        try:
            with os.scandir(here) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        if not entry.name.startswith(("_", ".")) and entry.name.lower() not in NOT_IN:
                            todo.append(entry.path)
                    elif entry.is_file():
                        files[entry.name.lower()] = entry
        except OSError:
            if here == folder:
                raise
            continue
        yield here, files


def _sidecars(name, files):
    """Those of the picture with this name (in small letters): of itself, and of its duplicates in darktable (IMG_1_01.NEF.xmp)."""
    stem, ext = os.path.splitext(name)
    again = re.compile(re.escape(stem) + r"_\d\d+" + re.escape(ext) + r"\.xmp")
    own = [f for f in (name + ".xmp",) if f in files]
    return own + [f for f in files if f.startswith(stem + "_") and again.fullmatch(f) and f[:-4] not in files]


def find_rejected(folder: str) -> List[Shot]:
    """The shots with a rejected picture. Raises OSError when the folder can't be read."""
    shots, stars, unread = {}, {}, set()
    for here, files in _folders(os.path.normpath(folder)):
        home = os.path.dirname(here) if os.path.basename(here).lower() == RAW_FOLDER_NAME.lower() else here
        by_sidecar = any(f.endswith(".xmp") for f in files)
        for name, entry in files.items():
            stem, ext = os.path.splitext(name)
            if ext not in PICTURES:
                continue
            key = os.path.join(home, stem)
            shot = shots.setdefault(key, Shot(key))
            given = []
            for sidecar in _sidecars(name, files) if by_sidecar else ():
                shot.sidecars.append(files[sidecar].path)
                try:
                    given.append(rating(files[sidecar]))
                except OSError:
                    unread.add(key)
            plain = files.get(stem + ".xmp")            # what other programs write, for all pictures with this name
            if plain is not None and plain.path not in shot.sidecars:
                shot.sidecars.append(plain.path)
            given = [g for g in given if g is not None]
            best = max(given, default=None)             # a duplicate you kept keeps the picture
            (shot.marked if best == REJECTED else shot.others).append(entry.path)
            if best is not None:
                stars[key] = max(stars.get(key, REJECTED), best)
            if best is not None and best != REJECTED and REJECTED in given:
                shot.keep = "a duplicate of it in darktable isn't rejected"
    found = []
    for key, shot in shots.items():
        if not shot.marked:
            continue
        if stars[key] >= LIKED:
            shot.keep = f"its other file has {stars[key]} stars"
        elif key in unread:
            shot.keep = "not all it says in darktable can be read"
        found.append(shot)
    return sorted(found, key=lambda s: s.key)
