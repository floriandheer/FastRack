"""Separate full Web archives from the backup tools' existing per-site folders."""
import re
import stat

import project_identity

PROJECTS = "_Projects"


def backup_files(folder):
    """Return matching backup paths, [] for empty or None for other/mixed content.

    Only used in the two legacy Web archive roots. Never follow links.
    """
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or project_identity._linked(info):
        return None
    pattern = re.compile(r"(pub|dev)_" + re.escape(folder.name) +
                         r"_\d{4}-\d{2}-\d{2}_\d{6}\.zip", re.IGNORECASE)
    files = []
    for item in folder.iterdir():
        if item.name == project_identity.NAME:
            continue
        if not pattern.fullmatch(item.name):
            return None
        info = item.lstat()
        if not stat.S_ISREG(info.st_mode) or project_identity._linked(info):
            return None
        files.append(item)
    return sorted(files)
