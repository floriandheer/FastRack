"""Move the reviewed personal Web and Laragon backup folders offline, by rename only."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "modules"))
import project_identity
import web_archive


def inventory(base):
    result = {}
    for group in ("_Personal", "_env"):
        directory = base / group
        if directory.resolve(strict=True) != directory or not directory.is_dir():
            raise ValueError(f"Unexpected directory: {directory}")
        files = []
        if group == "_Personal":
            for folder in sorted(directory.iterdir()):
                backups = web_archive.backup_files(folder)
                if (backups is None or folder.resolve(strict=True) != folder
                        or project_identity.read(folder) is not None):
                    raise ValueError(f"Not a backup-only directory: {folder}")
                result[str(folder.relative_to(base))] = folder.stat().st_ino
                files.extend(backups)
        else:
            for item in sorted(directory.iterdir()):
                if (not re.fullmatch(r"env_laragon_\d{4}-\d{2}-\d{2}_\d{6}\.zip", item.name)
                        or not item.is_file() or item.resolve(strict=True) != item):
                    raise ValueError(f"Unexpected environment file: {item}")
                files.append(item)
        for file in files:
            info = file.stat()
            result[str(file.relative_to(base))] = [info.st_ino, info.st_size, info.st_mtime_ns]
    return result


def relocate(profile, expected=None):
    config = json.loads((profile / "rack_config.json").read_bytes())
    drives = config["drives"]
    web = config.get("categories", {}).get("Web", {})
    source = Path(drives["archive_base"]) / web.get("archive_subpath", "Web")
    active = Path(drives["active_base"]) / web.get("work_subpath", "Web")
    dest = active / "_Backups"
    if (source.resolve(strict=True) != source or active.resolve(strict=True) != active
            or source.stat().st_dev != active.stat().st_dev or source == active):
        raise ValueError("Expected distinct local Web paths on one volume")
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    settings = profile / "web_devbackup_config.json"
    original = settings.read_bytes()
    prefs = json.loads(original)
    if prefs.get("backup_root") and Path(prefs["backup_root"]) != source:
        raise ValueError("Custom backup root requires review")
    entries = inventory(source)
    plan = dict(source=str(source), destination=str(dest), entries=entries,
                settings_sha256=hashlib.sha256(original).hexdigest())
    digest = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    report = dict(sha256=digest, source=str(source), destination=str(dest),
                  sites=[k for k, v in entries.items() if isinstance(v, int)],
                  files=sum(isinstance(v, list) for v in entries.values()))
    if expected is None:
        return report
    if expected != digest:
        raise ValueError("Inventory or settings changed since review")
    recovery = Path(tempfile.mkdtemp(prefix="web-move-", dir=profile / "project_backups"))
    (recovery / "inventory.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    (recovery / settings.name).write_bytes(original)
    prefs["backup_root"] = ""  # track the active Web root, even if it changes later
    staged = recovery / "new-settings.json"
    staged.write_text(json.dumps(prefs, indent=2, ensure_ascii=False), encoding="utf-8")
    if json.loads(staged.read_bytes()) != prefs or (recovery / settings.name).read_bytes() != original:
        raise ValueError("Cannot verify saved settings")
    dest.mkdir()
    moved = []
    try:
        for group in ("_Personal", "_env"):
            (source / group).rename(dest / group)
            moved.append(group)
        if inventory(dest) != entries or settings.read_bytes() != original:
            raise ValueError("Verification failed")
        staged.replace(settings)
    except Exception:
        for group in reversed(moved):
            if (source / group).exists():
                raise FileExistsError(source / group)
            (dest / group).rename(source / group)
        dest.rmdir()  # empty only
        raise
    return dict(report, recovery=str(recovery))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("--apply", metavar="REVIEWED_SHA256")
    args = parser.parse_args()
    print(json.dumps(relocate(args.profile, args.apply), indent=2))
