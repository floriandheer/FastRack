"""
Data Map - the Data Manager's user-editable picture of where personal data
lives and how it moves.

Four lists, all edited from the Data Manager UI and saved to
``<appdata>/data_map.json``:

  groups      how the datasets are split up in the matrix. Each has a kind:
              "data" for collections that are yours (music, notes, books,
              DJ crates), "software" for what an app works from (Resolume's
              Avenue folder, Houdini/Blender prefs, DaVinci presets),
              "hardware" for a device and what it needs (the Wacom tablet's
              driver, preferences backup, licences, manuals). The kind, not
              the name, is what kind-only features hang off: software
              folders come from P:\\Software, device folders from
              P:\\Hardware (see shared_hardware).
  locations   the places data can live: workstation, laptop, NAS, phone,
              cloud, a USB drive ... (the matrix's columns)
  transports  what moves data between them: Syncthing, Synology Drive,
              OneDrive/rclone, robocopy, ADB, a network database ...
  datasets    a piece of data owned by an app (music library, notes vault,
              Kodi database ...) with, per location, the role that copy
              plays, the transport that gets it there, its path and notes.
              These are the matrix's rows. ``folder`` links a dataset to
              its folder of files: under the mapped software path
              (P:\\Software\\<folder>, see shared_pipeline_files) or, for a
              hardware dataset, under the hardware path (P:\\Hardware).
              ``program_dir``, ``settings_dir``, ``configure`` and
              ``utility`` (both an exe) are set by hand for what the app
              catalog doesn't know: a device driver's install folder, where
              it keeps its preferences, the app that configures the device
              and the tool that backs its preferences up.

              ``watch`` says that FastRack reads the date of its last backup
              itself ("profile": FastRack's own data, "websites"), and
              ``due`` after how many days it is late (see data_dates).

Every item has a free ``notes`` field. The point is to write down the facts
that are easy to forget: the NAS address, which database Kodi points at,
why Resolume isn't on continuous sync.

The first load seeds the map from pipeline_categories' Data > "apps" so it
isn't empty. After that, the JSON file is the source of truth.
"""

import json
import os
import re
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from shared_appdata import get_appdata_path

MAP_VERSION = 4

# group kind -> (label, what it means). The order here is the order in pickers.
GROUP_KINDS: Dict[str, Tuple[str, str]] = {
    "data": ("Personal data", "Collections that are yours: libraries, vaults, crates, databases"),
    "software": ("Software setup", "What an app works from: presets, configs, its own library"),
    "hardware": ("Hardware", "A device and what it needs: driver, preferences, licences, manuals"),
}

# role key -> (glyph, label, hint). The order here is the order in pickers.
ROLES: Dict[str, Tuple[str, str, str]] = {
    "master": ("★", "Source of truth", "The copy everything else is made from"),
    "live": ("⇄", "Live sync", "Kept in sync continuously, both ways"),
    "mirror": ("⇅", "Manual push/pull", "Copied on demand; you pick which side wins"),
    "backup": ("⛁", "Backup", "One-way safety copy"),
    "export": ("→", "Export", "Converted or derived copy (other format/paths)"),
    "server": ("●", "Central server", "Hosts the shared database/library"),
    "client": ("○", "Client", "Reads and writes the central server"),
}


# A dataset's text fields (tools and places are lists, handled apart)
DATASET_FIELDS = ("key", "name", "icon", "app", "description", "group", "notes", "folder",
                  "program_dir", "settings_dir", "configure", "utility", "watch", "due")


def map_path() -> Path:
    return get_appdata_path() / "data_map.json"


# ---------------------------------------------------------------- seeding

_SEED_GROUPS = [
    {"key": "collections", "name": "Collections", "icon": "📚", "kind": "data",
     "description": "Your libraries, notes and media: the data that is yours"},
    {"key": "software", "name": "Software setups", "icon": "⚙️", "kind": "software",
     "description": "Presets, configs and libraries an app works from"},
    {"key": "hardware", "name": "Hardware", "icon": "🔌", "kind": "hardware",
     "description": "Devices: drivers, preferences, licences and manuals"},
]

# Maps saved before groups existed: these datasets go to the software group,
# everything else to the first group.
_SOFTWARE_DATASET_KEYS = {"resolume", "houdini", "blender", "davinci", "davinci_resolve"}

_SEED_LOCATIONS = [
    {"key": "workstation", "name": "Workstation", "icon": "🖥️"},
    {"key": "laptop", "name": "Laptop", "icon": "💻"},
    {"key": "nas", "name": "NAS", "icon": "🗄️"},
    {"key": "phone", "name": "Phone", "icon": "📱"},
    {"key": "cloud", "name": "Cloud", "icon": "☁️"},
]

_SEED_TRANSPORTS = [
    {"key": "syncthing", "name": "Syncthing", "icon": "🔁",
     "tool": ["DATA", None, "open_syncthing"]},
    {"key": "synology_drive", "name": "Synology Drive", "icon": "🗄️"},
    {"key": "onedrive", "name": "OneDrive (rclone)", "icon": "☁️"},
    {"key": "robocopy", "name": "Robocopy push/pull", "icon": "⇅"},
    {"key": "adb", "name": "ADB / USB", "icon": "🔌"},
    {"key": "drive_bundle", "name": "USB drive bundle", "icon": "💾"},
]

# What the existing sync scripts already tell us, so the first matrix isn't
# blank. Keyed by the Data > "apps" key.
_SEED_PLACES = {
    "musicbee": [
        {"location": "workstation", "role": "master", "path": "M:\\"},
        {"location": "cloud", "role": "backup", "transport": "onedrive", "path": "onedrive:_Music"},
        {"location": "phone", "role": "export", "transport": "adb",
         "notes": "Opus files + M3U8 playlists for PowerAmp"},
    ],
    "obsidian": [
        {"location": "workstation", "role": "live", "transport": "syncthing"},
    ],
    "traktor": [
        {"location": "workstation", "role": "master"},
        {"location": "laptop", "role": "export", "transport": "drive_bundle",
         "notes": "Paths are rewritten for the other machine on import"},
    ],
    "resolume": [
        {"location": "workstation", "role": "master",
         "path": "%USERPROFILE%\\Documents\\Resolume Avenue"},
        {"location": "nas", "role": "mirror", "transport": "robocopy",
         "path": "I:\\Realtime\\_LIBRARY\\Resolume Avenue",
         "notes": "Not on continuous sync: Resolume rewrites its files often and two-way sync conflicts"},
    ],
    "calibre": [
        {"location": "workstation", "role": "master", "path": "E:\\_personal\\Kennis\\Boeken",
         "notes": "Calibre library (metadata.db) inside E:\\_personal\\Kennis"},
    ],
}

_SEED_EXTRA_DATASETS = [
    {"key": "kodi", "name": "Kodi library", "icon": "📺", "app": "Kodi",
     "description": "Media library database", "group": "collections"},
]

# What FastRack backs up itself. A map from before version 4 gets them, once: deleted after that, they stay deleted.
_WATCHED = [
    {"key": "fastrack", "name": "FastRack itself", "icon": "\U0001f9f0", "description": "Settings, projects and invoices",
     "group": "collections", "watch": "profile", "due": "3"},
    {"key": "websites", "name": "Websites", "icon": "\U0001f310", "description": "The sites you keep working on",
     "group": "collections", "watch": "websites", "due": "30"},
]


def _seed_datasets() -> List[Dict[str, Any]]:
    from pipeline_categories import CATEGORIES

    datasets = []
    for app in CATEGORIES.get("Data", {}).get("apps", []):
        datasets.append({
            "key": app["key"],
            "name": app.get("name", app["key"]),
            "icon": app.get("icon", ""),
            "app": app.get("launch") or "",
            "description": app.get("description", ""),
            "group": app.get("group", "collections"),
            "tools": [[c.upper(), s.upper() if s else None, k] for c, s, k in app.get("tools", [])],
            "places": deepcopy(_SEED_PLACES.get(app["key"], [])),
        })
    datasets.extend(deepcopy(_SEED_EXTRA_DATASETS + _WATCHED))
    return datasets


def default_map() -> Dict[str, Any]:
    return normalize({
        "version": MAP_VERSION,
        "groups": deepcopy(_SEED_GROUPS),
        "locations": deepcopy(_SEED_LOCATIONS),
        "transports": deepcopy(_SEED_TRANSPORTS),
        "datasets": _seed_datasets(),
    })


# ---------------------------------------------------------- normalization

def slugify(text: str, taken=()) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_") or "item"
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    return key


def _tool_ref(raw) -> Optional[List]:
    if not isinstance(raw, (list, tuple)) or len(raw) != 3 or not raw[0] or not raw[2]:
        return None
    cat, sub, key = raw
    from pipeline_categories import current_tool_ref
    return current_tool_ref([str(cat).upper(), str(sub).upper() if sub else None, str(key)])


def _str(item, field) -> str:
    value = item.get(field, "")
    return value if isinstance(value, str) else ""


def normalize(data: Any) -> Dict[str, Any]:
    """Coerce whatever is on disk into the shape the UI relies on: every
    field present, keys unique, and places only pointing at locations and
    transports that exist."""
    data = data if isinstance(data, dict) else {}
    out: Dict[str, Any] = {"version": MAP_VERSION, "groups": [], "locations": [], "transports": [],
                           "datasets": [], "ignored_folders": []}
    # Pipeline-file folders (shared_pipeline_files) whose dataset was
    # deleted: the next scan must not add them back
    seen_ignored = set()
    for name in data.get("ignored_folders", []) if isinstance(data.get("ignored_folders"), list) else []:
        if isinstance(name, str) and name.strip() and name.lower() not in seen_ignored:
            seen_ignored.add(name.lower())
            out["ignored_folders"].append(name.strip())
    # A map saved before groups existed gets the default ones (an empty
    # list saved on purpose stays empty: no group headers then).
    migrating = "groups" not in data
    # A map the app saved before hardware groups existed (version 2) gets
    # one, once: deleted after that, it stays deleted
    add_hardware = (not migrating and data.get("version") == 2
                    and isinstance(data.get("groups"), list) and bool(data["groups"]))

    def unique_items(raw_list, fields):
        items, taken = [], set()
        for raw in raw_list if isinstance(raw_list, list) else []:
            if not isinstance(raw, dict):
                continue
            item = {f: _str(raw, f) for f in fields}
            item["name"] = item["name"] or item["key"] or "Unnamed"
            item["key"] = slugify(item["key"] or item["name"], taken)
            taken.add(item["key"])
            items.append((item, raw))
        return items

    raw_groups = deepcopy(_SEED_GROUPS) if migrating else data.get("groups")
    for item, _raw in unique_items(raw_groups, ("key", "name", "icon", "kind", "description", "notes")):
        item["kind"] = item["kind"] if item["kind"] in GROUP_KINDS else "data"
        out["groups"].append(item)
    if add_hardware and not any(g["kind"] == "hardware" for g in out["groups"]):
        seed = dict(next(g for g in _SEED_GROUPS if g["kind"] == "hardware"), notes="")
        seed["key"] = slugify(seed["key"], {g["key"] for g in out["groups"]})
        out["groups"].append(seed)
    for item, _raw in unique_items(data.get("locations"), ("key", "name", "icon", "address", "notes")):
        out["locations"].append(item)
    for item, raw in unique_items(data.get("transports"), ("key", "name", "icon", "app", "notes")):
        item["tool"] = _tool_ref(raw.get("tool"))
        out["transports"].append(item)

    location_keys = {l["key"] for l in out["locations"]}
    transport_keys = {t["key"] for t in out["transports"]}
    group_keys = [g["key"] for g in out["groups"]]
    software_group = next((g["key"] for g in out["groups"] if g["kind"] == "software"), None)
    raw_datasets = data.get("datasets")
    if isinstance(data.get("version"), int) and data["version"] < 4 and isinstance(raw_datasets, list):
        own = next((g["key"] for g in out["groups"] if g["kind"] == "data"), "")
        there = {d.get("watch") for d in raw_datasets if isinstance(d, dict)}
        raw_datasets = raw_datasets + [dict(d, group=own) for d in _WATCHED if own and d["watch"] not in there]
    for item, raw in unique_items(raw_datasets, DATASET_FIELDS):
        if migrating and software_group and item["key"] in _SOFTWARE_DATASET_KEYS:
            item["group"] = software_group
        elif item["group"] not in group_keys:
            item["group"] = group_keys[0] if group_keys else ""
        tools = []
        for ref in raw.get("tools", []) if isinstance(raw.get("tools"), list) else []:
            ref = _tool_ref(ref)
            if ref and ref not in tools:
                tools.append(ref)
        item["tools"] = tools
        places, seen = [], set()
        for place in raw.get("places", []) if isinstance(raw.get("places"), list) else []:
            if not isinstance(place, dict):
                continue
            loc = _str(place, "location")
            if loc not in location_keys or loc in seen:
                continue
            seen.add(loc)
            role = _str(place, "role")
            transport = _str(place, "transport")
            places.append({
                "location": loc,
                "role": role if role in ROLES else "live",
                "transport": transport if transport in transport_keys else "",
                "path": _str(place, "path"),
                "notes": _str(place, "notes"),
            })
        item["places"] = places
        out["datasets"].append(item)
    # Stored in the order they're shown: group by group, keeping their own
    # order inside a group. So the list order is the screen order (arrow
    # keys, the first dataset, ...) and a dataset moved to another group
    # simply joins the end of it.
    rank = {key: i for i, key in enumerate(group_keys)}
    out["datasets"].sort(key=lambda d: rank.get(d["group"], len(rank)))
    return out


# --------------------------------------------------------------- load/save

def load(path: Optional[Path] = None) -> Dict[str, Any]:
    """The saved map, or the seeded default when there's none yet. A file
    that can't be read is left alone (not overwritten) and the default is
    returned with ``_load_error`` set so the UI can say so."""
    path = Path(path) if path else map_path()
    if not path.exists():
        return default_map()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return normalize(json.load(fh))
    except (OSError, ValueError) as exc:
        data = default_map()
        data["_load_error"] = f"Couldn't read {path}: {exc}"
        return data


def save(data: Dict[str, Any], path: Optional[Path] = None) -> Path:
    """Write the map atomically (temp file + replace)."""
    path = Path(path) if path else map_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = normalize(data)
    fd, tmp = tempfile.mkstemp(prefix=".data_map_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(clean, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


# ----------------------------------------------------------------- helpers

def find(items: List[Dict[str, Any]], key: str) -> Optional[Dict[str, Any]]:
    return next((i for i in items if i.get("key") == key), None)


def place_at(dataset: Dict[str, Any], location_key: str) -> Optional[Dict[str, Any]]:
    return next((p for p in dataset.get("places", []) if p["location"] == location_key), None)


def set_place(dataset: Dict[str, Any], place: Optional[Dict[str, Any]], location_key: str) -> None:
    """Add/replace the dataset's place at ``location_key``; None removes it.
    Places keep the location column order."""
    places = [p for p in dataset.get("places", []) if p["location"] != location_key]
    if place is not None:
        places.append(dict(place, location=location_key))
    dataset["places"] = places


def group_kind(data: Dict[str, Any], dataset: Optional[Dict[str, Any]]) -> str:
    """The kind of the group ``dataset`` is in ("data" when it has none)."""
    group = find(data.get("groups", []), (dataset or {}).get("group", ""))
    return group["kind"] if group else "data"


def remove_group(data: Dict[str, Any], key: str) -> None:
    """Drop a group; its datasets move to the first group that's left."""
    data["groups"] = [g for g in data["groups"] if g["key"] != key]
    fallback = data["groups"][0]["key"] if data["groups"] else ""
    for ds in data["datasets"]:
        if ds.get("group") == key:
            ds["group"] = fallback


def grouped_datasets(data: Dict[str, Any]) -> List[Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]]:
    """(group, its datasets) in display order, empty groups included. With
    no groups at all: one (None, every dataset) section."""
    if not data.get("groups"):
        return [(None, list(data.get("datasets", [])))]
    return [(g, [d for d in data["datasets"] if d.get("group") == g["key"]]) for g in data["groups"]]


def remove_location(data: Dict[str, Any], key: str) -> None:
    data["locations"] = [l for l in data["locations"] if l["key"] != key]
    for ds in data["datasets"]:
        ds["places"] = [p for p in ds["places"] if p["location"] != key]


def remove_transport(data: Dict[str, Any], key: str) -> None:
    data["transports"] = [t for t in data["transports"] if t["key"] != key]
    for ds in data["datasets"]:
        for p in ds["places"]:
            if p["transport"] == key:
                p["transport"] = ""


def warnings_for(dataset: Dict[str, Any], location_names: Optional[Dict[str, str]] = None,
                 kind: str = "data") -> List[str]:
    """Plain-language gaps in how a dataset is set up. Cheap and config-only:
    nothing here touches the disk or the network. A hardware dataset lives
    in its device folder: it only needs places when its files are copied
    elsewhere too."""
    names = location_names or {}
    places = dataset.get("places", [])
    if kind == "hardware":
        if not dataset.get("folder"):
            return ["No device folder: the driver and preference backups have nowhere to live"]
        if not places:
            return []
    if dataset.get("watch"):
        return []
    if not places:
        return ["Not mapped yet: click a cell to say where this data lives"]
    roles = [p["role"] for p in places]
    out = []
    if roles.count("master") > 1:
        out.append("More than one source of truth")
    has_central = "server" in roles or "client" in roles
    if "client" in roles and "server" not in roles:
        out.append("Clients but no central server")
    if not has_central and "master" not in roles and "live" not in roles:
        out.append("No source of truth")
    if "backup" not in roles and not (kind == "software" and dataset.get("folder")):      # its folder is in the work folder, which is synced
        out.append("No backup: live sync copies deletions too" if "live" in roles else "No backup")
    for p in places:
        if p["role"] != "master" and not p["transport"] and p["role"] not in ("server", "client"):
            out.append(f"How does it get to {names.get(p['location'], p['location'])}? No transport set")
    return out
