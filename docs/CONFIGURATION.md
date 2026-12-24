# Configuration Guide

Almost everything is set inside FastRack, under **Settings**. The code only needs editing to add a
tool or change what a category is.

## Where settings are stored

Settings live in your profile folder, outside the repository:

| Platform | Folder |
| --- | --- |
| Windows | `%LOCALAPPDATA%\PipelineManager` |
| macOS | `~/Library/Application Support/PipelineManager` |
| Linux | `~/.local/share/PipelineManager` |

| File | What it holds |
| --- | --- |
| `rack_config.json` | Paths, category folders, software defaults and other settings |
| `pipeline_layout.json` | Your sidebar: order, names, icons, colors, removed items |
| `config.json` | Arguments and environment variables per tool |

`setup_config.json` in the repository folder describes the computer itself: drive mappings, folders to
create and workstation apps. `install.py` and `setup_environment.py` read it. It also fills
`rack_config.json` the first time FastRack starts on Windows; after that, change paths in Settings.
See [INSTALLATION.md](INSTALLATION.md).

The profile is backed up daily; see [PROFILE_BACKUP.md](PROFILE_BACKUP.md).

## Base paths

**Settings > Paths** sets the active drive, active base, archive base and the software, hardware,
launchers and bookkeeping folders. The table below them shows the folder each category gets.

A category's folder is the active drive (or archive base) plus a subfolder. To use a different
subfolder, close FastRack and edit `categories` in `rack_config.json`:

```json
"categories": {
  "Audio": {
    "work_subpath": "Audio",
    "archive_subpath": "Audio"
  }
}
```

## Names, icons, colors and order

**Settings > Pipeline** renames, recolors, reorders and removes the sidebar items. Renaming a category
never touches its folders or projects.

The defaults are in `CATEGORIES` in [pipeline_categories.py](../modules/pipeline_categories.py). The
colors of the dark theme itself are in [shared_colors.py](../modules/shared_colors.py).

## Adding Custom Scripts

1. Create the script in `modules/`, named `PipelineScript_Category_ScriptName.py`.
2. Add an entry to `CATEGORIES` in [pipeline_categories.py](../modules/pipeline_categories.py), either in
   the category's `category_scripts` or in the `scripts` of one of its subtypes:

```python
{
    "key": "your_script",
    "name": "Your Script Name",
    "module": "PipelineScript_Category_ScriptName",  # file name without .py
    "description": "What your script does",
    "icon": "📝",
},
```

The top of that file explains the optional fields, such as `context` for tools that work on the
selected project.

To give a category a setting of its own, add a `SettingField` in
[category_settings.py](../modules/category_settings.py).

## Passwords and API keys

These are kept in Windows Credential Manager, or in the Keychain on a Mac, not in the settings files.
Enter them in the settings of the tool that uses them. Without a credential store they stay in that
tool's settings file.

## Tool settings

- **MusicBee backup**: set the library folder and the rclone remote (such as `onedrive:_Music`) in the
  tool's window.
- **Incoming invoices**: the templates that recognize a vendor are in `templates/invoice_templates/`. To
  add a vendor, create a `.yml` file with `issuer`, `keywords` and `fields.date`, for example by copying
  an existing one.

## Logs

Each tool writes a daily file such as `pipeline_2026-12-22.log` to the `logs` folder in the profile
(`~/Library/Logs/PipelineManager` on a Mac). Files older than 90 days are removed when FastRack starts.

For more detail in FastRack's own log, change `setup_logging("pipeline")` in `fastrack_hub.py` to
`setup_logging("pipeline", level=logging.DEBUG)` and import `logging` there.

## Environment variables

These replace a default location, mainly for tests:

| Variable | Replaces |
| --- | --- |
| `FASTRACK_APPDATA` | The profile folder, with the logs |
| `FASTRACK_PIPELINE_LAYOUT` | The path of `pipeline_layout.json` |

## See Also

- [README.md](../README.md) - Main documentation
- [INSTALLATION.md](INSTALLATION.md) - Installation guide and troubleshooting
