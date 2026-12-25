"""Which RAW files of a photo project lost their picture: you deleted the JPG while sorting, and the RAW stayed behind."""
import os
from dataclasses import dataclass, field
from typing import Dict, List, Set

RAW_EXTENSIONS = {
    ".cr2", ".cr3", ".nef", ".arw", ".raf", ".orf",
    ".rw2", ".dng", ".pef", ".srw", ".raw", ".3fr",
}
JPG_EXTENSIONS = {".jpg", ".jpeg"}


@dataclass
class Orphans:
    files: List[str] = field(default_factory=list)      # RAW files without a JPG
    raws: int = 0                                       # all RAW files that were looked at


def _jpg_stems(names) -> Set[str]:
    return {os.path.splitext(n)[0].lower() for n in names if os.path.splitext(n)[1].lower() in JPG_EXTENSIONS}


def find_orphans(folder: str, recursive: bool = True) -> Orphans:
    """RAW files with no JPG of the same name beside them or, for a RAW subfolder, in the folder above it."""
    names: Dict[str, List[str]] = {}
    for dirpath, _dirs, files in os.walk(os.path.normpath(folder)):
        names[dirpath] = files
        if not recursive:
            break
    found = Orphans()
    for dirpath, files in names.items():
        raws = [n for n in files if os.path.splitext(n)[1].lower() in RAW_EXTENSIONS]
        if not raws:
            continue
        found.raws += len(raws)
        jpgs = _jpg_stems(files)
        if os.path.basename(dirpath).lower() == "raw":
            parent = os.path.dirname(dirpath)           # it may be outside the folder that is looked at
            if parent not in names:
                try:
                    names_above = os.listdir(parent)
                except OSError:
                    names_above = []
            else:
                names_above = names[parent]
            jpgs |= _jpg_stems(names_above)
        found.files += [os.path.join(dirpath, n) for n in raws if os.path.splitext(n)[0].lower() not in jpgs]
    found.files.sort()
    return found
