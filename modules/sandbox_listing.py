"""What the Sandbox browser lists and how it looks up files, without widgets.

Used by the Qt hub (qml_hub/sandbox.py) and by the old tkinter browser (ui_sandbox_browser.py) until that is removed.
"""
import os
from typing import List, Tuple

import sandbox_notes as notes
import sandbox_versioning as versioning
from project_paths import composed
from shared_appdata import get_appdata_path
from shared_json_store import read_json, write_json
from shared_logging import get_logger

logger = get_logger(__name__)

GRID_MAX_CARDS = 400
# (glyph, accent colour) per kind of file; folders get their own.
FOLDER_STYLE = ("\U0001F4C1", "#d29922")
KIND_STYLES = {
    "image": ("\U0001F5BC", "#3fb950"),
    "video": ("\U0001F3AC", "#a371f7"),
    "audio": ("\U0001F3B5", "#f778ba"),
    "3d": ("\U0001F9CA", "#f0883e"),
    "document": ("\U0001F4C4", "#58a6ff"),
    "code": ("\U0001F9E9", "#39c5cf"),
    "archive": ("\U0001F5DC", "#8b949e"),
    "other": ("\U0001F4C4", "#6e7681"),
}
EXT_KINDS = {
    "image": {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".psd",
              ".svg", ".exr", ".hdr", ".raw", ".cr2", ".nef", ".arw", ".ai", ".xcf"},
    "video": {".mp4", ".mov", ".avi", ".mkv", ".webm", ".wmv", ".prproj"},
    "audio": {".wav", ".mp3", ".flac", ".aif", ".aiff", ".ogg", ".m4a", ".als", ".flp"},
    "3d": {".blend", ".fbx", ".obj", ".stl", ".ma", ".mb", ".c4d", ".max", ".usd", ".usdz",
           ".glb", ".gltf", ".abc", ".hip", ".hipnc", ".spp"},
    "document": {".doc", ".docx", ".pdf", ".txt", ".md", ".rtf", ".odt", ".xls", ".xlsx",
                 ".csv", ".ppt", ".pptx"},
    "code": {".py", ".js", ".ts", ".html", ".css", ".json", ".ps1", ".bat", ".sh", ".lua",
             ".glsl", ".cs", ".cpp", ".h", ".td", ".toe"},
    "archive": {".zip", ".rar", ".7z", ".tar", ".gz"},
}


def kind_style(path: str, is_dir: bool) -> Tuple[str, str]:
    if is_dir:
        return FOLDER_STYLE
    ext = os.path.splitext(path)[1].lower()
    for kind, exts in EXT_KINDS.items():
        if ext in exts:
            return KIND_STYLES[kind]
    return KIND_STYLES["other"]


class SandboxViewSettings:
    """Remembers view mode and the two size sliders between sessions."""

    DEFAULTS = {"view_mode": "list", "list_scale": 100, "grid_scale": 100,
                "details_collapsed": False}

    def __init__(self):
        self.path = get_appdata_path() / "sandbox_settings.json"
        self.data = dict(self.DEFAULTS)
        try:
            loaded = read_json(self.path, default=dict, valid=lambda d: isinstance(d, dict))
            self.data.update({k: v for k, v in loaded.items() if k in self.DEFAULTS})
        except Exception as e:
            logger.warning(f"Failed to load sandbox view settings: {e}")

    def get(self, key):
        return self.data.get(key, self.DEFAULTS[key])

    def set(self, key, value):
        self.data[key] = value
        try:
            write_json(self.path, self.data, indent=2)
        except Exception as e:
            logger.warning(f"Failed to save sandbox view settings: {e}")


class SandboxListing:
    """Mixed into the browser of either hub. It has `root_path` and `tag_store`."""

    def _is_inside_root(self, path: str) -> bool:
        root = os.path.normcase(os.path.abspath(self.root_path))
        p = os.path.normcase(os.path.abspath(path))
        return p == root or p.startswith(root + os.sep)

    def _find_matches(self, filter_text: str) -> List[Tuple[str, int]]:
        """Documents matching the filter as (latest_path, version_count).
        A document matches if any of its versions does by name, tag or note;
        it is reported once, as its latest version."""
        needle = composed(filter_text).lower()
        matches = []
        for dirpath, _dirs, filenames in os.walk(self.root_path):
            fulls = notes.hide_notes(os.path.join(dirpath, n) for n in filenames)
            for latest, count in versioning.collapse_to_latest(fulls):
                family = [f for f in fulls
                          if versioning.group_key(f) == versioning.group_key(latest)]
                hit = any(
                    needle in composed(os.path.basename(f)).lower()
                    or any(needle in t.lower() for t in self.tag_store.get_tags(f))
                    or needle in notes.read_note(f).lower()
                    for f in family
                )
                if hit:
                    matches.append((latest, count))
        return sorted(matches)

    @staticmethod
    def _fmt_size(size: int) -> str:
        value = float(size)
        for unit in ("B", "KB", "MB", "GB"):
            if value < 1024 or unit == "GB":
                return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
            value /= 1024
