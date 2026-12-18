"""
Pipeline files - the per-software folders under the mapped software path
(``P:\\Software`` by default, Settings > software sync).

Every folder sitting there is one piece of software's pipeline files:
plugins, presets, configs, installers, licences. The Data Manager turns them
into "Software setup" datasets:

  - the folder's name is the software's name;
  - when that name resembles an app in the workstation catalog (a package
    Fastrack can install and launch: "Ableton" ~ "Ableton Live", "Traktor" ~
    "Traktor Pro") the dataset is linked to that app;
  - otherwise it shows up as its own package, with no app linked.

A folder is linked to a dataset by the dataset's ``folder`` field. A software
dataset that already exists (Resolume) gets linked instead of duplicated. A
dataset the user deletes has its folder put on the map's
``ignored_folders`` list, so the next scan doesn't bring it back; the folder
itself is never touched.

Scanning touches a (possibly offline) network drive, so callers run
``scan`` off the UI thread and ``merge`` the result on it.
"""

import difflib
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

import shared_data_map as dm

SYNC_MANIFEST = Path(__file__).resolve().parent / "software_sync_manifest.json"
SOFTWARE_SYNC_TOOL = ["DATA", None, "software_sync"]

LINKED_ICON = "⚙️"
PACKAGE_ICON = "📦"


@dataclass
class Entry:
    name: str
    is_dir: bool
    size: int = 0
    mtime: float = 0.0


@dataclass
class SoftwareFolder:
    name: str
    path: str
    entries: List[Entry] = field(default_factory=list)


# ------------------------------------------------------------------ scan

def scan(root: str) -> Optional[List[SoftwareFolder]]:
    """The software folders directly under ``root``, each with its top-level
    entries (folders first, then by name). None when ``root`` can't be read
    (drive not mapped, NAS offline)."""
    if not root:
        return None
    try:
        with os.scandir(root) as it:
            dirs = sorted((e for e in it if _is_dir(e) and not _hidden(e.name)),
                          key=lambda e: e.name.lower())
    except OSError:
        return None
    return [SoftwareFolder(d.name, d.path, list_entries(d.path)) for d in dirs]


def list_entries(path: str) -> List[Entry]:
    out = []
    try:
        with os.scandir(path) as it:
            for e in it:
                if _hidden(e.name):
                    continue
                is_dir = _is_dir(e)
                try:
                    st = e.stat()
                    size, mtime = (0 if is_dir else st.st_size), st.st_mtime
                except OSError:
                    size, mtime = 0, 0.0
                out.append(Entry(e.name, is_dir, size, mtime))
    except OSError:
        return []
    out.sort(key=lambda x: (not x.is_dir, x.name.lower()))
    return out


def _is_dir(entry) -> bool:
    try:
        return entry.is_dir()
    except OSError:
        return False


def _hidden(name: str) -> bool:
    return name.startswith((".", "$", "~")) or name.lower() in ("desktop.ini", "thumbs.db", "#recycle",
                                                                 "@eadir")


# -------------------------------------------------------------- matching

def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def resembles(a: str, b: str) -> bool:
    """Loose name match: same letters and digits ignoring case, spaces and
    punctuation; one a leading part of the other ("Traktor" / "Traktor
    Pro"); or a near-miss spelling."""
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    short, long_ = sorted((na, nb), key=len)
    if len(short) >= 4 and long_.startswith(short):
        return True
    return difflib.SequenceMatcher(None, na, nb).ratio() >= 0.88


def match_app(name: str, app_names: Iterable[str]) -> Optional[str]:
    """The catalog app ``name`` resembles best, or None. An exact match beats
    a leading-part match, which beats a near-miss; among leading-part
    matches the closest in length wins ("IrfanView" over "IrfanView
    PlugIns")."""
    target = _norm(name)
    best, best_rank = None, None
    for app in app_names:
        if not resembles(name, app):
            continue
        other = _norm(app)
        if other == target:
            rank = (0, 0.0)
        elif other.startswith(target) or target.startswith(other):
            rank = (1, float(abs(len(other) - len(target))))
        else:
            rank = (2, -difflib.SequenceMatcher(None, target, other).ratio())
        if best_rank is None or rank < best_rank:
            best, best_rank = app, rank
    return best


def sync_folders(manifest_path: Path = SYNC_MANIFEST) -> set:
    """Lower-cased top folder names Software Config Sync backs configs up to
    (Blender, Houdini): those datasets get that tool linked."""
    try:
        with open(manifest_path, "r", encoding="utf-8") as fh:
            manifest = json.load(fh)
    except (OSError, ValueError):
        return set()
    out = set()
    for sw in manifest.values() if isinstance(manifest, dict) else []:
        for prof in sw.get("profiles", []) if isinstance(sw, dict) else []:
            mapped = str(prof.get("mapped", "")).replace("\\", "/").strip("/")
            if mapped and not os.path.isabs(mapped):
                out.add(mapped.split("/")[0].lower())
    return out


# ----------------------------------------------------------------- merge

def software_group(data: Dict[str, Any]) -> str:
    """The key of the first "software" kind group, adding one when the map
    has none."""
    for g in data.get("groups", []):
        if g.get("kind") == "software":
            return g["key"]
    key = dm.slugify("software", {g["key"] for g in data.get("groups", [])})
    data.setdefault("groups", []).append({
        "key": key, "name": "Software setups", "icon": LINKED_ICON, "kind": "software",
        "description": "Presets, configs and libraries an app works from", "notes": ""})
    return key


def linked_dataset(data: Dict[str, Any], folder: str) -> Optional[Dict[str, Any]]:
    """The dataset linked to software folder ``folder``. A hardware
    dataset's folder is under the hardware path, not this one: a device
    folder called "Wacom" says nothing about P:\\Software\\Wacom."""
    folder = folder.lower()
    return next((d for d in data.get("datasets", []) if d.get("folder", "").lower() == folder
                 and dm.group_kind(data, d) != "hardware"), None)


def is_ignored(data: Dict[str, Any], folder: str) -> bool:
    return folder.lower() in {f.lower() for f in data.get("ignored_folders", [])}


def ignore_folder(data: Dict[str, Any], folder: str) -> None:
    if folder and not is_ignored(data, folder):
        data.setdefault("ignored_folders", []).append(folder)


def unignore_folder(data: Dict[str, Any], folder: str) -> None:
    data["ignored_folders"] = [f for f in data.get("ignored_folders", [])
                               if f.lower() != (folder or "").lower()]


def merge(data: Dict[str, Any], folder_names: Sequence[str], app_names: Iterable[str],
          root: str = "", synced: Optional[set] = None) -> List[str]:
    """Make sure every folder under the pipeline root has a dataset. Changes
    ``data`` in place; returns what changed in plain words (empty: nothing
    to save). Existing datasets are only ever linked, never rewritten."""
    app_names = list(app_names)
    synced = sync_folders() if synced is None else synced
    changes: List[str] = []
    group = None
    for name in folder_names:
        if is_ignored(data, name) or linked_dataset(data, name):
            continue
        group = group or software_group(data)
        # A software dataset that is already there (Resolume): link it.
        existing = next((d for d in data["datasets"]
                         if d.get("group") == group and not d.get("folder")
                         and (resembles(name, d["name"]) or (d.get("app") and resembles(name, d["app"])))),
                        None)
        if existing:
            existing["folder"] = name
            changes.append(f"linked {name} to {existing['name']}")
            continue
        app = match_app(name, app_names) or ""
        ds = {
            "key": dm.slugify(name, {d["key"] for d in data["datasets"]}),
            "name": name,
            "icon": LINKED_ICON if app else PACKAGE_ICON,
            "app": app,
            "description": "Pipeline files" + (f" for {app}" if app and _norm(app) != _norm(name) else ""),
            "group": group,
            "notes": "",
            "folder": name,
            "tools": [list(SOFTWARE_SYNC_TOOL)] if name.lower() in synced else [],
            "places": [],
        }
        if root and dm.find(data.get("locations", []), "nas"):
            ds["places"].append({"location": "nas", "role": "master", "transport": "",
                                 "path": os.path.join(root, name), "notes": ""})
        data["datasets"].append(ds)
        changes.append(f"added {name}" + (f" ({app})" if app else ""))
    return changes


# ------------------------------------------------------------ file actions

def folder_path(root: str, folder: str) -> str:
    return os.path.join(root, folder) if root and folder else ""


def create_folder(root: str, name: str) -> str:
    """Create ``root/name`` (no error when it is already there)."""
    clean = re.sub(r'[<>:"/\\|?*]', "", name or "").strip().rstrip(".")
    if not clean:
        raise ValueError("A folder needs a name")
    path = os.path.join(root, clean)
    os.makedirs(path, exist_ok=True)
    return path


def copy_into(dest: str, sources: Sequence[str]) -> List[str]:
    """Copy files and folders into ``dest``; an existing name is never
    overwritten: the copy gets " (2)", " (3)" ... Returns the new paths."""
    made = []
    for src in sources:
        src = os.path.normpath(src)
        base = os.path.basename(src)
        target = os.path.join(dest, base)
        stem, ext = (base, "") if os.path.isdir(src) else os.path.splitext(base)
        n = 2
        while os.path.exists(target):
            target = os.path.join(dest, f"{stem} ({n}){ext}")
            n += 1
        if os.path.isdir(src):
            shutil.copytree(src, target)
        else:
            shutil.copy2(src, target)
        made.append(target)
    return made


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
