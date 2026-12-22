# Profile backup

FastRack keeps its own data in the profile folder: `%LOCALAPPDATA%\PipelineManager` on Windows, `~/Library/Application Support/PipelineManager` on a Mac. That folder holds what exists nowhere else: the invoice registry with its gapless numbering, the project database (clients, stars, workflow ticks, notes), contacts, project activity and every setting. It is on the local disk, outside the synced work folder.

Once a day FastRack saves a copy of the whole profile, except the logs, as one zip file in the synced work folder:

```
D:\_work\_PIPELINE\_Backup\FastRack\<computer name>\FastRack-profile-20261221T213000Z.zip
```

The time in the file name is UTC. Each computer writes to its own folder, so the PC and the Mac never replace or delete each other's backups. The newest 30 are kept.

## When it runs

A minute after FastRack starts, and every hour while it is open, FastRack checks whether this computer's newest backup is more than a day old. If it is, FastRack makes a new one in the background. The status log shows each new backup. A failure, for example a missing backup folder, is shown once until the next backup works.

## Settings

Settings > General > **Profile Backup**:

- **Back up the FastRack profile once a day** turns it on or off. It is on by default.
- **Backup folder** is where the computer folders go. Leave it empty for the default `<work folder>\_PIPELINE\_Backup\FastRack`. The default is only used when the `_PIPELINE` folder exists. On a computer without it, nothing is backed up until you choose a folder.
- **Keep** sets how many of this computer's backups are kept (30 by default). Older ones are deleted. Only files named `FastRack-profile-*.zip` are ever deleted.
- **Back up now** makes a backup right away. **Open folder** shows this computer's backups.

## What a backup contains

- Every file in the profile except the `logs` folder.
- Databases are copied with SQLite's backup function, which gives a complete, consistent copy while FastRack is writing, including changes still in the `-wal` file. Each copy must pass an integrity check, or the backup fails.
- `manifest.json` lists every file with its size and SHA-256 checksum, plus the computer and FastRack version.

The zip is written under a temporary name (`.zip.partial`). FastRack then reads it back, checks it against the manifest and only then gives it its final name, so the folder never holds a half-written backup. A settings file another program keeps locked is left out, listed under `skipped` in the manifest and mentioned in the status log. A database that cannot be copied fails the whole backup.

Passwords and API keys, such as Publish Static's FTP passwords and the WooCommerce keys, are not in the profile. They are in Windows Credential Manager (on a Mac, the Keychain), so they are not in the backup either. After restoring onto another computer, enter them again in the tools' settings. Backups made before 2026-12-22 still contain them as plain text, so keep the backup folder as private as the profile.

## Restore

1. Close FastRack and every FastRack tool.
2. Rename the current profile folder, for example to `PipelineManager.before-restore`, so nothing is lost.
3. Create an empty `PipelineManager` folder and unzip the backup into it. Leave out `manifest.json`.
4. Start FastRack.

To get back a single file, such as `global_invoice\invoices.sqlite`, close FastRack and replace only that file. Delete any `invoices.sqlite-wal` and `invoices.sqlite-shm` files next to it first.
