"""The Data Manager. Its rules are in data_map_commands.py, and when something was last copied in data_dates.py.

Its pages: the first one (DataGlance.qml, all at a glance), Collections (DataPage.qml, what is yours), Software (the same file), Hardware (HardwarePage.qml) and, last of them, Set up: the map with all
places (DataSetup.qml). They share one selection and one panel (DataPanel.qml); forms edit it.
"""
import json
import os
import threading

from PySide6.QtCore import Property, QObject, Signal, Slot

import data_dates as dates
import data_glance
import shared_data_map as dm
import shared_hardware as hw
import shared_nas
import shared_pipeline_files as pf
from data_map_commands import ROLE_COLORS, DataMapCommands
from shared_job import many
from shared_logging import get_logger
from shared_open_path import reveal_path
from ui_pipeline_categories import resolve_tool_ref

from .forms import choices
from .panel import button

logger = get_logger("pipeline")
GLANCE, COLLECTIONS, SOFTWARE, HARDWARE, SETUP = "home", "collections", "software", "hardware", "setup"      # the pages
KINDS = {GLANCE: ("data",), COLLECTIONS: ("data",), SOFTWARE: ("software",), HARDWARE: ("hardware",), SETUP: tuple(dm.GROUP_KINDS)}
TONES = {"ok": "good", "due": "warning", "none": "muted"}        # in Theme.qml


def _tool(ref):
    return json.dumps(list(ref)) if ref else ""


class DataMap(DataMapCommands, QObject):
    changed = Signal()
    selectionChanged = Signal()
    scanned = Signal()              # the folders have been read
    datesChanged = Signal()
    glanceChanged = Signal()

    def __init__(self, loop, forms, status, run_tool, launch_app, app_names, tool_refs, software, app_folders, hardware,
                 map_file=None, scan=True):
        super().__init__()
        self.after = loop.after
        self._forms, self._status, self._run, self._launch_app = forms, status, run_tool, launch_app
        self._app_names, self._tool_refs, self._resolve_tool = app_names, tool_refs, resolve_tool_ref
        self._pipeline_root, self._app_folders, self._hardware_root = software, app_folders, hardware
        self._map_file = map_file
        self.data = dm.load(map_file)
        self.selected = self.data["datasets"][0]["key"] if self.data["datasets"] else None
        self._built, self._refreshing, self._pipeline_busy = True, False, False
        self._pipeline_state = self._hardware_state = "idle"
        self._pipeline, self._hardware, self._folders = {}, {}, {}
        # The editors DataMapCommands opens are forms here.
        self.PlaceDialog = lambda *a, **k: self._Form(self._place_form, *a, **k)
        self.DatasetDialog = lambda *a, **k: self._Form(self._dataset_form, *a, **k)
        self.ListManagerDialog = lambda *a, **k: self._Form(self._list_form, *a, **k)
        self._scanned, self._live = not scan, scan
        self.changed.connect(self.datesChanged)
        self.datesChanged.connect(self.glanceChanged)
        self.page = GLANCE
        self._around, self._looking = {}, False         # what data_glance.around() saw
        self._facts, self._shown, self._reading, self._again = {}, None, False, False      # what data_dates.gather() saw
        self.settings, self.projects, self.show_project = None, lambda: [], lambda _pid: None                # the hub sets these, and the next
        self.start_job, self.open_page, self.ask, self.flush_notes = None, None, None, lambda: None
        self.nas_address, self.nas_settings = lambda: ("", ""), lambda: None        # the hub sets them

    class _Form:
        def __init__(self, build, *args, **kwargs):
            self._build, self._args, self._kwargs, self._index = build, args, kwargs, 0

        def _select(self, index):
            self._index = index

        def show(self):
            return self._build(*self._args[1:], start=self._index, **self._kwargs)

    def shown(self):
        """The page opened: read the folders once, then only on F5."""
        if not self._scanned:
            self._scanned = True
            self.rescan_pipeline()
        if self._live:
            self.read_dates()
            self.look_around()

    # ----- the first page

    def look_around(self):
        """Apart from the dates: a NAS that is off takes some seconds to be sure of."""
        if self._looking:
            return
        self._looking = True
        settings, nas = self.settings, self.nas_address()[0]

        def work():
            try:
                return data_glance.around(settings, nas)
            except Exception as why:
                logger.warning(f"Data Manager: can't see what is around: {why}")
                return self._around

        def then(seen):
            self._looking = False
            if seen != self._around:
                self._around = seen
                self.glanceChanged.emit()
        self._in_background(work, then)

    @Property("QVariantMap", notify=glanceChanged)
    def glance(self):
        late = [self._row(d) for d in self._on_page(GLANCE)]
        says, tone, about = "Looking\u2026", "muted", ""
        if late:
            says, tone = f"{many(len(late), 'thing')} need{'s' if len(late) == 1 else ''} a look", "warning"
        elif self._facts:
            says, tone, about = "Nothing is late", "good", "As far as FastRack can see"
        rows = {page: [(d, self.state(d)) for d in self._on_page(page)] for page in (COLLECTIONS, SOFTWARE)}

        def card(page, name, icon, what):
            overdue = sum(s["tone"] == "due" for _d, s in rows[page])
            return {"key": page, "name": name, "icon": icon, "count": many(len(rows[page]), what), "says": f"{overdue} need{'s' if overdue == 1 else ''} a look" if overdue else "Nothing late" if self._facts else "",
                    "tone": "warning" if overdue else "good"}
        new = len(self._new_folders())
        cards = [card(COLLECTIONS, "Collections", "\U0001f4da", "item"), card(SOFTWARE, "Software", "\u2699\ufe0f", "program"),
                 {"key": HARDWARE, "name": "Hardware", "icon": "\U0001f50c", "count": many(len(self._devices()), "device"), "says": f"{many(new, 'new folder')} to add" if new else "", "tone": "muted"}]
        names = {tool: name for d in self.data["datasets"] for tool, name in self._copiers(d).items()}
        around = []
        if self._around.get("nas"):
            on = self._around["nas"] == "on"
            around.append({"text": "NAS", "says": "On" if on else "Doesn't answer", "tone": "good" if on else "muted"})
        if "syncthing" in self._facts:
            said = dates.state({"places": []}, "data", self._facts, (), {}, True)
            around.append({"text": "Syncthing", "says": said["text"].removeprefix("Syncthing is ").capitalize(), "tone": TONES[said["tone"]]})
        return {"says": says, "tone": tone, "about": about, "late": late, "pages": cards, "recent": data_glance.recent(self._facts, names), "around": around,
                "drives": self._around.get("drives", [])}

    # ----- when it was last copied

    def read_dates(self):
        """Look on a thread, and once more when it is asked meanwhile."""
        if self._reading:
            self._again = True
            return
        self._reading = True
        refs = {tuple(t[:3]) for d in self.data["datasets"] for t in self._tools(d)}
        projects, settings = [dict(p) for p in self.projects()], self.settings
        syncthing = any(self._by_syncthing(d) for d in self.data["datasets"])

        def then(facts):
            self._reading = False
            self._facts = facts
            rows = self._data_rows(), self._software_rows()
            if rows != self._shown:         # made again, a list forgets how far it was scrolled
                self._shown = rows
                self.datesChanged.emit()
                self.selectionChanged.emit()
                if self.page == GLANCE and not self.selected:
                    self.select(self._first() or "")
            if self._again:
                self._again = False
                self.read_dates()
        self._in_background(lambda: dates.gather(settings, projects, syncthing, any(r[1] == dates.SOFTWARE for r in refs)), then)

    def job_ended(self, job):
        """A tool may have copied something."""
        if self._live and job.key.split("/")[-1] in (*dates.BACKUPS, *dates.EXPORTS, dates.SOFTWARE, "devbackup_wordpress", "publish_static"):
            self.read_dates()

    def _by_syncthing(self, ds):
        moved = {p["transport"] for p in ds["places"]}
        return any(t["key"] in moved and "syncthing" in (t["key"] + t["name"]).lower() for t in self.data["transports"])

    def _copiers(self, ds):
        """{key: name} of the tools that copy this dataset, on this computer."""
        return {tool[1]: tool[3]["name"] for tool in self._tools(ds) if tool[1] in (*dates.BACKUPS, *dates.EXPORTS)}

    def state(self, ds):
        return dates.state(ds, dm.group_kind(self.data, ds), self._facts, self._copiers(ds), {l["key"]: l["name"] for l in self.data["locations"]}, self._by_syncthing(ds))

    def _late(self):
        """The late ones that one click can back up: [(dataset, what does it)]."""
        out = [(d, self.state(d)) for d in self.data["datasets"]]
        return [(d, s["does"]) for d, s in out if s["tone"] == "due" and s["does"]]

    def _ready_for_resolume(self):
        """On a thread: (what it does, why not now)."""
        import PipelineScript_RealTime_ResolumeSync as resolume
        import shared_mirror
        config = resolume.ResolumeSyncConfig()
        here, there = config.get("local_path"), config.get("nas_path")
        if resolume.ResolumeSyncEngine.running_resolume_processes():
            return "", "Resolume is open. Close it first"
        if not os.path.isdir(here):
            return "", f"there is no folder {here}"
        if not os.path.isdir(there):
            return "", f"{there} isn't there. Is the NAS on?"
        plan = shared_mirror.compare(here, there, resolume.EXCLUDE_DIRS, resolume.EXCLUDE_FILES)
        if len(plan.gone) > 25 and len(plan.gone) > plan.same:
            return "", f"it would delete {len(plan.gone)} files on the NAS. Look at its page first"
        return f"{many(len(plan.copies), 'file')} to the NAS" + (f", {len(plan.gone)} deleted there" if plan.gone else ""), ""

    @Slot()
    def backUpDue(self):
        """Says what it will do, and starts it after your click."""
        late = self._late()
        if not late or self._pipeline_busy:
            return
        self._pipeline_busy = True
        self._status("Looking what there is to back up\u2026")

        def work():
            try:
                return self._ready_for_resolume() if any(does == dates.RESOLUME for _d, does in late) else ("", "")
            except OSError as why:
                return "", f"its folders can't be compared: {why}"

        def then(resolume):
            self._pipeline_busy = False
            go, not_now, start, copies = [], [], [], []
            for ds, does in late:
                if does == dates.RESOLUME and not resolume[0]:
                    not_now.append(f"{ds['name']}: {resolume[1]}")
                    continue
                if does == dates.SOFTWARE:
                    mine = [c for c in dates.program_of(ds, self._facts)[1]["copies"] if c not in copies]
                    copies += mine
                    go.append(f"{ds['name']}: its settings to the NAS")
                else:
                    go.append(f"{ds['name']}: " + {dates.CLOUD: "what is new, to the cloud", dates.RESOLUME: resolume[0], "profile": "to its backup folder"}[does])
                    start.append(does)
            message = "\n".join(go) + ("\n\nNot now:\n" + "\n".join(not_now) if not_now else "")
            if not go:
                self._status("Nothing is backed up. " + "; ".join(not_now), "warning")
                return
            if self.ask("message", f"Back up {len(go)} {'thing' if len(go) == 1 else 'things'}?", message, buttons=("Back up", "Cancel"), level="question") != 0:
                return
            if copies:
                self.start_job(["DATA", None, dates.SOFTWARE], {"side": "out", "copies": copies})
            for does in dict.fromkeys(start):
                if does == "profile":
                    self.back_up_profile()
                else:
                    ref = {dates.CLOUD: ["DATA", None, dates.CLOUD], dates.RESOLUME: ["REALTIME", None, dates.RESOLUME]}[does]
                    self.start_job(ref, {"side": "push"} if does == dates.RESOLUME else {})
        self._in_background(work, then)

    def back_up_profile(self):
        import profile_backup
        settings = self.settings
        root, why = profile_backup.resolve_root(settings.get_profile_backup_folder(), settings.get_active_base())
        if root is None:
            self._status(why, "warning")
            return
        keep = settings.get_profile_backup_keep()
        self._status("Backing up FastRack's own data\u2026")

        def work():
            try:
                return f"FastRack itself: backed up to {profile_backup.back_up(root, keep).path}", "success"
            except (OSError, profile_backup.BackupError) as why:
                return f"FastRack itself could not be backed up: {why}", "error"

        def then(said):
            self._status(*said)
            self.read_dates()
        self._in_background(work, then)

    # ----- what DataMapCommands calls back

    def refresh(self):
        if dm.find(self.data["datasets"], self.selected or "") is None:
            self.selected = self._first()
        self.changed.emit()
        self.selectionChanged.emit()

    def _first(self):
        """The first dataset of the page that shows."""
        return next((d["key"] for d in self._on_page()), None)

    def _on_page(self, page=""):
        page = page or self.page
        if page == GLANCE:            # only what is late
            return [d for d in self.data["datasets"] if self.state(d)["tone"] == "due"]
        kinds = KINDS[page]
        return [d for d in self.data["datasets"] if dm.group_kind(self.data, d) in kinds]

    def _refresh_row_links(self):
        self.changed.emit()

    def _apply_scan(self, *args):
        super()._apply_scan(*args)
        self.scanned.emit()

    def _reset_detail_pages(self):
        pass

    def _build_detail(self):
        self.selectionChanged.emit()

    def _in_background(self, work, then):
        def go():
            try:
                result = work()
            except Exception:
                logger.exception("Data map: background work failed")
                return
            self.after(0, lambda: then(result))
        threading.Thread(target=go, daemon=True).start()

    # ----- forms

    def _place_form(self, dataset_name, location_name, place, transports, start=0):
        action, v = self._forms.ask({
            "title": f"{dataset_name} on {location_name}", "sub": "What this copy is, and how it gets there.",
            "delete": "Not here" if place else "",
            "fields": [
                {"name": "role", "label": "Role", "kind": "pick",
                 "choices": choices((k, f"{glyph}  {label}: {hint}") for k, (glyph, label, hint) in dm.ROLES.items())},
                {"name": "transport", "label": "Moved by", "kind": "pick", "choices": choices(
                    [("", "None / not needed")] + [(t["key"], f"{t['icon']}  {t['name']}".strip()) for t in transports])},
                {"name": "path", "label": "Path / address", "kind": "folder"},
                {"name": "notes", "label": "Notes", "kind": "long"}],
            "values": {"role": "live", "transport": "", "path": "", "notes": "", **{
                k: v for k, v in (place or {}).items() if k in ("role", "transport", "path", "notes")}}})
        if action == "delete":
            return "remove"
        return {k: v[k].strip() for k in ("role", "transport", "path", "notes")} if action == "save" else None

    def _dataset_form(self, dataset, taken, app_names, tool_refs, groups=(), group="", pipeline_folders=None,
                      pipeline_root="", hardware_folders=None, hardware_root="", group_kinds=None, start=0):
        ds = dict(dataset or {"key": "", "places": [], "tools": [], "group": group or (groups[0][0] if groups else "")})
        device = ("program_dir", "settings_dir", "configure", "utility")
        text = ("name", "icon", "app", "description", "folder", "notes", "due", *device)
        fields = [{"name": "name", "label": "Name", "kind": "text"}, {"name": "icon", "label": "Icon", "kind": "short"}]
        if groups:
            fields.append({"name": "group", "label": "Group", "kind": "pick", "choices": choices(groups)})
        fields += [{"name": "app", "label": "App", "kind": "suggest", "choices": choices((n, n) for n in app_names)},
                   {"name": "description", "label": "Description", "kind": "text"},
                   {"name": "due", "label": "Late after", "kind": "pick", "only": ["data", "software"], "choices": choices(dates.LIMITS)}]
        for kinds, label, folders, root in ((("data", "software"), "Pipeline folder", pipeline_folders, pipeline_root),
                                            (("hardware",), "Device folder", hardware_folders, hardware_root)):
            if folders is not None:
                fields.append({"name": "folder", "label": label, "kind": "suggest", "only": list(kinds),
                               "hint": f"in {root}" if root else "", "choices": choices((n, n) for n in folders)})
        for name, label, kind in zip(device, ("Driver folder", "Preferences", "Configure app", "Utility"),
                                     ("folder", "folder", "file", "file")):
            fields.append({"name": name, "label": label, "kind": kind, "only": ["hardware"]})
        fields += [{"name": "notes", "label": "Notes", "kind": "long"},
                   {"name": "tools", "label": "Tools", "kind": "tools", "choices": choices((_tool(r), l) for r, l in tool_refs)}]
        action, v = self._forms.ask({
            "title": f"Edit {ds['name']}" if dataset else "New dataset", "delete": "Delete" if dataset else "",
            "sub": "A piece of data an app owns: a library, vault, database or config folder.", "need": "name",
            "kindField": "group", "kinds": dict(group_kinds or {}), "fields": fields,
            "values": {**{f: ds.get(f, "") for f in text}, "group": ds.get("group", ""),
                       "tools": [_tool(r) for r in ds.get("tools", [])]}})
        if action == "delete":
            return "delete"
        if action != "save" or not v["name"].strip():
            return None
        ds.update({k: v[k].strip() for k in ("name", "icon", "app", "description", "notes", "due")},
                  tools=[json.loads(t) for t in v["tools"]])
        if groups:
            ds["group"] = v["group"]
        kind = (group_kinds or {}).get(ds.get("group", ""), "data")
        if (hardware_folders if kind == "hardware" else pipeline_folders) is not None:
            ds["folder"] = v["folder"].strip().strip("\\/")
        if kind == "hardware":
            ds.update({f: v[f].strip() for f in device})
        ds["key"] = ds.get("key") or dm.slugify(ds["name"], set(taken))
        return ds

    def _list_form(self, title, heading, sub, items, fields, new_label, new_defaults=None, start=0):
        out = []
        for name, label, kind, extra in fields:
            field = {"name": name, "label": label, "kind": {"entry": "text", "text": "long", "dropdown": "pick"}.get(kind, kind)}
            if kind == "dropdown":
                pairs = [(_tool(v) if isinstance(v, (list, tuple)) else v, l) for v, l in extra[0]]
                field["choices"] = choices(pairs if name == "kind" else [("", "None")] + pairs)
            out.append(field)
        shown = [{**i, "tool": _tool(i["tool"])} if "tool" in i else dict(i) for i in items]
        action, result = self._forms.ask({"title": title, "sub": f"{heading}. {sub}", "fields": out, "items": shown,
                                          "start": start, "newLabel": new_label, "newValues": new_defaults or {}})
        if action != "save":
            return None
        taken = {i["key"] for i in result if i.get("key")}
        for item in result:
            item["name"] = (item.get("name") or "").strip() or "Unnamed"
            if not item.get("key"):
                item["key"] = dm.slugify(item["name"], taken)
                taken.add(item["key"])
            if "tool" in item:
                item["tool"] = json.loads(item["tool"]) if item["tool"] else None
        return result

    # ----- from QML

    def _dataset(self, key):
        return dm.find(self.data["datasets"], key)

    @Slot(str)
    def select(self, key):
        self.selected = key
        self.selectionChanged.emit()

    @Slot(int)
    def step(self, delta):
        """To the next row of the page."""
        keys = [d["key"] for d in self._on_page()]
        if keys:
            at = keys.index(self.selected) if self.selected in keys else 0
            self.select(keys[max(0, min(len(keys) - 1, at + delta))])

    @Slot(str, str)
    def editPlace(self, key, location):
        self._edit_place(self._dataset(key), dm.find(self.data["locations"], location))

    @Slot(str)
    def editDataset(self, key):
        self.flush_notes()
        self._edit_dataset(self._dataset(key))

    @Slot(str)
    def newDataset(self, group):
        if not group and dm.group_kind(self.data, self._dataset(self.selected or "")) not in KINDS[self.page]:
            group = next((g["key"] for g in self.data["groups"] if g["kind"] in KINDS[self.page]), "")
        self._new_dataset(group or None)

    @Slot(str, str)
    def editList(self, which, key):
        {"groups": self._edit_groups, "locations": self._edit_locations,
         "transports": self._edit_transports}[which](key or None)

    @Slot(str)
    def open(self, path):
        self._open(path)

    @Slot(str)
    def show(self, path):
        """In its folder: an installer isn't started from here."""
        if not reveal_path(hw.expand(path)):
            self._status(f"{path} isn't reachable from this machine", "warning")

    # ----- the NAS

    def nas_rows(self):
        """Its two buttons, for the list beside the strip: (what, name, icon, hint)."""
        address, web = self.nas_address()
        first = "Fill in the address of your NAS first: Settings > Paths"
        return [("folder", "Open folder", "\U0001f4c2", f"All shared folders of {address}" if address else first),
                ("web", "Open web interface", "\U0001f310", f"Its sign-in page, in the browser: {web or address}" if web or address else first)]

    @Slot(str)
    def openNas(self, what):
        """"folder", "web" or "settings"."""
        address, web = self.nas_address()
        if what == "settings" or not (address or what == "web" and web):
            if what != "settings":
                self._status("Fill in the address of the NAS first", "warning")
            self.nas_settings()
            return
        find, go = ((lambda: shared_nas.find_folder(address), shared_nas.open_folder) if what == "folder" else
                    (lambda: shared_nas.find_web(address, web), shared_nas.open_web))

        def found(target):
            if target is None:
                self._status(f"{'The NAS' if what == 'folder' else 'The web interface of the NAS'} ({address}) doesn't answer. Is it on, and are you on "
                             "the same network? Its address is in Settings > Paths", "warning")
                return
            try:
                go(target)
                self._status(f"Opened {target}", "success")
            except OSError as exc:
                self._status(f"Couldn't open {target}: {exc}", "error")
        self._status(f"Looking for {address or web}\u2026")
        self._in_background(find, found)

    # ----- the Hardware page

    def _group(self):
        """The group for new devices, made when the map has none."""
        group = next((g["key"] for g in self.data["groups"] if g["kind"] == "hardware"), "")
        if not group:
            group = dm.slugify("hardware", {g["key"] for g in self.data["groups"]})
            self.data["groups"].append({"key": group, "name": "Hardware", "icon": hw.DEVICE_ICON, "kind": "hardware",
                                        "description": "Devices: drivers, preferences, licences and manuals", "notes": ""})
        return group

    def _new_folders(self):
        """The device folders that are in no dataset yet."""
        used = {hw.folder_key(d.get("folder", "")) for d in self._devices()}
        return [f for key, f in sorted(self._hardware.items()) if key not in used]

    def _device_files(self, folder):
        """The buttons for what is in a device's folder: one file opens, several show their folder."""
        out = []
        for kind, files in hw.files_by_kind(folder.entries).items():
            one, several, icon = hw.KINDS[kind]
            paths = [os.path.join(folder.path, e.name) for e in files]
            many = len(files) > 1
            out.append({"kind": kind, "icon": icon, "text": f"{several} \u00b7 {len(files)}" if many else one,
                        "path": folder.path if many else paths[0], "show": kind == "driver" and not many,
                        "hint": ", ".join(e.name for e in files[:4]) + (" \u2026" if len(files) > 4 else "")
                        + (": shows it in its folder" if kind == "driver" and not many else "")})
        return out

    def devices(self):
        """The devices in the map, then the folders that aren't in it yet."""
        out = []
        for ds in self._devices():
            folder = self._hardware.get(hw.folder_key(ds.get("folder", "")))
            warnings = self._warnings(ds)
            if ds.get("folder") and folder is None and self._hardware_state == "ok":
                warnings = [f"Its folder {ds['folder']} isn't there (renamed or moved?)", *warnings]
            links = [{"kind": "", "icon": "", "text": t, "path": p, "hint": h, "show": False} for t, p, h in self._row_link_targets(ds)]
            files = self._device_files(folder) if folder else []
            with_ = f"Works with {ds['app']}" if ds.get("app") else ""
            out.append({"key": ds["key"], "folder": ds.get("folder", ""), "icon": ds["icon"] or hw.device_icon(ds["name"]), "name": ds["name"],
                        "sub": ds.get("description") or with_, "links": links[:1] + files + links[1:], "gapText": " \u00b7 ".join(warnings),
                        "path": self._folder_path(ds), "new": False})
        for folder in self._new_folders():
            name = hw.device_name(folder.name)
            links = [{"kind": "", "icon": "", "text": "Folder", "path": folder.path, "hint": f"The files of {name}: {folder.path}", "show": False}]
            out.append({"key": "", "folder": folder.name, "icon": hw.device_icon(name), "name": name, "sub": "New in the folder",
                        "links": links + self._device_files(folder), "gapText": "", "path": folder.path, "new": True})
        return out

    def _add(self, folder):
        name = hw.device_name(folder.name)
        ds = {"key": dm.slugify(name, {d["key"] for d in self.data["datasets"]}), "name": name, "icon": hw.device_icon(name),
              "app": hw.works_with(folder.entries, self._app_names()), "description": "", "group": self._group(), "notes": "",
              "folder": folder.name, "tools": [], "places": []}
        hw.apply_preset(ds)
        self.data["datasets"].append(ds)
        return ds

    @Slot(str)
    def addDevice(self, folder):
        """That folder, or every new one ("")."""
        new = [f for f in self._new_folders() if not folder or f.name == folder]
        if not new:
            return
        added = [self._add(f) for f in new]
        self.selected = added[0]["key"]
        self._save(f"{added[0]['name']} added" if len(added) == 1 else f"{len(added)} devices added")

    @Slot()
    def newDevice(self):
        self._new_dataset(self._group())

    def turn_to(self, page):
        """This page shows: its panel is about something on it."""
        if page != self.page:
            self.flush_notes()
        self.page = page
        keys = [d["key"] for d in self._on_page()]
        if self.selected not in keys:
            self.select(keys[0] if keys else "")

    # ----- notes

    @Slot(str, str, str, result=bool)
    def saveNote(self, key, text, _base):
        """Typed in the panel. False: it is not saved, and stays in the box."""
        ds = self._dataset(key)
        if ds is None or self.data.get("_load_error"):
            self._status(f"Could not save the note: {self.data.get('_load_error') or 'its dataset is gone'}", "error")
            return False
        was, ds["notes"] = ds.get("notes", ""), text.rstrip()
        try:
            dm.save(self.data, self._map_file)
        except OSError as why:
            ds["notes"] = was
            self._status(f"Could not save the note of {ds['name']}: {why}", "error")
            return False
        self.selectionChanged.emit()
        return True

    def _for_app(self, ds):
        """The devices that work with this software: the Denon, for Traktor."""
        app = ds.get("app")
        if not app or self._is_hardware(ds):
            return []
        return [d for d in self._devices() if d.get("app") == app]

    @Property(bool, notify=selectionChanged)
    def onDevice(self):
        return self._is_hardware(self._dataset(self.selected or ""))

    @Property(str, notify=changed)
    def hardwareNote(self):
        root = self._hardware_path()
        if not root:
            return "No hardware folder is set: Settings > Paths."
        if self._hardware_state == "offline":
            return f"{root} isn't reachable from this machine."
        if self._hardware_state in ("idle", "scanning"):
            return "Reading the folder\u2026"
        return "" if self._hardware or self._devices() else f"{root} is empty: make a folder there for each device."

    @Slot()
    def rescan(self):
        self.flush_notes()
        self.reload()
        self.read_dates()
        self.rescan_pipeline(announce=True)

    @Slot()
    def launch(self):
        self._launch_app(self._dataset(self.selected)["app"])

    def _run_tool(self, tool, window):
        category, key, sub, script = tool
        self._run(category, key, sub, script.get("direct_run", False) and not window)

    @Slot(str)
    @Slot(str, bool)
    def do(self, command, other=False):
        """A button of the panel, by name (see panel.py)."""
        ds = self._dataset(self.selected or "")
        if ds is None:
            return
        if command == "green":
            command = self._buttons(ds)["green"]["command"]
        kind, _, what = command.partition(":")
        if kind == "tool":
            self._run_tool(self._tools(ds)[int(what)], other)
        elif kind == "path":
            self._open(what)
        elif kind == "site":
            self.show_project(what)
        else:
            {"edit": lambda: self.editDataset(ds["key"]), "launch": self.launch, "profile": self.back_up_profile}[kind]()

    @Slot()
    def createFolder(self):
        self._create_pipeline_folder(self._dataset(self.selected))

    @Slot(bool)
    def addFiles(self, folder):
        ds = self._dataset(self.selected)
        self._add_pipeline_files(ds, self._folder_path(ds), folder)

    # ----- what the page shows

    def _warnings(self, ds):
        return dm.warnings_for(ds, {l["key"]: l["name"] for l in self.data["locations"]}, dm.group_kind(self.data, ds))

    def _cell(self, ds, location):
        place = dm.place_at(ds, location["key"])
        if not place:
            return {"location": location["key"], "glyph": "", "color": "#30363d", "text": "",
                    "hint": f"Click to say what {ds['name']} has on {location['name']}"}
        glyph, role, _ = dm.ROLES[place["role"]]
        transport = dm.find(self.data["transports"], place["transport"])
        hint = f"{ds['name']} on {location['name']}: {role}" + (f" via {transport['name']}" if transport else "")
        hint += "".join(f"  \u00b7  {place[k]}" for k in ("path", "notes") if place[k])
        return {"location": location["key"], "glyph": glyph, "color": ROLE_COLORS.get(place["role"], "#a5b1c2"),
                "text": transport["name"] if transport else role, "hint": hint.replace("\n", " ")}

    def _row(self, ds):
        state = self.state(ds)
        return {"key": ds["key"], "icon": ds["icon"], "name": ds["name"], "state": state["text"], "tone": TONES[state["tone"]], "hint": state["hint"]}

    def _where(self, ds):
        """Where it is, in a few words."""
        if ds.get("watch"):
            sites = self._facts.get("websites") or []
            return "This computer and its backup folder" if ds["watch"] == "profile" else ", ".join(s["name"] for s in sites) or "Your own websites"
        names = {l["key"]: l["name"] for l in self.data["locations"]}
        return ", ".join(names[l["key"]] for l in self.data["locations"] if dm.place_at(ds, l["key"]))

    def _data_rows(self):
        """The Data page: what is yours. With several such groups each has its name above it."""
        groups = [(g, sets) for g, sets in dm.grouped_datasets(self.data) if g is None or g["kind"] == "data"]
        out = []
        for group, sets in groups:
            if len(groups) > 1:
                out.append({"group": group["key"], "name": group["name"].upper()})
            out += [{**self._row(ds), "where": self._where(ds)} for ds in sets]
        return out

    def _software_rows(self):
        out = []
        for ds in self._on_page(SOFTWARE):
            folder, what = self._pipeline.get(ds.get("folder", "").lower()), "No folder yet"
            if folder is not None:
                names = [e.name for e in folder.entries]
                what = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "") or "Empty"
            elif ds.get("folder"):
                what = {"ok": "Its folder isn't there (renamed or moved?)", "offline": "Its folder can't be reached"}.get(self._pipeline_state, "")
            out.append({**self._row(ds), "where": what, "links": [{"text": t, "path": p, "hint": h} for t, p, h in self._row_link_targets(ds)]})
        return out

    @Property("QVariantList", constant=True)
    def softwareTools(self):
        """The buttons above the Software page, for what there is on this computer."""
        found = [(key, resolve_tool_ref(["DATA", None, key])) for key in (dates.SOFTWARE, "software_launcher")]
        return [{"key": key, "text": tool[3]["name"], "icon": tool[3]["icon"], "hint": tool[3]["description"]} for key, tool in found if tool]

    @Slot(str)
    def useTool(self, key):
        self._run_tool(resolve_tool_ref(["DATA", None, key]), False)

    @Property("QVariantList", notify=changed)
    def rows(self):
        out = []
        for group, datasets in dm.grouped_datasets(self.data):
            if group is not None:
                out.append({"group": group["key"], "groupIcon": group["icon"], "name": group["name"].upper(),
                            "sub": group.get("description", ""), "empty": not datasets})
            for ds in datasets:
                warnings = self._warnings(ds)
                out.append({"key": ds["key"], "icon": ds["icon"], "name": ds["name"],
                            "cells": [self._cell(ds, l) for l in self.data["locations"]],
                            "links": [{"text": t, "path": p, "hint": h} for t, p, h in self._row_link_targets(ds)],
                            "gaps": len(warnings), "gapText": " \u00b7 ".join(warnings)})
        return out

    @Property("QVariantList", notify=changed)
    def locations(self):
        return [{"key": l["key"], "icon": l["icon"], "name": l["name"],
                 "hint": l["name"] + (f" ({l['address']})" if l.get("address") else "")
                 + (f": {l['notes']}" if l.get("notes") else "")} for l in self.data["locations"]]

    @Property("QVariantList", notify=changed)
    def transports(self):
        used = [p["transport"] for d in self.data["datasets"] for p in d["places"]]
        return [{"key": t["key"], "icon": t["icon"], "text": t["name"]
                 + (f"  \u00b7 {used.count(t['key'])}" if t["key"] in used else ""), "hint": t.get("notes", "")}
                for t in self.data["transports"]]

    @Property("QVariantList", constant=True)
    def legend(self):
        return [{"glyph": g, "label": l, "hint": h, "color": ROLE_COLORS.get(k, "#a5b1c2")}
                for k, (g, l, h) in dm.ROLES.items()]

    def _files(self, ds):
        """The PIPELINE FILES section: {} when the dataset has none."""
        kind = dm.group_kind(self.data, ds)
        hardware, folder, root = kind == "hardware", ds.get("folder", ""), self._folder_root(ds)
        if not folder and kind not in ("software", "hardware"):
            return {}
        if not folder:
            return {"text": f"No folder for {ds['name']} in {root or 'the configured path'} yet.", "create": True}
        path = self._folder_path(ds)
        state = self._hardware_state if hardware else self._pipeline_state
        if state in ("idle", "scanning"):
            return {"path": path, "text": "Reading the folder\u2026"}
        if state == "offline":
            return {"path": path, "text": f"\u26a0  {root} isn't reachable from this machine"}
        found = (self._hardware if hardware else self._pipeline).get(hw.folder_key(folder) if hardware else folder.lower())
        if found is None:
            return {"path": path, "text": "\u26a0  The folder isn't there (renamed or moved?)", "create": True}
        more = len(found.entries) - 14
        return {"path": path, "add": True, "text": "Empty: add files below" if not found.entries else
                f"+ {more} more in the folder" if more > 0 else "",
                "entries": [{"text": ("\U0001F4C1" if e.is_dir else "\U0001F4C4") + f"  {e.name}",
                             "show": hardware and not e.is_dir and hw.kind_of(e.name) == "driver",
                             "path": f"{path}\\{e.name}" if "\\" in path else f"{path}/{e.name}",
                             "size": "" if e.is_dir else pf.human_size(e.size)} for e in found.entries[:14]]}

    def _tools(self, ds):
        """The tools linked to the dataset, then those of what moves it."""
        refs = list(ds["tools"])
        used = {p["transport"] for p in ds["places"] if p["transport"]}
        refs += [t["tool"] for t in self.data["transports"] if t["key"] in used and t.get("tool") and t["tool"] not in refs]
        return [tool for tool in map(self._resolve_tool, refs) if tool]

    def _buttons(self, ds):
        """green, usual and more: see panel.py."""
        tools = [button(f"tool:{i}", script["name"], script.get("icon", ""), script.get("description", ""),
                        other="its window" if script.get("direct_run") else "") for i, (*_ref, script) in enumerate(self._tools(ds))]
        app = [button("launch", f"Open {ds['app']}", "\u25b6", "The app this data belongs to")] if ds.get("app") else []
        edit = button("edit", "Edit\u2026", "\u270f", "What it is, where it lives and which tools go with it (Enter)")
        dirs, device = self._app_dirs(ds), self._is_hardware(ds)
        paths = [(hw.app_label(ds, f), ds[f]) for f in ("configure", "utility") if ds.get(f)] + [
            (label, dirs[k]) for k, label in (("program", "Driver folder" if device else "Program folder"),
                                              ("appdata", "Preferences folder" if device else "AppData folder")) if dirs.get(k)]
        for other in self._for_app(ds):
            paths.append((other["name"], self._folder_path(other)))
        links = [button(f"path:{path}", text, "\U0001f4c2", path) for text, path in paths if path]
        if device and self._folder_path(ds):
            links.insert(0, button(f"path:{self._folder_path(ds)}", "Open folder", "\U0001f4c2", self._folder_path(ds)))
        for group in (tools, links):
            if group:
                group[0] = {**group[0], "apart": True}
        if ds.get("watch") == "profile":
            tools = [button("profile", "Back up now", "\U0001f4be", "Settings, projects and invoices, to the backup folder")]
        elif ds.get("watch") == "websites":
            tools = [button(f"site:{s['pid']}", f"Show {s['name']}", "\U0001f310", "Its page, to back it up or publish it") for s in self._facts.get("websites") or []][:3]
        green = (tools + (links[:1] if device else []) + app + [edit])[0]
        return {"green": green, "usual": [{**edit, "icon": ""}] + tools[1:3], "more": [edit, *app, *tools, *links]}

    @Property("QVariantMap", notify=selectionChanged)
    def details(self):
        ds = self._dataset(self.selected or "")
        if ds is None:
            return {}
        places = []
        for location in self.data["locations"]:
            place = dm.place_at(ds, location["key"])
            if place:
                transport = dm.find(self.data["transports"], place["transport"])
                role = dm.ROLES[place["role"]][1]
                places.append({"key": location["key"], "icon": location["icon"], "name": location["name"], "color": ROLE_COLORS.get(place["role"], "#a5b1c2"), "path": place["path"],
                               "role": role + (f" via {transport['name']}" if transport else ""), "notes": place["notes"]})
        state, names = self.state(ds), self._copiers(ds)
        copied = [{"text": s["name"], "when": dates.said(s["when"]) or "Never", "site": s["pid"]} for s in self._facts.get("websites") or []] if ds.get("watch") == "websites" else [
            {**c, "site": ""} for c in dates.copies(ds, self._facts, names, names)] or ([{"text": "", "when": state["text"], "site": ""}] if state["text"] else [])
        return {"state": {"text": state["text"], "hint": state["hint"], "tone": TONES[state["tone"]]}, "copied": copied, "watched": bool(ds.get("watch")),
                "key": ds["key"], "icon": ds["icon"], "name": ds["name"], "sub": ds.get("description", ""),
                "notes": ds.get("notes", ""), "gaps": self._warnings(ds), "places": places,
                "files": self._files(ds), "device": self._is_hardware(ds),
                "devices": [{"text": d["name"], "icon": d["icon"] or hw.device_icon(d["name"]), "path": self._folder_path(d)} for d in self._for_app(ds)],
                **self._buttons(ds)}

    selectedKey = Property(str, lambda s: s.selected or "", notify=selectionChanged)
    dataRows = Property("QVariantList", _data_rows, notify=datesChanged)
    softwareRows = Property("QVariantList", _software_rows, notify=datesChanged)
    due = Property(int, lambda s: len(s._late()), notify=datesChanged)
    scanHint = Property(str, lambda s: s._pipeline_hint(), notify=changed)
    deviceRows = Property("QVariantList", devices, notify=changed)
    newDevices = Property(int, lambda s: len(s._new_folders()), notify=changed)
