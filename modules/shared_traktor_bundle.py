"""Transfer bundle for moving a DJ setup between machines (PC -> drive -> laptop/Mac).

A bundle is a plain folder on the drive:

    <bundle>/DJ Library/            the music files (flat, as TraktorSync writes them)
    <bundle>/DJ Library.xml         the iTunes XML, with the SOURCE machine's paths
    <bundle>/PlaylistSync/*.nml     optional Traktor playlist export (raw source paths)
    <bundle>/bundle.json            manifest

Nothing is rewritten on export. Path rewriting happens on the destination:
the XML's track locations are pointed at the destination's own DJ Library
folder (`localize_itunes_xml`), and the Traktor playlist file is rewritten by
Traktor Playlist Sync's own import using the destination's machine profile.
"""

import datetime
import json
import os
import posixpath
import shutil
import sys
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Callable, List, Optional

import shared_job
from shared_json_store import write_json

MUSIC_SUBFOLDER = "DJ Library"
XML_NAME = "DJ Library.xml"
PLAYLIST_SUBFOLDER = "PlaylistSync"
MANIFEST_NAME = "bundle.json"

_IGNORED_FILES = {"desktop.ini", "thumbs.db", ".ds_store"}

Log = Callable[[str], None]


@dataclass
class CopyStats:
    copied: int = 0          # files written (new or replacing an older version)
    updated: int = 0         # ...of which replaced a file that was already there
    skipped: int = 0
    pruned: int = 0
    errors: int = 0


@dataclass
class ExportResult:
    music: CopyStats = field(default_factory=CopyStats)
    xml_copied: bool = False
    playlist_file: Optional[str] = None


@dataclass
class ImportResult:
    music: CopyStats = field(default_factory=CopyStats)
    xml_path: Optional[str] = None
    xml_backup: Optional[str] = None
    tracks_localized: int = 0
    tracks_missing: int = 0
    playlist_file: Optional[str] = None


# ----------------------------------------------------------------------
# File copying
# ----------------------------------------------------------------------

def _library_files(folder: str) -> List[str]:
    """Top-level files of a DJ Library folder; subfolders such as _Removed are not part of it."""
    # scandir reports the type straight from the directory listing. Looking each
    # name up again (os.path.isfile) can fail for names with accents when the
    # drive and the OS disagree on Unicode form (macOS vs Windows), which would
    # silently drop the track from the copy.
    try:
        with os.scandir(folder) as entries:
            return sorted(
                e.name for e in entries
                if e.name.lower() not in _IGNORED_FILES and not e.is_dir(follow_symlinks=False)
            )
    except OSError:
        return []


def _nfc(name: str) -> str:
    """Canonical Unicode form for comparing names: 'a'+U+0304 and 'ā' are the same file name."""
    return unicodedata.normalize("NFC", name)


def resolve_existing(folder: str, name: str) -> str:
    """Path of `name` inside `folder`, tolerating Unicode form differences.

    macOS can list a name from an exFAT drive (e.g. 'a' + combining macron, as
    Windows stored it) and then fail to open that exact name. When the listed
    name doesn't open, try its composed (NFC) and decomposed (NFD) forms."""
    exact = os.path.join(folder, name)
    if os.path.exists(exact):
        return exact
    for form in ("NFC", "NFD", "NFKC", "NFKD"):
        candidate = os.path.join(folder, unicodedata.normalize(form, name))
        if candidate != exact and os.path.exists(candidate):
            return candidate
    return exact  # let the caller's error report the original name


def copy_summary(stats: "CopyStats") -> str:
    """'12 copied (3 replaced an older version), 2148 unchanged'"""
    text = f"{stats.copied} copied"
    if stats.updated:
        text += f" ({stats.updated} replaced an older version)"
    return text + f", {stats.skipped} unchanged"


def needs_copy(src: str, dst: str) -> bool:
    """True when dst is missing or differs from src (size, or src is newer)."""
    try:
        dst_stat = os.stat(dst)
    except OSError:
        return True
    src_stat = os.stat(src)
    return src_stat.st_size != dst_stat.st_size or src_stat.st_mtime > dst_stat.st_mtime + 2


def plan_folder(src_dir: str, dst_dir: str, prune: bool = False, overwrite: bool = False):
    """What sync_folder() would do, without doing it: ([(path, size, it replaces an older one)], [paths it removes], how many stay as they are)."""
    copies, there = [], {_nfc(n): n for n in _library_files(dst_dir)}
    names = _library_files(src_dir)
    for name in names:
        src, old = resolve_existing(src_dir, name), there.get(_nfc(name))
        if overwrite or old is None or needs_copy(src, os.path.join(dst_dir, old)):
            copies.append((src, os.path.getsize(src), old is not None))
    keep = {_nfc(n) for n in names}
    gone = [os.path.join(dst_dir, old) for name, old in there.items() if name not in keep] if prune else []
    return copies, gone, len(names) - len(copies)


def sync_folder(src_dir: str, dst_dir: str, log: Log, prune: bool = False,
                overwrite: bool = False, compose_names: bool = False) -> CopyStats:
    """Copy new/changed top-level files from src_dir into dst_dir. With prune,
    files in dst_dir that no longer exist in src_dir are deleted.

    compose_names writes every file under its composed (NFC) Unicode name and
    removes older decomposed copies of the same file. Windows keeps names such
    as 'a' + combining macron exactly as the library has them, and macOS cannot
    open those on an exFAT drive; the composed spelling opens everywhere."""
    stats = CopyStats()
    os.makedirs(dst_dir, exist_ok=True)
    source_names = _library_files(src_dir)
    total = len(source_names)
    for index, name in enumerate(source_names, 1):
        shared_job.progress(index - 1, total)       # and stops here, in the hub's bar
        dst_name = _nfc(name) if compose_names else name
        src, dst = resolve_existing(src_dir, name), os.path.join(dst_dir, dst_name)
        try:
            if overwrite or needs_copy(src, dst):
                existed = os.path.exists(dst)
                shutil.copy2(src, dst)
                stats.copied += 1
                if existed:
                    stats.updated += 1
                log(f"[{index}/{total}] {'Replaced older version of' if existed else 'Copied'} {dst_name}")
            else:
                stats.skipped += 1
        except OSError as e:
            stats.errors += 1
            log(f"ERROR copying {name}: {e}")

    if compose_names:
        composed = {_nfc(n) for n in source_names}
        for name in _library_files(dst_dir):
            if name != _nfc(name) and _nfc(name) in composed:
                older, newer = (os.path.join(dst_dir, n) for n in (name, _nfc(name)))
                try:
                    if not os.path.exists(newer):
                        continue        # it couldn't be copied: better the older copy than none
                    if os.path.samefile(older, newer):
                        os.rename(older, newer)     # a Mac's disks see one file here, and only its name is old
                    else:
                        os.remove(older)
                    log(f"Replaced older decomposed copy of {_nfc(name)}")
                except OSError as e:
                    stats.errors += 1
                    log(f"ERROR removing old copy of {_nfc(name)}: {e}")

    if prune:
        keep = {_nfc(n) for n in source_names}
        for name in _library_files(dst_dir):
            if _nfc(name) in keep:
                continue
            try:
                os.remove(os.path.join(dst_dir, name))
                stats.pruned += 1
                log(f"Removed {name} (no longer in the source library)")
            except OSError as e:
                stats.errors += 1
                log(f"ERROR removing {name}: {e}")
    return stats


# ----------------------------------------------------------------------
# iTunes XML localisation
# ----------------------------------------------------------------------

def path_to_itunes_url(path: str, platform: str = sys.platform) -> str:
    """Local filesystem path -> the file:// URL form iTunes XML uses on `platform`."""
    p = path.replace("\\", "/")
    if platform == "win32":
        if not p.startswith("/"):
            p = "/" + p
        return "file://localhost" + urllib.parse.quote(p, safe="/:")
    if not p.startswith("/"):
        p = "/" + p
    return "file://" + urllib.parse.quote(p, safe="/:")


def _url_basename(url: str) -> str:
    rest = url
    for prefix in ("file://localhost", "file://"):
        if rest.startswith(prefix):
            rest = rest[len(prefix):]
            break
    return posixpath.basename(urllib.parse.unquote(rest).replace("\\", "/"))


def localize_itunes_xml(src_xml: str, dst_xml: str, dest_dj_library: str,
                        platform: str = sys.platform, available: Optional[set] = None):
    """Write a copy of `src_xml` whose track locations (and Music Folder) point
    into `dest_dj_library` on this machine. The DJ Library is flat, so only the
    file name of each location is kept. Returns (localized, missing) counts,
    where `missing` are tracks not in `available` (if given)."""
    with open(src_xml, "r", encoding="utf-8") as f:
        root = ET.fromstring(f.read())

    library_url = path_to_itunes_url(dest_dj_library, platform).rstrip("/") + "/"
    localized = missing = 0
    for parent in root.iter():
        children = list(parent)
        for i, child in enumerate(children[:-1]):
            nxt = children[i + 1]
            if child.tag != "key" or nxt.tag != "string":
                continue
            if child.text == "Music Folder":
                nxt.text = library_url
            elif child.text == "Location" and nxt.text:
                name = _url_basename(nxt.text)
                nxt.text = path_to_itunes_url(os.path.join(dest_dj_library, name), platform)
                localized += 1
                if available is not None and _nfc(name) not in available:
                    missing += 1

    with open(dst_xml, "w", encoding="utf-8") as f:
        f.write(ET.tostring(root, encoding="utf-8").decode())
    return localized, missing


# ----------------------------------------------------------------------
# Export / import
# ----------------------------------------------------------------------

def export_bundle(dj_library_dir: str, itunes_xml: str, bundle_dir: str, log: Log,
                  playlist_file: Optional[str] = None, machine_name: str = "",
                  prune: bool = False) -> ExportResult:
    """Copy everything needed on another machine into `bundle_dir`."""
    if not os.path.isdir(dj_library_dir):
        raise FileNotFoundError(f"DJ Library folder not found: {dj_library_dir}")
    if not os.path.isfile(itunes_xml):
        raise FileNotFoundError(f"XML not found: {itunes_xml}")
    if prune and not _library_files(dj_library_dir):
        raise FileNotFoundError(f"There is no music in {dj_library_dir}, so everything on the drive would be deleted")
    os.makedirs(bundle_dir, exist_ok=True)

    result = ExportResult()
    log(f"Copying music to {os.path.join(bundle_dir, MUSIC_SUBFOLDER)} ...")
    result.music = sync_folder(dj_library_dir, os.path.join(bundle_dir, MUSIC_SUBFOLDER), log, prune=prune,
                               compose_names=True)

    shutil.copy2(itunes_xml, os.path.join(bundle_dir, XML_NAME))
    result.xml_copied = True
    log(f"Copied {XML_NAME}")

    playlist_rel = None
    if playlist_file and os.path.isfile(playlist_file):
        playlist_dir = os.path.join(bundle_dir, PLAYLIST_SUBFOLDER)
        os.makedirs(playlist_dir, exist_ok=True)
        shutil.copy2(playlist_file, playlist_dir)
        playlist_rel = f"{PLAYLIST_SUBFOLDER}/{os.path.basename(playlist_file)}"
        result.playlist_file = os.path.join(playlist_dir, os.path.basename(playlist_file))
        log(f"Copied Traktor playlists: {os.path.basename(playlist_file)}")

    manifest = {
        "version": 1,
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "machine": machine_name,
        "platform": sys.platform,
        "music_files": len(_library_files(os.path.join(bundle_dir, MUSIC_SUBFOLDER))),
        "xml": XML_NAME,
        "playlist_file": playlist_rel,
    }
    write_json(os.path.join(bundle_dir, MANIFEST_NAME), manifest, indent=2)
    return result


def read_manifest(bundle_dir: str) -> Optional[dict]:
    try:
        with open(os.path.join(bundle_dir, MANIFEST_NAME), "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def describe_bundle(bundle_dir: str) -> str:
    """One-line summary for the UI, or why this folder isn't a bundle."""
    if not bundle_dir or not os.path.isdir(bundle_dir):
        return "Folder not found"
    manifest = read_manifest(bundle_dir)
    if manifest is None:
        return "No bundle here (bundle.json missing)"
    playlists = "with Traktor playlists" if manifest.get("playlist_file") else "no Traktor playlists"
    return (f"Bundle from {manifest.get('machine') or '?'} - {manifest.get('created', '?')} - "
            f"{manifest.get('music_files', '?')} track(s), {playlists}")


def import_bundle(bundle_dir: str, dest_dj_library: str, dest_xml: str, log: Log,
                  platform: str = sys.platform, overwrite: bool = False) -> ImportResult:
    """Bring a bundle onto this machine: copy music, then write the XML with
    this machine's paths. Traktor playlists are not merged here - the result
    carries the playlist file for Traktor Playlist Sync's import (which has the
    preview and conflict handling)."""
    manifest = read_manifest(bundle_dir)
    if manifest is None:
        raise FileNotFoundError(f"{bundle_dir} is not a bundle (no {MANIFEST_NAME})")
    src_music = os.path.join(bundle_dir, MUSIC_SUBFOLDER)
    src_xml = os.path.join(bundle_dir, manifest.get("xml", XML_NAME))
    if not os.path.isdir(src_music) or not os.path.isfile(src_xml):
        raise FileNotFoundError(f"Bundle is incomplete: needs '{MUSIC_SUBFOLDER}' and '{XML_NAME}'")

    result = ImportResult()
    log(f"Copying music into {dest_dj_library} ...")
    result.music = sync_folder(src_music, dest_dj_library, log, overwrite=overwrite)

    present = {_nfc(n) for n in _library_files(dest_dj_library)}
    not_arrived = [n for n in _library_files(src_music) if _nfc(n) not in present]
    if not_arrived:
        result.music.errors += len(not_arrived)
        log(f"WARNING: {len(not_arrived)} file(s) are in the bundle but not in {dest_dj_library} after the copy:")
        for n in not_arrived[:50]:
            log(f"  - {n}  (code points: {' '.join(f'{ord(c):04X}' for c in n)})")

    os.makedirs(os.path.dirname(os.path.abspath(dest_xml)), exist_ok=True)
    if os.path.exists(dest_xml):
        stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        result.xml_backup = f"{dest_xml}.bak-{stamp}"
        shutil.copy2(dest_xml, result.xml_backup)
        log(f"Backed up existing XML to {result.xml_backup}")

    available = {_nfc(n) for n in _library_files(dest_dj_library)}
    result.tracks_localized, result.tracks_missing = localize_itunes_xml(
        src_xml, dest_xml, dest_dj_library, platform=platform, available=available
    )
    result.xml_path = dest_xml
    log(f"Wrote {dest_xml} with paths for this machine ({result.tracks_localized} track(s))")
    if result.tracks_missing:
        log(f"WARNING: {result.tracks_missing} track(s) in the XML are not in {dest_dj_library}")

    playlist_rel = manifest.get("playlist_file")
    if playlist_rel:
        candidate = os.path.join(bundle_dir, *playlist_rel.split("/"))
        if os.path.isfile(candidate):
            result.playlist_file = candidate
    return result
