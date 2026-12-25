"""
Traktor Sync Config - saved settings, and helpers shared by the Traktor Sync modules (no Tk).
"""

import os
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, asdict, field

from shared_json_store import read_json, write_json
from shared_appdata import get_appdata_path
from shared_mode_lock import filter_mode_change
from shared_logging import get_logger

logger = get_logger("traktor_sync")


VALID_EXTENSIONS = {'.mp3', '.flac', '.wav', '.aiff', '.m4a', '.ogg', '.opus'}

# Configuration paths
APP_DATA_DIR = str(get_appdata_path())
CONFIG_FILE = os.path.join(APP_DATA_DIR, "traktor_sync_config.json")

# Built-in preset that mirrors the Auto Select rule (digits 1-9 prefix).
# Resolved dynamically against the loaded playlist list, never stored.
DEFAULT_PRESET_NAME = "Default (Auto)"
LAST_PRESET_NAME = "As last time"       # what was ticked on the tool's page in FastRack, when that was no preset


# ============================================================================
# DATA CLASSES
# ============================================================================

@dataclass
class SyncSettings:
    """Sync configuration settings."""
    itunes_xml_path: str = ""
    target_os: str = "Local"
    mac_dj_library_path: str = "/Users/flori/Music/DJ Library"
    dj_library_path_local: str = ""
    export_xml_path_local: str = ""
    dj_library_path_external: str = ""
    export_xml_path_external: str = ""
    debug_mode: bool = True
    skip_existing: bool = True
    overwrite_all: bool = False
    delete_removed: bool = True
    selected_playlists: List[str] = field(default_factory=list)
    selection_mode: str = "include"
    playlist_presets: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    active_preset: str = ""
    last_mode: str = ""
    mode_locked: bool = False   # keep the hub's out/in switch where it is
    import_source_dir: str = ""
    import_skip_existing: bool = True
    import_overwrite_all: bool = False
    playlist_doctor_enabled: bool = True
    musicbee_playlists_dir: str = ""
    staging_roots: List[str] = field(default_factory=list)
    # Files a Traktor playlist still references are never deleted and are restored when missing;
    # other removed files are moved to DJ Library\_Removed instead of being deleted.
    protect_traktor_referenced: bool = True
    quarantine_removed: bool = True
    traktor_collection_path: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'SyncSettings':
        valid_fields = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        settings = cls(**valid_fields)

        # Migrate pre-dual-path configs: dj_library_path/export_xml_path
        # used to be a single pair shared between Local and External. Fold
        # them into whichever mode was active when saved, unless that mode
        # already has its own value.
        legacy_mode = "External" if data.get('target_os') == "External" else "Local"
        legacy_dj = data.get('dj_library_path')
        legacy_xml = data.get('export_xml_path')
        if legacy_mode == "External":
            if legacy_dj and not settings.dj_library_path_external:
                settings.dj_library_path_external = legacy_dj
            if legacy_xml and not settings.export_xml_path_external:
                settings.export_xml_path_external = legacy_xml
        else:
            if legacy_dj and not settings.dj_library_path_local:
                settings.dj_library_path_local = legacy_dj
            if legacy_xml and not settings.export_xml_path_local:
                settings.export_xml_path_local = legacy_xml
        return settings


# ============================================================================
# CONFIGURATION MANAGER
# ============================================================================

class ConfigManager:
    """Manages persistent configuration settings."""

    def __init__(self, config_path: str = CONFIG_FILE):
        self.config_path = config_path
        self.settings = self._load_settings()

    def _load_settings(self) -> SyncSettings:
        """Load settings from file or create defaults."""
        if os.path.exists(self.config_path):
            try:
                data = read_json(self.config_path)
                logger.info(f"Loaded settings from {self.config_path}")
                return SyncSettings.from_dict(data)
            except Exception as e:
                logger.warning(f"Failed to load settings: {e}, using defaults")

        return SyncSettings()

    def save_settings(self) -> bool:
        """Save current settings to file."""
        try:
            write_json(self.config_path, self.settings.to_dict(), indent=2)
            logger.info(f"Settings saved to {self.config_path}")
            return True
        except Exception as e:
            logger.error(f"Failed to save settings: {e}")
            return False

    def update_settings(self, **kwargs) -> None:
        """Update specific settings."""
        for key, value in filter_mode_change(self.settings, kwargs).items():
            if hasattr(self.settings, key):
                setattr(self.settings, key, value)
        self.save_settings()


def find_itunes_xml(saved: str = "") -> str:
    """The saved iTunes XML, or the one in a usual place. Includes both the legacy iTunes export and modern macOS Music.app's XML
    (only written if "Share Library XML with other apps" is on). Empty when there is none."""
    usual = ("~/Music/iTunes/iTunes Music Library.xml", "~/Music/iTunes/iTunes Library.xml", "~/Music/Music/Music Library.xml",
             "~/My Music/iTunes/iTunes Music Library.xml", "M:\\iTunes Music Library.xml")
    return next((p for p in (saved, *map(os.path.expanduser, usual)) if p and os.path.exists(p)), "")


def destination(settings: SyncSettings, target: str) -> "tuple[str, str]":
    """(DJ Library, export XML) for "Local" or "External". Each keeps its own pair: a Traktor library here, a staging folder for a drive."""
    music = os.path.join(os.path.expanduser("~"), "Music")
    library, xml = ((settings.dj_library_path_external, settings.export_xml_path_external) if target == "External" else
                    (settings.dj_library_path_local, settings.export_xml_path_local))
    return library or os.path.join(music, "DJ Library"), xml or os.path.join(music, "DJ Library.xml")


def preset_playlists(settings: SyncSettings, names: List[str]) -> List[str]:
    """Those of these playlists that the active preset stands for."""
    preset = settings.playlist_presets.get(settings.active_preset)
    if not preset or settings.active_preset == DEFAULT_PRESET_NAME:
        return [n for n in names if n[:1].isdigit() and n[0] != "0"]
    wanted, exclude = set(preset.get("playlists", [])), preset.get("mode") == "exclude"
    return [n for n in names if (n in wanted) != exclude]


# ============================================================================
# IMPORT SOURCE DETECTION - pure function, no Tk dependency
# ============================================================================

# Copies keep the source's modified time (or are written later, when art/playlist info is added), so a source
# file modified after its exported copy was written has been replaced or edited since the export.
EXPORT_MTIME_TOLERANCE = 2.0   # seconds; exFAT stores times with 2 s resolution


def source_changed_since_export(source_path: str, dest_path: str) -> bool:
    """True when the source file was modified after the exported copy was written - for example a corrupt
    conversion replaced by a good file. Two stat calls per track, no file contents are read."""
    try:
        return os.stat(source_path).st_mtime > os.stat(dest_path).st_mtime + EXPORT_MTIME_TOLERANCE
    except OSError:
        return False


def detect_import_source(source_dir: str) -> "tuple[Optional[str], Optional[str]]":
    """Given a folder (e.g. a USB stick, or a shared/synced folder written by
    this same tool's Export on another machine), locate the DJ Library
    folder and its DJ Library.xml inside it.

    Returns (dj_library_dir, xml_path) - either may be None if not found.
    """
    if not source_dir or not os.path.isdir(source_dir):
        return None, None

    try:
        entries = os.listdir(source_dir)
    except OSError:
        entries = []

    dj_library_dir = None
    for entry in entries:
        full = os.path.join(source_dir, entry)
        if os.path.isdir(full) and entry.strip().lower() == "dj library":
            dj_library_dir = full
            break

    if dj_library_dir is None:
        # No "DJ Library" subfolder - maybe the picked folder *is* the DJ
        # Library folder itself (audio files sit directly inside it).
        try:
            if any(
                os.path.splitext(f)[1].lower() in VALID_EXTENSIONS
                for f in entries if os.path.isfile(os.path.join(source_dir, f))
            ):
                dj_library_dir = source_dir
        except OSError:
            pass

    xml_candidates = [os.path.join(source_dir, e) for e in entries if e.lower().endswith(".xml")]
    xml_path = None
    exact = [p for p in xml_candidates if os.path.basename(p).lower() == "dj library.xml"]
    if exact:
        xml_path = exact[0]
    elif len(xml_candidates) == 1:
        xml_path = xml_candidates[0]
    elif xml_candidates:
        xml_path = max(xml_candidates, key=os.path.getmtime)

    return dj_library_dir, xml_path
