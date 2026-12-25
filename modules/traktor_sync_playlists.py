"""
Traktor Sync Playlists - loading, filtering and selecting playlists, and selection presets.
"""

import os
import tkinter as tk
from tkinter import messagebox, ttk
import xml.etree.ElementTree as ET
from typing import Optional, Dict, List, Any

from shared_playlist_doctor_dialog import show_check as show_doctor_check
from traktor_sync_config import DEFAULT_PRESET_NAME


AUTO_GENERATED = {"Library", "Music", "Liked Songs", "Recently Added", "Top 100 Most Played", "Recently Played", "My Top Rated"}


def _pairs(element):
    """The (key, value element) pairs of a <dict>."""
    return [(element[i].text, element[i + 1]) for i in range(0, len(element) - 1, 2) if element[i].tag == 'key']


def playlists_in(itunes_root):
    """[(name, what is known about it)] of an iTunes XML, in its order. None when it has no playlists at all."""
    library = next((child for child in itunes_root if child.tag == 'dict'), None)
    if library is None:
        return None
    array = next((library[i + 1] for i in range(len(library) - 1)
                  if library[i].tag == 'key' and library[i].text == 'Playlists' and library[i + 1].tag == 'array'), None)
    if array is None:
        return None
    found = []
    for playlist in array:
        if playlist.tag != 'dict':
            continue
        values = dict(_pairs(playlist))
        name = values['Name'].text if 'Name' in values else None
        if not name:
            continue
        items = values.get('Playlist Items')
        items = items if items is not None and items.tag == 'array' else ()
        track_ids = [value.text for item in items if item.tag == 'dict' for key, value in _pairs(item) if key == 'Track ID' and value.text]
        master, smart = 'Master' in values, 'Smart Info' in values
        kind = ("Master" if master else "System" if name in AUTO_GENERATED or name.startswith("Top 25 ") else "Smart" if smart else "User")
        found.append((name, {'id': values['Playlist ID'].text if 'Playlist ID' in values else None, 'track_count': len(items),
                             'track_ids': track_ids, 'type': kind, 'is_smart': smart, 'is_master': master, 'is_folder': 'Folder' in values,
                             'new_track_count': 0}))       # calculated later
    return found


class PlaylistSelectionMixin:
    """The playlist list, its selection and presets."""

    def update_selection_mode(self):
        """Update the UI when selection mode changes"""
        self.update_selection_summary()

    def update_selection_summary(self):
        """Update the selection summary text"""
        if not self.all_playlists:
            self.selection_summary.set("No playlists loaded")
            return

        selected_items = self.playlist_tree.selection()
        total_playlists = len(self.all_playlists)
        selected_count = len(selected_items)

        # Calculate total new tracks (only if XML exists)
        export_xml = self.export_xml_var.get()
        has_existing_xml = export_xml and os.path.exists(export_xml)

        playlists_to_process = self.get_selected_playlists()
        total_new_tracks = 0
        total_tracks = 0
        for playlist_name in playlists_to_process:
            playlist_info = self.playlist_data.get(playlist_name, {})
            total_new_tracks += playlist_info.get('new_track_count', 0)
            total_tracks += playlist_info.get('track_count', 0)

        if self.selection_mode.get() == "include":
            if selected_count == 0:
                self.selection_summary.set(f"⚠️ No playlists selected (0/{total_playlists})")
            else:
                if has_existing_xml:
                    self.selection_summary.set(f"✓ Will sync {selected_count}/{total_playlists} playlists ({total_new_tracks} new tracks of {total_tracks} total)")
                else:
                    self.selection_summary.set(f"✓ Will sync {selected_count}/{total_playlists} playlists ({total_tracks} total tracks)")
        else:  # exclude mode
            processed_count = total_playlists - selected_count
            if selected_count == 0:
                if has_existing_xml:
                    self.selection_summary.set(f"✓ Will sync all {total_playlists} playlists ({total_new_tracks} new tracks of {total_tracks} total)")
                else:
                    self.selection_summary.set(f"✓ Will sync all {total_playlists} playlists ({total_tracks} total tracks)")
            else:
                if has_existing_xml:
                    self.selection_summary.set(f"✓ Will sync {processed_count}/{total_playlists} playlists (excluding {selected_count}) - {total_new_tracks} new tracks of {total_tracks} total")
                else:
                    self.selection_summary.set(f"✓ Will sync {processed_count}/{total_playlists} playlists (excluding {selected_count}) - {total_tracks} total tracks")
        
        # Update button states
        if hasattr(self, 'sync_btn'):
            if self.selection_mode.get() == "include" and selected_count == 0:
                self.sync_btn.config(state=tk.DISABLED)
                self.export_xml_btn.config(state=tk.DISABLED)
            else:
                self.sync_btn.config(state=tk.NORMAL)
                self.export_xml_btn.config(state=tk.NORMAL)

    def select_all_playlists(self):
        """Select all visible playlists"""
        items = self.playlist_tree.get_children()
        self.playlist_tree.selection_set(items)
        self.update_selection_summary()

    def clear_all_playlists(self):
        """Clear all playlist selections"""
        self.playlist_tree.selection_remove(self.playlist_tree.selection())
        self.update_selection_summary()

    def auto_select_playlists(self):
        """Auto-select playlists (only those starting with numbers 1-9)"""
        self.clear_all_playlists()

        for item in self.playlist_tree.get_children():
            playlist_name = self.playlist_tree.item(item, "text")

            # Only select playlists that start with a digit 1-9
            # Exclude playlists that don't start with a number or start with 0
            if playlist_name and len(playlist_name) > 0:
                first_char = playlist_name[0]
                if first_char.isdigit() and first_char != '0':
                    self.playlist_tree.selection_add(item)

        self.update_selection_summary()

    # ------------------------------------------------------------------
    # Playlist presets
    # ------------------------------------------------------------------

    def _refresh_preset_combo(self, select: Optional[str] = None):
        """Refresh the preset dropdown values from settings."""
        if not hasattr(self, "preset_combo"):
            return
        names = [DEFAULT_PRESET_NAME] + sorted(self.config_manager.settings.playlist_presets.keys())
        self.preset_combo["values"] = names
        if select and select in names:
            self.preset_var.set(select)
        elif self.preset_var.get() not in names:
            self.preset_var.set(DEFAULT_PRESET_NAME)

    def _apply_selection(self, playlists: List[str], mode: str):
        """Apply a (playlists, mode) selection to the tree, logging missing names."""
        self.selection_mode.set(mode if mode in ("include", "exclude") else "include")
        self.clear_all_playlists()

        wanted = set(playlists)
        found = set()
        for item in self.playlist_tree.get_children():
            name = self.playlist_tree.item(item, "text")
            if name in wanted:
                self.playlist_tree.selection_add(item)
                found.add(name)

        missing = sorted(wanted - found)
        if missing and hasattr(self, "sync_text"):
            self.append_to_text_widget(
                self.sync_text,
                f"Preset: skipped {len(missing)} playlist(s) not in current XML: {', '.join(missing)}\n"
            )
        self.update_selection_summary()

    def _load_preset(self):
        """Load the currently selected preset into the playlist tree."""
        name = self.preset_var.get()
        if not name:
            return

        if not self.all_playlists:
            messagebox.showinfo("Load Preset", "Load playlists first, then apply the preset.")
            return

        if name == DEFAULT_PRESET_NAME:
            self.auto_select_playlists()
            self.status_var.set(f"Applied preset: {name}")
            return

        preset = self.config_manager.settings.playlist_presets.get(name)
        if not preset:
            messagebox.showerror("Load Preset", f"Preset '{name}' not found.")
            self._refresh_preset_combo()
            return

        self._apply_selection(preset.get("playlists", []), preset.get("mode", "include"))
        self.status_var.set(f"Applied preset: {name}")

    def _capture_current_selection(self) -> Dict[str, Any]:
        """Capture the current tree selection + mode as a preset payload."""
        selected = [
            self.playlist_tree.item(item, "text")
            for item in self.playlist_tree.selection()
        ]
        return {"playlists": selected, "mode": self.selection_mode.get()}

    def _save_preset_as(self):
        """Prompt for a name and save the current selection as a new preset."""
        from tkinter import simpledialog
        name = simpledialog.askstring("Save Preset", "Preset name:", parent=self.root)
        if not name:
            return
        name = name.strip()
        if not name:
            return
        if name == DEFAULT_PRESET_NAME:
            messagebox.showerror("Save Preset", f"'{DEFAULT_PRESET_NAME}' is reserved.")
            return

        presets = self.config_manager.settings.playlist_presets
        if name in presets:
            if not messagebox.askyesno("Save Preset", f"Preset '{name}' exists. Overwrite?"):
                return

        presets[name] = self._capture_current_selection()
        self.config_manager.save_settings()
        self._refresh_preset_combo(select=name)
        self.status_var.set(f"Saved preset: {name}")

    def _overwrite_preset(self):
        """Save the current selection into the currently selected user preset."""
        name = self.preset_var.get()
        if not name or name == DEFAULT_PRESET_NAME:
            messagebox.showinfo("Save Preset", "Select a saved preset to save into, or use Save As to create a new one.")
            return

        presets = self.config_manager.settings.playlist_presets
        if name not in presets:
            messagebox.showerror("Save Preset", f"Preset '{name}' not found.")
            self._refresh_preset_combo()
            return

        if not messagebox.askyesno("Save Preset", f"Save current selection into '{name}'?"):
            return

        presets[name] = self._capture_current_selection()
        self.config_manager.save_settings()
        self.status_var.set(f"Saved preset: {name}")

    def _delete_preset(self):
        """Delete the currently selected user preset."""
        name = self.preset_var.get()
        if not name or name == DEFAULT_PRESET_NAME:
            messagebox.showinfo("Delete Preset", f"'{DEFAULT_PRESET_NAME}' is built-in and cannot be deleted.")
            return

        presets = self.config_manager.settings.playlist_presets
        if name not in presets:
            self._refresh_preset_combo()
            return

        if not messagebox.askyesno("Delete Preset", f"Delete preset '{name}'?"):
            return

        del presets[name]
        self.config_manager.save_settings()
        self._refresh_preset_combo()
        self.status_var.set(f"Deleted preset: {name}")

    def check_playlists(self):
        """Scan every MusicBee playlist for entries whose file no longer exists."""
        show_doctor_check(self.root, self.itunes_root, self.itunes_xml_var.get(), self.config_manager.settings)

    def preview_selection(self):
        """Show a preview of what will be synced"""
        selected_playlists = self.get_selected_playlists()
        
        if not selected_playlists:
            messagebox.showwarning("No Selection", "No playlists are selected for sync!")
            return
        
        # Create preview window
        preview_window = tk.Toplevel(self.root)
        preview_window.title("Sync Preview")
        preview_window.geometry("500x400")
        preview_window.transient(self.root)
        
        # Create text widget with scrollbar
        text_frame = ttk.Frame(preview_window)
        text_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        preview_text = tk.Text(text_frame, wrap=tk.WORD)
        preview_scroll = ttk.Scrollbar(text_frame, orient="vertical", command=preview_text.yview)
        preview_text.config(yscrollcommand=preview_scroll.set)
        
        preview_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        preview_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        
        # Populate preview
        preview_text.insert(tk.END, f"Sync Preview - {len(selected_playlists)} playlists selected\n")
        preview_text.insert(tk.END, "="*50 + "\n\n")
        
        total_tracks = 0
        for playlist_name in selected_playlists:
            playlist_info = self.playlist_data.get(playlist_name, {})
            track_count = playlist_info.get('track_count', 0)
            playlist_type = playlist_info.get('type', 'Unknown')
            
            preview_text.insert(tk.END, f"• {playlist_name}\n")
            preview_text.insert(tk.END, f"  Type: {playlist_type}, Tracks: {track_count}\n\n")
            total_tracks += track_count
        
        preview_text.insert(tk.END, f"Total tracks across all playlists: {total_tracks}\n")
        preview_text.insert(tk.END, "(Note: Duplicate tracks will only be copied once)")
        
        preview_text.config(state=tk.DISABLED)
        
        # Close button
        ttk.Button(preview_window, text="Close", command=preview_window.destroy).pack(pady=10)

    def filter_playlists(self, *args):
        """Filter displayed playlists based on search term"""
        filter_text = self.filter_var.get().lower()
        
        # Store current selections
        selected_playlists = set()
        for item in self.playlist_tree.selection():
            playlist_name = self.playlist_tree.item(item, "text")
            selected_playlists.add(playlist_name)
        
        # Clear and repopulate treeview
        for item in self.playlist_tree.get_children():
            self.playlist_tree.delete(item)
        
        for playlist_name in self.all_playlists:
            if not filter_text or filter_text in playlist_name.lower():
                playlist_info = self.playlist_data.get(playlist_name, {})
                track_count = playlist_info.get('track_count', 0)
                new_track_count = playlist_info.get('new_track_count', 0)
                playlist_type = playlist_info.get('type', 'User')

                # Show "-" if new track count wasn't calculated (no existing XML)
                export_xml = self.export_xml_var.get()
                if not export_xml or not os.path.exists(export_xml):
                    new_track_display = "-"
                else:
                    new_track_display = new_track_count

                item_id = self.playlist_tree.insert("", "end", text=playlist_name,
                                                   values=(track_count, new_track_display, playlist_type))
                
                # Restore selection if it was selected before
                if playlist_name in selected_playlists:
                    self.playlist_tree.selection_add(item_id)
        
        self.update_selection_summary()
        
        # Bind selection event to update summary
        self.playlist_tree.bind('<<TreeviewSelect>>', lambda e: self.update_selection_summary())

    def get_selected_playlists(self):
        """Get the list of playlists that should be processed based on current selection"""
        selected_items = self.playlist_tree.selection()
        selected_playlists = []
        
        for item in selected_items:
            playlist_name = self.playlist_tree.item(item, "text")
            selected_playlists.append(playlist_name)
        
        if self.selection_mode.get() == "include":
            # Only process selected playlists
            return selected_playlists
        else:
            # Process all playlists except selected ones
            all_visible_playlists = []
            for item in self.playlist_tree.get_children():
                playlist_name = self.playlist_tree.item(item, "text")
                all_visible_playlists.append(playlist_name)
            
            return [p for p in all_visible_playlists if p not in selected_playlists]

    def load_playlists(self, silent=False):
        """Load playlists from iTunes XML into the treeview.

        silent=True suppresses error popups (used by the path-change auto-loader).
        """
        xml_path = self.itunes_xml_var.get()
        if not xml_path or not os.path.exists(xml_path):
            if not silent:
                messagebox.showerror("Error", "Please select a valid iTunes XML file first!")
            return
        
        self.status_var.set("Loading playlists...")
        
        # Clear existing data
        for item in self.playlist_tree.get_children():
            self.playlist_tree.delete(item)
        self.all_playlists = []
        self.playlist_data = {}
        
        try:
            # Parse the XML file and store the root
            with open(xml_path, 'r', encoding='utf-8') as f:
                xml_content = f.read()
                self.itunes_root = ET.fromstring(xml_content)
                
            if next((child for child in self.itunes_root if child.tag == 'dict'), None) is None:
                if not silent:
                    messagebox.showerror("Error", "Invalid iTunes XML format!")
                return

            playlists = playlists_in(self.itunes_root)
            if playlists is not None:
                for name, info in playlists:
                    self.all_playlists.append(name)
                    self.playlist_data[name] = info
                    # new_track_count will be shown as 0 initially
                    self.playlist_tree.insert("", "end", text=name, values=(info['track_count'], 0, info['type']))

                self.status_var.set(f"Loaded {len(self.all_playlists)} playlists")
                self._loaded_xml_path = xml_path
                try:
                    self._loaded_xml_mtime = os.path.getmtime(xml_path)
                except OSError:
                    self._loaded_xml_mtime = None

                active = self.preset_var.get()
                if active and active != DEFAULT_PRESET_NAME and active in self.config_manager.settings.playlist_presets:
                    self._load_preset()
                else:
                    self.auto_select_playlists()  # Auto-select user playlists
                self.filter_playlists()  # Apply initial filtering
            else:
                if not silent:
                    messagebox.showerror("Error", "No playlists found in XML!")
        except Exception as e:
            if not silent:
                messagebox.showerror("Error", f"Failed to load playlists: {str(e)}")
            self.status_var.set("Error loading playlists")
