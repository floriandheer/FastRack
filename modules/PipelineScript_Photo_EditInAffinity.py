#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
PipelineScript_Photo_EditInAffinity.py
Author: Florian Dheer
Description: Put pictures of a photo project into the Affinity template
(FD_StandardInsta.af) and open them in Affinity, ready to rescale and export.

Asks for one or more pictures (starting in the project's _export folder).
For each picture a copy of the master template is written to
<project>/_aff/<picture name>.af with the template's linked photo pointing
at that picture, and opened in Affinity. Affinity then lists the photo as
"Modified" in its Resource Manager: click Update, rescale, export (the
export dialog starts in _aff). A picture that already has a document in
_aff is just opened again, never overwritten.

The master template is chosen in Photo Settings (right-click the Photo
category button, or the Photo Settings button under its tools); by default
<software path>/Affinity/Templates/FD_StandardInsta.af (P:\Software\...,
with Affinity's pipeline files in the Data Manager).
Its photo must be a linked image (Affinity: Resource Manager > Placement
"Linked"), not embedded.

Usage:
    PipelineScript_Photo_EditInAffinity.py <project_folder> [picture ...]
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from rack_settings import get_rack_settings
from shared_affinity_doc import AffinityFormatError, relink_document
from shared_logging import get_logger, setup_logging as setup_shared_logging
from shared_message import show_message
from shared_open_path import open_path

logger = get_logger("photo_edit_affinity")

TITLE = "Edit in Affinity"
AFFINITY_FOLDER_NAME = "_aff"
EXPORT_FOLDER_NAME = "_export"
PICTURE_TYPES = [
    ("Pictures", "*.jpg *.jpeg *.png *.tif *.tiff *.webp"),
    ("All files", "*.*"),
]


def _find_subfolder(project: Path, name: str) -> Optional[Path]:
    """<project>/<name>, matched case-insensitively, or None."""
    try:
        for entry in project.iterdir():
            if entry.is_dir() and entry.name.lower() == name.lower():
                return entry
    except OSError as e:
        logger.warning(f"Could not list {project}: {e}")
    return None


def _ask_pictures(project: Path) -> List[Path]:
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    start = _find_subfolder(project, EXPORT_FOLDER_NAME) or project
    try:
        names = filedialog.askopenfilenames(
            parent=root, title=f"{TITLE} - choose pictures",
            initialdir=str(start), filetypes=PICTURE_TYPES,
        )
    finally:
        root.destroy()
    return [Path(n) for n in names]


def document_path(aff_dir: Path, picture: Path) -> Path:
    """The Affinity document for `picture`: _aff/<picture stem>.af"""
    return aff_dir / f"{picture.stem}.af"


def prepare_documents(template: Path, project: Path, pictures: List[Path]) -> List[Path]:
    """Create (or reuse) one relinked copy of `template` per picture in the
    project's _aff folder and return their paths. Pictures that fail are
    reported and skipped."""
    aff_dir = _find_subfolder(project, AFFINITY_FOLDER_NAME) or project / AFFINITY_FOLDER_NAME
    aff_dir.mkdir(exist_ok=True)
    docs, problems = [], []
    for picture in pictures:
        doc = document_path(aff_dir, picture)
        if doc.exists():
            logger.info(f"Reusing existing {doc}")
            docs.append(doc)
            continue
        try:
            n = relink_document(template, doc, picture.resolve())
            logger.info(f"Created {doc} ({n} link records -> {picture})")
            docs.append(doc)
        except (AffinityFormatError, OSError) as e:
            logger.error(f"Could not prepare {picture.name}: {e}")
            problems.append(f"{picture.name}: {e}")
    if problems:
        show_message(TITLE, "Some pictures could not be prepared:\n\n" + "\n".join(problems))
    return docs


def open_in_affinity(docs: List[Path]):
    exe = shutil.which("Affinity")  # Store app: WindowsApps execution alias
    for doc in docs:
        if exe:
            subprocess.Popen([exe, str(doc)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            open_path(str(doc))  # .af file association
        logger.info(f"Opened {doc} in Affinity")


def main():
    setup_shared_logging("photo_edit_affinity")

    if len(sys.argv) < 2:
        logger.error("Usage: PipelineScript_Photo_EditInAffinity.py <project_folder> [picture ...]")
        sys.exit(1)

    project = Path(sys.argv[1])
    if not project.is_dir():
        show_message(TITLE, f"Project folder not found:\n{project}")
        sys.exit(1)

    template = Path(get_rack_settings().get_affinity_template())
    if not template.is_file():
        logger.error(f"Affinity template not found: {template}")
        show_message(
            TITLE,
            f"The Affinity template was not found:\n{template}\n\n"
            "Choose your template in Photo Settings (right-click the Photo category, "
            "or the Photo Settings button under its tools).",
        )
        sys.exit(1)

    pictures = [Path(p) for p in sys.argv[2:]] or _ask_pictures(project)
    if not pictures:
        logger.info("No pictures chosen")
        return

    docs = prepare_documents(template, project, pictures)
    if not docs:
        sys.exit(1)
    try:
        open_in_affinity(docs)
    except OSError as e:
        logger.error(f"Failed to open Affinity: {e}")
        show_message(TITLE, f"Could not start Affinity:\n{e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
