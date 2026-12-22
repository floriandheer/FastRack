"""
Traktor Sync Changes - what is new, changed or removed since the last export.
"""

import os
import datetime
import tkinter as tk
from tkinter import messagebox
import xml.etree.ElementTree as ET
import urllib.parse

from shared_traktor_keep import (
    KEEP_PLAYLIST_NAME, find_collection_nml, load_refs, match_to_library, missing_referenced,
    move_to_quarantine, norm_name,
)
from traktor_sync_config import source_changed_since_export
from shared_logging import get_logger

logger = get_logger("traktor_sync")


class LibraryChangesMixin:
    """Counts new and changed tracks, removes dropped ones and protects those Traktor still uses."""

    def _get_traktor_refs(self, dj_library):
        """Traktor collection entries/playlist references for dj_library, read once per sync. None if unavailable."""
        cache = getattr(self, '_traktor_refs_cache', None)
        if cache and cache[0] == dj_library:
            return cache[1]
        settings = self.config_manager.settings
        nml_path = settings.traktor_collection_path or find_collection_nml()
        refs = None
        if nml_path and os.path.isfile(nml_path):
            try:
                refs = load_refs(nml_path, dj_library)
                saved = datetime.datetime.fromtimestamp(os.path.getmtime(nml_path)).strftime("%Y-%m-%d %H:%M")
                self.append_to_text_widget(
                    self.sync_text,
                    f"Traktor collection: {nml_path} (last saved {saved}); "
                    f"{len(refs.playlist_refs)} DJ Library file(s) referenced by Traktor playlists\n")
            except Exception as e:
                logger.warning(f"Could not read Traktor collection {nml_path}: {e}")
                self.append_to_text_widget(self.sync_text, f"Warning: could not read Traktor collection: {e}\n")
        self._traktor_refs_cache = (dj_library, refs)
        return refs

    def _restore_traktor_referenced(self, tracks_metadata, track_ids_to_paths, selected_playlist_data, tracks_to_copy):
        """Bring back DJ Library files that a Traktor playlist references but that are missing on disk."""
        settings = self.config_manager.settings
        dj_library = self.dj_library_var.get()
        if not settings.protect_traktor_referenced or not dj_library:
            return
        refs = self._get_traktor_refs(dj_library)
        if refs is None:
            return
        existing = os.listdir(dj_library) if os.path.isdir(dj_library) else []
        missing = missing_referenced(refs, existing)
        if not missing:
            self.append_to_text_widget(self.analysis_text, "Traktor keep-list: nothing missing\n")
            return

        library = [
            (tid, md.get('Artist') or '', md.get('Name') or '', md.get('Album') or '')
            for tid, md in tracks_metadata.items() if tid in track_ids_to_paths
        ]
        matched, unmatched = match_to_library(missing, library)

        # Files are named after the track title and duplicates get renumbered per session, so a restored
        # track whose title equals another track's in this sync could rename files Traktor already points at.
        selected_set = set(tracks_to_copy)
        path_to_tid = {path: tid for tid, path in track_ids_to_paths.items()}
        name_counts = {}
        for path in selected_set:
            key = norm_name(tracks_metadata.get(path_to_tid.get(path), {}).get('Name') or '')
            name_counts[key] = name_counts.get(key, 0) + 1

        keep_ids = []
        collisions = []
        for entry in missing:
            tid = matched.get(norm_name(entry.file))
            if tid is None:
                continue
            source = track_ids_to_paths[tid]
            if source in selected_set:
                self._keep_expected[source] = entry.file
                continue
            key = norm_name(tracks_metadata.get(tid, {}).get('Name') or '')
            if name_counts.get(key):
                collisions.append(entry)
                continue
            name_counts[key] = 1
            self._keep_expected[source] = entry.file
            selected_set.add(source)
            tracks_to_copy.append(source)
            keep_ids.append(tid)
        if keep_ids:
            selected_playlist_data.append({'name': KEEP_PLAYLIST_NAME, 'id': 0, 'track_ids': keep_ids})

        self.append_to_text_widget(
            self.analysis_text,
            f"Traktor keep-list: {len(missing)} file(s) referenced by Traktor playlists are missing; "
            f"restoring {len(keep_ids)} from MusicBee\n")
        for entry in collisions:
            self.append_to_text_widget(
                self.analysis_text,
                f"  ! not restoring '{entry.file}': another track in this sync has the same title "
                f"(add it to a synced playlist to restore it)\n")
        for entry, reason in unmatched:
            where = ", ".join(refs.playlist_refs.get(norm_name(entry.file), []))
            self.append_to_text_widget(
                self.analysis_text, f"  ! cannot restore '{entry.file}' ({reason}); in Traktor playlist(s): {where}\n")

    def _report_keep_names(self, file_mapping):
        """Warn when a restored file was written under a different name than Traktor expects."""
        for source, expected in self._keep_expected.items():
            dest = file_mapping.get(source)
            if dest and norm_name(os.path.basename(dest)) != norm_name(expected):
                self.append_to_text_widget(
                    self.sync_text,
                    f"Note: Traktor expects '{expected}' but the file is '{os.path.basename(dest)}' - relink it in Traktor\n")

    def delete_removed_tracks(self, dj_library, export_xml_path):
        """Delete tracks in DJ Library that are not referenced in the exported XML.

        Files a Traktor playlist still references are kept; with quarantine_removed the rest are
        moved to <DJ Library>\\_Removed\\<date> instead of being deleted."""
        deleted_count = 0
        settings = self.config_manager.settings
        traktor_refs = self._get_traktor_refs(dj_library) if settings.protect_traktor_referenced else None
        protected = traktor_refs.playlist_refs if traktor_refs else {}
        date_label = datetime.date.today().isoformat()
        kept_count = 0

        if not dj_library or not os.path.exists(dj_library):
            return deleted_count

        if not export_xml_path or not os.path.exists(export_xml_path):
            self.append_to_text_widget(self.sync_text, "Warning: Export XML not found, skipping delete step.\n")
            return deleted_count

        # Parse the exported XML to get all tracks that are actually referenced
        active_files = set()
        try:
            with open(export_xml_path, 'r', encoding='utf-8') as f:
                export_root = ET.fromstring(f.read())

            # Get the main dictionary element
            export_dict = next((child for child in export_root if child.tag == 'dict'), None)
            if export_dict is None:
                self.append_to_text_widget(self.sync_text, "Warning: Invalid export XML structure, skipping delete step.\n")
                return deleted_count

            # Find the Tracks dictionary in the exported XML
            tracks_element = None
            for i in range(len(export_dict)):
                if export_dict[i].tag == 'key' and export_dict[i].text == 'Tracks':
                    if i + 1 < len(export_dict) and export_dict[i + 1].tag == 'dict':
                        tracks_element = export_dict[i + 1]
                    break

            if tracks_element is not None:
                # Extract all track locations from the exported XML
                for i in range(0, len(tracks_element), 2):
                    if i+1 >= len(tracks_element):
                        break

                    if tracks_element[i].tag == 'key' and tracks_element[i+1].tag == 'dict':
                        track_dict = tracks_element[i+1]

                        # Look for the Location field
                        for j in range(0, len(track_dict), 2):
                            if j+1 >= len(track_dict):
                                break

                            if track_dict[j].tag == 'key' and track_dict[j].text == 'Location':
                                location = track_dict[j+1].text
                                if location:
                                    # Extract filename from the location URL
                                    # Locations in export XML point to DJ Library files
                                    filename = os.path.basename(urllib.parse.unquote(location))
                                    active_files.add(filename)
                                break

            self.append_to_text_widget(self.sync_text, f"Found {len(active_files)} active track(s) in exported XML\n")

        except Exception as e:
            self.append_to_text_widget(self.sync_text, f"Error reading export XML: {e}\n")
            self.append_to_text_widget(self.sync_text, "Skipping delete step to avoid data loss.\n")
            return deleted_count

        # Get all files currently in DJ Library
        try:
            existing_files = os.listdir(dj_library)

            for existing_file in existing_files:
                # Skip special folders (legacy _Removed, etc.)
                if existing_file.startswith('_'):
                    continue

                file_path = os.path.join(dj_library, existing_file)

                # Skip if not a file
                if not os.path.isfile(file_path):
                    continue

                if existing_file not in active_files:
                    referenced_by = protected.get(norm_name(existing_file))
                    if referenced_by:
                        self.append_to_text_widget(
                            self.sync_text,
                            f"Kept (still in Traktor playlist {', '.join(referenced_by[:3])}): {existing_file}\n")
                        kept_count += 1
                    elif settings.quarantine_removed:
                        move_to_quarantine(file_path, dj_library, date_label)
                        self.append_to_text_widget(self.sync_text, f"Moved to _Removed: {existing_file}\n")
                        deleted_count += 1
                    else:
                        os.remove(file_path)
                        self.append_to_text_widget(self.sync_text, f"Deleted: {existing_file}\n")
                        deleted_count += 1

        except Exception as e:
            self.append_to_text_widget(self.sync_text, f"Error deleting tracks: {e}\n")

        if kept_count:
            self.append_to_text_widget(
                self.sync_text, f"\nKept {kept_count} file(s) that Traktor playlists still reference\n")
        if deleted_count > 0:
            verb = "Moved to _Removed" if settings.quarantine_removed else "Deleted"
            self.append_to_text_widget(self.sync_text, f"\n{verb} {deleted_count} removed track(s) from {dj_library}\n")
        else:
            self.append_to_text_widget(self.sync_text, "No orphaned tracks to delete.\n")

        return deleted_count

    def count_new_tracks(self, track_locations, debug=False, return_details=False):
        """Count how many tracks from the given list don't exist in the DJ Library

        Args:
            track_locations: List of track file paths to check
            debug: Enable debug output
            return_details: If True, return (count, list_of_new_track_info)

        Returns:
            If return_details=False: int (count of new tracks)
            If return_details=True: tuple (count, list of dicts with track info)
        """
        dj_library = self.dj_library_var.get()
        if not dj_library or not os.path.exists(dj_library):
            # If DJ Library doesn't exist, all tracks are new
            if return_details:
                return len(track_locations), []
            return len(track_locations)

        convert_to_flac = self.convert_flac_var.get()
        new_count = 0
        new_tracks_details = []

        # Get list of existing files in DJ Library (for faster lookup)
        try:
            existing_files = set(os.listdir(dj_library))
        except:
            existing_files = set()

        if debug:
            print(f"\n=== DEBUG: Checking {len(track_locations)} tracks ===")
            print(f"DJ Library: {dj_library}")
            print(f"Existing files in DJ Library: {len(existing_files)}")
            print(f"Convert to FLAC: {convert_to_flac}")

        for track_path in track_locations:
            try:
                if not os.path.exists(track_path):
                    # Track source file doesn't exist, skip it
                    if debug:
                        print(f"SKIP (doesn't exist): {track_path}")
                    continue

                file_ext = os.path.splitext(track_path)[1].lower()
                original_base_name = os.path.splitext(os.path.basename(track_path))[0]

                # Extract track title from metadata (same logic as in update_dj_library)
                track_title = self.get_track_title(track_path)
                base_name = track_title if track_title else original_base_name

                # Determine destination extension
                dest_ext = ".flac" if convert_to_flac and file_ext != '.flac' else file_ext
                dest_filename = base_name + dest_ext

                # Check if file doesn't exist in DJ Library
                is_new = dest_filename not in existing_files
                if is_new:
                    new_count += 1
                    if return_details:
                        new_tracks_details.append({
                            'source_path': track_path,
                            'source_filename': os.path.basename(track_path),
                            'dest_filename': dest_filename,
                            'track_title': track_title if track_title else original_base_name
                        })

                if debug:
                    status = "NEW" if is_new else "EXISTS"
                    print(f"{status}: {os.path.basename(track_path)} -> {dest_filename}")
            except Exception as e:
                # If we can't determine, count it as new
                new_count += 1
                if debug:
                    print(f"ERROR (counted as new): {track_path} - {e}")

        if debug:
            print(f"=== Total NEW tracks: {new_count} ===\n")

        if return_details:
            return new_count, new_tracks_details
        return new_count

    def find_changed_sources(self, track_locations):
        """Tracks already exported whose source file was modified after the exported copy was written."""
        dj_library = self.dj_library_var.get()
        if not dj_library or not os.path.isdir(dj_library):
            return []
        convert_to_flac = self.convert_flac_var.get()
        changed = []
        for track_path in track_locations:
            try:
                if not os.path.exists(track_path):
                    continue
                file_ext = os.path.splitext(track_path)[1].lower()
                base_name = self.get_track_title(track_path) or os.path.splitext(os.path.basename(track_path))[0]
                dest_ext = ".flac" if convert_to_flac and file_ext != '.flac' else file_ext
                dest_path = os.path.join(dj_library, base_name + dest_ext)
                if os.path.exists(dest_path) and source_changed_since_export(track_path, dest_path):
                    changed.append({
                        'source_path': track_path,
                        'dest_filename': os.path.basename(dest_path),
                        'source_time': os.path.getmtime(track_path),
                        'export_time': os.path.getmtime(dest_path),
                    })
            except Exception:
                continue
        return sorted(changed, key=lambda c: c['dest_filename'].casefold())

    def calculate_new_tracks_for_selected(self):
        """Calculate new track counts only for selected playlists (button handler)"""
        # Check if playlists are loaded
        if not self.all_playlists:
            messagebox.showwarning("Warning", "Please load playlists first!")
            return

        # Check if there's an existing export XML file
        export_xml = self.export_xml_var.get()
        if not export_xml or not os.path.exists(export_xml):
            messagebox.showinfo("Info", "No existing DJ Library XML found. All tracks will be new when you sync.")
            return

        # Get selected playlists
        selected_playlists = self.get_selected_playlists()
        if not selected_playlists:
            messagebox.showwarning("Warning", "No playlists selected!")
            return

        # Get the library dict
        if not hasattr(self, 'itunes_root') or self.itunes_root is None:
            messagebox.showerror("Error", "iTunes library data not loaded!")
            return

        library_dict = next((child for child in self.itunes_root if child.tag == 'dict'), None)
        if library_dict is None:
            messagebox.showerror("Error", "Invalid iTunes XML structure!")
            return

        self.status_var.set("Step 1/3: Extracting track locations from iTunes library...")
        self.root.update_idletasks()

        # First, extract track ID to location mapping from the library
        track_id_to_location = {}

        # Find the Tracks dictionary
        tracks_element = None
        for i in range(len(library_dict)):
            if library_dict[i].tag == 'key' and library_dict[i].text == 'Tracks':
                if i + 1 < len(library_dict) and library_dict[i + 1].tag == 'dict':
                    tracks_element = library_dict[i + 1]
                break

        if tracks_element is None:
            messagebox.showerror("Error", "No tracks found in iTunes XML!")
            return

        # Extract track locations with progress
        total_track_elements = len(tracks_element) // 2
        for i in range(0, len(tracks_element), 2):
            if i+1 >= len(tracks_element):
                break

            # Update progress every 100 tracks
            if i % 200 == 0:
                progress = (i // 2) + 1
                self.status_var.set(f"Step 1/3: Extracting track locations ({progress}/{total_track_elements})...")
                self.root.update_idletasks()

            if tracks_element[i].tag == 'key' and tracks_element[i+1].tag == 'dict':
                track_id = tracks_element[i].text
                track_dict = tracks_element[i+1]

                # Find the Location key
                for j in range(0, len(track_dict), 2):
                    if j+1 >= len(track_dict):
                        break

                    if track_dict[j].tag == 'key' and track_dict[j].text == 'Location':
                        location = track_dict[j+1].text
                        if location:
                            # Decode the file:// URL
                            try:
                                from urllib.parse import unquote, urlparse
                                parsed = urlparse(location)
                                file_path = unquote(parsed.path)
                                # Fix Windows paths
                                if file_path.startswith('/') and ':' in file_path:
                                    file_path = file_path[1:]
                                if os.path.exists(file_path):
                                    track_id_to_location[track_id] = file_path
                            except:
                                pass
                        break

        self.status_var.set(f"Step 2/3: Mapping playlist tracks...")
        self.root.update_idletasks()

        # Calculate new track counts ONLY for selected playlists
        total_selected = len(selected_playlists)
        total_new_found = 0

        # Clear the analysis tab for new tracks details
        self.analysis_text.delete(1.0, tk.END)
        self.analysis_text.insert(tk.END, "=" * 80 + "\n")
        self.analysis_text.insert(tk.END, "NEW TRACKS ANALYSIS\n")
        self.analysis_text.insert(tk.END, "=" * 80 + "\n\n")

        # Collect all track locations from selected playlists for later comparison
        all_selected_track_locations = set()

        for idx, playlist_name in enumerate(selected_playlists, 1):
            # Update progress for each playlist
            self.status_var.set(f"Step 3/3: Checking new tracks ({idx}/{total_selected}): {playlist_name[:30]}...")
            self.root.update_idletasks()

            playlist_info = self.playlist_data.get(playlist_name, {})
            track_ids = playlist_info.get('track_ids', [])

            # Get locations for these track IDs
            track_locations = [track_id_to_location[tid] for tid in track_ids if tid in track_id_to_location]

            # Add to the set of all selected tracks
            all_selected_track_locations.update(track_locations)

            # Count how many are new and get details (enable debug for first playlist only)
            debug_enabled = (idx == 1)
            new_count, new_tracks_details = self.count_new_tracks(track_locations, debug=debug_enabled, return_details=True)
            self.playlist_data[playlist_name]['new_track_count'] = new_count
            total_new_found += new_count

            # Add details to the analysis tab
            if new_count > 0:
                self.analysis_text.insert(tk.END, f"\n{playlist_name}\n")
                self.analysis_text.insert(tk.END, "-" * len(playlist_name) + "\n")
                self.analysis_text.insert(tk.END, f"New tracks: {new_count}\n\n")

                for track in new_tracks_details:
                    self.analysis_text.insert(tk.END, f"  • {track['track_title']}\n")
                    self.analysis_text.insert(tk.END, f"    Source: {track['source_filename']}\n")
                    self.analysis_text.insert(tk.END, f"    Will be saved as: {track['dest_filename']}\n\n")

        # Tracks whose source file was replaced or edited after they were exported
        self.status_var.set("Checking for changed source files...")
        self.root.update_idletasks()
        changed_sources = self.find_changed_sources(sorted(all_selected_track_locations))
        self.analysis_text.insert(tk.END, "\n" + "=" * 80 + "\n")
        self.analysis_text.insert(tk.END, "CHANGED TRACKS (source file modified after it was exported)\n")
        self.analysis_text.insert(tk.END, "=" * 80 + "\n\n")
        if changed_sources:
            stamp = lambda t: datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")
            for track in changed_sources:
                self.analysis_text.insert(tk.END, f"  \u2022 {track['dest_filename']}\n")
                self.analysis_text.insert(tk.END, f"    Source: {track['source_path']}  (modified {stamp(track['source_time'])})\n")
                self.analysis_text.insert(tk.END, f"    Exported copy written {stamp(track['export_time'])}\n\n")
            self.analysis_text.insert(tk.END, "These are replaced in the DJ Library the next time you run the sync.\n")
        else:
            self.analysis_text.insert(tk.END, "None - every exported copy is newer than its source.\n")

        # Now check for removed tracks (orphaned files in DJ Library)
        self.analysis_text.insert(tk.END, "\n" + "=" * 80 + "\n")
        self.analysis_text.insert(tk.END, "REMOVED TRACKS (No longer in selected playlists)\n")
        self.analysis_text.insert(tk.END, "=" * 80 + "\n\n")

        dj_library = self.dj_library_var.get()
        removed_tracks = []

        if dj_library and os.path.exists(dj_library):
            self.status_var.set("Checking for removed tracks...")
            self.root.update_idletasks()

            # Get all files currently in DJ Library
            try:
                existing_files = os.listdir(dj_library)
                convert_to_flac = self.convert_flac_var.get()

                # For each file in DJ Library, check if it corresponds to any selected track
                for existing_file in existing_files:
                    if existing_file.startswith('_'):  # Skip special folders
                        continue

                    file_path = os.path.join(dj_library, existing_file)
                    if not os.path.isfile(file_path):
                        continue

                    # Check if this file corresponds to any track in our selected playlists
                    is_orphaned = True
                    for track_location in all_selected_track_locations:
                        # Calculate what this track would be named
                        file_ext = os.path.splitext(track_location)[1].lower()
                        original_base_name = os.path.splitext(os.path.basename(track_location))[0]
                        track_title = self.get_track_title(track_location)
                        base_name = track_title if track_title else original_base_name
                        dest_ext = ".flac" if convert_to_flac and file_ext != '.flac' else file_ext
                        expected_filename = base_name + dest_ext

                        if existing_file == expected_filename:
                            is_orphaned = False
                            break

                    if is_orphaned:
                        removed_tracks.append(existing_file)

            except Exception as e:
                self.analysis_text.insert(tk.END, f"Error checking for removed tracks: {e}\n\n")

        if removed_tracks:
            self.analysis_text.insert(tk.END, f"Found {len(removed_tracks)} orphaned file(s) in DJ Library:\n\n")
            for track_file in sorted(removed_tracks):
                self.analysis_text.insert(tk.END, f"  • {track_file}\n")
            self.analysis_text.insert(tk.END, f"\nThese files will be deleted when you run the sync.\n")
        else:
            self.analysis_text.insert(tk.END, "No orphaned tracks found. DJ Library is in sync with selected playlists.\n")

        # Add summary at the end
        self.analysis_text.insert(tk.END, "\n" + "=" * 80 + "\n")
        self.analysis_text.insert(tk.END, f"SUMMARY:\n")
        self.analysis_text.insert(tk.END, f"  New tracks: {total_new_found}\n")
        self.analysis_text.insert(tk.END, f"  Changed tracks (replaced on next sync): {len(changed_sources)}\n")
        self.analysis_text.insert(tk.END, f"  Removed tracks: {len(removed_tracks)}\n")
        self.analysis_text.insert(tk.END, "=" * 80 + "\n")

        # Refresh the display
        self.filter_playlists()
        self.status_var.set(f"Calculated new tracks for {total_selected} playlist(s) - Found {total_new_found} new tracks total")

        # Show a message box with the results and switch to the Library Analysis tab
        messagebox.showinfo("Calculation Complete",
                          f"Checked {total_selected} playlist(s)\nFound {total_new_found} new tracks total\n"
                          f"Found {len(changed_sources)} track(s) whose source changed since export\n\n"
                          f"See 'Library Analysis' tab for full details")

        # Switch to the Library Analysis tab
        self.results_notebook.select(0)
