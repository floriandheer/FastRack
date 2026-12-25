"""The pages of the music tools: what each one shows and starts (frames.py)."""
import datetime
import os
import shutil
import sys
import xml.etree.ElementTree as ET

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

from .frames import Found, Frame, frame_for, option, row, size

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


def _seen(path, read, _cache={}):
    """What read(path) says about this file, as long as the file doesn't change: a library of thousands of songs takes a second."""
    stat = os.stat(path)
    stamp = (stat.st_mtime_ns, stat.st_size)
    if _cache.get(path, (None,))[0] != stamp:
        _cache[path] = (stamp, read(path))
    return _cache[path][1]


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
    MORE = "Presets, new songs per playlist, and playlists with missing files, in the tool's own window"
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

    def chooses_(self):
        return self.values["side"] == "export"

    def look(self, values):
        if values["side"] == "import":
            return self._look_in(values)
        xml = values["itunes_xml"]
        if not xml or not os.path.isfile(xml):
            return Found(empty=f"There is no iTunes XML {'at ' + xml if xml else 'yet'}. Choose it in the settings above: iTunes, Music and MusicBee can all write one.", warn=True)
        playlists = _seen(xml, _read_itunes)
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
    MORE = "Presets, and where the songs are on this computer, in the tool's own window"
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
        mine = _seen(path, playlist_sync.read_collection)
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
        new = _seen(path, playlist_sync.read_collection)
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
