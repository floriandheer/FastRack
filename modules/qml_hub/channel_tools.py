"""The pages of Channels (frames.py): where finished work leaves its project, for a website or to post."""
import os
import webbrowser

import shared_channels as ch
from shared_job import many
from shared_open_path import open_path
from shared_project_db import ProjectDatabase

from .frames import Found, Frame, frame_for, option, row

ALL = option("all", "check", "Also projects with nothing to publish yet")
POSTED = option("all", "check", "Also what is posted already")


@frame_for("PipelineScript_Business_Channels")
class Channel(Frame):
    """One channel: its script_args say which. A website gets a link to a project's folder, a post gets a mark."""
    FIND = True
    SAYS = {ch.NOT_READY: "", ch.READY: "not on the site yet", ch.LINKED: "on the site", ch.BROKEN: "its link is broken"}

    def begin(self):
        self.channel = self.script["script_args"][-1]
        self.spec = ch.CHANNELS[self.channel]
        return {"all": False}

    def options_(self):
        return (ALL if self.spec["site"] else POSTED,)

    def settled(self):
        folder = self.spec["source"].replace("/", os.sep)
        if not self.spec["site"]:
            return f"The images that Edit in Affinity made, in {folder} of each project"
        return f"Links {folder} of a project into the {self.spec['site']} site on this computer: no copy, and the live site stays as it is"

    def look(self, values):
        projects = {p["id"]: p for p in ProjectDatabase().get_all_projects("all")}
        items = {i.project["id"]: i for i in ch.queue(self.channel, list(projects.values()), include_not_ready=True)}
        mine = self.project["id"] if self.project else ""
        if mine:                        # the project it was opened from comes first
            items = {**({mine: items[mine]} if mine in items else {}), **items}
        return (self._site if self.spec["site"] else self._posts)(values, items, mine)

    def _site(self, values, items, mine):
        site, root = self.spec["site"], ch.site_root(self.spec["site"])
        if root is None:
            return Found(empty=f"The {site} site isn't on this computer: there is no WordPress in Web, _Personal, {site}, 02_Development.", warn=True)
        rows = [row(pid, i.name, self.SAYS[i.state] or i.summary(), many(len(i.files), "file") if i.files else "", str(i.source or i.folder or ""), on=pid == mine and i.state in (ch.READY, ch.BROKEN))
                for pid, i in items.items() if i.state != ch.NOT_READY or values["all"] or pid == mine]
        helper, waiting = ch.helper_state(root), self._waiting()
        says = [f"{many(waiting, 'recording')} not in a DJ project yet"] if waiting else []
        if helper != "installed":
            says.append("The site needs FastRack's helper to show the files in its Media Library" if helper == "missing" else "The site has an old version of FastRack's helper")
        return Found(rows, ". ".join(says), f"No project has something in its {self.spec['source'].split('/')[-1]} folder yet.", warn=bool(says),
                     facts={"state": {pid: i.state for pid, i in items.items()}, "helper": helper, "waiting": waiting,
                            "folder": {pid: str(i.folder) for pid, i in items.items() if i.folder and not i.source}})

    def _waiting(self):
        if self.channel != "hyphenv":
            return 0
        import shared_recordings as recordings
        from rack_settings import get_rack_settings
        rec = recordings.rec_folder(get_rack_settings().get_work_path("Audio"))
        return len(recordings.list_recordings(rec)) if rec else 0

    def _posts(self, values, items, mine):
        rows, posted, there = [], [], {}
        for pid, i in items.items():
            for name in i.files:
                key, done = f"{pid}/{name}", name in i.posted
                there[key] = [pid, name]
                if done:
                    posted.append(key)
                if not done or values["all"]:
                    rows.append(row(key, name, i.name, "posted" if done else "", str(i.source / name), on=pid == mine and not done))
        return Found(rows, empty="Everything is posted." if posted else "There is nothing to post. Edit in Affinity makes the images of a photo project.",
                     facts={"posted": posted, "files": there})

    def _those(self, chosen, *states):
        """The chosen projects that are in one of these states."""
        return [pid for pid in chosen if self.found.facts["state"][pid] in states]

    def verb(self, chosen):
        if not self.spec["site"]:
            n = len([key for key in self.chosen if key not in self.found.facts["posted"]]) if chosen else 0
            return f"Mark {n} as posted" if n else ""
        n = len(self._those(self.chosen, ch.READY, ch.BROKEN)) if chosen else 0
        return f"Publish {many(n, 'project')}" if n else ""

    def idle(self):
        return "Publish" if self.spec["site"] else "Mark as posted"

    def also_(self):
        facts, chosen = self.found.facts, self.chosen
        if not facts:
            return ()
        if not self.spec["site"]:
            return (("unmark", "Not posted yet", "Takes the mark off again"),) if any(key in facts["posted"] for key in chosen) else ()
        return (*([("off", "Take off the site", "Only the link goes: the files stay in the project")] if self._those(chosen, ch.LINKED, ch.BROKEN) else []),
                *([("make", "Make its folder", "The folder for what you want to publish")] if len(chosen) == 1 and chosen[0] in facts["folder"] else []),
                *([("import", "Import Recording", "Puts the new recordings in DJ projects")] if facts["waiting"] else []),
                *([("helper", "Update the helper" if facts["helper"] == "outdated" else "Install the helper", "A small WordPress plugin: it shows these files in the Media Library, "
                    "and never copies or deletes them")] if facts["helper"] != "installed" else [("media", "Media Library", "Opens it in the browser, with the new files")]))

    def press(self, key):
        from tkinter import messagebox
        facts, chosen = self.found.facts, self.chosen
        if key == "unmark":
            self.launch({"channel": self.channel, "posted": False, "files": [facts["files"][k] for k in chosen if k in facts["posted"]]})
        elif key == "off":
            those = self._those(chosen, ch.LINKED, ch.BROKEN)
            if messagebox.askyesno(f"Take {many(len(those), 'project')} off the site?",
                                   "Only the link goes, the files stay in the project. Pages of the site that use these files will miss them.\n\nGo on?", icon="warning", default="no"):
                self.launch({"channel": self.channel, "off": those})
        elif key == "helper":
            self.launch({"channel": self.channel, "helper": True})
        elif key == "make":
            path = ch.source_path_for(self.channel, ch.Path(facts["folder"][chosen[0]]))
            path.mkdir(parents=True, exist_ok=True)
            open_path(str(path))
            self.refresh()
        elif key == "import":
            self._frames.open(("AUDIO", "DJ", "import_recording"))
        else:
            webbrowser.open(f"{ch.site_url(self.spec['site'])}/wp-admin/upload.php?fastrack_sync=1")

    def order(self, chosen):
        if not self.spec["site"]:
            return {"channel": self.channel, "posted": True, "files": [self.found.facts["files"][key] for key in chosen if key not in self.found.facts["posted"]]}
        return {"channel": self.channel, "publish": self._those(chosen, ch.READY, ch.BROKEN)}
