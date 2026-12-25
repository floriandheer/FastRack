# Static Site Publisher

Upload Staatic-exported static sites to FTP via WinSCP, sync DokuWiki content, and create dated archives.

## Overview

The publishing workflow for **floriandheer.com** and **hyphen-v.com** involves:

1. Exporting WordPress to static HTML via Staatic (in Laragon)
2. Uploading the export to the live server via FTP
3. Synchronizing DokuWiki content (floriandheer.com only)
4. Creating a dated zip archive

This script automates steps 2-4.

## Prerequisites

- **WinSCP** installed (portable or full install) - [winscp.net](https://winscp.net/)
- FTP/SFTP credentials for each site
- Staatic export already completed in the `03_publish/{site}` folder

## Configuration

Open **Settings > Websites** in FastRack (Ctrl+,), or Settings in the window of Publish, to configure:

- **FTP credentials** (host, username, password, remote path) for each site
- **WinSCP path** - auto-detected from common install locations, or set manually
- **Export directory** - defaults derived from work drive (`I:\Web\_Personal\{site}\03_publish\{site}`)
- **Wiki latest directory** - (floriandheer only) local copy of wiki content

Configuration is stored at:
```
%LOCALAPPDATA%\PipelineManager\web_publish_config.json
```

Each site's FTP password is not in that file. It is kept in Windows Credential Manager (on a Mac, the Keychain) as `FastRack:publish_static/<site>/ftp_password`, and its field in the file stays empty. A password from an older version is moved there the first time Publish Static opens.

**Protocol:** `ftpes` (FTP over TLS) is the default for new sites, and `sftp` is also available. Plain `ftp` sends the password and the files unencrypted; Settings and the publish log say so when a site uses it. If a host doesn't support TLS, keep `ftp`. If WinSCP rejects the host's certificate (common on shared hosting, where the certificate names the provider rather than your domain), the publish log shows WinSCP's message.

## Workflow

**Publish** in the Selected Project panel starts right away and runs in the bar at the bottom of FastRack: which step it is on, how many files are uploaded, and one line when it is done. A click on that line shows the whole log, with **Stop** and **Run again**. Stopped during the upload, the next Publish finishes it; until then the site online is half new. A right-click on Publish opens its window, for the settings or to publish another site. The window opens by itself when no site has the name of the project's folder, when the login isn't filled in yet, or when WinSCP isn't found.

### Sites inside a site

The upload makes the folder online the same as the export, so it removes what is only online. Folders in there that belong to
another site are left alone; the log names them. FastRack knows them from the remote path of the other sites in Settings, from
the website address of each project, and from *Put under* in the project's More menu. A site that FastRack doesn't know is not
protected. When two sites have the same server, login and remote path, nothing is uploaded.

### floriandheer.com (with DokuWiki)

| Step | Action | Details |
|------|--------|---------|
| 1 | **Validate** | Check paths, WinSCP, FTP credentials |
| 2 | **FTP Upload** | `synchronize remote` excluding `/wiki/` |
| 3 | **Copy wiki** | Copy `_wiki_latest` into export dir as `wiki/` |
| 4 | **Sync wiki** | `synchronize local` to pull online DokuWiki changes |
| 5 | **Update _wiki_latest** | Copy synced wiki back to `_wiki_latest` |
| 6 | **Publish Backup** | Zip entire export (static + wiki) |

### hyphen-v.com (no wiki)

| Step | Action | Details |
|------|--------|---------|
| 1 | **Validate** | Check paths, WinSCP, FTP credentials |
| 2 | **FTP Upload** | `synchronize remote` (full) |
| 3 | **Publish Backup** | Zip export directory |

## Wiki Management

The DokuWiki on floriandheer.com is maintained online only. The `_wiki_latest` folder stores a local snapshot used to keep the static export in sync.

### Folder structure

```
I:\Web\_Personal\floriandheer\
    _wiki_latest\           <-- local wiki snapshot
        data/
        lib/
        conf/
        ...
    03_publish\floriandheer\
        index.html          <-- Staatic export
        ...
        wiki\               <-- copied from _wiki_latest, then synced
            data/
            lib/
            ...
```

### Sync cycle

1. The Staatic export never includes wiki content
2. Script copies `_wiki_latest` into the export as `wiki/`
3. Script pulls any online changes via `synchronize local`
4. Updated wiki is copied back to `_wiki_latest` for next time

### First-time setup

If `_wiki_latest` doesn't exist, the script prompts you to either:
- **Download from server** - pulls wiki content from the live site
- **Browse folder** - select an existing local wiki folder

## Website backups

Publish saves a verified copy of the export after upload. When a development folder is present it also creates a development backup. WordPress development backups require a working database dump. A backup failure can occur after the upload has completed. Use **Web → Backup Manager** to retry a local backup without uploading again.

The default location is `Active/Web/_Backups`. Personal sites use `_Personal/<site>` and client sites use `<site>`. Published and development ZIPs have separate retention limits by type. The publisher uses its configured maximum for each type.

See [Backup Manager](docs/BACKUP_MANAGER.md) for identity links, verification, restoring a copy and unattended runs.

## Troubleshooting

**WinSCP not found**
- Install WinSCP and ensure `winscp.com` is in the install directory
- Or set the path manually in Settings

**FTP upload fails**
- Verify credentials in Settings with **Test login**
- Check that the remote path is correct
- Review the output log for WinSCP error messages

**Wiki sync fails**
- Ensure the wiki remote path matches the server layout (default: `/wiki`)
- Check that DokuWiki is accessible on the live server

**Backup too large**
- The script zips the entire export directory including wiki
- Clean up unnecessary files from the export before publishing
