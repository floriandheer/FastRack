"""Websites that are never finished: which ones, which sit under which, and what is online of each. No windows.

A personal website is *ongoing* unless you say otherwise: it has no progress steps, and a fixed place on the Overview.
A client's website gets delivered, so it keeps its steps. Either can be changed (ONGOING_KEY in the project's metadata).

A site can sit under another one: floriandheer.com/wiki under floriandheer.com. That follows from their addresses, or is
chosen by hand (PARENT_KEY: the parent's id, or "" for none). There is one level: a parent isn't a child itself.

Publish makes the folder online the same as the one on this computer, and so removes what is only online. folders_to_keep()
says which folders in there belong to other sites, so that publishing a parent never removes its children.
"""
import ntpath
import os
import posixpath
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from pipeline_categories import archive_category
from project_listing import is_personal
from shared_notes import is_project_note

ONGOING_KEY, PARENT_KEY = "ongoing", "parent_site"

# Folders under 02_Development that are not site source: dependencies, VCS,
# editor state (Obsidian rewrites .obsidian/ just by being open), VitePress
# caches/output, and the DokuWiki copy the publish itself downloads into
# brainii/ (which would otherwise make every next publish look stale).
SOURCE_SKIP_DIRS = {
    "node_modules", ".git", ".claude", ".obsidian", ".temp", ".cache",
    "cache", "dist", "dist-check", "__pycache__", "brainii",
}

# Ignore differences smaller than this (filesystem timestamp granularity).
STALE_TOLERANCE_SECONDS = 2.0


# ----- which sites

def is_website(project: Dict) -> bool:
    return archive_category(project.get("project_type", "")) == "Web"


def is_ongoing(project: Dict) -> bool:
    meta = project.get("metadata") or {}
    if not is_website(project) or meta.get("is_sandbox"):
        return False
    chosen = meta.get(ONGOING_KEY)
    return is_personal(project) if chosen is None else bool(chosen)


def on_the_board(project: Dict) -> bool:
    """It has its fixed place on the Overview."""
    return project.get("status") == "active" and is_ongoing(project)


# ----- which sits under which

def _address(url: str) -> Tuple[str, str]:
    """("floriandheer.com", "wiki") of https://www.floriandheer.com/wiki/."""
    url = (url or "").strip()
    try:
        parts = urlsplit(url if "://" in url else f"//{url}")
        host = (parts.hostname or "").lower()
    except ValueError:
        return "", ""
    return host[4:] if host.startswith("www.") else host, parts.path.strip("/")


def _below(child: str, parent: str) -> str:
    """The folder of `child` in the site `parent`, by their addresses: "wiki" for a folder and for wiki.<parent>. "" if it isn't one."""
    (host, path), (above, root) = _address(child), _address(parent)
    if not host or not above:
        return ""
    if host == above:
        inside = path != root and (not root or path.startswith(root + "/"))
        return path[len(root):].strip("/") if inside else ""
    return host[:-len(above) - 1] if not root and host.endswith("." + above) else ""


def parents(projects: List[Dict], addresses: Dict[str, str]) -> Dict[str, str]:
    """{child's id: parent's id}. addresses: the live address of each site, by project id."""
    sites = {p["id"]: p for p in projects if is_website(p)}
    found = {}
    for pid, project in sites.items():
        chosen = (project.get("metadata") or {}).get(PARENT_KEY)
        if chosen is not None:
            if chosen in sites and chosen != pid:
                found[pid] = chosen
            continue
        # The shortest address is the top of the family.
        above = [other for other in sites if other != pid and _below(addresses.get(pid, ""), addresses.get(other, ""))]
        if above:
            found[pid] = min(above, key=lambda other: (len("".join(_address(addresses[other]))), other))
    top = {}
    for pid in found:
        above, seen = found[pid], {pid}
        while above in found and above not in seen:
            seen.add(above)
            above = found[above]
        if above not in seen:               # two that were put under each other are both on their own
            top[pid] = above
    return top


def families(projects: List[Dict], under: Dict[str, str]) -> List[List[Dict]]:
    """Each parent with its children, always in the same order: families before single sites, then by name."""
    by_name = lambda p: ((p.get("project_name") or "").lower(), p["id"])
    ids = {p["id"] for p in projects}
    above = {under[p["id"]] for p in projects if p["id"] in under}
    tops = sorted((p for p in projects if under.get(p["id"]) not in ids), key=lambda p: (p["id"] not in above, by_name(p)))
    return [[top] + sorted((p for p in projects if under.get(p["id"]) == top["id"]), key=by_name) for top in tops]


# ----- what is online

def newest_source_change(dev_dir: str, exclude_dir: str = "") -> Tuple[float, str]:
    """Return (mtime, path) of the most recently modified source file."""
    exclude = os.path.normcase(os.path.abspath(exclude_dir)) if exclude_dir else ""
    newest, newest_path = 0.0, ""
    for dirpath, dirs, files in os.walk(dev_dir):
        dirs[:] = [
            d for d in dirs
            if d not in SOURCE_SKIP_DIRS
            and os.path.normcase(os.path.abspath(os.path.join(dirpath, d))) != exclude
        ]
        for name in files:
            if is_project_note(name):           # what you write in FastRack isn't the site
                continue
            path = os.path.join(dirpath, name)
            try:
                mtime = os.path.getmtime(path)
            except OSError:
                continue
            if mtime > newest:
                newest, newest_path = mtime, path
    return newest, newest_path


def newest_export_file(export_dir: str) -> float:
    newest = 0.0
    if not os.path.isdir(export_dir):
        return newest
    for dirpath, _dirs, files in os.walk(export_dir):
        for name in files:
            try:
                newest = max(newest, os.path.getmtime(os.path.join(dirpath, name)))
            except OSError:
                pass
    return newest


@dataclass(frozen=True)
class Online:
    """What Publish last put online, and what changed since."""
    published: Optional[float] = None       # when; None: never, as far as FastRack knows
    changed: str = ""                       # what is newer than what is online: a file, or "a new export"
    cut_off: bool = False                   # the last upload didn't finish
    wordpress: bool = False                 # what you change in WordPress itself can't be seen from here

    @property
    def waiting(self) -> bool:
        return self.cut_off or bool(self.changed)


def _child(folder: Path, name: str) -> Optional[Path]:
    try:
        return next((p for p in folder.iterdir() if p.name.lower() == name and p.is_dir()), None)
    except OSError:
        return None


def _last_backup(folder: Path) -> Optional[float]:
    """When it was published before FastRack kept that: Publish makes a zip of what it uploaded."""
    personal = folder.parent.name.lower() == "_personal"
    root = folder.parent.parent / "_Backups" / "_Personal" if personal else folder.parent / "_Backups"
    try:
        return max((p.stat().st_mtime for p in (root / folder.name).glob("pub_*.zip")), default=None)
    except OSError:
        return None


def online(folder: str, site: Dict, wordpress: bool = False) -> Online:
    """Reads the site's folder, so on a thread. site: what Publish keeps about it (web_publish_config.json), or {}."""
    root = Path(folder)
    published = site.get("published_at") or _last_backup(root)
    cut_off = bool(site.get("upload_cut_off"))
    if not published:
        return Online(cut_off=cut_off, wordpress=wordpress)
    content = site.get("published_content") or published
    export = site.get("export_dir") or str(_child(root, "03_publish") or "")
    source = site.get("dev_dir") or str(_child(root, "02_development") or "")
    changed = ""
    if not wordpress and source:
        when, path = newest_source_change(source, exclude_dir=export)
        if when > content + STALE_TOLERANCE_SECONDS:
            changed = os.path.relpath(path, source).replace(os.sep, "/")
    if not changed and export and newest_export_file(export) > content + STALE_TOLERANCE_SECONDS:
        changed = "a new export"
    return Online(published, changed, cut_off, wordpress)


# ----- what Publish has to leave alone

class SamePlace(Exception):
    """Two sites are uploaded to one folder: each would remove the other."""


def _place(site: Dict) -> Tuple[str, str, str]:
    """(server, login, folder) a site is uploaded to; the server is "" when that isn't filled in."""
    ftp = site.get("ftp") or {}
    folder = posixpath.normpath("/" + (ftp.get("remote_path") or "/").replace("\\", "/").strip().strip("/"))
    return (ftp.get("host") or "").strip().lower().rstrip("."), (ftp.get("username") or "").strip().lower(), folder


def _folder_name(site_key: str) -> str:
    return ntpath.basename(site_key.rstrip("\\/")).lower()


def folders_to_keep(site_key: str, sites: Dict[str, Dict], projects: List[Dict], addresses: Dict[str, str]) -> List[str]:
    """The folders in the online place of this site that belong to other sites, seen from that place: ["hobi", "wiki"].

    sites: Publish's settings by site. Known for sure from where the others are uploaded to; for a child that has another
    login, or none yet, by its address and its name. SamePlace when another site is uploaded to the same folder."""
    host, login, mine = _place(sites[site_key])
    keep, sure = set(), set()
    for key, other in sites.items():
        server, user, folder = _place(other)
        if key == site_key or not host or server != host:
            continue
        if folder == mine and user == login:
            raise SamePlace(key)
        if folder != mine and folder.startswith(mine.rstrip("/") + "/"):
            keep.add(folder[len(mine.rstrip("/")) + 1:])
        if user == login:                   # inside this one or beside it: either way its folder is known
            sure.add(_folder_name(key))
    name_of = {p["id"]: _folder_name(p.get("path") or "") for p in projects}
    own = next((pid for pid, name in name_of.items() if name == _folder_name(site_key)), None)
    under = parents(projects, addresses)
    for project in projects:
        pid = project["id"]
        inside = _below(addresses.get(pid, ""), addresses.get(own, ""))
        chosen = own is not None and own in (under.get(pid), (project.get("metadata") or {}).get(PARENT_KEY))
        if pid == own or name_of[pid] in sure or not (inside or chosen):
            continue
        ftp_folder = next((_place(s)[2] for k, s in sites.items() if _folder_name(k) == name_of[pid]), "/")
        keep |= {inside, name_of[pid], posixpath.basename(ftp_folder)}
    return sorted(k for k in keep if k)


def keep_masks(folders: List[str], local_dir: str, remote_path: str) -> List[str]:
    """Those folders as WinSCP file masks. Each in three ways, so that one that doesn't fit the server doesn't matter: from the
    start of the synchronization, by its whole path online, and by its whole path here."""
    base = remote_path.replace("\\", "/").strip().rstrip("/")
    base = base if base.startswith("/") or not base else f"*/{base}"
    masks = []
    for folder in folders:
        masks += [f"./{folder}/", f"{base}/{folder}/", ntpath.join(local_dir, *folder.split("/")) + "\\"]
    # Signs that mean something in a mask or in a script: any one character.
    return [re.sub(r'[;,|\[\]"%<>]', "?", mask) for mask in masks]
