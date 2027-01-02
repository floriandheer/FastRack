"""What the first page of the Data Manager shows beside the dates (data_dates.py): room on the drives, whether the NAS is there, and the last copies.

around() reads, and a network folder that is away can take long: call it on a thread. recent() only sorts what data_dates.gather() saw.
"""
import os
import shutil

import data_dates as dates
import shared_nas

LOW = 0.1           # with less than this part free a drive is almost full
GB = 1000 ** 3


def room(free) -> str:
    return f"{free / GB / 1000:.1f} TB free" if free >= 1000 * GB else f"{free / GB:.0f} GB free" if free >= 10 * GB else f"{free / GB:.1f} GB free"


def drives(places) -> list:
    """[{"name", "path", "text", "part": how full, "low"}] for (name, path). Folders on one drive are one row, a path that isn't there says so."""
    out, seen = [], {}
    for name, path in places:
        if not path:
            continue
        if len(path) == 2 and path[1] == ":":       # "I:" alone is the folder you were in on that drive
            path += "\\"
        try:
            drive, size = os.stat(path).st_dev, shutil.disk_usage(path)
        except OSError:
            out.append({"name": name, "path": path, "text": "Not there", "part": 0, "low": False})
            continue
        if drive in seen:
            seen[drive]["name"] += f", {name.lower()}"
            continue
        seen[drive] = {"name": name, "path": path, "text": room(size.free), "part": 1 - size.free / size.total if size.total else 0,
                       "low": bool(size.total) and size.free < LOW * size.total}
        out.append(seen[drive])
    return out


def around(settings, nas="") -> dict:
    """On a thread. {"drives", "nas": "" without an address, "on" or "off"}"""
    found = drives((("Work", settings.get_active_base()), ("Archive", settings.get_archive_base()), ("Software", settings.get_mapped_software_path())))
    try:
        there = shared_nas.find_folder(nas) is not None if nas else None
    except ValueError:              # what was filled in is no address
        there = False
    return {"drives": found, "nas": "" if there is None else "on" if there else "off"}


def recent(facts, names, now=None, most=5) -> list:
    """[{"text", "when"}]: the last copies, the newest first. names: {tool: what it is called}."""
    runs, programs = facts.get("runs", {}), facts.get("software", {})
    seen = [(when, names[tool]) for tool, when in {**runs, dates.RESOLUME: facts.get("resolume")}.items() if tool in names]
    for key, when in runs.items():
        tool, _, program = key.partition("/")
        if program:
            seen.append((when, f"{programs.get(program, {}).get('label', program.capitalize())} settings"))
    seen.append(((facts.get("profile") or {}).get("when"), "FastRack itself"))
    seen += [(site["when"], f"{site['name']} website") for site in facts.get("websites") or []]
    return [{"text": text, "when": dates.said(when, now)} for when, text in sorted((s for s in seen if s[0]), reverse=True)[:most]]
