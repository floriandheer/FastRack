"""
Traktor Sync Library - reading the iTunes library and bringing the DJ Library folder up to date.
"""

import os
import shutil
import xml.etree.ElementTree as ET
import urllib.parse
import subprocess
import tempfile

from shared_musicbee_playlists import merge_track_ids
from traktor_sync_config import VALID_EXTENSIONS, source_changed_since_export


class LibraryUpdateMixin:
    """Analyzes the library, maps source to target paths and copies tracks."""

    def get_track_title(self, track_path):
        """Extract track title from audio file metadata using ffprobe"""
        try:
            process_args = self.get_subprocess_args()
            
            # Use ffprobe to extract metadata
            result = subprocess.run([
                "ffprobe",
                "-v", "quiet",
                "-show_entries", "format_tags=title",
                "-of", "csv=p=0",
                track_path
            ], **process_args)
            
            if result.returncode == 0 and result.stdout:
                title = result.stdout.decode('utf-8').strip()
                if title and title != "N/A":
                    return self.sanitize_filename(title)
            
            # Fallback: try different tag variations
            for tag in ["TITLE", "Title", "title"]:
                result = subprocess.run([
                    "ffprobe",
                    "-v", "quiet",
                    "-show_entries", f"format_tags={tag}",
                    "-of", "csv=p=0",
                    track_path
                ], **process_args)
                
                if result.returncode == 0 and result.stdout:
                    title = result.stdout.decode('utf-8').strip()
                    if title and title != "N/A":
                        return self.sanitize_filename(title)
            
            # If no title found, return None to use original filename
            return None
            
        except Exception as e:
            self.append_to_text_widget(self.sync_text, f"Warning: Could not extract title from {os.path.basename(track_path)}: {e}\n")
            return None

    def sanitize_filename(self, title):
        """Sanitize track title for use as filename"""
        # Remove or replace invalid filename characters
        invalid_chars = '<>:"/\\|?*'
        sanitized = title
        
        for char in invalid_chars:
            sanitized = sanitized.replace(char, '')
        
        # Replace multiple spaces with single space
        sanitized = ' '.join(sanitized.split())
        
        # Remove leading/trailing spaces and dots
        sanitized = sanitized.strip('. ')

        # Limit length to avoid filesystem issues
        if len(sanitized) > 200:
            sanitized = sanitized[:200].strip()

        # If sanitization results in empty string, return None
        if not sanitized:
            return None

        return sanitized

    def analyze_library(self, xml_path, debug_missing=True):
        """
        Analyze the iTunes library XML and extract the selected playlists and their tracks.
        This is a complete rewrite of get_playlist_tracks to properly extract all needed data.
        """
        self.append_to_text_widget(self.analysis_text, f"Analyzing iTunes XML: {xml_path}...\n")
        
        try:
            # Check if we already parsed the XML in load_playlists
            if self.itunes_root is None:
                with open(xml_path, 'r', encoding='utf-8') as f:
                    self.itunes_root = ET.fromstring(f.read())
        except Exception as e:
            self.append_to_text_widget(self.analysis_text, f"Error parsing XML: {e}\n")
            return [], [], {}, {}

        # Get the main dictionary element
        library_dict = next((child for child in self.itunes_root if child.tag == 'dict'), None)
        if library_dict is None:
            self.append_to_text_widget(self.analysis_text, "Invalid iTunes XML structure: missing main dict\n")
            return [], [], {}, {}

        # First, extract all tracks from the library
        tracks_metadata = {}
        tracks_to_copy = []
        track_ids_to_paths = {}
        
        # Find the Tracks dictionary
        tracks_element = None
        for i in range(len(library_dict)):
            if library_dict[i].tag == 'key' and library_dict[i].text == 'Tracks':
                if i + 1 < len(library_dict) and library_dict[i + 1].tag == 'dict':
                    tracks_element = library_dict[i + 1]
                break
                
        if tracks_element is None:
            self.append_to_text_widget(self.analysis_text, "No tracks found in iTunes XML\n")
            return [], [], {}, {}
            
        # Process all tracks
        self.append_to_text_widget(self.analysis_text, "Processing tracks from iTunes library...\n")
        total_tracks = 0
        valid_tracks = 0
        
        # Extract track data
        for i in range(0, len(tracks_element), 2):
            if i+1 >= len(tracks_element):
                break
                
            if tracks_element[i].tag == 'key' and tracks_element[i+1].tag == 'dict':
                track_id = tracks_element[i].text
                track_dict = tracks_element[i+1]
                
                # Create a dictionary to store this track's metadata
                track_data = {}
                location = None
                file_path = None
                
                # Extract all properties for this track
                for j in range(0, len(track_dict), 2):
                    if j+1 >= len(track_dict):
                        break
                        
                    if track_dict[j].tag == 'key':
                        key = track_dict[j].text
                        value_element = track_dict[j+1]
                        
                        # Store the value based on its type
                        if value_element.tag == 'string':
                            track_data[key] = value_element.text
                        elif value_element.tag == 'integer':
                            # Use safe conversion for integers
                            try:
                                track_data[key] = self.safe_int_conversion(value_element.text)
                            except:
                                track_data[key] = 0
                        elif value_element.tag == 'date':
                            track_data[key] = value_element.text
                        elif value_element.tag == 'true':
                            track_data[key] = True
                        elif value_element.tag == 'false':
                            track_data[key] = False
                        
                        # If this is a location, decode the URL
                        if key == 'Location' and value_element.text:
                            location = value_element.text
                            if location.startswith("file://localhost/"):
                                file_path = urllib.parse.unquote(location.replace("file://localhost/", ""))
                            elif location.startswith("file:///"):
                                file_path = urllib.parse.unquote(location.replace("file:///", ""))
                            else:
                                file_path = urllib.parse.unquote(location)
                                if file_path.startswith("file://"):
                                    file_path = file_path.replace("file://", "")

                            # Convert to Windows path format
                            file_path = file_path.replace("/", "\\")
                
                total_tracks += 1
                
                # Store this track's metadata using its ID
                track_id_num = str(track_data.get('Track ID', ''))  # Make sure it's a string
                if track_id_num:
                    tracks_metadata[track_id_num] = track_data
                    
                    # If this track has a valid location, store it
                    if file_path:
                        track_data['file_path'] = file_path
                        track_data['exists'] = os.path.isfile(file_path)
                        track_data['location'] = location
                        file_ext = os.path.splitext(file_path)[1].lower()
                        track_data['extension'] = file_ext
                        
                        # Check if this is a valid audio file that we want to copy
                        if file_ext in VALID_EXTENSIONS and os.path.isfile(file_path):
                            valid_tracks += 1
                            track_ids_to_paths[track_id_num] = file_path
                
                # Log progress every 500 tracks
                if total_tracks % 500 == 0:
                    self.append_to_text_widget(
                        self.analysis_text, 
                        f"Processed {total_tracks} tracks ({valid_tracks} valid)...\n"
                    )
        
        self.append_to_text_widget(
            self.analysis_text, 
            f"Found {valid_tracks} valid audio tracks out of {total_tracks} total tracks\n"
        )
        
        # Now extract the selected playlists
        selected_playlist_data = []
        selected_playlists = self.get_selected_playlists()
        
        self.append_to_text_widget(
            self.analysis_text,
            f"Selected playlists to process: {', '.join(selected_playlists)}\n"
        )
        doctor_extras = getattr(self, '_doctor_extras', {})
        if doctor_extras:
            self.append_to_text_widget(
                self.analysis_text,
                f"Playlist doctor: adding {sum(len(v) for v in doctor_extras.values())} resolved track(s) "
                f"to {len(doctor_extras)} playlist(s)\n"
            )
        
        # Find the Playlists array
        playlists_element = None
        for i in range(len(library_dict)):
            if library_dict[i].tag == 'key' and library_dict[i].text == 'Playlists':
                if i + 1 < len(library_dict) and library_dict[i + 1].tag == 'array':
                    playlists_element = library_dict[i + 1]
                break
                
        if playlists_element is None:
            self.append_to_text_widget(self.analysis_text, "No playlists found in iTunes XML\n")
            return [], [], {}, {}
        
        # Process playlists
        self.append_to_text_widget(self.analysis_text, "Processing playlists...\n")
        missing_tracks = {}
        playlist_count = 0

        # Build mapping of track_id -> ALL playlist names (for comment metadata)
        track_id_to_all_playlists = {}

        for playlist_dict in playlists_element:
            if playlist_dict.tag != 'dict':
                continue
                
            # Extract playlist metadata
            playlist_data = {}
            playlist_items = []
            
            for j in range(0, len(playlist_dict), 2):
                if j+1 >= len(playlist_dict):
                    break
                    
                if playlist_dict[j].tag == 'key':
                    key = playlist_dict[j].text
                    value_element = playlist_dict[j+1]
                    
                    if key == 'Name' and value_element.tag == 'string':
                        playlist_data['Name'] = value_element.text
                    elif key == 'Playlist ID' and value_element.tag == 'integer':
                        # Use safe conversion
                        try:
                            playlist_data['ID'] = self.safe_int_conversion(value_element.text)
                        except:
                            playlist_data['ID'] = 0
                    elif key == 'Playlist Items' and value_element.tag == 'array':
                        # Extract all track IDs in this playlist
                        for item_dict in value_element:
                            if item_dict.tag == 'dict':
                                for k in range(0, len(item_dict), 2):
                                    if k+1 >= len(item_dict):
                                        break
                                    if item_dict[k].text == 'Track ID' and item_dict[k+1].tag == 'integer':
                                        # Use safe conversion
                                        try:
                                            track_id = str(self.safe_int_conversion(item_dict[k+1].text))
                                            playlist_items.append(track_id)
                                        except:
                                            # Just skip problematic track IDs
                                            pass
            
            playlist_name = playlist_data.get('Name', 'Unknown')
            playlist_id = playlist_data.get('ID', 'Unknown')
            playlist_items = merge_track_ids(playlist_items, getattr(self, '_doctor_extras', {}).get(playlist_name, []))

            # Add all tracks to the track_id -> playlists mapping (for ALL playlists, not just selected)
            # Skip system playlists like Library, Music, etc.
            system_playlists = ["Library", "Music", "Downloaded", "Podcasts", "Audiobooks", "Movies", "TV Shows"]
            if playlist_name not in system_playlists and playlist_items:
                for track_id in playlist_items:
                    if track_id not in track_id_to_all_playlists:
                        track_id_to_all_playlists[track_id] = []
                    if playlist_name not in track_id_to_all_playlists[track_id]:
                        track_id_to_all_playlists[track_id].append(playlist_name)

            # Check if this playlist should be included based on our selection
            if playlist_name in selected_playlists:
                playlist_count += 1
                valid_tracks_in_playlist = 0
                missing_tracks_in_playlist = 0
                
                # Add the valid tracks from this playlist to our list of tracks to copy
                for track_id in playlist_items:
                    if track_id in track_ids_to_paths:
                        # This is a valid track - add it to our copy list
                        track_path = track_ids_to_paths[track_id]
                        tracks_to_copy.append(track_path)
                        valid_tracks_in_playlist += 1
                        # Debug: log each track being added
                        if playlist_name == "Bew" or len(playlist_items) <= 10:  # Log for test playlists
                            track_name = tracks_metadata.get(track_id, {}).get('Name', 'Unknown')
                            self.append_to_text_widget(
                                self.analysis_text,
                                f"  + Adding track ID {track_id}: {track_name} -> {os.path.basename(track_path)}\n"
                            )
                    else:
                        # This track is missing or invalid - track for debugging
                        missing_tracks_in_playlist += 1
                        if debug_missing:
                            if track_id not in missing_tracks:
                                if track_id in tracks_metadata:
                                    track_info = tracks_metadata[track_id]
                                    missing_tracks[track_id] = {
                                        'name': track_info.get('Name', 'Unknown'),
                                        'artist': track_info.get('Artist', 'Unknown'),
                                        'playlists': [playlist_name]
                                    }
                                else:
                                    missing_tracks[track_id] = {
                                        'error': "Track ID not found in library",
                                        'playlists': [playlist_name]
                                    }
                            else:
                                missing_tracks[track_id]['playlists'].append(playlist_name)
                
                # Store information about this playlist
                selected_playlist_data.append({
                    'name': playlist_name,
                    'id': playlist_id,
                    'track_ids': playlist_items
                })
                
                self.append_to_text_widget(
                    self.analysis_text,
                    f"✓ Playlist: {playlist_name} (ID: {playlist_id}) with {len(playlist_items)} tracks " + 
                    f"({valid_tracks_in_playlist} valid, {missing_tracks_in_playlist} missing)\n"
                )
            else:
                self.append_to_text_widget(self.analysis_text, f"- Skipping playlist: {playlist_name}\n")
        
        self._restore_traktor_referenced(tracks_metadata, track_ids_to_paths, selected_playlist_data, tracks_to_copy)

        # Remove duplicates from tracks_to_copy
        tracks_before_dedup = len(tracks_to_copy)
        tracks_to_copy = list(set(tracks_to_copy))
        tracks_after_dedup = len(tracks_to_copy)

        if tracks_before_dedup != tracks_after_dedup:
            self.append_to_text_widget(
                self.analysis_text,
                f"\nRemoved {tracks_before_dedup - tracks_after_dedup} duplicate track references " +
                f"({tracks_before_dedup} → {tracks_after_dedup} unique tracks)\n"
            )
        
        self.append_to_text_widget(
            self.analysis_text, 
            f"\nSelected {playlist_count} playlists with {len(tracks_to_copy)} unique valid tracks\n"
        )
        
        # Report on missing tracks
        if debug_missing and missing_tracks:
            self.append_to_text_widget(self.analysis_text, "\n==== MISSING TRACKS ANALYSIS ====\n")
            self.append_to_text_widget(self.analysis_text, f"Total missing tracks: {len(missing_tracks)}\n")
            
            # Categorize missing tracks
            no_location_count = 0
            file_not_found_count = 0
            unsupported_format_count = 0
            other_error_count = 0
            
            for track_id, info in missing_tracks.items():
                if "error" in info:
                    other_error_count += 1
                elif track_id in tracks_metadata:
                    track_info = tracks_metadata[track_id]
                    if 'Location' not in track_info:
                        no_location_count += 1
                    elif not track_info.get('exists', False):
                        file_not_found_count += 1
                    elif track_info.get('extension') not in VALID_EXTENSIONS:
                        unsupported_format_count += 1
                    else:
                        other_error_count += 1
                else:
                    other_error_count += 1
            
            self.append_to_text_widget(self.analysis_text, f"  - Tracks with no file location: {no_location_count}\n")
            self.append_to_text_widget(self.analysis_text, f"  - Files not found on disk: {file_not_found_count}\n")
            self.append_to_text_widget(self.analysis_text, f"  - Unsupported file formats: {unsupported_format_count}\n")
            self.append_to_text_widget(self.analysis_text, f"  - Other errors: {other_error_count}\n\n")
            
            # If detailed debugging is enabled, show more info
            if self.debug_var.get():
                self.append_to_text_widget(self.analysis_text, "Detailed missing tracks information:\n")
                for track_id, info in missing_tracks.items():
                    track_name = info.get("name", "Unknown")
                    artist = info.get("artist", "Unknown")
                    playlists = ", ".join(info.get("playlists", []))
                    
                    if "error" in info:
                        self.append_to_text_widget(self.analysis_text, 
                            f"Track ID {track_id}: {info['error']} (Playlists: {playlists})\n")
                    elif track_id in tracks_metadata:
                        track_info = tracks_metadata[track_id]
                        if 'Location' not in track_info:
                            self.append_to_text_widget(self.analysis_text, 
                                f"'{track_name}' by {artist} has no file location (Playlists: {playlists})\n")
                        elif not track_info.get('exists', False):
                            self.append_to_text_widget(self.analysis_text, 
                                f"'{track_name}' by {artist} - file not found: {track_info.get('file_path', 'Unknown')} (Playlists: {playlists})\n")
                        elif track_info.get('extension') not in VALID_EXTENSIONS:
                            self.append_to_text_widget(self.analysis_text, 
                                f"'{track_name}' by {artist} - unsupported format: {track_info.get('extension', 'Unknown')} (Playlists: {playlists})\n")
                        else:
                            self.append_to_text_widget(self.analysis_text,
                                f"'{track_name}' by {artist} - unknown error (Playlists: {playlists})\n")

        # Convert track_id -> playlists mapping to source_path -> playlists mapping
        source_path_to_playlists = {}
        for track_id, playlist_names in track_id_to_all_playlists.items():
            if track_id in tracks_metadata:
                file_path = tracks_metadata[track_id].get('file_path')
                if file_path:
                    source_path_to_playlists[file_path] = playlist_names

        self.append_to_text_widget(self.analysis_text,
            f"Built playlist membership info for {len(source_path_to_playlists)} tracks\n")

        return selected_playlist_data, tracks_to_copy, tracks_metadata, source_path_to_playlists

    def create_path_mapping(self, tracks, dj_library, convert_to_flac=True):
        """
        Create a mapping from original file paths to destination DJ library paths
        without actually copying files. Used in export-xml-only mode.
        """
        file_mapping = {}

        for track_path in tracks:
            try:
                file_ext = os.path.splitext(track_path)[1].lower()
                original_base_name = os.path.splitext(os.path.basename(track_path))[0]

                # Extract track title from metadata
                track_title = self.get_track_title(track_path)
                base_name = track_title if track_title else original_base_name

                # Determine destination extension
                dest_ext = ".flac" if convert_to_flac and file_ext != '.flac' else file_ext
                dest_path = os.path.join(dj_library, base_name + dest_ext)
                original_dest_path = dest_path

                # Handle filename conflicts with OTHER tracks in current session.
                # Mirror update_dj_library's " -01"/" -02" numbering so paths match
                # the files the original sync actually wrote to disk. Do NOT renumber
                # just because the file exists — in export-xml-only mode every
                # mapped file is expected to already be on disk.
                if dest_path in file_mapping.values() and dest_path != file_mapping.get(track_path):
                    # Renumber the first occurrence to " -01"
                    name_without_ext = os.path.splitext(original_dest_path)[0]
                    for src_path, dst_path in file_mapping.items():
                        if dst_path == original_dest_path:
                            file_mapping[src_path] = f"{name_without_ext} -01{dest_ext}"
                            break

                    # Find the next available "-NN" suffix for this track
                    counter = 2
                    dest_path = f"{name_without_ext} -{counter:02d}{dest_ext}"
                    while dest_path in file_mapping.values() and dest_path != file_mapping.get(track_path):
                        counter += 1
                        dest_path = f"{name_without_ext} -{counter:02d}{dest_ext}"

                file_mapping[track_path] = dest_path

            except Exception as e:
                self.append_to_text_widget(self.sync_text,
                    f"Warning: Could not create mapping for {os.path.basename(track_path)}: {e}\n")
                # Fall back to simple path mapping
                file_mapping[track_path] = os.path.join(dj_library, os.path.basename(track_path))

        return file_mapping

    def update_dj_library(self, tracks, dj_library, skip_existing=True, convert_to_flac=True, preserve_album_art=True, source_path_to_playlists=None):
        """Update the DJ Library by copying tracks and optionally converting to FLAC with album art.
        If source_path_to_playlists is provided, writes playlist names to FLAC comment metadata."""
        if source_path_to_playlists is None:
            source_path_to_playlists = {}
        self.append_to_text_widget(self.sync_text, f"Updating {dj_library} with {len(tracks)} tracks...\n")
        if not tracks:
            self.append_to_text_widget(self.sync_text, "No tracks to copy!\n")
            return [], {}

        if not os.path.exists(dj_library):
            os.makedirs(dj_library)
            self.append_to_text_widget(self.sync_text, f"Created DJ Library directory: {dj_library}\n")

        copied_count = 0
        converted_count = 0
        skipped_count = 0
        refreshed_count = 0
        skipped_flac_count = 0
        error_count = 0
        album_art_embedded_count = 0
        comment_metadata_count = 0
        synced_tracks = []
        
        # Create a mapping from original file path to DJ library path
        file_mapping = {}
        
        total_tracks = len(tracks)
        track_list = list(tracks)

        # Create a temporary directory for album art operations in the DJ Library location
        # This ensures it's on the same drive with sufficient space
        temp_dir = tempfile.mkdtemp(dir=dj_library)
        
        try:
            for i, track_path in enumerate(track_list):
                try:
                    file_ext = os.path.splitext(track_path)[1].lower()
                    original_base_name = os.path.splitext(os.path.basename(track_path))[0]
                    
                    # Extract track title from metadata
                    track_title = self.get_track_title(track_path)
                    base_name = track_title if track_title else original_base_name
                    
                    dest_ext = ".flac" if convert_to_flac and file_ext != '.flac' else file_ext
                    dest_path = os.path.join(dj_library, base_name + dest_ext)

                    # Handle filename conflicts with OTHER tracks in current session
                    # When duplicates exist, ALL instances get numbered starting from -01
                    original_dest_path = dest_path

                    # Check if this filename is already used by another track in this session
                    if dest_path in file_mapping.values() and dest_path != file_mapping.get(track_path):
                        # Find the first track that's using this base name (without number)
                        first_track_path = None
                        for src_path, dst_path in file_mapping.items():
                            if dst_path == original_dest_path:
                                first_track_path = src_path
                                break

                        # Rename the first occurrence to add -01
                        if first_track_path:
                            name_without_ext = os.path.splitext(original_dest_path)[0]
                            new_first_dest = f"{name_without_ext} -01{dest_ext}"
                            old_first_dest = file_mapping[first_track_path]

                            # Update the mapping
                            file_mapping[first_track_path] = new_first_dest

                            # If the file was already copied, rename it on disk
                            if os.path.exists(old_first_dest) and not os.path.exists(new_first_dest):
                                try:
                                    os.rename(old_first_dest, new_first_dest)
                                    self.append_to_text_widget(
                                        self.sync_text,
                                        f"→ Renumbered first occurrence: {os.path.basename(new_first_dest)}\n"
                                    )
                                except Exception as e:
                                    self.append_to_text_widget(
                                        self.sync_text,
                                        f"⚠ Could not rename {os.path.basename(old_first_dest)}: {e}\n"
                                    )

                        # Now find the next available number for this track
                        counter = 2  # Start from -02 since first one is now -01
                        name_without_ext = os.path.splitext(original_dest_path)[0]
                        dest_path = f"{name_without_ext} -{counter:02d}{dest_ext}"

                        # Keep incrementing until we find an unused number
                        while dest_path in file_mapping.values() and dest_path != file_mapping.get(track_path):
                            counter += 1
                            dest_path = f"{name_without_ext} -{counter:02d}{dest_ext}"

                        self.append_to_text_widget(
                            self.sync_text,
                            f"→ Numbered duplicate: {os.path.basename(dest_path)}\n"
                        )

                    # NOW check if file already exists and we should skip it (from previous run) - unless the
                    # source was modified after that copy was written: then it is exported again.
                    source_changed = (skip_existing and os.path.exists(dest_path)
                                      and source_changed_since_export(track_path, dest_path))
                    if os.path.exists(dest_path) and skip_existing and not source_changed:
                        # File exists and we want to skip - use the existing file
                        file_mapping[track_path] = dest_path
                        synced_tracks.append(dest_path)
                        skipped_count += 1

                        # Still check for missing album art even though the audio
                        # itself is being skipped - otherwise a track that once
                        # lost its art (e.g. a transient ffmpeg failure) stays
                        # art-less forever, since skip_existing means it's never
                        # reprocessed again.
                        if preserve_album_art and dest_path.lower().endswith('.flac') \
                                and not self.flac_has_embedded_art(dest_path):
                            if self.add_missing_album_art(track_path, dest_path, temp_dir):
                                album_art_embedded_count += 1

                        # Log the skip
                        self.append_to_text_widget(
                            self.sync_text,
                            f"⊳ Skipping track {i+1}/{total_tracks}: {base_name} (file already exists)\n"
                        )

                        if i % 20 == 0 or i+1 == total_tracks:
                            progress_pct = (i + 1) * 100 / total_tracks
                            self.status_var.set(f"Processing track {i+1}/{total_tracks} ({progress_pct:.1f}%)")
                            self.append_to_text_widget(
                                self.sync_text,
                                f"Progress: {i+1}/{total_tracks} tracks processed ({skipped_count} skipped, {copied_count} copied)\n"
                            )
                        continue  # Skip to next track
                    
                    # Add this mapping regardless of whether we copy the file
                    file_mapping[track_path] = dest_path
                    synced_tracks.append(dest_path)
                    
                    is_flac = file_ext == '.flac'
                    
                    progress_pct = (i + 1) * 100 / total_tracks
                    if track_title:
                        progress_msg = f"Processing track {i+1}/{total_tracks} ({progress_pct:.1f}%): {track_title}\n"
                    else:
                        progress_msg = f"Processing track {i+1}/{total_tracks} ({progress_pct:.1f}%): {os.path.basename(track_path)}\n"
                    self.status_var.set(f"Processing track {i+1}/{total_tracks} ({progress_pct:.1f}%)")
                    
                    if source_changed:
                        refreshed_count += 1
                        self.append_to_text_widget(
                            self.sync_text,
                            f"{progress_msg}\u21bb Source changed since the last export, replacing: {os.path.basename(dest_path)}\n")
                    elif os.path.exists(dest_path):
                        # File exists but skip_existing is False - log and continue
                        self.append_to_text_widget(self.sync_text, f"{progress_msg}File already exists, will overwrite: {os.path.basename(dest_path)}\n")
                    
                    # Copy or convert the file (either it doesn't exist, or we're overwriting)
                    if is_flac or not convert_to_flac:
                        # For FLAC files or when not converting, copy directly but potentially add album art
                        if is_flac and preserve_album_art and convert_to_flac:
                            self.append_to_text_widget(
                                self.sync_text, 
                                f"{progress_msg}Copying FLAC file with album art check: {os.path.basename(track_path)}\n"
                            )
                            success = self.copy_with_album_art(track_path, dest_path, temp_dir)
                            if success:
                                album_art_embedded_count += 1
                        else:
                            self.append_to_text_widget(
                                self.sync_text, 
                                f"{progress_msg}Copying directly: {os.path.basename(track_path)}\n"
                            )
                            shutil.copy2(track_path, dest_path)
                        
                        copied_count += 1
                        if is_flac:
                            skipped_flac_count += 1

                        # Write playlist names to FLAC comment metadata if destination is FLAC
                        if dest_path.lower().endswith('.flac') and track_path in source_path_to_playlists:
                            playlist_names = source_path_to_playlists[track_path]
                            if self.write_flac_comment_metadata(dest_path, playlist_names, temp_dir):
                                comment_metadata_count += 1
                                self.append_to_text_widget(
                                    self.sync_text,
                                    f"  → Added playlist info to comment: {', '.join(playlist_names)}\n"
                                )
                    elif convert_to_flac:
                        self.append_to_text_widget(
                            self.sync_text, 
                            f"{progress_msg}Converting to FLAC: {os.path.basename(track_path)}\n"
                        )
                        success, has_art = self.convert_to_flac(track_path, dest_path, temp_dir, preserve_album_art)
                        if success:
                            converted_count += 1
                            copied_count += 1
                            if has_art:
                                album_art_embedded_count += 1
                            self.append_to_text_widget(
                                self.sync_text,
                                f"✓ Conversion to FLAC complete for: {os.path.basename(track_path)}\n"
                            )
                            # Write playlist names to FLAC comment metadata
                            if track_path in source_path_to_playlists:
                                playlist_names = source_path_to_playlists[track_path]
                                if self.write_flac_comment_metadata(dest_path, playlist_names, temp_dir):
                                    comment_metadata_count += 1
                                    self.append_to_text_widget(
                                        self.sync_text,
                                        f"  → Added playlist info to comment: {', '.join(playlist_names)}\n"
                                    )
                        else:
                            self.append_to_text_widget(
                                self.sync_text,
                                f"⚠ Conversion failed, falling back to regular copy for {os.path.basename(track_path)}\n"
                            )
                            try:
                                # Fall back to copying the original format
                                dest_path = os.path.join(dj_library, base_name + file_ext)
                                file_mapping[track_path] = dest_path  # Update the mapping
                                shutil.copy2(track_path, dest_path)
                                copied_count += 1
                            except Exception as e:
                                self.append_to_text_widget(self.sync_text, f"✗ Fallback copy also failed: {str(e)}\n")
                                error_count += 1
                except Exception as e:
                    self.append_to_text_widget(self.sync_text, f"✗ Error processing {track_path}: {e}\n")
                    error_count += 1
        finally:
            # Clean up temporary directory
            try:
                shutil.rmtree(temp_dir)
            except:
                pass
        
        self.append_to_text_widget(self.sync_text, f"\n=== UPDATE SUMMARY ===\n")
        self.append_to_text_widget(self.sync_text, f"Total tracks processed: {total_tracks}\n")
        self.append_to_text_widget(self.sync_text, f"Files copied: {copied_count}\n")
        self.append_to_text_widget(self.sync_text, f"Files converted to FLAC: {converted_count}\n")
        self.append_to_text_widget(self.sync_text, f"Files with album art embedded: {album_art_embedded_count}\n")
        self.append_to_text_widget(self.sync_text, f"Files with playlist info in comment: {comment_metadata_count}\n")
        self.append_to_text_widget(self.sync_text, f"Files skipped (already exist): {skipped_count}\n")
        self.append_to_text_widget(self.sync_text, f"Files replaced (source changed since export): {refreshed_count}\n")
        self.append_to_text_widget(self.sync_text, f"FLAC files copied directly: {skipped_flac_count}\n")
        self.append_to_text_widget(self.sync_text, f"Errors encountered: {error_count}\n")
        self.append_to_text_widget(self.sync_text, f"Total files in DJ Library: {len(os.listdir(dj_library))}\n")
        self.append_to_text_widget(self.sync_text, f"=====================\n\n")
        return synced_tracks, file_mapping
