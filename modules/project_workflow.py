"""
Project workflow: where a project is in its process, read from its folder.

A subtype in pipeline_categories may carry a ``workflow``: its steps in
display order, with prerequisites declared by key. Each assessment combines
observed evidence with explicit confirmations saved in project metadata.

Step fields:
    key           unique within the workflow; a tick by hand is saved under it
    name          the checklist label, said as the thing to do ("Export")
    icon          emoji on the next-step button
    action        what the next-step button does: the key of one of the
                  category's project scripts ("open_root_darktable"), or a
                  built-in: "archive", "invoice", "open_folder"
    folder        for "open_folder": the subfolder to open, matched loosely
                  (find_folder), else the project folder itself
    done_when     a DETECTORS name, or "manual" for a confirmation
    applies_when  optional PREDICATES name ("!name" negates): the step is left
                  out of this project's list when it is False
    requires      earlier step keys that gate the action
    requires_when predicate for conditional prerequisites
    verify_requires   also require those observations for completion
    optional      omitted from required progress, also set by optional_when
    superseded_by optional step can be skipped if this step has evidence
    allow_tick    accepts a confirmation in metadata under TICKED_KEY
    available_archived   permits a pending action on an archived project
"""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

from pipeline_categories import CATEGORIES, project_type_info
from shared_photo_import import RAW_EXTENSIONS, ROOT_EXTENSIONS
from website_family import is_ongoing

TICKED_KEY = "workflow_done"

BUILTIN_ACTIONS = ("invoice", "open_folder", "confirm")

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
BLOCKED, UNKNOWN = "blocked", "unknown"


@dataclass
class Evidence:
    done: bool
    note: str = ""
    unavailable: bool = False


@dataclass
class StepState:
    key: str
    name: str
    icon: str
    action: str
    folder: str
    state: str
    note: str            # what the folder showed ("86 shots", "_export is empty")
    ticked: bool = False  # done because it was ticked by hand
    optional: bool = False
    allow_tick: bool = False
    reason: str = ""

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
        return sum(s.done for s in self.steps if not s.optional)

    @property
    def required_count(self) -> int:
        return sum(not s.optional for s in self.steps)

    @property
    def complete(self) -> bool:
        return self.done_count == self.required_count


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
        self._unreadable = set()
        self.incomplete_reads = 0
        self._invoices: Optional[List[Dict]] = None

    def invoices(self) -> List[Dict]:
        """The project's invoices in the invoice registry (project_context),
        read once per assessment; none when it can't be read."""
        if self._invoices is None:
            try:
                from project_context import invoices_for
                self._invoices = invoices_for(self.project.get("id"))
            except Exception:
                self._invoices = []
        return self._invoices

    def invoice_draft(self) -> Optional[Dict]:
        try:
            from project_context import load_draft
            return load_draft(self.project.get("id"))
        except Exception:
            return None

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
                self._unreadable.add(key)
        if key in self._unreadable:
            self.incomplete_reads += 1
        return self._listings[key]

    def subdirs(self, path: Optional[Path]) -> List[Path]:
        out = []
        for e in self.entries(path):
            try:
                if e.is_dir():
                    out.append(Path(e.path))
            except OSError:
                self.incomplete_reads += 1
        return out

    def files(self, path: Optional[Path], extensions: Optional[Iterable[str]] = None) -> List[str]:
        exts = set(extensions) if extensions is not None else None
        out = []
        for e in self.entries(path):
            try:
                if e.is_file() and (exts is None or os.path.splitext(e.name)[1].lower() in exts):
                    out.append(e.name)
            except OSError:
                self.incomplete_reads += 1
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
                         extensions: Optional[Iterable[str]] = None,
                         *, exclude_dirs=()) -> Optional[str]:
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
                            self.incomplete_reads += 1
                            return None
                        if e.name.startswith(".") or e.name.lower() in {"desktop.ini", "thumbs.db"}:
                            continue
                        try:
                            if e.is_dir():
                                if e.name.lower() not in exclude_dirs and not e.is_symlink():
                                    pending.append(e.path)
                            elif e.is_file() and (exts is None or Path(e.name).suffix.lower() in exts):
                                return e.name
                        except OSError:
                            self.incomplete_reads += 1
            except OSError:
                self.incomplete_reads += 1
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


def invoice_filed(p: ProjectProbe) -> Evidence:
    """An issued invoice linked to the project in the invoice registry;
    else an invoice (or a shortcut to the filed one in the bookkeeping
    archive) in _LIBRARY - where WooCommerce orders get theirs - in an
    Outgoing folder - where the Invoice Manager's "WooCommerce project"
    invoice puts its shortcut - or in the project folder itself."""
    issued = [i for i in p.invoices() if i.get("status") == "issued"]
    if issued:
        latest = issued[0]
        more = f" (+{len(issued) - 1})" if len(issued) > 1 else ""
        return Evidence(True, f"invoice {latest['number']} \u00b7 {latest.get('invoice_date', '')}{more}")
    folders = [p.child(p.root, LIBRARY_DIRNAME), *p.find_folders("outgoing"), p.root]
    for folder in folders:
        for name in p.files(folder, INVOICE_EXTENSIONS):
            if any(hint in name.lower() for hint in INVOICE_HINTS):
                return Evidence(True, os.path.splitext(name)[0])
    if p.invoice_draft():
        return Evidence(False, "draft saved, not numbered yet")
    return Evidence(False, "none in _LIBRARY")


def physical_modelled(p: ProjectProbe) -> Evidence:
    for folder in p.find_folders("production"):
        if p.first_file_below(folder, exclude_dirs={"documentation"}):
            return Evidence(True, f"work in {folder.name}")
    return Evidence(False, "Production is empty")


def physical_outgoing(p: ProjectProbe) -> Evidence:
    for folder in p.find_folders("outgoing", "export"):
        if p.first_file_below(folder):
            return Evidence(True, f"files in {folder.name}")
    return Evidence(False, "Outgoing is empty")


def product_photos_picked(p: ProjectProbe) -> Evidence:
    publish = p.find_folder("Production/Documentation/Product_Photo/Publish")
    name = p.first_file_below(publish, IMAGE_EXTENSIONS)
    return Evidence(bool(name), name or "Add photos to Product_Photo/Publish")


def _published(channel: str, p: ProjectProbe) -> Evidence:
    """The project's publish folder is linked into the channel's site
    (Business > Channels)."""
    import shared_channels
    spec = shared_channels.CHANNELS[channel]
    root = shared_channels.site_root(spec["site"])
    if root is None:
        return Evidence(False, "Local website unavailable", unavailable=True)
    item = shared_channels.item_for(channel, p.project, folder=p.root, root=root)
    if item.state == shared_channels.LINKED:
        return Evidence(True, "Linked to local site")
    if item.state == shared_channels.BROKEN:
        return Evidence(False, "Local link needs repair")
    return Evidence(False, "Local link missing")


def webshop_published(p: ProjectProbe) -> Evidence:
    return _published("webshop", p)


def hyphenv_published(p: ProjectProbe) -> Evidence:
    return _published("hyphenv", p)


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


def dj_web_audio(p: ProjectProbe) -> Evidence:
    from shared_recordings import WEB_AUDIO
    name = p.first_file_below(p.child(p.root, "_publish"), WEB_AUDIO)
    return Evidence(bool(name), name or "Add web audio to _publish")


def output_files(p: ProjectProbe, spec: Dict) -> Evidence:
    extensions = {"audio": DJ_AUDIO, "html": {".htm", ".html"}}.get(spec["extensions"])
    for folder in spec["folders"]:
        name = p.first_file_below(p.find_folder(folder), extensions)
        if name:
            return Evidence(True, name)
    return Evidence(False, "No output files found")


DETECTORS: Dict[str, Callable[[ProjectProbe], Evidence]] = {
    "photo_imported": photo_imported,
    "photo_in_darktable": photo_in_darktable,
    "photo_exported": photo_exported,
    "invoice_filed": invoice_filed,
    "physical_modelled": physical_modelled,
    "physical_outgoing": physical_outgoing,
    "product_photos_picked": product_photos_picked,
    "webshop_published": webshop_published,
    "dj_recording": dj_recording,
    "dj_web_audio": dj_web_audio,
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


def physical_order(p: ProjectProbe) -> bool:
    return p.metadata.get("physical_subtype") == "Order" or woo_order(p)


PREDICATES: Dict[str, Callable[[ProjectProbe], bool]] = {
    "physical_product": physical_product,
    "client_work": client_work,
    "woo_order": woo_order,
    "physical_order": physical_order,
}


def _applies(name: Optional[str], probe: ProjectProbe) -> bool:
    if not name:
        return True
    negate = name.startswith("!")
    return PREDICATES[name.lstrip("!")](probe) != negate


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


def _read_evidence(probe: ProjectProbe, spec: Dict, folder_available: bool) -> Evidence:
    detector = spec["done_when"]
    if not folder_available:
        return Evidence(False, "Project folder unavailable", unavailable=True)
    if detector == "manual":
        return Evidence(False, "Needs confirmation")
    before = probe.incomplete_reads
    try:
        evidence = output_files(probe, spec) if detector == "output_files" else DETECTORS[detector](probe)
    except OSError:
        return Evidence(False, "Could not check files", unavailable=True)
    if not evidence.done and probe.incomplete_reads != before:
        return Evidence(False, "File check incomplete", unavailable=True)
    return evidence


def assess(project: Dict, folder: Optional[str]) -> Optional[WorkflowState]:
    """Where `project` is in its workflow, read from `folder` (its folder on
    disk). None when its type has no workflow, or when it is a website that is never finished."""
    if is_ongoing(project):
        return None
    specs = workflow_steps(project.get("project_type", ""))
    if not specs:
        return None
    probe = ProjectProbe(project, folder)
    probe.entries(probe.root)
    folder_available = probe.root is not None and not probe.incomplete_reads
    is_archived = project.get("status") == "archived"
    ticked = set(ticked_steps(project))
    applicable = [spec for spec in specs if _applies(spec.get("applies_when"), probe)]
    evidence = {}
    for spec in applicable:
        if spec.get("verify_requires") and any(
            not evidence[key].done for key in spec["requires"]
        ):
            evidence[spec["key"]] = Evidence(False)
        else:
            evidence[spec["key"]] = _read_evidence(probe, spec, folder_available)

    steps: Dict[str, StepState] = {}
    deferred = set()
    for spec in applicable:
        key = spec["key"]
        observed = evidence[key]
        optional = bool(spec.get("optional") or
                        (spec.get("optional_when") and _applies(spec["optional_when"], probe)))
        allow_tick = bool(spec.get("allow_tick"))
        confirmed = allow_tick and key in ticked and not observed.done
        requirements = spec.get("requires", ()) if _applies(spec.get("requires_when"), probe) else ()
        unmet = [steps[required] for required in requirements if not steps[required].done]
        if optional and spec.get("defer_when_optional"):
            deferred.add(key)
        closed = is_archived and not spec.get("available_archived")
        successor = evidence.get(spec.get("superseded_by"))
        note = "ticked" if confirmed else observed.note
        reason = ""
        if (observed.done and not (spec.get("verify_requires") and unmet)) or confirmed:
            state = DONE
        elif not folder_available:
            state = UNKNOWN
            reason = "Project folder unavailable"
        elif optional and (closed or (successor and successor.done)):
            state = SKIPPED
            reason = "Optional step skipped"
        elif closed:
            state = BLOCKED
            reason = "Project archived"
        elif unmet:
            state = BLOCKED
            reason = "Requires " + ", ".join(step.name for step in unmet)
        elif observed.unavailable:
            state = UNKNOWN
            reason = observed.note
        else:
            state = TODO
        steps[key] = StepState(
            key=key,
            name=spec.get("name", key),
            icon=spec.get("icon", ""),
            action=spec.get("action", "open_folder"),
            folder=spec.get("folder", ""),
            state=state,
            note=note,
            ticked=confirmed,
            optional=optional,
            allow_tick=allow_tick,
            reason=reason,
        )

    ready = [step for step in steps.values() if step.state == TODO]
    if ready:
        next_step = min(ready, key=lambda step: step.key in deferred)
        next_step.state = NEXT
    return WorkflowState(list(steps.values()))


def with_tick(project: Dict, key: str, ticked: bool) -> List[str]:
    """The project's ticked step keys with `key` ticked or unticked (the
    list to save under TICKED_KEY)."""
    keys = [k for k in ticked_steps(project) if k != key]
    if ticked:
        keys.append(key)
    return keys
