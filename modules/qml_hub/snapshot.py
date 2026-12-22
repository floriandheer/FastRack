"""A throwaway copy of the profile files the hub reads with --copy.

Everything FastRack's modules save goes to this copy, so the hub can't
change the real settings or project store. Call use_snapshot() before
importing any FastRack module: several work out their paths at import time.
"""
import atexit
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULES = ROOT / "modules"

# Only what the hub's project views need: no invoices, passwords or tool configs.
FILES = ("path_config.json", "pipeline_layout.json", "tracker_settings.json", "project_activity.json",
         "rack_config.json", "config.json", "data_map.json", "sandbox_settings.json", "sandbox_tags.json",
         "contact-roles-v1.enabled", "project_database.json")


def use_snapshot() -> Path:
    sys.path.insert(0, str(MODULES))
    from shared_appdata import get_appdata_path, project_store_dir
    source = get_appdata_path()
    copy = Path(tempfile.mkdtemp(prefix="fastrack_qml_"))
    atexit.register(shutil.rmtree, copy, ignore_errors=True)
    for name in FILES:
        if (source / name).is_file():
            shutil.copy2(source / name, copy / name)

    store = project_store_dir(source)
    if store.is_dir():
        target = project_store_dir(copy)
        target.mkdir()
        for item in store.iterdir():
            if item.suffix == ".sqlite":
                # SQLite's own backup: right even while FastRack is writing.
                src = sqlite3.connect(f"{item.as_uri()}?mode=ro", uri=True)
                dst = sqlite3.connect(target / item.name)
                try:
                    src.backup(dst)
                finally:
                    src.close()
                    dst.close()
            elif item.is_file() and not item.name.endswith(("-wal", "-shm")):
                shutil.copy2(item, target / item.name)

    os.environ.update(
        FASTRACK_APPDATA=str(copy), FASTRACK_SECRETS="memory",
        FASTRACK_PIPELINE_LAYOUT=str(copy / "pipeline_layout.json"),
        FASTRACK_INVOICE_DB=str(copy / "invoices.sqlite"),
        FASTRACK_DRAFTS_DIR=str(copy / "invoice_drafts"))
    return copy
