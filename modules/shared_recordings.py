"""
DJ recordings: from the recordings folder (<Audio>/_REC) into a DJ project.

A recording is a loose audio file in _REC (with Ableton's .asd analysis file
beside it, which travels along) or a session folder there (an Ableton
project, a folder of exported tracks). Importing moves it - same drive, so a
rename, never a copy - into a DJ project:

    web-ready audio (mp3, m4a, ogg)  -> <project>/_publish/
        the folder Business > Channels > HYPHEN-V publishes, so the set can
        go on the site as it is, without a second copy
    lossless audio (wav, aiff, flac) -> <project>/02_Recordings/<date>/
        the master; put an mp3 of it in _publish to publish it
    a session folder                 -> <project>/02_Recordings/<date>/<folder>/

A new DJ project is made like the New Project form makes one:
<Audio>/<date>_DJ_<Name> with the DJ folder template. FastRack's project sync
adds it to the project list the next time the hub comes to the front.
"""

import os
import re
import shutil
from dataclasses import dataclass
from datetime import date as _date, datetime
from pathlib import Path
from typing import List, Optional

REC_FOLDER = "_REC"
WEB_AUDIO = {".mp3", ".m4a", ".ogg", ".opus"}
LOSSLESS_AUDIO = {".wav", ".aif", ".aiff", ".flac"}
AUDIO = WEB_AUDIO | LOSSLESS_AUDIO
COMPANION_SUFFIXES = (".asd",)          # Ableton's analysis file: <name>.mp3.asd
PUBLISH_FOLDER = "_publish"
RECORDINGS_FOLDER = "02_Recordings"
TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "audio_dj_structure.txt"

_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


class RecordingImportError(Exception):
    """Why a recording couldn't be imported (shown to the user as is)."""


@dataclass
class Recording:
    path: Path

    @property
    def is_folder(self) -> bool:
        return self.path.is_dir()

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def date(self) -> str:
        """YYYY-MM-DD: from the name (DJSet__2025-12-23_21h59m25s.mp3,
        '2025-05-02 Project'), else the day it was last written."""
        m = _DATE_RE.search(self.path.name)
        if m:
            try:
                return _date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
            except ValueError:
                pass
        return datetime.fromtimestamp(self.path.stat().st_mtime).date().isoformat()

    @property
    def size(self) -> int:
        if not self.is_folder:
            return self.path.stat().st_size
        total = 0
        for dirpath, _dirs, files in os.walk(self.path):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(dirpath, f))
                except OSError:
                    pass
        return total

    @property
    def kind(self) -> str:
        if self.is_folder:
            return "session"
        return "web" if self.path.suffix.lower() in WEB_AUDIO else "master"

    def companions(self) -> List[Path]:
        if self.is_folder:
            return []
        return [self.path.with_name(self.path.name + s) for s in COMPANION_SUFFIXES
                if self.path.with_name(self.path.name + s).exists()]

    def suggested_name(self) -> str:
        """A project name from the file name, dates and times left out:
        'DJSet__2025-12-23_21h59m25s.mp3' -> 'DJSet', 'DJ_Opnames.mp3' ->
        'DJOpnames'."""
        stem = self.path.name if self.is_folder else self.path.stem
        stem = re.sub(r"\d{4}-\d{2}-\d{2}", " ", stem)
        stem = re.sub(r"\d{1,2}h\d{1,2}m\d{1,2}s", " ", stem)
        stem = re.sub(r"(?i)\bproject\b", " ", stem)
        stem = re.sub(r"[_\s]+", " ", stem).strip(" -")
        return clean_name(stem) or "Set"


def is_date(text: str) -> bool:
    """Whether text is a real YYYY-MM-DD date."""
    m = _DATE_RE.fullmatch(text.strip())
    if not m:
        return False
    try:
        _date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return True
    except ValueError:
        return False


def rec_folder(audio_root: Path) -> Path:
    return audio_root / REC_FOLDER


def list_recordings(rec: Path) -> List[Recording]:
    """The recordings waiting in _REC, newest first: audio files and session
    folders (not the .asd files, which go with their audio file)."""
    out = []
    try:
        entries = list(os.scandir(rec))
    except OSError:
        return out
    for e in entries:
        if e.name.startswith(".") or e.name.lower() == "desktop.ini":
            continue
        path = Path(e.path)
        if e.is_dir():
            out.append(Recording(path))
        elif path.suffix.lower() in AUDIO:
            out.append(Recording(path))
    out.sort(key=lambda r: (r.date, r.name), reverse=True)
    return out


def clean_name(name: str) -> str:
    """A name fit for a folder: path-illegal characters dropped, spaces
    turned into nothing between words (the DJ folders are CamelCase)."""
    name = re.sub(r'[<>:"/\\|?*]', "", name)
    words = [w for w in re.split(r"\s+", name.strip()) if w]
    return "".join(w[:1].upper() + w[1:] for w in words)


def project_folder_name(date: str, name: str) -> str:
    return f"{date}_DJ_{clean_name(name)}"


def destination(recording: Recording, project: Path) -> Path:
    """Where the recording goes in the project."""
    if recording.kind == "web":
        return project / PUBLISH_FOLDER / recording.name
    return project / RECORDINGS_FOLDER / recording.date / recording.name


def create_project(audio_root: Path, date: str, name: str) -> Path:
    """Make <Audio>/<date>_DJ_<Name> with the DJ folder template (and a
    _publish folder). Refuses an existing folder."""
    from shared_folder_tree_parser import create_structure, parse_tree_file
    if not clean_name(name):
        raise RecordingImportError("Give the set a name.")
    folder = audio_root / project_folder_name(date, name)
    if folder.exists():
        raise RecordingImportError(f"{folder.name} already exists. Import into it instead, or pick another name.")
    folder.mkdir(parents=True)
    create_structure(str(folder), parse_tree_file(str(TEMPLATE)), {"YYY-MM-DD": date})
    (folder / PUBLISH_FOLDER).mkdir(exist_ok=True)
    return folder


def import_recording(recording: Recording, project: Path) -> Path:
    """Move the recording (and its .asd) into the project. Never
    overwrites: a name that is taken stops the import before anything
    moves. Returns where the recording now is."""
    target = destination(recording, project)
    moves = [(recording.path, target)] + [
        (c, target.with_name(c.name)) for c in recording.companions()]
    for _src, dst in moves:
        if os.path.lexists(dst):
            raise RecordingImportError(f"{dst} is already there; nothing was moved.")
    target.parent.mkdir(parents=True, exist_ok=True)
    for src, dst in moves:
        shutil.move(str(src), str(dst))
    return target


def project_dict(folder: Path) -> dict:
    """The project as the rest of FastRack sees it, for a DJ project folder
    that the project list may not have yet (just made)."""
    m = re.match(r"^(\d{4}-\d{2}-\d{2})_DJ_(.+)$", folder.name)
    return {
        "project_type": "Audio-DJ",
        "path": str(folder),
        "status": "active",
        "client_name": "Personal",
        "project_name": m.group(2) if m else folder.name,
        "date_created": m.group(1) if m else "",
        "metadata": {"is_personal": True},
    }
