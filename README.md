# FastRack

FastRack is a desktop app for managing creative projects, from the first folder to the client invoice. It creates a folder structure for each kind of work and keeps your notes, next steps and tools alongside the selected project.

[Install FastRack](#install-fastrack) · [Create your first project](docs/QUICK_START.md) · [Keyboard shortcuts](SHORTCUTS.md) · [What's new](CHANGELOG.md)

## Your project comes along

Once you've [set up Business](docs/CONFIGURATION.md#business-and-invoices), select **Bakery website** in **Web** and press **Shift+C**. FastRack opens an invoice draft with the client and project name filled in.

<img src="docs/project-comes-along.png" width="640" alt="Bakery website selected in Web, followed by the invoice draft with the same client and project name">

The same selection carries over to **Sandbox**, where you can work on ideas in the project's category. Press **Shift+S** to go there and **Backspace** to return to the project.

## Install FastRack

You'll need [Python](https://www.python.org/downloads/) with pip and Tkinter, plus [Git](https://git-scm.com/downloads) to clone the repository. Python 3.13 is a good starting point.

Open a terminal in a folder where you want to keep FastRack. On Windows, use PowerShell or Command Prompt. On macOS or Linux, use `python3` in place of `python`.

```sh
git clone https://github.com/floriandheer/FastRack.git
cd FastRack
python install.py --step deps
python fastrack_hub.py
```

Accept the prompts for the Python packages and PySide6, which draws the interface. This installs the app dependencies in your current Python environment and puts PySide6 in `.venv-qml` if needed. To open FastRack again, run `python fastrack_hub.py` from the same folder.

> **Setting up a workstation?** The full installer also offers apps, folders and Windows drive mappings based on a sample disk layout. [Review the setup instructions](docs/INSTALLATION.md#full-workstation-setup) before running `python install.py` without flags.

See the [installation guide](docs/INSTALLATION.md) for virtual environments, platform notes, shortcuts and troubleshooting.

## Create your first project

1. Open **Settings → Paths** and check where FastRack will store your work.
2. Select **Web** in the sidebar and click **New project**.
3. Enter a client and project name, check **Folder** and the preview, then click **Create project**.

FastRack selects the new project. Its panel shows what to do next. Right-click the project for more actions.

[Follow the Bakery website walkthrough](docs/QUICK_START.md) to see the folders FastRack creates and try the invoice shortcut.

## What can I do with FastRack?

| Area | Examples |
| --- | --- |
| Overview | Find active projects across categories and return to recent work. |
| Visual and Realtime | Start design, 3D and interactive projects from folder templates. [Add text to image metadata](README_ADD_TEXT_TO_IMAGE_METADATA.md). |
| Photo | Import photos from a card and review rejected shots from Darktable. |
| Audio | Create DJ projects, sync Traktor playlists and back up a MusicBee library. |
| Web | Manage [Laragon workspaces](README_LARAGON_WORKSPACE_MANAGER.md), [back up WordPress](README_WORDPRESS_DEV_BACKUP.md) and [publish static sites](README_STATIC_SITE_PUBLISHER.md). |
| Physical | Organize 3D printing projects and [track WooCommerce orders](README_ORDER_MONITOR.md). |
| Business | Manage contacts, draft client invoices and check incoming invoices. |

## Keyboard shortcuts

Press **Ctrl+K** (**⌘K** on Mac) to find a project, tool or setting. Press **F1** to open the [complete shortcut guide](SHORTCUTS.md).

[Navigation](SHORTCUTS.md#move-between-panels) · [Projects](SHORTCUTS.md#select-and-open-projects) · [Notes](SHORTCUTS.md#write-notes) · [Tools](SHORTCUTS.md#tools) · [Jobs](SHORTCUTS.md#jobs)

## Settings and backups

[Choose project folders](docs/CONFIGURATION.md#base-paths) · [Customize the sidebar](docs/CONFIGURATION.md#names-icons-colors-and-order) · [Back up your profile](docs/PROFILE_BACKUP.md)

## Contributing

Suggestions and contributions are welcome. Read the [contributing guide](docs/CONTRIBUTING.md) or learn how to [add a custom script](docs/CONFIGURATION.md#adding-custom-scripts).

Created by [Florian Dheer](mailto:info@floriandheer.com) · [MIT license](LICENSE)
