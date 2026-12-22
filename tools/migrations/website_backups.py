"""Review or link collections, or run local website backups from a scheduler."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "modules"))
from shared_appdata import get_appdata_path
from project_sqlite import snapshot
from PipelineScript_Web_DevBackup import DevBackupConfig
import web_backups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--link", metavar="REVIEWED_SHA256")
    action.add_argument("--all", action="store_true", help="Back up active websites locally")
    action.add_argument("--project", metavar="UUID")
    parser.add_argument("--kind", choices=("pub", "dev"), default="dev")
    args = parser.parse_args()
    profile = get_appdata_path()
    projects = snapshot(profile / "projects-sqlite/project_database.sqlite")["projects"]
    if not args.all and not args.project:
        result = web_backups.connect_existing(
            projects, profile, DevBackupConfig().get_backup_root(), args.link)
        print(json.dumps(result, indent=2))
        return 0
    sites = [p for p in projects if p["project_type"] == "Web" and p["status"] == "active"
             and (args.all or p["id"] == args.project)]
    if not sites:
        parser.error("No matching active Web project")
    failed = False
    for site in sites:
        try:
            print(site["project_name"], web_backups.create(site, args.kind, print))
        except Exception as exc:
            failed = True
            print(site["project_name"], exc, file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
