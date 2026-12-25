import os
import shutil
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from dataclasses import dataclass

import shared_job
from shared_trash import BIN, to_trash
from shared_window_icon import apply_category_icon
from PIL import Image as PilImage
import threading
import queue

APP_NAME = "Add Text to Image Metadata"


def needs():
    """What to do when pyexiv2 doesn't work here, or "". It is only loaded when it is needed: it brings a library of its own."""
    try:
        import pyexiv2      # noqa: F401
        return ""
    except (ImportError, OSError) as e:     # OSError: on a Mac it needs libraries of its own, from Homebrew
        install, why = "pip install pyexiv2" if isinstance(e, ImportError) else "brew install brotli gettext inih", e
    return ("This tool needs pyexiv2, which doesn't work here yet. "
            f"Run this in a terminal, then open the tool again:\n\n{install}\n\n{why}")


JPEG = (".jpg", ".jpeg")
OTHER = (".png", ".webp", ".bmp", ".tiff", ".tif", ".gif")


def _same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


@dataclass
class Picture:
    path: str
    target: str             # the picture that gets the text: itself, a copy, or a JPG made from it
    text: str = ""          # its .txt file

    @property
    def copied(self):
        return not _same(self.path, self.target)

    @property
    def converts(self):
        return not self.path.lower().endswith(JPEG)


def plan(folder, dest, recursive, convert):
    """The pictures something happens to, or that could get a text."""
    out = []
    for at, folders, files in os.walk(folder):
        folders[:] = sorted(f for f in folders if not _same(os.path.join(at, f), dest)) if recursive else []
        for name in sorted(files):
            base, kind = os.path.splitext(name)
            if kind.lower() not in JPEG and not (convert and kind.lower() in OTHER):
                continue
            path, to = os.path.join(at, name), os.path.normpath(os.path.join(dest, os.path.relpath(at, folder)))
            text = os.path.join(at, base + ".txt")
            out.append(Picture(path, os.path.join(to, name if kind.lower() in JPEG else base + ".jpg"), text if os.path.isfile(text) else ""))
    return out


def process(picture, delete_txt, delete_originals):
    """True when it got a text. Raises when something goes wrong, and then nothing is deleted."""
    os.makedirs(os.path.dirname(picture.target), exist_ok=True)
    if picture.converts:
        beside = os.path.splitext(picture.path)[0]
        if os.path.exists(picture.target) and any(os.path.exists(beside + kind) and os.path.samefile(beside + kind, picture.target) for kind in JPEG):
            raise FileExistsError(f"{os.path.basename(picture.target)} is a picture of its own, so this one is left alone")
        with PilImage.open(picture.path) as image:
            image.convert("RGB").save(picture.target, "JPEG")
    elif picture.copied:
        shutil.copy2(picture.path, picture.target)
    words = ""
    if picture.text:
        with open(picture.text, encoding="utf-8") as file:
            words = file.read().strip()
    if words:
        import pyexiv2
        image = pyexiv2.Image(picture.target)
        try:
            image.modify_exif({"Exif.Image.ImageDescription": words, "Exif.Photo.UserComment": words})
        finally:
            image.close()
    gone = [picture.text] if delete_txt and words else []
    gone += [picture.path] if delete_originals and picture.converts else []
    if gone:
        failed = to_trash(gone)
        if failed:
            raise OSError(f"{os.path.basename(failed[0][0])}: {failed[0][1]}")
    return bool(words)


class ImageMetadataApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("750x650")
        self.root.minsize(700, 550)
        
        # Queue for thread communication
        self.queue = queue.Queue()
        
        # Configure main window
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)
        
        # Create header
        header_frame = tk.Frame(self.root, bg="#2c3e50", height=60)
        header_frame.grid(row=0, column=0, sticky="ew", padx=0, pady=0)
        header_frame.grid_propagate(False)
        
        # Add title to header
        title_label = tk.Label(header_frame, text=APP_NAME, 
                              font=("Arial", 16, "bold"), fg="white", bg="#2c3e50")
        title_label.place(relx=0.5, rely=0.5, anchor=tk.CENTER)
        
        # Create main frame
        main_frame = ttk.Frame(self.root)
        main_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=10)
        main_frame.columnconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=2)  # Give more weight to preview/log
        main_frame.rowconfigure(0, weight=1)
        
        # Create settings panel (left side)
        form_frame = ttk.LabelFrame(main_frame, text="Settings")
        form_frame.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        
        # Image directory
        ttk.Label(form_frame, text="Folder:").grid(row=0, column=0, sticky="w", padx=10, pady=10)
        self.image_dir_var = tk.StringVar()
        image_dir_entry = ttk.Entry(form_frame, textvariable=self.image_dir_var, width=40)
        image_dir_entry.grid(row=0, column=1, sticky="ew", padx=5, pady=10)
        ttk.Button(form_frame, text="Browse…", command=self.browse_image_dir).grid(row=0, column=2, padx=5, pady=10)
        
        # Destination directory
        ttk.Label(form_frame, text="Save in:").grid(row=1, column=0, sticky="w", padx=10, pady=10)
        self.dest_dir_var = tk.StringVar()
        dest_dir_entry = ttk.Entry(form_frame, textvariable=self.dest_dir_var, width=40)
        dest_dir_entry.grid(row=1, column=1, sticky="ew", padx=5, pady=10)
        ttk.Button(form_frame, text="Browse…", command=self.browse_dest_dir).grid(row=1, column=2, padx=5, pady=10)
        
        # Same as source directory option
        self.same_dir_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(form_frame, text="In the pictures themselves", 
                      variable=self.same_dir_var, command=self.toggle_dest_dir).grid(row=2, column=0, columnspan=3, sticky="w", padx=10, pady=(0, 10))
        
        # Options frame
        options_frame = ttk.LabelFrame(form_frame, text="Options")
        options_frame.grid(row=3, column=0, columnspan=3, sticky="ew", padx=5, pady=10)
        
        # Process subdirectories option
        self.process_subdirs_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(options_frame, text="Also in the folders inside it", 
                      variable=self.process_subdirs_var).grid(row=0, column=0, sticky="w", padx=10, pady=5)
        
        # Delete text files option
        self.delete_txt_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(options_frame, text=f"Move the text files to the {BIN} after that", 
                      variable=self.delete_txt_var).grid(row=1, column=0, sticky="w", padx=10, pady=5)
        
        # Convert non-JPEG images option
        self.convert_images_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(options_frame, text="Make a JPG of other pictures", 
                      variable=self.convert_images_var).grid(row=2, column=0, sticky="w", padx=10, pady=5)
        
        # Delete original images after conversion option
        self.delete_originals_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(options_frame, text=f"Move the pictures that became a JPG to the {BIN}", 
                      variable=self.delete_originals_var).grid(row=3, column=0, sticky="w", padx=10, pady=5)
        
        # Create Process button
        process_btn = ttk.Button(form_frame, text="Add text", 
                               command=self.start_processing, padding=(20, 10))
        process_btn.grid(row=4, column=0, columnspan=3, padx=10, pady=20, sticky="e")
        
        # Create log panel (right side)
        log_frame = ttk.LabelFrame(main_frame, text="Processing Log")
        log_frame.grid(row=0, column=1, sticky="nsew", padx=5, pady=5)
        log_frame.rowconfigure(0, weight=1)
        log_frame.columnconfigure(0, weight=1)
        
        # Log text widget with scrollbar
        self.log_scrollbar = ttk.Scrollbar(log_frame)
        self.log_scrollbar.grid(row=0, column=1, sticky="ns")
        
        self.log_text = tk.Text(log_frame, wrap=tk.WORD, 
                               yscrollcommand=self.log_scrollbar.set,
                               background="#f8f8f8")
        self.log_text.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        self.log_scrollbar.config(command=self.log_text.yview)
        
        # Status bar
        self.status_var = tk.StringVar()
        self.status_var.set("Ready")
        self.status_bar = tk.Label(self.root, textvariable=self.status_var, bd=1, 
                                  relief=tk.SUNKEN, anchor=tk.W)
        self.status_bar.grid(row=2, column=0, sticky="ew")
        
        # Progress bar
        self.progress_bar = ttk.Progressbar(self.root, orient="horizontal", 
                                         length=100, mode="determinate")
        self.progress_bar.grid(row=3, column=0, sticky="ew", padx=10, pady=5)
        
        # Set up periodic checks for the queue
        self.root.after(100, self.check_queue)
    
    def browse_image_dir(self):
        """Open dialog to browse for image directory"""
        directory = filedialog.askdirectory()
        if directory:
            self.image_dir_var.set(directory)
            # If "In the pictures themselves" is checked, update destination directory too
            if self.same_dir_var.get():
                self.dest_dir_var.set(directory)
    
    def browse_dest_dir(self):
        """Open dialog to browse for destination directory"""
        directory = filedialog.askdirectory()
        if directory:
            self.dest_dir_var.set(directory)
    
    def toggle_dest_dir(self):
        """Toggle destination directory based on checkbox"""
        if self.same_dir_var.get():
            # Use source directory as destination
            self.dest_dir_var.set(self.image_dir_var.get())
            # Disable destination directory entry
            for widget in self.root.winfo_children():
                if isinstance(widget, ttk.Entry) and widget.cget("textvariable") == str(self.dest_dir_var):
                    widget.configure(state="disabled")
        else:
            # Enable destination directory entry
            for widget in self.root.winfo_children():
                if isinstance(widget, ttk.Entry) and widget.cget("textvariable") == str(self.dest_dir_var):
                    widget.configure(state="normal")
    
    def log_message(self, message):
        """Add a message to the log"""
        self.queue.put(("log", message))
    
    def update_status(self, message):
        """Update the status bar message"""
        self.queue.put(("status", message))
    
    def update_progress(self, value):
        """Update the progress bar value"""
        self.queue.put(("progress", value))
    
    def check_queue(self):
        """Check the queue for messages from the worker thread"""
        try:
            while True:
                message_type, message = self.queue.get_nowait()
                
                if message_type == "log":
                    self.log_text.insert(tk.END, message + "\n")
                    self.log_text.see(tk.END)  # Scroll to the end
                elif message_type == "status":
                    self.status_var.set(message)
                elif message_type == "progress":
                    self.progress_bar["value"] = message
                elif message_type == "done":
                    self.progress_bar["value"] = 0
                    self.status_var.set(message)
                
                self.queue.task_done()
        except queue.Empty:
            # No more messages, schedule another check
            self.root.after(100, self.check_queue)
    
    def start_processing(self):
        """Start processing images in a separate thread"""
        # Get the image directory
        image_directory = self.image_dir_var.get()
        
        if not image_directory or not os.path.isdir(image_directory):
            messagebox.showerror("Error", "Please select a valid image directory.")
            return
        
        # Get destination directory
        if self.same_dir_var.get():
            dest_directory = image_directory
        else:
            dest_directory = self.dest_dir_var.get()
            if not dest_directory:
                messagebox.showerror("Error", "Please select a destination directory.")
                return
            
            # Create destination directory if it doesn't exist
            if not os.path.exists(dest_directory):
                try:
                    os.makedirs(dest_directory)
                except Exception as e:
                    messagebox.showerror("Error", f"Failed to create destination directory: {e}")
                    return
        
        # Clear the log
        self.log_text.delete(1.0, tk.END)
        
        # Get options
        process_subdirs = self.process_subdirs_var.get()
        delete_txt = self.delete_txt_var.get()
        convert_images = self.convert_images_var.get()
        delete_originals = self.delete_originals_var.get()
        
        # Start processing in a separate thread
        self.processing_thread = threading.Thread(
            target=self.process_images,
            args=(image_directory, dest_directory, process_subdirs, delete_txt, convert_images, delete_originals)
        )
        self.processing_thread.daemon = True
        self.processing_thread.start()
        
        self.update_status("Processing images...")
    
    def process_images(self, image_folder, dest_folder, process_subdirs, delete_txt, convert_images, delete_originals):
        """Process images and add metadata from text files"""
        try:
            work = plan(image_folder, dest_folder, process_subdirs, convert_images)
            if not work:
                self.log_message("No supported image files found in the selected directory.")
                self.queue.put(("done", "No images found"))
                return
            self.log_message(f"Found {len(work)} image files")
            done = 0
            for i, picture in enumerate(work):
                self.update_progress(int(i / len(work) * 100))
                self.log_message(f"Processing {picture.path}")
                try:
                    done += process(picture, delete_txt, delete_originals)
                except Exception as e:
                    self.log_message(f"Error processing {picture.path}: {e}")
            self.update_progress(100)
            message = f"Processed {done} images."
            self.log_message(message)
            self.queue.put(("done", message))
        except Exception as e:
            self.log_message(f"Error during processing: {e}")
            self.queue.put(("done", f"Error during processing: {e}"))


def run_order(files, folder, dest, recursive, delete_txt, convert, delete_originals):
    """Does what the page in FastRack shows (qml_hub/visual_tools.py)."""
    shared_job.on_stop()
    wanted = set(files)
    work = [p for p in plan(folder, dest or folder, recursive, convert) if p.path in wanted]
    texts, failed = 0, 0
    for i, picture in enumerate(work):
        try:
            shared_job.progress(i, len(work), f"{os.path.basename(picture.path)}  ({i + 1} of {len(work)})")
        except shared_job.Stopped:
            shared_job.result(f"Stopped after {i} of {shared_job.many(len(work), 'picture')}", attention=True)
            return 1
        try:
            texts += process(picture, delete_txt, delete_originals)
        except Exception as why:
            failed += 1
            print(f"{picture.path}: {why}")
    shared_job.result(shared_job.numbers(**{"with their text": texts, "without a text": len(work) - texts - failed, "failed": failed}), attention=failed > 0)
    return 0


# Run the application
if __name__ == "__main__":
    order = shared_job.order()
    if order is not None:
        sys.exit(run_order(**order))
    root = tk.Tk()
    apply_category_icon(root)
    missing = needs()
    if missing:
        root.withdraw()
        messagebox.showerror(APP_NAME, missing)
        sys.exit(1)
    app = ImageMetadataApp(root)
    # Pre-seed source/dest from a project folder passed by the launcher.
    # The user can still browse to a different folder afterwards.
    if len(sys.argv) > 1 and sys.argv[1] and os.path.isdir(sys.argv[1]):
        app.image_dir_var.set(sys.argv[1])
        app.dest_dir_var.set(sys.argv[1])
    root.mainloop()