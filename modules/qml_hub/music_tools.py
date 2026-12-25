"""The pages of the music tools: what each one shows and starts (frames.py)."""
import datetime
import os
import shutil

import PipelineScript_Audio_TraktorDriveSync as drive_sync
import shared_traktor_bundle as bundle
from shared_job import many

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
