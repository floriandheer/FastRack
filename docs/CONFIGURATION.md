# Configuration Guide

Open **Settings** with **Ctrl+,** (**⌘,** on a Mac). Start with [Paths](#base-paths) to choose
where projects go, or [Sidebar](#names-icons-colors-and-order) to change how categories appear.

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
| `global_invoice/config.json` | Company details and invoice settings for Business |
| `startup_apps.json` | Apps to open at Windows sign-in and where to place their windows |

`setup_config.json` in the repository folder describes drive mappings, folders to create and workstation
apps. On Windows it can supply the initial values for `rack_config.json`. Use it for
[workstation setup](INSTALLATION.md#full-workstation-setup) and change everyday paths in Settings.

Check **Settings → General → Profile Backup** to see where daily backups go. If your work folder
has no `_PIPELINE` directory, choose a backup folder to enable [profile backups](PROFILE_BACKUP.md).
Back up your project files separately.

## Base paths

Under **Settings → Paths**, set **Active drive** to your project root and **Active folder** to its
full path. If you have no mapped drive, use the same full path for both. Choose **Archive folder**
for finished projects. Check the resulting paths under **Folder of each category**.

Under **NAS**, fill in the name or IP address of your NAS, like `\\NAS` or `192.168.1.20`. **Web interface** may stay empty
for a Synology on its usual port. Then open either one under **NAS** in the list of the Data Manager, or type `nas` in **Ctrl+K**.

A category's folder is the active drive (or archive base) plus a subfolder. To use a different
subfolder, close FastRack and edit `categories` in `rack_config.json`. This example shows the Audio entry inside the existing file.

```json
{
  "categories": {
    "Audio": {
      "work_subpath": "Audio",
      "archive_subpath": "Audio"
    }
  }
}
```

## Names, icons, colors and order

**Settings → Sidebar** lets you rename, recolor, reorder and remove sidebar items. Renaming a category
never touches its folders or projects.

The defaults are in `CATEGORIES` in [pipeline_categories.py](../modules/pipeline_categories.py). The
colors of the dark theme itself are in [shared_colors.py](../modules/shared_colors.py).

## Business and invoices

Open **Business** with **Shift+B**. If you see **Business could not start** and the message says
`config.json` is missing, follow these steps. The packages-only install skips this file.

1. Open your [profile folder](#where-settings-are-stored) and create the `global_invoice` folder if needed.
2. Copy the [invoice template](../modules/invoice_manager/core/config.json.example) into that folder
   as `config.json`. Keep any existing file. The full installer's environment step normally creates it.
3. Edit the company entries in the copy. Replace the sample name, address, tax and bank details before issuing invoices.
4. Return to Business and press **F5** to reload. Select a client project in its category and press **Shift+C** to open Compose.

## Windows startup apps

Open **Settings → Startup apps** to choose programs, launch order, monitors, virtual desktops and
window positions. **Another program…** adds an app outside the list. **From the old Startup folder…**
imports shortcuts grouped by desktop.

Use **Try it now** to launch the apps immediately. **Put windows in place** moves windows that are
already open. To run the list at sign-in, enable **Open the apps below** and choose **Add it to Windows**.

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
