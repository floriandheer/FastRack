"""The Data Manager's map. Its rules are in data_map_commands.py; DataPage.qml shows it, and forms edit it."""
import json
import os
import threading

from PySide6.QtCore import Property, QObject, Signal, Slot

import shared_data_map as dm
import shared_hardware as hw
import shared_nas
import shared_pipeline_files as pf
from data_map_commands import ROLE_COLORS, DataMapCommands
from shared_logging import get_logger
from shared_open_path import reveal_path
from ui_pipeline_categories import resolve_tool_ref

from .forms import choices
from .panel import button

logger = get_logger("pipeline")


def _tool(ref):
    return json.dumps(list(ref)) if ref else ""


class DataMap(DataMapCommands, QObject):
    changed = Signal()
    selectionChanged = Signal()
    scanned = Signal()              # the folders have been read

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
        self._scanned = not scan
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

    # ----- what DataMapCommands calls back

    def refresh(self):
        if dm.find(self.data["datasets"], self.selected or "") is None:
            self.selected = self.data["datasets"][0]["key"] if self.data["datasets"] else None
        self.changed.emit()
        self.selectionChanged.emit()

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
        text = ("name", "icon", "app", "description", "folder", "notes", *device)
        fields = [{"name": "name", "label": "Name", "kind": "text"}, {"name": "icon", "label": "Icon", "kind": "short"}]
        if groups:
            fields.append({"name": "group", "label": "Group", "kind": "pick", "choices": choices(groups)})
        fields += [{"name": "app", "label": "App", "kind": "suggest", "choices": choices((n, n) for n in app_names)},
                   {"name": "description", "label": "Description", "kind": "text"}]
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
        ds.update({k: v[k].strip() for k in ("name", "icon", "app", "description", "notes")},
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
        keys = [d["key"] for _g, sets in dm.grouped_datasets(self.data) for d in sets]
        if keys:
            at = keys.index(self.selected) if self.selected in keys else 0
            self.select(keys[max(0, min(len(keys) - 1, at + delta))])

    @Slot(str, str)
    def editPlace(self, key, location):
        self._edit_place(self._dataset(key), dm.find(self.data["locations"], location))

    @Slot(str)
    def editDataset(self, key):
        self._edit_dataset(self._dataset(key))

    @Slot(str)
    def newDataset(self, group):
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

    @staticmethod
    def _is_nas(location):
        return location["key"] == "nas" or bool({"nas", "synology"} & set(location["name"].lower().split()))

    @Slot(result="QVariantList")
    def nasMenu(self):
        """What a click on the NAS in the map offers: see panel.py."""
        address, web = self.nas_address()
        rows = []
        if address:
            rows.append(button("folder", "Open folder", "\U0001f4c2", f"All shared folders of {address}"))
        if address or web:
            rows.append(button("web", "Open web interface", "\U0001f310", web or f"The sign-in page of {address}, in the browser"))
        return rows + [button("settings", "Change its address\u2026" if rows else "Set its address\u2026", "\u2699", "Settings > Paths", apart=True),
                       button("locations", "Edit locations\u2026", "\u270f", "The columns of this page")]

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

    @Slot(int)
    def stepDevice(self, delta):
        keys = [d["key"] for d in self._devices()]
        if keys:
            self.select(keys[max(0, min(len(keys) - 1, keys.index(self.selected) + delta))] if self.selected in keys else keys[0])

    def pick_device(self):
        """The Hardware page shows: its panel is about a device."""
        keys = [d["key"] for d in self._devices()]
        if self.selected not in keys and keys:
            self.select(keys[0])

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
        self.reload()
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
        else:
            {"edit": lambda: self._edit_dataset(ds), "launch": self.launch}[kind]()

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
        return [{"key": l["key"], "icon": l["icon"], "name": l["name"], "nas": self._is_nas(l),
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
        return {"key": ds["key"], "icon": ds["icon"], "name": ds["name"], "sub": ds.get("description", ""),
                "notes": ds.get("notes", ""), "gaps": self._warnings(ds), "places": places,
                "files": self._files(ds), "device": self._is_hardware(ds),
                "devices": [{"text": d["name"], "icon": d["icon"] or hw.device_icon(d["name"]), "path": self._folder_path(d)} for d in self._for_app(ds)],
                **self._buttons(ds)}

    selectedKey = Property(str, lambda s: s.selected or "", notify=selectionChanged)
    scanHint = Property(str, lambda s: s._pipeline_hint(), notify=changed)
    deviceRows = Property("QVariantList", devices, notify=changed)
    newDevices = Property(int, lambda s: len(s._new_folders()), notify=changed)
