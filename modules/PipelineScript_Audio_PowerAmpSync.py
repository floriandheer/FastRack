#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PipelineScript_Audio_PowerAmpSync.py
Description: Sync MusicBee/iTunes playlists and music to PowerAmp (Android)
Author: Florian Dheer
Version: 2.1.0

Features:
- Reads playlists from iTunes XML (exported from MusicBee or iTunes)
- Selective playlist sync with treeview selection
- Converts audio (FLAC, WAV, MP3, etc.) to Opus for optimal phone storage
- Configurable Opus quality (64k to 192k VBR)
- Skip existing files option for fast incremental syncs
- Exports playlists to M3U8 format (UTF-8 for Unicode support)
- Configurable source/destination path mapping
- Same UI patterns as TraktorSyncPlaylists for consistency
- ADB direct sync: Push files directly to Android phone via USB
- Removes what is in none of the playlists; asks first when that is a lot
- Cover art handling: Copies/extracts album art alongside music
- One click in the FastRack hub (--auto-run) syncs without a window, with the saved settings
"""

import argparse
import os
import sys
import re
import shlex
import shutil
import threading
import datetime
import itertools
import subprocess
import tempfile
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import data_dates
import shared_job
from traktor_sync_playlists import playlists_in
from shared_window_icon import apply_category_icon
from shared_scrollable_frame import ScrollableFrame
from shared_appdata import get_appdata_path
from shared_playlist_doctor_dialog import (
    apply_extra_ids, run_preflight as run_doctor_preflight, show_check as show_doctor_check,
)
from typing import Optional, Dict, List, Any, Tuple
from dataclasses import dataclass, asdict, field
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import xml.etree.ElementTree as ET
import urllib.parse

# ============================================================================
# CONSTANTS AND CONFIGURATION
# ============================================================================

APP_NAME = "Sync to PowerAmp"
APP_VERSION = "2.1.0"

# Configuration paths
APP_DATA_DIR = str(get_appdata_path())
CONFIG_FILE = os.path.join(APP_DATA_DIR, "poweramp_sync_config.json")

# Local ADB path (relative to script location)
SCRIPT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # Parent of modules/
LOCAL_ADB_DIR = os.path.join(SCRIPT_DIR, "tools", "platform-tools")
LOCAL_ADB_EXE = os.path.join(LOCAL_ADB_DIR, "adb.exe" if sys.platform == "win32" else "adb")

# Header color (matching pipeline style)
HEADER_COLOR = "#2c3e50"

# Valid audio extensions
VALID_EXTENSIONS = {'.mp3', '.flac', '.wav', '.aiff', '.m4a', '.ogg', '.opus', '.wma', '.aac'}
IMAGE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.bmp', '.gif', '.tiff', '.tif', '.webp')
COVER_NAMES = ('cover', 'folder', 'front')
# PowerAmp skips a folder image of 4 MB or more. A cover of this many pixels stays well below the bytes.
COVER_PIXELS = 1000
COVER_MAX_BYTES = 1024 * 1024

# Built-in preset that mirrors the Auto Select rule (digits 1-9 prefix).
# Resolved dynamically against the loaded playlist list, never stored.
DEFAULT_PRESET_NAME = "Default (Auto)"


# ============================================================================
# LOGGING SETUP
# ============================================================================

from shared_trash import TrashError, to_trash
from shared_logging import get_logger, setup_logging as setup_shared_logging
from shared_json_store import read_json, write_json
from shared_color_button import make_button

logger = get_logger("poweramp_sync")


# ============================================================================
# DATA CLASSES
# ============================================================================

@dataclass
class SyncSettings:
    """Sync configuration settings."""
    itunes_xml_path: str = ""
    destination_path: str = ""  # Playlist destination
    music_destination_path: str = ""  # Music files destination
    source_music_prefix: str = "M:\\"
    android_music_prefix: str = "/storage/emulated/0/Music/"
    use_relative_paths: bool = False
    selected_playlists: List[str] = field(default_factory=list)
    # Sync mode: "music_and_playlists" or "playlists_only"
    sync_mode: str = "music_and_playlists"
    # Opus conversion settings
    convert_to_opus: bool = True
    skip_existing: bool = True
    opus_bitrate: str = "128k"  # Options: "192k", "160k", "128k", "96k", "64k"
    # ADB sync settings
    sync_target: str = "local"  # "local" or "adb"
    adb_music_path: str = "/storage/emulated/0/Music/"
    adb_playlist_path: str = "/storage/emulated/0/Music/Playlists/"
    adb_device_id: str = ""  # Last selected ADB device serial (remembered across runs)
    # Saved playlist selection presets
    playlist_presets: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    active_preset: str = ""
    # Audiobooks / Podcasts sync settings (plain copy, no conversion)
    audiobooks_source_path: str = ""
    podcasts_source_path: str = ""
    audiobooks_dest_path: str = ""
    podcasts_dest_path: str = ""
    adb_audiobooks_path: str = "/storage/emulated/0/Audiobooks/"
    adb_podcasts_path: str = "/storage/emulated/0/Podcasts/"
    extras_skip_existing: bool = True      # pre-split shared options; seed the per-tab ones below
    extras_mirror: bool = False
    audiobooks_skip_existing: Optional[bool] = None
    audiobooks_mirror: Optional[bool] = None
    podcasts_skip_existing: Optional[bool] = None
    podcasts_mirror: Optional[bool] = None
    # Ticked audiobooks (relative "Author/Book" paths). None = never chosen, so every book syncs.
    audiobooks_selected: Optional[List[str]] = None
    # Playlist doctor: resolve dead MusicBee playlist entries before syncing
    playlist_doctor_enabled: bool = True
    musicbee_playlists_dir: str = ""
    staging_roots: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'SyncSettings':
        valid_fields = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid_fields)


# Audio formats that should be converted to Opus (all non-opus audio)
CONVERTIBLE_EXTENSIONS = {'.flac', '.wav', '.aiff', '.aif', '.alac', '.ape', '.wv', '.mp3', '.m4a', '.aac', '.wma', '.ogg'}


# Subfolders that are parts of one book (Book/CD1, Book/Disc 2) rather than separate books
DISC_FOLDER = re.compile(r"^(cd|disc|disk|part|deel)\s*\d+\b", re.IGNORECASE)
AUDIOBOOK_EXTENSIONS = VALID_EXTENSIONS | {'.m4b'}


@dataclass
class Audiobook:
    """One selectable book: every file under its folder (or a single loose file)."""
    rel: str                                   # path under the source, forward slashes ("Author/Book")
    files: List[Tuple[str, str]]               # (path relative to the source, full path)
    size: int = 0

    @property
    def title(self) -> str:
        return self.rel.rsplit('/', 1)[-1]

    @property
    def author(self) -> str:
        return self.rel.rsplit('/', 1)[0] if '/' in self.rel else ""

    def owns(self, rel_key: str) -> bool:
        """True when a destination path (relative, forward slashes) belongs to this book."""
        return rel_key == self.rel or rel_key.startswith(self.rel + '/')


def _is_audio(name: str) -> bool:
    return os.path.splitext(name)[1].lower() in AUDIOBOOK_EXTENSIONS


def find_audiobooks(root: str) -> List[Audiobook]:
    """One Audiobook per book folder under root. A book folder holds audio files itself (Author/Book/01.mp3)
    or only disc subfolders (Book/CD1, Book/CD2); folders above it (authors, series) are just walked
    through. Loose audio files directly in root are a book each."""
    books: List[Audiobook] = []
    if not root or not os.path.isdir(root):
        return books

    def collect(path: str) -> Tuple[List[Tuple[str, str]], int]:
        files, size = [], 0
        for dirpath, dirnames, fnames in os.walk(path):
            dirnames.sort(key=str.casefold)
            for f in sorted(fnames, key=str.casefold):
                full = os.path.join(dirpath, f)
                files.append((os.path.relpath(full, root), full))
                try:
                    size += os.path.getsize(full)
                except OSError:
                    pass
        return files, size

    def walk(path: str, rel: str) -> None:
        try:
            entries = sorted(os.scandir(path), key=lambda e: e.name.casefold())
        except OSError:
            return
        files = [e for e in entries if e.is_file()]
        dirs = [e for e in entries if e.is_dir()]
        if rel and (any(_is_audio(f.name) for f in files)
                    or (dirs and all(DISC_FOLDER.match(d.name) for d in dirs))):
            book_files, size = collect(path)
            books.append(Audiobook(rel, book_files, size))
            return
        if not rel:
            for f in files:
                if _is_audio(f.name):
                    try:
                        size = f.stat().st_size
                    except OSError:
                        size = 0
                    books.append(Audiobook(f.name, [(f.name, f.path)], size))
        for d in dirs:
            walk(d.path, f"{rel}/{d.name}" if rel else d.name)

    walk(root, "")
    return sorted(books, key=lambda b: b.rel.casefold())


def format_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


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
        for key, value in kwargs.items():
            if hasattr(self.settings, key):
                setattr(self.settings, key, value)
        self.save_settings()


# ============================================================================
# GUI APPLICATION
# ============================================================================

class PhoneGone(Exception):
    """The phone was disconnected during a sync."""

    def __init__(self):
        super().__init__("The phone is no longer connected. Connect it and sync again: what it already has is skipped.")


class Ahead:
    """Converts the next songs while the ones before them go to the phone: FFmpeg uses one core for a song, and a song takes seconds."""

    def __init__(self, convert, songs, workers: int = 0):
        """convert(source, dest) makes one, songs are the ones to make, in the order in which take() asks for them."""
        self._convert, self._songs, self._made = convert, iter(songs), {}
        self._workers = workers or max(1, min(4, (os.cpu_count() or 2) // 2))
        self._pool = ThreadPoolExecutor(self._workers, thread_name_prefix="convert")
        self._folder = tempfile.mkdtemp(prefix="fastrack-opus-")
        self._numbers = itertools.count(1)

    def _begin(self, song: str) -> None:
        path = os.path.join(self._folder, f"{next(self._numbers)}.opus")
        self._made[song] = path, self._pool.submit(self._convert, song, path)

    def take(self, song: str) -> Optional[str]:
        """The converted song, once it's there. None when that failed. Whoever takes it deletes it."""
        if song not in self._made:
            self._begin(song)
        while len(self._made) <= self._workers and (following := next(self._songs, None)) is not None:
            if following not in self._made:
                self._begin(following)
        path, made = self._made.pop(song)
        return path if made.result() else None

    def close(self) -> None:
        """Without the ones nobody took. The ones it's busy with are finished first."""
        self._pool.shutdown(cancel_futures=True)
        shutil.rmtree(self._folder, ignore_errors=True)


class AdbPhone:
    """An Android phone on a cable. adb_path, adb_device_id and adb_device_name say how and which."""
    adb_path: Optional[str] = None
    adb_device_id: Optional[str] = None
    adb_device_name = ""

    def _find_adb(self) -> None:
        """Find ADB executable - checks local tools folder first, then system PATH."""
        # Check local tools folder first
        if os.path.exists(LOCAL_ADB_EXE):
            self.adb_path = LOCAL_ADB_EXE
            logger.info(f"Found local ADB: {LOCAL_ADB_EXE}")
            return

        # Check system PATH
        try:
            process_args = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "creationflags": subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            }
            result = subprocess.run(["adb", "version"], **process_args, timeout=10)
            if result.returncode == 0:
                self.adb_path = "adb"
                logger.info("Found ADB in system PATH")
                return
        except (subprocess.SubprocessError, FileNotFoundError, OSError):
            pass

        # ADB not found
        self.adb_path = None
        logger.warning("ADB not found - install platform-tools to tools/platform-tools/ or add to PATH")

    def _check_adb(self) -> bool:
        """Check if ADB is available."""
        return self.adb_path is not None

    def _list_adb_devices(self) -> List[Tuple[str, str]]:
        """Return every attached ADB device as (device_id, state) tuples.

        State is the literal token adb reports per device — "device" means
        ready, others include "unauthorized", "offline", "no permissions".
        Returning ALL of them (not just the first ready one) is what lets the
        sync flow refuse to run when multiple devices would be ambiguous.
        """
        if not self.adb_path:
            return []
        try:
            process_args = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "creationflags": subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            }
            result = subprocess.run([self.adb_path, "devices"], **process_args, timeout=10)
            if result.returncode != 0:
                return []

            output = result.stdout.decode("utf-8", errors="replace")
            devices: List[Tuple[str, str]] = []
            # Skip the "List of devices attached" header
            for line in output.splitlines()[1:]:
                parts = line.strip().split("\t")
                if len(parts) >= 2:
                    dev_id = parts[0].strip()
                    state = parts[1].strip().split()[0] if parts[1].strip() else ""
                    if dev_id:
                        devices.append((dev_id, state))
            return devices
        except (subprocess.SubprocessError, FileNotFoundError, OSError):
            return []

    def _resolve_adb_device(self) -> Tuple[bool, str]:
        """Ensure self.adb_device_id is a connected & ready device.

        Called from validation right before sync. Returns (ok, error_message);
        on success self.adb_device_id is guaranteed non-empty and points to a
        device whose state is "device". On failure, the message is suitable
        for showing in a messagebox.
        """
        if not self._check_adb():
            return False, "ADB is not installed or not found.\n\nInstall Android Platform Tools."

        devices = self._list_adb_devices()
        ready = [(dev_id, state) for dev_id, state in devices if state == "device"]

        if not ready:
            if devices:
                summary = "\n".join(f"  • {dev_id} — {state}" for dev_id, state in devices)
                return False, (
                    "No usable ADB device. Detected:\n"
                    f"{summary}\n\n"
                    "If you see 'unauthorized', accept the USB-debugging prompt on the phone.\n"
                    "If you see 'offline', unplug and re-plug, or run `adb kill-server`."
                )
            return False, (
                "No Android device connected.\n\n"
                "Plug in the phone and enable USB debugging."
            )

        # Honor an existing selection if it's still attached and ready.
        if self.adb_device_id and any(dev_id == self.adb_device_id for dev_id, _ in ready):
            return True, ""

        # Stale selection — drop it before deciding.
        self.adb_device_id = None
        self.adb_device_name = ""

        if len(ready) == 1:
            self.adb_device_id = ready[0][0]
            self.adb_device_name = self._get_adb_device_name(self.adb_device_id)
            return True, ""

        names = ", ".join(dev_id for dev_id, _ in ready)
        return False, (
            f"{len(ready)} ADB devices are connected ({names}).\n\n"
            "Pick one from the Device dropdown in the Android Device (ADB) panel, "
            "then start the sync again."
        )

    def _get_adb_device_name(self, device_id: str) -> str:
        """Get the model name of the connected device."""
        if not self.adb_path:
            return device_id
        try:
            process_args = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "creationflags": subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            }
            result = subprocess.run(
                [self.adb_path, "-s", device_id, "shell", "getprop", "ro.product.model"],
                **process_args, timeout=10
            )
            if result.returncode == 0:
                return result.stdout.decode('utf-8', errors='replace').strip()
            return device_id
        except (subprocess.SubprocessError, FileNotFoundError, OSError):
            return device_id

    def _adb_cmd(self, *args) -> List[str]:
        """Build an ADB command pinned to the selected device via -s.

        Always emits -s when a device is selected, so multi-device setups
        (phone + emulator, phone + cached wireless adb, two phones) never
        hit "more than one device/emulator" mid-sync.
        """
        cmd = [self.adb_path]
        if self.adb_device_id:
            cmd.extend(["-s", self.adb_device_id])
        cmd.extend(args)
        return cmd

    def _require_adb_device(self) -> Tuple[bool, str]:
        """Defensive check used by every ADB operation right before it runs."""
        if not self.adb_path:
            return False, "ADB not available"
        if not self.adb_device_id:
            return False, "No ADB device selected (open the Device dropdown and pick one)"
        return True, ""

    def _adb_push(self, local_path: str, remote_path: str) -> Tuple[bool, str]:
        """Push a file to the connected Android device.

        Returns:
            Tuple of (success, error_message)

        Raises PhoneGone when it failed because the phone isn't there any more:
        every file after it would fail too, each after its conversion.
        """
        ok, err = self._require_adb_device()
        if not ok:
            return False, err
        try:
            process_args = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "creationflags": subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            }
            # Ensure remote directory exists
            remote_dir = os.path.dirname(remote_path).replace('\\', '/')
            subprocess.run(
                self._adb_cmd("shell", f"mkdir -p {shlex.quote(remote_dir)}"),
                **process_args, timeout=30
            )

            result = subprocess.run(
                self._adb_cmd("push", local_path, remote_path),
                **process_args, timeout=300
            )
            if result.returncode == 0:
                return True, ""
            error = result.stderr.decode('utf-8', errors='replace').strip()
            logger.error(f"ADB push failed for {remote_path}: {error}")
        except subprocess.TimeoutExpired:
            error = "Timeout"
        except (subprocess.SubprocessError, FileNotFoundError, OSError) as e:
            logger.error(f"ADB push failed: {e}")
            error = str(e)
        if (self.adb_device_id, "device") not in self._list_adb_devices():
            raise PhoneGone
        return False, error

    def _adb_scan(self, remote_dir: str) -> Tuple[List[str], List[str]]:
        """The files in a folder on the phone, and which of those are covers that PowerAmp skips. In one go: each look takes seconds."""
        lines = self._adb_find(remote_dir, "-printf '%s %p\\n'")
        if lines is None:           # an old Android, whose find can't tell the sizes
            # In bytes (c): in blocks, the find of a new Android says yes to every file
            return self._adb_list_files(remote_dir), self._adb_list_files(remote_dir, f"-name cover.jpg -size +{COVER_MAX_BYTES}c")
        files, large = [], []
        root = remote_dir.rstrip('/') + '/'
        for line in lines:
            size, _, path = line.partition(' ')
            if size.isdigit() and path.startswith(root):
                files.append(path[len(root):])
                if int(size) > COVER_MAX_BYTES and os.path.basename(path).lower() == 'cover.jpg':
                    large.append(files[-1])
        return files, large

    def _adb_list_files(self, remote_dir: str, matching: str = "") -> List[str]:
        """The files in a folder on the phone, with what is in it, as paths from there. matching: more tests for its find."""
        root = remote_dir.rstrip('/') + '/'
        return [line[len(root):] for line in self._adb_find(remote_dir, matching) or () if line.startswith(root)]

    def _adb_find(self, remote_dir: str, how: str) -> Optional[List[str]]:
        """What the phone's find says about the files in this folder, a line each. None when it can't."""
        ok, err = self._require_adb_device()
        if not ok:
            logger.error(f"ADB list files skipped: {err}")
            return None
        try:
            result = subprocess.run(
                self._adb_cmd("shell", f"find {shlex.quote(remote_dir.rstrip('/'))} -type f {how} 2>/dev/null"),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        except (subprocess.SubprocessError, OSError) as e:
            logger.error(f"ADB list files failed: {e}")
            return None
        if result.returncode != 0:
            return None
        return [line.strip() for line in result.stdout.decode('utf-8', errors='replace').split('\n') if line.strip()]

    def _local_list_files(self, local_dir: str) -> List[str]:
        """List all files recursively in a local directory.

        Returns paths relative to local_dir, with forward slashes.
        """
        files: List[str] = []
        if not local_dir or not os.path.isdir(local_dir):
            return files
        for root, _dirs, fnames in os.walk(local_dir):
            for f in fnames:
                full = os.path.join(root, f)
                rel = os.path.relpath(full, local_dir).replace('\\', '/')
                files.append(rel)
        return files

    def _walk_relative_files(self, local_dir: str) -> List[Tuple[str, str]]:
        """List all files recursively under local_dir as (relative_path, full_path)."""
        results: List[Tuple[str, str]] = []
        if not local_dir or not os.path.isdir(local_dir):
            return results
        for root, _dirs, fnames in os.walk(local_dir):
            for f in fnames:
                full = os.path.join(root, f)
                rel = os.path.relpath(full, local_dir)
                results.append((rel, full))
        return results

    def _adb_delete(self, remote_path: str) -> bool:
        """Delete a file on the device."""
        ok, _err = self._require_adb_device()
        if not ok:
            return False
        try:
            process_args = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "creationflags": subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            }
            result = subprocess.run(
                self._adb_cmd("shell", f"rm {shlex.quote(remote_path)}"),
                **process_args, timeout=30
            )
            return result.returncode == 0
        except (subprocess.SubprocessError, FileNotFoundError, OSError) as e:
            logger.error(f"ADB delete failed: {e}")
            return False

    def _adb_rmdir_empty(self, remote_dir: str) -> bool:
        """Remove an empty directory on the device."""
        ok, _err = self._require_adb_device()
        if not ok:
            return False
        try:
            process_args = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "creationflags": subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            }
            result = subprocess.run(
                self._adb_cmd("shell", f"rmdir {shlex.quote(remote_dir)} 2>/dev/null"),
                **process_args, timeout=30
            )
            return result.returncode == 0
        except (subprocess.SubprocessError, FileNotFoundError, OSError):
            return False

    def _adb_exists(self, remote_path: str) -> bool:
        """Check if a file or directory exists on the device."""
        ok, _err = self._require_adb_device()
        if not ok:
            return False
        try:
            process_args = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "creationflags": subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            }
            result = subprocess.run(
                self._adb_cmd("shell", f"test -e {shlex.quote(remote_path)} && echo exists"),
                **process_args, timeout=30
            )
            output = result.stdout.decode('utf-8', errors='replace').strip()
            return 'exists' in output
        except (subprocess.SubprocessError, FileNotFoundError, OSError):
            return False


class MusicPlan:
    """Which files the chosen playlists need, and which of those that are there they don't. playlist_data and tracks_dict are the library."""

    def _music_folder(self) -> str:
        """Where the music library is on this computer."""
        raise NotImplementedError

    def _build_tracks_dict(self, library_dict) -> None:
        """Build a dictionary of track ID -> track info from the iTunes XML."""
        tracks_element = None
        for i in range(len(library_dict)):
            if library_dict[i].tag == 'key' and library_dict[i].text == 'Tracks':
                if i + 1 < len(library_dict) and library_dict[i + 1].tag == 'dict':
                    tracks_element = library_dict[i + 1]
                break

        if tracks_element is None:
            return

        for i in range(0, len(tracks_element), 2):
            if i + 1 >= len(tracks_element):
                break

            if tracks_element[i].tag == 'key' and tracks_element[i + 1].tag == 'dict':
                track_id = tracks_element[i].text
                track_dict = tracks_element[i + 1]

                track_info = {}
                for j in range(0, len(track_dict), 2):
                    if j + 1 >= len(track_dict):
                        break

                    if track_dict[j].tag == 'key':
                        key = track_dict[j].text
                        value_element = track_dict[j + 1]

                        if key == 'Location':
                            # Decode the file:// URL
                            location = value_element.text
                            if location:
                                # Convert file://localhost/M:/... to M:/...
                                if location.startswith('file://localhost/'):
                                    location = urllib.parse.unquote(location[17:])
                                elif location.startswith('file:///'):
                                    location = urllib.parse.unquote(location[8:])
                                elif location.startswith('file://'):
                                    location = urllib.parse.unquote(location[7:])
                                # "Users/...": the first / went with the start of the address
                                if sys.platform != "win32" and location[1:2] != ":":
                                    location = "/" + location.lstrip("/")
                                track_info['location'] = location
                        elif key == 'Name':
                            track_info['name'] = value_element.text
                        elif key == 'Artist':
                            track_info['artist'] = value_element.text

                if track_info:
                    self.tracks_dict[track_id] = track_info

    def _source_prefix(self, path: str) -> str:
        """The music folder as it is filled in. On a Mac it may have been saved without its first /, as the paths once were."""
        prefix = self._music_folder().replace('\\', '/')
        if path.startswith('/') and prefix[:1] not in ('', '/') and prefix[1:2] != ':':
            prefix = '/' + prefix
        return prefix

    def _get_relative_path(self, source_path: str) -> str:
        """Get relative path from source prefix for file organization."""
        source_prefix = self._source_prefix(source_path)
        path = source_path.replace('\\', '/')

        if path.lower().startswith(source_prefix.lower()):
            return path[len(source_prefix):].lstrip('/')
        elif len(path) > 2 and path[1] == ':':
            return path[3:].lstrip('/')
        return os.path.basename(path)

    # A mirror-sync deletion this large relative to what's already there almost
    # never reflects real cleanup (removing a handful of tracks from a
    # playlist) - it's the signature of a bug upstream (e.g. a path/prefix
    # mismatch, or a chunk of tracks silently dropped from this run) computing
    # the wrong "expected files" set and flagging the whole library as
    # orphaned. Refuse to delete in that case rather than risk wiping
    # everything, the way a bad prefix once did here.
    MIRROR_DELETE_MIN_FILES = 20
    MIRROR_DELETE_MAX_FRACTION = 0.35
    # Music: from here on it is a lot to remove, and the user is asked first.
    MANY_FILES = 25
    MANY_FRACTION = 0.10
    COVERS = ('cover.jpg', 'cover.png', 'folder.jpg', 'folder.png')     # these go with their folder

    def _wanted_files(self, playlists: List[str], convert_to_opus: bool, playlist_dest: str, music_dest: str) -> set:
        """What these playlists need in the music folder, relative to it. The rest of what is there gets removed."""
        wanted = set()
        for name in playlists:
            for track_id in self.playlist_data.get(name, {}).get('track_ids', []):
                location = self.tracks_dict.get(track_id, {}).get('location', '')
                if location:
                    relative = self._get_relative_path(location)
                    if convert_to_opus and os.path.splitext(relative)[1].lower() in CONVERTIBLE_EXTENSIONS:
                        relative = os.path.splitext(relative)[0] + '.opus'
                    wanted.add(relative.replace('\\', '/'))
        # The playlists can be in the music folder. They are written last: a sync that is stopped after the clean-up would leave none.
        inside = self._path_inside(playlist_dest, music_dest)
        if inside is not None:
            wanted.update(f"{inside}/{self._playlist_filename(name)}".lstrip('/') for name in playlists)
        return wanted

    def _not_wanted(self, existing, wanted: set) -> List[str]:
        """An "Artist" on the phone and an "ARTIST" in the library are one folder there: deleting the one deletes the other."""
        wanted = self._any_case(wanted)
        return [f for f in existing if os.path.basename(f).lower() not in self.COVERS and f.lower() not in wanted]

    @staticmethod
    def _any_case(files) -> set:
        """To compare paths as Android, Windows and a Mac do: upper and lower case are the same file."""
        return {f.lower() for f in files}

    def _is_a_lot(self, extra: int, existing: int) -> bool:
        return (extra > self.MANY_FILES and extra > existing * self.MANY_FRACTION
                or not self._mirror_deletion_guard(extra, existing)[0])

    @staticmethod
    def _in_words(files: List[str]) -> str:
        """"12 songs", "1 other file", or both."""
        songs = sum(os.path.splitext(f)[1].lower() in VALID_EXTENSIONS for f in files)
        other = len(files) - songs
        return " and ".join(shared_job.many(n, what) for n, what in ((songs, "song"), (other, "other file" if songs else "file")) if n)

    def _mirror_deletion_guard(self, orphaned_count: int, existing_count: int) -> Tuple[bool, str]:
        """Sanity-check a mirror-sync deletion before it runs.

        Returns (safe_to_delete, reason_if_not).
        """
        if existing_count < self.MIRROR_DELETE_MIN_FILES:
            return True, ""
        fraction = orphaned_count / existing_count
        if fraction > self.MIRROR_DELETE_MAX_FRACTION:
            return False, (
                f"Mirror sync would delete {orphaned_count} of {existing_count} "
                f"existing files ({fraction:.0%}). That's far more than a normal "
                "playlist change accounts for and looks like a bug (e.g. a "
                "path/prefix mismatch or a batch of tracks that failed to sync) "
                "rather than real cleanup. Skipping deletion - re-run after "
                "checking the sync settings and source library."
            )
        return True, ""

    @staticmethod
    def _playlist_filename(playlist_name: str) -> str:
        return re.sub(r'[<>:"/\\|?*]', '_', f"{playlist_name}.m3u")

    @staticmethod
    def _path_inside(folder: str, root: str) -> Optional[str]:
        """Where folder is in root ("Playlists"), with forward slashes. None when it isn't in there."""
        folder, root = (p.replace('\\', '/').rstrip('/') + '/' for p in (folder, root))
        return folder[len(root):].rstrip('/') if folder.lower().startswith(root.lower()) else None


class Plan(AdbPhone, MusicPlan):
    """For the tool's page in FastRack: what a sync with these settings would do, without a window."""

    def __init__(self, settings: SyncSettings):
        self.settings, self.adb_device_id = settings, settings.adb_device_id or None
        self.playlist_data, self.tracks_dict = {}, {}

    def _music_folder(self) -> str:
        return self.settings.source_music_prefix

    def read_library(self, root) -> None:
        """root: of the iTunes XML."""
        self._build_tracks_dict(next(child for child in root if child.tag == 'dict'))
        self.playlist_data = {name: info for name, info in playlists_in(root) or [] if not info['is_folder']}


class PowerAmpSyncApp(AdbPhone, MusicPlan):
    """Main application GUI."""

    def __init__(self, root: tk.Tk, headless: bool = False):
        """headless: nobody sees the window (run_headless), so nothing is asked."""
        self.root = root
        self.headless = headless
        self.may_remove = 0                 # this many files are fine to remove, also when that is a lot; -1: remove nothing
        self.root.title(APP_NAME)
        self.root.geometry("900x850")
        self.root.minsize(900, 500)

        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        # Initialize managers
        self.config_manager = ConfigManager()

        # State
        self.all_playlists: List[str] = []
        self.playlist_data: Dict[str, Dict] = {}
        self.itunes_root = None
        self.tracks_dict = {}  # Track ID -> track info
        self.syncing = False
        self.ahead: Optional[Ahead] = None  # what converts for it
        self.bitrate = ""                   # of the sync that runs: several threads need it
        self.worker: Optional[threading.Thread] = None
        self.counts: Dict[str, int] = {}    # what the last sync did, for the hub's bar (run_headless)
        self.bitrate_radios = []
        self.adb_device_id: Optional[str] = None
        self.adb_device_name: str = ""
        self.adb_path: Optional[str] = None  # Will be set by _find_adb()
        # Combobox-backed device list: [(device_id, state, label)]
        self._device_entries: List[Tuple[str, str, str]] = []

        # Find ADB executable
        self._find_adb()

        # Reload playlists when the iTunes XML changes on disk (e.g. iTunes rewrote it).
        self.root.bind("<FocusIn>", self._on_window_focus, add="+")

        # Create UI
        self._create_ui()

        # Load settings and initialize default paths
        self._initialize_default_paths()

        # Handle window close
        self.root.protocol("WM_DELETE_WINDOW", self._on_closing)

    def _create_ui(self) -> None:
        """Create the complete UI."""
        # Header (matching Traktor Music Sync style)
        header = tk.Frame(self.root, bg=HEADER_COLOR, height=60)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_propagate(False)
        tk.Label(header, text=APP_NAME, font=("Arial", 16, "bold"),
                 fg="white", bg=HEADER_COLOR).place(relx=0.5, rely=0.5, anchor=tk.CENTER)

        # Main content — wrapped in a ScrollableFrame rather than gridded
        # directly onto root: this window's natural content height (the
        # settings/mode tabs plus library/sync results tabs) can exceed a
        # laptop's usable screen height, which would otherwise strand
        # controls and results off-screen with no way to reach them.
        scroll = ScrollableFrame(self.root)
        scroll.grid(row=1, column=0, sticky="nsew")
        self._body_scroll = scroll

        main = ttk.Frame(scroll.get_frame())
        main.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(2, weight=1)  # Results panel grows

        # === UNIVERSAL SETTINGS (shared across every tab below) ===
        universal_frame = ttk.LabelFrame(main, text="Settings")
        universal_frame.grid(row=0, column=0, sticky="ew", padx=5, pady=5)
        universal_frame.columnconfigure(0, weight=1)

        target_row = ttk.Frame(universal_frame)
        target_row.grid(row=0, column=0, sticky="w", padx=10, pady=5)

        ttk.Label(target_row, text="Destination:").pack(side=tk.LEFT, padx=(0, 15))
        self.sync_target_var = tk.StringVar(value="local")
        ttk.Radiobutton(target_row, text="Local Folder", variable=self.sync_target_var,
                        value="local", command=self._on_sync_target_changed).pack(side=tk.LEFT, padx=(0, 20))
        ttk.Radiobutton(target_row, text="Android Device (ADB)", variable=self.sync_target_var,
                        value="adb", command=self._on_sync_target_changed).pack(side=tk.LEFT)

        # sync_mode_var still needed for internal logic
        self.sync_mode_var = tk.StringVar(value="music_and_playlists")

        # Device picker — shared by every tab, only relevant when target=adb.
        # Combobox lists every attached device so the user can disambiguate
        # multi-device setups (phone + emulator, two phones, stale wireless
        # adb sessions, etc.) instead of silently grabbing the first one and
        # hitting "more than one device/emulator" during sync.
        self.universal_adb_frame = ttk.Frame(universal_frame)
        self.universal_adb_frame.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 5))
        self.universal_adb_frame.grid_remove()  # Hidden by default (target=local)

        adb_status_row = ttk.Frame(self.universal_adb_frame)
        adb_status_row.grid(row=0, column=0, sticky="ew")
        ttk.Label(adb_status_row, text="Device:").pack(side=tk.LEFT, padx=(0, 10))
        self.adb_device_combo_var = tk.StringVar()
        self.adb_device_combo = ttk.Combobox(
            adb_status_row, textvariable=self.adb_device_combo_var,
            state="readonly", width=42,
        )
        self.adb_device_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.adb_device_combo.bind("<<ComboboxSelected>>", self._on_adb_device_selected)
        self.detect_device_btn = ttk.Button(
            adb_status_row, text="Refresh", command=self._detect_adb_device, width=10,
        )
        self.detect_device_btn.pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(adb_status_row, text="?", command=self._show_adb_help, width=3).pack(side=tk.LEFT, padx=(5, 0))

        # Status sub-row — shows readiness / multi-device hints under the picker
        adb_status_row2 = ttk.Frame(self.universal_adb_frame)
        adb_status_row2.grid(row=1, column=0, sticky="w", pady=(3, 0))
        self.adb_device_status_var = tk.StringVar(value="No device detected")
        ttk.Label(adb_status_row2, textvariable=self.adb_device_status_var, foreground="gray").pack(side=tk.LEFT)

        # === CONTENT TABS (mode selector sits below the universal settings) ===
        # 'clam' is required on Windows for the tab background/foreground
        # colors below to actually render — the native theme silently
        # ignores TNotebook.Tab color overrides (font/padding still apply
        # under native, but color doesn't, which is why an earlier pass at
        # this only changed size, not color).
        tab_style = ttk.Style()
        tab_style.theme_use("clam")
        tab_style.configure("PowerAmp.TNotebook.Tab",
                            font=("Segoe UI", 9, "bold"),
                            padding=[12, 6],
                            background="#bdc3c7",
                            foreground=HEADER_COLOR)
        tab_style.map("PowerAmp.TNotebook.Tab",
                     background=[("selected", HEADER_COLOR)],
                     foreground=[("selected", "#ffffff")],
                     padding=[("selected", [16, 9])])

        self.content_notebook = ttk.Notebook(main, style="PowerAmp.TNotebook")
        self.content_notebook.grid(row=1, column=0, sticky="nsew")

        playlists_tab = ttk.Frame(self.content_notebook)
        self.content_notebook.add(playlists_tab, text="\U0001F3B5 Playlist Selection")
        playlists_tab.columnconfigure(0, weight=1)

        # === OPTIONS (Playlist-Selection-specific, before configuration) ===
        options_frame = ttk.LabelFrame(playlists_tab, text="Options")
        options_frame.grid(row=0, column=0, sticky="ew", padx=5, pady=5)

        # Conversion options
        conv_row = ttk.Frame(options_frame)
        conv_row.grid(row=0, column=0, sticky="w", padx=10, pady=5)

        self.convert_opus_var = tk.BooleanVar(value=True)
        self.convert_opus_checkbox = ttk.Checkbutton(conv_row, text="Convert all audio to Opus",
                                                     variable=self.convert_opus_var, command=self._on_convert_opus_changed)
        self.convert_opus_checkbox.pack(side=tk.LEFT)

        ttk.Label(conv_row, text="Quality:").pack(side=tk.LEFT, padx=(30, 8))
        self.bitrate_var = tk.StringVar(value="128k")
        self.quality_combo = ttk.Combobox(conv_row, textvariable=self.bitrate_var, state="readonly", width=22,
                                          values=["192 kbps (Transparent)", "160 kbps (Excellent)", "128 kbps (Recommended)", "96 kbps (Good)", "64 kbps (Efficient)"])
        self.quality_combo.pack(side=tk.LEFT)
        self.quality_combo.current(2)  # Default to 128 kbps
        self.quality_combo.bind("<<ComboboxSelected>>", self._on_quality_changed)

        skip_row = ttk.Frame(options_frame)
        skip_row.grid(row=1, column=0, sticky="w", padx=10, pady=5)

        self.skip_existing_var = tk.BooleanVar(value=True)
        self.skip_existing_checkbox = ttk.Checkbutton(skip_row, text="Skip existing files", variable=self.skip_existing_var)
        self.skip_existing_checkbox.pack(side=tk.LEFT)

        # === CONFIGURATION (file paths) ===
        config_frame = ttk.LabelFrame(playlists_tab, text="Configuration")
        config_frame.grid(row=1, column=0, sticky="ew", padx=5, pady=5)
        config_frame.columnconfigure(1, weight=1)

        current_row = 0

        # --- Source ---
        source_label = ttk.Label(config_frame, text="Source", font=("Arial", 9, "bold"))
        source_label.grid(row=current_row, column=0, columnspan=3, sticky="w", padx=10, pady=(10, 0))

        current_row += 1

        # iTunes XML path (source)
        ttk.Label(config_frame, text="iTunes XML:").grid(row=current_row, column=0, sticky="w", padx=10, pady=10)
        self.itunes_xml_var = tk.StringVar()
        self._itunes_autoload_after_id = None
        self._loaded_xml_path = None
        self._loaded_xml_mtime = None
        self.itunes_xml_var.trace_add('write', lambda *args: self._schedule_autoload_playlists())
        ttk.Entry(config_frame, textvariable=self.itunes_xml_var, width=50).grid(row=current_row, column=1, sticky="ew", padx=5, pady=10)
        ttk.Button(config_frame, text="Browse", command=self._browse_itunes_xml).grid(row=current_row, column=2, padx=5, pady=10)

        current_row += 1

        ttk.Separator(config_frame, orient="horizontal").grid(row=current_row, column=0, columnspan=3, sticky="ew", padx=10, pady=5)

        current_row += 1

        # --- Destination ---
        dest_label = ttk.Label(config_frame, text="Destination", font=("Arial", 9, "bold"))
        dest_label.grid(row=current_row, column=0, columnspan=3, sticky="w", padx=10, pady=(5, 0))

        current_row += 1

        # Local destination frame (hidden when ADB is selected)
        self.local_dest_frame = ttk.Frame(config_frame)
        self.local_dest_frame.grid(row=current_row, column=0, columnspan=3, sticky="ew")
        self.local_dest_frame.columnconfigure(1, weight=1)

        # Music destination folder
        self.music_dest_label = ttk.Label(self.local_dest_frame, text="Music Folder:")
        self.music_dest_label.grid(row=0, column=0, sticky="w", padx=10, pady=10)
        self.music_dest_var = tk.StringVar()
        self.music_dest_entry = ttk.Entry(self.local_dest_frame, textvariable=self.music_dest_var, width=50)
        self.music_dest_entry.grid(row=0, column=1, sticky="ew", padx=5, pady=10)
        self.music_dest_browse_btn = ttk.Button(self.local_dest_frame, text="Browse", command=self._browse_music_destination)
        self.music_dest_browse_btn.grid(row=0, column=2, padx=5, pady=10)

        # Playlist destination folder
        ttk.Label(self.local_dest_frame, text="Playlist Folder:").grid(row=1, column=0, sticky="w", padx=10, pady=10)
        self.dest_var = tk.StringVar()
        ttk.Entry(self.local_dest_frame, textvariable=self.dest_var, width=50).grid(row=1, column=1, sticky="ew", padx=5, pady=10)
        ttk.Button(self.local_dest_frame, text="Browse", command=self._browse_destination).grid(row=1, column=2, padx=5, pady=10)

        current_row += 1

        # ADB destination frame (initially hidden) — device picker itself now
        # lives in the universal Settings section above; this only holds the
        # Playlist-Selection-specific remote paths.
        self.adb_frame = ttk.LabelFrame(config_frame, text="Android (ADB) Paths")
        self.adb_frame.grid(row=current_row, column=0, columnspan=3, sticky="ew", padx=10, pady=10)
        self.adb_frame.columnconfigure(1, weight=1)
        self.adb_frame.grid_remove()  # Hidden by default

        # ADB Music path
        ttk.Label(self.adb_frame, text="Music path:").grid(row=0, column=0, sticky="w", padx=5, pady=3)
        self.adb_music_path_var = tk.StringVar(value="/storage/emulated/0/Music/")
        ttk.Entry(self.adb_frame, textvariable=self.adb_music_path_var).grid(row=0, column=1, columnspan=2, sticky="ew", padx=5, pady=3)

        # ADB Playlist path
        ttk.Label(self.adb_frame, text="Playlist path:").grid(row=1, column=0, sticky="w", padx=5, pady=3)
        self.adb_playlist_path_var = tk.StringVar(value="/storage/emulated/0/Music/Playlists/")
        ttk.Entry(self.adb_frame, textvariable=self.adb_playlist_path_var).grid(row=1, column=1, columnspan=2, sticky="ew", padx=5, pady=3)

        current_row += 1

        # Path mapping
        self.path_mapping_frame = ttk.LabelFrame(config_frame, text="Path Mapping")
        self.path_mapping_frame.grid(row=current_row, column=0, columnspan=3, sticky="ew", padx=10, pady=10)
        self.path_mapping_frame.columnconfigure(1, weight=1)

        map_row = ttk.Frame(self.path_mapping_frame)
        map_row.grid(row=0, column=0, columnspan=3, sticky="ew", padx=5, pady=5)

        self.source_prefix_var = tk.StringVar()
        ttk.Entry(map_row, textvariable=self.source_prefix_var, width=12).pack(side=tk.LEFT)
        ttk.Label(map_row, text="  \u2192  ").pack(side=tk.LEFT)
        self.android_prefix_var = tk.StringVar()
        ttk.Entry(map_row, textvariable=self.android_prefix_var, width=30).pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.relative_paths_var = tk.BooleanVar()
        ttk.Checkbutton(self.path_mapping_frame, text="Use relative paths only", variable=self.relative_paths_var).grid(
            row=1, column=0, columnspan=3, sticky="w", padx=5, pady=(0, 5))

        current_row += 1

        # === PLAYLIST SELECTION (Traktor style) ===
        playlist_frame = ttk.LabelFrame(config_frame, text="Playlist Selection")
        playlist_frame.grid(row=current_row, column=0, columnspan=3, sticky="nsew", padx=10, pady=10)
        playlist_frame.columnconfigure(0, weight=1)
        playlist_frame.rowconfigure(2, weight=1)

        # Selection mode
        mode_sel_frame = ttk.Frame(playlist_frame)
        mode_sel_frame.grid(row=0, column=0, sticky="ew", padx=5, pady=5)

        ttk.Label(mode_sel_frame, text="Selection Mode:").grid(row=0, column=0, sticky="w", padx=5)
        self.selection_mode = tk.StringVar(value="include")
        ttk.Radiobutton(mode_sel_frame, text="Include Selected", variable=self.selection_mode,
                        value="include", command=self._update_selection_summary).grid(row=0, column=1, padx=10)
        ttk.Radiobutton(mode_sel_frame, text="Exclude Selected", variable=self.selection_mode,
                        value="exclude", command=self._update_selection_summary).grid(row=0, column=2, padx=10)

        # Filter and stats
        filter_frame = ttk.Frame(playlist_frame)
        filter_frame.grid(row=1, column=0, sticky="ew", padx=5, pady=5)
        filter_frame.columnconfigure(1, weight=1)

        ttk.Label(filter_frame, text="Filter:").grid(row=0, column=0, sticky="w", padx=5)
        self.filter_var = tk.StringVar()
        self.filter_var.trace_add('write', self._filter_playlists)
        ttk.Entry(filter_frame, textvariable=self.filter_var).grid(row=0, column=1, sticky="ew", padx=5)

        self.selection_summary = tk.StringVar(value="No playlists loaded")
        ttk.Label(filter_frame, textvariable=self.selection_summary, font=("Arial", 9),
                  foreground="blue").grid(row=0, column=2, padx=10, sticky="e")

        # Treeview
        list_frame = ttk.Frame(playlist_frame)
        list_frame.grid(row=2, column=0, sticky="nsew", padx=5, pady=5)
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)

        self.playlist_tree = ttk.Treeview(list_frame, columns=("tracks", "type"), show="tree headings", height=10)
        self.playlist_tree.grid(row=0, column=0, sticky="nsew")

        self.playlist_tree.heading("#0", text="Playlist Name")
        self.playlist_tree.heading("tracks", text="Tracks")
        self.playlist_tree.heading("type", text="Type")
        self.playlist_tree.column("#0", width=300)
        self.playlist_tree.column("tracks", width=80, anchor="center")
        self.playlist_tree.column("type", width=100, anchor="center")

        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.playlist_tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.playlist_tree.config(yscrollcommand=scrollbar.set)
        self.playlist_tree.bind('<<TreeviewSelect>>', lambda e: self._update_selection_summary())

        # Presets frame
        preset_frame = ttk.Frame(playlist_frame)
        preset_frame.grid(row=3, column=0, sticky="ew", padx=5, pady=5)
        preset_frame.columnconfigure(1, weight=1)

        ttk.Label(preset_frame, text="Preset:").grid(row=0, column=0, sticky="w", padx=5)
        self.preset_var = tk.StringVar(value=self.config_manager.settings.active_preset)
        self.preset_combo = ttk.Combobox(preset_frame, textvariable=self.preset_var, state="readonly")
        self.preset_combo.grid(row=0, column=1, sticky="ew", padx=5)
        self.preset_combo.bind("<<ComboboxSelected>>", lambda e: self._load_preset())
        ttk.Button(preset_frame, text="Save As", command=self._save_preset_as).grid(row=0, column=2, padx=2)
        ttk.Button(preset_frame, text="Save", command=self._overwrite_preset).grid(row=0, column=3, padx=2)
        ttk.Button(preset_frame, text="Delete", command=self._delete_preset).grid(row=0, column=4, padx=2)
        self._refresh_preset_combo()

        # Selection buttons
        sel_btn_frame = ttk.Frame(playlist_frame)
        sel_btn_frame.grid(row=4, column=0, sticky="ew", pady=5)

        ttk.Button(sel_btn_frame, text="Select All", command=self._select_all_playlists).grid(row=0, column=0, padx=5)
        ttk.Button(sel_btn_frame, text="Clear All", command=self._clear_all_playlists).grid(row=0, column=1, padx=5)
        ttk.Button(sel_btn_frame, text="Auto Select", command=self._auto_select_playlists).grid(row=0, column=2, padx=5)
        ttk.Button(sel_btn_frame, text="Check Playlists", command=self._check_playlists).grid(row=0, column=3, padx=5)

        current_row += 1

        # === ACTION BUTTONS (Traktor style, inside config) ===
        main_btn_frame = ttk.Frame(config_frame)
        main_btn_frame.grid(row=current_row, column=0, columnspan=3, sticky="ew", pady=10)
        main_btn_frame.columnconfigure(1, weight=1)

        self.save_settings_btn = ttk.Button(main_btn_frame, text="Save Settings", command=self._save_settings, width=15)
        self.save_settings_btn.grid(row=0, column=0, padx=10)

        # Action buttons aligned together on the right
        action_btns = ttk.Frame(main_btn_frame)
        action_btns.grid(row=0, column=1, sticky="e", padx=10)

        self.sync_playlists_btn = make_button(action_btns, text="Sync Playlists", command=self._start_sync_playlists_only,
                                             width=15, bg="yellow", fg="black", font=('', 9, 'bold'))
        self.sync_playlists_btn.pack(side=tk.LEFT, padx=(0, 5))

        self.sync_btn = make_button(action_btns, text="Start Sync", command=self._start_sync,
                                    width=15, bg="green", fg="white", font=('', 9, 'bold'))
        self.sync_btn.pack(side=tk.LEFT, padx=(0, 5))

        self.cancel_btn = make_button(action_btns, text="Cancel", command=self._cancel_sync,
                                      width=15, bg="red", fg="white", font=('', 9, 'bold'),
                                      state=tk.DISABLED)
        self.cancel_btn.pack(side=tk.LEFT)

        # === AUDIOBOOKS TAB / PODCASTS TAB ===
        self._extra_dest_frames: List[Tuple[ttk.Frame, ttk.Frame]] = []
        audiobooks_tab = ttk.Frame(self.content_notebook)
        self.content_notebook.add(audiobooks_tab, text="\U0001F3A7 Audiobooks")
        self._create_extra_tab(audiobooks_tab, "audiobooks", "Audiobooks", "Audiobooks:",
                               "M:\\Audiobooks", "/storage/emulated/0/Audiobooks/")
        podcasts_tab = ttk.Frame(self.content_notebook)
        self.content_notebook.add(podcasts_tab, text="\U0001F399 Podcasts")
        self._create_extra_tab(podcasts_tab, "podcasts", "Podcasts", "Downloaded Podcasts:",
                               "M:\\Podcasts", "/storage/emulated/0/Podcasts/")

        # === RESULTS PANEL ===
        results_frame = ttk.LabelFrame(main, text="Sync Progress and Results")
        results_frame.grid(row=2, column=0, sticky="nsew", padx=5, pady=5)
        results_frame.columnconfigure(0, weight=1)
        results_frame.rowconfigure(0, weight=1)

        # Notebook with tabs
        self.results_notebook = ttk.Notebook(results_frame)
        self.results_notebook.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)

        # Library tab
        lib_tab = ttk.Frame(self.results_notebook)
        self.results_notebook.add(lib_tab, text="Library Info")
        lib_tab.columnconfigure(0, weight=1)
        lib_tab.rowconfigure(0, weight=1)

        self.analysis_text = tk.Text(lib_tab, wrap=tk.WORD, height=6, font=("Consolas", 9), bg="#fafafa")
        self.analysis_text.grid(row=0, column=0, sticky="nsew")
        lib_scroll = ttk.Scrollbar(lib_tab, orient="vertical", command=self.analysis_text.yview)
        lib_scroll.grid(row=0, column=1, sticky="ns")
        self.analysis_text.config(yscrollcommand=lib_scroll.set)

        # Sync log tab
        sync_tab = ttk.Frame(self.results_notebook)
        self.results_notebook.add(sync_tab, text="Sync Log")
        sync_tab.columnconfigure(0, weight=1)
        sync_tab.rowconfigure(0, weight=1)

        self.sync_text = tk.Text(sync_tab, wrap=tk.WORD, height=6, font=("Consolas", 9), bg="#fafafa")
        self.sync_text.grid(row=0, column=0, sticky="nsew")
        sync_scroll = ttk.Scrollbar(sync_tab, orient="vertical", command=self.sync_text.yview)
        sync_scroll.grid(row=0, column=1, sticky="ns")
        self.sync_text.config(yscrollcommand=sync_scroll.set)

        # === STATUS BAR ===
        self.status_var = tk.StringVar(value="Ready")
        self.status_bar = tk.Label(self.root, textvariable=self.status_var, bd=1,
                                   relief=tk.SUNKEN, anchor=tk.W)
        self.status_bar.grid(row=2, column=0, sticky="ew")


    def _create_extra_tab(self, parent: ttk.Frame, kind: str, label: str, source_label: str,
                          default_source: str, default_adb: str) -> None:
        """Build the Audiobooks or Podcasts tab (plain file copy, no Opus conversion).

        Creates self.<kind>_source_var, <kind>_dest_var, adb_<kind>_path_var, <kind>_skip_existing_var,
        <kind>_mirror_var, sync_<kind>_btn and <kind>_cancel_btn; the Local/ADB destination rows are kept in
        self._extra_dest_frames so the target switch can show the right one."""
        parent.columnconfigure(0, weight=1)
        LABEL_WIDTH = 20
        ENTRY_WIDTH = 50
        row = 0

        # --- Source ---
        source_frame = ttk.LabelFrame(parent, text="Source")
        source_frame.grid(row=row, column=0, sticky="ew", padx=5, pady=5)
        source_frame.columnconfigure(1, weight=1)
        ttk.Label(source_frame, text=source_label, width=LABEL_WIDTH, anchor="w").grid(
            row=0, column=0, sticky="w", padx=10, pady=10)
        source_var = tk.StringVar(value=default_source)
        setattr(self, f"{kind}_source_var", source_var)
        source_entry = ttk.Entry(source_frame, textvariable=source_var, width=ENTRY_WIDTH)
        source_entry.grid(row=0, column=1, sticky="ew", padx=5, pady=10)
        ttk.Button(source_frame, text="Browse",
                   command=lambda: self._browse_extra_folder(source_var, f"Select {label} Source Folder",
                                                             refresh=kind == "audiobooks")).grid(
            row=0, column=2, padx=(5, 10), pady=10)
        row += 1

        if kind == "audiobooks":
            for seq in ("<Return>", "<FocusOut>"):
                source_entry.bind(seq, lambda _e: self._refresh_audiobooks())
            self._create_audiobook_list(parent, row)
            row += 1

        # --- Destination (Local or ADB row, following the target picked in Settings) ---
        dest_frame = ttk.LabelFrame(parent, text="Destination")
        dest_frame.grid(row=row, column=0, sticky="ew", padx=5, pady=5)
        dest_frame.columnconfigure(0, weight=1)
        row += 1

        local_frame = ttk.Frame(dest_frame)
        local_frame.grid(row=0, column=0, sticky="ew")
        local_frame.columnconfigure(1, weight=1)
        ttk.Label(local_frame, text=f"{label} Folder:", width=LABEL_WIDTH, anchor="w").grid(
            row=0, column=0, sticky="w", padx=10, pady=10)
        dest_var = tk.StringVar()
        setattr(self, f"{kind}_dest_var", dest_var)
        ttk.Entry(local_frame, textvariable=dest_var, width=ENTRY_WIDTH).grid(
            row=0, column=1, sticky="ew", padx=5, pady=10)
        ttk.Button(local_frame, text="Browse",
                   command=lambda: self._browse_extra_folder(dest_var, f"Select {label} Destination Folder")).grid(
            row=0, column=2, padx=(5, 10), pady=10)

        adb_frame = ttk.Frame(dest_frame)
        adb_frame.grid(row=0, column=0, sticky="ew")
        adb_frame.columnconfigure(1, weight=1)
        adb_frame.grid_remove()
        ttk.Label(adb_frame, text="Path on phone:", width=LABEL_WIDTH, anchor="w").grid(
            row=0, column=0, sticky="w", padx=10, pady=10)
        adb_var = tk.StringVar(value=default_adb)
        setattr(self, f"adb_{kind}_path_var", adb_var)
        ttk.Entry(adb_frame, textvariable=adb_var, width=ENTRY_WIDTH).grid(
            row=0, column=1, sticky="ew", padx=(5, 10), pady=10)

        self._extra_dest_frames.append((local_frame, adb_frame))

        # --- Options ---
        opts_frame = ttk.LabelFrame(parent, text="Options")
        opts_frame.grid(row=row, column=0, sticky="ew", padx=5, pady=5)
        row += 1
        skip_var = tk.BooleanVar(value=True)
        mirror_var = tk.BooleanVar(value=False)
        setattr(self, f"{kind}_skip_existing_var", skip_var)
        setattr(self, f"{kind}_mirror_var", mirror_var)
        ttk.Checkbutton(opts_frame, text="Skip existing files", variable=skip_var).grid(
            row=0, column=0, sticky="w", padx=10, pady=5)
        mirror_text = ("Remove unticked books and files removed from source (mirror)" if kind == "audiobooks"
                       else "Delete files removed from source (mirror)")
        ttk.Checkbutton(opts_frame, text=mirror_text, variable=mirror_var).grid(
            row=0, column=1, sticky="w", padx=10, pady=5)

        # --- Actions ---
        action_frame = ttk.Frame(parent)
        action_frame.grid(row=row, column=0, sticky="ew", padx=5, pady=10)
        sync_btn = make_button(action_frame, text=f"Sync {label}",
                               command=self._start_sync_audiobooks if kind == "audiobooks"
                               else self._start_sync_podcasts,
                               width=18, bg="green", fg="white", font=('', 9, 'bold'))
        sync_btn.pack(side=tk.LEFT, padx=(0, 5))
        cancel_btn = make_button(action_frame, text="Cancel", command=self._cancel_sync,
                                 width=15, bg="red", fg="white", font=('', 9, 'bold'), state=tk.DISABLED)
        cancel_btn.pack(side=tk.LEFT)
        setattr(self, f"sync_{kind}_btn", sync_btn)
        setattr(self, f"{kind}_cancel_btn", cancel_btn)

    def _create_audiobook_list(self, parent: ttk.Frame, row: int) -> None:
        """Tickable list of the books found in the source; only ticked books are synced."""
        CHECKED, UNCHECKED = "☑", "☐"
        self._book_marks = (CHECKED, UNCHECKED)
        self.audiobooks: List[Audiobook] = []
        self.audiobook_checked: Dict[str, bool] = {}

        frame = ttk.LabelFrame(parent, text="Books to sync")
        frame.grid(row=row, column=0, sticky="nsew", padx=5, pady=5)
        frame.columnconfigure(0, weight=1)

        cols = ("check", "author", "book", "files", "size")
        self.audiobook_tree = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse", height=10)
        for col, text, width, anchor, stretch in (
                ("check", "", 36, tk.CENTER, False), ("author", "Author", 200, tk.W, True),
                ("book", "Book", 360, tk.W, True), ("files", "Files", 60, tk.E, False),
                ("size", "Size", 80, tk.E, False)):
            self.audiobook_tree.heading(col, text=text)
            self.audiobook_tree.column(col, width=width, anchor=anchor, stretch=stretch)
        self.audiobook_tree.tag_configure("off", foreground="gray")
        ys = ttk.Scrollbar(frame, orient="vertical", command=self.audiobook_tree.yview)
        self.audiobook_tree.configure(yscrollcommand=ys.set)
        self.audiobook_tree.grid(row=0, column=0, sticky="nsew", padx=(10, 0), pady=(8, 4))
        ys.grid(row=0, column=1, sticky="ns", padx=(0, 10), pady=(8, 4))
        self.audiobook_tree.bind("<Button-1>", self._on_audiobook_click)
        for key in ("<space>", "<Return>", "<KP_Enter>"):
            self.audiobook_tree.bind(key, self._on_audiobook_key)

        bar = ttk.Frame(frame)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 8))
        ttk.Button(bar, text="Tick all", command=lambda: self._set_all_audiobooks(True)).pack(side=tk.LEFT)
        ttk.Button(bar, text="Untick all", command=lambda: self._set_all_audiobooks(False)).pack(
            side=tk.LEFT, padx=6)
        ttk.Button(bar, text="Refresh", command=self._refresh_audiobooks).pack(side=tk.LEFT)
        self.audiobook_summary_var = tk.StringVar(value="")
        ttk.Label(bar, textvariable=self.audiobook_summary_var, foreground="gray").pack(side=tk.LEFT, padx=12)

    def _refresh_audiobooks(self) -> None:
        """Re-read the books in the source folder, keeping ticks the user already set."""
        source = self.audiobooks_source_var.get().strip()
        saved = self.config_manager.settings.audiobooks_selected
        saved_set = set(saved) if saved is not None else None
        self.audiobooks = find_audiobooks(source)
        checked: Dict[str, bool] = {}
        for book in self.audiobooks:
            if book.rel in self.audiobook_checked:
                checked[book.rel] = self.audiobook_checked[book.rel]
            else:
                # Never chosen before: everything syncs, as it did before books were selectable.
                # Once a choice is saved, a newly added book starts unticked.
                checked[book.rel] = saved_set is None or book.rel in saved_set
        self.audiobook_checked = checked

        tree = self.audiobook_tree
        tree.delete(*tree.get_children())
        for book in self.audiobooks:
            on = self.audiobook_checked[book.rel]
            tree.insert("", tk.END, iid=book.rel, tags=() if on else ("off",), values=(
                self._book_marks[0] if on else self._book_marks[1], book.author, book.title,
                len(book.files), format_size(book.size)))
        if not self.audiobooks:
            self.audiobook_summary_var.set("No books found in the source folder" if source else "")
        else:
            self._update_audiobook_summary()

    def _set_audiobook_checked(self, rel: str, value: bool, save: bool = True) -> None:
        if rel not in self.audiobook_checked:
            return
        self.audiobook_checked[rel] = value
        self.audiobook_tree.set(rel, "check", self._book_marks[0] if value else self._book_marks[1])
        self.audiobook_tree.item(rel, tags=() if value else ("off",))
        if save:
            self._save_audiobook_selection()

    def _on_audiobook_click(self, event) -> Optional[str]:
        rel = self.audiobook_tree.identify_row(event.y)
        if not rel or self.audiobook_tree.identify_region(event.x, event.y) != "cell":
            return None
        self.audiobook_tree.selection_set(rel)
        self.audiobook_tree.focus(rel)
        self._set_audiobook_checked(rel, not self.audiobook_checked.get(rel, False))
        return "break"

    def _on_audiobook_key(self, _event=None) -> str:
        rel = self.audiobook_tree.focus()
        if rel:
            self._set_audiobook_checked(rel, not self.audiobook_checked.get(rel, False))
        return "break"

    def _set_all_audiobooks(self, value: bool) -> None:
        for rel in list(self.audiobook_checked):
            self._set_audiobook_checked(rel, value, save=False)
        self._save_audiobook_selection()

    def _save_audiobook_selection(self) -> None:
        """Remember the ticks right away (separately from the Save Settings button)."""
        self.config_manager.settings.audiobooks_selected = sorted(
            rel for rel, on in self.audiobook_checked.items() if on)
        self.config_manager.save_settings()
        self._update_audiobook_summary()

    def _update_audiobook_summary(self) -> None:
        ticked = [b for b in self.audiobooks if self.audiobook_checked.get(b.rel)]
        self.audiobook_summary_var.set(
            f"{len(ticked)} of {len(self.audiobooks)} book(s) ticked · "
            f"{format_size(sum(b.size for b in ticked))}")

    def _browse_extra_folder(self, var: tk.StringVar, title: str, refresh: bool = False) -> None:
        directory = filedialog.askdirectory(title=title)
        if directory:
            var.set(directory)
            if refresh:
                self._refresh_audiobooks()

    def _on_quality_changed(self, event=None) -> None:
        """Handle quality combobox selection."""
        selection = self.quality_combo.get()
        # Map display text to internal value
        mapping = {
            "192 kbps (Transparent)": "192k",
            "160 kbps (Excellent)": "160k",
            "128 kbps (Recommended)": "128k",
            "96 kbps (Good)": "96k",
            "64 kbps (Efficient)": "64k"
        }
        self.bitrate_var.set(mapping.get(selection, "128k"))

    def _initialize_default_paths(self) -> None:
        """Initialize default paths from config or common locations."""
        settings = self.config_manager.settings

        # Try to find iTunes/MusicBee XML
        if settings.itunes_xml_path and os.path.exists(settings.itunes_xml_path):
            self.itunes_xml_var.set(settings.itunes_xml_path)
        else:
            possible_paths = [
                os.path.join(os.environ.get('USERPROFILE', ''), 'Music', 'iTunes', 'iTunes Music Library.xml'),
                os.path.join(os.environ.get('USERPROFILE', ''), 'Music', 'iTunes', 'iTunes Library.xml'),
                "M:\\iTunes Music Library.xml",
                "~/Music/iTunes/iTunes Music Library.xml",
            ]
            for path in possible_paths:
                expanded = os.path.expanduser(path)
                if os.path.exists(expanded):
                    self.itunes_xml_var.set(expanded)
                    break

        # Load other settings
        self.dest_var.set(settings.destination_path)
        self.music_dest_var.set(settings.music_destination_path)
        self.source_prefix_var.set(settings.source_music_prefix)
        self.android_prefix_var.set(settings.android_music_prefix)
        self.relative_paths_var.set(settings.use_relative_paths)

        # Load sync mode and Opus conversion settings
        self.sync_mode_var.set(settings.sync_mode)
        self.convert_opus_var.set(settings.convert_to_opus)
        self.skip_existing_var.set(settings.skip_existing)

        # Load ADB settings
        self.sync_target_var.set(settings.sync_target)
        self.adb_music_path_var.set(settings.adb_music_path)
        self.adb_playlist_path_var.set(settings.adb_playlist_path)
        # Seed the remembered device id — _detect_adb_device will reselect it
        # if the device is still attached (otherwise the user picks again).
        if settings.adb_device_id:
            self.adb_device_id = settings.adb_device_id

        # Set quality combobox based on saved bitrate
        bitrate_to_combo = {
            "192k": "192 kbps (Transparent)",
            "160k": "160 kbps (Excellent)",
            "128k": "128 kbps (Recommended)",
            "96k": "96 kbps (Good)",
            "64k": "64 kbps (Efficient)"
        }
        combo_value = bitrate_to_combo.get(settings.opus_bitrate, "128 kbps (Recommended)")
        self.quality_combo.set(combo_value)
        self.bitrate_var.set(settings.opus_bitrate)

        # Load Audiobooks/Podcasts settings
        self.audiobooks_source_var.set(settings.audiobooks_source_path or "M:\\Audiobooks")
        self.podcasts_source_var.set(settings.podcasts_source_path or "M:\\Podcasts")
        self.audiobooks_dest_var.set(settings.audiobooks_dest_path)
        self.podcasts_dest_var.set(settings.podcasts_dest_path)
        self.adb_audiobooks_path_var.set(settings.adb_audiobooks_path)
        self.adb_podcasts_path_var.set(settings.adb_podcasts_path)
        for kind in ("audiobooks", "podcasts"):
            skip = getattr(settings, f"{kind}_skip_existing")
            mirror = getattr(settings, f"{kind}_mirror")
            getattr(self, f"{kind}_skip_existing_var").set(settings.extras_skip_existing if skip is None else skip)
            getattr(self, f"{kind}_mirror_var").set(settings.extras_mirror if mirror is None else mirror)
        self._refresh_audiobooks()

        # Update UI state based on sync mode and target
        self._on_sync_mode_changed()
        self._on_sync_target_changed()

    def _browse_itunes_xml(self) -> None:
        """Browse for iTunes XML file."""
        filename = filedialog.askopenfilename(
            title="Select iTunes/MusicBee XML Library",
            filetypes=[("XML Files", "*.xml"), ("All Files", "*.*")]
        )
        if filename:
            self.itunes_xml_var.set(filename)

    def _schedule_autoload_playlists(self, delay=400) -> None:
        """Debounced auto-load of playlists when iTunes XML path changes."""
        if self._itunes_autoload_after_id is not None:
            try:
                self.root.after_cancel(self._itunes_autoload_after_id)
            except Exception:
                pass
        self._itunes_autoload_after_id = self.root.after(delay, self._auto_load_playlists)

    def _auto_load_playlists(self) -> None:
        self._itunes_autoload_after_id = None
        xml_path = self.itunes_xml_var.get()
        if not xml_path or not os.path.exists(xml_path):
            return
        if xml_path == self._loaded_xml_path:
            return
        self._load_playlists(silent=True)

    def _on_window_focus(self, event) -> None:
        # FocusIn fires for child widgets too — only react to the root window.
        if event.widget is not self.root:
            return
        self._check_xml_mtime()

    def _check_xml_mtime(self) -> None:
        """Reload playlists if the loaded iTunes XML changed on disk (e.g. iTunes rewrote it)."""
        xml_path = self._loaded_xml_path
        if not xml_path or not os.path.exists(xml_path):
            return
        try:
            current_mtime = os.path.getmtime(xml_path)
        except OSError:
            return
        if self._loaded_xml_mtime is not None and current_mtime != self._loaded_xml_mtime:
            self._loaded_xml_path = None  # force the dedup check to pass
            self._schedule_autoload_playlists(delay=0)

    def _browse_destination(self) -> None:
        """Browse for destination folder."""
        directory = filedialog.askdirectory(title="Select PowerAmp Playlists Folder")
        if directory:
            self.dest_var.set(directory)

    def _browse_music_destination(self) -> None:
        """Browse for music destination folder."""
        directory = filedialog.askdirectory(title="Select Music Destination Folder")
        if directory:
            self.music_dest_var.set(directory)

    def _on_sync_mode_changed(self) -> None:
        """Handle sync mode change - enable/disable music sync options."""
        playlists_only = self.sync_mode_var.get() == "playlists_only"
        is_adb = self.sync_target_var.get() == "adb"

        # Enable/disable music sync widgets (respecting both mode and target)
        state = "disabled" if playlists_only else "normal"
        combo_state = "disabled" if playlists_only else "readonly"

        # Local music folder is disabled in playlists_only mode or when using ADB
        local_music_state = "disabled" if (playlists_only or is_adb) else "normal"
        self.music_dest_entry.config(state=local_music_state)
        self.music_dest_browse_btn.config(state=local_music_state)

        self.convert_opus_checkbox.config(state=state)
        self.skip_existing_checkbox.config(state=state)
        self.quality_combo.config(state=combo_state)

    def _on_sync_target_changed(self) -> None:
        """Handle sync target change - show/hide local vs ADB settings."""
        is_adb = self.sync_target_var.get() == "adb"

        if is_adb:
            self.universal_adb_frame.grid()
            # Auto-populate the device picker when the panel becomes visible
            # so the user sees what's attached without clicking Refresh first.
            if not self._device_entries and not self.headless:
                self.root.after_idle(self._detect_adb_device)
        else:
            self.universal_adb_frame.grid_remove()

        if is_adb:
            self.local_dest_frame.grid_remove()
            self.adb_frame.grid()
        else:
            self.adb_frame.grid_remove()
            self.local_dest_frame.grid()

        for local_frame, adb_frame in self._extra_dest_frames:
            (local_frame.grid_remove if is_adb else local_frame.grid)()
            (adb_frame.grid if is_adb else adb_frame.grid_remove)()

        # Update sync mode UI state as well (local music folder depends on target)
        self._on_sync_mode_changed()

    def _device_label(self, dev_id: str, state: str, model: str) -> str:
        """Combobox label for one device entry."""
        if state != "device":
            return f"{dev_id}  —  {state}"
        if model and model != dev_id:
            return f"{model}  ({dev_id})"
        return dev_id

    def _detect_adb_device(self) -> None:
        """Refresh the device picker. Auto-selects when unambiguous."""
        self.adb_device_status_var.set("Detecting...")
        self.root.update_idletasks()

        # Re-check for ADB in case user just dropped platform-tools into place
        self._find_adb()

        if not self._check_adb():
            self.adb_device_status_var.set("ADB not found — add to tools/platform-tools/")
            self._set_device_choices([])
            self.analysis_text.delete(1.0, tk.END)
            self.analysis_text.insert(tk.END, "ADB not found!\n\n")
            self.analysis_text.insert(tk.END, "To enable ADB sync, download Android Platform Tools:\n")
            self.analysis_text.insert(tk.END, "https://developer.android.com/tools/releases/platform-tools\n\n")
            self.analysis_text.insert(tk.END, f"Extract to: {LOCAL_ADB_DIR}\n\n")
            self.analysis_text.insert(tk.END, "The folder should contain adb, fastboot, etc.\n")
            return

        devices = self._list_adb_devices()
        if not devices:
            self._set_device_choices([])
            self.adb_device_status_var.set("No device connected")
            return

        # Build dropdown entries — only query model for ready devices (fast path)
        entries: List[Tuple[str, str, str]] = []
        for dev_id, state in devices:
            model = self._get_adb_device_name(dev_id) if state == "device" else ""
            entries.append((dev_id, state, self._device_label(dev_id, state, model)))
        self._set_device_choices(entries)

        ready = [e for e in entries if e[1] == "device"]

        # Honor a previously chosen device if still present and ready
        chosen: Optional[Tuple[str, str, str]] = None
        if self.adb_device_id:
            for entry in ready:
                if entry[0] == self.adb_device_id:
                    chosen = entry
                    break

        if chosen is None and len(ready) == 1:
            chosen = ready[0]

        if chosen is not None:
            self._select_adb_device_entry(chosen, persist=False)
            logger.info(f"ADB device selected: {chosen[2]}")
        else:
            # Either multiple ready devices and no prior pick, or no ready
            # devices at all — force the user to choose explicitly.
            self.adb_device_id = None
            self.adb_device_name = ""
            self.adb_device_combo_var.set("")
            if len(ready) > 1:
                self.adb_device_status_var.set(
                    f"{len(ready)} devices ready — pick one from the dropdown"
                )
            else:
                bad = [e for e in entries if e[1] != "device"]
                hint = f" ({bad[0][1]})" if len(bad) == 1 else ""
                self.adb_device_status_var.set(
                    f"No ready device{hint} — check authorization on the phone"
                )

    def _set_device_choices(self, entries: List[Tuple[str, str, str]]) -> None:
        """Replace the combobox contents. entries is [(id, state, label)]."""
        self._device_entries = entries
        self.adb_device_combo["values"] = [e[2] for e in entries]
        if not entries:
            self.adb_device_combo_var.set("")

    def _select_adb_device_entry(
        self, entry: Tuple[str, str, str], persist: bool = True
    ) -> None:
        """Apply an entry from _device_entries as the active device."""
        dev_id, state, label = entry
        self.adb_device_combo_var.set(label)
        if state == "device":
            self.adb_device_id = dev_id
            self.adb_device_name = self._get_adb_device_name(dev_id)
            self.adb_device_status_var.set(f"Connected: {label}")
            if persist:
                # Quiet persistence — don't show the "Settings saved" popup
                try:
                    self.config_manager.update_settings(adb_device_id=dev_id)
                except Exception as e:
                    logger.warning(f"Could not persist ADB device id: {e}")
        else:
            self.adb_device_id = None
            self.adb_device_name = ""
            self.adb_device_status_var.set(f"Not ready ({state}) — check the phone")

    def _on_adb_device_selected(self, _event=None) -> None:
        """User picked an entry in the device dropdown."""
        label = self.adb_device_combo_var.get()
        for entry in getattr(self, "_device_entries", []):
            if entry[2] == label:
                self._select_adb_device_entry(entry, persist=True)
                return

    def _show_adb_help(self) -> None:
        """Show ADB setup instructions in a dialog."""
        help_text = """ADB Setup Instructions

1. ENABLE DEVELOPER OPTIONS
   - Go to Settings → About phone
   - Tap "Build number" 7 times
   - You'll see "You are now a developer!"

2. ENABLE USB DEBUGGING
   - Go to Settings → Developer options
   - Enable "USB debugging"

3. CONNECT YOUR PHONE
   - Connect via USB cable
   - On your phone, tap "Allow USB debugging"
   - Check "Always allow from this computer"

4. INSTALL ADB (if not already)
   - Download Android Platform Tools from:
     https://developer.android.com/tools/releases/platform-tools
   - Extract to: tools/platform-tools/ in this script's folder

5. CLICK "Detect Device"

TROUBLESHOOTING
- If "unauthorized": Check phone for USB debugging prompt
- If "offline": Reconnect USB or restart phone
- Try different USB cable (some only charge)
- Try different USB port (USB 2.0 often works better)
"""
        # Create a simple help dialog
        help_window = tk.Toplevel(self.root)
        help_window.title("ADB Setup Help")
        help_window.geometry("500x480")
        help_window.transient(self.root)

        text_widget = tk.Text(help_window, wrap=tk.WORD, padx=15, pady=15, font=("Consolas", 10))
        text_widget.pack(fill=tk.BOTH, expand=True)
        text_widget.insert(tk.END, help_text)
        text_widget.config(state=tk.DISABLED)

        ttk.Button(help_window, text="Close", command=help_window.destroy).pack(pady=10)

    def _on_convert_opus_changed(self) -> None:
        """Handle conversion checkbox change - check for FFmpeg."""
        if self.convert_opus_var.get():
            has_ffmpeg = self._check_ffmpeg()
            if not has_ffmpeg:
                messagebox.showwarning(
                    "FFmpeg Required",
                    "FFmpeg is required for audio conversion but was not found.\n\n"
                    "Install FFmpeg:\n"
                    "- Windows: https://ffmpeg.org/download.html\n"
                    "- Or use: winget install ffmpeg\n"
                    "- macOS: brew install ffmpeg\n\n"
                    "After installing, restart the application."
                )
                self.root.after(100, lambda: self.convert_opus_var.set(False))

    def _check_ffmpeg(self) -> bool:
        """Check if FFmpeg is available."""
        try:
            process_args = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "creationflags": subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            }
            subprocess.run(["ffmpeg", "-version"], **process_args, timeout=10)
            return True
        except (subprocess.SubprocessError, FileNotFoundError, OSError):
            return False

    def _check_ffmpeg_ui(self) -> None:
        """Check FFmpeg availability and show result in UI."""
        self.analysis_text.delete(1.0, tk.END)
        self.analysis_text.insert(tk.END, "Checking FFmpeg installation...\n\n")
        self.root.update_idletasks()

        try:
            process_args = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "creationflags": subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            }
            result = subprocess.run(["ffmpeg", "-version"], **process_args, timeout=10)
            output = result.stdout.decode('utf-8', errors='replace')

            # Extract version info
            version_line = output.split('\n')[0] if output else "Unknown version"
            self.analysis_text.insert(tk.END, f"FFmpeg found: {version_line}\n")
            self.ffmpeg_status_var.set("FFmpeg OK")
            logger.info(f"FFmpeg available: {version_line}")

        except FileNotFoundError:
            self.analysis_text.insert(tk.END, "FFmpeg NOT FOUND!\n\n")
            self.analysis_text.insert(tk.END, "Install FFmpeg:\n")
            self.analysis_text.insert(tk.END, "- Windows: https://ffmpeg.org/download.html\n")
            self.analysis_text.insert(tk.END, "- Or use: winget install ffmpeg\n")
            self.analysis_text.insert(tk.END, "- macOS: brew install ffmpeg\n")
            self.analysis_text.insert(tk.END, "- Linux: apt install ffmpeg\n")
            self.ffmpeg_status_var.set("FFmpeg NOT FOUND")
            self.convert_opus_var.set(False)

        except Exception as e:
            self.analysis_text.insert(tk.END, f"Error checking FFmpeg: {e}\n")
            self.ffmpeg_status_var.set("Error")

    def _save_settings(self) -> None:
        """Save current UI settings to config (button handler - shows a confirmation)."""
        self._save_settings_silent()
        self.status_var.set("Settings saved")
        messagebox.showinfo("Settings Saved", "Configuration saved successfully!")

    def _save_settings_silent(self) -> None:
        """Save current UI settings to config. Also after each sync in the window: one click in the hub
        does it again with these."""
        selected = [
            self.playlist_tree.item(item, "text")
            for item in self.playlist_tree.selection()
        ]

        self.config_manager.update_settings(
            itunes_xml_path=self.itunes_xml_var.get(),
            destination_path=self.dest_var.get(),
            music_destination_path=self.music_dest_var.get(),
            source_music_prefix=self.source_prefix_var.get(),
            android_music_prefix=self.android_prefix_var.get(),
            use_relative_paths=self.relative_paths_var.get(),
            selected_playlists=selected,
            sync_mode=self.sync_mode_var.get(),
            convert_to_opus=self.convert_opus_var.get(),
            skip_existing=self.skip_existing_var.get(),
            opus_bitrate=self.bitrate_var.get(),
            # ADB settings
            sync_target=self.sync_target_var.get(),
            adb_music_path=self.adb_music_path_var.get(),
            adb_playlist_path=self.adb_playlist_path_var.get(),
            adb_device_id=self.adb_device_id or "",
            # Preset state (presets dict already mutated in place; explicit for clarity)
            playlist_presets=self.config_manager.settings.playlist_presets,
            active_preset=self.preset_var.get(),
            # Audiobooks/Podcasts settings
            audiobooks_source_path=self.audiobooks_source_var.get(),
            podcasts_source_path=self.podcasts_source_var.get(),
            audiobooks_dest_path=self.audiobooks_dest_var.get(),
            podcasts_dest_path=self.podcasts_dest_var.get(),
            adb_audiobooks_path=self.adb_audiobooks_path_var.get(),
            adb_podcasts_path=self.adb_podcasts_path_var.get(),
            audiobooks_skip_existing=self.audiobooks_skip_existing_var.get(),
            audiobooks_mirror=self.audiobooks_mirror_var.get(),
            podcasts_skip_existing=self.podcasts_skip_existing_var.get(),
            podcasts_mirror=self.podcasts_mirror_var.get(),
            audiobooks_selected=(sorted(rel for rel, on in self.audiobook_checked.items() if on)
                                 if self.audiobooks else self.config_manager.settings.audiobooks_selected),
        )

    def _load_playlists(self, silent: bool = False) -> None:
        """Load playlists from iTunes XML into the treeview.

        silent=True suppresses error popups (used by the path-change auto-loader).
        """
        xml_path = self.itunes_xml_var.get()
        if not xml_path or not os.path.exists(xml_path):
            if not silent:
                messagebox.showerror("Error", "Please select a valid iTunes/MusicBee XML file first!")
            return

        self.status_var.set("Loading playlists...")
        self.analysis_text.delete(1.0, tk.END)

        # Clear existing data
        for item in self.playlist_tree.get_children():
            self.playlist_tree.delete(item)
        self.all_playlists = []
        self.playlist_data = {}
        self.tracks_dict = {}

        try:
            # Parse the XML file
            self.analysis_text.insert(tk.END, f"Loading: {xml_path}\n\n")
            self.root.update_idletasks()

            with open(xml_path, 'r', encoding='utf-8') as f:
                xml_content = f.read()
                self.itunes_root = ET.fromstring(xml_content)

            library_dict = next((child for child in self.itunes_root if child.tag == 'dict'), None)
            if library_dict is None:
                if not silent:
                    messagebox.showerror("Error", "Invalid iTunes XML format!")
                return

            # First, build tracks dictionary for track lookups
            self._build_tracks_dict(library_dict)

            # Find playlists
            playlists_element = None
            for i in range(len(library_dict)):
                if library_dict[i].tag == 'key' and library_dict[i].text == 'Playlists':
                    if i + 1 < len(library_dict) and library_dict[i + 1].tag == 'array':
                        playlists_element = library_dict[i + 1]
                    break

            if playlists_element is not None:
                auto_generated = {
                    "Library", "Music", "Liked Songs", "Recently Added",
                    "Top 100 Most Played", "Recently Played", "My Top Rated",
                    "Downloaded", "Audiobooks", "Podcasts", "Movies", "TV Shows"
                }

                for playlist_dict in playlists_element:
                    if playlist_dict.tag == 'dict':
                        playlist_name = None
                        playlist_id = None
                        track_count = 0
                        track_ids = []
                        is_smart = False
                        is_master = False
                        is_folder = False

                        # Extract playlist information
                        for i in range(0, len(playlist_dict), 2):
                            if i + 1 < len(playlist_dict) and playlist_dict[i].tag == 'key':
                                key = playlist_dict[i].text
                                value_element = playlist_dict[i + 1]

                                if key == 'Name':
                                    playlist_name = value_element.text
                                elif key == 'Playlist ID':
                                    playlist_id = value_element.text
                                elif key == 'Playlist Items' and value_element.tag == 'array':
                                    track_count = len(value_element)
                                    # Extract track IDs
                                    for item in value_element:
                                        if item.tag == 'dict':
                                            for j in range(0, len(item), 2):
                                                if j + 1 < len(item) and item[j].tag == 'key' and item[j].text == 'Track ID':
                                                    if item[j + 1].text:
                                                        track_ids.append(item[j + 1].text)
                                elif key == 'Smart Info':
                                    is_smart = True
                                elif key == 'Master':
                                    is_master = True
                                elif key == 'Folder':
                                    is_folder = True

                        if playlist_name and not is_folder:
                            # Determine playlist type
                            if is_master:
                                playlist_type = "Master"
                            elif playlist_name in auto_generated or playlist_name.startswith("Top 25 "):
                                playlist_type = "System"
                            elif is_smart:
                                playlist_type = "Smart"
                            else:
                                playlist_type = "User"

                            self.all_playlists.append(playlist_name)
                            self.playlist_data[playlist_name] = {
                                'id': playlist_id,
                                'track_count': track_count,
                                'track_ids': track_ids,
                                'type': playlist_type,
                                'is_smart': is_smart,
                                'is_master': is_master
                            }

                            # Add to treeview
                            self.playlist_tree.insert(
                                "", "end",
                                text=playlist_name,
                                values=(track_count, playlist_type)
                            )

                self.analysis_text.insert(tk.END, f"Found {len(self.all_playlists)} playlists\n")
                self.analysis_text.insert(tk.END, f"Total tracks in library: {len(self.tracks_dict)}\n\n")

                # Show breakdown by type
                type_counts = {}
                for data in self.playlist_data.values():
                    t = data['type']
                    type_counts[t] = type_counts.get(t, 0) + 1

                self.analysis_text.insert(tk.END, "Playlist types:\n")
                for t, count in sorted(type_counts.items()):
                    self.analysis_text.insert(tk.END, f"  {t}: {count}\n")

                self.status_var.set(f"Loaded {len(self.all_playlists)} playlists")
                self._loaded_xml_path = xml_path
                try:
                    self._loaded_xml_mtime = os.path.getmtime(xml_path)
                except OSError:
                    self._loaded_xml_mtime = None

                active = self.preset_var.get()
                if active and active != DEFAULT_PRESET_NAME and active in self.config_manager.settings.playlist_presets:
                    self._load_preset()
                else:
                    self._auto_select_playlists()
                self._filter_playlists()

            else:
                if not silent:
                    messagebox.showerror("Error", "No playlists found in XML!")

        except Exception as e:
            if not silent:
                messagebox.showerror("Error", f"Failed to load playlists: {str(e)}")
            self.status_var.set("Error loading playlists")
            logger.error(f"Error loading playlists: {e}")

    def _filter_playlists(self, *args) -> None:
        """Filter displayed playlists based on search term."""
        filter_text = self.filter_var.get().lower()

        # Store current selections
        selected_playlists = set()
        for item in self.playlist_tree.selection():
            playlist_name = self.playlist_tree.item(item, "text")
            selected_playlists.add(playlist_name)

        # Clear and repopulate treeview
        for item in self.playlist_tree.get_children():
            self.playlist_tree.delete(item)

        for playlist_name in self.all_playlists:
            if not filter_text or filter_text in playlist_name.lower():
                playlist_info = self.playlist_data.get(playlist_name, {})
                track_count = playlist_info.get('track_count', 0)
                playlist_type = playlist_info.get('type', 'User')

                item_id = self.playlist_tree.insert(
                    "", "end",
                    text=playlist_name,
                    values=(track_count, playlist_type)
                )

                # Restore selection
                if playlist_name in selected_playlists:
                    self.playlist_tree.selection_add(item_id)

        self._update_selection_summary()

    def _update_selection_summary(self) -> None:
        """Update the selection summary text."""
        if not self.all_playlists:
            self.selection_summary.set("No playlists loaded")
            return

        selected_items = self.playlist_tree.selection()
        total_playlists = len(self.all_playlists)
        selected_count = len(selected_items)

        # Calculate total tracks
        playlists_to_process = self._get_selected_playlists()
        total_tracks = sum(
            self.playlist_data.get(name, {}).get('track_count', 0)
            for name in playlists_to_process
        )

        if self.selection_mode.get() == "include":
            if selected_count == 0:
                self.selection_summary.set(f"No playlists selected (0/{total_playlists})")
            else:
                self.selection_summary.set(
                    f"Will sync {selected_count}/{total_playlists} playlists ({total_tracks} total tracks)"
                )
        else:  # exclude mode
            processed_count = total_playlists - selected_count
            if selected_count == 0:
                self.selection_summary.set(
                    f"Will sync all {total_playlists} playlists ({total_tracks} total tracks)"
                )
            else:
                self.selection_summary.set(
                    f"Will sync {processed_count}/{total_playlists} playlists (excluding {selected_count})"
                )

        # Update sync button state
        if hasattr(self, 'sync_btn'):
            if self.selection_mode.get() == "include" and selected_count == 0:
                self.sync_btn.config(state=tk.DISABLED)
                self.sync_playlists_btn.config(state=tk.DISABLED)
            else:
                self.sync_btn.config(state=tk.NORMAL)
                self.sync_playlists_btn.config(state=tk.NORMAL)

    def _get_selected_playlists(self) -> List[str]:
        """Get the list of playlists that should be processed."""
        selected_items = self.playlist_tree.selection()
        selected_playlists = [
            self.playlist_tree.item(item, "text")
            for item in selected_items
        ]

        if self.selection_mode.get() == "include":
            return selected_playlists
        else:
            # Exclude mode - return all except selected
            all_visible = [
                self.playlist_tree.item(item, "text")
                for item in self.playlist_tree.get_children()
            ]
            return [p for p in all_visible if p not in selected_playlists]

    def _select_all_playlists(self) -> None:
        """Select all visible playlists."""
        items = self.playlist_tree.get_children()
        self.playlist_tree.selection_set(items)
        self._update_selection_summary()

    def _clear_all_playlists(self) -> None:
        """Clear all playlist selections."""
        self.playlist_tree.selection_remove(self.playlist_tree.selection())
        self._update_selection_summary()

    def _auto_select_playlists(self) -> None:
        """Auto-select playlists (those starting with numbers 1-9)."""
        self._clear_all_playlists()

        for item in self.playlist_tree.get_children():
            playlist_name = self.playlist_tree.item(item, "text")

            # Only select playlists that start with a digit 1-9
            if playlist_name and len(playlist_name) > 0:
                first_char = playlist_name[0]
                if first_char.isdigit() and first_char != '0':
                    self.playlist_tree.selection_add(item)

        self._update_selection_summary()

    # ------------------------------------------------------------------
    # Playlist presets
    # ------------------------------------------------------------------

    def _refresh_preset_combo(self, select: Optional[str] = None) -> None:
        """Refresh the preset dropdown values from settings."""
        if not hasattr(self, "preset_combo"):
            return
        names = [DEFAULT_PRESET_NAME] + sorted(self.config_manager.settings.playlist_presets.keys())
        self.preset_combo["values"] = names
        if select and select in names:
            self.preset_var.set(select)
        elif self.preset_var.get() not in names:
            self.preset_var.set(DEFAULT_PRESET_NAME)

    def _apply_selection(self, playlists: List[str], mode: str) -> None:
        """Apply a (playlists, mode) selection to the tree, logging missing names."""
        self.selection_mode.set(mode if mode in ("include", "exclude") else "include")
        self._clear_all_playlists()

        wanted = set(playlists)
        found = set()
        for item in self.playlist_tree.get_children():
            name = self.playlist_tree.item(item, "text")
            if name in wanted:
                self.playlist_tree.selection_add(item)
                found.add(name)

        missing = sorted(wanted - found)
        if missing and hasattr(self, "sync_text"):
            self._append_sync_text(
                f"Preset: skipped {len(missing)} playlist(s) not in current XML: {', '.join(missing)}\n"
            )
        self._update_selection_summary()

    def _load_preset(self) -> None:
        """Load the currently selected preset into the playlist tree."""
        name = self.preset_var.get()
        if not name:
            return

        if not self.all_playlists:
            messagebox.showinfo("Load Preset", "Load playlists first, then apply the preset.")
            return

        if name == DEFAULT_PRESET_NAME:
            self._auto_select_playlists()
            self.status_var.set(f"Applied preset: {name}")
            return

        preset = self.config_manager.settings.playlist_presets.get(name)
        if not preset:
            messagebox.showerror("Load Preset", f"Preset '{name}' not found.")
            self._refresh_preset_combo()
            return

        self._apply_selection(preset.get("playlists", []), preset.get("mode", "include"))
        self.status_var.set(f"Applied preset: {name}")

    def _capture_current_selection(self) -> Dict[str, Any]:
        """Capture the current tree selection + mode as a preset payload."""
        selected = [
            self.playlist_tree.item(item, "text")
            for item in self.playlist_tree.selection()
        ]
        return {"playlists": selected, "mode": self.selection_mode.get()}

    def _save_preset_as(self) -> None:
        """Prompt for a name and save the current selection as a new preset."""
        from tkinter import simpledialog
        name = simpledialog.askstring("Save Preset", "Preset name:", parent=self.root)
        if not name:
            return
        name = name.strip()
        if not name:
            return
        if name == DEFAULT_PRESET_NAME:
            messagebox.showerror("Save Preset", f"'{DEFAULT_PRESET_NAME}' is reserved.")
            return

        presets = self.config_manager.settings.playlist_presets
        if name in presets:
            if not messagebox.askyesno("Save Preset", f"Preset '{name}' exists. Overwrite?"):
                return

        presets[name] = self._capture_current_selection()
        self.config_manager.save_settings()
        self._refresh_preset_combo(select=name)
        self.status_var.set(f"Saved preset: {name}")

    def _overwrite_preset(self) -> None:
        """Save the current selection into the currently selected user preset."""
        name = self.preset_var.get()
        if not name or name == DEFAULT_PRESET_NAME:
            messagebox.showinfo("Save Preset", "Select a saved preset to save into, or use Save As to create a new one.")
            return

        presets = self.config_manager.settings.playlist_presets
        if name not in presets:
            messagebox.showerror("Save Preset", f"Preset '{name}' not found.")
            self._refresh_preset_combo()
            return

        if not messagebox.askyesno("Save Preset", f"Save current selection into '{name}'?"):
            return

        presets[name] = self._capture_current_selection()
        self.config_manager.save_settings()
        self.status_var.set(f"Saved preset: {name}")

    def _delete_preset(self) -> None:
        """Delete the currently selected user preset."""
        name = self.preset_var.get()
        if not name or name == DEFAULT_PRESET_NAME:
            messagebox.showinfo("Delete Preset", f"'{DEFAULT_PRESET_NAME}' is built-in and cannot be deleted.")
            return

        presets = self.config_manager.settings.playlist_presets
        if name not in presets:
            self._refresh_preset_combo()
            return

        if not messagebox.askyesno("Delete Preset", f"Delete preset '{name}'?"):
            return

        del presets[name]
        self.config_manager.save_settings()
        self._refresh_preset_combo()
        self.status_var.set(f"Deleted preset: {name}")

    def _preview_selection(self) -> None:
        """Show a preview of what will be synced."""
        selected_playlists = self._get_selected_playlists()

        if not selected_playlists:
            messagebox.showwarning("No Selection", "No playlists are selected for sync!")
            return

        # Create preview window
        preview_window = tk.Toplevel(self.root)
        preview_window.title("Sync Preview")
        preview_window.geometry("550x450")
        preview_window.transient(self.root)

        # Create text widget with scrollbar
        text_frame = ttk.Frame(preview_window)
        text_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        preview_text = tk.Text(text_frame, wrap=tk.WORD)
        preview_scroll = ttk.Scrollbar(text_frame, orient="vertical", command=preview_text.yview)
        preview_text.config(yscrollcommand=preview_scroll.set)

        preview_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        preview_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        # Populate preview
        preview_text.insert(tk.END, f"Sync Preview - {len(selected_playlists)} playlists selected\n")
        preview_text.insert(tk.END, "=" * 50 + "\n\n")

        preview_text.insert(tk.END, f"Destination: {self.dest_var.get()}\n")
        preview_text.insert(tk.END, f"Path mapping: {self.source_prefix_var.get()} → {self.android_prefix_var.get()}\n\n")

        total_tracks = 0
        for playlist_name in selected_playlists:
            playlist_info = self.playlist_data.get(playlist_name, {})
            track_count = playlist_info.get('track_count', 0)
            playlist_type = playlist_info.get('type', 'Unknown')

            preview_text.insert(tk.END, f"• {playlist_name}\n")
            preview_text.insert(tk.END, f"  Type: {playlist_type}, Tracks: {track_count}\n")
            preview_text.insert(tk.END, f"  Output: {playlist_name}.m3u\n\n")
            total_tracks += track_count

        preview_text.insert(tk.END, f"\nTotal tracks across all playlists: {total_tracks}\n")
        preview_text.insert(tk.END, "(Note: Duplicate tracks will appear in each playlist)")

        preview_text.config(state=tk.DISABLED)

        # Close button
        ttk.Button(preview_window, text="Close", command=preview_window.destroy).pack(pady=10)

    def _get_dest_file_path(self, source_path: str, convert_to_opus: bool) -> str:
        """Calculate destination path for a source file."""
        music_dest = self.music_dest_var.get().strip()
        relative_path = self._get_relative_path(source_path)

        # Change extension if converting
        if convert_to_opus:
            file_ext = os.path.splitext(relative_path)[1].lower()
            if file_ext in CONVERTIBLE_EXTENSIONS:
                relative_path = os.path.splitext(relative_path)[0] + '.opus'

        return os.path.join(music_dest, relative_path)

    def _folder_images(self, source_path: str) -> List[str]:
        """The images next to a song, those named like a cover first."""
        source_dir = os.path.dirname(source_path)
        try:
            images = sorted(f for f in os.listdir(source_dir) if f.lower().endswith(IMAGE_EXTENSIONS))
        except OSError:
            return []
        images.sort(key=lambda f: os.path.splitext(f)[0].lower() not in COVER_NAMES)
        return [os.path.join(source_dir, f) for f in images]

    def _source_has_embedded_art(self, source_path: str) -> bool:
        """Check if the source file has embedded cover art."""
        try:
            process_args = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "creationflags": subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            }
            # Use ffprobe to check for video/image streams (cover art)
            result = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
                 "stream=codec_type", "-of", "csv=p=0", source_path],
                **process_args, timeout=30
            )
            # If there's output, there's a video/image stream (cover art)
            return bool(result.stdout.decode('utf-8', errors='replace').strip())
        except Exception:
            return False

    def _write_cover(self, source: str, dest_cover_path: str) -> bool:
        """Write the picture of an image or audio file as a JPEG that PowerAmp shows: it skips large ones."""
        try:
            # An image is piped: by its path, ffmpeg takes a % for a numbered series, and believes a wrong extension.
            image = Path(source).read_bytes() if source.lower().endswith(IMAGE_EXTENSIONS) else None
            if image and image.startswith(b"\xff\xd8\xff") and len(image) <= COVER_MAX_BYTES:
                Path(dest_cover_path).write_bytes(image)        # a JPEG that is fine as it is, also without ffmpeg
                return True
            cmd = [
                "ffmpeg", "-y", "-i", source if image is None else "pipe:0",
                "-map", "0:v:0", "-frames:v", "1",
                "-vf", f"scale='min({COVER_PIXELS},iw)':'min({COVER_PIXELS},ih)':force_original_aspect_ratio=decrease",
                "-c:v", "mjpeg", "-pix_fmt", "yuvj420p", "-q:v", "3",
                "-f", "image2", "-update", "1",     # -update: a % in the path is just a %
                dest_cover_path
            ]
            process_args = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "creationflags": subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            }
            result = subprocess.run(cmd, input=image, **process_args, timeout=60)
            if result.returncode == 0 and os.path.getsize(dest_cover_path) > 100:
                return True
            logger.warning(f"No cover from {source}: {result.stderr.decode('utf-8', errors='replace')[-300:]}")
        except (subprocess.SubprocessError, OSError) as e:
            logger.error(f"Error making a cover from {source}: {e}")
        return False

    def _make_cover(self, source_path: str, dest_cover_path: str) -> bool:
        """Write the cover of the album a song is in. Tries an image named like a cover, the picture in
        this song, the one in another song of the folder, then any other image. One that can't be read is passed over."""
        images = self._folder_images(source_path)
        named = [f for f in images if os.path.splitext(os.path.basename(f))[0].lower() in COVER_NAMES]
        if any(self._write_cover(image, dest_cover_path) for image in named):
            return True
        source_dir = os.path.dirname(source_path)
        songs = [source_path]
        try:
            songs += [os.path.join(source_dir, f) for f in sorted(os.listdir(source_dir))
                      if f.lower().endswith(tuple(VALID_EXTENSIONS)) and f != os.path.basename(source_path)]
        except OSError:
            pass
        if any(self._source_has_embedded_art(song) and self._write_cover(song, dest_cover_path) for song in songs):
            return True
        return any(self._write_cover(image, dest_cover_path) for image in images if image not in named)

    def _ensure_cover_art(self, source_path: str, dest_dir: str, processed_dirs: set) -> bool:
        """Put a cover.jpg in a local destination folder, unless it has a cover that PowerAmp shows.

        Once per folder per sync (processed_dirs). True when one was added."""
        if dest_dir in processed_dirs:
            return False
        processed_dirs.add(dest_dir)

        for name in self.COVERS:
            existing = os.path.join(dest_dir, name)
            if os.path.exists(existing) and os.path.getsize(existing) <= COVER_MAX_BYTES:
                return False

        os.makedirs(dest_dir, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            cover = os.path.join(tmp, "cover.jpg")
            if self._make_cover(source_path, cover):
                return self._copy_file(cover, os.path.join(dest_dir, "cover.jpg"))
        self._append_sync_text(f"No cover found: {os.path.dirname(source_path)}\n")
        return False

    def _ensure_cover_art_adb(self, source_path: str, dest_dir: str, relative_dest_key: str,
                               existing_set: set, processed_dirs: set, too_large: set) -> bool:
        """The same on the phone. existing_set is what is there, too_large the covers PowerAmp skips, both from _any_case().

        Also called when the song itself was skipped as already there: a cover that failed once, or
        that an earlier version pushed too large, would otherwise never be put right.
        """
        if dest_dir in processed_dirs:
            return False
        processed_dirs.add(dest_dir)

        cover_rel = (os.path.dirname(relative_dest_key) + '/cover.jpg').lstrip('/').lower()
        if cover_rel in existing_set and cover_rel not in too_large:
            return False

        with tempfile.TemporaryDirectory() as tmp:
            cover = os.path.join(tmp, "cover.jpg")
            if self._make_cover(source_path, cover):
                success, error = self._adb_push(cover, dest_dir + '/cover.jpg')
                self._append_sync_text(f"Cover added: {cover_rel}\n" if success else f"Cover not pushed: {cover_rel}: {error}\n")
                return success
        self._append_sync_text(f"No cover found: {os.path.dirname(source_path)}\n")
        return False

    def _convert_to_opus(self, source_path: str, dest_path: str) -> bool:
        """Convert an audio file to Opus using FFmpeg, preserving metadata."""
        try:
            # Ensure destination directory exists
            os.makedirs(os.path.dirname(dest_path), exist_ok=True)

            # Build FFmpeg command based on bitrate setting
            bitrate = self.bitrate or self.bitrate_var.get()

            # Build the FFmpeg command for Opus encoding
            # Opus uses VBR by default and the bitrate is a target
            cmd = [
                "ffmpeg", "-y", "-i", source_path,
                "-c:a", "libopus",
                "-b:a", bitrate,
                "-vbr", "on",           # Enable VBR for better quality
                "-compression_level", "10",  # Max compression effort
                "-application", "audio",     # Optimize for music (not speech)
                "-vn",                  # No video output (Opus doesn't support embedded art)
                "-map_metadata", "0",   # Copy metadata from source
                dest_path
            ]

            process_args = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "creationflags": subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            }

            result = subprocess.run(cmd, **process_args, timeout=300)

            if result.returncode == 0 and os.path.exists(dest_path):
                return True
            else:
                logger.error(f"FFmpeg conversion failed for {source_path}: {result.stderr.decode('utf-8', errors='replace')}")
                return False

        except subprocess.TimeoutExpired:
            logger.error(f"FFmpeg timeout converting {source_path}")
            return False
        except Exception as e:
            logger.error(f"Error converting {source_path}: {e}")
            return False

    def _copy_file(self, source_path: str, dest_path: str) -> bool:
        """Copy a file to destination."""
        try:
            os.makedirs(os.path.dirname(dest_path), exist_ok=True)
            shutil.copy2(source_path, dest_path)
            return True
        except Exception as e:
            logger.error(f"Error copying {source_path}: {e}")
            return False

    def _ask_about_removing(self, extra: List[str], existing: int, where: str) -> Optional[bool]:
        """When it is a lot. True: remove them, False: sync and leave them there, None: don't sync."""
        examples = "\n".join(f"    {f}" for f in sorted(extra)[:5]) + ("\n    ..." if len(extra) > 5 else "")
        return messagebox.askyesnocancel(
            "Remove This Many?",
            f"{self._in_words(extra)} of the {existing} files {where} are in none of the chosen playlists:\n\n{examples}\n\n"
            "That is more than usual. Were all your playlists chosen, and is the music folder right?\n\n"
            "Yes: sync, and remove them\nNo: sync, and leave them there\nCancel: do nothing", icon="warning", default="no")

    def _music_folder(self) -> str:
        return self.source_prefix_var.get()

    def _apply_opus_extension(self, path: str) -> str:
        """Swap a convertible-audio extension for .opus, when opus conversion
        is enabled - mirrors the rename Phase 1 applies via relative_path_converted.

        Needed here too: this path can be written into a playlist without ever
        going through Phase 1 in the same run (e.g. "Sync Playlists" only, or
        any track path_mapping didn't cover), and PowerAmp will only find a
        file that has actually been converted, not the original filename.
        """
        if not self.convert_opus_var.get():
            return path
        ext = os.path.splitext(path)[1].lower()
        if ext in CONVERTIBLE_EXTENSIONS:
            return os.path.splitext(path)[0] + '.opus'
        return path

    def _translate_path(self, windows_path: str) -> str:
        """Translate a Windows path to an Android-compatible path."""
        path = windows_path.strip()

        # Normalize path separators
        path = path.replace('\\', '/')

        if self.relative_paths_var.get():
            # Return just the filename
            return self._apply_opus_extension(os.path.basename(path))

        # Replace source prefix with Android prefix
        source_prefix = self._source_prefix(path)
        android_prefix = self.android_prefix_var.get()

        # Case-insensitive prefix replacement
        if path.lower().startswith(source_prefix.lower()):
            path = android_prefix + path[len(source_prefix):]
        elif len(path) > 2 and path[1] == ':':
            # Handle drive letter
            path = android_prefix + path[3:]

        # Ensure forward slashes
        path = path.replace('\\', '/')

        return self._apply_opus_extension(path)

    def _write_m3u8_playlist(self, playlist_name: str, track_ids: List[str], output_path: str,
                              path_mapping: Optional[Dict[str, str]] = None) -> Tuple[bool, int]:
        """Write a playlist to M3U/M3U8 format optimized for PowerAmp.

        Args:
            playlist_name: Name of the playlist
            track_ids: List of track IDs
            output_path: Path to write the M3U file
            path_mapping: Optional dict mapping source paths to android paths (for converted files)
        """
        try:
            tracks_written = 0

            # Write with UTF-8 BOM for better compatibility with Android apps
            with open(output_path, 'w', encoding='utf-8-sig') as f:
                # Write M3U header - PowerAmp reads #PLAYLIST: for the display name
                # No blank lines between header directives for better compatibility
                f.write('#EXTM3U\n')
                f.write(f'#PLAYLIST:{playlist_name}\n')

                for track_id in track_ids:
                    track_info = self.tracks_dict.get(track_id, {})
                    location = track_info.get('location', '')

                    if location:
                        # Use path mapping if available, otherwise translate directly
                        if path_mapping and location in path_mapping:
                            android_path = path_mapping[location]
                        else:
                            android_path = self._translate_path(location)

                        # Write EXTINF line with track info if available
                        name = track_info.get('name', os.path.basename(location))
                        artist = track_info.get('artist', '')
                        if artist:
                            f.write(f'#EXTINF:-1,{artist} - {name}\n')
                        else:
                            f.write(f'#EXTINF:-1,{name}\n')

                        f.write(f'{android_path}\n')
                        tracks_written += 1

            return True, tracks_written

        except Exception as e:
            logger.error(f"Error writing playlist {playlist_name}: {e}")
            return False, 0

    def _check_playlists(self) -> None:
        """Scan every MusicBee playlist for entries whose file no longer exists."""
        show_doctor_check(self.root, self.itunes_root, self.itunes_xml_var.get(), self.config_manager.settings)

    def _start_sync_playlists_only(self) -> None:
        """Start sync in playlists-only mode."""
        self.sync_mode_var.set("playlists_only")
        self._do_start_sync()

    def _start_sync(self) -> None:
        """Start the full music + playlists sync."""
        self.sync_mode_var.set("music_and_playlists")
        self._do_start_sync()

    def _do_start_sync(self) -> None:
        """Start the sync process."""
        selected_playlists = self._get_selected_playlists()

        if not selected_playlists:
            messagebox.showwarning("No Selection", "Please select at least one playlist to sync.")
            return

        # Dead playlist entries are invisible in the iTunes XML; let the doctor resolve them for this run.
        doctor_extras = run_doctor_preflight(
            self.root, self.itunes_root, self.itunes_xml_var.get(), selected_playlists,
            self.config_manager.settings, interactive=not self.headless)
        if doctor_extras is None:
            return
        apply_extra_ids(self.playlist_data, doctor_extras)

        # Determine sync target mode
        is_adb_mode = self.sync_target_var.get() == "adb"
        playlists_only = self.sync_mode_var.get() == "playlists_only"
        convert_to_opus = self.convert_opus_var.get()

        # Get destinations based on mode
        if is_adb_mode:
            music_dest = self.adb_music_path_var.get().strip().rstrip('/')
            playlist_dest = self.adb_playlist_path_var.get().strip().rstrip('/')

            # Resolve and pin the target device. This is the single gate that
            # guarantees self.adb_device_id is set to a ready device before any
            # sync work runs — otherwise _adb_cmd would skip the -s flag and
            # multi-device setups would flood the log with "more than one
            # device/emulator" errors per file.
            ok, err_msg = self._resolve_adb_device()
            if not ok:
                messagebox.showerror("ADB Device", err_msg)
                return
            # Reflect the resolved device in the picker UI
            for entry in self._device_entries:
                if entry[0] == self.adb_device_id:
                    self.adb_device_combo_var.set(entry[2])
                    self.adb_device_status_var.set(f"Connected: {entry[2]}")
                    break
        else:
            playlist_dest = self.dest_var.get().strip()
            music_dest = self.music_dest_var.get().strip()

            if not playlist_dest:
                messagebox.showwarning("No Destination", "Please specify a playlist destination folder.")
                return

        sync_music = not playlists_only

        # Validate music sync settings
        if sync_music and not is_adb_mode and not music_dest:
            messagebox.showwarning("No Music Destination",
                "Please specify a music destination folder, or select 'Playlists Only' mode.")
            return

        if sync_music and convert_to_opus:
            if not self._check_ffmpeg():
                messagebox.showerror(
                    "FFmpeg Not Found",
                    "FFmpeg is required for audio conversion but was not found.\n\n"
                    "Either install FFmpeg or disable the conversion option."
                )
                return

        # Create local destinations if needed (not for ADB mode)
        if not is_adb_mode:
            try:
                os.makedirs(playlist_dest, exist_ok=True)
                if sync_music:
                    os.makedirs(music_dest, exist_ok=True)
            except Exception as e:
                messagebox.showerror("Error", f"Cannot create destination folder:\n{e}")
                return

        # Build confirmation message
        target_label = "Android device (ADB)" if is_adb_mode else "local folder"
        if playlists_only:
            msg_parts = [f"Export {len(selected_playlists)} playlist(s) to {target_label}"]
        else:
            msg_parts = [f"Sync {len(selected_playlists)} playlist(s) to {target_label}"]
            msg_parts.append(f"\nMusic to: {music_dest}")
            if convert_to_opus:
                msg_parts.append(f"\nConvert all audio to Opus ({self.bitrate_var.get()})")
        msg_parts.append(f"\nPlaylists to: {playlist_dest}")

        # What is there now, before anything is asked: how much would go, and is that a lot?
        scanned, too_large, remove_many = None, [], False
        where = "on the phone" if is_adb_mode else "in the folder"
        if sync_music and not self.headless:
            self.status_var.set(f"Reading what is {where}...")
            self.root.update_idletasks()
            found, too_large = self._adb_scan(music_dest) if is_adb_mode else (self._local_list_files(music_dest), [])
            scanned = set(found)
            self.status_var.set("Ready")
            extra = self._not_wanted(scanned, self._wanted_files(selected_playlists, convert_to_opus, playlist_dest, music_dest))
            if self._is_a_lot(len(extra), len(scanned)):
                remove_many = self._ask_about_removing(extra, len(scanned), where)
                if remove_many is None:
                    return
                msg_parts.append(f"\n\n{self._in_words(extra)} {where} will be {'REMOVED' if remove_many else 'left there'}")
            elif extra:
                msg_parts.append(f"\n\n{self._in_words(extra)} {where} will be removed: in none of these playlists")
            else:
                msg_parts.append(f"\n\nNothing {where} will be removed")
        msg_parts.append("\n\nProceed?")

        if not self.headless and not messagebox.askyesno("Confirm Sync", "".join(msg_parts)):
            return

        # Start sync in thread
        self.counts = {}
        self.syncing = True
        if shared_job.stopping.is_set():        # Stop in the hub's bar, before it began
            self.syncing = False
            return
        self._set_sync_buttons_state(tk.DISABLED, tk.NORMAL)

        self.sync_text.delete(1.0, tk.END)
        self.results_notebook.select(1)  # Switch to Sync Progress tab

        self.bitrate = self.bitrate_var.get()

        def sync_thread():
            path_mapping = {}  # source path -> android path
            playlist_success = 0
            playlist_error = 0

            mode_label = "ADB" if is_adb_mode else "Local"
            self._append_sync_text(f"Starting {mode_label} sync of {len(selected_playlists)} playlist(s)...\n")
            if sync_music:
                self._append_sync_text(f"Music destination: {music_dest}\n")
                if convert_to_opus:
                    self._append_sync_text(f"Converting audio to Opus ({self.bitrate_var.get()})\n")
            self._append_sync_text(f"Playlist destination: {playlist_dest}\n")
            self._append_sync_text("=" * 50 + "\n\n")

            # Phase 1: Sync music files if enabled
            if sync_music:
                self._append_sync_text("PHASE 1: Syncing music files...\n")

                # Gather unique tracks from all selected playlists
                unique_tracks = {}  # source_path -> track_info
                for playlist_name in selected_playlists:
                    playlist_info = self.playlist_data.get(playlist_name, {})
                    for track_id in playlist_info.get('track_ids', []):
                        track_info = self.tracks_dict.get(track_id, {})
                        location = track_info.get('location', '')
                        if location and location not in unique_tracks:
                            unique_tracks[location] = track_info

                total_tracks = len(unique_tracks)
                self._append_sync_text(f"Found {total_tracks} unique tracks to sync\n\n")

                wanted = self._wanted_files(selected_playlists, convert_to_opus, playlist_dest, music_dest)

                copied_count = 0
                converted_count = 0
                pushed_count = 0
                skipped_count = 0
                error_count = 0
                covers_count = 0
                skip_existing = self.skip_existing_var.get()
                processed_cover_dirs = set()  # Track dirs where we've handled cover art

                # Pre-scan destination ONCE for fast existence checks.
                # Avoids one subprocess (or stat) per track during the sync loop.
                self._append_sync_text("Scanning destination for existing files...\n")
                self.root.after(0, lambda: self.status_var.set("Scanning destination..."))
                shared_job.progress(0, 0, "Reading what is on the phone" if is_adb_mode else "Reading what is in the folder")
                existing_set, large = scanned, too_large
                if scanned is None:
                    found, large = self._adb_scan(music_dest) if is_adb_mode else (self._local_list_files(music_dest), [])
                    existing_set = set(found)
                self._append_sync_text(f"Found {len(existing_set)} existing file(s) in destination\n\n")
                large = self._any_case(large)
                there = self._any_case(existing_set)

                def to_convert(source_path):
                    path, ext = os.path.splitext(self._get_relative_path(source_path))
                    return (ext.lower() in CONVERTIBLE_EXTENSIONS and not (skip_existing and f"{path}.opus".lower() in there)
                            and os.path.exists(source_path))
                if is_adb_mode and convert_to_opus:
                    ahead = self.ahead = Ahead(self._convert_to_opus, filter(to_convert, unique_tracks))

                for i, (source_path, track_info) in enumerate(unique_tracks.items()):
                    if not self.syncing:
                        self._append_sync_text("\nSync cancelled by user.\n")
                        break

                    # Update status
                    self.root.after(0, lambda n=i+1, t=total_tracks:
                                    self.status_var.set(f"Syncing music {n}/{t}"))
                    shared_job.progress(i + 1, total_tracks)

                    file_ext = os.path.splitext(source_path)[1].lower()
                    needs_conversion = convert_to_opus and file_ext in CONVERTIBLE_EXTENSIONS
                    relative_path = self._get_relative_path(source_path)

                    # Calculate destination path and android path
                    if needs_conversion:
                        relative_path_converted = os.path.splitext(relative_path)[0] + '.opus'
                    else:
                        relative_path_converted = relative_path

                    if is_adb_mode:
                        dest_path = music_dest + '/' + relative_path_converted.replace('\\', '/')
                        android_path = dest_path
                    else:
                        dest_path = os.path.join(self.music_dest_var.get().strip(), relative_path_converted)
                        android_path = self.android_prefix_var.get() + relative_path_converted.replace('\\', '/')

                    path_mapping[source_path] = android_path

                    # Check if source file exists
                    if not os.path.exists(source_path):
                        self._append_sync_text(f"✗ Missing: {os.path.basename(source_path)}\n")
                        error_count += 1
                        continue

                    filename = os.path.basename(source_path)

                    # Relative form for set membership against the pre-built scan.
                    relative_dest_key = relative_path_converted.replace('\\', '/').lstrip('/')

                    if is_adb_mode:
                        dest_dir = os.path.dirname(dest_path)

                        # ADB mode: O(1) check against the pre-scanned set
                        if skip_existing and relative_dest_key.lower() in there:
                            skipped_count += 1
                            # Still check for cover art even though the audio
                            # itself is skipped - see _ensure_cover_art_adb.
                            if dest_dir not in processed_cover_dirs:
                                if self._ensure_cover_art_adb(source_path, dest_dir, relative_dest_key,
                                                               there, processed_cover_dirs, large):
                                    covers_count += 1
                            continue

                        # Convert to temp file then push
                        if needs_conversion:
                            self._append_sync_text(f"Converting & pushing: {filename}...")
                            tmp_path = ahead.take(source_path)
                            try:
                                if tmp_path:
                                    success, error = self._adb_push(tmp_path, dest_path)
                                    if success:
                                        self._append_sync_text(" OK\n")
                                        converted_count += 1
                                        pushed_count += 1
                                    else:
                                        self._append_sync_text(f" PUSH FAILED: {error}\n")
                                        error_count += 1
                                else:
                                    self._append_sync_text(" CONVERT FAILED\n")
                                    error_count += 1
                            finally:
                                if tmp_path and os.path.exists(tmp_path):
                                    os.remove(tmp_path)
                        else:
                            # Push file directly
                            self._append_sync_text(f"Pushing: {filename}...")
                            success, error = self._adb_push(source_path, dest_path)
                            if success:
                                self._append_sync_text(" OK\n")
                                pushed_count += 1
                            else:
                                self._append_sync_text(f" FAILED: {error}\n")
                                error_count += 1

                        # Handle cover art for ADB
                        if dest_dir not in processed_cover_dirs:
                            if self._ensure_cover_art_adb(source_path, dest_dir, relative_dest_key,
                                                           there, processed_cover_dirs, large):
                                covers_count += 1
                    else:
                        # Local mode: O(1) check against the pre-scanned set
                        if skip_existing and relative_dest_key.lower() in there:
                            skipped_count += 1
                            # Still check for cover art even if audio is skipped
                            dest_dir = os.path.dirname(dest_path)
                            if dest_dir not in processed_cover_dirs:
                                if self._ensure_cover_art(source_path, dest_dir, processed_cover_dirs):
                                    covers_count += 1
                            continue

                        # Copy or convert
                        if needs_conversion:
                            self._append_sync_text(f"Converting: {filename}...")
                            if self._convert_to_opus(source_path, dest_path):
                                self._append_sync_text(" OK\n")
                                converted_count += 1
                            else:
                                self._append_sync_text(" FAILED\n")
                                error_count += 1
                        else:
                            if self._copy_file(source_path, dest_path):
                                copied_count += 1
                            else:
                                self._append_sync_text(f"✗ Failed to copy: {filename}\n")
                                error_count += 1

                        # Handle cover art for this destination folder
                        dest_dir = os.path.dirname(dest_path)
                        if dest_dir not in processed_cover_dirs:
                            if self._ensure_cover_art(source_path, dest_dir, processed_cover_dirs):
                                covers_count += 1

                if self.ahead is not None:
                    self.ahead.close()

                # Music sync summary
                self._append_sync_text(f"\nMusic sync complete:\n")
                self._append_sync_text(f"  Converted: {converted_count}\n")
                if is_adb_mode:
                    self._append_sync_text(f"  Pushed: {pushed_count}\n")
                else:
                    self._append_sync_text(f"  Copied: {copied_count}\n")
                self._append_sync_text(f"  Skipped (existing): {skipped_count}\n")
                self._append_sync_text(f"  Cover art added: {covers_count}\n")
                if error_count > 0:
                    self._append_sync_text(f"  Errors: {error_count}\n")
                self._append_sync_text("\n" + "=" * 50 + "\n\n")
                self.counts.update(copied=pushed_count if is_adb_mode else copied_count + converted_count,
                                   unchanged=skipped_count, removed=0, failed=error_count)

                if not self.syncing:
                    self.root.after(0, self._sync_complete)
                    return

            # Phase 2: Mirror sync - delete orphaned files
            if sync_music and self.syncing:
                self._append_sync_text("PHASE 2: Removing what is in none of the playlists...\n")
                deleted_count = 0
                deleted_dirs = 0
                orphaned = self._not_wanted(existing_set, wanted)
                if self.may_remove < 0:
                    orphaned = []
                elif self._is_a_lot(len(orphaned), len(existing_set)) and not remove_many and len(orphaned) > self.may_remove:
                    self._append_sync_text(f"Left there: {self._in_words(orphaned)}. That is more than usual, so only after asking.\n")
                    logger.warning(f"Not removed without asking: {len(orphaned)} of {len(existing_set)} files")
                    self.counts["left"] = len(orphaned)
                    orphaned = []
                if orphaned:
                    self._append_sync_text(f"Removing {self._in_words(orphaned)}\n")
                    shared_job.progress(0, 0, f"Removing {self._in_words(orphaned)}")
                else:
                    self._append_sync_text("Nothing to remove\n")

                in_use = {os.path.dirname(f) for f in self._any_case((existing_set - set(orphaned)) | wanted) if os.path.basename(f) not in self.COVERS}      # folders that keep their cover
                if is_adb_mode:
                    if orphaned:
                        for orphan in orphaned:
                            if not self.syncing:
                                break
                            full_path = music_dest + '/' + orphan
                            if self._adb_delete(full_path):
                                self._append_sync_text(f"  Deleted: {orphan}\n")
                                deleted_count += 1
                            else:
                                self._append_sync_text(f"  Failed to delete: {orphan}\n")

                        # Clean up empty directories
                        self._append_sync_text("\nCleaning up empty directories...\n")
                        # Get unique parent directories of deleted files
                        deleted_parents = set()
                        for orphan in orphaned:
                            parent = os.path.dirname(orphan)
                            while parent:
                                deleted_parents.add(parent)
                                parent = os.path.dirname(parent)

                        # Sort by depth (deepest first) to clean from bottom up
                        for parent in sorted(deleted_parents, key=lambda x: x.count('/'), reverse=True):
                            full_dir = music_dest + '/' + parent
                            # Try to delete cover art in the directory first
                            for cover_name in () if parent.lower() in in_use else ('cover.jpg', 'cover.png', 'folder.jpg'):
                                self._adb_delete(full_dir + '/' + cover_name)
                            if self._adb_rmdir_empty(full_dir):
                                deleted_dirs += 1
                else:
                    # Local mode mirror sync.
                    local_music_dest = self.music_dest_var.get().strip()
                    if orphaned:
                        deleted_count += self._trash_local(local_music_dest, orphaned)

                        # Clean up empty directories
                        self._append_sync_text("\nCleaning up empty directories...\n")
                        for orphan in orphaned:
                            parent_dir = os.path.dirname(os.path.join(local_music_dest, orphan))
                            while parent_dir and parent_dir != local_music_dest:
                                try:
                                    # Remove cover art first
                                    used = os.path.relpath(parent_dir, local_music_dest).replace(os.sep, '/').lower() in in_use
                                    for cover_name in () if used else ('cover.jpg', 'cover.png', 'folder.jpg'):
                                        cover_path = os.path.join(parent_dir, cover_name)
                                        if os.path.exists(cover_path):
                                            os.remove(cover_path)
                                    # Try to remove directory if empty
                                    os.rmdir(parent_dir)
                                    deleted_dirs += 1
                                    parent_dir = os.path.dirname(parent_dir)
                                except OSError:
                                    break

                self.counts["removed"] = deleted_count
                self.counts["failed"] += len(orphaned) - deleted_count
                self._append_sync_text(f"\nCleanup complete: {deleted_count} files deleted, {deleted_dirs} empty directories removed\n")
                self._append_sync_text("=" * 50 + "\n\n")

            # Phase 3: Write playlists
            phase_num = "3" if sync_music else "1"
            self._append_sync_text(f"PHASE {phase_num}: Writing playlists...\n\n")

            for i, playlist_name in enumerate(selected_playlists):
                if not self.syncing:
                    self._append_sync_text("\nSync cancelled by user.\n")
                    break

                self.root.after(0, lambda n=i+1, t=len(selected_playlists), p=playlist_name:
                                self.status_var.set(f"Writing playlist {n}/{t}: {p}"))
                shared_job.progress(i + 1, len(selected_playlists), f"Writing playlist {i + 1} of {len(selected_playlists)}")

                playlist_info = self.playlist_data.get(playlist_name, {})
                track_ids = playlist_info.get('track_ids', [])

                # Create output filename
                output_filename = self._playlist_filename(playlist_name)

                if is_adb_mode:
                    # Write to temp file then push
                    with tempfile.NamedTemporaryFile(mode='w', suffix='.m3u', delete=False, encoding='utf-8-sig') as tmp:
                        tmp_path = tmp.name

                    # Use path mapping for playlist
                    mapping = path_mapping if sync_music else None
                    success, tracks_written = self._write_m3u8_playlist(playlist_name, track_ids, tmp_path, mapping)

                    if success:
                        remote_path = playlist_dest + '/' + output_filename
                        push_success, push_error = self._adb_push(tmp_path, remote_path)
                        if push_success:
                            playlist_success += 1
                            self._append_sync_text(f"✓ {playlist_name} ({tracks_written} tracks)\n")
                        else:
                            playlist_error += 1
                            self._append_sync_text(f"✗ {playlist_name} - Push failed: {push_error}\n")
                    else:
                        playlist_error += 1
                        self._append_sync_text(f"✗ {playlist_name} - Failed to write\n")

                    # Clean up temp file
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
                else:
                    # Local mode
                    output_path = os.path.join(playlist_dest, output_filename)
                    mapping = path_mapping if sync_music else None
                    success, tracks_written = self._write_m3u8_playlist(playlist_name, track_ids, output_path, mapping)

                    if success:
                        playlist_success += 1
                        self._append_sync_text(f"✓ {playlist_name} ({tracks_written} tracks)\n")
                    else:
                        playlist_error += 1
                        self._append_sync_text(f"✗ {playlist_name} - Failed to write\n")

            # Final summary
            self.counts["playlists"] = playlist_success
            self.counts["failed"] = self.counts.get("failed", 0) + playlist_error
            self._append_sync_text("\n" + "=" * 50 + "\n")
            self._append_sync_text(f"Sync complete!\n")
            self._append_sync_text(f"  Playlists written: {playlist_success}\n")
            if playlist_error > 0:
                self._append_sync_text(f"  Playlist errors: {playlist_error}\n")

            self.root.after(0, self._sync_complete)

        self._run_sync(sync_thread)

    def _start_sync_audiobooks(self) -> None:
        """Sync the ticked audiobooks - plain file copy, no conversion."""
        self._refresh_audiobooks()
        ticked = [b for b in self.audiobooks if self.audiobook_checked.get(b.rel)]
        unticked = [b for b in self.audiobooks if not self.audiobook_checked.get(b.rel)]
        if self.audiobooks and not ticked and not self.audiobooks_mirror_var.get():
            messagebox.showwarning("No Books Ticked", "Tick at least one audiobook to sync.")
            return
        self._start_sync_extras("audiobooks", "Audiobooks", books=(ticked, unticked))

    def _start_sync_podcasts(self) -> None:
        """Sync Downloaded Podcasts - plain file copy, no conversion."""
        self._start_sync_extras("podcasts", "Podcasts")

    def _start_sync_extras(self, kind: str, label: str,
                           books: Optional[Tuple[List[Audiobook], List[Audiobook]]] = None) -> None:
        """Copy one category (audiobooks or podcasts) to the local folder or the phone.

        books = (ticked, unticked): only the ticked books are copied; with mirror on, files of unticked books
        are removed from the destination too. Without it, the whole source folder is copied."""
        source_dir = getattr(self, f"{kind}_source_var").get().strip()
        local_var = getattr(self, f"{kind}_dest_var")
        adb_var = getattr(self, f"adb_{kind}_path_var")
        if not source_dir or not os.path.isdir(source_dir):
            messagebox.showwarning("Invalid Source", f"{label} source folder does not exist:\n{source_dir}")
            return

        is_adb_mode = self.sync_target_var.get() == "adb"

        if is_adb_mode:
            ok, err_msg = self._resolve_adb_device()
            if not ok:
                messagebox.showerror("ADB Device", err_msg)
                return
            for entry in self._device_entries:
                if entry[0] == self.adb_device_id:
                    self.adb_device_combo_var.set(entry[2])
                    self.adb_device_status_var.set(f"Connected: {entry[2]}")
                    break
        else:
            if not local_var.get().strip():
                messagebox.showwarning("No Destination", f"Please specify a destination folder for {label}.")
                return
            try:
                os.makedirs(local_var.get().strip(), exist_ok=True)
            except Exception as e:
                messagebox.showerror("Error", f"Cannot create destination folder for {label}:\n{e}")
                return

        skip_existing = getattr(self, f"{kind}_skip_existing_var").get()
        mirror = getattr(self, f"{kind}_mirror_var").get()

        target_label = "Android device (ADB)" if is_adb_mode else "local folder"
        if books is not None:
            ticked, unticked = books
            msg = (f"Sync {len(ticked)} audiobook(s) "
                   f"({format_size(sum(b.size for b in ticked))}) to {target_label}?")
            if mirror:
                msg += ("\n\nMirror sync: files removed from the source will be deleted on the destination")
                msg += (f", and so will the {len(unticked)} unticked book(s) if they are there." if unticked
                        else ".")
        else:
            msg = f"Sync {label} to {target_label}?"
            if mirror:
                msg += "\n\nMirror sync: files removed from source will be deleted on the destination."
        if not self.headless and not messagebox.askyesno("Confirm Sync", msg):
            return

        self.syncing = True
        self._set_sync_buttons_state(tk.DISABLED, tk.NORMAL)

        self.sync_text.delete(1.0, tk.END)
        self.results_notebook.select(1)  # Switch to Sync Progress tab

        def sync_thread():
            self._append_sync_text(f"=== {label} ===\n")

            if books is not None:
                ticked, unticked = books
                files = [f for b in ticked for f in b.files]
                self._append_sync_text(
                    f"{len(ticked)} of {len(ticked) + len(unticked)} book(s) ticked, {len(files)} file(s) "
                    f"in {source_dir}\n")
            else:
                unticked = []
                files = self._walk_relative_files(source_dir)
                self._append_sync_text(f"Found {len(files)} file(s) in {source_dir}\n")
            total = len(files)

            dest_root = adb_var.get().strip().rstrip('/') if is_adb_mode else local_var.get().strip()
            self._append_sync_text(f"Destination: {dest_root}\n\n")

            expected = {rel.replace('\\', '/') for rel, _full in files}

            if is_adb_mode:
                existing_set = set(self._adb_list_files(dest_root))
            else:
                existing_set = set(self._local_list_files(dest_root))

            copied = pushed = skipped = errors = 0

            for i, (rel_path, full_path) in enumerate(files):
                if not self.syncing:
                    self._append_sync_text("\nSync cancelled by user.\n")
                    break

                self.root.after(0, lambda n=i + 1, t=total:
                                self.status_var.set(f"Syncing {label} {n}/{t}"))
                shared_job.progress(i + 1, total)

                rel_key = rel_path.replace('\\', '/').lstrip('/')

                if skip_existing and rel_key in existing_set:
                    skipped += 1
                    continue

                if is_adb_mode:
                    success, error = self._adb_push(full_path, dest_root + '/' + rel_key)
                    if success:
                        pushed += 1
                    else:
                        self._append_sync_text(f"✗ {rel_path}: {error}\n")
                        errors += 1
                else:
                    if self._copy_file(full_path, os.path.join(dest_root, rel_path)):
                        copied += 1
                    else:
                        self._append_sync_text(f"✗ Failed to copy: {rel_path}\n")
                        errors += 1

            self._append_sync_text(f"\n{label} sync: ")
            self._append_sync_text(f"pushed {pushed}, " if is_adb_mode else f"copied {copied}, ")
            self._append_sync_text(f"skipped {skipped}, errors {errors}\n")

            self.counts = {"copied": copied + pushed, "unchanged": skipped, "failed": errors}
            if mirror and self.syncing:
                self._append_sync_text(f"\nCleaning up {label.lower()} that are no longer wanted...\n")
                orphaned = sorted(f for f in existing_set if f not in expected)
                # Files of a book the user unticked are removed on purpose; only the rest goes through the
                # "this looks like far too much" guard.
                unticked_files = [f for f in orphaned if any(b.owns(f) for b in unticked)]
                other = [f for f in orphaned if f not in set(unticked_files)]
                safe, guard_reason = self._mirror_deletion_guard(len(other), len(existing_set))
                if other and not safe and len(other) > self.may_remove:
                    self._append_sync_text(f"⚠ SKIPPING DELETION of files gone from the source: {guard_reason}\n")
                    logger.warning(guard_reason)
                    other = []
                for book in unticked:
                    n = sum(1 for f in unticked_files if book.owns(f))
                    if n:
                        self._append_sync_text(f"Removing unticked book: {book.rel} ({n} file(s))\n")
                deleted = 0
                touched_dirs = set()
                if not is_adb_mode and unticked_files + other:
                    self._trash_local(dest_root, unticked_files + other)
                for orphan in unticked_files + other:
                    if not self.syncing:
                        break
                    if is_adb_mode:
                        ok = self._adb_delete(dest_root + '/' + orphan)
                    else:
                        ok = not os.path.exists(os.path.join(dest_root, orphan))
                    if ok:
                        deleted += 1
                        parent = orphan.rsplit('/', 1)[0] if '/' in orphan else ""
                        while parent:
                            touched_dirs.add(parent)
                            parent = parent.rsplit('/', 1)[0] if '/' in parent else ""
                # Drop folders left empty (deepest first); a folder that still has files is left alone.
                for d in sorted(touched_dirs, key=lambda x: x.count('/'), reverse=True):
                    if is_adb_mode:
                        self._adb_rmdir_empty(dest_root + '/' + d)
                    else:
                        try:
                            os.rmdir(os.path.join(dest_root, d))
                        except OSError:
                            pass
                self._append_sync_text(f"Deleted {deleted} file(s)\n")
                self.counts["removed"] = deleted

            self._append_sync_text("\n" + "=" * 50 + "\n\nSync complete!\n")
            self.root.after(0, lambda: self._sync_complete(f"{label} sync complete!"))

        self._run_sync(sync_thread)

    def _trash_local(self, folder: str, files: List[str]) -> int:
        """Files of the local folder to the Recycle Bin. Returns how many went."""
        try:
            failed = {path for path, _why in to_trash([os.path.join(folder, f) for f in files])}
        except TrashError as e:
            self._append_sync_text(f"  {e}\n")
            return 0
        for f in files:
            stayed = os.path.abspath(os.path.join(folder, f)) in failed
            self._append_sync_text(f"  {'Failed to delete' if stayed else 'Deleted'}: {f}\n")
        return len(files) - len(failed)

    def _run_sync(self, work) -> None:
        """Run work() on a thread. An error in it ends the sync and is shown."""
        def run():
            try:
                try:
                    work()
                finally:
                    if self.ahead is not None:
                        self.ahead.close()
                        self.ahead = None
            except Exception as e:
                if not isinstance(e, PhoneGone):
                    logger.exception("Sync failed")
                self._append_sync_text(f"\n{e}\n")
                self.root.after(0, lambda message=str(e): self._sync_failed(message))
        self.worker = threading.Thread(target=run, daemon=True)
        self.worker.start()

    def _append_sync_text(self, text: str) -> None:
        """Append text to sync output (thread-safe).

        Also mirrors non-blank lines to the persistent log file. The Sync Log
        tab itself is GUI-only and vanishes when the window closes, which
        previously meant a sync's actual per-file activity (what got pushed,
        skipped, or deleted) left no trace anywhere once the app was closed -
        only high-level events like device selection made it to disk.
        """
        for line in text.splitlines():
            line = line.strip()
            if line and not set(line) <= {'='}:
                logger.info(line)
        self.root.after(0, lambda: self._do_append_sync_text(text))

    def _do_append_sync_text(self, text: str) -> None:
        """Actually append text to sync output."""
        self.sync_text.insert(tk.END, text)
        self.sync_text.see(tk.END)
        self.root.update_idletasks()

    def _set_sync_buttons_state(self, start_state: str, cancel_state: str) -> None:
        """Enable/disable every Sync/Cancel button together (only one sync runs at a time)."""
        self.sync_btn.config(state=start_state)
        self.sync_playlists_btn.config(state=start_state)
        self.sync_audiobooks_btn.config(state=start_state)
        self.sync_podcasts_btn.config(state=start_state)
        self.cancel_btn.config(state=cancel_state)
        self.audiobooks_cancel_btn.config(state=cancel_state)
        self.podcasts_cancel_btn.config(state=cancel_state)

    def _sync_complete(self, message: str = "Playlists have been synced to PowerAmp format!") -> None:
        """Handle sync completion, also of one that was cancelled."""
        cancelled = not self.syncing
        self._sync_ended()
        if self.headless:
            return
        if cancelled:
            self.status_var.set("Sync cancelled")
            messagebox.showinfo("Sync Cancelled", "What was copied stays. Sync again to do the rest.")
            return
        self._save_settings_silent()
        self.status_var.set("Sync complete")
        messagebox.showinfo("Sync Complete", message)

    def _sync_failed(self, message: str) -> None:
        self._sync_ended()
        self.status_var.set("Sync failed")
        messagebox.showerror("Sync Failed", message)

    def _sync_ended(self) -> None:
        self.syncing = False
        self._set_sync_buttons_state(tk.NORMAL, tk.DISABLED)
        if self.headless:
            self.root.quit()

    def _cancel_sync(self) -> None:
        """Cancel the current sync operation."""
        self.syncing = False
        self.status_var.set("Cancelling...")

    def _on_closing(self) -> None:
        """Handle window close event."""
        if self.syncing:
            if not messagebox.askyesno("Quit", "A sync is in progress. Are you sure you want to quit?"):
                return
            self.syncing = False

        self.root.destroy()


# ============================================================================
# MAIN ENTRY POINT
# ============================================================================

def run_order(app: PowerAmpSyncApp, wanted: Dict[str, Any]) -> None:
    """What was chosen on the tool's page in FastRack (qml_hub/music_tools.py), which saved the settings."""
    app.may_remove = wanted["may_remove"]
    if wanted["side"] == "music":
        app._get_selected_playlists = lambda: [name for name in wanted["chosen"] if name in app.playlist_data]
        (app._start_sync_playlists_only if wanted["only_playlists"] else app._start_sync)()
    elif wanted["side"] == "audiobooks":
        app.audiobook_checked = {book.rel: book.rel in wanted["chosen"] for book in app.audiobooks}
        app._start_sync_audiobooks()
    else:
        app._start_sync_podcasts()


def run_headless(wanted: Optional[Dict[str, Any]] = None) -> bool:
    """One click in the FastRack hub: sync the music and playlists with no window, as "Start Sync" would right after
    the window opens (the saved settings, and the playlists of the last preset). True when it went well.
    wanted: what the tool's page asks for instead."""
    music = not wanted or wanted["side"] == "music"
    problems = []

    def _showerror(title="", message="", *a, **kw):
        logger.error(f"{title}: {message}")
        shared_job.problem(" ".join(message.split()))
        problems.append(title)

    def _showwarning(title="", message="", *a, **kw):       # something isn't filled in
        logger.warning(f"{title}: {message}")
        shared_job.needs_window(message)
        problems.append(title)

    messagebox.showerror, messagebox.showwarning = _showerror, _showwarning

    root = tk.Tk()
    root.withdraw()
    try:
        app = PowerAmpSyncApp(root, headless=True)
        if music and not os.path.exists(app.itunes_xml_var.get()):
            logger.error("The iTunes XML isn't there - open the tool to choose it.")
            shared_job.needs_window("choose the iTunes XML first")
            return False
        # Like Cancel in the window: after the file it is on, which can be one to convert and copy to the phone.
        shared_job.on_stop(lambda: setattr(app, "syncing", False), seconds=60)
        shared_job.progress(0, 0, "Reading the iTunes library")
        if music:
            app._load_playlists()
        if not problems:
            if wanted:
                run_order(app, wanted)
            else:
                app._start_sync()
            if app.worker is not None:      # it started: until _sync_ended()
                root.mainloop()
    finally:
        root.destroy()
    if problems or shared_job.stopping.is_set():
        return False
    counts = dict(app.counts)
    playlists, left = counts.pop("playlists", 0), counts.pop("left", 0)
    if music and counts and not counts.get("failed"):
        data_dates.note(data_dates.PHONE)
    shared_job.result(shared_job.numbers(**counts) + (f" \u00b7 {shared_job.many(playlists, 'playlist')}" if music else "")
                      + (f" \u00b7 {shared_job.many(left, 'extra file')} not removed, that is a lot: open its window to choose" if left else ""),
                      attention=bool(left or counts.get("failed")))
    return True


def main():
    """Main application entry point."""
    setup_shared_logging("poweramp_sync")
    wanted = shared_job.order()
    if wanted:
        try:
            return 0 if run_headless(wanted) else 1
        except Exception:
            logger.exception("Unhandled error")
            shared_job.problem("Something went wrong. The details are in the output.")
            return 1

    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--auto-run", action="store_true", help="Sync the music and playlists now with the saved settings, no window")
    if parser.parse_args().auto_run:
        try:
            return 0 if run_headless() else 1
        except Exception:
            logger.exception("Unhandled error during headless run")
            return 1

    root = tk.Tk()
    apply_category_icon(root)
    app = PowerAmpSyncApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
