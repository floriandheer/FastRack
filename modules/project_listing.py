"""Project Explorer filtering and sorting, independent of Tk and storage."""
import os
import re
from typing import Dict

from pipeline_categories import archive_category, creative_categories


_PHYSICAL_KIND_TAG = re.compile(r'^\d{4}-\d{2}-\d{2}_\s*(3DPrint|CNC|Technical|Arch)_')


def physical_kind(project: Dict) -> str:
    """Kind of a Physical project (3DPrint, CNC, Technical, Arch).

    Taken from the stored metadata, else from the tag in the folder name
    (projects imported before kinds existed), else 3DPrint -- orders and
    older folders carry no tag and are almost always prints.
    """
    kind = (project.get("metadata") or {}).get("physical_kind", "")
    if not kind:
        folder = os.path.basename(str(project.get("path", "")).replace("\\", "/").rstrip("/"))
        m = _PHYSICAL_KIND_TAG.match(folder)
        kind = m.group(1) if m else "3DPrint"
    return kind

def is_personal(project):
    return ((project.get("client_name") or "").lower() == "personal"
            or bool((project.get("metadata") or {}).get("is_personal", False)))


def visible_projects(projects, *, statuses, scopes, selected, subtype, column, reverse, keep_id):
    """Return original rows in display order and category counts before narrowing."""
    groups = {name: [] for name in creative_categories()}
    for project in projects:
        meta = project.get("metadata") or {}
        sandbox = meta.get("is_sandbox", False)
        status = project.get("status")
        if not statuses or not (
            (keep_id and project.get("id") == keep_id)
            or ("sandbox" in statuses and sandbox)
            or ("archived" in statuses and status == "archived")
            or ("active" in statuses and status == "active" and not sandbox)
        ):
            continue
        if ("personal" if is_personal(project) else "client") not in scopes:
            continue
        category = archive_category(project.get("project_type", ""))
        if category in groups:
            groups[category].append(project)

    rows = [p for name in (selected or groups) for p in groups.get(name, ())]
    if selected == {"Physical"} and subtype != "all":
        rows = [p for p in rows if p.get("metadata", {}).get("physical_subtype", "") == subtype]
    keys = {
        "date": lambda p: p.get("date_created", ""),
        "client": lambda p: p.get("client_name", "").lower(),
        "project": lambda p: p.get("project_name", "").lower(),
    }
    rows.sort(key=keys.get(column, keys["date"]), reverse=reverse)
    return rows, {name: len(group) for name, group in groups.items()}
