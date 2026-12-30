"""The Data Manager's rules: editing the map, and reading and filling the pipeline and device folders.

DataMapCommands is a mixin without widgets, used by the hub (qml_hub/datamap.py). The class it is mixed into has `data`,
`selected`, the callbacks it was given (`_status`, `_app_names`, `_tool_refs`, ...), the three editors as PlaceDialog,
DatasetDialog and ListManagerDialog, and refresh(), _in_background(), _refresh_row_links(), _reset_detail_pages() and
_build_detail() to show what changed.

The map is a matrix: datasets (music library, notes vault, Kodi database...) are the rows, places (workstation, laptop, NAS, phone,
cloud...) the columns, and a cell says what that copy is for and what moves it there. The user sets all of it up (shared_data_map).
Rows are in groups: Collections is data that is yours, Software setups is what an app works from.

Every folder in the pipeline folder (P:\\Software) becomes a Software setup, linked to the app its name looks like
(shared_pipeline_files). In a "hardware" group a dataset is a device, with its own folder in P:\\Hardware (driver, saved preferences,
manuals). That path is read but never turned into datasets: the user adds the devices they want (shared_hardware).
"""
import os
import shutil
from tkinter import filedialog

import shared_data_map as dm
import shared_hardware as hw
import shared_pipeline_files as pf
from shared_colors import ACCENT, SUCCESS
from shared_open_path import open_path

ROLE_COLORS = {
    "master": "#e3b341",
    "live": SUCCESS,
    "mirror": ACCENT,
    "backup": "#a371f7",
    "export": "#db61a2",
    "server": "#39c5cf",
    "client": "#39c5cf",
}


class DataMapCommands:
    """Mixed into the data map of the hub: see the top of this file."""

    # ----- the map

    def reload(self):
        """Re-read the data map file (edited elsewhere) and redraw."""
        self.data = dm.load(self._map_file)
        self.refresh()

    def _save(self, message="Data Manager saved"):
        self.data.pop("_load_error", None)
        try:
            dm.save(self.data, self._map_file)
            self.data = dm.load(self._map_file)
            self._status(message, "success")
        except OSError as exc:
            self._status(f"Couldn't save the Data Manager: {exc}", "error")
        self.refresh()

    def _open(self, path):
        expanded = hw.expand(path)
        if os.path.exists(expanded):
            open_path(expanded)
        else:
            self._status(f"{path} isn't reachable from this machine", "warning")
        return "break"

    # ----- editing

    def _edit_place(self, ds, loc):
        result = self.PlaceDialog(self, ds["name"], loc["name"], dm.place_at(ds, loc["key"]),
                                  self.data["transports"]).show()
        if result is None:
            return
        target = dm.find(self.data["datasets"], ds["key"])
        dm.set_place(target, None if result == "remove" else result, loc["key"])
        self.selected = ds["key"]
        self._save(f"{ds['name']} on {loc['name']} saved")

    def _new_dataset(self, group=None):
        """＋ Dataset: into ``group`` (a group header's ＋), else into the
        selected dataset's group."""
        if group is None:
            current = dm.find(self.data["datasets"], self.selected) if self.selected else None
            group = current["group"] if current else ""
        self._edit_dataset(None, group)

    def _edit_dataset(self, ds, group=""):
        groups = [(g["key"], f"{g['icon']}  {g['name']}".strip()) for g in self.data["groups"]]
        folders = None
        if self._pipeline_root is not None:
            folders = sorted((f.name for f in self._pipeline.values()), key=str.lower)
        hardware_folders = None
        if self._hardware_root is not None:
            hardware_folders = sorted((f.name for f in self._hardware.values()), key=str.lower)
        result = self.DatasetDialog(self, ds, [d["key"] for d in self.data["datasets"]],
                                    self._app_names(), self._tool_refs(), groups, group,
                                    pipeline_folders=folders, pipeline_root=self._root_path(),
                                    hardware_folders=hardware_folders,
                                    hardware_root=self._hardware_path(),
                                    group_kinds={g["key"]: g["kind"] for g in self.data["groups"]}).show()
        if result is None:
            return
        was_hardware = ds is not None and dm.group_kind(self.data, ds) == "hardware"
        if result == "delete":
            self.data["datasets"] = [d for d in self.data["datasets"] if d["key"] != ds["key"]]
            self.selected = self.data["datasets"][0]["key"] if self.data["datasets"] else None
            message = f"{ds['name']} removed"
            if ds.get("folder") and not was_hardware:
                # Else the next scan adds it right back. The files stay.
                pf.ignore_folder(self.data, ds["folder"])
                message += (f"; its folder {ds['folder']} is left alone and won't be added again "
                            "(link it from a dataset's Edit to bring it back)")
            self._save(message)
            return
        message = f"{result['name']} saved"
        if dm.group_kind(self.data, result) == "hardware":
            # A device Fastrack knows: fill in its driver/preferences folders
            # and utility, when it's new or just got linked to its folder
            if ds is None or not was_hardware or result.get("folder") != (ds or {}).get("folder"):
                filled = hw.apply_preset(result)
                if any(f in filled for f in hw.PATH_FIELDS):
                    message += "; found its driver and preferences on this machine"
        elif result.get("folder"):
            pf.unignore_folder(self.data, result["folder"])
        existing = dm.find(self.data["datasets"], result["key"])
        if existing:
            existing.update(result)
        else:
            self.data["datasets"].append(result)
        self.selected = result["key"]
        self._save(message)

    def _edit_groups(self, select_key=None):
        kinds = [(k, label) for k, (label, _hint) in dm.GROUP_KINDS.items()]
        fields = [("name", "Name", "entry", None), ("icon", "Icon", "short", None),
                  ("kind", "Kind", "dropdown", (kinds, False)),
                  ("description", "Description", "entry", None), ("notes", "Notes", "text", None)]
        self._edit_list("groups", "Groups", "How the datasets are split up",
                        "Sections of the matrix, in this order. Kind: personal data is a collection "
                        "that is yours; a software setup is what an app works from (presets, configs); "
                        "hardware is a device and its folder of drivers and preference backups. "
                        "Deleting a group moves its datasets to the first one left.",
                        fields, "New group", select_key, dm.remove_group,
                        new_defaults={"kind": "data"})

    def _edit_locations(self, select_key=None):
        fields = [("name", "Name", "entry", None), ("icon", "Icon", "short", None),
                  ("address", "Address", "entry", None), ("notes", "Notes", "text", None)]
        self._edit_list("locations", "Locations", "Where data can live",
                        "Machines, servers, phones, cloud accounts, drives. They're the matrix's "
                        "columns, in this order. Address is a hostname, IP or URL.",
                        fields, "New location", select_key, dm.remove_location)

    def _edit_transports(self, select_key=None):
        apps = [(n, n) for n in self._app_names()]
        tools = [(tuple(r), l) for r, l in self._tool_refs()]
        fields = [("name", "Name", "entry", None), ("icon", "Icon", "short", None),
                  ("app", "App", "dropdown", (apps, False)),
                  ("tool", "Tool", "dropdown", (tools, True)),
                  ("notes", "Notes", "text", None)]
        self._edit_list("transports", "Transports", "What moves your data",
                        "Sync services, copy jobs, cables, shared databases. A linked tool shows up "
                        "on every dataset that uses this transport.",
                        fields, "New transport", select_key, dm.remove_transport)

    def _edit_list(self, field, title, heading, sub, fields, new_label, select_key, remove,
                   new_defaults=None):
        items = self.data[field]
        dialog = self.ListManagerDialog(self, title, heading, sub, items, fields, new_label, new_defaults)
        if select_key:
            index = next((i for i, it in enumerate(items) if it["key"] == select_key), None)
            if index is not None:
                dialog._select(index)
        result = dialog.show()
        if result is None:
            return
        kept = {i["key"] for i in result}
        for item in items:
            if item["key"] not in kept:
                remove(self.data, item["key"])
        self.data[field] = result
        self._save(f"{title} saved")

    # ----- pipeline files

    def _root_path(self) -> str:
        if self._pipeline_root is None:
            return ""
        try:
            return os.path.expandvars(self._pipeline_root() or "")
        except Exception:
            return ""

    def _hardware_path(self) -> str:
        if self._hardware_root is None:
            return ""
        try:
            return hw.expand(self._hardware_root() or "")
        except Exception:
            return ""

    def _is_hardware(self, ds) -> bool:
        return dm.group_kind(self.data, ds) == "hardware"

    def _devices(self) -> list:
        return [d for d in self.data["datasets"] if self._is_hardware(d)]

    def _folder_path(self, ds) -> str:
        join = hw.device_path if self._is_hardware(ds) else pf.folder_path
        return join(self._folder_root(ds), ds.get("folder", ""))

    def _folder_root(self, ds) -> str:
        """Where ``ds``'s folder is: the hardware path for a device, else
        the software path."""
        return self._hardware_path() if self._is_hardware(ds) else self._root_path()

    def _app_dirs(self, ds) -> dict:
        """{"program", "appdata"} folders for ``ds``: what was set by hand
        (a device driver the catalog doesn't know) wins over what the
        catalog app's install says."""
        # A device's app is what it works with (Traktor), not its own.
        out = {} if self._is_hardware(ds) else dict(self._folders.get(ds.get("app", ""), {}))
        for field, kind in (("program_dir", "program"), ("settings_dir", "appdata")):
            if ds.get(field):
                out[kind] = ds[field]
        return out

    def _pipeline_hint(self) -> str:
        parts = []
        if self._pipeline_root is not None:
            root = self._root_path() or "(no software path set)"
            text = f"Rescan {root}: every folder there is a software setup"
            ignored = self.data.get("ignored_folders", [])
            if ignored:
                text += f" (not shown, deleted: {', '.join(ignored)})"
            parts.append(text)
        if self._hardware_root is not None:
            parts.append(f"reread the device folders in {self._hardware_path() or '(no hardware path set)'}")
        return "  ·  ".join(parts)

    def rescan_pipeline(self, announce=False):
        """Read the pipeline root off the UI thread, then add a dataset for
        each new folder (see _apply_scan)."""
        if self._pipeline_state == "scanning" or self._hardware_state == "scanning":
            return
        if self._pipeline_root is None and self._hardware_root is None:
            return
        root = self._root_path()
        hardware_root = self._hardware_path()
        if self._pipeline_root is not None:
            self._pipeline_state = "scanning"
        if self._hardware_root is not None:
            self._hardware_state = "scanning"
        if announce:
            self._status(f"Scanning {' and '.join(p for p in (root, hardware_root) if p)}...")

        def work():
            folders = pf.scan(root) if self._pipeline_root is not None else None
            devices = hw.scan_devices(hardware_root) if self._hardware_root is not None else None
            try:
                apps = list(self._app_names())
            except Exception:
                apps = []
            dirs = {}
            if self._app_folders is not None:
                for app in apps:
                    try:
                        found = self._app_folders(app)
                    except Exception:
                        found = None
                    if found:
                        dirs[app] = found
            return folders, devices, apps, dirs

        def then(result):
            folders, devices, apps, dirs = result
            self._folders = dirs
            if self._hardware_root is not None:
                self._hardware_state = "offline" if devices is None else "ok"
                self._hardware = {hw.folder_key(f.name): f for f in devices or []}
            self._apply_scan(root, folders, apps, announce)

        self._in_background(work, then)

    def _apply_scan(self, root, folders, apps, announce):
        if self._refreshing:
            # Mid-build (the hub's preload): don't change the data under it
            self.after(150, lambda: self._apply_scan(root, folders, apps, announce))
            return
        if self._pipeline_root is None:
            pass  # hardware only: no software folders to read or merge
        elif folders is None:
            self._pipeline_state, self._pipeline = "offline", {}
        else:
            self._pipeline_state = "ok"
            self._pipeline = {f.name.lower(): f for f in folders}
        changes = []
        # A map that couldn't be read is never saved over from here
        if folders is not None and not self.data.get("_load_error"):
            changes = pf.merge(self.data, [f.name for f in folders], apps, root)
        if self._hardware_state == "ok" and not self.data.get("_load_error"):
            changes = changes + hw.relink(self._devices(), [f.name for f in self._hardware.values()])
        message = "Data Manager: " + "; ".join(changes)
        if not self._built:
            # Not drawn yet (the hub builds it later): just keep the data
            if changes:
                try:
                    dm.save(self.data, self._map_file)
                    self.data = dm.load(self._map_file)
                    self._status(message, "success")
                except OSError as exc:
                    self._status(f"Couldn't save the Data Manager: {exc}", "error")
            return
        if changes:
            self._save(message)
            return
        self._refresh_row_links()
        self._reset_detail_pages()
        self._build_detail()
        if announce:
            if self._pipeline_root is not None and folders is None:
                self._status(f"{root or 'The software path'} isn't reachable from this machine", "warning")
            elif self._hardware_state == "offline":
                self._status(f"{self._hardware_path() or 'The hardware path'} isn't reachable "
                             "from this machine", "warning")
            else:
                parts = []
                if folders is not None:
                    parts.append(f"{len(folders)} software folders in {root}")
                if self._hardware_state == "ok":
                    parts.append(f"{len(self._hardware)} device folders in {self._hardware_path()}")
                self._status("Folders up to date: " + ", ".join(parts), "success")

    def _create_pipeline_folder(self, ds):
        hardware = self._is_hardware(ds)
        root = self._folder_root(ds)
        if not root:
            self._status(f"No {'hardware' if hardware else 'software'} path set (Settings > Paths)",
                         "warning")
            return
        name = ds.get("folder") or ds["name"]
        if hardware:
            name = hw.device_name(name)
        try:
            path = pf.create_folder(root, name)
        except (OSError, ValueError) as exc:
            self._status(f"Couldn't create the folder: {exc}", "error")
            return
        target = dm.find(self.data["datasets"], ds["key"])
        target["folder"] = os.path.basename(path)
        if not hardware:
            pf.unignore_folder(self.data, target["folder"])
        self.selected = ds["key"]
        self._save(f"Created {path}")
        self.rescan_pipeline()

    def _add_pipeline_files(self, ds, dest, folder):
        """Copy picked files (or one folder) into the dataset's pipeline
        folder, off the UI thread: a NAS copy of an installer takes a while.
        Nothing there is overwritten (copy_into numbers a clashing name)."""
        if self._pipeline_busy:
            self._status("Still copying the last files...", "warning")
            return
        if folder:
            picked = filedialog.askdirectory(parent=self, title=f"Add a folder to {ds['name']}")
            sources = [picked] if picked else []
        else:
            sources = list(filedialog.askopenfilenames(parent=self, title=f"Add files to {ds['name']}"))
        if not sources:
            return
        self._pipeline_busy = True
        self._status(f"Copying {len(sources)} item(s) to {dest}...")

        def work():
            try:
                made = pf.copy_into(dest, sources)
                return f"Added {len(made)} item(s) to {ds['name']}'s pipeline files", "success"
            except (OSError, shutil.Error) as exc:
                return f"Copy to {dest} failed: {exc}", "error"

        def done(result):
            self._pipeline_busy = False
            self._status(*result)
            self.rescan_pipeline()

        self._in_background(work, done)

    def _row_link_targets(self, ds):
        """(text, path, hint) for the shortcuts in a dataset's row, in
        this order: its pipeline files (P:\\Software, or P:\\Hardware
        for a device), its app's program (install) folder, its settings
        folder (AppData; Documents for some apps) and a device's settings
        app."""
        out = []
        device, path = self._is_hardware(ds), self._folder_path(ds)
        if path:
            out.append(("Folder", path, f"The files of {ds['name']}: {path}") if device
                       else ("Pipeline", path, f"{ds['name']} pipeline files: {path}"))
        folders = self._app_dirs(ds)
        who = ds["name"] if device else ds.get("app") or ds["name"]
        if folders.get("program"):
            out.append(("Program", folders["program"], f"{who} is installed in {folders['program']}"))
        if folders.get("appdata"):
            out.append(("Preferences" if device else "AppData", folders["appdata"], f"{who} keeps its settings in {folders['appdata']}"))
        if ds.get("configure"):
            out.append(("Configure", ds["configure"],
                        f"{hw.app_label(ds, 'configure')}: {ds['configure']}"))
        return out
