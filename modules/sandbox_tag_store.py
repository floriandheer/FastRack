"""
Sandbox Tag Store
Author: Florian Dheer
Description: Lightweight JSON-backed tag store for the Sandbox file browser.
Maps normalized file/folder paths under the Sandbox root to a list of
free-form user tags. Mirrors shared_project_db.py's whole-file JSON pattern
(personal-scale data, no concurrency control needed).
"""

import os
import sys
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional

from project_paths import path_key
from shared_logging import get_logger
from shared_appdata import get_appdata_path
from shared_json_store import UnreadableJSON, read_json, write_json

logger = get_logger(__name__)


class SandboxTagStore:
    """Manages free-form tags on Sandbox files/folders in JSON format.

    Schema:
    {
        "version": "1.0.0",
        "tags": {"<normalized path>": ["tag1", "tag2"], ...}
    }
    """

    def __init__(self, store_path: Optional[str] = None):
        if store_path is None:
            app_data = get_appdata_path()
            app_data.mkdir(parents=True, exist_ok=True)
            self.store_path = app_data / "sandbox_tags.json"
        else:
            self.store_path = Path(store_path)

        self.data = self._load_or_create()

    def _create_empty(self) -> Dict:
        return {"version": "1.0.0", "tags": {}}

    def _load_or_create(self) -> Dict:
        """A damaged store is kept as sandbox_tags.json.corrupt-<time>. An
        unreadable one gives an empty store this session that is never saved
        over the file."""
        try:
            data = read_json(self.store_path, default=self._create_empty,
                             valid=lambda d: isinstance(d, dict) and isinstance(d.get("tags"), dict))
            data["tags"] = {path_key(path): tags for path, tags in data["tags"].items()}
            return data
        except UnreadableJSON as e:
            logger.error(f"Error loading sandbox tag store: {e}")
            return self._create_empty()

    def _save(self):
        try:
            write_json(self.store_path, self.data, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"Failed to save sandbox tag store: {e}")
            raise

    @staticmethod
    def normalize(path: str) -> str:
        """Normalize a path for use as a dict key (case/slash-insensitive)."""
        return path_key(os.path.normcase(os.path.abspath(path)))

    def get_tags(self, path: str) -> List[str]:
        return list(self.data["tags"].get(self.normalize(path), []))

    def set_tags(self, path: str, tags: List[str]) -> None:
        """Replace the tag list for a path. Empty list removes the entry."""
        key = self.normalize(path)
        cleaned = sorted({t.strip() for t in tags if t.strip()})
        if cleaned:
            self.data["tags"][key] = cleaned
        else:
            self.data["tags"].pop(key, None)
        self._save()

    def set_tags_bulk(self, paths: List[str], tags: List[str]) -> None:
        """Give every path in ``paths`` the same tag list with a single
        write (used to tag all versions of a document at once)."""
        cleaned = sorted({t.strip() for t in tags if t.strip()})
        for path in paths:
            key = self.normalize(path)
            if cleaned:
                self.data["tags"][key] = list(cleaned)
            else:
                self.data["tags"].pop(key, None)
        self._save()

    def moved(self, old: str, new: str) -> None:
        """A folder is somewhere else now: its tags, and those of what is in it, go along."""
        old, new, tags = self.normalize(old), self.normalize(new), self.data["tags"]
        keys = [k for k in tags if k == old or k.startswith(old + os.sep)]
        for key in keys:
            tags[new + key[len(old):]] = tags.pop(key)
        if keys:
            self._save()

    def all_tags(self, by_document: bool = False) -> Dict[str, int]:
        """tag -> number of items carrying it, most-used first isn't sorted
        here; callers sort as needed. With ``by_document`` all versions of
        a file (name_v002.ext ...) count once."""
        counts: Dict[str, int] = {}
        if by_document:
            from sandbox_versioning import group_key
            docs: Dict[tuple, set] = {}
            for path, tags in self.data["tags"].items():
                docs.setdefault(group_key(path), set()).update(tags)
            for tags in docs.values():
                for tag in tags:
                    counts[tag] = counts.get(tag, 0) + 1
            return counts
        for tags in self.data["tags"].values():
            for tag in tags:
                counts[tag] = counts.get(tag, 0) + 1
        return counts

    def paths_with_tag(self, tag: str) -> List[str]:
        return [path for path, tags in self.data["tags"].items() if tag in tags]
