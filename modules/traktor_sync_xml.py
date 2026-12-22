"""
Traktor Sync XML - writing the XML Traktor imports.
"""

import os
import time
import datetime
import xml.etree.ElementTree as ET
import urllib.parse
import copy


class ExportXmlMixin:
    """Playlist items, Mac paths and the export XML."""

    def safe_int_conversion(self, value):
        """Safely convert a value to an integer, handling decimal points."""
        try:
            # First try direct conversion
            return int(value)
        except ValueError:
            try:
                # If it has a decimal point, convert to float first then int
                return int(float(value))
            except (ValueError, TypeError):
                # If all else fails, return 0 or some default value
                return 0

    def update_playlist_items(self, playlist_dict, valid_track_ids, extra_track_ids=None):
        """
        Update a playlist's items to only include valid tracks.
        extra_track_ids (playlist doctor) are appended when missing from the playlist.
        Returns the number of tracks kept in the playlist.
        """
        playlist_items = None
        playlist_items_index = None
        
        # Find the Playlist Items array
        for i in range(0, len(playlist_dict), 2):
            if i+1 >= len(playlist_dict):
                break
            if playlist_dict[i].tag == 'key' and playlist_dict[i].text == 'Playlist Items':
                if playlist_dict[i+1].tag == 'array':
                    playlist_items = playlist_dict[i+1]
                    playlist_items_index = i+1
                break
        
        if playlist_items is None:
            if not extra_track_ids:
                # No items in this playlist
                return 0
            ET.SubElement(playlist_dict, 'key').text = 'Playlist Items'
            playlist_items = ET.SubElement(playlist_dict, 'array')
            playlist_items_index = len(playlist_dict) - 1

        # Count the valid tracks we keep
        kept_count = 0
        kept_ids = set()
        
        # No need to filter if it's a special playlist like "Library"
        for i in range(len(playlist_dict)):
            if playlist_dict[i].tag == 'key' and playlist_dict[i].text == 'Master':
                # This is a special playlist like Library - keep all items
                return len(playlist_items)
        
        # Create a new array with only valid tracks
        new_items_array = ET.Element('array')
        
        # Process each item
        for item_dict in playlist_items:
            if item_dict.tag != 'dict':
                continue
                
            # Extract the Track ID
            track_id = None
            for i in range(0, len(item_dict), 2):
                if i+1 >= len(item_dict):
                    break
                if item_dict[i].tag == 'key' and item_dict[i].text == 'Track ID':
                    # Get the track ID
                    try:
                        if item_dict[i+1].tag == 'integer':
                            track_id = str(self.safe_int_conversion(item_dict[i+1].text))
                        else:
                            track_id = item_dict[i+1].text
                    except:
                        track_id = str(item_dict[i+1].text)
                    break
            
            if track_id is not None and track_id in valid_track_ids:
                # This track is in our list of valid tracks - keep it
                new_items_array.append(copy.deepcopy(item_dict))
                kept_count += 1
                kept_ids.add(track_id)

        for extra_id in extra_track_ids or []:
            if extra_id in valid_track_ids and extra_id not in kept_ids:
                item = ET.SubElement(new_items_array, 'dict')
                ET.SubElement(item, 'key').text = 'Track ID'
                ET.SubElement(item, 'integer').text = str(extra_id)
                kept_count += 1
                kept_ids.add(extra_id)

        # Replace the items array
        playlist_dict[playlist_items_index] = new_items_array
        
        return kept_count

    def windows_to_mac_path(self, windows_path):
        """Convert a Windows path to Mac path format"""
        # Get the Mac DJ Library base path
        mac_base = self.mac_dj_library_var.get()
        
        # Extract just the filename from the Windows path
        filename = os.path.basename(windows_path)
        
        # Construct Mac path (using forward slashes)
        mac_path = f"{mac_base}/{filename}"
        
        return mac_path

    def create_new_xml(self, original_xml_path, export_xml_path, playlists_data, tracks_metadata, file_mapping, dj_library, export_xml_only=False):
        """
        Create a new iTunes-compatible XML file that only includes the selected playlists
        and points to the correct locations in the DJ Library (or Mac destination paths).
        The file_mapping provides the path translations regardless of export_xml_only mode.
        """
        self.append_to_text_widget(self.xml_text, f"Creating new iTunes XML at {export_xml_path}...\n")
        start_time = time.time()
        
        try:
            # First, load the original XML as text to preserve formatting
            with open(original_xml_path, 'r', encoding='utf-8') as f:
                xml_content = f.read()
                
            # Parse the XML
            tree = ET.fromstring(xml_content)
                    
            # We'll create a deep copy to modify
            new_tree = copy.deepcopy(tree)
            
            # Get the main dict from the new tree
            new_dict = next((child for child in new_tree if child.tag == 'dict'), None)
            if new_dict is None:
                self.append_to_text_widget(self.xml_text, "Invalid iTunes XML format: missing main dict\n")
                return False
                
            # Update application version and date
            current_date = datetime.datetime.now().strftime("%Y-%m-%d")
            # Create iTunes-format timestamp (ISO 8601 format with timezone)
            current_timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            target_os = self.target_os_var.get()
            use_mac_paths = (target_os == "External")

            for i in range(len(new_dict)):
                if new_dict[i].tag == 'key' and new_dict[i].text == 'Application Version':
                    if i+1 < len(new_dict) and new_dict[i+1].tag == 'string':
                        new_dict[i+1].text = f"DJ Export {current_date}"
                elif new_dict[i].tag == 'key' and new_dict[i].text == 'Date':
                    # Update the Date field so Traktor recognizes this as a new/updated library
                    if i+1 < len(new_dict) and new_dict[i+1].tag == 'date':
                        new_dict[i+1].text = current_timestamp
                        self.append_to_text_widget(self.xml_text, f"Updated library Date to: {current_timestamp}\n")
                elif new_dict[i].tag == 'key' and new_dict[i].text == 'Music Folder':
                    if i+1 < len(new_dict) and new_dict[i+1].tag == 'string':
                        # Update music folder path to DJ library
                        if use_mac_paths:
                            # Use Mac path
                            mac_folder = self.mac_dj_library_var.get()
                            if not mac_folder.endswith("/"):
                                mac_folder += "/"
                            new_dict[i+1].text = f"file://{mac_folder}"
                        else:
                            # Use Windows path
                            dj_path = dj_library.replace("\\", "/")
                            if not dj_path.startswith("/"):
                                dj_path = "/" + dj_path
                            if not dj_path.endswith("/"):
                                dj_path += "/"
                            new_dict[i+1].text = f"file://localhost{dj_path}"
            
            # Build a set of track IDs that are in our playlists
            track_ids_to_keep = set()
            for playlist in playlists_data:
                # Ensure all track IDs are strings
                track_ids_to_keep.update([str(track_id) for track_id in playlist['track_ids']])
                
            self.append_to_text_widget(self.xml_text, f"Identified {len(track_ids_to_keep)} unique tracks to keep\n")
                
            # Find the Tracks dictionary and modify it
            tracks_element = None
            tracks_element_index = None
            for i in range(len(new_dict)):
                if new_dict[i].tag == 'key' and new_dict[i].text == 'Tracks':
                    if i+1 < len(new_dict) and new_dict[i+1].tag == 'dict':
                        tracks_element = new_dict[i+1]
                        tracks_element_index = i+1
                    break
                    
            if tracks_element is None:
                self.append_to_text_widget(self.xml_text, "No tracks element found in XML\n")
                return False
                
            # Create a new tracks dictionary with only the tracks we want to keep
            new_tracks_dict = ET.Element('dict')
            tracks_processed = 0
            tracks_kept = 0
            
            # Create a reverse mapping from file paths to their new DJ library paths
            original_to_dj_path = {}
            target_os = self.target_os_var.get()
            use_mac_paths = (target_os == "External")

            if use_mac_paths:
                self.append_to_text_widget(self.xml_text,
                    "Using external device paths in XML for cross-platform transfer\n")

            for orig_path, dj_path in file_mapping.items():
                # Format the paths as URLs
                if use_mac_paths:
                    # Convert Windows path to Mac path
                    mac_path = self.windows_to_mac_path(dj_path)
                    dj_url = f"file://{mac_path}"
                    dj_url = urllib.parse.quote(dj_url, safe='/:')
                else:
                    # Use Windows path
                    dj_url_path = dj_path.replace("\\", "/")
                    if not dj_url_path.startswith("/"):
                        dj_url_path = "/" + dj_url_path
                    dj_url = f"file://localhost{dj_url_path}"
                    dj_url = urllib.parse.quote(dj_url, safe='/:')

                original_to_dj_path[orig_path] = dj_url
                
            # Process all tracks
            for i in range(0, len(tracks_element), 2):
                if i+1 >= len(tracks_element):
                    break
                    
                if tracks_element[i].tag == 'key' and tracks_element[i+1].tag == 'dict':
                    track_id = tracks_element[i].text
                    track_dict = tracks_element[i+1]
                    
                    tracks_processed += 1
                    
                    # Get Track ID from the track dict for proper comparison
                    track_id_from_dict = None
                    for j in range(0, len(track_dict), 2):
                        if j+1 >= len(track_dict):
                            break
                        if track_dict[j].tag == 'key' and track_dict[j].text == 'Track ID':
                            # Safely convert the track ID
                            try:
                                if track_dict[j+1].tag == 'integer':
                                    track_id_from_dict = str(self.safe_int_conversion(track_dict[j+1].text))
                                else:
                                    track_id_from_dict = track_dict[j+1].text
                            except:
                                track_id_from_dict = str(track_dict[j+1].text)
                            break
                    
                    # If we couldn't get the Track ID, use the key as fallback
                    if track_id_from_dict is None:
                        track_id_from_dict = track_id
                    
                    # Check if this track is in our playlists
                    if str(track_id_from_dict) in track_ids_to_keep:
                        track_metadata = tracks_metadata.get(str(track_id_from_dict), {})
                        original_path = track_metadata.get('file_path', '')
                        
                        # Create a copy of this track's dict
                        new_track_dict = copy.deepcopy(track_dict)

                        # If we have location info, update it
                        if original_path and original_path in original_to_dj_path:
                            # Find and update the Location element
                            for j in range(0, len(new_track_dict), 2):
                                if j+1 >= len(new_track_dict):
                                    break
                                if new_track_dict[j].tag == 'key' and new_track_dict[j].text == 'Location':
                                    # Update to the new DJ library path
                                    new_track_dict[j+1].text = original_to_dj_path[original_path]
                                    break
                        
                        # Add this track to our new tracks dictionary
                        new_key = ET.Element('key')
                        new_key.text = track_id
                        new_tracks_dict.append(new_key)
                        new_tracks_dict.append(new_track_dict)
                        tracks_kept += 1
                        
                        # Log progress
                        if tracks_kept % 100 == 0:
                            self.append_to_text_widget(
                                self.xml_text,
                                f"Processed {tracks_processed} tracks, kept {tracks_kept}...\n"
                            )
            
            # Replace the tracks dictionary
            new_dict[tracks_element_index] = new_tracks_dict
            
            self.append_to_text_widget(
                self.xml_text,
                f"Processed {tracks_processed} tracks, kept {tracks_kept} for the selected playlists\n"
            )
            
            # Now update the playlists array
            playlists_element = None
            playlists_element_index = None
            for i in range(len(new_dict)):
                if new_dict[i].tag == 'key' and new_dict[i].text == 'Playlists':
                    if i+1 < len(new_dict) and new_dict[i+1].tag == 'array':
                        playlists_element = new_dict[i+1]
                        playlists_element_index = i+1
                    break
                    
            if playlists_element is None:
                self.append_to_text_widget(self.xml_text, "No playlists element found in XML\n")
                return False
                
            # Create a new playlists array
            new_playlists_array = ET.Element('array')
            playlists_kept = 0
            
            # First, find and keep any system playlists (always needed)
            system_playlists = ["Library", "Music"]
            for playlist_dict in playlists_element:
                if playlist_dict.tag != 'dict':
                    continue
                    
                is_system_playlist = False
                playlist_name = None
                
                for i in range(0, len(playlist_dict), 2):
                    if i+1 >= len(playlist_dict):
                        break
                    if playlist_dict[i].tag == 'key' and playlist_dict[i].text == 'Name':
                        playlist_name = playlist_dict[i+1].text
                        if playlist_name in system_playlists:
                            is_system_playlist = True
                        break
                            
                if is_system_playlist:
                    # Keep this system playlist
                    new_playlist = copy.deepcopy(playlist_dict)
                    
                    # Update the playlist items to only include tracks we're keeping
                    self.update_playlist_items(new_playlist, track_ids_to_keep)
                    
                    new_playlists_array.append(new_playlist)
                    playlists_kept += 1
                    self.append_to_text_widget(self.xml_text, f"Added system playlist: {playlist_name}\n")
            
            # Now add our selected playlists, preserving all their track references
            selected_playlist_names = [p['name'] for p in playlists_data]
            for playlist_dict in playlists_element:
                if playlist_dict.tag != 'dict':
                    continue
                    
                playlist_name = None
                for i in range(0, len(playlist_dict), 2):
                    if i+1 >= len(playlist_dict):
                        break
                    if playlist_dict[i].tag == 'key' and playlist_dict[i].text == 'Name':
                        playlist_name = playlist_dict[i+1].text
                        break
                        
                if playlist_name in selected_playlist_names:
                    # This is one of our selected playlists
                    new_playlist = copy.deepcopy(playlist_dict)
                    
                    # Make sure we're preserving all valid tracks in this playlist
                    # (this ensures tracks appear in all playlists they belong to)
                    track_count = self.update_playlist_items(
                        new_playlist, track_ids_to_keep,
                        getattr(self, '_doctor_extras', {}).get(playlist_name))

                    new_playlists_array.append(new_playlist)
                    playlists_kept += 1
                    self.append_to_text_widget(self.xml_text, f"Added playlist: {playlist_name} with {track_count} tracks\n")
            
            # Replace the playlists array
            new_dict[playlists_element_index] = new_playlists_array
            
            self.append_to_text_widget(
                self.xml_text,
                f"Kept {playlists_kept} playlists in total\n"
            )
            
            # Convert the XML tree to a string and write to the export file
            xml_str = ET.tostring(new_tree, encoding='utf-8')
            
            # Make it human-readable with proper formatting
            xml_pretty = xml_str.decode()
            
            with open(export_xml_path, 'w', encoding='utf-8') as f:
                f.write(xml_pretty)
                
            total_time = time.time() - start_time
            
            summary_msg = (
                f"XML export complete in {total_time:.2f} seconds\n"
                f"Created XML with {tracks_kept} tracks in {playlists_kept} playlists\n"
            )
            
            if use_mac_paths:
                summary_msg += (
                    f"\n{'='*60}\n"
                    f"CROSS-PLATFORM TRANSFER INSTRUCTIONS:\n"
                    f"{'='*60}\n"
                    f"1. Files exported to: {dj_library}\n"
                    f"2. XML created with external device paths at: {export_xml_path}\n"
                    f"3. Copy both the folder and XML to your external device\n"
                    f"4. Place files at: {self.mac_dj_library_var.get()}\n"
                    f"{'='*60}\n"
                )
            
            self.append_to_text_widget(self.xml_text, summary_msg)
            
            return True
            
        except Exception as e:
            self.append_to_text_widget(self.xml_text, f"Error creating XML: {e}\n")
            import traceback
            self.append_to_text_widget(self.xml_text, f"Traceback: {traceback.format_exc()}\n")
            return False
