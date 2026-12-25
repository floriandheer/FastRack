"""Project folder changes. The caller supplies settings and conflict decisions."""
from datetime import datetime
from pathlib import Path
import shutil
from typing import Dict, Optional

import project_identity
import web_archive
from project_paths import composed, existing_folder, folder_candidates, platform_path, project_directory, sanitize_filename
from shared_logging import get_logger

logger = get_logger("project_tracker")


class MissingFolder(FileNotFoundError):
    """The selected project no longer exists at its expected path."""


class DestinationConflict(FileExistsError):
    """The destination cannot be replaced."""


def is_deleted(project, settings_provider):
    """Is its folder gone, and not just out of reach? With its drive off, the folder it was in isn't there either."""
    preferred, stored = (platform_path(p) for p in folder_candidates(project, settings_provider))
    for path in (preferred, stored):
        try:
            path.lstat()
            return False
        except FileNotFoundError:
            pass
        except OSError:
            return False
    try:
        return preferred.parent.is_dir()
    except OSError:
        return False


def _check_source(db, project, source):
    if not source.exists():
        raise MissingFolder(source)
    project_identity.check_source(db, source, project["id"])


def _move(source, target, save):
    """Roll back only a move we completed, never a pre-existing destination."""
    logger.info(f"Moving project: {source} -> {target}")
    shutil.move(str(source), str(target))
    try:
        save()
    except Exception:
        try:
            if target.exists() and not source.exists():
                shutil.move(str(target), str(source))
        except OSError:
            logger.exception(f"Could not roll back project move to {source}")
        raise
    return target


def _make_room(source, target, protected, confirm_overwrite):
    if not target.exists():
        return True
    if protected or source.samefile(target) or target.resolve() in source.resolve().parents:
        raise DestinationConflict(target)
    if not confirm_overwrite or not confirm_overwrite(target):
        return False
    shutil.rmtree(target)
    return True


def archive(project, db, settings, *, confirm_overwrite=None):
    """Return the destination, or None when an overwrite is declined."""
    source = Path(project["path"])
    _check_source(db, project, source)
    kind = project.get("project_type", "")
    meta = project.get("metadata", {})
    personal = meta.get("is_personal", False)
    directory = project_directory(settings, kind, personal, meta, archived=True)
    target = directory / source.name
    if kind == "Web" and target.is_dir() and web_archive.backup_files(target):
        # Older profiles may still store snapshots in Archive.
        directory = (directory.parent / web_archive.PROJECTS / "_Personal" if personal
                     else directory / web_archive.PROJECTS)
        target = directory / source.name
    directory.mkdir(parents=True, exist_ok=True)
    if not _make_room(source, target, kind == "Web" or db.uses_identities, confirm_overwrite):
        return None
    return _move(source, target, lambda: db.archive_project(project["id"], str(target)))


def restore(project, db, settings, *, confirm_rename=None):
    source = Path(project["path"])
    _check_source(db, project, source)
    meta = project.get("metadata", {})
    directory = project_directory(settings, project.get("project_type", ""), meta.get("is_personal"), meta)
    target = directory / source.name
    if target.exists():
        if not confirm_rename or not confirm_rename(target):
            return None
        counter = 1
        while target.exists():
            target = directory / f"{source.name}_restored_{counter}"
            counter += 1
    directory.mkdir(parents=True, exist_ok=True)
    return _move(source, target, lambda: db.unarchive_project(project["id"], str(target)))


def promote(project, db, settings, directory, *, confirm_overwrite=None, on_move=None):
    """Move an active sandbox to the directory shown in the confirmation."""
    if project.get("status") != "active" or not project.get("metadata", {}).get("is_sandbox"):
        return None
    source = Path(project["path"])
    if not source.exists():
        try:
            source = Path(existing_folder((settings.convert_to_work_drive_path(str(source)),
                                           platform_path(str(source)))))
        except Exception:
            source = platform_path(str(source))
    _check_source(db, project, source)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / source.name
    if not _make_room(source, target, db.uses_identities, confirm_overwrite):
        return None

    def save():
        db.sync_location(project["id"], str(target), str(directory), "active", False)
        db.save()

    if on_move:
        on_move()
    return _move(source, target, save)


def is_order_linked(project: Dict) -> Optional[str]:
    """Return the WooCommerce order number if this row's folder must
    keep a trailing _<order_number> suffix on rename, else None."""
    metadata = project.get("metadata", {}) or {}
    if metadata.get("physical_subtype") == "Order" and metadata.get("woo_order_number"):
        return str(metadata["woo_order_number"])
    return None


def build_new_folder_name(project: Dict, new_display_name: str, current_folder_name: str) -> str:
    """Compute the new on-disk folder name for a rename.

    Never guesses: raises ValueError if it can't derive a safe rename
    from the data available, so the caller can surface the problem
    instead of silently producing a wrong or duplicate-prone name.
    """
    safe_name = sanitize_filename(new_display_name).strip()
    if not safe_name:
        raise ValueError("New name is empty after removing invalid characters.")

    order_number = is_order_linked(project)
    if order_number:
        # Rebuild from stable DB fields rather than string-slicing the
        # old "Order_<num>" name, which has no literal trace of a human
        # name in it to anchor a replace against.
        date = project.get("date_created") or datetime.now().strftime("%Y-%m-%d")
        client = project.get("client_name", "")
        parts = [p for p in (date, client, safe_name, order_number) if p]
        return "_".join(parts)

    # Generic case: replace the trailing project-name segment in place,
    # preserving whatever date/prefix/client segments already exist.
    old_display_name, current_folder_name = composed(project.get("project_name", "")), composed(current_folder_name)
    if old_display_name and current_folder_name.endswith(old_display_name):
        prefix = current_folder_name[: -len(old_display_name)]
        return f"{prefix}{safe_name}"

    raise ValueError(
        f"Can't safely compute a new folder name: {old_display_name!r} "
        f"is not the trailing segment of {current_folder_name!r}.\n\n"
        "Rename the folder manually in Explorer, then refresh."
    )


def rename(project, display_name, db, settings_provider):
    """Preserve order-number suffixes and refuse ambiguous folder changes."""
    source = Path(existing_folder(folder_candidates(project, settings_provider)))
    if not source.exists():
        raise MissingFolder(source)
    name = build_new_folder_name(project, display_name, source.name)
    if name == source.name:
        db.rename_project(project["id"], display_name)
        return source
    target = source.parent / name
    if target.exists() and not target.samefile(source):     # it is itself when only its capitals change
        raise DestinationConflict(target)
    project_identity.check_source(db, source, project["id"])
    logger.info(f"Renaming: {source} -> {target}")
    source.rename(target)
    try:
        db.rename_project(project["id"], display_name, new_path=str(target),
                          new_base_directory=project.get("base_directory"))
    except Exception:
        try:
            if not source.exists():
                target.rename(source)
        except OSError:
            logger.exception(f"Could not roll back rename to {source}")
        raise
    return target
