"""Check or enable project identity files for one offline SQLite profile."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "modules"))
import project_identity as identity
import project_sqlite


def rollout(profile, expected=None):
    database = profile / "projects-sqlite" / "project_database.sqlite"
    drives = json.loads((profile / "rack_config.json").read_bytes())["drives"]
    roots = {status: identity.folder_path(drives[key]).resolve(strict=True)
             for status, key in (("active", "active_base"), ("archived", "archive_base"))}
    rows = project_sqlite.snapshot(database)["projects"]
    targets = {}
    seen = set()
    existing = 0
    for row in rows:
        folder = identity.folder_path(row["path"])
        root = roots[row["status"]]
        resolved = folder.resolve(strict=True)
        if (not folder.is_absolute() or resolved != folder or root not in resolved.parents
                or len(resolved.relative_to(root).parts) < 2 or resolved in seen):
            raise ValueError(f"Unexpected or repeated project directory: {folder}")
        seen.add(resolved)
        pid = identity.validate(row["id"])
        current = identity.read(folder)
        if current is not None:
            if current != pid or not identity.hidden(folder / identity.NAME):
                raise ValueError(f"Conflicting or visible marker: {folder}")
            existing += 1
        targets[pid] = folder
    digest = hashlib.sha256(project_sqlite.encode(rows).encode()).hexdigest()
    result = dict(sha256=digest, projects=len(rows), existing=existing, created=0)
    if expected is None:
        return result
    if expected != digest:
        raise ValueError("Projects changed since preflight")
    flag = identity.activation(database)
    if flag.exists() and existing != len(rows):
        raise ValueError("Missing identities after activation require manual review")
    for pid, folder in targets.items():
        result["created"] += identity.ensure(folder, pid)
    if project_sqlite.snapshot(database)["projects"] != rows:
        raise ValueError("Database changed during rollout")
    for pid, folder in targets.items():
        if identity.read(folder) != pid or not identity.hidden(folder / identity.NAME):
            raise ValueError(f"Verification failed: {folder}")
    if not flag.exists():
        flag.open("xb").close()
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("--apply", metavar="CHECKED_SHA256")
    args = parser.parse_args()
    print(json.dumps(rollout(args.profile, args.apply), indent=2))
