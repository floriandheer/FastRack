"""
Traktor Sync Audio - tags, album art and format conversion of single audio files.
"""

import os
import shutil
import subprocess
import tempfile


class AudioFilesMixin:
    """Reads and writes FLAC tags and art, and converts files with ffmpeg."""

    def find_album_art(self, track_path):
        """Find album art image in the same folder as the track."""
        track_dir = os.path.dirname(track_path)
        try:
            for f in os.listdir(track_dir):
                if f.lower().endswith(('.jpg', '.jpeg', '.png', '.bmp', '.gif', '.tiff', '.tif', '.webp')):
                    return os.path.join(track_dir, f)
        except OSError:
            pass
        return None

    def read_flac_comment_metadata(self, flac_path):
        """Read the COMMENT metadata field from a FLAC file using metaflac"""
        if not flac_path.lower().endswith('.flac'):
            return None

        try:
            process_args = self.get_subprocess_args()

            # Use metaflac to read COMMENT field
            result = subprocess.run([
                "metaflac",
                "--show-tag=COMMENT",
                flac_path
            ], **process_args)

            if result.returncode == 0 and result.stdout:
                output = result.stdout.decode('utf-8').strip()
                # Output format is "COMMENT=value", extract the value
                if output.startswith("COMMENT="):
                    return output[8:]  # Remove "COMMENT=" prefix

            return None

        except Exception as e:
            return None

    def read_flac_genre_metadata(self, flac_path):
        """Read the GENRE metadata field from a FLAC file using metaflac"""
        if not flac_path.lower().endswith('.flac'):
            return None

        try:
            process_args = self.get_subprocess_args()

            # Use metaflac to read GENRE field
            result = subprocess.run([
                "metaflac",
                "--show-tag=GENRE",
                flac_path
            ], **process_args)

            if result.returncode == 0 and result.stdout:
                output = result.stdout.decode('utf-8').strip()
                # Output format is "GENRE=value", extract the value
                if output.startswith("GENRE="):
                    return output[6:]  # Remove "GENRE=" prefix

            return None

        except Exception as e:
            return None

    def write_flac_genre_metadata(self, flac_path, genre):
        """Write genre to the FLAC GENRE metadata field using metaflac"""
        if not genre or not flac_path.lower().endswith('.flac'):
            return False

        try:
            process_args = self.get_subprocess_args()

            # Use metaflac to write GENRE field
            result = subprocess.run([
                "metaflac",
                "--remove-tag=GENRE",
                f"--set-tag=GENRE={genre}",
                flac_path
            ], **process_args)

            if result.returncode == 0:
                return True
            else:
                return False

        except Exception as e:
            return False

    def write_flac_comment_metadata(self, flac_path, playlist_names, temp_dir):
        """Write playlist names to the FLAC COMMENT metadata field using metaflac"""
        if not playlist_names or not flac_path.lower().endswith('.flac'):
            return False

        try:
            # Join playlist names with comma separator
            comment_value = ", ".join(playlist_names)

            process_args = self.get_subprocess_args()

            # Use metaflac to directly write to COMMENT field (avoids FFmpeg field mapping issues)
            # First remove any existing COMMENT and DESCRIPTION tags
            result = subprocess.run([
                "metaflac",
                "--remove-tag=COMMENT",
                "--remove-tag=DESCRIPTION",
                f"--set-tag=COMMENT={comment_value}",
                flac_path
            ], **process_args)

            if result.returncode == 0:
                return True
            else:
                return False

        except Exception as e:
            self.append_to_text_widget(self.sync_text, f"Warning: Could not write comment metadata to {os.path.basename(flac_path)}: {e}\n")
            return False

    def update_existing_metadata(self, tracks, dj_library, convert_to_flac, source_path_to_playlists, tracks_metadata):
        """Update FLAC metadata for existing files in the DJ Library with current playlist and genre information from iTunes XML"""
        self.append_to_text_widget(self.sync_text, f"Updating metadata for existing FLAC files in {dj_library}...\n")

        if not tracks:
            return 0

        updated_count = 0
        skipped_count = 0
        unchanged_count = 0
        error_count = 0
        total_tracks = len(tracks)

        # Create a temporary directory for metadata operations in the DJ Library location
        # This ensures it's on the same drive with sufficient space
        temp_dir = tempfile.mkdtemp(dir=dj_library)

        try:
            for i, track_path in enumerate(tracks):
                # Show progress periodically
                if (i + 1) % 100 == 0:
                    progress_pct = (i + 1) * 100 / total_tracks
                    self.status_var.set(f"Checking metadata: {i+1}/{total_tracks} ({progress_pct:.1f}%)")

                try:
                    # Get the destination path (same logic as in create_path_mapping/update_dj_library)
                    file_ext = os.path.splitext(track_path)[1].lower()
                    original_base_name = os.path.splitext(os.path.basename(track_path))[0]

                    # Extract track title from metadata
                    track_title = self.get_track_title(track_path)
                    base_name = track_title if track_title else original_base_name

                    # Determine destination extension
                    dest_ext = ".flac" if convert_to_flac and file_ext != '.flac' else file_ext
                    dest_path = os.path.join(dj_library, base_name + dest_ext)

                    # Handle filename conflicts - check for numbered variants
                    # If the base file doesn't exist, look for -01, -02, etc.
                    actual_dest_path = None
                    if os.path.exists(dest_path):
                        actual_dest_path = dest_path
                    else:
                        # Check for conflict-renamed versions
                        for counter in range(1, 100):  # Check up to 99
                            numbered_path = os.path.join(dj_library, f"{base_name} -{counter:02d}{dest_ext}")
                            if os.path.exists(numbered_path):
                                actual_dest_path = numbered_path
                                break

                    # Check if file exists and is FLAC
                    if actual_dest_path and actual_dest_path.lower().endswith('.flac'):
                        # Get playlist names and genre for this track from iTunes XML
                        playlist_names = source_path_to_playlists.get(track_path, [])

                        # Find the track metadata by matching the file path
                        itunes_genre = None
                        for track_id, metadata in tracks_metadata.items():
                            if metadata.get('file_path') == track_path:
                                itunes_genre = metadata.get('Genre')
                                break

                        # Read current metadata from FLAC file
                        current_comment = self.read_flac_comment_metadata(actual_dest_path)
                        current_genre = self.read_flac_genre_metadata(actual_dest_path)

                        # Prepare new metadata values
                        new_comment = ", ".join(playlist_names) if playlist_names else None
                        new_genre = itunes_genre

                        # Check if either comment or genre needs updating
                        comment_needs_update = (new_comment and current_comment != new_comment)
                        genre_needs_update = (new_genre and current_genre != new_genre)

                        if comment_needs_update or genre_needs_update:
                            # Update metadata that has changed
                            if comment_needs_update:
                                if not self.write_flac_comment_metadata(actual_dest_path, playlist_names, temp_dir):
                                    error_count += 1

                            if genre_needs_update:
                                if not self.write_flac_genre_metadata(actual_dest_path, new_genre):
                                    error_count += 1

                            updated_count += 1
                            if updated_count % 50 == 0:
                                progress_pct = (i + 1) * 100 / total_tracks
                                self.status_var.set(f"Updating metadata: {i+1}/{total_tracks} ({progress_pct:.1f}%)")
                                self.append_to_text_widget(
                                    self.sync_text,
                                    f"Progress: {updated_count} updated, {unchanged_count} unchanged, {skipped_count} skipped\n"
                                )
                        else:
                            # Metadata is already correct
                            unchanged_count += 1
                    else:
                        # File doesn't exist or is not FLAC
                        skipped_count += 1

                except Exception as e:
                    error_count += 1
                    self.append_to_text_widget(
                        self.sync_text,
                        f"Error updating metadata for {os.path.basename(track_path)}: {e}\n"
                    )

            # Final summary
            self.append_to_text_widget(
                self.sync_text,
                f"\nMetadata update summary:\n"
                f"  - Updated: {updated_count} files (playlist info changed)\n"
                f"  - Unchanged: {unchanged_count} files (already up to date)\n"
                f"  - Skipped: {skipped_count} files (not FLAC or not found)\n"
                f"  - Errors: {error_count} files\n"
            )

        finally:
            # Clean up temp directory
            try:
                shutil.rmtree(temp_dir)
            except:
                pass

        return updated_count

    def extract_embedded_art(self, source_path, temp_dir):
        """Extract embedded album art from audio file using FFmpeg"""
        try:
            # Create a temporary file for the extracted art
            art_path = os.path.join(temp_dir, "embedded_art.jpg")
            
            process_args = self.get_subprocess_args()
            
            # Try to extract embedded artwork
            result = subprocess.run([
                "ffmpeg",
                "-i", source_path,
                "-an",  # No audio
                "-vcodec", "copy",
                "-y",  # Overwrite output
                art_path
            ], **process_args)
            
            if result.returncode == 0 and os.path.exists(art_path) and os.path.getsize(art_path) > 0:
                return art_path
            else:
                return None
                
        except Exception as e:
            self.append_to_text_widget(self.sync_text, f"Warning: Could not extract embedded art: {e}\n")
            return None

    def flac_has_embedded_art(self, flac_path):
        """Check whether a FLAC file already has an attached picture stream."""
        try:
            process_args = self.get_subprocess_args()
            result = subprocess.run([
                "ffprobe", "-v", "error", "-select_streams", "v",
                "-show_entries", "stream=codec_type", "-of", "csv=p=0", flac_path
            ], **process_args)
            return bool(result.stdout.decode('utf-8', errors='replace').strip())
        except Exception:
            return False

    def add_missing_album_art(self, original_source_path, dest_path, temp_dir):
        """Embed album art into an already-synced FLAC that's missing it.

        Used when skip_existing keeps a file from ever being reprocessed: a
        track that synced fine but lost its art on a run where extraction
        failed (a transient ffmpeg hiccup, art added to the source only
        afterward, etc.) would otherwise never get a retry, since every later
        run just sees the destination file already exists and skips it.
        Finds art the same way a fresh sync would - external image next to
        the source track, else the source's own embedded art - and attaches
        it to the existing destination file in place.
        """
        external_art = self.find_album_art(original_source_path)
        embedded_art = self.extract_embedded_art(original_source_path, temp_dir)
        art_to_use = embedded_art or external_art
        if not art_to_use:
            return False

        try:
            temp_output = os.path.join(temp_dir, "temp_with_art.flac")
            process_args = self.get_subprocess_args()
            result = subprocess.run([
                "ffmpeg",
                "-i", dest_path,
                "-i", art_to_use,
                "-c", "copy",
                "-disposition:v:0", "attached_pic",
                "-y",
                temp_output
            ], **process_args)

            if result.returncode == 0 and os.path.exists(temp_output):
                shutil.move(temp_output, dest_path)
                self.append_to_text_widget(
                    self.sync_text,
                    f"  → Added missing album art to existing file: {os.path.basename(dest_path)}\n"
                )
                return True
            return False
        except Exception as e:
            self.append_to_text_widget(self.sync_text, f"Error adding missing album art: {e}\n")
            return False

    def copy_with_album_art(self, source_path, dest_path, temp_dir):
        """Copy a FLAC file and add external album art if found"""
        try:
            # First, copy the file normally
            shutil.copy2(source_path, dest_path)
            
            # Then try to add external album art
            external_art = self.find_album_art(source_path)
            if external_art:
                self.append_to_text_widget(self.sync_text, f"Found external album art: {os.path.basename(external_art)}\n")
                
                # Use FFmpeg to add the album art
                temp_output = os.path.join(temp_dir, "temp_with_art.flac")
                
                process_args = self.get_subprocess_args()
                
                result = subprocess.run([
                    "ffmpeg",
                    "-i", dest_path,
                    "-i", external_art,
                    "-c", "copy",
                    "-disposition:v:0", "attached_pic",
                    "-y",
                    temp_output
                ], **process_args)
                
                if result.returncode == 0 and os.path.exists(temp_output):
                    # Replace the original with the version that has album art
                    shutil.move(temp_output, dest_path)
                    self.append_to_text_widget(self.sync_text, f"✓ Added album art to FLAC file\n")
                    return True
                else:
                    self.append_to_text_widget(self.sync_text, f"⚠ Failed to add album art, keeping original file\n")
            
            return False
            
        except Exception as e:
            self.append_to_text_widget(self.sync_text, f"Error adding album art: {e}\n")
            return False

    def convert_to_wav(self, source_path, wav_path):
        """Convert an audio file to WAV format using FFmpeg (first step for Traktor compatibility)"""
        try:
            file_ext = os.path.splitext(source_path)[1].lower()
            
            if file_ext == '.wav':
                shutil.copy2(source_path, wav_path)
                self.append_to_text_widget(
                    self.sync_text,
                    f"File is already in WAV format, copied directly: {os.path.basename(source_path)}\n"
                )
                return True
                
            self.append_to_text_widget(self.sync_text, f"Converting {file_ext} to WAV (step 1/2)...\n")
            
            # Use platform-specific arguments to hide console window
            process_args = self.get_subprocess_args()
            
            # Convert to WAV without any album art (clean conversion)
            process = subprocess.run([
                "ffmpeg", 
                "-i", source_path, 
                "-c:a", "pcm_s16le",  # Standard WAV encoding
                "-ar", "44100",       # Standard sample rate
                "-y",  # Overwrite output file if it exists
                wav_path
            ], check=True, **process_args)
            
            if os.path.exists(wav_path):
                wav_size = os.path.getsize(wav_path)
                self.append_to_text_widget(self.sync_text, f"WAV file created successfully ({wav_size} bytes)\n")
                return True
            else:
                self.append_to_text_widget(self.sync_text, "WARNING: WAV file was not created!\n")
                return False
                
        except subprocess.CalledProcessError as e:
            self.append_to_text_widget(self.sync_text, f"FFmpeg error during WAV conversion: {e}\n")
            self.append_to_text_widget(self.sync_text, f"Error output: {e.stderr.decode() if e.stderr else 'No error output'}\n")
            return False
        except Exception as e:
            self.append_to_text_widget(self.sync_text, f"Error converting file to WAV {source_path}: {e}\n")
            return False

    def convert_wav_to_flac(self, wav_path, flac_path, original_source_path, temp_dir, preserve_album_art=True):
        """Convert WAV to FLAC format with album art (second step for Traktor compatibility)"""
        try:
            self.append_to_text_widget(self.sync_text, f"Converting WAV to FLAC with album art (step 2/2)...\n")
            
            # Use platform-specific arguments to hide console window
            process_args = self.get_subprocess_args()
            
            has_album_art = False
            
            if preserve_album_art:
                # Find album art from the original source file location
                external_art = self.find_album_art(original_source_path)
                embedded_art = self.extract_embedded_art(original_source_path, temp_dir)
                
                art_to_use = embedded_art or external_art
                
                if art_to_use:
                    self.append_to_text_widget(self.sync_text, f"Embedding album art: {os.path.basename(art_to_use)}\n")
                    
                    # Convert WAV to FLAC with album art
                    process = subprocess.run([
                        "ffmpeg", 
                        "-i", wav_path,
                        "-i", art_to_use,
                        "-c:a", "flac",
                        "-c:v", "copy",
                        "-disposition:v:0", "attached_pic",
                        "-y",  # Overwrite output file if it exists
                        flac_path
                    ], check=True, **process_args)
                    
                    has_album_art = True
                else:
                    # Convert WAV to FLAC without album art
                    self.append_to_text_widget(self.sync_text, f"No album art found, converting WAV to FLAC without art\n")
                    process = subprocess.run([
                        "ffmpeg", 
                        "-i", wav_path, 
                        "-c:a", "flac",
                        "-y",  # Overwrite output file if it exists
                        flac_path
                    ], check=True, **process_args)
            else:
                # Convert WAV to FLAC without trying to preserve album art
                process = subprocess.run([
                    "ffmpeg", 
                    "-i", wav_path, 
                    "-c:a", "flac",
                    "-y",  # Overwrite output file if it exists
                    flac_path
                ], check=True, **process_args)
            
            if os.path.exists(flac_path):
                flac_size = os.path.getsize(flac_path)
                self.append_to_text_widget(self.sync_text, f"FLAC file created successfully ({flac_size} bytes)\n")
                return True, has_album_art
            else:
                self.append_to_text_widget(self.sync_text, "WARNING: FLAC file was not created!\n")
                return False, False
                
        except subprocess.CalledProcessError as e:
            self.append_to_text_widget(self.sync_text, f"FFmpeg error during FLAC conversion: {e}\n")
            self.append_to_text_widget(self.sync_text, f"Error output: {e.stderr.decode() if e.stderr else 'No error output'}\n")
            return False, False
        except Exception as e:
            self.append_to_text_widget(self.sync_text, f"Error converting WAV to FLAC {wav_path}: {e}\n")
            return False, False

    def convert_to_flac(self, source_path, dest_path, temp_dir, preserve_album_art=True):
        """Convert an audio file to FLAC format using two-step process: source → WAV → FLAC with album art"""
        try:
            file_ext = os.path.splitext(source_path)[1].lower()
            
            if file_ext == '.flac':
                # If already FLAC, use copy_with_album_art logic
                has_art = self.copy_with_album_art(source_path, dest_path, temp_dir)
                self.append_to_text_widget(
                    self.sync_text,
                    f"File is already in FLAC format, copied directly: {os.path.basename(source_path)}\n"
                )
                return True, has_art
                
            self.append_to_text_widget(self.sync_text, f"Converting {file_ext} to FLAC via WAV (for Traktor compatibility)...\n")
            
            # Create temporary WAV file
            base_name = os.path.splitext(os.path.basename(source_path))[0]
            temp_wav_path = os.path.join(temp_dir, f"{base_name}_temp.wav")
            
            try:
                # Step 1: Convert source to WAV
                if not self.convert_to_wav(source_path, temp_wav_path):
                    return False, False
                
                # Step 2: Convert WAV to FLAC with album art
                success, has_art = self.convert_wav_to_flac(temp_wav_path, dest_path, source_path, temp_dir, preserve_album_art)
                
                # Clean up temporary WAV file
                if os.path.exists(temp_wav_path):
                    os.remove(temp_wav_path)
                
                return success, has_art
                
            except Exception as e:
                # Clean up temporary WAV file on error
                if os.path.exists(temp_wav_path):
                    try:
                        os.remove(temp_wav_path)
                    except:
                        pass
                raise e
                
        except Exception as e:
            self.append_to_text_widget(self.sync_text, f"Error in two-step conversion for {source_path}: {e}\n")
            return False, False
