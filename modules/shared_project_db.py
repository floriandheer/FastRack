"""
Shared Project Database Module

Centralized project and client tracking using JSON or opt-in SQLite storage.
Handles project registration, client management, archiving, and path normalization.
"""

import copy
import json
import uuid
import os
import sys
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional
import shutil

from shared_logging import get_logger
import project_identity
from rack_settings import get_rack_settings
from shared_appdata import get_appdata_path, project_store_dir

logger = get_logger(__name__)


class ProjectDatabase:
    """
    Manages project and client data in JSON format.

    Database schema:
    {
        "version": "1.0.0",
        "clients": [{id, name, first_seen, project_count}],
        "projects": [{id, client_id, client_name, project_name, project_type,
                      date_created, path, base_directory, status, archived_date,
                      archived_from, notes, metadata, created_at, updated_at}],
        "archive_history": [{project_id, action, timestamp, from_path, to_path}]
    }
    """

    def __init__(self, db_path: Optional[str] = None):
        """
        Initialize the project database.

        Args:
            db_path: Explicit .sqlite or .sqlite3 paths open a migrated store.
                    If None, follow the current profile's activation.
        """
        self._profile_default = db_path is None
        if db_path is None:
            # Default location (handles WSL path translation)
            app_data = get_appdata_path()
            app_data.mkdir(parents=True, exist_ok=True)
            active = project_store_dir(app_data)
            try:
                active.lstat()
            except FileNotFoundError:
                self.db_path = app_data / "project_database.json"
            else:
                # Never silently fall back to stale JSON if SQLite is damaged.
                self.db_path = active / "project_database.sqlite"
        else:
            self.db_path = Path(db_path)

        self._sqlite = self.db_path.suffix.lower() in (".sqlite", ".sqlite3")
        self.reload()
        logger.info(f"Project database loaded: {self.db_path}")

    def _create_empty_db(self) -> Dict:
        """Create an empty database structure."""
        return {
            "version": "1.0.0",
            "clients": [],
            "projects": [],
            "archive_history": []
        }

    def _validate_schema(self, data: Dict) -> bool:
        """Validate database schema."""
        required_keys = ["version", "clients", "projects", "archive_history"]
        return all(key in data for key in required_keys)

    def _backup_corrupt_db(self):
        """Backup corrupt database file."""
        if self.db_path.exists():
            backup_path = self.db_path.with_suffix('.json.bak')
            shutil.copy2(self.db_path, backup_path)
            logger.warning(f"Backed up corrupt database to: {backup_path}")

    def _load_or_create(self) -> Dict:
        """Load database from file or create new one."""
        try:
            if self.db_path.exists():
                with open(self.db_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    if self._validate_schema(data):
                        self._migrate_sandbox_status(data)
                        return data
                    else:
                        logger.error("Invalid database schema, creating new database")
                        self._backup_corrupt_db()
                        return self._create_empty_db()
            else:
                logger.info("Database file not found, creating new database")
                return self._create_empty_db()
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse database JSON: {e}")
            self._backup_corrupt_db()
            return self._create_empty_db()
        except Exception as e:
            logger.error(f"Error loading database: {e}")
            return self._create_empty_db()

    def _migrate_sandbox_status(self, data: Dict) -> None:
        """Fold legacy status='sandbox' into status='active' + metadata.is_sandbox.

        Sandbox is a flag, not a lifecycle stage. Older databases stored it as
        a third status value; collapse those rows to status='active' and set
        metadata.is_sandbox=True so the rest of the code can treat sandbox as
        orthogonal to active/archived.
        """
        changed = False
        for project in data.get("projects", []):
            if project.get("status") == "sandbox":
                project["status"] = "active"
                metadata = project.setdefault("metadata", {})
                metadata["is_sandbox"] = True
                project["updated_at"] = datetime.now().isoformat()
                changed = True
        if changed:
            logger.info("Migrated legacy sandbox status to metadata flag")
            try:
                with open(self.db_path, 'w', encoding='utf-8') as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)
            except Exception as e:
                logger.error(f"Failed to persist sandbox migration: {e}")

    @property
    def uses_identities(self):
        if not self._sqlite:
            return False
        try:
            project_identity.activation(self.db_path).lstat()
        except FileNotFoundError:
            return False
        return True

    def reload(self):
        """Reload database from disk (picks up changes made by other instances)."""
        if self._sqlite:
            import project_sqlite
            self.data = project_sqlite.snapshot(self.db_path)
            self._baseline = copy.deepcopy(self.data)
            return
        self.data = self._load_or_create()

    def _save(self):
        """Save database to file."""
        if self._sqlite:
            import project_sqlite
            new_ids = set()
            if self.uses_identities:
                new_ids = {p["id"] for p in self.data["projects"]}.difference(
                    p["id"] for p in self._baseline["projects"])
            try:
                saved = project_sqlite.commit(self.db_path, self._baseline, self.data)
            except Exception:
                self.data = copy.deepcopy(self._baseline)
                raise
            # The tracker and invoice tools may still hold a selected row.
            # Keep those references live when refreshing from the committed batch.
            self._baseline = copy.deepcopy(saved)
            for table in ("clients", "projects"):
                refs = {row["id"]: row for row in self.data[table]}
                for index, row in enumerate(saved[table]):
                    ref = refs.get(row["id"])
                    if ref is not None:
                        ref.clear()
                        ref.update(row)
                        saved[table][index] = ref
            self.data = saved
            # Only mark our own newly committed folders. A missing marker on
            # an existing path could mean it has been replaced by a copy.
            for pid in new_ids:
                folder = project_identity.folder_path(self.get_project_by_id(pid)["path"])
                try:
                    project_identity.ensure(folder, pid)
                except (OSError, ValueError) as exc:
                    logger.warning(f"Saved project without identity at {folder}: {exc}")
            return
        if self._profile_default and project_store_dir(self.db_path.parent).exists():
            raise RuntimeError("Project storage changed. Restart FastRack before saving.")
        try:
            with open(self.db_path, 'w', encoding='utf-8') as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            logger.debug("Database saved successfully")
        except Exception as e:
            logger.error(f"Failed to save database: {e}")
            raise

    # ==================== PATH MANAGEMENT ====================

    def normalize_path(self, path: str) -> str:
        """
        Normalize path to D:\\_work format (Windows style for database storage).

        Converts:
        - WSL paths (/mnt/d/...) to Windows format (D:\\...)
        - I:/ and P:/ drive letters to D:\\_work (since they are mirrors)
        - Forward slashes to backslashes

        Args:
            path: Path to normalize (e.g., "I:/Visual", "/mnt/d/_work/Active/Visual")

        Returns:
            Normalized Windows path (e.g., "D:\\_work\\Active\\Visual")
        """
        if not path:
            return path

        # A native POSIX path (macOS / Linux, not a WSL /mnt/<drive> path) is
        # stored as it is. Turning its slashes into backslashes would give a
        # path ("\\Users\\me\\_work\\...") that exists nowhere.
        if sys.platform != "win32" and path.startswith('/') and not path.startswith('/mnt/'):
            return path

        # Handle WSL paths first (e.g., /mnt/d/_work/...)
        if path.startswith('/mnt/'):
            # Extract drive letter and rest of path
            # /mnt/d/_work/... -> D:\_work\...
            parts = path.split('/')
            if len(parts) >= 3:
                drive_letter = parts[2].upper()  # 'd' -> 'D'
                rest_of_path = '\\'.join(parts[3:])  # '_work/...' -> '_work\...'
                path = f'{drive_letter}:\\{rest_of_path}'

        # Normalize slashes
        path = path.replace('/', '\\')

        # Handle mapped drive letters (e.g. I:\ -> D:\_work\Active\)
        settings = get_rack_settings()
        work_drive = settings.get_work_drive().upper()
        active_base = settings.get_active_base()
        if path.upper().startswith(work_drive + '\\'):
            path = active_base + '\\' + path[len(work_drive) + 1:]

        return path

    def translate_to_drive_letter(self, path: str, drive: str = None) -> str:
        """
        Translate active base path back to work drive letter.

        Args:
            path: Normalized path (e.g., "D:\\_work\\Active\\Visual")
            drive: Drive letter to use (default: from settings)

        Returns:
            Path with drive letter (e.g., "I:\\Visual")
        """
        if not path:
            return path

        settings = get_rack_settings()
        if drive is None:
            drive = settings.get_work_drive().rstrip(':')

        path = path.replace('/', '\\')

        active_base = settings.get_active_base().replace('/', '\\')
        if path.upper().startswith(active_base.upper() + '\\'):
            return f'{drive}:\\{path[len(active_base) + 1:]}'
        elif path.upper().startswith(active_base.upper()):
            return f'{drive}:'

        return path

    # ==================== CLIENT MANAGEMENT ====================

    def get_all_clients(self, exclude_personal: bool = False) -> List[Dict]:
        """
        Get all clients.

        Args:
            exclude_personal: If True, exclude clients named "Personal"

        Returns:
            List of client dictionaries
        """
        clients = self.data.get("clients", [])

        if exclude_personal:
            clients = [c for c in clients if c.get("name", "").lower() != "personal"]

        # Sort by name
        return sorted(clients, key=lambda x: x.get("name", "").lower())

    def add_or_update_client(self, client_name: str, is_personal: bool = False, auto_save: bool = True) -> str:
        """
        Add a new client or update existing client.

        Args:
            client_name: Name of the client
            is_personal: Whether this is a personal project
            auto_save: Whether to save after changes (set False for bulk operations)

        Returns:
            Client ID (uuid)
        """
        # Check if client already exists
        for client in self.data["clients"]:
            if client["name"].lower() == client_name.lower():
                # Update project count
                client["project_count"] = client.get("project_count", 0) + 1
                if auto_save:
                    self._save()
                return client["id"]

        # Create new client
        client_id = str(uuid.uuid4())
        new_client = {
            "id": client_id,
            "name": client_name,
            "first_seen": datetime.now().isoformat(),
            "project_count": 1,
            "is_personal": is_personal
        }

        self.data["clients"].append(new_client)
        if auto_save:
            self._save()

        return client_id

    def get_clients_for_category(self, category: str, exclude_personal: bool = False) -> List[Dict]:
        """Get clients that have projects in a specific category."""
        category_types = {
            "Visual": lambda t: t in ("GD", "FX", "VFX", "VJ") or t.startswith("Visual-"),
            "Audio": lambda t: t == "Audio" or t.startswith("Audio-"),
            "Physical": lambda t: t == "Physical",
            "RealTime": lambda t: t in ("Godot", "TD", "Resolume", "RealTime"),
            "Photo": lambda t: t == "Photo",
            "Web": lambda t: t == "Web",
        }
        type_check = category_types.get(category)
        if not type_check:
            return self.get_all_clients(exclude_personal=exclude_personal)

        client_ids = set()
        for project in self.data.get("projects", []):
            if type_check(project.get("project_type", "")):
                if project.get("client_id"):
                    client_ids.add(project["client_id"])

        clients = [c for c in self.data.get("clients", []) if c["id"] in client_ids]
        if exclude_personal:
            clients = [c for c in clients if c.get("name", "").lower() != "personal"]
        return sorted(clients, key=lambda x: x.get("name", "").lower())

    def get_client_projects(self, client_id: str) -> List[Dict]:
        """
        Get all projects for a specific client.

        Args:
            client_id: Client UUID

        Returns:
            List of project dictionaries
        """
        return [p for p in self.data["projects"] if p.get("client_id") == client_id]

    # ==================== PROJECT MANAGEMENT ====================

    def register_project(self, project_data: Dict, auto_save: bool = True) -> str:
        """
        Register a new project.

        Args:
            project_data: Dictionary with keys:
                - client_name: str
                - project_name: str
                - project_type: str (Visual-Graphic Design, Visual-Computer Graphics, Visual-VJ, Audio, Physical, RealTime-Godot, RealTime-TD, Photo)
                - date_created: str (YYYY-MM-DD)
                - path: str
                - base_directory: str
                - status: str (default: "active")
                - notes: str (optional)
                - metadata: dict (optional)
            auto_save: Whether to save after changes (set False for bulk operations)

        Returns:
            Project ID (uuid)
        """
        # Normalize paths
        path = self.normalize_path(project_data.get("path", ""))
        base_dir = self.normalize_path(project_data.get("base_directory", ""))

        # Check if project already exists
        for project in self.data["projects"]:
            if project["path"] == path:
                return project["id"]

        if self.uses_identities and project_identity.read(project_identity.folder_path(path)):
            raise ValueError("This folder already has an identity. Sync projects first.")

        # Add or update client (don't save yet if we're batching)
        client_name = project_data.get("client_name", "")
        is_personal = client_name.lower() == "personal"
        client_id = self.add_or_update_client(client_name, is_personal, auto_save=False)

        # Create new project
        project_id = str(uuid.uuid4())
        now = datetime.now().isoformat()

        new_project = {
            "id": project_id,
            "client_id": client_id,
            "client_name": client_name,
            "project_name": project_data.get("project_name", ""),
            "project_type": project_data.get("project_type", ""),
            "date_created": project_data.get("date_created", ""),
            "path": path,
            "base_directory": base_dir,
            "status": project_data.get("status", "active"),
            "archived_date": None,
            "archived_from": None,
            "notes": project_data.get("notes", ""),
            "metadata": project_data.get("metadata", {}),
            "created_at": now,
            "updated_at": now
        }

        self.data["projects"].append(new_project)

        if auto_save:
            self._save()

        return project_id

    def save(self):
        """Public method to manually save the database (for bulk operations)."""
        self._save()

    def sync_location(self, project_id, path, base_directory, status, is_sandbox, is_personal=False):
        """Stage a folder move as part of a sync or sandbox promotion.

        is_personal: the folder is now inside a _Personal folder, which makes
        the project personal. False leaves it as it was: personal projects
        also live outside _Personal (DJ sets, sandboxes, older archives).
        """
        project = self.get_project_by_id(project_id)
        if project is None:
            raise KeyError(project_id)
        now = datetime.now().isoformat()
        project["path"] = self.normalize_path(path)
        project["base_directory"] = self.normalize_path(base_directory)
        if status != project.get("status"):
            project["status"] = status
            project["archived_date"] = now if status == "archived" else None
        project.setdefault("metadata", {})["is_sandbox"] = is_sandbox
        project["updated_at"] = now
        if is_personal:
            self.mark_personal(project_id, auto_save=False)

    def mark_personal(self, project_id: str, auto_save: bool = True) -> bool:
        """Make a project personal: flag it and move it to the "Personal"
        client, so it leaves invoicing. Returns True when anything changed."""
        project = self.get_project_by_id(project_id)
        if project is None:
            raise KeyError(project_id)
        changed = False
        metadata = project.setdefault("metadata", {})
        if not metadata.get("is_personal"):
            metadata["is_personal"] = True
            changed = True
        if (project.get("client_name") or "").lower() != "personal":
            self.set_project_client(project_id, "Personal", auto_save=False)
            changed = True
        if changed:
            project["updated_at"] = datetime.now().isoformat()
            if auto_save:
                self._save()
        return changed

    def remove_synced_projects(self, ids):
        """Stage removals identified by the existing folder scanner."""
        projects = self.data["projects"]
        before = len(projects)
        projects[:] = [p for p in projects if p.get("id") not in ids]
        return before - len(projects)

    def get_all_projects(self, status: str = "active") -> List[Dict]:
        """
        Get all projects with specified status.

        Args:
            status: Filter by status ("active", "archived", or "all")

        Returns:
            List of project dictionaries
        """
        projects = self.data.get("projects", [])

        if status == "all":
            return projects
        else:
            return [p for p in projects if p.get("status") == status]

    def get_project_by_id(self, project_id: str) -> Optional[Dict]:
        """
        Get project by ID.

        Args:
            project_id: Project UUID

        Returns:
            Project dictionary or None if not found
        """
        for project in self.data["projects"]:
            if project["id"] == project_id:
                return project
        return None

    def get_project_by_path(self, path: str) -> Optional[Dict]:
        """
        Get project by path.

        Args:
            path: Project path

        Returns:
            Project dictionary or None if not found
        """
        normalized_path = self.normalize_path(path)

        for project in self.data["projects"]:
            if project["path"] == normalized_path:
                return project
        return None

    def update_project_status(self, project_id: str, status: str):
        """
        Update project status.

        Args:
            project_id: Project UUID
            status: New status ("active" or "archived")
        """
        project = self.get_project_by_id(project_id)
        if project:
            project["status"] = status
            project["updated_at"] = datetime.now().isoformat()
            self._save()
            logger.info(f"Updated project status: {project_id} -> {status}")
        else:
            logger.warning(f"Project not found: {project_id}")

    def update_project_notes(self, project_id: str, notes: str):
        """
        Update project notes.

        Args:
            project_id: Project UUID
            notes: New notes text
        """
        project = self.get_project_by_id(project_id)
        if project:
            project["notes"] = notes
            project["updated_at"] = datetime.now().isoformat()
            self._save()
            logger.debug(f"Updated project notes: {project_id}")
        else:
            logger.warning(f"Project not found: {project_id}")

    def update_project_metadata(self, project_id: str, metadata_updates: Dict, auto_save: bool = True) -> None:
        """
        Shallow-merge metadata_updates into project['metadata']. Never removes
        existing keys that aren't present in metadata_updates.

        Args:
            project_id: Project UUID
            metadata_updates: Keys to add/overwrite in the project's metadata dict
            auto_save: Whether to save after changes (set False for batch linking)
        """
        project = self.get_project_by_id(project_id)
        if not project:
            logger.warning(f"Project not found: {project_id}")
            return
        project.setdefault("metadata", {}).update(metadata_updates)
        project["updated_at"] = datetime.now().isoformat()
        if auto_save:
            self._save()
        logger.debug(f"Updated project metadata: {project_id} -> {metadata_updates}")

    def set_project_client(self, project_id: str, client_name: str, auto_save: bool = True) -> str:
        """
        Point a project at another client, found by name (case-insensitive)
        or created. Record only: the folder is never renamed or moved.

        Returns:
            The client's ID
        """
        client_name = (client_name or "").strip()
        if not client_name:
            raise ValueError("Enter a client name")
        project = self.get_project_by_id(project_id)
        if not project:
            raise ValueError("Project not found. Refresh the project list.")
        old_id = project.get("client_id")
        client_id = self.add_or_update_client(
            client_name, client_name.lower() == "personal", auto_save=False)
        for client in self.data["clients"]:
            # add_or_update_client counted this project for the new client;
            # take it off the old one (or undo the count when unchanged).
            if client["id"] == old_id:
                client["project_count"] = max(0, client.get("project_count", 0) - 1)
            if client["id"] == client_id:
                project["client_name"] = client["name"]
        project["client_id"] = client_id
        project["updated_at"] = datetime.now().isoformat()
        if auto_save:
            self._save()
        logger.info(f"Project {project_id} client -> {project['client_name']!r}")
        return client_id

    def rename_project(self, project_id: str, new_project_name: str,
                        new_path: Optional[str] = None,
                        new_base_directory: Optional[str] = None,
                        auto_save: bool = True, *, date_created: Optional[str] = None) -> None:
        """
        Update a project's display name and, if the folder was moved on disk,
        its path/base_directory. Pure record update — never touches the
        filesystem; callers must move the folder on disk first and only call
        this once the move has succeeded.

        Args:
            project_id: Project UUID
            new_project_name: New display name
            new_path: New on-disk path, if the folder was renamed/moved
            new_base_directory: New base directory, if it changed
            auto_save: Whether to save after changes
            date_created: Optional order date when merging an order and project.
        """
        project = self.get_project_by_id(project_id)
        if not project:
            logger.warning(f"Project not found: {project_id}")
            return
        project["project_name"] = new_project_name
        if date_created is not None:
            project["date_created"] = date_created
        if new_path is not None:
            project["path"] = self.normalize_path(new_path)
        if new_base_directory is not None:
            project["base_directory"] = self.normalize_path(new_base_directory)
        project["updated_at"] = datetime.now().isoformat()
        if auto_save:
            self._save()
        logger.info(f"Renamed project {project_id} -> {new_project_name!r}")

    def search_projects(self, query: str, include_archived: bool = False) -> List[Dict]:
        """
        Search projects by client or project name.

        Args:
            query: Search query (case-insensitive)
            include_archived: Include archived projects in results

        Returns:
            List of matching project dictionaries
        """
        query_lower = query.lower()
        projects = self.data.get("projects", [])

        if not include_archived:
            projects = [p for p in projects if p.get("status") == "active"]

        # Search in client_name and project_name
        results = []
        for project in projects:
            client_name = project.get("client_name", "").lower()
            project_name = project.get("project_name", "").lower()

            if query_lower in client_name or query_lower in project_name:
                results.append(project)

        return results

    # ==================== ARCHIVE OPERATIONS ====================

    def archive_project(self, project_id: str, archive_path: str):
        """
        Mark project as archived and record new path.

        Args:
            project_id: Project UUID
            archive_path: New path in archive
        """
        project = self.get_project_by_id(project_id)
        if not project:
            logger.warning(f"Project not found: {project_id}")
            return

        # Store original path for un-archiving
        original_path = project["path"]

        # Update project
        project["status"] = "archived"
        project["archived_date"] = datetime.now().isoformat()
        project["archived_from"] = original_path
        project["path"] = self.normalize_path(archive_path)
        project["base_directory"] = self.normalize_path(str(Path(archive_path).parent))
        project["updated_at"] = datetime.now().isoformat()

        # Record in archive history
        self.data["archive_history"].append({
            "project_id": project_id,
            "action": "archived",
            "timestamp": datetime.now().isoformat(),
            "from_path": original_path,
            "to_path": project["path"]
        })

        self._save()
        logger.info(f"Archived project: {project_id}")

    def unarchive_project(self, project_id: str, restored_path: str):
        """
        Mark project as active and record restored path. The sandbox flag (if
        any) lives in metadata and is preserved across archive/unarchive.

        Args:
            project_id: Project UUID
            restored_path: Restored path (typically from archived_from)
        """
        project = self.get_project_by_id(project_id)
        if not project:
            logger.warning(f"Project not found: {project_id}")
            return

        archive_path = project["path"]

        # Update project
        project["status"] = "active"
        project["archived_date"] = None
        project["path"] = self.normalize_path(restored_path)
        project["base_directory"] = self.normalize_path(str(Path(restored_path).parent))
        project["updated_at"] = datetime.now().isoformat()

        # Record in archive history
        self.data["archive_history"].append({
            "project_id": project_id,
            "action": "unarchived",
            "timestamp": datetime.now().isoformat(),
            "from_path": archive_path,
            "to_path": project["path"]
        })

        self._save()
        logger.info(f"Un-archived project: {project_id}")

    def get_archive_history(self, project_id: Optional[str] = None) -> List[Dict]:
        """
        Get archive history.

        Args:
            project_id: Optional project UUID to filter by

        Returns:
            List of archive history entries
        """
        history = self.data.get("archive_history", [])

        if project_id:
            history = [h for h in history if h.get("project_id") == project_id]

        return history


# Example usage
if __name__ == "__main__":
    # Test the database
    db = ProjectDatabase()

    # Test adding a project
    project_id = db.register_project({
        "client_name": "TestClient",
        "project_name": "TestProject",
        "project_type": "GD",
        "date_created": "2025-12-29",
        "path": "I:/Visual/2025-12-29_TestClient_TestProject",
        "base_directory": "I:/Visual",
        "notes": "Test notes"
    })

    print(f"Created project: {project_id}")
    print(f"All clients: {db.get_all_clients()}")
    print(f"All projects: {db.get_all_projects()}")
