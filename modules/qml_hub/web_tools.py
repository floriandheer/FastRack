"""The pages of the tools for websites (frames.py). Publish needs no page: one click on it is all, and the bar shows how it goes."""
import os
from pathlib import Path

import backup_manager as storage
import PipelineScript_Web_DevBackup as wordpress
import PipelineScript_Web_LaragonWorkspace as laragon
import web_backups
from shared_job import many
from shared_open_path import open_path

from .frames import Found, Frame, frame_for, option, row, size

BACKUP = ("out", "Back up", "Make a backup now")


def saved(stamp, path, name):
    """The row of a backup."""
    info = path.stat()
    away = getattr(info, "st_file_attributes", 0) & 0x1000
    return row(str(path), f"{stamp:%Y-%m-%d  %H:%M}", name + (", online only: it is downloaded first" if away else ""), size(info.st_size))


@frame_for("PipelineScript_Web_Backups")
class WebsiteBackups(Frame):
    """The backups of one website: its files here, and what was published."""
    SIDES = (BACKUP, ("in", "Restore a copy", "Unpack a backup in a new folder: nothing gets replaced"))
    KINDS = {"dev": "The site", "pub": "What was published"}
    OWN = (option("into", "folder", "In this folder", "The copy gets a folder of its own there"),)

    def begin(self):
        return {"side": "out", "into": str(Path.home() / "Downloads")}

    def options_(self):
        return self.OWN if self.values["side"] == "in" else ()

    @property
    def ONE(self):
        return self.values["side"] == "in"

    def settled(self):
        return f"Restores in a new folder in {self.values['into']}" if self.values["side"] == "in" else "Every backup is checked. The oldest ones make room for new ones"

    def look(self, values):
        folder = web_backups.collection(self.project)
        there = {kind: storage.history(folder, kind) for kind in self.KINDS}
        if values["side"] == "in":
            rows = [saved(stamp, path, self.KINDS[kind]) for stamp, path, kind in sorted(((*entry, kind) for kind in there for entry in there[kind]), reverse=True)]
            for r in rows[1:]:
                r["on"] = False
            return Found(rows, empty="This website has no backups yet.", facts={"folder": str(folder)})
        if self.project["status"] != "active":
            return Found(empty="This project is in the archive. Its backups are still there: choose Restore a copy.")
        return Found([row(kind, name, f"last backup {there[kind][0][0]:%Y-%m-%d %H:%M}" if there[kind] else "no backup yet", many(len(there[kind]), "backup"))
                      for kind, name in self.KINDS.items()], facts={"folder": str(folder)})

    def verb(self, chosen):
        if not chosen:
            return ""
        return "Restore as a copy" if self.values["side"] == "in" else "Back up both" if chosen == 2 else f"Back up {self.KINDS[self.chosen[0]].lower()}" if self.chosen else "Back up"

    def idle(self):
        return "Restore as a copy" if self.values["side"] == "in" else "Back up"

    def also_(self):
        folder = self.found.facts.get("folder", "")
        return (*([("check", "Check it", "Reads the whole backup, to see that nothing in it is damaged")] if self.values["side"] == "in" and self.chosen else []),
                *([("folder", "Open folder", folder)] if os.path.isdir(folder) else []))

    def press(self, key):
        if key == "check":
            self.launch({"check": self.chosen[0]})
        else:
            open_path(self.found.facts["folder"])

    def order(self, chosen):
        return {"restore": chosen[0], "into": self.values["into"]} if self.values["side"] == "in" else {"create": chosen}


@frame_for("PipelineScript_Web_DevBackup")
class WordPressBackup(Frame):
    """WordPress sites with their database, and the settings of Laragon."""
    SIDES = (BACKUP, ("in", "Restore", "Put a backup back: it replaces what is there now"))
    MORE = "Its own window: where Laragon and the backups are, and how many are kept"
    LARAGON = "The settings of Laragon"

    def begin(self):
        return {"side": "out"}

    @property
    def ONE(self):
        return self.values["side"] == "in"

    def settled(self):
        config = wordpress.DevBackupConfig()
        return f"Sites from {config.get_www_path()}  \u00b7  keeps the last {config.get_max_per_site()} backups of each"

    def look(self, values):
        config = wordpress.DevBackupConfig()
        www, mine = config.get_www_path(), os.path.basename(os.path.normpath(self.folder)).casefold()
        if not os.path.isdir(www):
            return Found(empty=f"There is no folder {www}. Say where Laragon is with More\u2026, Settings.", warn=True)
        rows, sites, unsure = [], {}, []
        for site in wordpress.SiteDiscovery.discover(www):
            try:
                there = storage.history(config.get_site_backup_dir(site.name), "dev")
            except Exception as why:        # its folder isn't the one the project has
                there = []
                unsure.append(f"{site.name}: {why}")
            here = site.name.casefold() == mine
            if values["side"] == "out":
                rows.append((not here, row(site.name, site.name, f"last backup {there[0][0]:%Y-%m-%d %H:%M}" if there else "no backup yet",
                                           many(len(there), "backup"), site.path, on=here)))
            elif here:
                rows += [(False, saved(stamp, path, f"{site.name}, with its database")) for stamp, path in there]
                sites.update({str(path): [site.name, site.path, site.db_name] for _stamp, path in there})
        kept = storage.history(config.get_env_backup_dir(), "env")
        if values["side"] == "out":
            if any(os.path.isdir(os.path.join(config.get_laragon_path(), name)) for name in ("etc", "usr")):
                rows.append((True, row("", self.LARAGON, f"last backup {kept[0][0]:%Y-%m-%d %H:%M}" if kept else "no backup yet", many(len(kept), "backup"), on=False)))
        else:
            rows += [(True, saved(stamp, path, self.LARAGON)) for stamp, path in kept]
        rows = [r for _last, r in sorted(rows, key=lambda pair: pair[0])]
        if values["side"] == "in":
            for i, r in enumerate(rows):
                r["on"] = i == 0 and r["key"] in sites      # never Laragon by itself
        return Found(rows, ". ".join(unsure), "There are no WordPress sites in Laragon." if values["side"] == "out" else "This site has no backups yet.",
                     warn=bool(unsure), facts={"sites": sites, "laragon": config.get_laragon_path()})

    def _site(self, chosen):
        return self.found.facts["sites"].get(chosen[0], ["", "", ""])

    def ask(self, chosen):
        if self.values["side"] == "out":
            return None
        name, path, database = self._site(chosen)
        when = next(r["name"] for r in self.found.rows if r["key"] == chosen[0])
        if name:
            return f"Restore {name}?", (f"The backup of {when} replaces the files in\n{path}\nand everything in the database {database}. This can't be undone.\n\n"
                                        "Make a backup first if you may want to go back to how it is now.\n\nGo on?")
        return "Restore the settings of Laragon?", (f"The backup of {when} replaces the files in etc and usr of\n{self.found.facts['laragon']}\nThis can't be undone.\n\n"
                                                    "Stop Laragon first. Go on?")

    def verb(self, chosen):
        if not chosen:
            return ""
        one = self.chosen[0] if self.chosen else ""
        if self.values["side"] == "in":
            return f"Restore {self._site([one])[0] or 'Laragon'}"
        return f"Back up {one or 'Laragon'}" if chosen == 1 else f"Back up {chosen}"

    def idle(self):
        return "Restore" if self.values["side"] == "in" else "Back up"

    def order(self, chosen):
        if self.values["side"] == "in":
            return {"restore": chosen[0], "site": self._site(chosen)[0]}
        return {"sites": [name for name in chosen if name], "environment": "" in chosen}


@frame_for("PipelineScript_Web_LaragonWorkspace")
class LaragonWorkspace(Frame):
    """The sites in Laragon that are really in a project's folder on the work drive: Laragon only has a link to them."""
    SIDES = (("link", "Move and link", "A site that is only in Laragon moves to the work drive, and Laragon gets a link to it"),
             ("new", "Link again", "On a new computer: the sites are on the work drive already, and Laragon gets its links back"))
    MORE = "Its own window: to choose the folder of one site yourself"
    WWW = option("www", "folder", "Laragon's sites")
    PLACE = option("place", "choice", "Goes to", choices=(("business", "Web", "Work for others"), ("personal", "Web, _Personal", "Your own sites")))

    def begin(self):
        return {"side": "link", "www": laragon.LaragonConfig().get_www_path(), "place": "business"}

    def options_(self):
        return (self.WWW, self.PLACE) if self.values["side"] == "link" else (self.WWW,)

    def keep(self, name):
        if name == "www":
            laragon.LaragonConfig().set_www_path(self.values["www"])

    def settled(self):
        return f"Sites in {self.values['www']}"

    def look(self, values):
        www, tool = values["www"], laragon.JunctionManager
        if not os.path.isdir(www):
            return Found(empty=f"There is no folder {www}. Choose where Laragon has its sites in the settings above.", warn=True)
        known, there = laragon.LaragonConfig().get_projects(), {p["name"]: p for p in tool.scan_www(www)}
        linked = [p for p in there.values() if p["status"] == "junction"]
        wrong = [p["name"] for p in linked if not tool.verify_junction(p["path"], known.get(p["name"], {}).get("target") or p["target"])[0]]
        # A link to a folder that is gone is not a folder any more, so scan_www() doesn't see it.
        wrong += [name for name in known if name not in there and os.path.lexists(os.path.join(www, name))]
        says = f"{many(len(wrong), 'link')} not right: {', '.join(wrong)}. Is the work drive connected?" if wrong else f"{many(len(linked), 'site')} linked, all fine" if linked else ""
        rows, links = [], {}
        if values["side"] == "link":
            for name, p in there.items():
                if p["status"] != "junction":
                    category = "personal" if name in laragon.PERSONAL_SITES else values["place"]
                    links[name] = {"name": name, "target": tool.compute_target_path(name, category), "category": category}
                    target = links[name]["target"]
                    rows.append(row(name, name, f"{target} is there already, so it can't move" if os.path.exists(target) else f"goes to {target}", path=p["path"]))
        else:
            for name, saved_ in known.items():
                if saved_.get("target") and name not in there and name not in wrong:
                    ready = os.path.isdir(saved_["target"])
                    links[name] = {"name": name, "target": saved_["target"]}
                    rows.append(row(name, name, saved_["target"] if ready else f"{saved_['target']} is not there", path=saved_["target"] if ready else "", on=ready))
        empty = says or ("There are no sites in Laragon yet." if values["side"] == "link" else "No site was linked before.")
        return Found(rows, says, empty, warn=bool(wrong), off=values["side"] == "link", facts={"links": links})

    def verb(self, chosen):
        return f"{'Move' if self.values['side'] == 'link' else 'Link'} {many(chosen, 'site')}" if chosen else ""

    def order(self, chosen):
        return {"links": [self.found.facts["links"][name] for name in chosen]}
