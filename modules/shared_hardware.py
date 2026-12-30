"""
Hardware - the Data Manager's devices: a Wacom tablet, a sound card, a
camera, a printer ... and what each needs to keep working: its driver
installer, a backup of its preferences, licence codes, the manual.

Those files live in one folder per device under the hardware path
(``P:\\Hardware`` by default: the "Hardware" folder next to the mapped
software path). The Hardware page of the Data Manager shows every folder that
is there, with its files by what they are for (``KINDS``: a mapping, a manual,
a driver ...). Unlike the software path, a folder only becomes a dataset (a
"hardware" kind group in shared_data_map) when the user adds it: that is
where its notes, programs and preferences folder are kept.

A folder that holds nothing but folders is a brand (``Denon``) with a device
in each (``Denon/DN-SC2000``). In the data map a device's folder is always
written with ``/``.

A device Fastrack knows (``PRESETS``) gets its driver's install folder, its
preferences folder and the utility that backs them up filled in, but only
the paths that exist on this machine.
"""

import os
import re
import sys
from typing import Any, Dict, Iterable, List, Optional

from shared_pipeline_files import Entry, SoftwareFolder, _norm, list_entries, match_app, resembles, scan

HARDWARE_FOLDER = "Hardware"
DEVICE_ICON = "🔌"


def default_root(software_root: str) -> str:
    """The hardware path when none is set: "Hardware" next to the software
    path (P:\\Software -> P:\\Hardware)."""
    if not software_root:
        return ""
    parent = os.path.dirname(os.path.normpath(software_root))
    return os.path.join(parent, HARDWARE_FOLDER) if parent else ""


# ----------------------------------------------------- the devices' folders

OLD = "_"               # folders such as _OLD: kept, but not what you look for

# What a file in a device's folder is for: key -> (one, several, icon). The order here is the order of the buttons.
KINDS = {
    "mapping": ("Mapping", "Mappings", "\U0001f39b\ufe0f"),
    "manual": ("Manual", "Manuals", "\U0001f4d6"),
    "settings": ("Settings backup", "Settings backups", "\U0001f4be"),
    "licence": ("Licence", "Licences", "\U0001f511"),
    "driver": ("Driver", "Drivers", "\U0001f4e6"),
}
_MAPPING = re.compile(r"midi|mapping|(?<![a-z])map(?![a-z])")
_LICENCE = re.compile(r"licen[cs]e|serial")
_ARCHIVES = (".zip", ".7z", ".rar")
_PROGRAMS = (".exe", ".msi", ".dmg", ".pkg", ".inf", ".iso")

# The icon of a device that has none, by a word in its name.
_ICONS = (("wacom intuos cintiq", "\U0001f58a\ufe0f"), ("nikon canon sony fujifilm camera", "\U0001f4f7"),
          ("epson printer", "\U0001f5a8\ufe0f"), ("monitor display benq eizo spyder", "\U0001f5a5\ufe0f"),
          ("denon pioneer midi controller mixer", "\U0001f39b\ufe0f"), ("zbook laptop notebook", "\U0001f4bb"),
          ("xonar sound audio focusrite", "\U0001f50a"))


def folder_key(folder: str) -> str:
    return (folder or "").replace("\\", "/").strip("/").lower()


def device_name(folder: str) -> str:
    """"Denon/DN-SC2000" as "Denon DN-SC2000"."""
    return " ".join(filter(None, (folder or "").replace("\\", "/").split("/")))


def device_path(root: str, folder: str) -> str:
    return os.path.join(root, *folder.replace("\\", "/").strip("/").split("/")) if root and folder else ""


def device_icon(name: str) -> str:
    key = _norm(name)
    return next((icon for words, icon in _ICONS if any(w in key for w in words.split())), DEVICE_ICON)


def scan_devices(root: str) -> Optional[List[SoftwareFolder]]:
    """Every device folder under the hardware path. None when that can't be read."""
    found = scan(root)
    if found is None:
        return None
    out = []
    for folder in found:
        if folder.name.startswith(OLD):
            continue
        inside = [e for e in folder.entries if not e.name.startswith(OLD)]
        if inside and all(e.is_dir for e in folder.entries):
            for e in inside:
                path = os.path.join(folder.path, e.name)
                out.append(SoftwareFolder(f"{folder.name}/{e.name}", path, list_entries(path)))
        else:
            out.append(folder)
    return out


def kind_of(name: str) -> str:
    """What a file is for, by its name: a key of KINDS, or ""."""
    low = name.lower()
    ext = os.path.splitext(low)[1]
    if ext == ".tsi" or ext in _ARCHIVES and _MAPPING.search(low):
        return "mapping"
    if ext in (".wacomprefs", ".icc", ".icm"):
        return "settings"
    if ext in (".pdf", ".txt", ".md", ".rtf", ".docx", ".jpg", ".png") and _LICENCE.search(low):
        return "licence"
    if ext in (".pdf", ".html", ".htm") or ext in (".txt", ".md") and "read" in low:
        return "manual"
    return "driver" if ext in _PROGRAMS or ext in _ARCHIVES else ""


def files_by_kind(entries: Iterable[Entry]) -> Dict[str, List[Entry]]:
    """{kind: its files, the newest first}, in the order of KINDS."""
    out: Dict[str, List[Entry]] = {k: [] for k in KINDS}
    for e in sorted(entries, key=lambda e: -e.mtime):
        kind = "" if e.is_dir else kind_of(e.name)
        if kind:
            out[kind].append(e)
    return {k: v for k, v in out.items() if v}


def works_with(entries: Iterable[Entry], app_names: Iterable[str]) -> str:
    """The app that a device's mappings are for: Traktor, the only one whose mapping files are known."""
    maps = files_by_kind(entries).get("mapping", [])
    if any(e.name.lower().endswith(".tsi") or "traktor" in e.name.lower() for e in maps):
        return match_app("Traktor", app_names) or ""
    return ""


def relink(datasets: Iterable[Dict[str, Any]], folders: Iterable[str]) -> List[str]:
    """A device whose folder got a longer name ("Wacom", now "Wacom Intuos Pro M") is linked to it again, if there is no
    doubt which one it is. Returns what changed, in words."""
    datasets, folders = list(datasets), list(folders)
    there = {folder_key(f) for f in folders}
    taken = {folder_key(d.get("folder", "")) for d in datasets}
    changes = []
    for ds in datasets:
        old = ds.get("folder", "")
        if not old or folder_key(old) in there:
            continue
        likely = [f for f in folders if folder_key(f) not in taken and resembles(old, f)]
        if len(likely) == 1:
            ds["folder"] = likely[0]
            taken.add(folder_key(likely[0]))
            changes.append(f"{ds['name']} is now in {likely[0]}")
    return changes


# ---------------------------------------------------------------- presets

# Known devices. ``match``: lower-case words that pick the preset when the
# device's name or folder contains one. Paths per platform, env vars and ~
# allowed; the first one that exists wins.
PRESETS: List[Dict[str, Any]] = [
    {
        "key": "wacom",
        "match": ["wacom", "intuos", "cintiq"],
        "icon": "🖊️",
        "configure_label": "Configure tablet",
        "utility_label": "Back up / restore prefs",
        "description": "Pen tablet: driver, tablet preferences backup (.wacomprefs)",
        "notes": ("Back up the tablet's settings with the Wacom Preference File Utility "
                  "(Backup... saves a .wacomprefs file): keep it in this device's folder, "
                  "next to the driver installer. Restore it after a driver update or on a "
                  "new machine."),
        "win32": {
            "program_dir": ["%ProgramFiles%\\Tablet\\Wacom"],
            "settings_dir": ["%APPDATA%\\WTablet"],
            # Wacom Tablet Properties: pen, ExpressKeys, mapping; else
            # Wacom Center
            "configure": ["%ProgramFiles%\\Tablet\\Wacom\\Professional_CPL.exe",
                          "%ProgramFiles%\\Tablet\\Wacom\\WacomCenter\\WacomCenterUI.exe"],
            "utility": ["%ProgramFiles%\\Tablet\\Wacom\\PrefUtil.exe"],
        },
        "darwin": {
            "program_dir": ["/Applications/Wacom Tablet"],
            "settings_dir": ["~/Library/Group Containers/EG27766DY7.com.wacom.WacomTabletDriver",
                             "~/Library/Preferences/Wacom"],
            "configure": ["/Library/PreferencePanes/WacomTablet.prefPane",
                          "/Applications/Wacom Tablet/Wacom Center.app"],
            "utility": ["/Applications/Wacom Tablet/Wacom Tablet Utility.app"],
        },
    },
]

PATH_FIELDS = ("program_dir", "settings_dir", "configure", "utility")


def find_preset(*names: str) -> Optional[Dict[str, Any]]:
    """The preset for a device known by any of ``names`` (its name, its
    folder), or None."""
    keys = [_norm(n) for n in names if n]
    for preset in PRESETS:
        if any(_norm(word) in key for word in preset["match"] for key in keys):
            return preset
    return None


def expand(path: str) -> str:
    return os.path.expanduser(os.path.expandvars(path or ""))


def preset_paths(preset: Dict[str, Any], platform: Optional[str] = None,
                 exists=os.path.exists) -> Dict[str, str]:
    """``{field: path}`` for the preset's paths that exist here, written as
    in the preset (with its env vars) so the map reads the same on every
    machine."""
    out = {}
    for field, candidates in preset.get(platform or sys.platform, {}).items():
        hit = next((c for c in candidates if exists(expand(c))), None)
        if hit:
            out[field] = hit
    return out


def app_label(dataset: Dict[str, Any], field: str = "utility") -> str:
    """What the button that runs ``dataset``'s ``field`` app ("configure"
    or "utility") says: its preset's words when it's one of the preset's
    own apps, else "Configure" / the exe's name."""
    path = dataset.get(field, "")
    base = os.path.basename(path.replace("\\", "/").rstrip("/"))
    preset = find_preset(dataset.get("name", ""), dataset.get("folder", ""))
    if preset and preset.get(f"{field}_label"):
        tools = {os.path.basename(c.replace("\\", "/")).lower()
                 for paths in (preset.get("win32", {}), preset.get("darwin", {}))
                 for c in paths.get(field, [])}
        if base.lower() in tools:
            return preset[f"{field}_label"]
    if field == "configure":
        return "Configure"
    return os.path.splitext(base)[0] or "Utility"


def apply_preset(dataset: Dict[str, Any], platform: Optional[str] = None,
                 exists=os.path.exists) -> List[str]:
    """Fill a hardware dataset's empty fields from its preset (icon,
    description, notes and the paths found on this machine). Never
    overwrites what's there. Returns the fields it filled."""
    preset = find_preset(dataset.get("name", ""), dataset.get("folder", ""))
    if preset is None:
        return []
    filled = []
    values = dict(preset_paths(preset, platform, exists))
    for field in ("icon", "description", "notes"):
        values[field] = preset[field]
    for field, value in values.items():
        current = dataset.get(field, "")
        if not current or (field == "icon" and current == DEVICE_ICON):
            dataset[field] = value
            filled.append(field)
    return filled
