# Contributing Guidelines

## Overview

While this is a personal pipeline management system, improvements and suggestions are welcome!

## Getting Started

1. **Understand the codebase**
   - Review [README.md](../README.md)
   - Check [CONFIGURATION.md](CONFIGURATION.md)
   - Explore existing scripts in `modules/`

2. **Set up your environment**
   - Install dependencies: `python install_dependencies.py`
   - Create a virtual environment (recommended)
   - Test the application works correctly

## Project Explorer

The Hub and standalone Explorer both use `ProjectTrackerApp`. Keep Tk events,
dialogs and selection updates in [the Explorer](../fastrack_project_explorer.py).
These modules can also run without loading Tk.

| What you want to change | Where to start |
| --- | --- |
| Recognize an existing project from its folder name | [project_folder_names.py](../modules/project_folder_names.py) |
| Scan roots, match identities and synchronize database rows | [project_importer.py](../modules/project_importer.py) |
| Resolve a work drive or route a project to Active or Archive | [project_paths.py](../modules/project_paths.py) |
| Rename, archive, restore or promote a sandbox project | [project_operations.py](../modules/project_operations.py) |
| Filter and sort the list and grid | [project_listing.py](../modules/project_listing.py) |
| What you can do with a project in both hubs: open it, run a tool, next step, archive, invoice | [project_commands.py](../modules/project_commands.py) |

The Explorer's widgets are split into mixins of `ProjectTrackerApp`. They share
its state and call back into it for dialogs, selection and file operations.

| What you want to change | Where to start |
| --- | --- |
| Search, Personal/Work, Active/Archive/Sandbox and the Physical type pills | [ui_project_filters.py](../modules/ui_project_filters.py) |
| List rows, column sorting and reordering, the list/grid switch | [ui_project_list.py](../modules/ui_project_list.py) |
| Grid cards, the grid size slider and arrow-key navigation | [ui_project_grid.py](../modules/ui_project_grid.py) |
| Selected Project panel: facts, paths, documents, progress, actions | [ui_project_details.py](../modules/ui_project_details.py) |
| "+" button, subtype picker and the embedded creation forms | [ui_project_creation.py](../modules/ui_project_creation.py) |

For folder structures **inside** a new project, edit the corresponding
[`templates/*_structure.txt`](../templates/) file.

For a sync, take a `ProjectImporter.snapshot(db)` on the database owner thread.
Run `plan_sync(db, snapshot)` on a worker. Reload the database before applying
a nonempty plan with `apply_sync(db, plan)` on the owner thread.

File operations return the destination path on success. A declined conflict
returns `None`. The UI supplies confirmation callbacks and handles exceptions.
Without an overwrite callback, an occupied destination is never replaced.

Run `python -B -m pytest -q tests/test_project_operations.py tests/test_project_sync.py`
for focused checks. Run `python -B tests/rehearse_project_ui.py` without arguments
to exercise creation, moves and reopening against a temporary profile.

## Hub, Settings and Traktor Sync

These windows are split into mixins the same way. The main file keeps the
constructor, the overall layout and the entry point.

**The hub** ([fastrack_hub.py](../fastrack_hub.py)) is in `modules/qml_hub/`: [UI.md](UI.md) says how it looks and works,
[QML_PORT.md](QML_PORT.md) how it is built. **The Tk hub** ([fastrack_hub_tk.py](../fastrack_hub_tk.py), `ProfessionalPipelineGUI`)
is the one from before. It gets no new features, and it goes once the new one has proved itself:

| What you want to change | Where to start |
| --- | --- |
| Category and operation buttons, scopes, what a selection does | [ui_hub_sidebar.py](../modules/ui_hub_sidebar.py) |
| Folding and scrolling the side panels, sidebar width | [ui_hub_side_panels.py](../modules/ui_hub_side_panels.py) |
| The Tools list, tool buttons and mode switches | [ui_hub_tools.py](../modules/ui_hub_tools.py) |
| What the right-hand area shows (tracker, overview, invoices, sandbox, data apps) | [ui_hub_right_panel.py](../modules/ui_hub_right_panel.py) |
| Automatic project sync, building panels ahead of use | [ui_hub_preload.py](../modules/ui_hub_preload.py) |
| The notes button | [ui_hub_notes.py](../modules/ui_hub_notes.py) |
| The status log and startup checks | [ui_hub_status.py](../modules/ui_hub_status.py) |

The new hub does these by itself:

| What you want to change | Where to start |
| --- | --- |
| The green button, the usual actions and More of a project | [qml_hub/panel.py](../modules/qml_hub/panel.py); what *Continue* opens: [project_continue.py](../modules/project_continue.py) |
| Jobs in the bar at the bottom | [qml_hub/jobs.py](../modules/qml_hub/jobs.py), and [shared_job.py](../modules/shared_job.py) for what a tool tells it |
| What Ctrl+K finds, and what is remembered for "Run again" | [qml_hub/finder.py](../modules/qml_hub/finder.py), [qml_hub/recents.py](../modules/qml_hub/recents.py) |
| Starting FastRack while it is open | [only_one.py](../modules/only_one.py) |

What both hubs do the same way is in files both of them use:

| What you want to change | Where to start |
| --- | --- |
| Starting tools and data apps, a category's folder and notes, startup checks, which project Business gets | [hub_commands.py](../modules/hub_commands.py) |
| Datasets, places and lists of the data map, scanning the pipeline folder | [data_map_commands.py](../modules/data_map_commands.py) |
| Searching the Sandbox, the icon of each kind of file, its view settings | [sandbox_listing.py](../modules/sandbox_listing.py) |

**Settings** ([ui_settings_dialog.py](../modules/ui_settings_dialog.py), `SettingsDialog`;
it also keeps Save, Cancel and Reset):

| Tab | Where to start |
| --- | --- |
| General, profile backup | [ui_settings_general.py](../modules/ui_settings_general.py) |
| Environment Setup steps and status | [ui_settings_environment.py](../modules/ui_settings_environment.py) |
| Paths, Software | [ui_settings_paths.py](../modules/ui_settings_paths.py) |
| Drives | [ui_settings_drives.py](../modules/ui_settings_drives.py) |
| Startup Apps | [ui_settings_startup.py](../modules/ui_settings_startup.py) |
| Pipeline, folder templates | [ui_settings_pipeline.py](../modules/ui_settings_pipeline.py) |
| Workstation Apps | [ui_settings_workstation.py](../modules/ui_settings_workstation.py) |

**Traktor Sync** ([PipelineScript_Audio_TraktorSync.py](../modules/PipelineScript_Audio_TraktorSync.py),
`PlaylistSyncUI`; it also keeps the export run and the headless runs):

| What you want to change | Where to start |
| --- | --- |
| Saved settings, import folder detection | [traktor_sync_config.py](../modules/traktor_sync_config.py) |
| The Import tab | [traktor_sync_import.py](../modules/traktor_sync_import.py) |
| Playlist list, selection and presets | [traktor_sync_playlists.py](../modules/traktor_sync_playlists.py) |
| New, changed and removed tracks | [traktor_sync_changes.py](../modules/traktor_sync_changes.py) |
| Tags, album art and conversion | [traktor_sync_audio.py](../modules/traktor_sync_audio.py) |
| Update Tags on already exported files | [traktor_sync_tags.py](../modules/traktor_sync_tags.py) |
| Reading the iTunes library, copying to the DJ Library | [traktor_sync_library.py](../modules/traktor_sync_library.py) |
| Which file belongs to which track, `-01`/`-02` names | [traktor_sync_names.py](../modules/traktor_sync_names.py) |
| The export XML | [traktor_sync_xml.py](../modules/traktor_sync_xml.py) |

Offline database migrations and the command-line website backup are in
[`tools/migrations/`](../tools/migrations/). Run them from the repository root.

## Code Style

### Python Style Guide

- Follow [PEP 8](https://pep8.org/)
- Use 4 spaces for indentation (no tabs)
- Maximum line length: 100 characters
- Use descriptive variable names

### Naming Conventions

- **Files**: `PipelineScript_Category_ScriptName.py`
- **Classes**: `PascalCase`
- **Functions**: `snake_case`
- **Constants**: `UPPER_SNAKE_CASE`

### Example Code

```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module description here.

Author: Your Name
Date: YYYY-MM-DD
"""

import os
import sys
from pathlib import Path

# Constants
DEFAULT_PATH = "I:\\Projects"
MAX_RETRIES = 3

def create_project_structure(project_name: str, base_path: str = DEFAULT_PATH) -> bool:
    """
    Create a standardized project folder structure.

    Args:
        project_name: Name of the project
        base_path: Base directory for projects

    Returns:
        True if successful, False otherwise
    """
    try:
        project_path = Path(base_path) / project_name
        project_path.mkdir(parents=True, exist_ok=True)
        return True
    except Exception as e:
        print(f"Error: {e}")
        return False
```

## Adding New Scripts

### 1. Create the Script

Create a new file in `modules/` following the naming convention:

```
modules/PipelineScript_Category_YourScript.py
```

### 2. Script Template

Use this template for consistency:

```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pipeline Script: [Category] - [Script Name]

Description: Brief description of what this script does

Author: Your Name
Date: YYYY-MM-DD
Version: 1.0.0
"""

import os
import sys
from pathlib import Path

def main():
    """Main execution function."""
    print("Starting [Script Name]...")

    # Your code here

    print("Script completed successfully!")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nScript cancelled by user.")
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)
```

### 3. Register the Script

Add an entry to `CATEGORIES` in `modules/pipeline_categories.py`. See
[Adding Custom Scripts](CONFIGURATION.md#adding-custom-scripts) for the format.

### 4. Update Dependencies

If your script requires new packages:

1. Add to `requirements.txt`
2. Update `install_dependencies.py` package lists
3. Document in README.md

## Testing

### Manual Testing

1. **Test the script standalone**
   ```bash
   python modules/PipelineScript_Category_YourScript.py
   ```

2. **Test through the GUI**
   - Launch the main application
   - Navigate to your script
   - Execute and verify output

3. **Test error handling**
   - Try invalid inputs
   - Test with missing paths
   - Verify error messages are helpful

### Creating Tests

Create tests in `tests/` directory:

```python
# tests/test_your_script.py
import unittest
from modules.PipelineScript_Category_YourScript import main

class TestYourScript(unittest.TestCase):
    def test_basic_functionality(self):
        result = main()
        self.assertTrue(result)

if __name__ == '__main__':
    unittest.main()
```

## Documentation

### Code Documentation

- Add docstrings to all functions and classes
- Include type hints where appropriate
- Comment complex logic

### User Documentation

Update relevant files:
- `README.md` - Add script to available scripts list
- `CHANGELOG.md` - Document the change under a new version number, and set `APP_VERSION` to match
  (see [Version Numbering](../CHANGELOG.md#version-numbering))
- Create specific docs in `docs/` if needed

## Submitting Changes

### Before Submitting

- [ ] Code follows PEP 8 style guide
- [ ] Script is tested and working
- [ ] Dependencies are documented
- [ ] README.md is updated
- [ ] CHANGELOG.md is updated and `APP_VERSION` raised
- [ ] No sensitive data in code

### Change Description

When submitting changes, include:

1. **What changed** - Clear description
2. **Why it changed** - Rationale for the change
3. **Testing done** - How you verified it works
4. **Dependencies** - Any new requirements

## Questions or Issues?

- Check existing documentation first
- Review similar scripts for examples
- Refer to inline comments in codebase

## License

By contributing, you agree that your contributions will be subject to the project's license.
