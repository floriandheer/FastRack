# Project database migration

Profiles use JSON until activated. Once the profile contains `projects-sqlite`, FastRack uses `projects-sqlite/project_database.sqlite` and stops updating the original JSON. A missing or unreadable database inside that directory fails to open. Keep the directory in place and use the updated FastRack code for every writer. The offline migration commands do not start the hub, scan project directories or create identity files. The normal hub scanner still removes records for missing folders under successfully scanned roots.

## Check a snapshot

Run these examples from the repository root in PowerShell. Use Python with SQLite generated columns and JSON functions (tested with SQLite 3.45.3). The check reads the source directly and runs the import in memory.

```powershell
$source = Join-Path $HOME 'AppData\Local\PipelineManager\project_database.json'
python -B tools/migrations/migrate_projects.py check $source
```

The importer accepts FastRack JSON version 1.0.0 with active or archived projects. It preserves IDs, original paths, client counts, ordering, metadata, history and extra fields. Repeated folder names and inconsistent client counts are reported without changing them. Invalid IDs, duplicate IDs, duplicate full paths, unsupported statuses and broken client references stop the import.

## Create an isolated copy

Use an existing private local directory outside the repository and synced folders. Close all writers before making a final snapshot. For a rehearsal use a disposable source copy.

```powershell
$output = Join-Path $env:LOCALAPPDATA 'FastRackMigration'
New-Item -ItemType Directory -Force -Path $output
python -B tools/migrations/migrate_projects.py migrate $source $output
```

Each run creates a separate UTC-stamped directory. The tool verifies a byte-for-byte backup and SHA-256 checksum, imports within a transaction, checks SQLite integrity and foreign keys, reopens the database, compares every field and checks that the original bytes have not changed. Only then does it publish the final filename. Expect the following files on success.

- `project_database.json.bak` holds the original source bytes.
- `project_database.sqlite` is the verified working copy.
- `report.json` contains the source checksum and aggregate results.

A failed run can leave a backup or staging file. Never use `unverified.tmp` as a working database. Investigate the error and retry in a fresh run. The report describes the snapshot at import time. Subsequent JSON edits are independent. There is no dual writing or automatic cutover.

## Exercise and export the SQLite copy

Pass the verified filename to `ProjectDatabase(db_path=path)` in a test. Explicit `.sqlite` and `.sqlite3` paths also work before activation. Missing SQLite files fail to open. Use one instance per worker and call `reload()` to refresh a snapshot between operations. Stage related changes with `auto_save=False` and finish with `save()`. Each save acquires the SQLite writer lock and merges independent fields and metadata keys. A conflicting edit raises `WriteConflict` and rolls back the batch. Reload and review before retrying. This transaction covers database changes only. File moves are separate operations.

To export subsequent edits for a rollback rehearsal, set `$run` to the directory printed by the successful migration.

```powershell
python -B tools/migrations/migrate_projects.py export (Join-Path $run 'project_database.sqlite') (Join-Path $run 'export.json')
python -B tools/migrations/migrate_projects.py check (Join-Path $run 'export.json')
```

Export requires a new file and refuses to overwrite an existing one. Keep the backup for the pre-migration state. Use an export for changes made since migration. Neither command replaces the live JSON.

## Rehearse and activate one profile

Close FastRack and all other writers. The Tk rehearsal uses temporary project folders, redirects the copied paths and disables external workers. Run it with an empty dataset and with the existing profile. Stop on any error.

```powershell
$profilePath = Split-Path $source
$report = python -B tools/migrations/migrate_projects.py check $source | ConvertFrom-Json
python -B tests/rehearse_project_ui.py
python -B tests/rehearse_project_ui.py $profilePath
```

After both runs pass, activate the original, unmodified paths. This checks the source digest again, preserves both formats under `project_backups` and publishes a separate working database. The tool refuses to replace an existing activation.

```powershell
python -B tools/migrations/migrate_projects.py activate $profilePath --expected-sha256 $report.source_sha256
```

For rollback, stop all writers and export **the active database** to a new JSON file using the export and check commands above with `$run = Join-Path $profilePath 'projects-sqlite'`. Preserve the original JSON under a separate name. Copy the verified export to the profile's `project_database.json`, verify the bytes, then move the entire `projects-sqlite` directory to a separate safe location before reopening FastRack. Simply removing the directory would expose stale data.

## Phase 4 project identity files

After SQLite activation, close the Hub and other writers. Run the UI rehearsal above using the profile. It reads a SQLite snapshot and uses temporary folders, including for manual rename, archive and restore checks. Then inspect the read-only preflight before applying its exact digest.

```powershell
$check = python -B tools/migrations/activate_project_identities.py $profilePath | ConvertFrom-Json
$check
python -B tools/migrations/activate_project_identities.py $profilePath --apply $check.sha256
python -B tools/migrations/activate_project_identities.py $profilePath
```

Each project root gets a hidden `.fastrack.json` containing only version 1 and the existing project UUID. From PowerShell in a project folder use `Get-Item -Force .fastrack.json` or `Get-Content -Force .fastrack.json`. Include hidden files in backups and transfers. Existing files are never replaced. If interrupted before activation, keep the Hub closed, resolve any reported conflict and repeat preflight. Matching files are reused.

Keep the adjacent `project_database.sqlite.identities-v1` file with the active SQLite database. Its presence enables identity-aware sync and automatic marking of newly registered projects. Without it, legacy scanning can remove missing rows. Older FastRack builds and JSON rollback do not support identity matching.

After a manual move or rename, press F5. The scanner checks immediate project folders in the configured category, personal and sandbox locations under Active and Archive. It preserves the display name and links, updates the path and tracks archive and sandbox location. Use FastRack Rename to change the display name. Projects moved outside scanned locations stay registered at the last known path. Return them to a scanned location with the marker intact to reconnect.

Missing, invalid, unknown and duplicate IDs trigger review in the tracker and logs. A move requires one matching marker, a free destination in the database, and a readable original parent with the old folder gone. Keep only the intended copy in scanned locations. Do not copy a marker into an independent new project. Correct the conflict before retrying sync. Unmarked new folders can still be imported by filename.

## Website backups and archived projects

Publish Static and Dev Backup share `Active/Web/_Backups`. Personal sites use `_Personal/<site>`, client sites use `<site>` and Laragon environment backups use `_env` beneath that root. The empty `backup_root` setting tracks the configured active Web directory. An explicit custom root in Dev Backup applies to both tools. The tracker skips the backup tree.

Archiving a website moves the complete project to `Archive/Web/<site>` or `Archive/Web/_Personal/<site>`. Restore moves it back to Active. Both operations preserve the project ID. The scanner still recognizes earlier `_Projects` locations and skips legacy backup-only and empty unmarked folders. If a legacy ZIP collection occupies the archive destination, FastRack uses the separate `_Projects` path to avoid replacing it.

For existing false registrations, close all FastRack writers. Run the read-only report, review the exact paths, IDs and file lists, then apply only the reviewed digest.

```powershell
$plan = python -B tools/migrations/separate_web_backups.py $profilePath | ConvertFrom-Json
$plan.collections | Format-List
python -B tools/migrations/separate_web_backups.py $profilePath --apply $plan.sha256
```

The one-time cleanup requires identity mode. It skips mixed folders and empty folders without a matching active site. It stops on conflicting IDs, archive history, notes or extra metadata. It saves an SQLite snapshot, the six former identity files for the original rollout, and a collection inventory with active project links where available under `project_backups/web-collections-*`. It removes only the reviewed false registrations and their project markers and recalculates counts for affected clients. The ZIP files and original JSON are outside the write set.

For immediate recovery before further edits, stop all writers, preserve the current database, restore the saved SQLite snapshot and restore each missing marker from its corresponding former ID in `collections.json` using `project_identity.ensure`. Never replace a live database with an older snapshot after new edits without reconciling them first.

For the original layout with only personal site collections and Laragon backups, run the following after separating false registrations. Stop all writers. Check the source, destination, site list and file count. Confirm that synchronized folders share a sync root. The move requires a single volume and an absent destination. It renames the entire reviewed `_Personal` and `_env` directories, verifies file IDs, sizes and timestamps, and preserves the previous settings and inventory in `project_backups/web-move-*`. It leaves `_OLD` and any other archive directories alone.

```powershell
$move = python -B tools/migrations/relocate_web_backups.py $profilePath | ConvertFrom-Json
$move
python -B tools/migrations/relocate_web_backups.py $profilePath --apply $move.sha256
```

## Regression tests

```powershell
python -B -m pytest -p no:cacheprovider -q tests/test_project_migration.py tests/test_project_sync.py
```
