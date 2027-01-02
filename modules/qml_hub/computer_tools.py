"""The pages of the tools that look after the computer: backup, cleaning up, settings of programs (frames.py)."""
import os
import re

import PipelineScript_Audio_Backup as cloud
import PipelineScript_Global_Cleanup as cleanup
import PipelineScript_Global_SoftwareLauncher as launcher
import PipelineScript_Global_SoftwareSync as software
from rack_settings import get_rack_settings
from shared_job import many
from shared_open_path import open_path
from shared_trash import BIN

from .frames import Found, Frame, frame_for, option, row, size


@frame_for("PipelineScript_Audio_Backup")
class CloudBackup(Frame):
    """The music to OneDrive, with rclone. What changes is only looked up when you ask: that takes a while."""
    OPTIONS = (option("source_path", "folder", "Music"), option("dest_remote", "text", "In the cloud", "The name in rclone, and the folder: onedrive:_Music"),
               option("bandwidth_limit", "text", "At most", "10M is 10 MB a second. Empty: as fast as it can"),
               option("delete_excluded", "check", "Delete in the cloud what is no longer here", "OneDrive keeps it in its own recycle bin for a while"))
    CHOOSE = LOOK_AGAIN = False
    MORE = "Its own window: to connect rclone to OneDrive, or to copy everything once"

    def begin(self):
        saved = cloud.ConfigManager().settings
        self._ask_cloud, self._rclone = False, cloud.RcloneManager()
        return {o["name"]: getattr(saved, o["name"]) for o in self.OPTIONS}

    def keep(self, name):
        cloud.ConfigManager().update_settings(**{name: self.values[name].strip() if isinstance(self.values[name], str) else self.values[name]})

    def settled(self):
        return f"From {self.values['source_path']} to {self.values['dest_remote']}" + ("  \u00b7  deletes what is no longer here" if self.values["delete_excluded"] else "  \u00b7  deletes nothing")

    def also_(self):
        return (("look", "Look what changes", "Asks the cloud what is there already. This can take a few minutes"),) if "ready" in self.found.facts else ()

    def press(self, key):
        self._ask_cloud = True
        self.refresh()

    def look(self, values):
        asked, self._ask_cloud = self._ask_cloud, False
        if not os.path.isdir(values["source_path"]):
            return Found(empty=f"There is no folder {values['source_path']}", warn=True)
        if ":" not in values["dest_remote"]:
            return Found(empty="Say where it goes in the settings above, such as onedrive:_Music", warn=True)
        if not self._rclone.rclone_path and not self._rclone.find_rclone()[0]:
            return Found(empty="The program rclone does the copying, and it isn't there. Install it from rclone.org, then press F5.", warn=True)
        if not asked:
            return Found(empty="Back up copies the songs that are new or changed. Press Look what changes to see them first.", facts={"ready": True})
        try:
            copies, gone = cloud.planned(cloud.ConfigManager().settings, self._rclone)
        except OSError as why:
            return Found(empty=f"The cloud can't be read: {why}\n\nIf it asks you to sign in again: More\u2026, then Reconnect.", warn=True, facts={"ready": True})
        rows = [row("-" + name, name, "deleted in the cloud") for name in gone] + [row(name, name, "copied", weighs) for name, weighs in copies]
        return Found(rows, f"{many(len(copies), 'file')} to copy" + (f", {len(gone)} to delete" if gone else ""), "Everything is in the cloud already.",
                     facts={"ready": True, "copy": len(copies), "delete": len(gone)})

    def ask(self, chosen):
        gone = self.found.facts.get("delete", 0)
        if gone > 25:
            return "Delete this many?", f"{many(gone, 'file')} in the cloud are no longer here, and get deleted there.\n\nGo on?"

    def verb(self, chosen):
        facts = self.found.facts
        if "copy" not in facts:
            return "Back up" if "ready" in facts else ""
        copy, delete = facts["copy"], facts["delete"]
        return (f"Back up {many(copy, 'file')}" + (f", delete {delete}" if delete else "")) if copy else f"Delete {many(delete, 'file')}" if delete else ""

    def idle(self):
        return "Back up"

    def close(self):
        self._rclone.cancel()           # what it still asks the cloud
        super().close()

    def order(self, chosen):
        return {}


def joined(folders):
    """Folders as one line, for a setting: with a ; in between, and quotes around one that has a ; itself."""
    return "; ".join(f'"{f}"' if ";" in f else f for f in folders)


def split(line):
    """The folders in such a line, without those that are inside another one of them: nothing counts twice."""
    line = line.strip()
    parts = [line] if os.path.isdir(line) else [quoted or plain.strip() for quoted, plain in re.findall(r'"([^"]+)"|([^;"]+)', line)]
    folders = list(dict.fromkeys(os.path.normpath(p) for p in parts if p))

    def within(folder, other):
        a, b = os.path.normcase(folder), os.path.normcase(other)
        return a != b and a.startswith(b.rstrip(os.sep) + os.sep)
    return [f for f in folders if not any(within(f, other) for other in folders)]


@frame_for("PipelineScript_Global_Cleanup")
class GlobalCleanup(Frame):
    """What can go from one or more folders, and old temporary files."""
    SIDES = (("empty", "Empty folders", "Folders without any file in them"), ("nested", "Folders in folders", "Folders with only a folder in them, that only has a folder in it"),
             ("files", "Leftover files", "What Windows and a Mac leave behind, and kinds you name"), ("temp", "Temporary files", "Old files of programs"))
    LOOK_AGAIN, FIND = False, True
    DROPS = "Drop folders here to see what can be cleaned up in them"
    FOLDER = option("folder", "folder", "Folder", "Or drop folders on this page")
    OWN = {"empty": (FOLDER,), "nested": (FOLDER,),
           "files": (FOLDER, option("extensions", "text", "Also", "Kinds of files, such as bak, tmp")),
           "temp": (option("temp", "folder", "Folder"), option("days", "text", "Older than", "days"))}
    _last = {}                          # until FastRack closes

    def begin(self):
        return {"side": "empty", "folder": "", "extensions": "", "temp": cleanup.default_temp_dir(), "days": "7", **self._last}

    def options_(self):
        return self.OWN[self.values["side"]]

    def keep(self, name):
        if name == "folder":
            self.forget()
        GlobalCleanup._last = dict(self.values)

    def take(self, folders):
        """They take the place of the folder that was there. Not as the folder for temporary files: what is merely old there would go."""
        if self.values["side"] == "temp":
            self.put("side", "empty")
        line = joined(folders)
        if line == self.values["folder"]:
            self.reread()
        else:
            self.put("folder", line)

    @staticmethod
    def _days(values):
        return max(1, int(values["days"])) if values["days"].strip().isdigit() else 7

    @staticmethod
    def _folders(values):
        return [values["temp"]] if values["side"] == "temp" and values["temp"] else [] if values["side"] == "temp" else split(values["folder"])

    def settled(self):
        now = self.values
        return f"{now['temp']}  \u00b7  older than {many(self._days(now), 'day')}" if now["side"] == "temp" else (
            f"{len(folders)} folders: " + ", ".join(self._names(folders)) if len(folders := split(now["folder"])) > 1 else now["folder"] or "No folder yet")

    @staticmethod
    def _names(folders):
        """Short, unless two of them have the same name. A drive has no name."""
        short = [os.path.basename(f) for f in folders]
        return [s if s and short.count(s) == 1 else f for s, f in zip(short, folders)]

    def look(self, values):
        side = values["side"]
        folders = self._folders(values)
        if not folders:
            return Found(empty="Drop one or more folders here, or choose the folder to clean up in the settings above.")
        gone = next((f for f in folders if not os.path.isdir(f)), None)
        if gone:
            return Found(empty=f"There is no folder {gone}", warn=True)
        called = dict(zip(folders, self._names(folders)))

        def inside(folder, path):
            """Its name in the list. With more folders it says which one it is in."""
            within = os.path.relpath(path, folder)
            return os.path.join(called[folder], within) if len(folders) > 1 else within
        if side == "empty":
            rows = [row(path, inside(folder, path), path=path) for folder in folders for path in cleanup.empty_folders(folder)]
            return Found(rows, f"{many(len(rows), 'folder')} without a file", "There are no empty folders here.")
        if side == "nested":
            rows = [row(at, inside(folder, at), f"{os.path.relpath(deep, at)} goes up, to {os.path.basename(deep)}", path=at)
                    for folder in folders for at, deep in cleanup.nested_folders(folder, 2)]
            return Found(rows, f"{many(len(rows), 'folder')} with only folders in each other", "There are no folders here with only folders in each other.")
        if side == "files":
            rows = [row(path, inside(folder, path), detail=size(os.path.getsize(path)), path=path)
                    for folder in folders for path in cleanup.junk_files(folder, values["extensions"].split(","))]
            return Found(rows, f"{many(len(rows), 'file')}. They go to the {BIN}", "There is nothing left behind here.")
        folder, rows, total, count = folders[0], [], 0, 0
        for top, files in cleanup.old_files(folder, self._days(values)).items():
            weighs = 0
            for path in files:
                try:
                    weighs += os.path.getsize(path)
                except OSError:
                    pass
            total, count = total + weighs, count + len(files)
            rows.append((weighs, row(top, top, many(len(files), "file") if len(files) > 1 else "", size(weighs), os.path.join(folder, top))))
        rows = [r for _weighs, r in sorted(rows, key=lambda pair: -pair[0])]
        return Found(rows, f"{many(count, 'old file')}, {size(total)}. They go to the {BIN}: empty it for the room", "There are no old files here.")

    def verb(self, chosen):
        side = self.values["side"]
        if not chosen:
            return ""
        return (f"Make {many(chosen, 'folder')} flatter" if side == "nested" else f"Delete {many(chosen, 'empty folder')}" if side == "empty" else
                f"Delete {many(chosen, 'file')}" if side == "files" else "Delete the old files")

    def order(self, chosen):
        now = self.values
        return {"side": now["side"], "folders": self._folders(now), "chosen": chosen,
                "extensions": now["extensions"].split(","), "days": self._days(now)}


@frame_for("PipelineScript_Global_SoftwareSync")
class SoftwareSync(Frame):
    """The settings of programs, to the NAS, back, or to a newer version of the program."""
    SIDES = (("out", "To the NAS", "Keep a copy of the settings"), ("in", "From the NAS", "The copy replaces the settings here"),
             ("up", "To a new version", "A version without settings gets those of the one before"))
    SAYS = {"synced": "the same", "local newer": "newer here", "NAS newer": "newer on the NAS", "local only": "not on the NAS yet", "missing": "not here"}

    def begin(self):
        return {"side": "out"}

    def settled(self):
        return f"The copies are in {get_rack_settings().get_mapped_software_path()}"

    def look(self, values):
        base = get_rack_settings().get_mapped_software_path()
        if not os.path.isdir(base):
            return Found(empty=f"There is no folder {base}. Connect the NAS and press F5, or choose another folder in FastRack's Settings.", warn=True)
        side, rows, there = values["side"], [], {}
        for e in software.entries(software.load_programs(get_rack_settings())):
            here, copy = os.path.isdir(e["source"]), os.path.isdir(e["mapped"])
            if side == "up":
                fits, on, says = not here and e["before"], True, f"{e['profile']}, as in version {e['before']}"
                moves = {"from": e["before_folder"], "to": [e["source"], e["mapped"]]}
            else:
                out = side == "out"
                fits, on = here if out else copy, e["status"] in (("local newer", "local only") if out else ("NAS newer", "missing"))
                says, moves = f"{e['profile']}, {self.SAYS[e['status']]}", {"from": e["source" if out else "mapped"], "to": [e["mapped" if out else "source"]]}
            if fits:
                rows.append(row(e["key"], e["name"], says, "", moves["from"], on=on))
                there[e["key"]] = {"name": f"{e['name']} {e['profile']}", "program": e["key"].split("/")[0], "patterns": e["patterns"], **moves}
        empty = {"out": "No program with settings to keep is here.", "in": "There are no copies on the NAS for the programs here.", "up": "Every version has its settings."}[side]
        return Found(rows, "" if any(r["on"] for r in rows) else "All of these are up to date", empty, facts={"copies": there})

    def tell(self, chosen):
        older = [k for k in chosen if next(r for r in self.found.rows if r["key"] == k)["about"].endswith("newer here")] if self.values["side"] == "in" else []
        return f"{many(len(older), 'folder')} here with newer settings get replaced" if older else self.found.says

    def verb(self, chosen):
        return f"{ {'out': 'Back up', 'in': 'Restore', 'up': 'Copy'}[self.values['side']] } {many(chosen, 'folder')}" if chosen else ""

    def idle(self):
        return {"out": "Back up", "in": "Restore", "up": "Copy"}[self.values["side"]]

    def order(self, chosen):
        return {"side": self.values["side"], "copies": [self.found.facts["copies"][key] for key in chosen]}


@frame_for("PipelineScript_Global_SoftwareLauncher")
class SoftwareLauncher(Frame):
    """Programs from GitHub that need no installation: get them, keep them new, start them."""
    ONE = True
    LOOK_AGAIN = False

    def settled(self):
        return f"In {get_rack_settings().get_launchers_base_path()}"

    def look(self, values):
        rows, facts = [], {}
        for i, (key, cfg) in enumerate(launcher.load_programs(get_rack_settings()).items()):
            have, (tag, url) = launcher.get_installed_version(cfg), launcher.get_latest_release(cfg)
            exe = os.path.join(cfg["install_dir"], cfg["executable"])
            newer = bool(tag and url and tag != have)
            facts[key] = {"url": url, "tag": tag, "exe": exe if os.path.isfile(exe) else "", "folder": cfg["install_dir"], "newer": newer, "label": cfg["label"],
                          "library": launcher._expand_env(cfg.get("library_path", "")) if cfg.get("library_path") else ""}
            says = "not installed" if not have else f"version {have}" + (f", {tag} is out" if newer else "" if tag else ", GitHub can't be reached")
            rows.append(row(key, cfg["label"], cfg.get("description", ""), says, facts[key]["exe"], on=i == 0))
        return Found(rows, empty="There are no programs in the list.", facts=facts)

    def _one(self):
        chosen = self.chosen
        return self.found.facts.get(chosen[0]) if chosen else None

    def verb(self, chosen):
        one = self._one()
        if not one or not chosen:
            return ""
        return f"{'Update' if one['exe'] else 'Install'} {one['label']}" if one["newer"] else f"Start {one['label']}" if one["exe"] else ""

    def idle(self):
        return "Start"

    def also_(self):
        one = self._one()
        if not one:
            return ()
        return (*([("start", "Start it", "The version you have")] if one["newer"] and one["exe"] else []),
                *([("folder", "Open folder", one["folder"])] if os.path.isdir(one["folder"]) else []),
                *([("library", "Copy its library folder", one["library"])] if one["library"] else []))

    def press(self, key):
        one = self._one()
        if key == "library":
            from PySide6.QtGui import QGuiApplication
            QGuiApplication.clipboard().setText(one["library"])
            self._frames.status(f"Copied: {one['library']}")
        elif not open_path(one["exe" if key == "start" else "folder"]):
            self._frames.status(f"Could not open {one['label']}", "error")

    def go(self):
        one = self._one()
        if one and not self.running_ and not self.busy and not one["newer"]:
            if one["exe"]:
                self.press("start")
            return
        super().go()

    def order(self, chosen):
        one = self._one()
        return {"key": chosen[0], "url": one["url"], "tag": one["tag"]}
