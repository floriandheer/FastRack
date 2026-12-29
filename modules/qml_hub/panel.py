"""What the panel on the right offers for whatever is selected: the green button, the usual actions and the More menu.

Every page with a panel gives InfoPanel.qml the same three things in its `details`, made of button():
    green   the one thing you most likely want now (R)
    usual   two or three others, always in the same place
    more    everything, as the More button and a right-click show it
A click calls do(command) of the page's controller; other=True is the other thing, as a right-click does.
"""
import os
import time
from dataclasses import dataclass
from typing import Optional

import project_commands
import shared_notes
from pipeline_categories import archive_category
from project_continue import newest_work_file
from project_paths import existing_folder

CREATIVE = ("Visual", "RealTime", "Audio", "Physical")      # what has work files to continue with
SERVER = "vitepress_dev"
# The tools you use most. The first two that fit the project show, always in the same place: Dev Server
# also when it is the green button. Build isn't here: Publish builds the site itself when something changed.
USUAL = {"Web": (SERVER, "publish_static", "devbackup_wordpress"),
         "Photo": ("open_root_darktable", "open_export_irfanview", "edit_in_affinity"),      # a Mac has no IrfanView
         "Audio": ("import_recording_here", "publish_hyphenv"),
         "Physical": ("publish_photos_to_webshop",)}
SHORT = {"open_export_irfanview": "Open export"}             # names too long for half the panel; the hint says the rest
NO_TOOL = ("confirm", "open_folder")                        # steps that only tick a box or open a folder


def button(command, text, icon="", hint="", *, other="", apart=False, several=False):
    """other: what a right-click does. apart: a line above it in the menu. several: it works on all selected projects."""
    return {"command": command, "text": text, "icon": icon, "hint": hint, "other": other, "apart": apart, "several": several}


@dataclass(frozen=True)
class PanelDetails(project_commands.ProjectDetails):
    work_file: str = ""
    note: Optional[str] = None      # None: no file yet
    note_file: str = ""
    note_trouble: str = ""
    read_at: float = 0.0


def read(project, paths):
    """On a thread: what the panel needs from the project's folder."""
    read_at, folder = time.monotonic(), existing_folder(paths)
    details = project_commands._read_project_details(project, paths)
    creative = project.get("status") == "active" and archive_category(project.get("project_type", "")) in CREATIVE
    note, trouble, path = None, "", shared_notes.project_note_path(folder or "")
    if not folder or not os.path.isdir(folder):
        trouble = "Its folder isn't there, so neither is its note."
    else:
        try:
            note = shared_notes.read(path)
        except OSError as exc:
            trouble = f"The note could not be read: {exc.strerror or exc}"
    return PanelDetails(**vars(details), work_file=newest_work_file(folder) if creative else "",
                        note=note, note_file=str(path), note_trouble=trouble, read_at=read_at)


def is_ready(project, state):
    """Every step is done: to the archive."""
    return bool(project.get("status", "active") == "active" and state and state.steps and state.complete and state.next_step is None)


def green(project, state, data, server=None):
    """The green button of a project, or None while its folder is being read. server: its Dev Server, if that is running."""
    if data is None:
        return None
    category, step = archive_category(project.get("project_type", "")), state.next_step if state else None
    if step is not None and step.action not in NO_TOOL:
        return button("nextStep", step.name + ("\u2026" if step.action == "invoice" else ""), step.icon, step.note or "The next step")
    if category != "Web" and is_ready(project, state):       # a finished site is still worked on
        return button("archive", "Archive\u2026", "\U0001f4e6", "Every step is done")
    if data.work_file:
        return button("continue", f"Continue {os.path.basename(data.work_file)}", "\u25b6", f"The work file saved last: {data.work_file}")
    if category == "Web" and project.get("status") == "active":
        if any(key == SERVER for _cat, key, _sub, _script in data.actions):
            text = "Dev Server" if server is None else "Open site" if server.address_ else "Dev Server is starting"
            return button(f"tool:{SERVER}", text, "\u25b6", "Run the site on this computer and open it in the browser")
        if data.website:
            return button("website", "Open website", "\U0001f310", data.website)
    return button("open", "Open folder", "\U0001f4c2", "Its folder")
