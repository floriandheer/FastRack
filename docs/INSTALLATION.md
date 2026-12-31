# Install FastRack

For a first project, install the Python packages and launch the app. Use [full workstation setup](#full-workstation-setup) if you also want FastRack to create a folder layout, map drives or install other applications.

## Before you start

Use a desktop session with [Python](https://www.python.org/downloads/), pip and Tkinter. The installer checks for Python 3.9 or newer. Python 3.13 is a good choice for a new installation. You'll also need internet access to download packages.

- **Windows** — Open PowerShell or Command Prompt. Make sure Python is on PATH. You can install Git with `winget install Git.Git -e`. Reopen the terminal after installing.
- **macOS** — Use macOS 13 or newer. Substitute `python3` for `python` until you activate a virtual environment.
- **Linux** — Use `python3` and install your distribution's Tk and venv packages if needed. Windows drive mappings and the shortcut generator are unavailable.

Check your installation. The last command opens a small test window. Close it to continue.

```sh
python --version
python -m pip --version
python -m tkinter
```

## Get the code

With [Git](https://git-scm.com/downloads) installed, run these commands from the parent folder where you want FastRack to live.

```sh
git clone https://github.com/floriandheer/FastRack.git
cd FastRack
```

Alternatively, choose **Code → Download ZIP** on GitHub, extract the archive and open a terminal in the folder containing `install.py`. Run the remaining commands from there.

### Optional virtual environment

To keep FastRack's dependencies separate from other Python projects, run `python -m venv .venv` and activate it with the command for your shell.

| Shell | Activate |
| --- | --- |
| PowerShell | `.\.venv\Scripts\Activate.ps1` |
| Command Prompt | `.venv\Scripts\activate.bat` |
| macOS or Linux | `source .venv/bin/activate` |

Repeat the activation step when opening a new terminal. Once activated, use `python` on all platforms.

## Install packages and launch

```sh
python install.py --step deps
python fastrack_hub.py
```

The installer prints its full menu, then runs only **Step 2/7**. Accept the prompts for missing packages.

- [requirements.txt](../requirements.txt) lists the packages installed into the Python environment running the installer.
- [requirements-qml.txt](../requirements-qml.txt) specifies PySide6 for the interface. FastRack installs it in `.venv-qml` if needed (about 100 MB). The first launch can also complete this step.

When the hub opens, [create your first project](QUICK_START.md). To launch again, run `python fastrack_hub.py`. If FastRack is already open, the existing window comes forward.

### Add a shortcut

Run `python make_shortcut.py` from the environment you use to launch FastRack.

- **Windows** — Right-click `Fastrack.lnk` in the repository folder to pin it to Start or the taskbar. Copy it to the desktop if you prefer.
- **macOS** — Double-click `Fastrack.app` or drag it to the Dock.

Regenerate the shortcut if you move the repository or change Python installations.

## Full workstation setup

> **Review the paths first.** If `setup_config.json` is missing, the environment step copies [setup_config.json.example](../setup_config.json.example) and continues to the setup prompt. The example uses `D:\_work` and maps **I:**, **M:**, **P:** and **F:** on Windows.

1. If you don't already have `setup_config.json`, duplicate `setup_config.json.example` under that name in the repository folder.
2. Open the copy in a text editor. Review `drive_mappings`, `folder_structure`, `pipeline_config` and `workstation_apps`. Choose unused drive letters and match `work_drive` to the mapping for `active_base`. Keep doubled backslashes in JSON paths, for example `"D:\\Projects\\Active"`.
3. Preview the steps with `python install.py --dry-run`. When the choices match your machine, run `python install.py` and follow the prompts.

| Step | What it does |
| --- | --- |
| 1. `prereq` | Checks Python, pip, Git and platform tools. |
| 2. `deps` | Installs Python packages and PySide6. |
| 3. `externals` | Checks for FFmpeg, FLAC and rclone. |
| 4. `env` | Creates folders, checks Synology Drive, sets up supported drive mappings and copies the [Business configuration](CONFIGURATION.md#business-and-invoices) if missing. |
| 5. `apps` | Offers workstation software such as KeePassXC and Synology Drive. |
| 6. `shortcut` | Creates a Windows shortcut or macOS app launcher. |
| 7. `doctor` | Checks imports, configuration and reachable paths. |

Run one step with `python install.py --step doctor`, replacing `doctor` with any step name above. For a full install you can combine `--skip-externals`, `--skip-apps` and `--skip-shortcut`. The `--yes` flag accepts prompts automatically. Review the configuration before using it.

### Drives and sync

On Windows, `subst` assigns a drive letter to a local folder. FastRack writes per-user entries under `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run` to restore mappings at sign-in. On macOS and Linux, environment setup uses platform defaults for folders and skips Windows drive mappings.

If you use Synology Drive, create sync tasks yourself in the client. The setup checks can flag missing folders. For everyday path changes, use [Settings → Paths](CONFIGURATION.md#base-paths).

### Optional tools

Run `python install.py --step externals` to check these tools. The installer can offer installations through winget on Windows or Homebrew on macOS.

| Tool | When you need it |
| --- | --- |
| [FFmpeg](https://ffmpeg.org/download.html) | Converting audio files. |
| [FLAC](https://xiph.org/flac/download.html) | Writing FLAC tags. Make sure `metaflac` is on PATH. |
| [rclone](https://rclone.org/downloads/) | Syncing to cloud storage. Run `rclone config` to connect your account. On Windows the installer also checks `tools/rclone/rclone.exe`. |

## Troubleshooting

| Problem | What to try |
| --- | --- |
| Python or pip is missing | Reopen the terminal and repeat the version checks. On macOS or Linux, try `python3`. |
| Missing Tkinter | Run `python -m tkinter`. On Debian or Ubuntu, install `python3-tk`. On Windows, check that your Python installation includes Tcl/Tk. |
| Package installation denied | Create and activate a virtual environment, then repeat the dependency step. |
| `pyexiv2` fails to install | On Windows try `python -m pip install pyexiv2 --only-binary :all:`. On macOS try `brew install brotli gettext inih`. On Debian or Ubuntu check `libexiv2-dev` and `libboost-python-dev`. |
| The shortcut fails silently | Run `python fastrack_hub.py` in a terminal to see the error. Check the [logs](CONFIGURATION.md#logs) and regenerate the shortcut with the same Python environment. |
| A drive is missing after sign-in | Check the target folder and drive letter in `setup_config.json` before rerunning `python install.py --step env`. |

[First project](QUICK_START.md) · [Configuration](CONFIGURATION.md) · [Back to the README](../README.md)
