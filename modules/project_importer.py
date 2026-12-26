"""Discover projects and reconcile folder changes with a project database."""
import os
import re
from typing import Dict, List, Optional

import project_identity
import quick_projects
import web_archive
from project_folder_names import ProjectFolderParser
from project_paths import composed, path_key, platform_path
from rack_settings import get_rack_settings
from shared_logging import get_logger
from shared_project_db import ProjectDatabase

logger = get_logger("project_tracker")


def _resolve_top_segment(base: str, subpath: str) -> str:
    """Resolve `subpath`'s first path segment case-insensitively against
    what's actually on disk under `base` (e.g. code says "Realtime" but
    the real folder is cased differently, or vice versa) - any remaining
    segments are left untouched. Falls back to `subpath` unchanged when
    `base` doesn't exist yet or has no case-insensitive match, so scanning
    a not-yet-created category folder is still a harmless no-op."""
    head, sep, rest = subpath.partition("\\")
    try:
        target = head.lower()
        for entry in os.listdir(base):
            if entry.lower() == target:
                head = entry
                break
    except OSError:
        pass
    return head + sep + rest


class ProjectImporter(ProjectFolderParser):
    """Scan on a snapshot, then apply the plan on the database owner thread."""

    settings_provider = staticmethod(get_rack_settings)

    @classmethod
    def snapshot(cls, db):
        """Copy the fields needed for planning before starting a scan."""
        return [
            {"id": p.get("id"), "path": p.get("path", ""), "base_directory": p.get("base_directory", ""),
             "personal": cls._row_is_personal(p)}
            for p in db.get_all_projects(status="all")
        ]

    @classmethod
    def _build_scan_directories(cls):
        """Build scan directories from settings."""
        settings = cls.settings_provider()
        active_base = settings.get_active_base()
        archive_base = settings.get_archive_base()

        def _p(base, subpath):
            """Build a scan path, tolerating a casing mismatch between the
            hardcoded category name below and the real on-disk folder."""
            return platform_path(base + "\\" + _resolve_top_segment(base, subpath))

        active = {
            # Visual
            "Visual": _p(active_base, r"Visual"),
            "Visual_Personal": _p(active_base, r"Visual\_Personal"),
            "Visual_Sandbox": _p(active_base, r"Visual\_Sandbox"),
            # Audio
            "Audio": _p(active_base, r"Audio"),
            "Audio_Personal": _p(active_base, r"Audio\_Personal"),
            "Audio_Sandbox": _p(active_base, r"Audio\_Sandbox"),
            # Physical (scan each subdirectory separately)
            "Physical_Order": _p(active_base, r"Physical\Order"),
            "Physical_Product": _p(active_base, r"Physical\Product"),
            "Physical_Project": _p(active_base, r"Physical\Project"),
            "Physical_Personal": _p(active_base, r"Physical\_Personal"),
            # RealTime
            "RealTime": _p(active_base, r"Realtime"),
            "RealTime_Personal": _p(active_base, r"Realtime\_Personal"),
            "RealTime_Sandbox": _p(active_base, r"Realtime\_Sandbox"),
            # Photo
            "Photo": _p(active_base, r"Photo"),
            "Photo_Personal": _p(active_base, r"Photo\_Personal"),
            "Photo_Sandbox": _p(active_base, r"Photo\_Sandbox"),
            # Web
            "Web": _p(active_base, r"Web"),
            "Web_Personal": _p(active_base, r"Web\_Personal"),
        }

        archive = {
            # Visual
            "Visual": _p(archive_base, r"Visual"),
            "Visual_Personal": _p(archive_base, r"Visual\_Personal"),
            "Visual_Sandbox": _p(archive_base, r"Visual\_Sandbox"),
            # Audio
            "Audio": _p(archive_base, r"Audio"),
            "Audio_Personal": _p(archive_base, r"Audio\_Personal"),
            "Audio_Sandbox": _p(archive_base, r"Audio\_Sandbox"),
            # Physical (mirror active subdirectory structure)
            "Physical_Order": _p(archive_base, r"Physical\Order"),
            "Physical_Product": _p(archive_base, r"Physical\Product"),
            "Physical_Project": _p(archive_base, r"Physical\Project"),
            "Physical_Personal": _p(archive_base, r"Physical\_Personal"),
            # RealTime
            "RealTime": _p(archive_base, r"Realtime"),
            "RealTime_Personal": _p(archive_base, r"Realtime\_Personal"),
            "RealTime_Sandbox": _p(archive_base, r"Realtime\_Sandbox"),
            # Photo
            "Photo": _p(archive_base, r"Photo"),
            "Photo_Personal": _p(archive_base, r"Photo\_Personal"),
            "Photo_Sandbox": _p(archive_base, r"Photo\_Sandbox"),
            # Web
            "Web": _p(archive_base, r"Web"),
            "Web_Personal": _p(archive_base, r"Web\_Personal"),
            "Web_Projects": _p(archive_base, rf"Web\{web_archive.PROJECTS}"),
            "Web_Projects_Personal": _p(archive_base, rf"Web\{web_archive.PROJECTS}\_Personal"),
        }

        return active, archive

    @classmethod
    def collect_folders(cls, status_callback=None, identities=False):
        """Scan the active and archive project folders without touching the
        database (safe to run on a worker thread).

        Returns (folders, scanned_roots): every parseable project folder, and
        the scan roots that were listed completely. A root that is missing or
        could not be read (drive not mounted, NAS asleep) is not in
        scanned_roots, so a sync never removes the projects under it.
        """
        try:
            settings = cls.settings_provider()
        except Exception:
            settings = None

        folders = []
        scanned_roots = []
        scan_dirs_active, scan_dirs_archive = cls._build_scan_directories()

        for status, scan_dirs in (("active", scan_dirs_active), ("archived", scan_dirs_archive)):
            for category, base_dir in scan_dirs.items():
                if not base_dir.exists():
                    continue
                is_sandbox_dir = "_Sandbox" in category
                if status_callback:
                    label = "archive" if status == "archived" else ("sandbox" if is_sandbox_dir else "active")
                    status_callback(f"Scanning {label} {category}...")
                found = []
                try:
                    for item in base_dir.iterdir():
                        if category == "Web" and item.name.casefold() == "_backups":
                            continue
                        if not item.is_dir():
                            continue
                        marker = None
                        if identities:
                            try:
                                marker = project_identity.read(item)
                            except (OSError, ValueError) as exc:
                                logger.warning(f"Cannot read identity in {item}: {exc}")
                                marker = "invalid"
                        if status == "archived" and category in ("Web", "Web_Personal"):
                            backups = web_archive.backup_files(item)
                            if backups or (backups == [] and marker is None):
                                continue
                        parsed = None
                        if marker is None and not item.name.startswith(('_', '.')):
                            parsed = cls._parse_folder_name(composed(item.name), category.replace("Web_Projects", "Web"))
                        if not parsed and marker is None:
                            continue
                        if is_sandbox_dir and marker is None and quick_projects.has_only_a_name(item.name):
                            continue            # a quick project: the Sandbox shows it
                        stored_path = str(item)
                        stored_base = str(base_dir)
                        # Active projects are stored with the work drive path
                        if status == "active" and settings:
                            stored_path = settings.convert_to_work_drive_path(stored_path)
                            stored_base = settings.convert_to_work_drive_path(stored_base)
                        found.append({
                            "path": stored_path,
                            "base_dir": stored_base,
                            "scanned_path": str(item),  # original, for the duplicate check
                            "parsed": parsed,
                            "marker": marker,
                            "status": status,
                            "is_sandbox_origin": is_sandbox_dir,
                            "is_personal_origin": "_Personal" in category,
                        })
                except Exception:
                    folders.extend(found)  # keep what was read, but this root
                    continue               # wasn't scanned completely
                folders.extend(found)
                scanned_roots.append(str(base_dir))
                if status == "active" and settings:
                    scanned_roots.append(settings.convert_to_work_drive_path(str(base_dir)))

        return folders, scanned_roots

    @staticmethod
    def _register_folder(db: ProjectDatabase, folder_info: Dict) -> str:
        parsed = folder_info["parsed"]
        return db.register_project({
            "client_name": parsed["client"],
            "project_name": parsed["project"],
            "project_type": parsed["type"],
            "date_created": parsed["date"],
            "path": folder_info["path"],
            "base_directory": folder_info["base_dir"],
            "status": folder_info.get("status", "active"),
            "notes": "",
            "metadata": {
                "is_personal": parsed.get("is_personal", False),
                "is_sandbox": folder_info.get("is_sandbox_origin", False),
                "location": parsed.get("location", ""),
                "physical_subtype": parsed.get("physical_subtype", ""),
                "physical_kind": parsed.get("physical_kind", ""),
                "woo_order_number": parsed.get("woo_order_number", ""),
            }
        }, auto_save=False)

    @classmethod
    def scan_and_import(cls, db: ProjectDatabase, status_callback=None) -> Dict:
        """
        Scan filesystem and import new projects from both active and archive.
        Projects already in the database are left as they are.

        Returns:
            Dictionary with import statistics
        """
        stats = {"scanned": 0, "imported": 0, "skipped": 0, "errors": 0}
        folders, _roots = cls.collect_folders(status_callback, db.uses_identities)

        if status_callback:
            status_callback(f"Importing {len(folders)} projects...")

        for folder_info in folders:
            stats["scanned"] += 1
            try:
                stored_path = folder_info["path"]
                scanned_path = folder_info.get("scanned_path", stored_path)
                if folder_info.get("marker") or db.get_project_by_path(stored_path) or db.get_project_by_path(scanned_path):
                    stats["skipped"] += 1
                    continue
                cls._register_folder(db, folder_info)
                stats["imported"] += 1
            except Exception:
                stats["errors"] += 1

        if stats["imported"] > 0:
            db.save()

        return stats

    @staticmethod
    def _path_key(db: ProjectDatabase, path: str) -> str:
        return path_key(db.normalize_path(path or "").rstrip("\\/")).casefold()

    @classmethod
    def plan_sync(cls, db: ProjectDatabase, snapshot: List[Dict], collected=None) -> Dict:
        """Work out what a sync would change, without changing anything.

        snapshot: copies of the database rows ({id, path, base_directory}).
        Safe to run on a worker thread when given a snapshot.

        Returns {"add": [folder_info], "move": [(project_id, folder_info)],
        "remove": [project_id]}:
          add    - folders on disk that are not in the database
          move   - a project whose folder vanished while a folder with the
                   same name appeared elsewhere (archived/restored/moved in
                   Explorer): the row keeps its id, notes and links
          remove - projects whose folder is gone from a root that was scanned
                   completely, and that no longer exist on disk
        """
        folders, roots = collected if collected is not None else cls.collect_folders(
            identities=db.uses_identities)
        plan = (cls._identity_plan(db, snapshot, folders) if db.uses_identities
                else cls._legacy_plan(db, snapshot, folders, roots))
        personal = cls._personal_fixes(db, snapshot, folders)
        if personal:
            plan["personal"] = personal
        return plan

    @staticmethod
    def _row_is_personal(row: Dict) -> Optional[bool]:
        """Whether a project row (or a sync snapshot entry) is fully personal:
        flagged and on the "Personal" client. None when the entry doesn't say."""
        if "personal" in row:
            return bool(row["personal"])
        if "metadata" not in row and "client_name" not in row:
            return None
        return (bool((row.get("metadata") or {}).get("is_personal"))
                and (row.get("client_name") or "").strip().lower() == "personal")

    @classmethod
    def _personal_fixes(cls, db, snapshot, folders) -> List[str]:
        """Projects already at a folder inside a _Personal folder that are not
        marked personal (moved there in Explorer before a sync knew to mark
        them). Only this direction: personal projects also live elsewhere."""
        rows = {cls._path_key(db, row.get("path")): row for row in snapshot}
        fixes = []
        for folder in folders:
            if not folder.get("is_personal_origin"):
                continue
            row = rows.get(cls._path_key(db, folder["path"])) or rows.get(
                cls._path_key(db, folder.get("scanned_path", folder["path"])))
            if row is not None and cls._row_is_personal(row) is False:
                fixes.append(row["id"])
        return fixes

    @classmethod
    def _legacy_plan(cls, db, snapshot, folders, roots) -> Dict:
        key = lambda p: cls._path_key(db, p)

        known = {key(row.get("path")) for row in snapshot}
        found_keys = set()
        new_folders = []
        for f in folders:
            k1, k2 = key(f["path"]), key(f.get("scanned_path", f["path"]))
            found_keys.update((k1, k2))
            if k1 not in known and k2 not in known:
                new_folders.append(f)

        root_keys = {key(r) for r in roots}
        gone = []
        for row in snapshot:
            if key(row.get("path")) in found_keys:
                continue
            if key(row.get("base_directory")) not in root_keys:
                continue  # not under a scanned root: leave it alone
            try:
                if platform_path(row.get("path", "")).exists():
                    continue  # still there (e.g. a name the scan doesn't parse)
            except OSError:
                continue
            gone.append(row)

        # Pair a vanished project with a new folder of the same name
        def name_of(path):
            return re.split(r"[\\/]", path_key(path or "").rstrip("\\/"))[-1].casefold()
        new_by_name = {}
        for f in new_folders:
            new_by_name.setdefault(name_of(f["path"]), []).append(f)
        gone_by_name = {}
        for row in gone:
            gone_by_name.setdefault(name_of(row.get("path")), []).append(row)

        moves = []
        for name, rows in gone_by_name.items():
            cands = new_by_name.get(name, [])
            if len(rows) == 1 and len(cands) == 1:
                moves.append((rows[0]["id"], cands[0]))
        moved_ids = {pid for pid, _f in moves}
        moved_folders = {id(f) for _pid, f in moves}

        return {
            "add": [f for f in new_folders if id(f) not in moved_folders],
            "move": moves,
            "remove": [row["id"] for row in gone if row["id"] not in moved_ids],
        }

    @classmethod
    def _identity_plan(cls, db, snapshot, folders):
        # A missing folder could be in transit or on a disconnected drive.
        # Never delete or pair by name when identity tracking is active.
        paths = {cls._path_key(db, p["path"]): p["id"] for p in snapshot}
        rows = {p["id"]: p for p in snapshot}
        plan = {"add": [], "move": [], "remove": []}
        claims = {}
        review = set()
        for folder in folders:
            pid = folder["marker"]
            owner = paths.get(cls._path_key(db, folder["path"]))
            if pid is None:
                if not owner:
                    plan["add"].append(folder)
                else:
                    review.add(folder["path"])
            elif pid not in rows:
                review.add(folder["path"])
            else:
                claims.setdefault(pid, []).append(folder)
        for pid, row in rows.items():
            matches = claims.get(pid, [])
            if len(matches) != 1:
                review.update(f["path"] for f in matches)
                if not matches:
                    review.add(row["path"])
                continue
            folder = matches[0]
            owner = paths.get(cls._path_key(db, folder["path"]))
            if owner == pid:
                continue
            if owner or not cls._old_location_gone(row["path"]):
                review.add(folder["path"])
                continue
            plan["move"].append((pid, dict(folder, previous_path=row["path"])))
        if review:
            plan["review"] = sorted(review)
        return plan

    @staticmethod
    def _old_location_gone(path):
        old = platform_path(path)
        try:
            old.lstat()
        except FileNotFoundError:
            return old.parent.is_dir()
        except OSError:
            pass
        return False

    @classmethod
    def apply_sync(cls, db: ProjectDatabase, plan: Dict) -> Dict:
        """Apply a plan from plan_sync. Re-checks every change against the
        database as it is now, so a plan made from an older snapshot is safe."""
        stats = {"added": 0, "moved": 0, "removed": 0}
        review = set(plan.get("review", []))

        for folder_info in plan.get("add", []):
            if db.get_project_by_path(folder_info["path"]) or \
                    db.get_project_by_path(folder_info.get("scanned_path", folder_info["path"])):
                continue
            try:
                cls._register_folder(db, folder_info)
                stats["added"] += 1
            except Exception as e:
                logger.warning(f"Sync: could not add {folder_info.get('path')}: {e}")

        for project_id, folder_info in plan.get("move", []):
            row = db.get_project_by_id(project_id)
            if row is None or db.get_project_by_path(folder_info["path"]):
                continue
            if db.uses_identities:
                try:
                    if (row["path"] != folder_info.get("previous_path")
                            or not cls._old_location_gone(row["path"])
                            or project_identity.read(platform_path(folder_info["path"])) != project_id):
                        review.add(folder_info["path"])
                        continue
                except (ValueError, OSError):
                    review.add(folder_info["path"])
                    continue
            db.sync_location(project_id, folder_info["path"], folder_info["base_dir"],
                             folder_info.get("status", row.get("status")),
                             folder_info.get("is_sandbox_origin", False),
                             folder_info.get("is_personal_origin", False))
            stats["moved"] += 1

        made_personal = 0
        for project_id in plan.get("personal", []):
            if db.get_project_by_id(project_id) is not None and db.mark_personal(project_id, auto_save=False):
                made_personal += 1
        if made_personal:
            stats["personal"] = made_personal

        remove = set(plan.get("remove", []))
        if remove and not db.uses_identities:
            stats["removed"] = db.remove_synced_projects(remove)

        if any(stats.values()):
            db.save()
        if review:
            stats["review"] = len(review)
            logger.warning(f"Review missing or conflicting project identities: {sorted(review)}")
        return stats
