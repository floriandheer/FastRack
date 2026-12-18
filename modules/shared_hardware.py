"""
Hardware - the Data Manager's devices: a Wacom tablet, a sound card, a
camera, a printer ... and what each needs to keep working: its driver
installer, a backup of its preferences, licence codes, the manual.

Those files live in one folder per device under the hardware path
(``P:\\Hardware`` by default: the "Hardware" folder next to the mapped
software path). Unlike the software path, it is NOT scanned into datasets:
it holds devices that are barely used, so the user adds the devices they
care about (a "hardware" kind group in shared_data_map) and picks each one's
folder from what's there.

A device Fastrack knows (``PRESETS``) gets its driver's install folder, its
preferences folder and the utility that backs them up filled in, but only
the paths that exist on this machine.
"""

import os
import sys
from typing import Any, Dict, List, Optional

from shared_pipeline_files import _norm

HARDWARE_FOLDER = "Hardware"
DEVICE_ICON = "🔌"


def default_root(software_root: str) -> str:
    """The hardware path when none is set: "Hardware" next to the software
    path (P:\\Software -> P:\\Hardware)."""
    if not software_root:
        return ""
    parent = os.path.dirname(os.path.normpath(software_root))
    return os.path.join(parent, HARDWARE_FOLDER) if parent else ""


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
