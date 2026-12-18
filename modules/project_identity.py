"""Portable project IDs. Never infer identity from a folder name or overwrite a marker."""
import json
import os
from pathlib import Path
import stat
import uuid

NAME = ".fastrack.json"


def activation(database):
    return Path(str(database) + ".identities-v1")


def folder_path(path):
    if os.name != "nt" and path[1:2] == ":":
        return Path("/mnt", path[0].lower(), *path[3:].replace(chr(92), "/").split("/"))
    return Path(path)


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024


def validate(value):
    if not isinstance(value, str) or str(uuid.UUID(value)) != value:
        raise ValueError("Invalid project UUID")
    return value


def read(folder):
    """Missing returns None. Unsafe, malformed and unreadable files raise."""
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or _linked(info):
        raise ValueError(f"Unsafe project folder: {folder}")
    marker = folder / NAME
    try:
        info = marker.lstat()
    except FileNotFoundError:
        return None
    if _linked(info) or not stat.S_ISREG(info.st_mode) or info.st_size > 512:
        raise ValueError(f"Unsafe project marker: {marker}")
    data = json.loads(marker.read_bytes())
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError(f"Unsupported project marker: {marker}")
    return validate(data.get("project_id"))


def hidden(path):
    return os.name != "nt" or bool(path.stat().st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN)


def check_source(db, folder, project_id):
    if db.uses_identities and read(folder) != project_id:
        raise ValueError(f"Folder identity changed. Sync and review before moving {folder}")


def ensure(folder, project_id):
    """Publish a complete file exclusively. A different existing ID is a conflict."""
    validate(project_id)
    marker = folder / NAME
    current = read(folder)
    if current is None:
        payload = json.dumps(dict(version=1, project_id=project_id)).encode("ascii")
        tmp = folder / (NAME + "." + uuid.uuid4().hex)
        stream = tmp.open("xb")
        try:
            with stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            if os.name == "nt":
                import ctypes
                if not ctypes.windll.kernel32.SetFileAttributesW(
                        str(tmp), tmp.stat().st_file_attributes | stat.FILE_ATTRIBUTE_HIDDEN):
                    raise ctypes.WinError()
                tmp.rename(marker)  # Windows refuses to replace an existing file
            else:
                os.link(tmp, marker)
        finally:
            tmp.unlink(missing_ok=True)
    if read(folder) != project_id or not hidden(marker):
        raise ValueError(f"Conflicting or visible project marker: {marker}")
    return current is None
