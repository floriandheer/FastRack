"""
Project workflow: where a project is in its process, read from its folder.

A subtype in pipeline_categories may carry a ``workflow``: its steps, in
order. FastRack doesn't store which step a project has reached; it reads it
from the folder each time it is asked (RAW files there, pictures in _export,
an invoice in _LIBRARY, ...), so work done outside FastRack counts too.

Step fields:
    key           unique within the workflow; a tick by hand is saved under it
    name          the checklist label, said as the thing to do ("Export")
    icon          emoji on the next-step button
    action        what the next-step button does: the key of one of the
                  category's project scripts ("open_root_darktable"), or a
                  built-in: "archive", "invoice", "open_folder"
    folder        for "open_folder": the subfolder to open, matched loosely
                  (find_folder), else the project folder itself
    done_when     a DETECTORS name: reads the project and returns
                  Evidence(done, note)
    applies_when  optional PREDICATES name ("!name" negates): the step is left
                  out of this project's list when it is False
    anytime       True for a step that can happen at any point (an invoice
                  that WooCommerce makes with the order): it doesn't count
                  for the frontier below

Where a project is: the furthest step done, in order, is the frontier. Steps
before it that were never done were skipped (an archived shoot that was not
exported is not waiting for an export). The next step is, in list order, the
first step that is not done and is past the frontier or an anytime step.
What the folder can't show can be ticked by hand: the ticked keys are kept in
the project's metadata under TICKED_KEY.
"""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

from pipeline_categories import CATEGORIES, project_type_info
from shared_photo_import import RAW_EXTENSIONS, ROOT_EXTENSIONS

TICKED_KEY = "workflow_done"

BUILTIN_ACTIONS = ("archive", "invoice", "open_folder")

PICTURE_EXTENSIONS = RAW_EXTENSIONS | ROOT_EXTENSIONS
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".tif", ".tiff", ".heic", ".bmp"}
EXPORT_FOLDER_NAMES = ("_export", "darktable_exported")
INVOICE_HINTS = ("invoice", "factuur")
INVOICE_EXTENSIONS = {".lnk", ".pdf"}
LIBRARY_DIRNAME = "_LIBRARY"

# Upper bound on directory entries a single "is there anything below here?"
# probe may read, so a huge tree can't stall the panel.
MAX_WALK_ENTRIES = 4000

# Step states, as shown in the checklist.
DONE, SKIPPED, NEXT, TODO = "done", "skipped", "next", "todo"


@dataclass
class Evidence:
    done: bool
    note: str = ""


@dataclass
class StepState:
    key: str
    name: str
    icon: str
    action: str
    folder: str
    state: str           # DONE / SKIPPED / NEXT / TODO
    note: str            # what the folder showed ("86 shots", "_export is empty")
    ticked: bool = False  # done because it was ticked by hand
    anytime: bool = False

    @property
    def done(self) -> bool:
        return self.state == DONE


@dataclass
class WorkflowState:
    steps: List[StepState] = field(default_factory=list)

    @property
    def next_step(self) -> Optional[StepState]:
        return next((s for s in self.steps if s.state == NEXT), None)

    @property
    def done_count(self) -> int:
        return sum(1 for s in self.steps if s.state in (DONE, SKIPPED))

    @property
    def complete(self) -> bool:
        return self.next_step is None


# ---------------------------------------------------------------------------
# Reading the folder
# ---------------------------------------------------------------------------

def _strip_prefix(name: str) -> str:
    """'03_Outgoing' -> 'outgoing', '_Incoming' -> 'incoming'."""
    return re.sub(r"^[\d_\s.-]+", "", name).lower()


class ProjectProbe:
    """The project and its folder, with directory listings cached so the
    detectors of one assessment share them."""

    def __init__(self, project: Dict, folder: Optional[str]):
        self.project = project
        self.metadata = project.get("metadata") or {}
        self.root = Path(folder) if folder else None
        self._listings: Dict[str, List[os.DirEntry]] = {}

    def entries(self, path: Optional[Path]) -> List[os.DirEntry]:
        if path is None:
            return []
        key = str(path)
        if key not in self._listings:
            try:
                with os.scandir(path) as it:
                    self._listings[key] = list(it)
            except OSError:
                self._listings[key] = []
        return self._listings[key]

    def subdirs(self, path: Optional[Path]) -> List[Path]:
        out = []
        for e in self.entries(path):
            try:
                if e.is_dir():
                    out.append(Path(e.path))
            except OSError:
                pass
        return out

    def files(self, path: Optional[Path], extensions: Optional[Iterable[str]] = None) -> List[str]:
        exts = set(extensions) if extensions is not None else None
        out = []
        for e in self.entries(path):
            try:
                if e.is_file() and (exts is None or os.path.splitext(e.name)[1].lower() in exts):
                    out.append(e.name)
            except OSError:
                pass
        return out

    def child(self, parent: Optional[Path], name: str) -> Optional[Path]:
        """`parent/name`, matched case-insensitively, or None."""
        lowered = name.lower()
        return next((d for d in self.subdirs(parent) if d.name.lower() == lowered), None)

    def find_folder(self, spec: str) -> Optional[Path]:
        """A subfolder of the project by a loose path: each part matches a
        folder by name with any number prefix ignored and case-insensitively,
        so "Production/Documentation" finds 02_Production/Documentation and
        01_Production/documentation alike. None when it isn't there."""
        current = self.root
        for part in [p for p in re.split(r"[\\/]", spec) if p]:
            wanted = _strip_prefix(part)
            current = next((d for d in self.subdirs(current)
                            if _strip_prefix(d.name) == wanted), None)
            if current is None:
                return None
        return current

    def find_folders(self, *stems: str) -> List[Path]:
        """Top-level folders whose name, number prefix ignored, is one of
        `stems` (e.g. 'outgoing' finds 02_Outgoing and 03_Outgoing)."""
        wanted = {s.lower() for s in stems}
        return [d for d in self.subdirs(self.root) if _strip_prefix(d.name) in wanted]

    def first_file_below(self, path: Optional[Path],
                         extensions: Optional[Iterable[str]] = None) -> Optional[str]:
        """Name of some file anywhere below `path` (with one of the
        extensions, if given), or None. Bounded by MAX_WALK_ENTRIES."""
        if path is None:
            return None
        exts = set(extensions) if extensions is not None else None
        pending, seen = [str(path)], 0
        while pending:
            try:
                with os.scandir(pending.pop()) as it:
                    for e in it:
                        seen += 1
                        if seen > MAX_WALK_ENTRIES:
                            return None
                        try:
                            if e.is_dir():
                                pending.append(e.path)
                            elif exts is None or os.path.splitext(e.name)[1].lower() in exts:
                                return e.name
                        except OSError:
                            pass
            except OSError:
                pass
        return None


def _stem(name: str) -> str:
    return os.path.splitext(name)[0].lower()


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


# ---------------------------------------------------------------------------
# Detectors: is the step done, and what did the folder show?
# ---------------------------------------------------------------------------

def _photo_folders(p: ProjectProbe) -> List[Path]:
    """Where a photo project's pictures sit: the project folder, its RAW
    folder and (older projects) its other plain subfolders ('Birds',
    'HDRI 1'); not _export, _aff or other underscore folders."""
    folders = [p.root] if p.root else []
    for d in p.subdirs(p.root):
        if not d.name.startswith("_") and d.name.lower() != "darktable_exported":
            folders.append(d)
    return folders


def photo_imported(p: ProjectProbe) -> Evidence:
    shots = set()
    for folder in _photo_folders(p):
        shots.update(_stem(n) for n in p.files(folder, PICTURE_EXTENSIONS))
    if shots:
        return Evidence(True, _plural(len(shots), "shot"))
    return Evidence(False, "no pictures yet")


def photo_in_darktable(p: ProjectProbe) -> Evidence:
    """Darktable writes a sidecar (IMG_1.NEF.xmp) for every picture it
    imports, beside the picture. Older projects developed elsewhere have
    IMG_1.xmp sidecars, which count too."""
    darktable = other = 0
    for folder in _photo_folders(p):
        for name in p.files(folder, {".xmp"}):
            if os.path.splitext(name[:-4])[1].lower() in PICTURE_EXTENSIONS:
                darktable += 1
            else:
                other += 1
    if darktable:
        return Evidence(True, f"{darktable} in Darktable")
    if other:
        return Evidence(True, f"{_plural(other, 'sidecar')}")
    return Evidence(False, "not opened in Darktable yet")


def photo_exported(p: ProjectProbe) -> Evidence:
    for name in EXPORT_FOLDER_NAMES:
        folder = p.child(p.root, name)
        count = len(p.files(folder, IMAGE_EXTENSIONS)) if folder else 0
        if count:
            return Evidence(True, f"{count} in {folder.name}")
    return Evidence(False, "_export is empty")


def archived(p: ProjectProbe) -> Evidence:
    if p.project.get("status") == "archived":
        return Evidence(True, "archived")
    return Evidence(False, "")


def invoice_filed(p: ProjectProbe) -> Evidence:
    """An invoice (or a shortcut to the filed one in the bookkeeping
    archive) in _LIBRARY - where WooCommerce orders get theirs - in an
    Outgoing folder - where the Invoice Manager's "WooCommerce project"
    invoice puts its shortcut - or in the project folder itself."""
    folders = [p.child(p.root, LIBRARY_DIRNAME), *p.find_folders("outgoing"), p.root]
    for folder in folders:
        for name in p.files(folder, INVOICE_EXTENSIONS):
            if any(hint in name.lower() for hint in INVOICE_HINTS):
                return Evidence(True, os.path.splitext(name)[0])
    return Evidence(False, "none in _LIBRARY")


def physical_modelled(p: ProjectProbe) -> Evidence:
    for folder in p.find_folders("production"):
        if p.first_file_below(folder):
            return Evidence(True, f"work in {folder.name}")
    return Evidence(False, "Production is empty")


def physical_outgoing(p: ProjectProbe) -> Evidence:
    for folder in p.find_folders("outgoing", "export"):
        if p.first_file_below(folder):
            return Evidence(True, f"files in {folder.name}")
    return Evidence(False, "Outgoing is empty")


def product_photos_picked(p: ProjectProbe) -> Evidence:
    publish = p.find_folder("Production/Documentation/Product_Photo/Publish")
    count = len(p.files(publish, IMAGE_EXTENSIONS)) if publish else 0
    if count:
        return Evidence(True, _plural(count, "photo"))
    return Evidence(False, "Product_Photo/Publish is empty")


def _published(channel: str, p: ProjectProbe, noun: str, missing: str) -> Evidence:
    """The project's publish folder is linked into the channel's site
    (Business > Channels)."""
    import shared_channels
    if p.root is None:
        return Evidence(False, missing)
    item = shared_channels.item_for(channel, p.project, folder=p.root)
    if item.state == shared_channels.LINKED:
        return Evidence(True, f"{_plural(len(item.files), noun)} on the site")
    if item.state == shared_channels.BROKEN:
        return Evidence(False, "link broken: publish again")
    return Evidence(False, missing)


def webshop_published(p: ProjectProbe) -> Evidence:
    return _published("webshop", p, "photo", "not on the webshop yet")


def hyphenv_published(p: ProjectProbe) -> Evidence:
    return _published("hyphenv", p, "file", "not on HYPHEN-V yet")


DJ_AUDIO = {".mp3", ".m4a", ".ogg", ".opus", ".wav", ".aif", ".aiff", ".flac"}


def _ableton_recorded(p: ProjectProbe, max_depth: int = 3) -> Optional[str]:
    """An audio file in an Ableton project's Samples/Recorded folder (what
    Ableton recorded) within a few levels of the project folder."""
    if p.root is None:
        return None
    pending = [(p.root, 0)]
    while pending:
        folder, depth = pending.pop()
        for sub in p.subdirs(folder):
            if sub.name.lower() == "recorded" and folder.name.lower() == "samples":
                found = p.first_file_below(sub, DJ_AUDIO)
                if found:
                    return found
            elif depth < max_depth and not sub.name.startswith("."):
                pending.append((sub, depth + 1))
    return None


def dj_recording(p: ProjectProbe) -> Evidence:
    """A set in the project: in _publish or *_Recordings (any depth), an
    audio file right in the project folder (older DJ projects), or what an
    Ableton project in it recorded (Samples/Recorded). Not Samples/Imported:
    those are the tracks that were played, not the recording."""
    for folder in (p.child(p.root, "_publish"), *p.find_folders("recordings")):
        name = p.first_file_below(folder, DJ_AUDIO)
        if name:
            return Evidence(True, name)
    loose = p.files(p.root, DJ_AUDIO)
    if loose:
        return Evidence(True, loose[0])
    recorded = _ableton_recorded(p)
    if recorded:
        return Evidence(True, recorded)
    return Evidence(False, "no recording yet")


DETECTORS: Dict[str, Callable[[ProjectProbe], Evidence]] = {
    "photo_imported": photo_imported,
    "photo_in_darktable": photo_in_darktable,
    "photo_exported": photo_exported,
    "archived": archived,
    "invoice_filed": invoice_filed,
    "physical_modelled": physical_modelled,
    "physical_outgoing": physical_outgoing,
    "product_photos_picked": product_photos_picked,
    "webshop_published": webshop_published,
    "dj_recording": dj_recording,
    "hyphenv_published": hyphenv_published,
}


# ---------------------------------------------------------------------------
# Predicates: does the step apply to this project at all?
# ---------------------------------------------------------------------------

def physical_product(p: ProjectProbe) -> bool:
    return (p.metadata.get("physical_subtype") == "Product"
            or bool(p.metadata.get("is_product")))


def client_work(p: ProjectProbe) -> bool:
    """Work someone pays for: not personal, and not a webshop product."""
    if p.metadata.get("is_personal") or physical_product(p):
        return False
    return (p.project.get("client_name") or "").strip().lower() != "personal"


def woo_order(p: ProjectProbe) -> bool:
    return bool(p.metadata.get("woo_order_number"))


PREDICATES: Dict[str, Callable[[ProjectProbe], bool]] = {
    "physical_product": physical_product,
    "client_work": client_work,
    "woo_order": woo_order,
}


def _applies(name: Optional[str], probe: ProjectProbe) -> bool:
    if not name:
        return True
    negate = name.startswith("!")
    fn = PREDICATES.get(name.lstrip("!"))
    if fn is None:
        return True  # unknown predicate: show the step rather than hide it
    return fn(probe) != negate


# ---------------------------------------------------------------------------
# Assessment
# ---------------------------------------------------------------------------

def workflow_steps(project_type: str) -> List[Dict]:
    """The workflow defined for a project type's subtype (empty when none)."""
    info = project_type_info(project_type or "")
    category, subtype = info.get("category"), info.get("subtype")
    sub = CATEGORIES.get(category, {}).get("subtypes", {}).get(subtype) or {}
    return list(sub.get("workflow") or [])


def ticked_steps(project: Dict) -> List[str]:
    return list((project.get("metadata") or {}).get(TICKED_KEY) or [])


def assess(project: Dict, folder: Optional[str]) -> Optional[WorkflowState]:
    """Where `project` is in its workflow, read from `folder` (its folder on
    disk). None when its type has no workflow."""
    specs = workflow_steps(project.get("project_type", ""))
    if not specs:
        return None
    probe = ProjectProbe(project, folder)
    ticked = set(ticked_steps(project))

    steps: List[StepState] = []
    for spec in specs:
        if not _applies(spec.get("applies_when"), probe):
            continue
        detector = DETECTORS.get(spec.get("done_when", ""))
        try:
            evidence = detector(probe) if detector else Evidence(False, "")
        except Exception as e:  # a probe must never break the panel
            evidence = Evidence(False, f"couldn't check: {e}")
        is_ticked = not evidence.done and spec["key"] in ticked
        steps.append(StepState(
            key=spec["key"],
            name=spec.get("name", spec["key"]),
            icon=spec.get("icon", ""),
            action=spec.get("action", "open_folder"),
            folder=spec.get("folder", ""),
            state=DONE if (evidence.done or is_ticked) else TODO,
            note="ticked" if is_ticked else evidence.note,
            ticked=is_ticked,
            anytime=bool(spec.get("anytime")),
        ))

    # The frontier: the last step done, not counting anytime steps.
    frontier = -1
    for i, step in enumerate(steps):
        if step.done and not step.anytime:
            frontier = i
    for i, step in enumerate(steps):
        if not step.done and not step.anytime and i < frontier:
            step.state = SKIPPED
            step.note = "skipped"
    upcoming = [s for s in steps if s.state == TODO]
    if upcoming:
        upcoming[0].state = NEXT
    return WorkflowState(steps)


def with_tick(project: Dict, key: str, ticked: bool) -> List[str]:
    """The project's ticked step keys with `key` ticked or unticked (the
    list to save under TICKED_KEY)."""
    keys = [k for k in ticked_steps(project) if k != key]
    if ticked:
        keys.append(key)
    return keys
