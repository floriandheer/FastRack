"""
Channels: where finished work leaves a project.

A site channel puts a project's publish folder on one of the websites without
copying it: the site gets a folder junction (a link) at

    <site>/wp-content/uploads/fastrack/<channel>/<project folder>

pointing at the project's publish folder. The project stays the ground truth:
nothing is stored twice on this PC, and a file updated in the project is what
the site serves. The site's FastRack Media helper (channels_assets/
fastrack-media.php, a must-use plugin) puts those files in the Media Library
the next time wp-admin is opened, never makes resized copies of them (they
would be written into the project), and never deletes them from disk.

A social channel has no site: its queue is the post images made in the
project (Edit in Affinity writes them to _aff); you mark each one posted, and
that mark is kept in the project folder too (_aff/.fastrack_posted.json).

Channel fields:
    name, icon, description
    site          the website project's folder name under Web/_Personal (and
                  Laragon's www), or None for a social channel
    categories / project_types / applies_when
                  which projects feed it (applies_when: project_workflow
                  PREDICATES name)
    source        the project's publish folder: a loose path (matched like
                  project_workflow.ProjectProbe.find_folder) or, starting with
                  "_", a folder by that exact name in the project root
    extensions    the files that count
"""

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from pipeline_categories import archive_category
from project_workflow import IMAGE_EXTENSIONS, PREDICATES, ProjectProbe
from shared_json_store import read_json, write_json
from shared_recordings import WEB_AUDIO

VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov"}
POST_EXTENSIONS = {".jpg", ".jpeg", ".png"}

UPLOADS_SUBDIR = "fastrack"
HELPER_NAME = "fastrack-media.php"
HELPER_SOURCE = Path(__file__).parent / "channels_assets" / HELPER_NAME
POSTED_FILE = ".fastrack_posted.json"
MAX_FILES = 2000

CHANNELS: Dict[str, Dict] = {
    "webshop": {
        "name": "Webshop", "icon": "🛒", "site": "alles3d",
        "description": "Product photos on alles3d.be",
        "project_types": ["Physical"], "applies_when": "physical_product",
        "source": "Production/Documentation/Product_Photo/Publish",
        "extensions": IMAGE_EXTENSIONS,
    },
    "portfolio": {
        "name": "Portfolio", "icon": "🖼️", "site": "floriandheer",
        "description": "Renders and films on floriandheer.com",
        "categories": ["Visual"],
        "source": "_publish",
        "extensions": IMAGE_EXTENSIONS | VIDEO_EXTENSIONS,
    },
    "hyphenv": {
        "name": "HYPHEN-V", "icon": "🎧", "site": "hyphen-v",
        "description": "DJ sets on hyphen-v.com",
        "project_types": ["Audio-DJ"],
        "source": "_publish",
        "extensions": WEB_AUDIO | IMAGE_EXTENSIONS,
        "required_extensions": WEB_AUDIO,
        "waiting_for": "Add web audio to _publish",
    },
    "social": {
        "name": "Social post", "icon": "📱", "site": None,
        "description": "Post images made with Edit in Affinity, ready to post",
        "project_types": ["Photo"],
        "source": "_aff",
        "extensions": POST_EXTENSIONS,
    },
}

# Item states
NOT_READY = "not_ready"   # no publish folder, or nothing in it yet
READY = "ready"           # files waiting: not on the site / not all posted
LINKED = "linked"         # on the site (site) / everything posted (social)
BROKEN = "broken"         # the site's link points somewhere else or nowhere

STATE_LABELS = {
    NOT_READY: "Not ready",
    READY: "Ready",
    LINKED: "Linked locally",
    BROKEN: "Link broken",
}


@dataclass
class Item:
    project: Dict
    folder: Optional[Path]          # the project folder on disk
    source: Optional[Path]          # its publish folder, when it has one
    files: List[str] = field(default_factory=list)   # relative to source
    state: str = NOT_READY
    link: Optional[Path] = None     # where the site's link is / would be
    posted: List[str] = field(default_factory=list)  # social: files marked posted
    channel: str = ""
    waiting_for: str = ""

    @property
    def name(self) -> str:
        return self.folder.name if self.folder else self.project.get("project_name", "?")

    def summary(self) -> str:
        n = len(self.files)
        files = f"{n} file" + ("" if n == 1 else "s")
        if self.state == NOT_READY:
            return self.waiting_for
        if self.state == BROKEN:
            return "the site's link points elsewhere - Publish again to fix it"
        if self.posted is not None:  # social
            left = sum(1 for f in self.files if f not in self.posted)
            return f"{files}, all posted" if left == 0 else f"{files}, {left} to post"
        return files


# ---------------------------------------------------------------------------
# Where things are
# ---------------------------------------------------------------------------

def _rack():
    from rack_settings import get_rack_settings
    return get_rack_settings()


def project_folder(project: Dict) -> Optional[Path]:
    """The project's folder on disk: the work-drive path for active projects,
    falling back to the stored path (archived projects)."""
    stored = project.get("path", "")
    if not stored:
        return None
    if project.get("status", "active") == "active":
        try:
            work = Path(_rack().convert_to_work_drive_path(stored))
            if work.exists():
                return work
        except Exception:
            pass
    return Path(stored)


def laragon_www() -> Path:
    """Laragon's www folder, as set in the Laragon Workspace tool."""
    try:
        from shared_appdata import get_appdata_path
        cfg = json.loads((get_appdata_path() / "laragon_config.json").read_text(encoding="utf-8"))
        if cfg.get("laragon_www_path"):
            return Path(cfg["laragon_www_path"])
    except Exception:
        pass
    return Path(r"C:\laragon\www")


def site_root(site: str) -> Optional[Path]:
    """The WordPress install of a website project: its 02_Development (where
    floriandheer and hyphen-v live, Laragon links to them), else Laragon's
    www/<site> (alles3d). None when neither holds a wp-content."""
    candidates = []
    try:
        web = Path(_rack().get_work_path("Web"))
        candidates += [web / "_Personal" / site / "02_Development", web / site / "02_Development"]
    except Exception:
        pass
    candidates.append(laragon_www() / site)
    for root in candidates:
        if (root / "wp-content").is_dir():
            return root
    return None


def site_url(site: str) -> str:
    """The site's local address (Laragon's <name>.test)."""
    return f"http://{site.lower()}.test"


def channel_dir(channel_key: str, root: Path) -> Path:
    return root / "wp-content" / "uploads" / UPLOADS_SUBDIR / channel_key


def link_name(folder_name: str) -> str:
    """A web-safe folder name for a project: '2026-12-03_Zele_Nikon Z7II'
    -> '2026-12-03_Zele_Nikon-Z7II'."""
    return re.sub(r"[^A-Za-z0-9._-]+", "-", folder_name).strip("-.") or "project"


def helper_path(root: Path) -> Path:
    return root / "wp-content" / "mu-plugins" / HELPER_NAME


def helper_state(root: Path) -> str:
    """'missing', 'outdated' or 'installed' (the site's copy of the helper
    against the one shipped with FastRack)."""
    installed = helper_path(root)
    if not installed.is_file():
        return "missing"
    try:
        if installed.read_bytes() != HELPER_SOURCE.read_bytes():
            return "outdated"
    except OSError:
        return "outdated"
    return "installed"


def install_helper(root: Path) -> Path:
    """Copy the FastRack Media helper into the site's mu-plugins (must-use
    plugins load without activating)."""
    target = helper_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(HELPER_SOURCE.read_bytes())
    return target


# ---------------------------------------------------------------------------
# Which projects feed a channel, and where they stand
# ---------------------------------------------------------------------------

def feeds(channel_key: str, project: Dict) -> bool:
    spec = CHANNELS[channel_key]
    project_type = project.get("project_type", "")
    if spec.get("project_types") and project_type not in spec["project_types"]:
        return False
    if spec.get("categories") and archive_category(project_type) not in spec["categories"]:
        return False
    predicate = spec.get("applies_when")
    if predicate:
        probe = ProjectProbe(project, None)
        if not PREDICATES[predicate](probe):
            return False
    return True


def source_folder(channel_key: str, folder: Optional[Path]) -> Optional[Path]:
    """The project's publish folder for this channel, or None."""
    if folder is None:
        return None
    spec = CHANNELS[channel_key]["source"]
    probe = ProjectProbe({}, str(folder))
    if spec.startswith("_"):
        return probe.child(probe.root, spec)
    return probe.find_folder(spec)


def source_path_for(channel_key: str, folder: Path) -> Path:
    """Where the publish folder is, or would be made."""
    found = source_folder(channel_key, folder)
    if found is not None:
        return found
    spec = CHANNELS[channel_key]["source"]
    return folder.joinpath(*[p for p in re.split(r"[\\/]", spec) if p])


def _list_files(source: Path, extensions, *, onerror=None) -> List[str]:
    out = []
    for dirpath, dirnames, filenames in os.walk(source, onerror=onerror):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            if os.path.splitext(name)[1].lower() in extensions:
                out.append(os.path.relpath(os.path.join(dirpath, name), source).replace("\\", "/"))
                if len(out) >= MAX_FILES:
                    return out
    return out


def _required_files(spec: Dict, source: Path, *, onerror=None) -> List[str]:
    return _list_files(source, spec.get("required_extensions", spec["extensions"]), onerror=onerror)


def _same_folder(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def read_posted(source: Optional[Path]) -> List[str]:
    """A damaged file is kept aside in the folder; one that cannot be read
    gives no marks and is not saved over by write_posted."""
    if source is None:
        return []
    try:
        data = read_json(source / POSTED_FILE, default=dict,
                         valid=lambda d: isinstance(d, dict) and isinstance(d.get("posted", []), list))
        return [str(x) for x in data.get("posted", [])]
    except OSError:
        return []


def write_posted(source: Path, posted: List[str]) -> None:
    # In the project folder, which syncs: never leave half a file for it.
    write_json(source / POSTED_FILE, {"posted": sorted(set(posted))}, indent=2)


def item_for(channel_key: str, project: Dict, folder: Optional[Path] = None,
             root: Optional[Path] = None) -> Item:
    """Where one project stands in a channel. `root` is the site's WordPress
    install (site_root); looked up when not given."""
    spec = CHANNELS[channel_key]
    folder = folder if folder is not None else project_folder(project)
    source = source_folder(channel_key, folder)
    item = Item(project=project, folder=folder, source=source, channel=channel_key,
                waiting_for="no publish folder yet")
    if source is not None:
        item.files = _list_files(source, spec["extensions"])
        item.waiting_for = spec.get("waiting_for", "no eligible files in the publish folder")

    if spec["site"] is None:  # social
        item.posted = read_posted(source)
        if item.files:
            done = all(f in item.posted for f in item.files)
            item.state = LINKED if done else READY
        return item

    item.posted = None
    if root is None:
        root = site_root(spec["site"])
    if root is not None and folder is not None:
        item.link = channel_dir(channel_key, root) / link_name(folder.name)
    if item.link is not None and os.path.lexists(item.link):
        item.state = LINKED if source is not None and _same_folder(item.link, source) else BROKEN
    elif item.files and (not spec.get("required_extensions") or _required_files(spec, source)):
        item.state = READY
    return item


def queue(channel_key: str, projects: List[Dict], include_not_ready: bool = False) -> List[Item]:
    """The channel's projects, newest first: those with something to publish
    or already published, plus (include_not_ready) the rest that feed it."""
    spec = CHANNELS[channel_key]
    root = site_root(spec["site"]) if spec["site"] else None
    items = []
    for project in projects:
        if not feeds(channel_key, project):
            continue
        item = item_for(channel_key, project, root=root)
        if item.state != NOT_READY or include_not_ready:
            items.append(item)
    items.sort(key=lambda i: i.name, reverse=True)
    return items


# ---------------------------------------------------------------------------
# Publishing (site channels)
# ---------------------------------------------------------------------------

class PublishError(Exception):
    pass


def _make_junction(target: Path, link: Path) -> None:
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def _is_link(path: Path) -> bool:
    return os.path.isjunction(path) or os.path.islink(path)


def unpublish(item: Item) -> None:
    """Take the project off the site: remove the link only. The project's
    files are never touched (a junction is removed with rmdir, which can't
    delete what it points at)."""
    link = item.link
    if link is None or not os.path.lexists(link):
        return
    if not _is_link(link):
        raise PublishError(f"{link} is a real folder, not a FastRack link: left alone.")
    if os.path.islink(link):
        os.unlink(link)
    else:
        os.rmdir(link)


def publish(item: Item) -> Path:
    """Put the project's publish folder on the site (a link, not a copy).
    A link that points elsewhere (the project moved) is replaced."""
    if item.source is None:
        raise PublishError("This project has no publish folder yet.")
    if item.link is None:
        raise PublishError("The website's WordPress folder wasn't found.")
    spec = CHANNELS[item.channel]
    if not feeds(item.channel, item.project):
        raise PublishError("This project does not feed this channel.")

    def report_error(error):
        raise error

    if not _required_files(spec, item.source, onerror=report_error):
        raise PublishError(spec.get("waiting_for", "No eligible files in the publish folder."))
    if os.path.lexists(item.link):
        if _same_folder(item.link, item.source):
            return item.link
        unpublish(item)
    item.link.parent.mkdir(parents=True, exist_ok=True)
    _make_junction(item.source, item.link)
    item.state = LINKED
    return item.link


def mark_posted(item: Item, names: List[str], posted: bool = True) -> None:
    """Social: mark files posted (or not), saved in the publish folder."""
    if item.source is None:
        return
    current = set(read_posted(item.source))
    current = current | set(names) if posted else current - set(names)
    write_posted(item.source, sorted(current))
    item.posted = sorted(current)
    item.state = LINKED if item.files and all(f in current for f in item.files) else READY
