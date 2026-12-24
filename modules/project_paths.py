"""Cross-platform project paths shared by the GUI, importer and file operations."""
from pathlib import Path
import sys
import unicodedata

from pipeline_categories import archive_category


def platform_path(windows_path: str) -> Path:
    """
    Convert Windows path to appropriate platform path.
    On WSL/Linux, converts 'D:\\folder' to '/mnt/d/folder'.
    A path without a drive letter (a native macOS/Linux path, possibly with
    Windows separators from a hard-coded subpath) gets forward slashes.
    On Windows, returns the path unchanged.
    """
    if sys.platform == "win32":
        return Path(windows_path)

    # WSL/Linux: convert Windows path to /mnt/ path
    # Handle both D:\folder and D:/folder formats
    path_str = windows_path.replace("\\", "/")

    # Check for drive letter pattern (e.g., "D:/", "I:/")
    if len(path_str) >= 2 and path_str[1] == ":":
        drive_letter = path_str[0].lower()
        rest_of_path = path_str[2:]  # Skip "D:"
        if rest_of_path.startswith("/"):
            rest_of_path = rest_of_path[1:]
        return Path(f"/mnt/{drive_letter}/{rest_of_path}")

    return Path(path_str)


def sanitize_filename(name: str) -> str:
    """Remove characters invalid in Windows filenames."""
    invalid_chars = '<>:"/\\|?*'
    for char in invalid_chars:
        name = name.replace(char, '_')
    return name


def composed(text: str) -> str:
    """As a keyboard types it, an accented letter is one character. Finder and Syncthing write it as two in a Mac's file names."""
    return unicodedata.normalize("NFC", text or "")


def path_key(path: str) -> str:
    """The same for every way to write the accents of one path. Only a Mac has those: elsewhere they are two files."""
    return composed(path) if sys.platform == "darwin" else path


def folder_candidates(project, settings_provider):
    """Compute possible paths without probing the filesystem."""
    stored = project.get("path", "")
    if project.get("status", "active") == "active":
        try:
            return settings_provider().convert_to_work_drive_path(stored), stored
        except Exception:
            pass
    return stored, stored


def existing_folder(paths):
    preferred, stored = paths
    try:
        if preferred != stored and Path(preferred).exists():
            return preferred
    except OSError:
        pass
    return stored


def project_directory(settings, project_type, personal, metadata=None, *, archived=False):
    """Apply the same sandbox, personal and Physical routing in both trees."""
    category = archive_category(project_type) or "Other"
    root = settings.get_archive_path(category) if archived else settings.get_work_path(category)
    directory = platform_path(root)
    metadata = metadata or {}
    if metadata.get("is_sandbox"):
        return directory / "_Sandbox"
    if personal:
        return directory / "_Personal"
    if project_type == "Physical" and metadata.get("physical_subtype"):
        return directory / metadata["physical_subtype"]
    return directory
