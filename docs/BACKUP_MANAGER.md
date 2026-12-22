# FastRack Backup Manager

Select a Web project and choose **Backup Manager** in the tracker or project deck. The window lists both kinds of local ZIPs newest first.

- **Back up development** saves source files. For WordPress it saves Laragon site files and a database dump. MySQL must be running. A missing WordPress configuration or failed database dump stops the backup.
- **Back up publish folder** saves the configured local export. It does not rebuild or upload the site.
- **Verify selected** reads every ZIP member and checks its CRC. Online-only content may need to download. This checks ZIP integrity. It cannot prove a site boots or a database dump imports successfully.
- **Restore as new copy** extracts to a new directory under the destination you choose. To replace a running WordPress database and overlay site files, use **WP Backup → Restore**. Check the target site first. Database replacement is destructive.
- Archived websites can browse, verify and extract their previous backups. Restore the project before creating new ones.

## Storage and retention

The default root is `Active/Web/_Backups`. The profile's `backup_collections.sqlite` links project UUIDs to collection folders under that root. Preserve this catalog with your FastRack profile. A project rename keeps the original collection folder and ZIP name prefix. Update external Laragon links separately if their site names change. Unlinked collections remain on disk. A new project cannot silently claim a nonempty collection.

New ZIPs are written to a staging directory and read back before publication. WordPress backups must contain site files and a nonempty SQL dump. Failed checks leave existing versions intact. Rotation only considers dated ZIPs of the same type and collection. Publish uses its per-project limit. Backup Manager uses that limit for published exports and the WP Backup site limit for development. Environment backups have their own limit.

## Setup and unattended runs

From the repository root, preview current UUIDs and paths with `python -B tools/migrations/website_backups.py`. Check the links before using `python -B tools/migrations/website_backups.py --link REVIEWED_SHA256` for initial setup. Existing links are retained. The isolated rehearsal runs with `python -B tests/rehearse_website_backups.py "$env:LOCALAPPDATA\PipelineManager"` on Windows. It uses synthetic ZIPs and temporary sites.

For an optional scheduled job, use the same Python environment and Windows account as FastRack. Run `python -B tools/migrations/website_backups.py --all` for active Web development backups or `python -B tools/migrations/website_backups.py --project UUID --kind pub` for a single local export. These commands apply retention and return a nonzero exit code if any requested backup fails. No schedule is installed automatically.
