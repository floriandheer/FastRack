"""
Traktor Sync Tags - refresh playlist and genre tags on files that were already exported.

A normal sync skips files that exist, so their COMMENT (playlist names) and GENRE
stay as they were on the day of the export. This brings them up to date in place,
without copying audio.
"""

import os
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox

from shared_logging import get_logger
from shared_playlist_doctor_dialog import run_preflight as run_doctor_preflight
from traktor_sync_config import source_changed_since_export

logger = get_logger("traktor_sync")


def _genres(values):
    """Genre names, whether stored as several tags or as one 'A; B' value."""
    return [g.strip() for v in values for g in v.split(";") if g.strip()]


class TagRefreshMixin:
    """The Update Tags button and its background run."""

    def start_tag_update(self):
        if self.importing or self.syncing:
            messagebox.showerror("Error", "A sync or import is currently running - wait for it to finish first.")
            return

        itunes_xml = self.itunes_xml_var.get()
        dj_library = self.dj_library_var.get()
        if not itunes_xml or not os.path.exists(itunes_xml):
            messagebox.showerror("Error", "iTunes XML file not found!")
            return
        if not dj_library or not os.path.isdir(dj_library):
            messagebox.showerror("Error", "DJ Library folder not found. Run a sync first.")
            return
        selected_playlists = self.get_selected_playlists()
        if not selected_playlists:
            messagebox.showerror("Error", "No playlists selected!")
            return
        missing = [tool for tool in ("metaflac", "ffprobe") if not shutil.which(tool)]
        if missing:
            messagebox.showerror("Error", f"Updating tags needs {' and '.join(missing)}, not found in your PATH.")
            return

        # Same playlist repairs as a sync, or repaired tracks would lose that playlist from their comment.
        doctor_extras = run_doctor_preflight(
            self.root, self.itunes_root, itunes_xml, selected_playlists, self.config_manager.settings,
            interactive=not self.headless)
        if doctor_extras is None:
            return
        self._doctor_extras = doctor_extras

        for button in (self.sync_btn, self.export_xml_btn, self.update_tags_btn):
            button.config(state=tk.DISABLED)
        self.cancel_btn.config(state=tk.NORMAL)
        self.syncing = True
        self.cancel_requested = False
        for text in (self.analysis_text, self.sync_text, self.xml_text):
            text.delete(1.0, tk.END)

        threading.Thread(target=self._tag_update_process,
                         args=(itunes_xml, dj_library, self.convert_flac_var.get(), self.debug_var.get()),
                         daemon=True).start()

    def _tag_update_process(self, itunes_xml, dj_library, convert_to_flac, debug_missing):
        try:
            self._traktor_refs_cache = None
            self._keep_expected = {}
            self.status_var.set("Analyzing iTunes Library...")
            self.results_notebook.select(0)
            _playlists, tracks, tracks_metadata, source_path_to_playlists = self.analyze_library(
                itunes_xml, debug_missing)

            self.results_notebook.select(1)
            counts = self.update_existing_metadata(
                tracks, dj_library, convert_to_flac, source_path_to_playlists, tracks_metadata)
            self.counts = {"updated": counts["updated"], "up to date": counts["unchanged"], "failed": counts["errors"]}
            title = "Tag Update Cancelled" if self.cancel_requested else "Tags Updated"
            self.status_var.set(f"{title}: {counts['updated']} file(s) changed")
            message = f"{counts['updated']} file(s) updated, {counts['unchanged']} already up to date."
            if counts["errors"]:
                message += f"\n{counts['errors']} could not be updated - see Sync Progress."
            self.root.after(0, lambda: messagebox.showinfo(title, message))
        except Exception as e:
            error_msg = f"Error while updating tags: {e}"
            logger.exception(error_msg)
            self.append_to_text_widget(self.sync_text, f"\n{error_msg}\n")
            self.status_var.set("Error while updating tags")
            self.root.after(0, lambda: messagebox.showerror("Tag Update Error", error_msg))
        finally:
            self.syncing = self.cancel_requested = False
            self.root.after(0, self.enable_buttons)

    def read_flac_tags(self, flac_path):
        """{'COMMENT': [...], 'GENRE': [...]} of a FLAC file, or None if it can't be read."""
        try:
            result = subprocess.run(
                ["metaflac", "--show-tag=COMMENT", "--show-tag=GENRE", flac_path], **self.get_subprocess_args())
            if result.returncode != 0:
                return None
            tags = {"COMMENT": [], "GENRE": []}
            current = None
            for line in result.stdout.decode("utf-8").splitlines():
                name, sep, value = line.partition("=")
                if sep and name.upper() in tags:
                    current = tags[name.upper()]
                    current.append(value)
                elif current:
                    current[-1] += "\n" + line     # a value that spans lines
            return tags
        except (OSError, UnicodeDecodeError):
            return None

    def write_flac_genre_metadata(self, flac_path, genre):
        """Write genre to the FLAC GENRE metadata field using metaflac"""
        try:
            result = subprocess.run(
                ["metaflac", "--remove-tag=GENRE", f"--set-tag=GENRE={genre}", flac_path],
                **self.get_subprocess_args())
            return result.returncode == 0
        except OSError:
            return False

    def update_existing_metadata(self, tracks, dj_library, convert_to_flac, source_path_to_playlists, tracks_metadata):
        """Bring COMMENT (playlist names) and GENRE of already exported FLAC files in line with the
        iTunes XML. Returns the counts. Stops early on Cancel."""
        def log(message):
            self.append_to_text_widget(self.sync_text, message + "\n")

        counts = dict(updated=0, unchanged=0, not_exported=0, pending=0, errors=0)
        log(f"Updating tags of exported FLAC files in {dj_library}...")

        plan = self.create_path_mapping(tracks, dj_library, convert_to_flac)
        if self.cancel_requested:
            log("Cancelled.")
        genres = {m["file_path"]: m.get("Genre") for m in tracks_metadata.values() if m.get("file_path")}

        for i, (source, dest) in enumerate(plan.items()):
            if self.cancel_requested:
                log("Cancelled.")
                break
            if i % 20 == 0:
                self.status_var.set(f"Updating tags: {i + 1}/{len(plan)}")
            name = os.path.basename(dest)
            if not dest.lower().endswith(".flac") or not os.path.isfile(dest):
                counts["not_exported"] += 1
                continue
            if source_changed_since_export(source, dest):
                # Writing now would make the old copy look newer than its source, and the next sync
                # would no longer replace it. That sync writes the playlist names anyway.
                counts["pending"] += 1
                log(f"Skipped, the source changed and the next sync replaces it: {name}")
                continue

            current = self.read_flac_tags(dest)
            if current is None:
                counts["errors"] += 1
                log(f"Could not read the tags: {name}")
                continue
            playlists = source_path_to_playlists.get(source) or []
            genre = genres.get(source)
            changes, ok = [], True
            if playlists and current["COMMENT"] != [", ".join(playlists)]:
                ok = self.write_flac_comment_metadata(dest, playlists, None)
                changes.append(f"playlists: {', '.join(playlists)}")
            if ok and genre and _genres(current["GENRE"]) != _genres([genre]):
                ok = self.write_flac_genre_metadata(dest, genre)
                changes.append(f"genre: {genre}")
            if not ok:
                counts["errors"] += 1
                log(f"Could not write the tags (is the file open in Traktor?): {name}")
            elif changes:
                counts["updated"] += 1
                log(f"{name} - {'; '.join(changes)}")
            else:
                counts["unchanged"] += 1

        log("\n=== TAG UPDATE SUMMARY ===\n"
            f"Updated: {counts['updated']}\n"
            f"Already up to date: {counts['unchanged']}\n"
            f"Not exported yet, or not FLAC: {counts['not_exported']}\n"
            f"Waiting for the next sync (source changed): {counts['pending']}\n"
            f"Errors: {counts['errors']}")
        return counts
