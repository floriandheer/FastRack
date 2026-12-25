"""
Import pictures from a camera card into a photo project.

Layout inside the project:
    <project>/           JPGs (and other pictures / videos)
    <project>/RAW/       RAW files (.NEF etc.)

Camera bookkeeping files (NC_FLLST.DAT, NIKON001.DSC, ...) are skipped.
Files that are already in the project (same name and size) are skipped, so
importing the same card twice into a project only copies the new shots.
If a name is taken by a *different* file (the camera's counter wrapped, or a
second card), the whole shot (JPG + RAW) gets the same _N suffix so the pair
still matches.

With delete_from_card, each card file is deleted once its copy in the project
is confirmed (exists, same size) - including files a previous import already
copied. Files protected in the camera (read-only) and non-picture files are
left on the card. A write-locked card stops the deleting, not the copying.
"""

import ctypes
import errno
import os
import stat
import shutil
import string
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

RAW_FOLDER_NAME = "RAW"
SETTINGS_FILENAME = "photo_import.json"
ERROR_WRITE_PROTECT = 19  # Windows: the media is write protected

RAW_EXTENSIONS = {
    ".nef", ".nrw", ".cr2", ".cr3", ".arw", ".raf", ".orf",
    ".rw2", ".dng", ".pef", ".srw", ".raw", ".3fr",
}
ROOT_EXTENSIONS = {
    ".jpg", ".jpeg", ".heic", ".heif", ".hif", ".tif", ".tiff", ".png",
    ".mov", ".mp4", ".m4v", ".avi",
}

DRIVE_REMOVABLE = 2


@dataclass
class ImportPlan:
    source: str
    project_dir: str
    copies: List[Tuple[str, str]] = field(default_factory=list)  # (src, dest)
    in_project: List[Tuple[str, str]] = field(default_factory=list)  # already copied (src, dest)
    ignored: List[str] = field(default_factory=list)  # non-picture files

    @property
    def already_imported(self) -> int:
        return len(self.in_project)

    @property
    def raw_count(self) -> int:
        return sum(1 for s, _ in self.copies if _ext(s) in RAW_EXTENSIONS)

    @property
    def root_count(self) -> int:
        return len(self.copies) - self.raw_count

    @property
    def total_bytes(self) -> int:
        total = 0
        for src, _ in self.copies:
            try:
                total += os.path.getsize(src)
            except OSError:
                pass
        return total

    def summary(self, delete_from_card: bool = False) -> str:
        if not self.copies and not self.already_imported:
            return f"No pictures found in {self.source}"
        lines = []
        if self.copies:
            mb = self.total_bytes / (1024 * 1024)
            lines.append(f"{len(self.copies)} new file(s), {mb:,.0f} MB:")
            lines.append(f"    {self.root_count} picture/video file(s)  ->  project folder")
            lines.append(f"    {self.raw_count} RAW file(s)  ->  {RAW_FOLDER_NAME}\\")
        else:
            lines.append("Nothing new to import.")
        if self.already_imported:
            lines.append(f"{self.already_imported} file(s) already in the project (skipped)")
        if delete_from_card:
            lines.append("Pictures are deleted from the card once copied.")
        return "\n".join(lines)


@dataclass
class ImportResult:
    copied: int = 0
    deleted: int = 0           # card files removed after a confirmed copy
    protected: int = 0         # read-only (protected in camera), left on card
    write_protected: bool = False  # card is locked: nothing (more) deleted
    errors: List[str] = field(default_factory=list)

    def summary(self) -> str:
        return "\n".join([f"Copied {self.copied} file(s)."] + self.card_lines())

    def card_lines(self) -> List[str]:
        """What happened on the card (empty when nothing was deleted or kept)."""
        lines = []
        if self.deleted:
            lines.append(f"Deleted {self.deleted} file(s) from the card.")
        if self.protected:
            lines.append(f"{self.protected} protected file(s) left on the card.")
        if self.write_protected:
            lines.append("The card is write-protected (lock switch?), "
                         "so pictures were left on it.")
        return lines


def _ext(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def destination_folder(project_dir: str, filename: str) -> Optional[str]:
    """Folder a card file belongs in, or None if it isn't a picture/video."""
    ext = _ext(filename)
    if ext in RAW_EXTENSIONS:
        return os.path.join(project_dir, RAW_FOLDER_NAME)
    if ext in ROOT_EXTENSIONS:
        return project_dir
    return None


def _same_file(src: str, dest: str) -> bool:
    try:
        return os.path.getsize(src) == os.path.getsize(dest)
    except OSError:
        return False


def group_shots(files) -> Dict[Tuple[str, str], List[str]]:
    """Card files by (folder, name without extension): a JPG and its NEF are one shot."""
    shots: Dict[Tuple[str, str], List[str]] = {}
    for path in files:
        folder, name = os.path.split(path)
        shots.setdefault((folder, os.path.splitext(name)[0].lower()), []).append(path)
    return shots


def plan_import(source: str, project_dir: str) -> ImportPlan:
    """Work out what to copy where, without touching anything."""
    source = os.path.normpath(source)
    project_dir = os.path.normpath(project_dir)
    plan = ImportPlan(source=source, project_dir=project_dir)

    # Group card files by (folder, stem) so a JPG and its NEF stay a pair.
    shots: Dict[Tuple[str, str], List[str]] = {}
    for dirpath, dirnames, filenames in os.walk(source):
        dirnames.sort()
        for name in sorted(filenames):
            src = os.path.join(dirpath, name)
            if destination_folder(project_dir, name) is None:
                plan.ignored.append(src)
                continue
            stem = os.path.splitext(name)[0]
            shots.setdefault((dirpath, stem.lower()), []).append(src)

    planned_dests = set()
    for (_, _), files in shots.items():
        new_files = []
        for src in files:
            dest = os.path.join(destination_folder(project_dir, src), os.path.basename(src))
            if os.path.exists(dest) and _same_file(src, dest):
                plan.in_project.append((src, dest))
            else:
                new_files.append(src)
        if not new_files:
            continue

        # Pick one suffix for the whole shot so JPG and RAW keep the same name.
        n = 0
        while True:
            dests = []
            for src in new_files:
                stem, ext = os.path.splitext(os.path.basename(src))
                name = f"{stem}_{n}{ext}" if n else f"{stem}{ext}"
                dests.append(os.path.join(destination_folder(project_dir, src), name))
            if not any(os.path.exists(d) or d.lower() in planned_dests for d in dests):
                break
            n += 1
        for src, dest in zip(new_files, dests):
            planned_dests.add(dest.lower())
            plan.copies.append((src, dest))

    return plan


def load_delete_from_card() -> bool:
    """The remembered 'delete from card after copying' choice (default off)."""
    try:
        from shared_appdata import get_appdata_path
        from shared_json_store import read_json
        stored = read_json(get_appdata_path() / SETTINGS_FILENAME, default=dict,
                           valid=lambda d: isinstance(d, dict))
        return bool(stored.get("delete_from_card", False))
    except (OSError, ImportError):
        return False


def save_delete_from_card(value: bool) -> None:
    try:
        from shared_appdata import get_appdata_path
        from shared_json_store import write_json
        write_json(get_appdata_path() / SETTINGS_FILENAME, {"delete_from_card": bool(value)}, indent=2)
    except (OSError, ImportError):
        pass


def _is_protected(path: str) -> bool:
    """Read-only on the card, which is how cameras mark a protected shot."""
    try:
        return not (os.stat(path).st_mode & stat.S_IWRITE)
    except OSError:
        return False


def _is_write_protect_error(e: OSError) -> bool:
    return getattr(e, "winerror", None) == ERROR_WRITE_PROTECT or e.errno == errno.EROFS


def _delete_from_card(src: str, dest: str, result: ImportResult) -> None:
    """Delete `src` if `dest` holds a confirmed copy of it."""
    if result.write_protected:
        return
    if not (os.path.isfile(dest) and _same_file(src, dest)):
        result.errors.append(f"{os.path.basename(src)}: copy not confirmed, left on card")
        return
    if _is_protected(src):
        result.protected += 1
        return
    try:
        os.remove(src)
        result.deleted += 1
    except OSError as e:
        if _is_write_protect_error(e):
            result.write_protected = True
        else:
            result.errors.append(f"{os.path.basename(src)}: not deleted from card: {e}")


def run_import(plan: ImportPlan,
               progress: Optional[Callable[[int, int, str], None]] = None,
               delete_from_card: bool = False) -> ImportResult:
    """Copy the planned files, optionally deleting each one from the card
    after its copy is confirmed (and the ones already in the project)."""
    result = ImportResult()
    total = len(plan.copies)
    for i, (src, dest) in enumerate(plan.copies, 1):
        if progress:
            progress(i, total, os.path.basename(src))
        try:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            tmp = dest + ".part"
            shutil.copy2(src, tmp)
            os.replace(tmp, dest)
            result.copied += 1
        except OSError as e:
            result.errors.append(f"{os.path.basename(src)}: {e}")
            continue
        if delete_from_card:
            _delete_from_card(src, dest, result)
    if delete_from_card:
        for src, dest in plan.in_project:
            _delete_from_card(src, dest, result)
    return result


def find_card_dcim(preferred: Optional[str] = None) -> Optional[str]:
    """Return the DCIM folder of an inserted camera card, or None.

    Tries `preferred` first, then every removable drive, then any other drive
    except C: that has a DCIM folder. On a Mac: every volume.
    """
    if preferred and os.path.isdir(preferred):
        return preferred
    if os.name != "nt":
        return next((str(p) for p in sorted(Path("/Volumes").glob("*/DCIM")) if p.is_dir()), None)

    drives = [f"{letter}:\\" for letter in string.ascii_uppercase
              if os.path.exists(f"{letter}:\\")]
    try:
        get_type = ctypes.windll.kernel32.GetDriveTypeW
        removable = [d for d in drives if get_type(d) == DRIVE_REMOVABLE]
    except (AttributeError, OSError):
        removable = []
    others = [d for d in drives if d not in removable and not d.upper().startswith("C:")]

    for drive in removable + others:
        dcim = os.path.join(drive, "DCIM")
        if os.path.isdir(dcim):
            return dcim
    return None


def import_with_progress_window(parent, plan: ImportPlan,
                                delete_from_card: bool = False) -> ImportResult:
    """Run `plan` behind a small Tk progress window."""
    import tkinter as tk
    from tkinter import ttk

    if not plan.copies:
        return run_import(plan, delete_from_card=delete_from_card)

    win = tk.Toplevel(parent)
    win.title("Importing from card")
    win.transient(parent)
    label = tk.Label(win, text="", width=50, anchor="w")
    label.pack(padx=15, pady=(15, 5))
    bar = ttk.Progressbar(win, maximum=len(plan.copies), length=380)
    bar.pack(padx=15, pady=(0, 15))
    win.grab_set()

    def on_progress(i, total, name):
        label.config(text=f"{i}/{total}  {name}")
        bar["value"] = i
        win.update()

    try:
        return run_import(plan, on_progress, delete_from_card)
    finally:
        win.grab_release()
        win.destroy()
