"""
Traktor Sync Names - which file in the DJ Library belongs to which track (no Tk).

Exported files are named after the track title. Tracks that share a title get
" -01", " -02"... Traktor keeps cues and beatgrids per file name, so a track has
to keep its file: names are recorded per DJ Library folder in the FastRack
profile. Files without a record (exported before it existed, or brought in by
Import) are recognised by comparing the audio itself.
"""

import os
import re
import subprocess
import sys

from shared_json_store import read_json, write_json
from shared_logging import get_logger
from shared_traktor_keep import norm_name
from traktor_sync_config import APP_DATA_DIR

logger = get_logger("traktor_sync")
NAMES_FILE = os.path.join(APP_DATA_DIR, "traktor_sync_names.json")


def _key(path):
    return os.path.normcase(os.path.abspath(path))


def _read_all():
    return read_json(NAMES_FILE, default={}, valid=lambda d: isinstance(d, dict))


def recorded_names(dj_library):
    """{source key: file name} of the last syncs into this folder."""
    try:
        return dict(_read_all().get(_key(dj_library), {}))
    except OSError as e:
        logger.warning(f"Could not read {NAMES_FILE}: {e}")
        return {}


def record_names(dj_library, file_mapping):
    """Remember the files just synced; records whose file is gone are dropped."""
    try:
        everything = _read_all()
        names = everything.get(_key(dj_library), {})
        names.update({_key(source): os.path.basename(dest) for source, dest in file_mapping.items()})
        everything[_key(dj_library)] = {
            source: name for source, name in names.items() if os.path.isfile(os.path.join(dj_library, name))}
        write_json(NAMES_FILE, everything, indent=2)
    except OSError as e:
        logger.warning(f"Could not save {NAMES_FILE}: {e}")


def forget_names(dj_library):
    """Drop the record of a folder whose files were replaced from outside (Import)."""
    try:
        everything = _read_all()
        if everything.pop(_key(dj_library), None) is not None:
            write_json(NAMES_FILE, everything, indent=2)
    except OSError as e:
        logger.warning(f"Could not update {NAMES_FILE}: {e}")


def audio_md5(path, as_exported=False):
    """Checksum of the decoded audio, or None. `as_exported` applies the export's own conversion
    (44.1 kHz, unless the source is copied or already WAV), so a source matches its exported copy."""
    resample = as_exported and os.path.splitext(path)[1].lower() not in (".flac", ".wav")
    args = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    try:
        result = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-c:a", "pcm_s16le",
             *(["-ar", "44100"] if resample else []), "-f", "md5", "-"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **args)
    except OSError:
        return None
    return result.stdout.decode("ascii", "replace").strip() or None if result.returncode == 0 else None


def plan_destinations(tracks, dj_library, convert_to_flac, get_title, expected=None,
                      cancelled=lambda: False, progress=lambda done, total: None):
    """{source path: file path in dj_library} for all `tracks`, the same on every run.

    A track keeps the file it had. A new one gets "Title", or the next free "Title -NN" when other
    tracks have that title. `expected` ({source: file name}) are names Traktor is waiting for.
    Empty when cancelled."""
    wanted = {}                                     # source -> (base name, extension)
    ordered = sorted(set(tracks))
    for i, source in enumerate(ordered):
        if cancelled():
            return {}
        progress(i + 1, len(ordered))
        name, ext = os.path.splitext(os.path.basename(source))
        wanted[source] = (get_title(source) or name, ".flac" if convert_to_flac else ext.lower())

    on_disk = {}                                    # normalised name -> name as it is on disk
    if os.path.isdir(dj_library):
        on_disk = {norm_name(f): f for f in os.listdir(dj_library) if os.path.isfile(os.path.join(dj_library, f))}
    record = recorded_names(dj_library)
    # Files of tracks outside this sync still belong to them.
    current = {_key(s) for s in ordered}
    foreign = {norm_name(n) for s, n in record.items() if s not in current and norm_name(n) in on_disk}

    plan, taken = {}, set()

    def assign(source, name):
        key = norm_name(name)
        plan[source] = os.path.join(dj_library, on_disk.get(key, name))
        taken.add(key)

    def is_name_of(name, base, ext):
        stem, name_ext = os.path.splitext(norm_name(name))
        return name_ext == ext and re.fullmatch(re.escape(norm_name(base)) + r"( -\d{2,})?", stem) is not None

    # 1. The file it already has, or the missing one Traktor still points at.
    for names in (record, {_key(s): n for s, n in (expected or {}).items()}):
        for source in ordered:
            name = names.get(_key(source))
            if (source not in plan and name and norm_name(name) not in taken | foreign
                    and is_name_of(name, *wanted[source])):
                assign(source, name)

    groups = {}
    for source in ordered:
        base, ext = wanted[source]
        groups.setdefault(norm_name(base + ext), []).append(source)

    for group_key, members in groups.items():
        base, ext = wanted[members[0]]
        open_tracks = [s for s in members if s not in plan]
        if not open_tracks:
            continue
        # Files that could be theirs: right name, nobody's yet, and not simply another track's own title.
        files = [f for k, f in sorted(on_disk.items()) if k not in taken | foreign
                 and is_name_of(f, base, ext) and (k == group_key or k not in groups)]

        # 2. Unrecorded files of a shared title: match by audio.
        alone = len(members) == 1 and files in ([], [on_disk.get(group_key)])
        if files and not alone:
            sums = {}
            for f in files:
                if cancelled():
                    return {}
                sums.setdefault(audio_md5(os.path.join(dj_library, f)), []).append(f)
            for source in open_tracks:
                if cancelled():
                    return {}
                md5 = audio_md5(source, as_exported=convert_to_flac)
                if md5 and sums.get(md5):
                    assign(source, sums[md5].pop(0))

        # 3. The rest get a name of their own; a file nobody recognised is never reused.
        for source in open_tracks:
            if source in plan:
                continue
            if len(members) == 1 and group_key not in taken | foreign and (alone or group_key not in on_disk):
                assign(source, base + ext)
                continue
            number = 2 if group_key in taken | foreign | set(on_disk) else 1
            while True:
                name = f"{base} -{number:02d}{ext}"
                if norm_name(name) not in taken | foreign | set(on_disk) and norm_name(name) not in groups:
                    break
                number += 1
            assign(source, name)
    return plan
