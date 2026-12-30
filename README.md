# FastRack

A professional pipeline management system for production workflows with GUI.

## Overview

FastRack is a Pipeline-Manager: a toolkit designed to streamline various production processes. It provides an intuitive interface for managing projects across multiple domains including audio production, visual design, web development, photography, and business operations.

### Key Features

- **Professional GUI Interface** - Light and dark interface, drawn by Qt Quick
- **Your Project Comes Along** - Select a project once: the Sandbox and a new invoice open for that project, [by mouse or keyboard](#your-project-comes-along)
- **Made for the Keyboard** - Every place and tool is one or two keys away, see the [shortcuts](#keyboard-shortcuts)
- **Multi-Domain Support** - Handles audio, visual, web, photography, and business workflows
- **Automated Folder Structures** - Create standardized project folders for each domain
- **Backup & Sync Tools** - Automated backup and synchronization utilities
- **Extensible Architecture** - Modular design for easy additions and customizations

## Your Project Comes Along

Select a project once and it stays with you, whether you use the mouse or the keyboard. You never have to look it up again
in the next place.

![A project selected in Web, and the invoice that Shift+C starts for it](docs/project-comes-along.png)

*Select a project in Web, press **Shift+C**, and the invoice has its client and its name.*

| From your project | Key | What you get |
|-------------------|-----|--------------|
| Its sandbox | **Shift+S** | The Sandbox, open on the category of your project. Once more: the general sandbox |
| A new invoice | **Shift+C** | Compose, with the client and name of your project filled in (client work only) |
| Business | **Shift+B** | Business, with your project in a bar at the top |
| Back again | **Backspace** | Your project, selected in its category |

**Walking there with the arrows works too.** Up and Down on the strip at the left show each category you pass, but your project stays
the one you came with. The bar at the bottom says so: *Still with Bakery website*. For example, from a project in Web you walk up past
every other category to the Sandbox, and it opens on Web.

**Your project changes when you go into another category:** press **D** or **Right**, press its letter (such as **Shift+V**), or click it.
Doing something with a project there, such as opening its folder, counts too.

## Screenshots

![FastRack Interface](docs/screenshot-2026-04-27.png)

## Installation

### Prerequisites (one-time, ~2 minutes)

You need **Python** and **git** on the machine before `install.py` can run. Open Command Prompt - press **Start**, type **`cmd`**, press Enter - then:

1. Type:
```
   python
```
   Windows opens the Microsoft Store on the Python page; click **Get**.
   
2. Type the following to install git:
```
   winget install Git.Git -e
```
   *If you get "winget is not recognized"*: install **App Installer** from the Microsoft Store first, then retry.
   
3. Close the window and open a fresh `cmd` so the new tools land on PATH.

Then continue with the one-command install below.

### One command (recommended)

```bash
git clone https://github.com/floriandheer/FastRack.git
cd FastRack
python install.py
```

`install.py` is a friendly first-run installer that walks you through seven steps:

1. **Prerequisites check** verifies Python, pip, and git are present (install them via the section above if not)
2. **Python packages** `pip install -r requirements.txt`
3. **External tools** FFmpeg, FLAC, rclone (offers a winget install on Windows)
4. **Environment** folders, `subst` drive mappings (with registry persistence, no admin needed), Synology checks, pipeline config
5. **Workstation apps** KeePassXC, Synology Drive, browser, media player, and role-specific picks (Visual / Audio / Realtime / ...)
6. **Desktop shortcut** generates `Fastrack.lnk` you can pin to the taskbar
7. **Doctor** verifies the end state is healthy

Every step asks before touching anything. Safe to re-run on the same machine, and gives a clean "all green" report when done.

```bash
python install.py --yes            # accept every prompt (CI / unattended)
python install.py --dry-run        # show what would happen, change nothing
python install.py --step deps      # run a single step
python install.py --skip-externals # skip FFmpeg/FLAC/rclone checks
```

### Manual / piecemeal install

If you'd rather drive it yourself, the building blocks are still available:

```bash
python install_dependencies.py             # just the Python packages
copy setup_config.json.example setup_config.json
# ...edit setup_config.json...
python setup_environment.py                # folders + drives + config
python make_shortcut.py                    # Fastrack.lnk
```

See [docs/INSTALLATION.md](docs/INSTALLATION.md) for the full walkthrough.

## Requirements

### System Requirements
- **Python**: 3.9 or higher
- **Operating System**: Windows, macOS, or Linux
- **Dependencies**: See `requirements.txt`

### Python Dependencies
- `pillow>=10.0.0` - Image processing and logo display
- `pyexiv2>=2.8.0` - EXIF metadata handling for images
- `setuptools<81` - Required by invoice2data (Python 3.13+ removed `pkg_resources`)
- `pdfplumber>=0.9.0` - PDF text extraction for invoice processing
- `invoice2data>=0.4.0` - Template-based invoice data extraction
- `tkinter` - GUI framework (included with Python)

### External Software Dependencies

Some pipeline scripts require additional external software:

#### Audio Production Scripts
- **FFmpeg** - Required for audio conversion and format handling
  - Windows: Download from [ffmpeg.org](https://ffmpeg.org/download.html)
  - macOS: `brew install ffmpeg`
  - Linux: `apt-get install ffmpeg` or equivalent

- **FLAC Tools (flac-1.5.0-win or later)** - Required for FLAC metadata operations
  - Used by: Sync iTunes Playlists to DJ Library (for writing playlist metadata to FLAC comment fields)
  - Windows: Download from [xiph.org FLAC downloads](https://xiph.org/flac/download.html)
  - macOS: `brew install flac`
  - Linux: `apt-get install flac` or equivalent
  - Note: The `metaflac` command-line tool must be in your system PATH

#### Cloud Sync Tools
- **rclone** - Required for cloud storage synchronization (OneDrive, Google Drive, etc.)
  - Used by: Backup MusicBee to OneDrive
  - Download from [rclone.org](https://rclone.org/downloads/)
  - After downloading, extract `rclone.exe` to the `tools/rclone/` folder in this repository
  - Configure your remote: `rclone config` (follow the interactive setup for your cloud provider)
  - Note: The `tools/` folder is gitignored - you must download rclone separately

## Usage

### Launching FastRack

**Method 1: Python script**
```bash
python fastrack_hub.py
```

**Method 2: Pinned Windows shortcut (recommended)**

A `Fastrack.lnk` shortcut launches the hub through `pythonw.exe` (no console window) and can be pinned to the taskbar/Start menu like a native app. The running window groups under the same taskbar slot as the pinned icon, because `make_shortcut.py` and `fastrack_hub.py` use the same `AppUserModelID`. A shortcut made before version 0.9.0 doesn't have it yet: make it again and pin the new one.

FastRack runs once. Starting it while it is open brings that window to the front.

**On a Mac**, `python3 make_shortcut.py` makes `Fastrack.app`, to double-click or drag to the Dock. It needs macOS 13 or newer. Run it again after installing another Python.

#### The first start

FastRack's windows are drawn by Qt Quick. The first start installs that (PySide6, about 100 MB) into the folder `.venv-qml`, once.
`python fastrack_hub.py --copy` works on a throwaway copy of your settings.

How FastRack looks and works now: [docs/UI.md](docs/UI.md).

### Creating the Windows Shortcut

#### Option A — Generated (recommended)

Run the helper script from the repo root:

```bash
python make_shortcut.py
```

This produces `Fastrack.lnk` next to the script, with paths resolved relative to wherever the repo is cloned (no hardcoded drive letters). You can also trigger it from FastRack > Settings > **Setup**. Then:

1. Right-click `Fastrack.lnk` → **Pin to taskbar** or **Pin to Start**
2. (Optional) Copy the `.lnk` to your Desktop for a desktop icon

#### Option B — Manual setup

If you'd rather configure it by hand (or the helper failed):

1. Right-click on the desktop → **New** → **Shortcut**
2. **Location**: enter the full target with arguments, e.g.
   ```
   "C:\Path\To\Python\pythonw.exe" "C:\Path\To\floriandheer\fastrack_hub.py"
   ```
   - Use `pythonw.exe` (not `python.exe`) so no console window appears
   - Quote both paths if they contain spaces
3. **Name** the shortcut `Fastrack` and finish
4. Right-click the new shortcut → **Properties**
   - **Start in**: set to the repo folder (e.g. `C:\Path\To\floriandheer`)
   - **Change Icon...** → browse to `assets\Favicon_FlorianDheer.ico` in the repo
5. Click **OK**, then right-click → **Pin to taskbar**

A shortcut made by hand has no `AppUserModelID`, so the running window gets a taskbar button of its own next to it. A click on the shortcut still brings the open FastRack to the front.

### Keyboard Shortcuts

FastRack features a comprehensive keyboard navigation system designed for efficiency. [Your project comes along](#your-project-comes-along) wherever you go. Press **F1** or click the **Help** button to view all shortcuts.

**Quick Reference:**
| Keys | Action |
|------|--------|
| **Ctrl+K** | Find and start anything: a project, tool, folder or setting. Then Enter: the last job again |
| **R** | Press the green button: the next step, or the work file you saved last |
| **Shift+Enter** | More: everything you can do with what is selected, as a right-click |
| **J** | What is running in the bar at the bottom |
| **1/2/3** | Scope: Personal / Work / All |
| **4/5/6/7** | Status: Active / Sandbox / Archive / All |
| **Shift+S** | Sandbox, on the category of your project |
| **Shift+C** | A new invoice, filled in for your project |
| **Backspace** | Back to your project |
| **Shift+Letter** | Go to a place: **V**isual, **R**ealtime, **A**udio, **P**hysical, P**h**oto, **W**eb, **B**usiness, **D**ata Manager, **O**verview |
| **W/S** | To the strip with every place / into the list beside it |
| **A/D** | One panel to the left / to the right |
| **Arrows** | Move within the panel you are in |
| **Q/E** | Fold the list at the left / the panel at the right |
| **Ctrl+N** | Create new project |
| **G** | Open category folder |
| **N** | Write in the note of the selected project |
| **.** | Open category notes |
| **Ctrl+F** or **/** | Focus search |
| **F1** | Open keyboard shortcuts documentation |

For the complete shortcut reference and design philosophy, see **[SHORTCUTS.md](SHORTCUTS.md)**.

### Available Pipeline Scripts

FastRack includes 14+ specialized scripts organized by category:

#### 🎵 Audio Production
- **New DJ Project** - Create standardized DJ project structure
- **Backup MusicBee to OneDrive** - Incremental backup of MusicBee library
- **Sync iTunes Playlists to DJ Library** - Synchronize playlists with WAV conversion

#### 📸 Photography
- **New Photo Project** - Create standardized photography project folders

#### 🎨 Visual Design
- **New CG Project** - Computer graphics project structure
- **New GD Project** - Graphic design project structure
- [**Add Text to Image Metadata**](README_ADD_TEXT_TO_IMAGE_METADATA.md) - Embed text descriptions in image EXIF data

#### 🌐 Web Development
- **New Web Project** - Standardized web development structure
- [**Laragon Workspace Manager**](README_LARAGON_WORKSPACE_MANAGER.md) - Manage Laragon project junctions to work drive
- [**Publish**](README_STATIC_SITE_PUBLISHER.md) - Upload Staatic exports to FTP, sync DokuWiki, and create dated archives
- [**WordPress Dev Backup**](README_WORDPRESS_DEV_BACKUP.md) - Backup/restore WordPress dev sites (files + DB) and Laragon environment

#### 🖨️ 3D Printing
- **New 3D Printing Project** - Organize 3D printing files and iterations
- [**WooCommerce Order Monitor**](README_ORDER_MONITOR.md) - Monitor WooCommerce orders and organize folders with packing slips, labels, invoices and details

#### 📊 Business & Bookkeeping
- **Create Bookkeeping Folder Structure** - Financial organization structure
- **Invoice Renamer** - Automatically rename and organize invoices
- **Invoice Checker** - Quarterly & yearly invoice verification with duplicate detection, naming validation, and auto-rename using [invoice2data](https://github.com/invoice-x/invoice2data) templates

#### 🔧 Global Utilities
- **Cleanup Tool** - System-wide cleanup and maintenance utilities


## Configuration

### Customizing Base Paths

Open **Settings** in FastRack and go to **Paths**. Set the active drive, active folder and
archive folder there; each category's folder follows from them. Names, icons, colors and order of the
sidebar items are under **Settings > Sidebar**.

### Adding Custom Scripts

1. Create your script in the `modules/` directory
2. Follow the naming convention: `PipelineScript_Category_Name.py`
3. Add an entry for it in `CATEGORIES` in `modules/pipeline_categories.py`

See [docs/CONFIGURATION.md](docs/CONFIGURATION.md) for the details.

## Troubleshooting

### Common Issues

**Issue: "Module not found" errors**
- Solution: Run `python install_dependencies.py` to install missing dependencies

**Issue: pyexiv2 installation fails**
- Solution: pyexiv2 requires system libraries. On Linux: `sudo apt-get install libexiv2-dev`
- On a Mac: `brew install brotli gettext inih`
- On Windows: Download pre-built wheels from PyPI

**Issue: Scripts don't launch**
- Solution: Verify script paths in the main configuration match your system
- Check that base folder paths exist or script can create them


## Contributing

This is a personal pipeline management system, but suggestions and improvements are welcome!


## Author

**Florian Dheer**

For questions or support, please refer to the inline documentation or contact the author.
email: info@floriandheer.com
