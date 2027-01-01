"""The pages of the music tools: what each one shows and starts (frames.py)."""
import datetime
import os
import shutil
import sys
import xml.etree.ElementTree as ET

import PipelineScript_Audio_PowerAmpSync as poweramp
import PipelineScript_Audio_TraktorDriveSync as drive_sync
import PipelineScript_Audio_TraktorPlaylistSync as playlist_sync
import PipelineScript_Audio_TraktorStems as stems
import shared_traktor_bundle as bundle
import traktor_sync_config as music_config
from shared_job import many
from shared_json_store import read_json, write_json
from shared_traktor_keep import find_collection_nml
from shared_trash import BIN
from traktor_sync_playlists import playlists_in

from .frames import Found, Frame, frame_for, option, row, seen, size

DRIVE_SYNC = ("AUDIO", "DJ", "traktor_drive_sync")       # its place in pipeline_categories.py
XML = (("XML", "*.xml"),)


@frame_for("PipelineScript_Audio_TraktorDriveSync")
class DriveSync(Frame):
    """The DJ Library, its XML and the Traktor playlists to a drive, and from it onto the other computer."""
    SIDES = (("export", "Export", "From this computer to the drive"), ("import", "Import", "From the drive to this computer"))
    CHOOSE = False
    WATCH = 3000
    LOCK = option("mode_locked", "check", "Keep one click on what it is now", "Locks the switch in the Tools list")
    OUT = (option("export_library", "folder", "DJ Library"), option("export_xml", "file", "iTunes XML", types=XML),
           option("export_bundle", "folder", "On the drive", f"Empty: {drive_sync.DEFAULT_BUNDLE_NAME} on the drive that is connected"),
           option("export_playlists", "check", "With the Traktor playlists", "The ones chosen in Traktor Playlist Sync"),
           option("export_prune", "check", "Delete from the drive what is no longer in the DJ Library"), LOCK)
    IN = (option("import_bundle", "folder", "On the drive", "Empty: the drive that is connected"),
          option("import_library", "folder", "DJ Library"), option("import_xml", "save", "iTunes XML", types=XML),
          option("import_overwrite", "check", "Copy every song again, also when it is here already"),
          option("import_review", "check", "Then open Traktor Playlist Sync", "To look at the playlists before they are merged"), LOCK)

    def begin(self):
        saved = drive_sync.ConfigManager().settings
        return {**{o["name"]: getattr(saved, o["name"]) for o in self.OUT + self.IN}, "side": "import" if saved.last_mode == "import" else "export"}

    def options_(self):
        return self.IN if self.values["side"] == "import" else self.OUT

    def keep(self, name):
        drive_sync.ConfigManager().update_settings(**{"last_mode" if name == "side" else name: self.values[name]})
        if name in ("side", "mode_locked"):
            self._frames.kept.emit()

    def settled(self):
        now, side = self.values, self.values["side"]
        where = now[f"{side}_bundle"] or self.found.facts.get("bundle") or "no drive yet"
        if side == "import":
            return f"From {where} to {now['import_library']}" + ("  \u00b7  every song again" if now["import_overwrite"] else "")
        return (f"From {now['export_library']} to {where}" + ("  \u00b7  with the Traktor playlists" if now["export_playlists"] else "")
                + ("  \u00b7  deletes what is no longer in the library" if now["export_prune"] else ""))

    def look(self, values):
        return self._look_in(values) if values["side"] == "import" else self._look_out_to(values)

    def _look_out_to(self, values):
        library, xml, where = values["export_library"], values["export_xml"], values["export_bundle"] or drive_sync.default_bundle_dir()
        if not os.path.isdir(library):
            return Found(empty=f"There is no folder {library or 'for the DJ Library yet'}. Choose the DJ Library in the settings above.", warn=True)
        if not os.path.isfile(xml):
            return Found(empty=f"There is no iTunes XML {'at ' + xml if xml else 'yet'}. Traktor Music Sync makes it, or choose it in the settings above.", warn=True)
        if not where:
            return Found(empty="No drive found. Connect it and it shows here, or choose a folder in the settings above.")
        if not os.path.isdir(where) and not os.path.isdir(os.path.dirname(where)):
            return Found(empty=f"{where} isn't there. Connect the drive and it shows here.")
        copies, gone, same = bundle.plan_folder(library, os.path.join(where, bundle.MUSIC_SUBFOLDER), prune=values["export_prune"])
        rows = [row(path, os.path.basename(path), "deleted from the drive", "", path) for path in gone] + self._rows(copies)
        return self._found(rows, copies, gone, same, where, "on the drive", where)

    def _look_in(self, values):
        where = drive_sync.locate_bundle(values["import_bundle"])
        made = bundle.read_manifest(where) if where else None
        if made is None:
            return Found(empty="No music from another computer found. Connect the drive you took it on and it shows here, or choose the folder "
                               "in the settings above.", facts={"bundle": where} if where else {})
        if not values["import_library"] or not values["import_xml"]:
            return Found(empty="Choose your DJ Library and iTunes XML in the settings above.", warn=True, facts={"bundle": where})
        copies, _gone, same = bundle.plan_folder(os.path.join(where, bundle.MUSIC_SUBFOLDER), values["import_library"], overwrite=values["import_overwrite"])
        return self._found(self._rows(copies), copies, [], same, where, "here", values["import_library"], self._made(made))

    @staticmethod
    def _made(made):
        """From which computer, and when."""
        try:
            when = datetime.datetime.fromisoformat(made["created"])
            when = f"{when.day} {when:%B %H:%M}"
        except (KeyError, TypeError, ValueError):
            when = ""
        return ", ".join(filter(None, (f"From {made.get('machine') or 'another computer'}", when))) + ". "

    @staticmethod
    def _rows(copies):
        return [row(path, os.path.basename(path), "a newer version" if old else "new", size(count), path) for path, count, old in copies]

    @staticmethod
    def _found(rows, copies, gone, same, where, there, to, before=""):
        facts = {"bundle": where, "copy": len(copies), "delete": len(gone)}
        total = sum(count for _path, count, _old in copies)
        if not rows:
            return Found(empty=f"{before}All {many(same, 'song')} are {there} already. Only the playlists are left to copy." if same else
                         f"{before}There is no music in it.", done=bool(same), warn=not same, facts=facts if same else {"bundle": where})
        says = (f"{before}{many(len(copies), 'song')} to copy, {size(total)}" if copies else f"{before}No songs to copy") + (
            f", {same} {there} already" if same else "") + (f", {len(gone)} to delete" if gone else "")
        disk = to
        while disk and not os.path.isdir(disk) and os.path.dirname(disk) != disk:
            disk = os.path.dirname(disk)
        try:
            free = shutil.disk_usage(disk).free
        except OSError:
            free = None
        if free is not None and free < total:           # a newer version needs its own room only: this can be a little too careful
            return Found(rows, f"{says}. That may not fit: {size(free)} is free", warn=True, facts=facts)
        if len(gone) > 25 and len(gone) > same:
            return Found(rows, f"{says}. That is most of the drive: is the DJ Library the right one?", warn=True, facts=facts)
        return Found(rows, says, facts=facts)

    def verb(self, chosen):
        facts, coming = self.found.facts, self.values["side"] == "import"
        if "copy" not in facts:
            return ("Import songs" if coming else "Export songs") if chosen else ""
        copy, delete = facts["copy"], facts["delete"]
        if coming:
            return f"Import {many(copy, 'song')}" if copy else "Import the playlists"
        if copy:
            return f"Export {many(copy, 'song')}" + (f", delete {delete}" if delete else "")
        return f"Delete {many(delete, 'song')} from the drive" if delete else "Export the playlists"

    def order(self, chosen):
        return {"side": self.values["side"], "bundle": self.found.facts["bundle"]}


def _same_path(one, other):
    return bool(one and other) and os.path.normcase(os.path.abspath(one)) == os.path.normcase(os.path.abspath(other))


class PlaylistPage(Frame):
    """A tool that takes a number of playlists. What is ticked comes from a preset; another choice is remembered as LAST."""
    TOOL = None                         # the module with its ConfigManager
    LAST = DEFAULT = ""

    @property
    def saved(self):
        return self.TOOL.ConfigManager().settings

    def presets(self, settings):
        names = sorted(settings.playlist_presets)
        return settings.active_preset if settings.active_preset in names else self.DEFAULT, [self.DEFAULT, *names]

    def keep(self, name):
        self.store(name)
        if name == "preset":
            self.forget()
        if name in ("side", "mode_locked"):
            self._frames.kept.emit()

    def store(self, name):
        """Remember this setting."""
        self.TOOL.ConfigManager().update_settings(**{{"side": "last_mode", "preset": "active_preset"}.get(name, name): self.values[name]})

    def remember(self, chosen, usual):
        """One click on its name does the same as the button here."""
        if set(chosen) != set(usual):
            config = self.TOOL.ConfigManager()
            config.settings.playlist_presets[self.LAST] = {"playlists": list(chosen), "mode": "include"}
            config.update_settings(active_preset=self.LAST)
            self.values["preset"] = self.LAST

    def for_drive(self, drive):
        """Does Traktor Drive Sync, with these settings, take along what this tool exports?"""
        return False

    def next_(self):
        # last_mode too: one click on its name does that side, whatever side the page shows.
        if self.values["side"] != "export" or self.saved.last_mode == "import" or not self.for_drive(drive_sync.ConfigManager().settings):
            return ""
        return "Sync to drive"

    def follow(self):
        """To the page of Traktor Drive Sync, which shows what will be copied before anything is."""
        popped = self.popped_
        page = self._frames.open(DRIVE_SYNC)
        page.put("side", "export")
        if popped and not page.popped_:
            page.popOut()           # where you are, and not in the hub behind it

    def also_(self):
        """Save what is ticked. Playlists are chosen on its first side only."""
        now = self.values["preset"]
        if self.values["side"] != self.SIDES[0][0] or not self.chosen:
            return ()
        update = now not in (self.DEFAULT, self.LAST) and set(self.chosen) != self.found.facts.get("usual")
        return (*([("update", f"Update {now}", f"{now} gets what is ticked now")] if update else []),
                ("preset", "Save as preset\u2026", "Keeps what is ticked now under a name, to choose at Playlists in the settings"))

    def press(self, key):
        from tkinter import messagebox, simpledialog
        now = self.values["preset"]
        if key == "update":
            self._save(now, f"Updated {now}")
            return
        name = (simpledialog.askstring("Save as preset", "Name of the preset:", initialvalue="" if now in (self.DEFAULT, self.LAST) else now) or "").strip()
        if not name:
            return
        if name in (self.DEFAULT, self.LAST):
            messagebox.showerror("Save as preset", f"FastRack uses the name '{name}' itself. Choose another one.")
            return
        if name in self.saved.playlist_presets and not messagebox.askyesno("Save as preset", f"There is a preset '{name}' already. Replace it with what is ticked now?"):
            return
        self._save(name, f"Saved as {name}")

    def _save(self, name, said):
        config = self.TOOL.ConfigManager()
        config.settings.playlist_presets[name] = {"playlists": self.chosen, "mode": "include"}
        config.update_settings(active_preset=name)
        self.values["preset"] = name
        self._said = (said, "good")
        self.turned.emit()          # it's in the list of presets
        self.refresh()


def _read_itunes(path):
    playlists = playlists_in(ET.parse(path).getroot())
    if playlists is None:
        raise ValueError(f"{os.path.basename(path)} is not an iTunes library with playlists")
    return dict(playlists)


@frame_for("PipelineScript_Audio_TraktorSync")
class MusicSync(PlaylistPage):
    """The songs of your playlists from the music library to the DJ Library that Traktor reads, or such a DJ Library from elsewhere."""
    TOOL, LAST, DEFAULT = music_config, music_config.LAST_PRESET_NAME, music_config.DEFAULT_PRESET_NAME
    SIDES = (("export", "Export", "From your music library to the DJ Library"), ("import", "Import", "A DJ Library that was made elsewhere, into yours"))
    MORE = "Deleting presets, new songs per playlist, and playlists with missing files, in the tool's own window"
    WATCH = 3000
    LOCK = DriveSync.LOCK

    def begin(self):
        s = self.saved
        library, xml = music_config.destination(s, s.target_os)
        return {"side": "import" if s.last_mode == "import" else "export", "itunes_xml": music_config.find_itunes_xml(s.itunes_xml_path),
                "target": s.target_os, "dj_library": library, "export_xml": xml, "there": s.mac_dj_library_path, "what": "songs",
                "overwrite": s.overwrite_all, "delete_removed": s.delete_removed, "preset": self.presets(s)[0],
                "source": s.import_source_dir, "again": s.import_overwrite_all, "mode_locked": s.mode_locked}

    def options_(self):
        library, xml = option("dj_library", "folder", "DJ Library"), option("export_xml", "save", "XML for Traktor", types=XML)
        if self.values["side"] == "import":
            return (option("source", "folder", "From", "The folder with a DJ Library and its XML, on a drive for example"), library, xml,
                    option("again", "check", "Copy every song again, also when it is here already"), self.LOCK)
        far = self.values["target"] == "External"
        return (option("what", "choice", "Do", choices=(("songs", "Songs and XML", "Copy what is new and write the XML that Traktor reads"),
                                                         ("xml", "Only the XML", "No songs are copied or deleted"),
                                                         ("tags", "Only the tags", "Playlist names and genre in the songs that are there already"))),
                option("preset", "pick", "Playlists", "What is ticked in the list", choices=self.presets(self.saved)[1]),
                option("itunes_xml", "file", "iTunes XML", types=XML),
                option("target", "choice", "For", choices=(("Local", "This computer", ""), ("External", "Another one", "You take the folder there yourself"))),
                library, xml, *([option("there", "text", "Folder there", "Where the DJ Library will be on the other one")] if far else []),
                option("overwrite", "check", "Copy every song again, also when it is there already"),
                option("delete_removed", "check", "Take out the songs that are in none of the chosen playlists", "To its folder _Removed. What a Traktor playlist uses stays"),
                self.LOCK)

    def store(self, name):
        now, far = self.values, self.values["target"] == "External"
        if name == "what":              # for this time only: one click always does the songs
            return
        if name == "target":
            now["dj_library"], now["export_xml"] = music_config.destination(self.saved, now["target"])
        config, value = music_config.ConfigManager(), now[name]
        place = "external" if far else "local"
        config.update_settings(**{
            "side": {"last_mode": value}, "preset": {"active_preset": value}, "itunes_xml": {"itunes_xml_path": value}, "target": {"target_os": value},
            "dj_library": {f"dj_library_path_{place}": value}, "export_xml": {f"export_xml_path_{place}": value}, "there": {"mac_dj_library_path": value},
            "overwrite": {"overwrite_all": value, "skip_existing": not value}, "source": {"import_source_dir": value},
            "again": {"import_overwrite_all": value, "import_skip_existing": not value}}.get(name, {name: value}))

    def keep(self, name):
        super().keep(name)
        if name == "target":
            self.turned.emit()          # the folder there comes or goes

    def settled(self):
        now = self.values
        if now["side"] == "import":
            return f"From {now['source'] or 'no folder yet'} to {now['dj_library']}" + ("  \u00b7  every song again" if now["again"] else "")
        extra = {"xml": "  \u00b7  only the XML", "tags": "  \u00b7  only the tags"}.get(now["what"])
        return (f"To {now['dj_library']}" + ("  \u00b7  for another computer" if now["target"] == "External" else "") + f"  \u00b7  {now['preset']}"
                + (extra if extra else ("  \u00b7  every song again" if now["overwrite"] else "") + ("  \u00b7  takes out the rest" if now["delete_removed"] else "")))

    def for_drive(self, drive):
        return _same_path(self.values["dj_library"], drive.export_library)      # not the folder for another computer

    def chooses_(self):
        return self.values["side"] == "export"

    def look(self, values):
        if values["side"] == "import":
            return self._look_in(values)
        xml = values["itunes_xml"]
        if not xml or not os.path.isfile(xml):
            return Found(empty=f"There is no iTunes XML {'at ' + xml if xml else 'yet'}. Choose it in the settings above: iTunes, Music and MusicBee can all write one.", warn=True)
        playlists = seen(xml, _read_itunes)
        usual = set(music_config.preset_playlists(self.saved, list(playlists)))
        rows = [row(name, name, {"User": ""}.get(info["type"], info["type"].lower()), many(info["track_count"], "song"), on=name in usual)
                for name, info in playlists.items()]
        try:
            have = sum(name.lower().endswith(tuple(music_config.VALID_EXTENSIONS)) for name in os.listdir(values["dj_library"]))
        except OSError:
            have = 0
        return Found(rows, empty="There are no playlists in this iTunes XML.", facts={"tracks": {n: i["track_ids"] for n, i in playlists.items()}, "usual": usual, "have": have})

    def _look_in(self, values):
        source = values["source"]
        folder, xml = music_config.detect_import_source(source)
        if not source:
            return Found(empty="Choose the folder to import from in the settings above.")
        if not folder or not xml:
            return Found(empty=f"There is no {'DJ Library' if not folder else 'XML'} in {source}. If it is on a drive, connect it and it shows here.", warn=os.path.isdir(source))
        try:
            here = set(os.listdir(values["dj_library"]))
        except OSError:
            here = set()
        names = sorted((n for n in os.listdir(folder) if os.path.isfile(os.path.join(folder, n))), key=str.lower)
        new, rows, total = [n for n in names if values["again"] or n not in here], [], 0
        for name in new:
            path = os.path.join(folder, name)
            total += os.path.getsize(path)
            rows.append(row(path, name, "again" if name in here else "new", size(os.path.getsize(path)), path))
        facts, same = {"copy": len(new)}, len(names) - len(new)
        if not rows:
            return Found(empty=f"All {many(same, 'song')} are here already. Only the playlists are left to copy.", facts=facts, done=True)
        return Found(rows, f"{many(len(new), 'song')} to copy, {size(total)}" + (f", {same} here already" if same else ""), facts=facts)

    def _songs(self, chosen):
        tracks = self.found.facts.get("tracks", {})
        return len(set().union(*(tracks[name] for name in chosen if name in tracks)))

    def tell(self, chosen):
        if self.values["side"] == "import" or not self.found.rows:
            return self.found.says
        return f"{many(self._songs(chosen), 'song')} in {many(len(chosen), 'playlist')}" if chosen else "Choose the playlists you want in Traktor"

    def ask(self, chosen):
        now, facts = self.values, self.found.facts
        if now["side"] == "import" or now["what"] != "songs" or not now["delete_removed"]:
            return None
        out = facts["have"] - self._songs(chosen)
        if out > 25 and out > facts["have"] * 0.35:
            return "Many songs go", (f"The DJ Library has {facts['have']} songs, and about {out} of them are in none of these playlists. "
                                     "They go to its folder _Removed, except those that a Traktor playlist uses.\n\nGo on?")
        return None

    def verb(self, chosen):
        if self.values["side"] == "import":
            copy = self.found.facts.get("copy")
            return "" if copy is None and not chosen else f"Import {many(copy, 'song')}" if copy else "Import the playlists" if copy == 0 else "Import songs"
        what = many(chosen, "playlist")
        return "" if not chosen else {"songs": f"Export {what}", "xml": f"Export the XML of {what}", "tags": f"Update the tags of {what}"}[self.values["what"]]

    def order(self, chosen):
        if self.values["side"] == "export":
            self.remember(chosen, self.found.facts["usual"])
            self.store("itunes_xml")
        return {"side": self.values["side"], "what": self.values["what"], "playlists": chosen}


@frame_for("PipelineScript_Audio_TraktorPlaylistSync")
class PlaylistSync(PlaylistPage):
    """Playlists out of Traktor into a file, and such a file into the Traktor of another computer."""
    TOOL, LAST, DEFAULT = playlist_sync, playlist_sync.LAST_PRESET_NAME, playlist_sync.DEFAULT_PRESET_NAME
    SIDES = (("export", "Export", "Out of Traktor, for another computer"), ("import", "Import", "From another computer into this Traktor"))
    MORE = "Deleting presets, and where the songs are on this computer, in the tool's own window"
    WATCH = 3000
    NML = (("Traktor", "*.nml"),)

    def begin(self):
        s = self.saved
        return {"side": "import" if s.last_mode == "import" else "export", "preset": self.presets(s)[0], "import_file": "",
                "collection_nml_path": s.collection_nml_path if os.path.isfile(s.collection_nml_path) else find_collection_nml() or s.collection_nml_path,
                "export_output_dir": s.export_output_dir, "import_keep_both": s.import_keep_both, "mode_locked": s.mode_locked}

    def options_(self):
        collection = option("collection_nml_path", "file", "Collection", "The collection.nml of Traktor on this computer", types=self.NML)
        if self.values["side"] == "import":
            return (option("import_file", "file", "From", "Empty: the newest one, on a drive or here", types=self.NML), collection,
                    option("import_keep_both", "check", "Keep both when a playlist is different here", "The other one comes beside it, with the name of its computer"), DriveSync.LOCK)
        return (option("preset", "pick", "Playlists", "What is ticked in the list", choices=self.presets(self.saved)[1]), collection,
                option("export_output_dir", "folder", "To", f"Empty: {playlist_sync.EXPORT_SUBFOLDER}, beside the collection"), DriveSync.LOCK)

    def store(self, name):
        if name != "import_file":       # for this time only
            super().store(name)

    def for_drive(self, drive):
        return drive.export_playlists       # it takes the same playlists out of Traktor itself, not the file made here

    def settled(self):
        now, facts = self.values, self.found.facts
        if now["side"] == "import":
            return (f"From {facts.get('path') or now['import_file'] or 'no file yet'}  \u00b7  " + ("keeps both when one is different here" if now["import_keep_both"]
                    else "replaces the ones with the same name"))
        return f"To {now['export_output_dir'] or playlist_sync.default_export_dir(now['collection_nml_path'])}  \u00b7  {now['preset']}"

    def look(self, values):
        path = values["collection_nml_path"]
        if not path or not os.path.isfile(path):
            return Found(empty=f"There is no collection of Traktor {'at ' + path if path else 'found'}. Choose your collection.nml in the settings above.", warn=True)
        mine = seen(path, playlist_sync.read_collection)
        machine = playlist_sync.machine_of(self.saved, mine.entries)
        if not machine.is_configured:
            return Found(empty="This collection doesn't say in which folder your songs are. Set This Machine under More\u2026", warn=True)
        facts = {"machine": machine.to_dict()}
        return self._look_in(values, mine, machine, facts) if values["side"] == "import" else self._look_out_of(mine, facts)

    def _look_out_of(self, mine, facts):
        usual = {n.display_name for n in playlist_sync.preset_nodes(self.saved, mine.nodes)}
        rows = [row(n.display_name, n.display_name, "" if n.kind == "PLAYLIST" else "smart list",
                    many(playlist_sync.playlist_track_count(n), "song") if n.kind == "PLAYLIST" else "", on=n.display_name in usual) for n in mine.nodes]
        return Found(list({r["key"]: r for r in rows}.values()), empty="There are no playlists in Traktor yet.", facts={**facts, "usual": usual})

    def _look_in(self, values, mine, machine, facts):
        path = values["import_file"] or playlist_sync.newest_export(self.saved)
        if not path or not os.path.isfile(path):
            return Found(empty="No playlists from another computer found. Connect the drive they are on and they show here, or choose the file in the settings above.")
        new = seen(path, playlist_sync.read_collection)
        source = playlist_sync.read_export_metadata(new.root)
        if source is None:
            return Found(empty=f"{path} was not made by this tool. Export the playlists on the other computer first.", warn=True)
        here, rows, over = {n.display_name: n for n in mine.nodes}, [], []
        words = {"new": "new", "identical": "the same here", "reordered": "in another order here"}
        for node in new.nodes:
            diff = playlist_sync.compare_playlist(node, here.get(node.display_name), source, machine)
            about = words.get(diff.status) or ", ".join(filter(None, (f"{many(diff.added, 'song')} more" if diff.added else "",
                                                                      f"{diff.removed} fewer" if diff.removed else ""))) or "different here"
            count = playlist_sync.playlist_track_count(node)
            rows.append(row(node.display_name, node.display_name, about, "" if count is None else many(count, "song"), on=diff.status != "identical"))
            if diff.status in ("changed", "reordered"):
                over.append(node.display_name)
        facts.update(path=path, over=set(over))
        if playlist_sync.running_traktor_processes():
            return Found(empty="Traktor is open. Close it first: it would write over the playlists when it closes.", warn=True, facts=facts)
        same = sum(not r["on"] for r in rows)
        says = f"From {source.name or 'another computer'}, {datetime.datetime.fromtimestamp(os.path.getmtime(path)):%d-%m %H:%M}"
        return Found(rows, says + (f". {same} {'is' if same == 1 else 'are'} the same here" if same else ""), empty="There are no playlists in this file.", facts=facts)

    def verb(self, chosen):
        if not chosen:
            return ""
        if self.values["side"] == "export":
            return f"Export {many(chosen, 'playlist')}"
        over = 0 if self.values["import_keep_both"] else len(self.found.facts.get("over", set()).intersection(self.chosen))
        return f"Import {many(chosen, 'playlist')}" + (f", replace {over}" if over else "")

    def order(self, chosen):
        facts = self.found.facts
        playlist_sync.ConfigManager().update_settings(collection_nml_path=self.values["collection_nml_path"], this_machine=facts["machine"])
        if self.values["side"] == "export":
            self.remember(chosen, facts["usual"])
        return {"side": self.values["side"], "path": facts.get("path"), "playlists": chosen}


@frame_for("PipelineScript_Audio_TraktorStems")
class Stems(Frame):
    """The stems of Traktor: make them, link them again, or clean them up."""
    SIDES = (("create", "Create", "Have Traktor make the stems of a playlist"), ("relink", "Link again", "Tracks that lost the link to their stem file"),
             ("clean", "Clean up", "Links without a file, or all stems"))
    MORE = "Only the links or only the files, and deleting for good, in the tool's own window"
    COLLECTION = option("collection", "file", "Collection", "The collection.nml of Traktor on this computer", types=PlaylistSync.NML)

    def begin(self):
        try:
            self.saved = read_json(stems.CONFIG_FILE)
        except (OSError, ValueError):
            self.saved = {}
        return {"side": "create" if sys.platform == "darwin" else "clean", "collection": find_collection_nml() or "", "backup": "",
                "skip_existing": self.saved.get("skip_existing", True), "minutes": str(self.saved.get("timeout_minutes", 15))}

    @property
    def ONE(self):
        return self.values["side"] == "create"

    def options_(self):
        return {"create": (self.COLLECTION, option("skip_existing", "check", "Skip tracks that have stems already"),
                           option("minutes", "text", "Give up after", "Minutes without an answer from Traktor for one track")),
                "relink": (self.COLLECTION, option("backup", "file", "Backup", "Empty: the newest one that still has the links", types=(("Backup", "*.bak-*"), ("Everything", "*.*")))),
                "clean": (self.COLLECTION,)}[self.values["side"]]

    def settled(self):
        now = self.values
        return (now["collection"] or "No collection yet") + ("  \u00b7  skips tracks that have stems" if now["side"] == "create" and now["skip_existing"] else "")

    def chooses_(self):
        return self.values["side"] != "relink"

    def look(self, values):
        path, side = values["collection"], values["side"]
        if side == "create" and sys.platform != "darwin":
            return Found(empty="FastRack can only press the keys of Traktor on a Mac. Create the stems there.")
        if not path or not os.path.isfile(path):
            return Found(empty=f"There is no collection of Traktor {'at ' + path if path else 'found'}. Choose your collection.nml in the settings above.", warn=True)
        if side == "create":
            return self._look_at_playlists(path, values["skip_existing"])
        found = self._look_for_links(path, values["backup"]) if side == "relink" else self._look_for_waste(path)
        if found.rows and stems.running_traktor():
            return Found(empty="Traktor is open. Close it first: it would write over the change when it closes.", warn=True)
        return found

    def _look_at_playlists(self, path, skip):
        recent, rows, need = stems.recent_stem_titles(stems.docs_for(path)), [], {}
        for playlist in stems.load_playlists(path):
            plan = stems.make_plan(playlist.rows, skip, recent)
            todo = sum(not item.skip for item in plan)
            need[playlist.name] = (todo, stems.estimate(plan))
            rows.append(row(playlist.name, playlist.name, "", f"{todo} of {many(len(plan), 'track')} without stems" if todo else "all have stems", on=playlist.name == self.saved.get("playlist")))
        facts = {"need": need}
        if not os.path.isfile(stems.log_for(path)):
            return Found(rows, f"There is no log of Traktor at {stems.log_for(path)}. FastRack reads there when a track is done", warn=True, facts=facts)
        if not stems.running_traktor():
            return Found(rows, "Open Traktor first, then come back here", warn=True, facts=facts)
        return Found(rows, "One playlist at a time. Traktor makes about one track in three minutes", empty="There are no playlists in Traktor yet.", facts={**facts, "ready": True})

    def _look_for_links(self, path, backup):
        backup = backup or stems.find_stem_backup(path)
        if not backup or not os.path.isfile(backup):
            return Found(empty="There is no backup of the collection that still has links to stems, so there is nothing to link again.")
        plan = stems.restore_collection(path, backup, stems.stems_for(path), apply=False).plan
        left = len(plan.ambiguous) + len(plan.unmatched)
        skipped = f"{many(left, 'stem file')} can't be matched to one track and {'is' if left == 1 else 'are'} left alone" if left else ""
        rows = [row(f"{t.key}", t.label, "", t.file) for t in plan.to_flag]
        if not rows:
            return Found(empty="Every stem file that can be matched is linked." + (f" {skipped}." if skipped else ""))
        return Found(rows, f"{many(len(rows), 'track')} lost the link to {'its' if len(rows) == 1 else 'their'} stems" + (f". {skipped}" if skipped else ""), facts={"backup": backup})

    @staticmethod
    def _look_for_waste(path):
        status = stems.collection_status(path)
        rows, broken = [], len(status.audit.broken)
        if broken:
            rows.append(row("broken", "Links without a stem file", "Traktor may refuse to load these tracks", many(broken, "track")))
        if status.linked > broken or status.files:
            rows.append(row("everything", "All stems: every link and every stem file", f"The files go to the {BIN}", f"{many(status.files, 'file')}, {size(status.size)}", on=False))
        return Found(rows, f"{status.linked} of {status.tracks} tracks are linked to stems", empty="There are no stems to clean up.",
                     facts={"broken": broken, "files": status.files, "links": status.linked})

    def verb(self, chosen):
        facts, side, names = self.found.facts, self.values["side"], self.chosen
        if side == "create":
            todo = facts["need"][names[0]][0] if names and "need" in facts else 0
            return "Create stems" if chosen and not names else f"Create stems for {many(todo, 'track')}" if todo and "ready" in facts else ""
        if side == "relink":
            return f"Link {many(chosen, 'track')}" if chosen else ""
        if not chosen or not facts:
            return "Clean up" if chosen else ""
        if "everything" in names:
            return f"Delete {many(facts['files'], 'stem file')}" if facts["files"] else f"Remove {many(facts['links'], 'link')}"
        return f"Remove {many(facts['broken'], 'link')}"

    def ask(self, chosen):
        facts = self.found.facts
        if self.values["side"] == "create":
            return "Is Traktor ready?", (f"This takes about {facts['need'][chosen[0]][1]}. Before you press Yes:\n\n"
                                         "1. Open this playlist in Traktor and sort it by its # column.\n2. Click the first track.\n"
                                         "3. Then leave the computer alone: FastRack presses the keys of Traktor.")
        if "everything" in chosen:
            return "Delete all stems?", (f"{many(facts['files'], 'stem file')} go to the {BIN} and {many(facts['links'], 'track')} lose their link. "
                                         "To have stems again, Traktor has to make them again.\n\nGo on?")
        return None

    def order(self, chosen):
        now, side = self.values, self.values["side"]
        minutes = max(3, int(now["minutes"])) if now["minutes"].isdigit() else 15
        if side == "create":
            self.saved = {"skip_existing": now["skip_existing"], "timeout_minutes": minutes, "playlist": chosen[0]}
            write_json(stems.CONFIG_FILE, self.saved, indent=2)
        return {"side": side, "collection": now["collection"], "playlist": chosen[0], "skip_existing": now["skip_existing"], "minutes": minutes,
                "backup": self.found.facts.get("backup"), "everything": "everything" in chosen}


@frame_for("PipelineScript_Audio_PowerAmpSync")
class PowerAmp(PlaylistPage):
    """Music with its playlists, audiobooks or podcasts, to the phone or into a folder."""
    TOOL, LAST, DEFAULT = poweramp, "As last time", poweramp.DEFAULT_PRESET_NAME
    SIDES = (("music", "Music", "The songs of your playlists, with the playlists"), ("audiobooks", "Audiobooks", ""), ("podcasts", "Podcasts", ""))
    MORE = "Deleting presets, how paths are written in the playlists, and playlists with missing files, in the tool's own window"
    WATCH = 3000
    QUALITY = ("192k", "160k", "128k", "96k", "64k")
    LOCAL = {"music": "music_destination_path", "audiobooks": "audiobooks_dest_path", "podcasts": "podcasts_dest_path"}
    PHONE = {"music": "adb_music_path", "audiobooks": "adb_audiobooks_path", "podcasts": "adb_podcasts_path"}

    def begin(self):
        s = self.saved
        now = {name: getattr(s, name) for name in (*self.LOCAL.values(), *self.PHONE.values(), "destination_path", "adb_playlist_path", "sync_target", "convert_to_opus",
                                                   "opus_bitrate", "source_music_prefix")}
        for kind in ("audiobooks", "podcasts"):
            skip, mirror = getattr(s, f"{kind}_skip_existing"), getattr(s, f"{kind}_mirror")
            now.update({f"{kind}_source_path": getattr(s, f"{kind}_source_path") or f"M:\\{kind.title()}", f"{kind}_again": not (s.extras_skip_existing if skip is None else skip),
                        f"{kind}_mirror": s.extras_mirror if mirror is None else mirror})
        return {**now, "side": "music", "itunes_xml_path": music_config.find_itunes_xml(s.itunes_xml_path), "preset": self.presets(s)[0],
                "music_again": not s.skip_existing, "remove": True, "only_playlists": False, "device": s.adb_device_id}

    def options_(self):
        now, side, phone = self.values, self.values["side"], self.values["sync_target"] == "adb"
        devices = self.found.facts.get("devices", {})
        what = {"music": "songs", "audiobooks": "books", "podcasts": "episodes"}[side]
        where = option(self.PHONE[side], "text", "Folder there") if phone else option(self.LOCAL[side], "folder", "To")
        out = [option("sync_target", "choice", "To the", choices=(("adb", "Phone", "On a cable, with USB debugging on"), ("local", "Folder", "On this computer"))),
               *([option("device", "pick", "Phone", "Several are connected", choices=list(devices))] if len(devices) > 1 else [])]
        again = option(f"{side}_again", "check", f"Copy all {what} again, also when they are there already")
        if side != "music":
            return (option(f"{side}_source_path", "folder", "From"), *out, where, again,
                    option(f"{side}_mirror", "check", "Remove what is there and isn't chosen here" if side == "audiobooks" else "Remove what is no longer in the folder here"))
        return (option("preset", "pick", "Playlists", "What is ticked in the list", choices=self.presets(self.saved)[1]), option("itunes_xml_path", "file", "iTunes XML", types=XML),
                *out, where, option("adb_playlist_path", "text", "Playlists there") if phone else option("destination_path", "folder", "Playlists to"),
                option("convert_to_opus", "check", "Make the songs smaller, as Opus", "Needs FFmpeg"),
                *([option("opus_bitrate", "choice", "Quality", "128k is fine for most", choices=[(q, q, "") for q in self.QUALITY])] if now["convert_to_opus"] else []),
                option("only_playlists", "check", "Only the playlists, no songs", "This time"), again,
                option("remove", "check", "Remove songs that are in none of the chosen playlists", "This time. One click on its name always does, unless it is a lot"))

    def chooses_(self):
        return self.values["side"] != "podcasts"

    def store(self, name):
        value = self.values[name]
        if name in ("side", "remove", "only_playlists"):        # for this time only
            return
        names = {"preset": "active_preset", "device": "adb_device_id", "music_again": "skip_existing", "audiobooks_again": "audiobooks_skip_existing",
                 "podcasts_again": "podcasts_skip_existing"}
        poweramp.ConfigManager().update_settings(**{names.get(name, name): not value if name.endswith("_again") else value})

    def keep(self, name):
        super().keep(name)
        if name in ("sync_target", "convert_to_opus"):
            self.turned.emit()

    def _folder(self, values):
        side = values["side"]
        return values[(self.PHONE if values["sync_target"] == "adb" else self.LOCAL)[side]].strip().rstrip("/")

    def settled(self):
        now, side = self.values, self.values["side"]
        phone = now["sync_target"] == "adb"
        name = self.found.facts.get("phone") or "the phone"
        out = [f"To {name if phone else self._folder(now) or 'no folder yet'}"]
        if side == "music":
            out += [now["preset"], "only the playlists" if now["only_playlists"] else f"Opus {now['opus_bitrate']}" if now["convert_to_opus"] else "as they are"]
        else:
            out.insert(0, f"From {now[f'{side}_source_path']}")
            out += ["removes the rest"] if now[f"{side}_mirror"] else []
        return "  \u00b7  ".join(out)

    # ----- what is there

    def look(self, values):
        side, plan = values["side"], poweramp.Plan(self.saved)
        facts = {}
        if side == "music" and not os.path.isfile(values["itunes_xml_path"]):
            return Found(empty="There is no iTunes XML yet. Choose it in the settings above: iTunes, Music and MusicBee can all write one.", warn=True)
        if side != "music" and not os.path.isdir(values[f"{side}_source_path"]):
            return Found(empty=f"There is no folder {values[f'{side}_source_path']}. Choose the one with your {side} in the settings above.", warn=True)
        if values["sync_target"] == "adb":
            why = self._connect(plan, values, facts)
            if why:
                return Found(empty=why, warn="devices" in facts or not plan.adb_path, facts=facts)
        elif not self._folder(values) or side == "music" and not values["destination_path"]:
            return Found(empty="Choose the folder to copy to in the settings above.", warn=True)
        folder = self._folder(values)
        facts["there"] = set(plan._adb_list_files(folder) if values["sync_target"] == "adb" else plan._local_list_files(folder))
        return {"music": self._look_at_music, "audiobooks": self._look_at_books, "podcasts": self._look_at_podcasts}[side](values, plan, facts)

    def _connect(self, plan, values, facts):
        """To the phone. Returns what is in the way."""
        plan._find_adb()
        if not plan.adb_path:
            return "FastRack needs Android Platform Tools (adb) to reach a phone. Put them in tools/platform-tools, or copy to a folder instead."
        devices = plan._list_adb_devices()
        ready = [device for device, state in devices if state == "device"]
        if not ready:
            facts.update({"devices": {d: s for d, s in devices}} if devices else {})
            return ("Your phone is connected but doesn't let FastRack in. Unlock it and allow USB debugging." if devices else
                    "Connect your phone with a cable and it shows here. USB debugging has to be on, in its developer options.")
        facts["devices"] = {device: plan._get_adb_device_name(device) for device in ready}
        plan.adb_device_id = ready[0] if len(ready) == 1 else values["device"]
        if plan.adb_device_id not in ready:
            return "Several phones are connected. Choose one in the settings above."
        facts.update(device=plan.adb_device_id, phone=facts["devices"][plan.adb_device_id])
        return ""

    def _look_at_music(self, values, plan, facts):
        plan.tracks_dict, plan.playlist_data = seen(values["itunes_xml_path"], self._library)
        usual = set(music_config.preset_playlists(self.saved, list(plan.playlist_data)))
        rows = [row(name, name, {"User": ""}.get(info["type"], info["type"].lower()), many(info["track_count"], "song"), on=name in usual) for name, info in plan.playlist_data.items()]
        return Found(rows, empty="There are no playlists in this iTunes XML.", facts={**facts, "plan": plan, "usual": usual})

    @staticmethod
    def _library(path):
        plan = poweramp.Plan(poweramp.SyncSettings())
        plan.read_library(ET.parse(path).getroot())
        return plan.tracks_dict, plan.playlist_data

    def _look_at_books(self, values, plan, facts):
        books, chosen, there = poweramp.find_audiobooks(values["audiobooks_source_path"]), self.saved.audiobooks_selected, facts["there"]
        tops = set()                    # every folder there is something in
        for path in there:
            while path:
                tops.add(path)
                path = path.rpartition("/")[0]
        rows = [row(b.rel, b.title, ", ".join(filter(None, (b.author, "there already" if b.rel in tops else ""))), size(b.size), b.files[0][1] if b.files else "",
                    on=chosen is None or b.rel in chosen) for b in books]
        return Found(rows, empty=f"There are no audiobooks in {values['audiobooks_source_path']}", facts={**facts, "books": {b.rel: b for b in books}})

    def _look_at_podcasts(self, values, plan, facts):
        files = [(rel.replace("\\", "/"), full) for rel, full in plan._walk_relative_files(values["podcasts_source_path"])]
        new = [(rel, full) for rel, full in files if values["podcasts_again"] or rel not in facts["there"]]
        gone = sorted(facts["there"] - {rel for rel, _full in files}) if values["podcasts_mirror"] else []
        rows = [row(rel, os.path.basename(rel), "gets removed") for rel in gone] + [row(rel, os.path.basename(rel), os.path.dirname(rel), size(os.path.getsize(full)), full) for rel, full in new]
        facts.update(new=len(new), gone=gone)
        return Found(rows, f"{len(new)} to copy, {size(sum(os.path.getsize(f) for _r, f in new))}" + (f", {len(gone)} to remove" if gone else ""),
                     empty=f"All {many(len(files), 'episode')} are there already." if files else "There are no podcasts in this folder.", done=bool(files), facts=facts)

    # ----- what it will do

    def changes(self, chosen):
        """(how many files are new there, [what gets removed], how much is there of what is chosen) with these rows."""
        facts, now, side = self.found.facts, self.values, self.values["side"]
        if "there" not in facts:
            return 0, [], 0
        key = (tuple(chosen), now["remove"], now["only_playlists"], now[f"{side}_again"])
        if facts.get("asked") == key:
            return facts["answer"]
        there = facts["there"]
        if side == "podcasts":
            answer = facts["new"], facts["gone"], 0
        elif side == "audiobooks":
            files = {rel.replace("\\", "/") for name in chosen for rel, _full in facts["books"][name].files}
            answer = len(files if now["audiobooks_again"] else files - there), sorted(there - files) if now["audiobooks_mirror"] else [], len(files)
        elif now["only_playlists"]:
            answer = 0, [], 0
        else:
            plan = facts["plan"]
            wanted = plan._wanted_files(chosen, now["convert_to_opus"], now["adb_playlist_path" if now["sync_target"] == "adb" else "destination_path"], self._folder(now))
            songs = {f for f in wanted if not f.endswith(".m3u")}
            answer = len(songs if now["music_again"] else plan._any_case(songs) - plan._any_case(there)), plan._not_wanted(there, wanted) if now["remove"] else [], len(songs)
        facts["asked"], facts["answer"] = key, answer
        return answer

    @property
    def _there(self):
        return "on the phone" if self.values["sync_target"] == "adb" else "in the folder"

    def tell(self, chosen):
        side, found = self.values["side"], self.found
        if not found.rows or side == "podcasts":
            return found.says
        new, gone, total = self.changes(chosen)
        if not chosen and not gone:
            return "Choose the playlists you want to have with you" if side == "music" else "Choose the books you want to have with you"
        if side == "audiobooks":
            weight = size(sum(found.facts["books"][name].size for name in chosen))
            return f"{many(len(chosen), 'book')}, {weight}" + (f". {many(len(gone), 'file')} {self._there} get removed" if gone else "")
        if self.values["only_playlists"]:
            return many(len(chosen), "playlist")
        return f"{many(total, 'song')}, {new} to copy" + (f". {poweramp.MusicPlan._in_words(gone)} {self._there} {'is' if len(gone) == 1 else 'are'} in none of them" if gone else "")

    def verb(self, chosen):
        side = self.values["side"]
        new, gone, _total = self.changes(self.chosen)
        if "there" not in self.found.facts or side == "music" and not chosen or not chosen and not gone:
            return "Sync" if chosen else ""
        if side == "podcasts":
            what = many(new, "episode") if new else ""
        elif side == "audiobooks":
            what = many(len(self.chosen), "book") if self.chosen else ""
        else:
            what = many(new, "song") if new else many(len(self.chosen), "playlist")
        rest = f"remove {len(gone)}" if gone else ""
        return f"Sync {what}" + (f", {rest}" if rest else "") if what else f"Remove {many(len(gone), 'file')}"

    def ask(self, chosen):
        gone, there = self.changes(chosen)[1], len(self.found.facts["there"])
        if not poweramp.Plan(self.saved)._is_a_lot(len(gone), there):
            return None
        examples = "\n".join(gone[:5]) + ("\n\u2026" if len(gone) > 5 else "")
        return "Remove this many?", (f"{poweramp.MusicPlan._in_words(gone)} of the {there} files {self._there} get removed:\n\n{examples}\n\n"
                                     "That is more than usual. To keep them there, choose No and switch removing off in the settings.\n\nRemove them?")

    def order(self, chosen):
        now, side = self.values, self.values["side"]
        config = poweramp.ConfigManager()
        config.update_settings(itunes_xml_path=now["itunes_xml_path"], adb_device_id=self.found.facts.get("device") or config.settings.adb_device_id,
                               **({"audiobooks_selected": sorted(chosen)} if side == "audiobooks" else
                                  {"podcasts_source_path": now["podcasts_source_path"]} if side == "podcasts" else {}))
        if side == "audiobooks":
            config.update_settings(audiobooks_source_path=now["audiobooks_source_path"])
        if side == "music":
            self.remember(chosen, self.found.facts["usual"])
        return {"side": side, "chosen": chosen, "only_playlists": now["only_playlists"],
                "may_remove": len(self.changes(chosen)[1]) if side != "music" or now["remove"] else -1}
