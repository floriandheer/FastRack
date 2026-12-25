"""The pages of the tools around the music: recordings and MusicBee (frames.py)."""
import datetime
import os
import threading
from pathlib import Path

from PySide6.QtCore import Signal, Slot

import PipelineScript_Audio_ImportRecording as recording
import PipelineScript_Audio_MusicBeeCleanup as cleanup
import shared_musicbee_playlists as musicbee
import shared_recordings
from shared_job import many

from .frames import Found, Frame, frame_for, option, row, size

NEW, THERE = "new", "existing"


@frame_for("PipelineScript_Audio_ImportRecording")
class ImportRecording(Frame):
    """A set out of _REC, into a DJ project: a new one or one that is there."""
    SIDES = ((NEW, "New project", "Make a DJ project for it"), (THERE, "Existing project", "Into a DJ project that is there already"))
    ONE = UNFOLDED = True
    KINDS = {"web": "set", "master": "master, without loss", "session": "folder of a session"}

    def begin(self):
        return {"side": THERE if self.project else NEW, "date": "", "name": "", "project": os.path.basename(self.folder or ""), "publish": True}

    def _recording(self):
        chosen = self.chosen
        return shared_recordings.Recording(Path(chosen[0])) if chosen and os.path.exists(chosen[0]) else None

    def options_(self):
        rec = self._recording()
        onto = option("publish", "check", "Then put it on the local HYPHEN-V", "" if rec is None or rec.kind == "web" else "Only for an mp3")
        if self.values["side"] == THERE:
            return option("project", "pick", "Project", choices=list(self.found.facts.get("projects", ()))), onto
        return (option("name", "text", "Name", f"Empty: {rec.suggested_name()}" if rec else ""),
                option("date", "text", "Date", f"Empty: {rec.date}" if rec else ""), onto)

    def settled(self):
        return f"From {shared_recordings.REC_FOLDER} to {self._to() or 'a DJ project'}"

    def _new(self):
        rec = self._recording()
        return (self.values["date"].strip() or rec.date, shared_recordings.clean_name(self.values["name"]) or rec.suggested_name()) if rec else ("", "")

    def _to(self):
        """The name of the project's folder."""
        if self.values["side"] == THERE:
            return self.values["project"] if self.values["project"] in self.found.facts.get("projects", {}) else ""
        date, name = self._new()
        return shared_recordings.project_folder_name(date, name) if date else ""

    def look(self, values):
        audio = recording.audio_root()
        rec, projects = shared_recordings.rec_folder(audio), recording.dj_projects()
        if self.folder:
            projects.setdefault(os.path.basename(self.folder), Path(self.folder))
        facts = {"projects": projects, "audio": audio}
        rows = [row(str(r.path), r.name, self.KINDS[r.kind], ", ".join(filter(None, (r.date, "" if r.is_folder else size(r.size)))), str(r.path), on=i == 0)
                for i, r in enumerate(shared_recordings.list_recordings(rec))]
        return Found(rows, empty="" if rows else f"There are no recordings in {rec}.", facts=facts)

    def _accept(self, turn, found):
        if self.values["side"] == THERE and not self.values["project"] and found.facts.get("projects"):
            self.values["project"] = next(iter(found.facts["projects"]))        # the newest
        super()._accept(turn, found)

    def tick(self, key):
        super().tick(key)
        self.turned.emit()              # the name it suggests

    def _wrong(self):
        """Why this can't be, or ""."""
        if self.values["side"] == THERE:
            return "" if self._to() else "Choose the project in the settings above"
        date, _name = self._new()
        if date and not shared_recordings.is_date(date):
            return "The date has to look like 2025-12-23"
        if self._to() and os.path.exists(self.found.facts["audio"] / self._to()):
            return f"{self._to()} is there already: choose Existing project for it"
        return ""

    def tell(self, chosen):
        rec = self._recording()
        if rec is None:
            return ""
        return self._wrong() or f"It moves to {shared_recordings.destination(rec, Path(self._to()))}"

    def verb(self, chosen):
        rec = self._recording()
        if not chosen or rec is None or self._wrong():
            return ""
        return "Import and publish" if self.values["publish"] and rec.kind == "web" else "Import recording"

    def idle(self):
        return "Import"

    def order(self, chosen):
        date, name = self._new()
        there = self.values["side"] == THERE
        return {"recording": chosen[0], "project": str(self.found.facts["projects"][self._to()]) if there else "", "date": date, "name": name,
                "publish_it": self.values["publish"]}


@frame_for("PipelineScript_Audio_MusicBeeCleanup")
class MusicBeeCleanup(Frame):
    """What is wrong in the playlists of MusicBee, and two lists to look at. Never touches the music itself."""
    SIDES = (("playlists", "Playlists", "Dead and double entries, to fix"), ("missing", "Missing files", "Songs in the library without their file"),
             ("double", "Double songs", "Songs that are there as several files"))
    OPTIONS = (option("itunes_xml_path", "file", "iTunes XML", types=(("XML", "*.xml"),)), option("playlists_dir", "folder", "Playlists", "Empty: Playlists, next to the XML"),
               option("staging", "text", "Not sorted yet", "Folders with music that is still to be sorted, with ; between them"))
    LOOK_AGAIN, FIND = False, True
    _closed = Signal(int, bool)

    def begin(self):
        self._closed.connect(self._after_close)
        saved = cleanup.Settings.load()
        xml = saved.itunes_xml_path or (cleanup.DEFAULT_XML if os.path.isfile(cleanup.DEFAULT_XML) else "")
        return {"side": "playlists", "itunes_xml_path": xml, "playlists_dir": saved.playlists_dir, "staging": ";".join(saved.staging_roots or musicbee.default_staging_roots())}

    def _folders(self, values):
        return [folder.strip() for folder in values["staging"].split(";") if folder.strip()]

    def keep(self, name):
        if name != "side":
            cleanup.Settings(self.values["itunes_xml_path"], self.values["playlists_dir"], self._folders(self.values)).save()

    def settled(self):
        return self.values["itunes_xml_path"] or "No iTunes XML yet"

    def chooses_(self):
        return self.values["side"] == "playlists"

    def look(self, values):
        xml = values["itunes_xml_path"]
        if not os.path.isfile(xml):
            return Found(empty=f"There is no file {xml}" if xml else "Choose the iTunes XML that MusicBee makes, in the settings above.", warn=bool(xml))
        folder = values["playlists_dir"] or musicbee.default_playlists_dir(xml)
        if not os.path.isdir(folder):
            return Found(empty=f"There is no folder {folder}. Choose the one with MusicBee's playlists in the settings above.", warn=True)
        data = musicbee.full_scan(xml, folder, self._folders(values))
        fixes = musicbee.build_fix_rows(data.report, data.dupes)
        facts = {"data": data, "fixes": {str(i): f for i, f in enumerate(fixes) if f.fixable}, "all": fixes, "open": musicbee.musicbee_running()}
        side = values["side"]
        if side == "missing":
            rows = [row(str(i), f"{t.artist} - {t.title}", t.path, "", os.path.dirname(t.path)) for i, t in enumerate(data.missing)]
            return Found(rows, f"{many(len(rows), 'song')} without a file. Only a list: MusicBee can remove or find them", "Every song in the library has its file.", facts=facts)
        if side == "double":
            rows = [row(f"{i}/{j}", f"{t.artist} - {t.title}", t.path, t.album, t.path) for i, group in enumerate(data.dup_songs) for j, t in enumerate(group)]
            return Found(rows, f"{many(len(data.dup_songs), 'song')} in several files. Only a list: often one is on a compilation", "No song is there twice.", facts=facts)
        rows = [self._row(key, fix) for key, fix in facts["fixes"].items()]
        old = f". The XML is of {datetime.datetime.fromtimestamp(data.xml_mtime):%d-%m %H:%M}, older than your newest playlist" if data.newest_playlist_mtime > data.xml_mtime else ""
        waits = sum(f.action == "none" and not f.header for f in fixes)
        says = f"{many(len(rows), 'problem')} in {data.report.playlists_scanned} playlists" + (f", {waits} more still to be sorted" if waits else "") + old
        return Found(rows, says, f"Nothing wrong in {many(data.report.playlists_scanned, 'playlist')}" + (f", {waits} songs still to be sorted" if waits else "") + old, facts=facts)

    @staticmethod
    def _row(key, fix):
        here = os.path.exists(fix.path)
        if fix.group:                   # one of several files of a song: chosen is out of this playlist
            about = f"{fix.playlist}: take this copy out" + (", the one on M:" if fix.recommended else "")
            return row(key, fix.label, about, ", ".join(filter(None, (fix.detail.album, fix.detail.format, fix.detail.size))) if fix.detail else "",
                       fix.path if here else os.path.dirname(fix.file), on=fix.checked)
        name = fix.entry if fix.action == "dedupe" else os.path.basename(fix.path)
        what = "" if fix.action == "dedupe" else "dead"
        return row(key, name, f"{fix.playlist}: {fix.fix[:1].lower()}{fix.fix[1:]}", what, fix.path if here else os.path.dirname(fix.file), on=fix.checked)

    def _gone(self, chosen):
        """A song of which every copy is chosen: it would leave the playlist."""
        fixes, chosen, groups = self.found.facts.get("fixes", {}), set(chosen), {}
        for key, fix in fixes.items():
            if fix.group:
                groups.setdefault(fix.group, []).append(key)
        return next((fixes[keys[0]].label for keys in groups.values() if chosen.issuperset(keys)), "")

    def tell(self, chosen):
        if self.values["side"] == "playlists" and self.found.facts:
            gone = self._gone(chosen)
            if self.found.rows and self.found.facts["open"]:
                return "MusicBee is open: close it first, or it writes over the fixes"
            if gone:
                return f"Every copy of {gone} is chosen. Leave one"
        return self.found.says

    def verb(self, chosen):
        if self.values["side"] != "playlists":
            return ""
        if self.found.facts and (self.found.facts["open"] or self._gone(self.chosen)):
            return ""
        return f"Fix {many(chosen, 'problem')}" if chosen else ""

    def idle(self):
        return "Fix" if self.values["side"] == "playlists" else ""

    def also_(self):
        facts = self.found.facts
        return (*([("close", "Close MusicBee", "Asks it to close, and then looks again")] if facts.get("open") else []),
                *([("list", "Save as a list\u2026", "Everything that was found, as a table for a spreadsheet")] if facts else []))

    def press(self, key):
        if key == "list":
            from tkinter import filedialog
            path = filedialog.asksaveasfilename(title="Save as a list", defaultextension=".csv", filetypes=[("CSV", "*.csv")],
                                                initialfile=f"musicbee_cleanup_{datetime.date.today().isoformat()}.csv")
            if path:
                cleanup.write_report(path, self.found.facts["data"], self.found.facts["all"])
                self._frames.status(f"Saved {os.path.basename(path)}", "success")
            return
        self._frames.status("MusicBee is asked to close\u2026")
        self.busy = True
        self.changed.emit()
        turn = self._turn = self._turn + 1

        def work():
            closed = musicbee.close_musicbee()
            try:
                self._closed.emit(turn, closed)
            except RuntimeError:        # the page is gone
                pass
        threading.Thread(target=work, name="musicbee-close", daemon=True).start()

    @Slot(int, bool)
    def _after_close(self, turn, closed):
        if turn != self._turn:
            return
        self._frames.status("MusicBee is closed" if closed else "MusicBee is still open. Look there: it may ask something.", "success" if closed else "warning")
        self.refresh()                  # it writes its playlists when it closes

    def order(self, chosen):
        fixes = self.found.facts["fixes"]
        return {"rows": [{k: getattr(fixes[key], k) for k in ("playlist", "file", "problem", "entry", "fix", "action", "path", "new_path")} for key in chosen]}
