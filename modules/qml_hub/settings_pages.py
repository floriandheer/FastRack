"""What is on the Settings page, one class per section. settings.py shows them, saves, and undoes.

A section says in rows() what there is, as row()s with cell()s and button()s. put() writes one change and press() does what a button
says; state() and restore() are for Undo. The files are the ones they always were, and what starts in a console, installs or edits a
list is still done by the classes of the old window (ui_settings_*.py).
"""
import copy
import datetime
import json
import os
import sys
import time
from pathlib import Path

import pipeline_layout as layouts
import profile_backup
import shared_nas
import startup_apps_manager as startup
import workstation_apps
from category_settings import CATEGORY_SETTINGS
from environment_status import DONE, SKIPPED, STEPS, TODO, check_environment
from pipeline_categories import CATEGORIES
from shared_open_path import open_path
from shared_secrets import store_label
from shared_trash import BIN, to_trash
from ui_settings_drives import DrivesSettingsMixin
from ui_settings_environment import EnvironmentSettingsMixin
from ui_settings_pipeline import PipelineSettingsMixin
from ui_settings_startup import StartupSettingsMixin
from ui_settings_workstation import WorkstationSettingsMixin

PAGES = []
ICONS = list(PipelineSettingsMixin.ICON_CHOICES)
MANY = 600          # seconds after a console opened in which coming back to FastRack looks again


def pages():
    return PAGES


def row(id, label, cells=(), buttons=(), hint="", note="", tone="", mark="", color="", words="", kind="row"):
    """One line of the page. cells: what to fill in or choose, side by side. note: how it is now, tone "good", "warning" or "error".
    words: finds it too. kind "head": the name of a group."""
    return {"id": id, "kind": kind, "label": label, "cells": list(cells), "buttons": list(buttons), "hint": hint, "note": note, "tone": tone,
            "mark": mark, "color": color, "words": words}


def head(id, label, hint="", buttons=(), words=""):
    return row(id, label, buttons=buttons, hint=hint, words=words, kind="head")


def cell(name, kind, value, width=240, hint="", unit="", called="", choices=(), types=()):
    """Something to fill in or choose. kind: "text", "secret", "folder", "file", "check", "choice" (a few: (key, name, hint)), "pick"
    (many: what it says), "icon" or "color". hint: what a field says when it is empty. called: its name, when the row has several."""
    return {"name": name, "kind": kind, "value": value, "width": width, "hint": hint, "unit": unit, "called": called,
            "choices": [list(c) if isinstance(c, tuple) else c for c in choices], "types": list(types)}


def button(name, text, hint="", off=False, does=""):
    """does: what Undo calls it, for one that changes something."""
    return {"name": name, "text": text, "hint": hint, "off": off, "does": does}


def number(text, least, most):
    try:
        return max(least, min(most, int(str(text).strip())))
    except ValueError:
        raise ValueError(f"{text!r} is not a number") from None


class Page:
    key = title = icon = about = ""

    def __init__(self, ui):
        self.ui, self.settings, self.hub = ui, ui.settings, ui.hub
        self.dialog = None          # the old window's classes give it to their questions, which find their window themselves

    def __init_subclass__(cls):
        if cls.key:
            PAGES.append(cls)

    def there(self):
        return True

    def look(self, quiet):
        """Read again. quiet: you only came back to FastRack."""

    def leave(self):
        """The page closes."""

    def rows(self, all):
        """all: also what is folded, because a search looks in everything."""
        raise NotImplementedError

    def shown(self, all=False):
        return [{**r, "id": f"{self.key}/{r['id']}"} for r in self.rows(all)]

    # In rack_config.json, as most of them are.

    def state(self):
        return self.settings.config

    def restore(self, before, after, save=True):
        """Only what this change changed: something else may have been saved since."""
        for key in {*before, *after}:
            if before.get(key) != after.get(key):
                if key in before:
                    self.settings.config[key] = copy.deepcopy(before[key])
                else:
                    self.settings.config.pop(key, None)
        if save:
            self.settings.save()

    def put(self, id, name, value):
        raise NotImplementedError

    def press(self, id, name):
        """What to say about it, when it changes nothing here."""

    def folder(self, path):
        """(note, tone) of a folder. Quiet when it is there."""
        if not path:
            return "", ""
        seen = self.ui.known(("path", path), lambda: self.settings.validate_drive(path))
        return ("", "") if not isinstance(seen, tuple) or seen[0] else ("Not found on this computer now", "warning")


# ----- FastRack itself

class General(Page):
    key, title, icon = "general", "General", "\u2699"

    def state(self):
        return {**self.settings.config, "/light": self.hub.light}

    def restore(self, before, after, save=True):
        self.hub.setLight(before["/light"])
        super().restore({k: v for k, v in before.items() if k != "/light"}, {k: v for k, v in after.items() if k != "/light"}, save)
        self.hub.stayBehind()

    def rows(self, all):
        s = self.settings
        yield head("look", "Window")
        yield row("light", "Colours", [cell("light", "choice", "light" if self.hub.light else "dark", choices=[("dark", "Dark"), ("light", "Light")])], words="theme mode")
        if sys.platform == "win32":
            yield row("behind", "", [cell("on", "check", s.get_always_on_bottom(), called="Fullscreen stays behind other windows", hint="In fullscreen, stay behind other windows when clicked")],
                      words="always on bottom background")
        yield head("backup", "Profile backup", "Your invoices, projects, contacts and settings, copied once a day")
        root, why = self._root()
        note, tone = why, "warning"
        if root is not None:
            found = self.ui.known(("backup", str(root)), lambda: self._last(root))
            note, tone = (found, "") if isinstance(found, str) else ("", "")
        yield row("backup-on", "", [cell("on", "check", s.get_profile_backup_enabled(), called="Back up once a day")], words="daily automatic")
        yield row("backup-folder", "Folder", [cell("folder", "folder", s.get_profile_backup_folder(), 400, hint=str(root or ""), called="Backup folder")], hint="Empty: the usual place")
        yield row("backup-keep", "Keep", [cell("keep", "text", str(s.get_profile_backup_keep()), 60, unit="most recent backups of this computer", called="Backups to keep")])
        yield row("backup-now", "", buttons=[button("now", "Back up now"), button("open", "Open folder")], note=note or "", tone=tone, words="backup")

    def _root(self):
        return profile_backup.resolve_root(self.settings.get_profile_backup_folder(), self.settings.get_active_base())

    @staticmethod
    def _last(root):
        folder = profile_backup.machine_folder(root)
        found = profile_backup.snapshots(folder)
        if not found:
            return f"No backup yet in {folder}"
        return f"Last backup {profile_backup.created_at(found[-1]).astimezone():%Y-%m-%d %H:%M}, {len(found)} kept in {folder}"

    def put(self, id, name, value):
        s = self.settings
        if id == "light":
            self.hub.setLight(value == "light")
        elif id == "behind":
            s.set_always_on_bottom(bool(value))
            self.hub.stayBehind()
        else:
            now = {"on": s.get_profile_backup_enabled(), "folder": s.get_profile_backup_folder(), "keep": s.get_profile_backup_keep()}
            now[name] = number(value, 1, 365) if name == "keep" else value.strip() if name == "folder" else bool(value)
            s.set_profile_backup(now["on"], now["folder"], now["keep"])

    def press(self, id, name):
        root, why = self._root()
        if root is None:
            return why, "error"
        if name == "now":
            self.ui.run(lambda: profile_backup.back_up(root, self.settings.get_profile_backup_keep()), self._backed_up)
            return "Backing up\u2026", ""
        folder = profile_backup.machine_folder(root)
        there = next((f for f in (folder, root) if f.is_dir()), None)
        return open_path(str(there)) and "" if there else ("No backup made there yet", "")

    def _backed_up(self, made):
        self.ui.forget("backup")
        if isinstance(made, Exception):
            self.ui.say(f"Backup failed: {made}", "error")
            return
        left = f". Left out, unreadable: {', '.join(made.skipped)}" if made.skipped else ""
        self.ui.say(f"Backed up {made.files} files, {made.size / 1048576:.1f} MB{left}", "warning" if left else "good")


class Paths(Page):
    key, title, icon = "paths", "Paths", "\U0001f4c2"
    FOLDERS = (     # (id, name, hint, group)
        ("work_drive", "Active drive", "Where your projects are, by the letter it is mapped to", "Projects"),
        ("active_base", "Active folder", "The real folder behind the active drive, like D:\\_work\\Active", "Projects"),
        ("archive_base", "Archive folder", "Finished projects", "Projects"),
        ("mapped_software_path", "Software", "On the NAS, for the settings of programs, like P:\\Software", "Programs and devices"),
        ("mapped_hardware_path", "Hardware", "One folder per device: drivers, preferences, manuals. Empty: Hardware next to Software", "Programs and devices"),
        ("launchers_base_path", "Launchers", "Programs that need no installing", "Programs and devices"),
        ("boekhouding_base", "Bookkeeping", "Where invoices are filed. Empty: _LIBRARY\\Boekhouding in the active folder", "Business"))

    def rows(self, all):
        s, group = self.settings, ""
        for id, name, hint, of in self.FOLDERS:
            if of != group:
                group = of
                yield head(of, of)
            value = s.get_boekhouding_base_explicit() if id == "boekhouding_base" else getattr(s, f"get_{id}")()
            usual = str(s.get_boekhouding_base()) if id == "boekhouding_base" else ""
            note, tone = self.folder(value or usual)
            yield row(id, name, [cell("path", "folder", value, 400, hint=usual, called=name)], hint=hint, note=note, tone=tone,
                      words="path folder " + ("boekhouding invoices" if usual else "nas" if "mapped" in id else "base"))
        address, web = s.get_nas()
        yield head("nas", "NAS", "For its two buttons: on the Data page under NAS, and in Ctrl+K")
        yield row("nas-address", "Address", [cell("address", "text", address, 400, hint="\\\\NAS or 192.168.1.20", called="Address of the NAS")],
                  hint="Its name or IP address. Shows all its shared folders", words="nas synology network ip smb")
        yield row("nas-web", "Web interface", [cell("web", "text", web, 400, hint="http://192.168.1.20:5000", called="Web interface of the NAS")],
                  hint="Empty: port 5000 or 5001 at the address above", words="nas synology dsm browser quickconnect url")
        yield head("categories", "Folder of each category", "They follow from the folders above")
        for category in s.get_ordered_categories():
            yield row(f"category-{category}", category, note=f"{s.get_work_path(category)}   \u00b7   archive {s.get_archive_path(category)}".replace("\\", "/"), words="path folder archive")
        yield head("usual", "Start over")
        yield row("reset", "", buttons=[button("reset", "Restore defaults\u2026", does="the default paths and versions")], hint="Every path above and every software version, as FastRack ships them", words="reset default")

    def put(self, id, name, value):
        if id.startswith("nas-"):
            (shared_nas.split_address if name == "address" else shared_nas.web_address)(value)      # raises when it can't be one
            now = dict(zip(("address", "web"), self.settings.get_nas()))
            self.settings.set_nas(**{**now, name: value.strip()})
            return
        getattr(self.settings, f"set_{id}")(value.strip())

    def press(self, id, name):
        if self.hub.dialogs.ask("message", "Restore the defaults?", "Every path on this page and every software version goes back to what FastRack ships with.",
                                  buttons=("Restore defaults", "Cancel"), level="question") == 0:
            s, usual = self.settings, self.settings.DEFAULT_CONFIG
            s.set_work_drive(usual["drives"]["work"])
            s.set_active_base(usual["drives"]["active_base"])
            s.set_archive_base(usual["drives"]["archive_base"])
            s.set_mapped_software_path(usual["software_sync"]["mapped_software_path"])
            s.set_mapped_hardware_path("")
            s.set_launchers_base_path(usual["software_sync"]["launchers_base_path"])
            s.set_boekhouding_base(usual.get("business", {}).get("boekhouding_base", ""))
            s.set_nas("", "")
            s.set_software_defaults(**{name: usual.get("software_defaults", {}).get(name, "") for _group, names in Software.GROUPS for name in names})


class Drives(Page, DrivesSettingsMixin, EnvironmentSettingsMixin):
    key, title, icon = "drives", "Drives", "\U0001f4be"
    about = "Drive letters that stand for a folder"

    def __init__(self, ui):
        super().__init__(ui)
        self._drives_config_path = os.path.join(self._project_root(), "setup_config.json")
        self._drives_cfg = None

    def look(self, quiet):
        if not quiet:
            self._drives_cfg = None

    def state(self):
        if self._drives_cfg is None:
            self._drives_cfg = self._drives_load_config()
        return self._drives_cfg

    def restore(self, before, after, save=True):
        self._drives_cfg = copy.deepcopy(before)
        if save:
            self._keep()

    @property
    def mappings(self):
        return self.state().setdefault("drive_mappings", [])

    def rows(self, all):
        windows = sys.platform == "win32"
        yield head("list", "Drive letters", buttons=[button("add", "Add a drive", does="a new drive letter")], words="mapping subst",
                   hint="" if windows else "Only used on the Windows computer: here nothing gets a letter")
        for i, m in enumerate(self.mappings):
            target, letter = m.get("target_path") or "", m.get("drive_letter") or ""
            there = self.ui.known(("folder", target), lambda target=target: os.path.isdir(target)) if target and windows else None
            note = "Not saved yet: it needs a letter" if not letter and not target else "It needs a folder" if not target else "It needs a letter" if not letter else "Folder not found" if there is False else ""
            yield row(f"{i}", f"Drive {i + 1}", [cell("drive_letter", "text", letter, 50, hint="M:", called=f"letter {letter}"), cell("target_path", "folder", target, 180, hint="Its folder", called=f"folder of {letter}"),
                                                 cell("label", "text", m.get("label") or "", 90, hint="Name", called=f"name of {letter}"),
                                                 cell("description", "text", m.get("description") or "", 140, hint="What it is for", called=f"description of {letter}")],
                      [button("remove", "Remove", "Off this list. The folder stays", does=f"drive {letter} removed")], note=note, tone="warning")
        if not self.mappings:
            yield row("none", "", note="No drive letters yet")
        yield head("use", "Put them to use")
        yield row("run", "", buttons=[button("run", "Map the drives\u2026", "Gives these folders their letters on this computer", off=not windows)], words="subst",
                  hint="A change here counts after this, or after the next start of Windows with the startup apps" if windows else "Windows only")

    def put(self, id, name, value):
        self.mappings[int(id)][name] = value.strip()
        self._keep()

    def press(self, id, name):
        if name == "add":
            self.mappings.append(dict.fromkeys(("drive_letter", "target_path", "label", "description"), ""))
        elif name == "remove":
            self.mappings.pop(int(id))
            self._keep()
        else:
            self._run_environment_setup("drives")

    def _keep(self):
        """Write it, and what the startup launcher has to know of it. A line with nothing in it yet stays on the page only."""
        shown = self.mappings
        empty = [not (m.get("drive_letter") or "").strip() and not (m.get("target_path") or "").strip() for m in shown]
        self._drives_save_config()
        clean = iter(self._drives_cfg["drive_mappings"])
        self._drives_cfg["drive_mappings"] = [m if nothing else next(clean) for m, nothing in zip(shown, empty)]
        cfg, there = startup.load_config(), [m for m, nothing in zip(self.mappings, empty) if not nothing and m["drive_letter"][:1].isalpha()]
        cfg["wait_for_drives"] = list(dict.fromkeys(m["drive_letter"] for m in there))
        cfg["drive_mappings"] = [{"letter": m["drive_letter"], "target": m["target_path"]} for m in there if m["target_path"]]
        if Startup.readable():
            startup.save_config(cfg)
            for page in self.ui.pages:
                if isinstance(page, Startup):
                    page.read()


class Software(Page):
    key, title, icon = "software", "Software versions", "\U0001f4bb"
    about = "Filled in for new projects"
    GROUPS = (("3D", ("houdini", "blender", "freecad", "alibre", "slicer", "printer")), ("2D", ("affinity",)), ("FX", ("fusion", "after_effects")),
              ("Realtime", ("godot", "resolume", "touchdesigner", "python", "platform", "renderer", "resolution")), ("Audio", ("ableton", "reaper", "traktor")))
    NAMES = {"freecad": "FreeCAD", "touchdesigner": "TouchDesigner", "after_effects": "After Effects"}

    def rows(self, all):
        now = self.settings.get_software_defaults()
        for group, names in self.GROUPS:
            yield head(group, group)
            for name in names:
                called = self.NAMES.get(name, name.capitalize())
                yield row(name, called, [cell("version", "text", now.get(name, ""), 200, called=called)], words="version default software")

    def put(self, id, name, value):
        self.settings.set_software_defaults(**{id: value.strip()})


class Websites(Page):
    key, title, icon = "websites", "Websites", "\U0001f310"
    about = "Where Publish puts them online"
    PROTOCOLS = (("ftpes", "FTP, encrypted", "FTP over TLS (ftpes): what most hosts have"), ("sftp", "SFTP", "Over SSH, encrypted"), ("ftp", "Plain FTP", "Sends the password as it is"))
    USUAL_PORTS = {"ftpes": 21, "ftp": 21, "sftp": 22}

    def __init__(self, ui):
        super().__init__(ui)
        import PipelineScript_Web_PublishStatic as publish      # here, and not on the thread: tkqt.py swaps tkinter while it loads a window
        self._publish, self._config, self._open, self._why = publish, None, set(), ""
        self._read()

    def _read(self):
        """It looks through the Web folder: on a thread."""
        self.ui.run(self._publish.WebPublishConfig, self._came)

    def _came(self, config):
        failed = isinstance(config, Exception)
        self._config, self._why = None if failed else config, f"This can't be read: {config}" if failed else ""

    def look(self, quiet):
        if not quiet:
            self._read()

    def state(self):
        return self._config.config if self._config else {}

    def restore(self, before, after, save=True):
        self._config.config = copy.deepcopy(before)
        if save:
            self._write()

    def _write(self):
        if not self._config.save():
            raise OSError("web_publish_config.json can't be written")

    def _sites(self):
        return self.state().get("sites", {})

    def rows(self, all):
        yield head("sites", "Login and folder of each website", "The same as in Publish, for before the first time", words="ftp")
        if not self._sites():
            yield row("none", "", note=self._why or ("Looking in the Web folder\u2026" if self._config is None else "No website with a 03_Publish folder found in Web"), tone="warning" if self._why else "")
        logged = [k for k, site in self._sites().items() if (site.get("ftp") or {}).get("host")]
        for key, site in self._sites().items():
            ftp, is_open = site.get("ftp") or {}, key in self._open
            said = f"{ftp['host']}   \u00b7   {ftp.get('remote_path') or '/'}" if ftp.get("host") else "No login yet"
            name = site.get("label") or key
            yield row(f"{key}|", name, note=said, tone="" if ftp.get("host") else "warning", words="ftp login host website",
                      buttons=[button("fold", "Close" if is_open else "Change", "Its login and folders"), button("test", "Test login", "Does the server let FastRack in?", off=not (ftp.get("host") and ftp.get("username")))])
            if not is_open and not all:
                continue
            others = [self._sites()[k].get("label") or k for k in logged if k != key]
            protocol = ftp.get("protocol") or "ftp"
            yield row(f"{key}|host", "Server", [cell("host", "text", ftp.get("host", ""), 260, hint="ftp.example.com", called=f"server of {name}"), cell("port", "text", str(ftp.get("port", 21)), 60, unit="port", called=f"port of {name}")], words=f"ftp host {name}")
            yield row(f"{key}|protocol", "How", [cell("protocol", "choice", protocol, choices=self.PROTOCOLS, called=f"protocol of {name}")], words=f"ftp ftpes sftp protocol encrypted {name}",
                      note=self._publish.protocol_warning(protocol), tone="warning")
            yield row(f"{key}|login", "Login", [cell("username", "text", ftp.get("username", ""), 200, hint="Name", called=f"login of {name}"), cell("password", "secret", ftp.get("password", ""), 200, hint="Password", called=f"password of {name}")],
                      hint=f"The password is kept in {store_label()}", words=f"user password {name}")
            if others:
                yield row(f"{key}|copy", "Same login as", [cell("from", "pick", "", 200, choices=others, called=f"login of {name}")], hint="Copies server, name and password", words=f"copy paste {name}")
            yield row(f"{key}|remote", "Folder online", [cell("remote_path", "text", ftp.get("remote_path", "/"), 260, called=f"online folder of {name}")], words=f"remote path {name}",
                      hint="Publish makes this folder the same as the one below: what else is in it is deleted, except the folders of your other websites")
            yield row(f"{key}|export", "Folder here", [cell("export_dir", "folder", site.get("export_dir", ""), 400, called=f"local folder of {name}")], words=f"export local {name}")
            yield row(f"{key}|wiki", "", [cell("has_wiki", "check", bool(site.get("has_wiki")), called="It has a wiki")], words=f"dokuwiki {name}")
            if site.get("has_wiki"):
                yield row(f"{key}|wikis", "Wiki", [cell("wiki_local_dir", "folder", site.get("wiki_local_dir", ""), 300, hint="Its folder here", called=f"wiki folder of {name}"),
                                                   cell("wiki_remote_path", "text", site.get("wiki_remote_path", ""), 160, hint="Its folder online", called=f"online wiki of {name}")], words=f"dokuwiki {name}")
        if self._config:
            yield head("publish", "Publish")
            yield row("winscp", "WinSCP", [cell("path", "file", self.state().get("winscp_path", ""), 400, called="WinSCP", types=[("WinSCP", "winscp.com"), ("All files", "*.*")])], hint="The program that uploads. Empty: FastRack looks for it")
            yield row("keep", "Keep", [cell("keep", "text", str(self._config.get_max_backups()), 60, unit="backups of each website", called="Website backups to keep")], words="backup")

    def put(self, id, name, value):
        value = value.strip() if isinstance(value, str) and name != "password" else value
        if id == "winscp":
            self.state()["winscp_path"] = value
        elif id == "keep":
            self.state()["backup_max_per_project"] = number(value, 1, 999)
        else:
            key = id.rpartition("|")[0]
            site = self._sites()[key]
            ftp = site.setdefault("ftp", {})
            if name == "from":
                other = next(s for k, s in self._sites().items() if k != key and (s.get("label") or k) == value)
                ftp.update({k: other["ftp"].get(k, "") for k in ("protocol", "host", "port", "username", "password")})
            elif name == "port":
                ftp["port"] = number(value, 1, 65535)
            elif name == "protocol":
                if ftp.get("port", 21) == self.USUAL_PORTS.get(ftp.get("protocol") or "ftp"):
                    ftp["port"] = self.USUAL_PORTS[value]
                ftp["protocol"] = value
            elif name in ("host", "username", "password", "remote_path"):
                ftp[name] = value
            else:
                site[name] = value
        self._write()

    def press(self, id, name):
        key = id.rpartition("|")[0]
        if name == "fold":
            self._open ^= {key}
            return ""
        site, manager = self._sites()[key], self._publish.WinSCPManager(self._config)
        called, ftp = site.get("label") or key, dict(site.get("ftp") or {})

        def test():
            program = manager.find_winscp()
            if not program:
                raise RuntimeError("WinSCP is not found")
            return manager.execute_script(program, f"option batch abort\noption confirm off\n{manager._build_open_command(ftp)}\nls\nexit\n")

        def tested(code):
            if isinstance(code, Exception):
                self.ui.say(f"{called}: {code}", "error")
            else:
                self.ui.say(f"{called}: the login works" if code == 0 else f"{called}: the server doesn't let FastRack in. Check the server, login and password", "good" if code == 0 else "error")
        self.ui.run(test, tested)
        return f"Testing the login of {called}\u2026", ""


class Business(Page):
    """The webshop's file is the one of the order monitor (invoice_manager/wc_monitor.py); the keys are in the credential store."""
    key, title, icon = "business", "Business", "\U0001f4bc"
    about = "Webshop, bookkeeping folders and invoices"
    FIELDS = {"url": "", "consumer_key": "", "consumer_secret": "", "monitor_secret_key": ""}
    QUARTER = {"complete": ("There", ""), "incomplete": ("Only partly there", "warning"), "missing": ("Not there yet", "")}

    def __init__(self, ui):
        super().__init__(ui)
        self.look(False)

    def look(self, quiet):
        if quiet:
            return
        from invoice_manager import wc_monitor
        self._shop, self._why = {}, ""
        try:
            self._shop = wc_monitor.read_monitor_config() if wc_monitor.CONFIG_PATH.exists() else {}
        except (OSError, ValueError) as why:
            self._why = f"This can't be read, so nothing is changed: {why}"
        self.ui.forget("quarters", "office")

    def state(self):
        return {"shop": self._shop, "office": self.settings.get_soffice_path()}

    def restore(self, before, after, save=True):
        self._shop = copy.deepcopy(before["shop"])
        if save:
            if before["shop"] != after["shop"]:
                self._write()
            if before["office"] != after["office"]:
                self.settings.set_soffice_path(before["office"])
                self.ui.forget("office")

    def _write(self):
        from invoice_manager import wc_monitor
        wc_monitor.write_monitor_config(self._shop)
        self.hub.business.shop_changed(self._shop)

    @staticmethod
    def _session():
        from invoice_manager.core import config, debug_mode
        return debug_mode.DebugSession(config.DATA_DIR / "debug_session.json")

    def _books(self):
        """What the invoices are kept with: that of Business if it is open."""
        from invoice_manager.state import AppState
        return self.hub.business.state or AppState()

    def _base(self):
        from invoice_manager.core import config
        try:
            return config.load_config().resolve_boekhouding_base()
        except config.ConfigError:
            return Path(self.settings.get_boekhouding_base())

    def _quarters(self):
        """The four of this year, and the next one."""
        from invoice_manager.bookkeeping import QUARTERS, get_current_quarter
        today = datetime.date.today()
        return [(today.year, q) for q in QUARTERS] + ([(today.year + 1, QUARTERS[0])] if get_current_quarter(today) == QUARTERS[-1] else [])

    def rows(self, all):
        shop, words_ = self._shop.get("woocommerce", {}), "woocommerce webshop shop api orders"
        yield head("shop", "Webshop", "Its orders and their invoices, from WooCommerce", words=words_)
        if self._why:
            yield row("shop-why", "", note=self._why, tone="error")
        else:
            yield row("url", "Address", [cell("url", "text", shop.get("url", ""), 300, hint="https://", called="address of the webshop")], words=words_)
            yield row("key", "Key", [cell("consumer_key", "text", shop.get("consumer_key", ""), 300, called="key of the webshop")], words=f"consumer {words_}")
            yield row("secret", "Secret", [cell("consumer_secret", "secret", shop.get("consumer_secret", ""), 300, called="secret of the webshop")], words=f"consumer {words_}",
                      hint=f"WooCommerce > Settings > Advanced > REST API makes both. They are kept in {store_label()}")
            yield row("download", "Key for PDFs", [cell("monitor_secret_key", "secret", shop.get("monitor_secret_key", ""), 300, called="key for the PDFs")], words=f"monitor secret {words_}",
                      hint="Lets FastRack get the PDF of a webshop invoice")
            yield row("every", "Look every", [cell("poll_interval", "text", str(self._shop.get("monitoring", {}).get("poll_interval", 300)), 60, unit="seconds for new orders", called="how often it looks for orders")], words=f"poll interval {words_}")
            yield row("statuses", "Orders that are", [cell("order_statuses", "text", ", ".join(self._shop.get("filters", {}).get("order_statuses") or []), 300, hint="processing, completed", called="which orders")],
                      hint="As WooCommerce calls it, with commas", words=f"status {words_}")
        yield head("quarters", "Folders of each quarter", "For the invoices you get and send", words="bookkeeping boekhouding binnenkomend uitgaand")
        there = self.ui.known(("quarters",), self._read_quarters)
        failed = isinstance(there, Exception)
        for i, (year, quarter) in enumerate(self._quarters()):
            note, tone = ("", "") if there is None else (str(there), "warning") if failed else self.QUARTER[there[i]]
            yield row(f"quarter-{year}-{quarter}", f"{quarter} {year}", note=note, tone=tone, words="bookkeeping boekhouding quarter",
                      buttons=[button("make", "Make folders", off=not there or failed or there[i] == "complete"), button("open", "Open folder", off=not there or failed or there[i] == "missing")])
        session = self._session()
        left = [] if session.is_active() else self.ui.known(("tests",), self._left_over)
        left = left if isinstance(left, list) else []       # not known yet, or the drive is off
        yield head("test", "Test mode", "Try an invoice without using up its number", words="debug try")
        yield row("test-mode", "", words="debug try snapshot", tone="warning" if session.is_active() else "",
                  buttons=[button("off" if session.is_active() else "on", "Switch off\u2026" if session.is_active() else "Switch on")],
                  note=f"On since {session.started_at.replace('T', ' ')}, {len(session.created_pdfs)} test PDFs" if session.is_active() else "",
                  hint="What you make goes to the folder _DEBUG. New orders wait, and nothing changes in the live webshop. Switching it off puts all invoices and contacts back")
        if left:
            yield row("test-files", "", words="debug try", tone="warning", note=f"{len(left)} files of an earlier test are still in _DEBUG",
                      buttons=[button("show", "Open folder"), button("remove", f"To the {BIN}")], hint="They are no real invoices: those are in the folders of the quarters")
        yield head("invoices", "Invoices")
        office = self.ui.known(("office",), self._office)
        yield row("office", "LibreOffice", [cell("path", "file", self.settings.get_soffice_path(), 400, hint=office if isinstance(office, str) else "", called="LibreOffice", types=[("soffice", "soffice*"), ("All files", "*.*")])],
                  hint="Makes the PDFs. Empty: FastRack looks for it", note="Not found: no PDFs can be made" if office == "" else "", tone="warning", words="soffice pdf")
        yield row("numbers", "", buttons=[button("numbers", "Check the numbers", "Is no number missing or used twice?")], words="health check numbering gapless")
        yield row("files", "", buttons=[button("companies", "Open companies file", "Name, VAT number, address and account of each company"), button("templates", "Open templates", "How an invoice looks")],
                  hint="FastRack reads the companies file when it starts", words="config.json company iban vat address template")

    def _read_quarters(self):
        from invoice_manager.bookkeeping import quarter_status
        base = self._base()
        return [quarter_status(base, *one) for one in self._quarters()]

    def _left_over(self):
        from invoice_manager.core import debug_mode
        return debug_mode.files_in(debug_mode.debug_boekhouding_base(self._base()))

    @staticmethod
    def _office():
        from invoice_manager.core import config
        try:
            return str(config.load_config().resolve_soffice_path() or "")
        except config.ConfigError:
            return None

    def put(self, id, name, value):
        if name == "path":
            self.settings.set_soffice_path(value.strip())
            self.ui.forget("office")
            return
        if name in self.FIELDS:
            self._shop.setdefault("woocommerce", {}).setdefault("api_version", "wc/v3")
            self._shop["woocommerce"][name] = value.strip()
        elif name == "poll_interval":
            self._shop.setdefault("monitoring", {})[name] = number(value, 30, 3600)
        else:
            self._shop.setdefault("filters", {})[name] = [part.strip() for part in value.split(",") if part.strip()]
        self._write()

    def press(self, id, name):
        from invoice_manager.core import config
        try:
            if id.startswith("quarter-"):
                return self._quarter(*id.split("-")[1:], name)
            if id == "test-mode":
                return self._test_mode(name == "on")
            if id == "test-files":
                return self._test_files(name)
            if name == "numbers":
                found = self._books().registry.health_check()
                return ("; ".join(found), "warning") if found else ("Every number is there, once", "good")
            file = config.CONFIG_PATH if name == "companies" else config.load_config().resolve_templates_dir()
            return "" if open_path(str(file)) else (f"Not found: {file}", "warning")
        except config.ConfigError as why:
            return str(why).splitlines()[0], "error"

    def _quarter(self, year, quarter, name):
        from invoice_manager.bookkeeping import create_quarter_folders, quarter_dir
        base = self._base()
        if name == "open":
            return "" if open_path(str(quarter_dir(base, year, quarter))) else ("The folder isn't there", "warning")
        made, said = create_quarter_folders(base, year, quarter)
        self.ui.forget("quarters")
        return (f"Made {said}", "good") if made else (f"Not made: {said}", "error")

    def _test_files(self, name):
        from invoice_manager.core import debug_mode
        folder = debug_mode.debug_boekhouding_base(self._base())
        if name == "show":
            return "" if open_path(str(folder)) else ("The folder isn't there", "warning")
        failed = [] if debug_mode.is_on() else to_trash([str(p) for p in debug_mode.files_in(folder)])
        debug_mode.prune(folder)
        self.ui.forget("tests")
        return (f"Not moved: {failed[0][0]} ({failed[0][1]})", "error") if failed else (f"The test files are in the {BIN}", "good")

    def _test_mode(self, on):
        from invoice_manager.core import config, debug_mode
        books = self._books()
        session = books.debug_session
        if on:
            copy_ = config.DATA_DIR / f"invoices.sqlite.debug_{datetime.datetime.now():%Y%m%d_%H%M%S}.bak"
            try:
                debug_mode.enter(session, books.registry, copy_)
            except debug_mode.DebugSessionError as why:
                return str(why), "warning"
            said = "Test mode is on: what you make now is undone when you switch it off", "warning"
        else:
            real = debug_mode.real_changes(session, books.registry)
            if self.hub.dialogs.ask("message", "Switch off test mode?", f"All invoices and contacts go back to how they were on {session.started_at.replace('T', ' ')}, "
                                    f"and {len(debug_mode.test_files(session, books.registry))} test PDFs are deleted." + (f"\n\nThis is lost too, and is probably real:\n\n{real}" if real else ""), buttons=("Switch off", "Cancel"), level="warning") != 0:
                return ""
            report = debug_mode.perform_rollback(session, books.registry, self._base())
            wrong = [line.lstrip("\u26a0 ") for line in report.split("\n") if line.startswith("\u26a0")]
            said = (" ".join(wrong), "error") if wrong else ("Test mode is off, the invoices are as they were", "good")
        self.ui.forget("tests")
        return said


class Photo(Page):
    """What a category has for itself (category_settings.py)."""
    key, title, icon = "photo", "Photo", "\U0001f4f8"

    def rows(self, all):
        for field in CATEGORY_SETTINGS[self.key.upper()]:
            usual = str(field.default(self.settings)) if field.default else ""
            value = self.settings.get_category_setting(self.key, field.key)
            missing = value and self.ui.known(("file", value), lambda value=value: os.path.exists(value)) is False
            yield row(field.key, field.label, [cell("value", field.kind, value, 400, hint=usual, called=field.label, types=field.filetypes)], hint=field.help,
                      note="Not found on this computer now" if missing else "", tone="warning", words="photo template")

    def put(self, id, name, value):
        self.settings.set_category_setting(self.key, id, value.strip())


class Sidebar(Page, PipelineSettingsMixin):
    key, title, icon = "sidebar", "Sidebar", "\U0001f5c2\ufe0f"
    about = "Names, icons and order of the categories, and the folders of a new project"

    def state(self):
        return layouts.current_layout()

    def restore(self, before, after, save=True):
        if save:
            self._keep(before)

    def _keep(self, layout):
        layouts.save_layout(layout)
        self.hub.sidebarChanged()

    def rows(self, all):
        now = self.state()
        for section in now["sections"]:
            title = layouts.section_title(now, section["key"])
            other = next(k for k in layouts.SECTION_KEYS if k != section["key"])
            yield head(f"head-{section['key']}", title, "Business and the Data Manager always come last on the sidebar" if section["key"] == "operations" else "", words="pipeline")
            yield row(f"title-{section['key']}", "Title", [cell("title", "text", title, 200, called=f"title of {title}")], words="section name")
            for i, key in enumerate(section["items"]):
                name, color = layouts.item_value(now, key, "name"), layouts.item_value(now, key, "color")
                yield row(key, "", [cell("icon", "icon", layouts.item_value(now, key, "icon"), called=f"icon of {name}"), cell("name", "text", name, 150, called=f"name of {name}"),
                                    cell("color", "color", color, called=f"colour of {name}")],
                          [button("up", "\u25b2", "Move up", off=i == 0, does=f"{name} moved"), button("down", "\u25bc", "Move down", off=i == len(section["items"]) - 1, does=f"{name} moved"),
                           button("over", f"To {layouts.section_title(now, other)}", does=f"{name} moved"), button("remove", "Remove", "Off the sidebar. Its projects and tools stay", does=f"{name} removed"),
                           *([button("reset", "Restore", "Its own name, icon and colour again", does=f"{name} restored")] if key in now.get("items", {}) else [])], color=color, words=f"{key} category colour icon")
        if now["removed"]:
            yield head("removed", "Not on the sidebar")
            for key in now["removed"]:
                name = layouts.item_value(now, key, "name")
                yield row(f"removed-{key}", name, mark=layouts.item_value(now, key, "icon"), buttons=[button("back", "Put back", does=f"{name} put back")])
        yield head("all", "Start over")
        yield row("usual", "", buttons=[button("usual", "Restore defaults\u2026", does="the default sidebar")], hint="Names, icons, colours and order as FastRack ships them", words="reset default layout")
        yield head("templates", "Folders of a new project", "A text file each: a change counts for the next project", words="templates structure",
                   buttons=[button("new", "New template\u2026"), button("folder", "Open folder")])
        linked, seen = self._category_templates()
        for category, found in linked.items():
            for (icon, name), file in found:
                yield self._template(name, file, icon, CATEGORIES.get(category, {}).get("color", ""), category)
        for file in self._unlinked_templates(seen):
            yield self._template(file, file, "", "", "", note="Not used by a kind of project yet")

    def _template(self, name, file, icon, color, category, note=""):
        count = self._template_folder_count(file)
        return row(f"template-{file}", name, mark=icon or "\U0001f4c2", color=color, buttons=[button("edit", "Edit", f"Opens {file}")], words=f"templates structure folders {category} {file}",
                   note=note or " \u00b7 ".join(filter(None, (category, f"{count} folders" if count else ""))), tone="warning" if note else "")

    def put(self, id, name, value):
        now = self.state()
        self._keep(layouts.set_section_title(now, id.partition("-")[2], value) if name == "title" else layouts.set_item_field(now, id, name, value))

    def press(self, id, name):
        now = self.state()
        if name == "edit":
            self._open_template_file(id.partition("-")[2])
        elif name == "new":
            self._new_template()
        elif name == "folder":
            self._open_templates_dir()
        elif name == "usual":
            if self.hub.dialogs.ask("message", "Restore the sidebar?", "Your own names, icons, colours and order of the categories are lost. The folders of new projects stay as they are.",
                                    buttons=("Restore defaults", "Cancel"), level="question") == 0:
                self._keep(layouts.default_layout())
        elif name == "remove" and sum(len(s["items"]) for s in now["sections"]) <= 1:
            return "The last one stays", "warning"
        else:
            other = next((k for k in layouts.SECTION_KEYS if id not in layouts.section_items(now, k)), "")
            self._keep({"up": lambda: layouts.move_item(now, id, -1), "down": lambda: layouts.move_item(now, id, 1), "over": lambda: layouts.move_to_section(now, id, other),
                        "remove": lambda: layouts.remove_item(now, id), "reset": lambda: layouts.reset_item(now, id),
                        "back": lambda: layouts.restore_item(now, id.partition("-")[2])}[name]())


class Startup(Page, StartupSettingsMixin):
    key, title, icon = "startup", "Startup apps", "\U0001f680"
    about = "Programs that open with Windows, each on its own screen and desktop"

    def __init__(self, ui):
        super().__init__(ui)
        self._sam, self._startup_monitors, self._changed = startup, [], False
        if self.there():
            self._startup_monitors = startup.detect_monitors()
        self.read()

    def there(self):
        return sys.platform == "win32"      # about Windows' own start; elsewhere there is nothing to set

    @staticmethod
    def readable():
        """load_config() gives the defaults for a damaged file: writing those would lose what is in it."""
        try:
            return not startup.config_path().exists() or isinstance(json.loads(startup.config_path().read_text(encoding="utf-8")), dict)
        except (OSError, ValueError):
            return False

    def read(self):
        self._startup_cfg = startup.load_config()

    def look(self, quiet):
        if not quiet:
            self._startup_monitors = startup.detect_monitors()
            self.read()
        elif time.time() < self.ui.console_until:
            self.ui.forget("startup", "apps")

    def leave(self):
        if self._changed:
            startup.start_reopen_watch()        # one that runs starts again by itself, with what changed

    def state(self):
        return self._startup_cfg

    def restore(self, before, after, save=True):
        self._startup_cfg = copy.deepcopy(before)
        if save:
            self._keep()

    def _keep(self):
        if not self.readable():
            raise OSError(f"{startup.config_path()} is damaged")
        self._startup_renumber_orders()
        startup.save_config(self._startup_cfg)
        self._changed = True

    def rows(self, all):
        c = self._startup_cfg
        yield head("start", "When Windows starts")
        if not self.readable():
            yield row("broken", "", note=f"{startup.config_path()} is damaged, so nothing is saved here", tone="error")
        task = self.ui.known(("startup", "task"), startup.is_task_installed)
        yield row("on", "", [cell("enabled", "check", bool(c.get("enabled")), called="Open the apps below")], words="enable launcher autostart logon",
                  note="Windows doesn't start it yet: add it to Windows" if c.get("enabled") and task is False else "", tone="warning")
        yield row("task", "", words="scheduled task logon", buttons=[button("task", "Take it out of Windows\u2026" if task is True else "Add it to Windows", "The scheduled task that starts them when you log on", off=not isinstance(task, bool)),
                                                                     button("test", "Try it now", "Opens them now, in a window that says what it does"), button("arrange", "Put windows in place", "Moves the apps that are open to their own screen and desktop")])
        yield row("wait", "Wait for a window", [cell("min_window_wait_ms", "text", str(c.get("timing", {}).get("min_window_wait_ms", 30000)), 70, unit="ms at most", called="Wait for a window")], hint="It is put in place as soon as it is there")
        yield row("land", "You stay on", [cell("final_desktop", "pick", f"Desktop {c.get('final_desktop', 1)}", 120, choices=[f"Desktop {n}" for n in self._STARTUP_DESKTOP_CHOICES], called="Desktop you stay on")], words="landing")
        yield row("display", "Screen that is off", [cell("display_watch_minutes", "text", str(c.get("display_watch_minutes", 45)), 60, unit="minutes to wait for it", called="Wait for a screen")], hint="Its apps move there once it is on. 0: don't wait", words="monitor display")
        yield row("again", "", [cell("reopen_watch", "check", bool(c.get("reopen_watch", True)), called="An app that you open again goes back to its place")], words="reopen")
        screens = self._startup_monitors
        known = self.ui.known(("apps", "list"), self.ui.programs)
        there = [app.name + ("" if path else "  (not installed)") for app, path, _in in known] if isinstance(known, list) else []
        yield head("apps", "Apps, in the order they open", "   ".join(f"Monitor {m['index']}: {m['width']} \u00d7 {m['height']}{', the main one' if m['primary'] else ''}" for m in screens))
        for i, app in enumerate(c.get("apps", [])):
            name, path = app.get("label") or "(no name)", app.get("resolved_path") or app.get("custom_path") or ""
            missing = not path or self.ui.known(("file", path), lambda path=path: os.path.isfile(path)) is False
            screen = int(app.get("monitor") or 1)
            yield row(f"{i}", name, [cell("enabled", "check", bool(app.get("enabled", True))),
                                     cell("monitor", "pick", f"Monitor {screen}", 110, choices=[f"Monitor {n + 1}" for n in range(max(len(screens), screen, 1))], called=f"monitor of {name}"),
                                     cell("virtual_desktop", "pick", f"Desktop {app.get('virtual_desktop') or 1}", 110, choices=[f"Desktop {n}" for n in self._STARTUP_DESKTOP_CHOICES], called=f"desktop of {name}"),
                                     cell("position", "pick", str(app.get("position") or "maximize"), 110, choices=self._STARTUP_POSITIONS, called=f"window of {name}"),
                                     cell("window_timeout_ms", "text", str(app.get("window_timeout_ms") or 5000), 60, unit="ms", called=f"wait for {name}")],
                      [button("up", "\u25b2", "Opens earlier", off=i == 0, does=f"{name} moved"), button("down", "\u25bc", "Opens later", off=i == len(c["apps"]) - 1, does=f"{name} moved"),
                       button("remove", "Remove", "Off this list. The program stays", does=f"{name} removed")], note="Not found on this computer" if missing else "", tone="warning")
        yield row("add", "Add", [cell("app", "pick", "", 240, choices=there, called="an app")], [button("browse", "Another program\u2026", does="an app"), button("import", "From the old Startup folder\u2026", "Makes apps of the shortcuts in its folders Desktop1, Desktop2\u2026", does="the old shortcuts")], words="app")
        needs = self.ui.known(("startup", "needs"), startup.check_dependencies)
        yield head("needs", "What it needs", words="dependencies")
        for need in needs if isinstance(needs, list) else []:
            install = need.get("install_label") and need.get("install_action")
            yield row(f"need-{need['name']}", need["name"], buttons=[button("install", need["install_label"])] if install else [], mark="\u2713" if need["ok"] else "!",
                      note=need.get("detail", ""), tone="" if need["ok"] else "error" if need["required"] else "warning")

    def put(self, id, name, value):
        c = self._startup_cfg
        if id == "add":
            app = value.removesuffix("  (not installed)")
            c.setdefault("apps", []).append(startup.new_app_entry(label=app, workstation_name=app, resolved_path=startup.resolve_workstation_app(app) or ""))
        elif id == "wait":
            c.setdefault("timing", {})[name] = number(value, 1000, 120000)
        elif id == "land":
            c[name] = int(value.split()[-1])
        elif id == "display":
            c[name] = number(value, 0, 55)
        elif id in ("on", "again"):
            c[name] = bool(value)
        else:
            c["apps"][int(id)][name] = (int(value.split()[-1]) if name in ("monitor", "virtual_desktop") else number(value, 500, 30000) if name == "window_timeout_ms"
                                        else bool(value) if name == "enabled" else value)
        self._keep()

    def press(self, id, name):
        if name == "task":
            self._startup_toggle_task()
        elif name in ("test", "arrange"):
            startup.save_config(self._startup_cfg)
            ok, detail = startup.run_launcher_now() if name == "test" else startup.arrange_windows_now()
            return (detail, "" if ok else "error")
        elif name == "install":
            need = next(n for n in self.ui.known(("startup", "needs"), startup.check_dependencies) if n["name"] == id.partition("-")[2])
            ok, detail = startup.run_install_action(need["install_action"])
            self.ui.console_until = time.time() + MANY
            return (detail, "" if ok else "error")
        else:
            before = copy.deepcopy(self._startup_cfg)
            {"up": lambda: self._startup_move(int(id), -1), "down": lambda: self._startup_move(int(id), 1), "remove": lambda: self._startup_remove(int(id)),
             "browse": self._startup_browse_custom, "import": self._startup_import_legacy}[name]()
            if self._startup_cfg != before:
                self._keep()

    # What the old window's class draws, this page draws by itself.

    def _startup_render_list(self):
        pass

    def _startup_update_task_button(self):
        self.ui.forget("startup")

    def _startup_import_dialog(self, root, found):
        desks = {}
        for app in found:
            desks.setdefault(int(app.get("virtual_desktop") or 1), []).append(app.get("label") or "(no name)")
        said = "\n".join(f"Desktop {n}: {', '.join(names)}" for n, names in sorted(desks.items()))
        answer = self.hub.dialogs.ask("message", f"{len(found)} shortcuts found", f"In {root}\n\n{said}", buttons=("Add them", "Replace the list", "Cancel"), level="question")
        return {0: "append", 1: "replace"}.get(answer)


class Programs(Page, WorkstationSettingsMixin, EnvironmentSettingsMixin):
    key, title, icon = "programs", "Workstation apps", "\U0001f9f0"
    about = "What a computer of yours should have"

    def __init__(self, ui):
        super().__init__(ui)
        self._wa = workstation_apps

    def look(self, quiet):
        if quiet and time.time() < self.ui.console_until:
            self.ui.forget("apps")

    def rows(self, all):
        found = self.ui.known(("apps", "list"), self.ui.programs)
        if not isinstance(found, list):
            yield row("none", "", note=f"This can't be read: {found}" if found else "Looking what is installed\u2026", tone="error" if found else "")
            return
        missing = sum(not installed for _app, _path, installed in found)
        yield head("list", f"{len(found) - missing} of {len(found)} installed", words="programs", buttons=[button("missing", "Install what is missing\u2026", "In a console, where you choose", off=not missing)])
        installed = {id(app): there for app, _path, there in found}
        for category, apps in workstation_apps.apps_by_category([app for app, _path, _in in found]).items():
            yield head(f"of-{category}", category)
            for app in apps:
                there = installed.get(id(app), False)
                yield row(f"{category}|{app.name}", app.name, mark="\u2713" if there else "\u2212", note=app.why if there else f"Not installed. {app.why}", words="program install",
                          buttons=[*([button("install", "Install")] if not there and app.effective_method() == workstation_apps.WINGET else []), *([button("page", "Download page")] if app.url and not there else [])])

    def press(self, id, name):
        if name == "missing":
            self._apps_install_missing_console()
        else:
            app = next(app for app, _path, _in in self.ui.known(("apps", "list"), self.ui.programs) if app.name == id.partition("|")[2])
            if name == "page":
                workstation_apps.open_download_page(app)
                return
            self._apps_install_one(app)
        self.ui.console_until = time.time() + MANY


class Setup(Page, EnvironmentSettingsMixin):
    key, title, icon = "setup", "Setup", "\U0001f527"
    about = "What a new computer needs once"
    STEPS = {"folders": ("Folders", "Active, archive and a folder per category"), "drives": ("Drives", "The drive letters, now and after a restart"), "synology": ("Synology Drive", "Is it installed, and what does it sync"),
             "config": ("Settings file", "FastRack's own, from setup_config.json"), "startup": ("Startup apps", "The launcher, and its place in Windows")}
    MARKS = {DONE: ("\u2713", ""), TODO: ("!", "warning"), SKIPPED: ("\u2212", "")}

    def look(self, quiet):
        if quiet and time.time() < max(self.ui.console_until, getattr(self, "_env_refresh_until", 0)):
            self.ui.forget("setup")

    def rows(self, all):
        now = self.ui.known(("setup", "steps"), lambda: check_environment(self._project_root(), settings=self.settings))
        now = now if isinstance(now, dict) else {}
        yield head("steps", "This computer", words="environment", buttons=[button("all", "Set up everything\u2026", "In a console, where you answer its questions")])
        for step in STEPS:
            name, what = self.STEPS[step]
            status = now.get(step)
            mark, tone = self.MARKS.get(status.state, ("?", "")) if status else ("\u2026", "")
            yield row(step, name, mark=mark, note=status.detail or "Done" if status else "Looking\u2026", tone=tone, hint=what, buttons=[button("step", "Set up\u2026", off=bool(status) and status.state == SKIPPED)], words="environment setup")
        yield head("fastrack", "FastRack")
        yield row("packages", "Python packages", buttons=[button("packages", "Install\u2026", "In a console, where you answer its questions")], hint="What FastRack is made with", words="install dependencies pip")
        yield row("shortcut", "Shortcut", buttons=[button("shortcut", "Make it", off=sys.platform not in ("win32", "darwin"))], hint="Fastrack.app, for the Dock" if self.hub.mac else "Fastrack.lnk, for the taskbar", words="create shortcut")

    def press(self, id, name):
        if name == "packages":
            self._install_dependencies()
        elif name == "shortcut":
            self._create_shortcut()
        else:
            self._run_environment_setup("all" if name == "all" else id)
