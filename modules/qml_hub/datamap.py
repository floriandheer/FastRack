"""The Data Manager's map: DataMapPanel's own rules with DataPage.qml in place of its widgets."""
import inspect
import json
import threading

from PySide6.QtCore import Property, QObject, Signal, Slot

import shared_data_map as dm
import shared_hardware as hw
import shared_pipeline_files as pf
import ui_data_map_panel as tk_map
from shared_logging import get_logger
from ui_pipeline_categories import resolve_tool_ref

from .forms import choices

logger = get_logger("pipeline")

_BORROWED = ("reload", "_save", "_edit_place", "_new_dataset", "_edit_dataset", "_edit_groups", "_edit_locations",
             "_edit_transports", "_edit_list", "_root_path", "_hardware_path", "_is_hardware", "_folder_root",
             "_app_dirs", "_pipeline_hint", "rescan_pipeline", "_apply_scan", "_create_pipeline_folder",
             "_add_pipeline_files", "_row_link_targets", "_link_slots", "_open")


def _borrow(cls):
    for name in _BORROWED:
        setattr(cls, name, inspect.getattr_static(tk_map.DataMapPanel, name))
    return cls


def _tool(ref):
    return json.dumps(list(ref)) if ref else ""


@_borrow
class DataMap(QObject):
    changed = Signal()
    selectionChanged = Signal()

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
        # The borrowed methods open these by name; here they are forms.
        tk_map.PlaceDialog = lambda *a, **k: self._Form(self._place_form, *a, **k)
        tk_map.DatasetDialog = lambda *a, **k: self._Form(self._dataset_form, *a, **k)
        tk_map.ListManagerDialog = lambda *a, **k: self._Form(self._list_form, *a, **k)
        self._scanned = not scan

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

    # ----- what the borrowed methods call back

    def refresh(self):
        if dm.find(self.data["datasets"], self.selected or "") is None:
            self.selected = self.data["datasets"][0]["key"] if self.data["datasets"] else None
        self.changed.emit()
        self.selectionChanged.emit()

    def _refresh_row_links(self):
        self.changed.emit()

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

    @Slot()
    def rescan(self):
        self.reload()
        self.rescan_pipeline(announce=True)

    @Slot()
    def launch(self):
        self._launch_app(self._dataset(self.selected)["app"])

    @Slot(str, bool)
    def runTool(self, ref, window):
        found = self._resolve_tool(json.loads(ref))
        if found:
            category, key, sub, script = found
            self._run(category, key, sub, script.get("direct_run", False) and not window)

    @Slot()
    def createFolder(self):
        self._create_pipeline_folder(self._dataset(self.selected))

    @Slot(bool)
    def addFiles(self, folder):
        ds = self._dataset(self.selected)
        self._add_pipeline_files(ds, pf.folder_path(self._folder_root(ds), ds["folder"]), folder)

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
        return {"location": location["key"], "glyph": glyph, "color": tk_map.ROLE_COLORS.get(place["role"], "#a5b1c2"),
                "text": transport["name"] if transport else role, "hint": hint.replace("\n", " ")}

    @Property("QVariantList", notify=changed)
    def rows(self):
        out = []
        for group, datasets in dm.grouped_datasets(self.data):
            if group is not None:
                out.append({"group": group["key"], "name": f"{group['icon']}  {group['name'].upper()}".strip(),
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
        return [{"key": t["key"], "text": f"{t['icon']} {t['name']}".strip()
                 + (f"  \u00b7 {used.count(t['key'])}" if t["key"] in used else ""), "hint": t.get("notes", "")}
                for t in self.data["transports"]]

    @Property("QVariantList", constant=True)
    def legend(self):
        return [{"glyph": g, "label": l, "hint": h, "color": tk_map.ROLE_COLORS.get(k, "#a5b1c2")}
                for k, (g, l, h) in dm.ROLES.items()]

    def _files(self, ds):
        """The PIPELINE FILES section: {} when the dataset has none."""
        kind = dm.group_kind(self.data, ds)
        hardware, folder, root = kind == "hardware", ds.get("folder", ""), self._folder_root(ds)
        if not folder and kind not in ("software", "hardware"):
            return {}
        if not folder:
            return {"text": f"No folder for {ds['name']} in {root or 'the configured path'} yet.", "create": True}
        path = pf.folder_path(root, folder)
        state = self._hardware_state if hardware else self._pipeline_state
        if state in ("idle", "scanning"):
            return {"path": path, "text": "Reading the folder\u2026"}
        if state == "offline":
            return {"path": path, "text": f"\u26a0  {root} isn't reachable from this machine"}
        found = (self._hardware if hardware else self._pipeline).get(folder.lower())
        if found is None:
            return {"path": path, "text": "\u26a0  The folder isn't there (renamed or moved?)", "create": True}
        more = len(found.entries) - 14
        return {"path": path, "add": True, "text": "Empty: add files below" if not found.entries else
                f"+ {more} more in the folder" if more > 0 else "",
                "entries": [{"text": f"{'\U0001F4C1' if e.is_dir else '\U0001F4C4'}  {e.name}",
                             "path": f"{path}\\{e.name}" if "\\" in path else f"{path}/{e.name}",
                             "size": "" if e.is_dir else pf.human_size(e.size)} for e in found.entries[:14]]}

    @Property("QVariantMap", notify=selectionChanged)
    def details(self):
        ds = self._dataset(self.selected or "")
        if ds is None:
            return {}
        refs = list(ds["tools"])
        used = {p["transport"] for p in ds["places"] if p["transport"]}
        refs += [t["tool"] for t in self.data["transports"] if t["key"] in used and t.get("tool") and t["tool"] not in refs]
        tools = [(r, self._resolve_tool(r)) for r in refs]
        apps = [{"text": hw.app_label(ds, f), "path": ds[f]} for f in ("configure", "utility") if ds.get(f)]
        dirs = self._app_dirs(ds)
        places = []
        for location in self.data["locations"]:
            place = dm.place_at(ds, location["key"])
            if place:
                transport = dm.find(self.data["transports"], place["transport"])
                glyph, role, _ = dm.ROLES[place["role"]]
                places.append({"key": location["key"], "name": f"{location['icon']} {location['name']}".strip(),
                               "glyph": glyph, "color": tk_map.ROLE_COLORS.get(place["role"], "#a5b1c2"), "path": place["path"],
                               "role": role + (f" via {transport['name']}" if transport else ""), "notes": place["notes"]})
        return {"key": ds["key"], "name": f"{ds['icon']}  {ds['name']}".strip(), "sub": ds.get("description", ""),
                "app": ds.get("app", ""), "notes": ds.get("notes", ""), "gaps": self._warnings(ds), "places": places,
                "tools": [{"ref": _tool(r), "name": t[3]["name"], "icon": t[3].get("icon", ""),
                           "gear": bool(t[3].get("direct_run"))} for r, t in tools if t],
                "links": apps + [{"text": label, "path": dirs[k]} for k, label in
                                 (("program", "Program folder"), ("appdata", "AppData folder")) if dirs.get(k)],
                "files": self._files(ds)}

    selectedKey = Property(str, lambda s: s.selected or "", notify=selectionChanged)
    scanHint = Property(str, lambda s: s._pipeline_hint(), notify=changed)
