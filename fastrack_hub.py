#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pipeline Management System - Professional UI
Author: Florian Dheer
Description: Main launcher for various pipeline scripts with professional UI
Location: P:\\_Scripts\\fastrack_hub.py
"""

import os
import sys
import importlib
import tkinter as tk
from tkinter import ttk, font, messagebox
from typing import Dict, Optional
import datetime
import time
import threading
import ctypes
from collections import OrderedDict

# Windows taskbar identity — must be set before any Tk window is created so
# pinned shortcut and running window share the same taskbar slot.
APP_USER_MODEL_ID = "floriandheer.fastrack"
if sys.platform == "win32":
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except (AttributeError, OSError):
        pass

ICON_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "assets",
    "Favicon_FlorianDheer.ico",
)
# macOS has no .ico support; the Dock icon comes from this PNG instead.
MAC_ICON_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "assets",
    "Fastrack_AppIcon.png",
)

# ====================================
# CONSTANTS AND CONFIGURATION
# ====================================

# Base script directory (relative to this file)
SCRIPT_FILE_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPTS_DIR = os.path.join(SCRIPT_FILE_DIR, "modules")

# ====================================
# IMPORTS FROM MODULES
# ====================================

sys.path.insert(0, SCRIPTS_DIR)
from shared_logging import get_logger, prune_logs, setup_logging, LOG_DIR
from shared_side_panel import SIDE_PANEL_PAD, SIDE_PANEL_RAIL_WIDTH, ToggleBar
from rack_settings import get_rack_settings, join_native_path
from shared_open_path import open_path
from shared_scrollable_frame import ScrollableFrame
from shared_scrollbar_style import apply_clean_scrollbars, clean_scrollbar_style
from shared_wheel_scroll import install_wheel_scrolling

from ui_theme import COLORS, CATEGORY_COLORS, make_flat_button, run_without_flicker, refresh_category_colors
from ui_pipeline_categories import (
    APP_NAME, APP_VERSION, LOGO_PATH,
    CREATIVE_CATEGORIES, BUSINESS_CATEGORIES, PIPELINE_CATEGORIES, resolve_tool_ref, all_tool_refs,
    refresh_category_labels,
)
import pipeline_layout
from pipeline_categories import apply_label_overrides, archive_category as archive_category_for
from ui_config_manager import ConfigManager
from ui_settings_dialog import SettingsDialog
from ui_category_settings import CategorySettingsDialog
from category_settings import has_settings as has_category_settings
from ui_script_runner import ScriptRunner
from ui_keyboard_navigator import KeyboardNavigatorMixin
from ui_session_state import SessionState, CHANGE_CATEGORIES, CHANGE_SCOPES, CHANGE_PROJECT

# Get logger reference (configured in main())
logger = get_logger("pipeline")

# Import Project Tracker for embedded use (from top-level file)
from fastrack_project_explorer import ProjectTrackerApp
from ui_project_overview import ProjectOverviewPanel
# Invoice Manager is embedded in the right panel when the Business
# category is selected (in place of the project tracker). Imported on first
# use -- it pulls in invoice2data/yaml/PIL and costs ~0.3 s of startup that
# most launches never need.
def _invoice_manager_class():
    from invoice_manager.app import InvoiceManager
    return InvoiceManager

# Sandbox Browser is embedded in the right panel when the Sandbox
# category is selected (in place of the project tracker).
from ui_sandbox_browser import SandboxBrowserPanel
from ui_data_map_panel import DataMapPanel
from workstation_apps import (
    app_folders as workstation_app_folders, launch_app as launch_workstation_app,
    load_apps as load_workstation_apps,
)


def event_has_shift(event) -> bool:
    """True if a Tk event has the Shift modifier held."""
    return bool(getattr(event, "state", 0) & 0x0001)

# ====================================
# CUSTOM WIDGETS
# ====================================


# ====================================
# PROFESSIONAL GUI IMPLEMENTATION
# ====================================

class ProfessionalPipelineGUI(KeyboardNavigatorMixin):
    """Professional GUI for FastRack."""

    def __init__(self, root):
        """Initialize the FastRack GUI."""
        self.root = root
        self.root.title(f"{APP_NAME} v{APP_VERSION}")

        # Status-log queue (see update_status); set up first because panels
        # built during layout may already report status.
        self._status_lock = threading.Lock()
        self._status_pending = []
        self._status_flush_scheduled = False

        if sys.platform == "darwin":
            # The .app launcher exec()s into Python, so the Dock shows
            # Python's own rocket icon unless we set ours at runtime.
            if os.path.exists(MAC_ICON_PATH):
                try:
                    # Kept on self: Tk drops the icon if the image is GC'd.
                    self.app_icon = tk.PhotoImage(file=MAC_ICON_PATH)
                    self.root.iconphoto(True, self.app_icon)
                except tk.TclError as e:
                    logger.warning("Could not set Dock icon from %s: %s", MAC_ICON_PATH, e)
        elif os.path.exists(ICON_PATH):
            try:
                self.root.iconbitmap(default=ICON_PATH)
            except tk.TclError:
                pass

        # Open maximized or fullscreen depending on setting.
        try:
            self.root.state('zoomed')
        except tk.TclError:
            # Some window managers (mainly on Linux) don't support the
            # 'zoomed' state; size the window to the screen manually.
            self.root.geometry(
                f"{self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()}+0+0"
            )
        self.root.update()

        # Minimum size — clamped to the maximized window's own size so it
        # can never force the window taller/wider than what the OS just
        # gave us. A hardcoded 1200x800 minsize used to do exactly that on
        # smaller MacBook displays, where the space macOS leaves under the
        # menu bar and above the Dock is shorter than 800px: the window
        # got forced past the bottom of the screen, hiding the tools panel
        # and status log below the visible desktop.
        zoomed_w, zoomed_h = self.root.winfo_width(), self.root.winfo_height()
        if zoomed_w <= 1 or zoomed_h <= 1:
            zoomed_w = self.root.winfo_screenwidth()
            zoomed_h = self.root.winfo_screenheight()
        self.root.minsize(min(1200, zoomed_w), min(800, zoomed_h))

        # Configure root window background
        self.root.configure(bg=COLORS["bg_primary"])

        # Load configuration
        self.config_manager = ConfigManager()

        # Load path configuration
        self.settings = get_rack_settings()

        # Apply fullscreen if configured
        if self.settings.get_start_fullscreen():
            self.root.attributes('-fullscreen', True)

        # Shared session state (single source of truth for category selection
        # and scope filter, subscribed to by both the hub and the embedded
        # project tracker). Seeded from persisted config before the UI is
        # built; individual UI builders push their initial state via
        # set_* calls or update their widgets from session properties.
        saved_scopes = self.config_manager.config.get("filter_scopes")
        if saved_scopes is None:
            # Backward compat with older tracker-owned setting key.
            saved_scopes = ["personal", "client"]
        self.session = SessionState(
            initial_categories=self.config_manager.config.get("last_selected_categories") or [],
            initial_scopes=saved_scopes,
        )
        self.session.add_listener(self._on_session_change)

        # Keyboard navigation state
        self.focused_panel = "categories"  # "categories" (incl. operations), "tools", "tracker", "details" (the right-hand side panel)
        self.last_left_panel = "categories"  # Remember last left panel for A key from tracker
        self.panel_before_creation = "categories"  # Remember panel before project creation
        self.category_focus_index = 0      # index into NAV_ORDER: categories, then operations
        self.tools_focus_index = 0         # Index in current tools+actions list
        self.tool_buttons = []             # References to tool buttons for navigation
        self._tools_pages = OrderedDict()  # category-selection tuple -> built tools page (LRU)
        self._preload_job = None       # sliced background build in progress
        self._preload_failed = set()
        self._tools_page = None            # tools page currently packed

        # Sidebar order (the two sections) and button styles come from the
        # user's pipeline layout (Rack Settings > Pipeline); see
        # _load_sidebar_layout.
        self._load_sidebar_layout()
        self.DEFAULT_CATEGORY = "VISUAL"   # selected on a first run
        self.SCOPE_ORDER = ["personal", "client"]
        self.STATUS_ORDER = ["active", "archived", "all"]

        # Panel order for WASD navigation (left panel only). Categories and
        # operations are one panel: the arrows move through both.
        self.LEFT_PANEL_ORDER = ["categories", "tools"]

        # Widget references for focus highlighting (set during layout creation)
        self.cat_grid = None
        self.ops_grid = None
        self.selection_section = None   # categories + operations: one focus panel
        self.action_buttons_frame = None

        # Setup custom styles
        self.setup_styles()

        # Create main layout
        self.create_layout()

    def setup_styles(self):
        """Setup custom ttk styles for professional look."""
        style = ttk.Style()

        # Force a specific theme to avoid system overrides
        try:
            style.theme_use('clam')  # or 'alt', 'default', 'classic'
        except:
            pass  # If theme doesn't exist, continue with default


        # Configure notebook style with better contrast
        style.configure("Main.TNotebook",
                       background=COLORS["bg_primary"],
                       borderwidth=0,
                       tabmargins=[2, 5, 2, 0])

        # Base tab styling (for unselected tabs - smaller)
        style.configure("Main.TNotebook.Tab",
                       background=COLORS["bg_secondary"],
                       foreground=COLORS["text_secondary"],
                       padding=[15, 8],  # Smaller padding for unselected tabs
                       borderwidth=0,
                       focuscolor="none",
                       font=('Segoe UI', 10, 'normal'))

        # Dynamic styling with different padding for selected vs unselected
        style.map("Main.TNotebook.Tab",
                 background=[('selected', COLORS["tab_active_bg"]),
                            ('!selected', COLORS["bg_secondary"]),
                            ('active', COLORS["bg_hover"])],
                 foreground=[('selected', COLORS["tab_active_fg"]),
                            ('!selected', COLORS["text_secondary"])],
                 padding=[('selected', [22, 12]),  # Bigger padding when selected
                         ('!selected', [15, 8])],  # Smaller padding when not selected
                 expand=[("selected", [1, 1, 1, 0])])

        # Fix the selected tab text visibility with better styling
        style.map("Main.TNotebook.Tab",
                 background=[('selected', COLORS["tab_active_bg"]),
                            ('!selected', COLORS["bg_secondary"]),
                            ('active', COLORS["bg_hover"])],  # Added hover state
                 foreground=[('selected', COLORS["tab_active_fg"]),
                            ('!selected', COLORS["text_secondary"])],
                 expand=[("selected", [1, 1, 1, 0])])

        # Shared flat scrollbar look (same as the Sandbox browser's)
        apply_clean_scrollbars(self.root)
        # Mouse wheel + trackpad scrolling for every scrollable area
        install_wheel_scrolling(self.root)

    def create_layout(self):
        """Create the main layout."""
        # Main container
        self.main_container = tk.Frame(self.root, bg=COLORS["bg_primary"])
        self.main_container.pack(fill=tk.BOTH, expand=True)

        # Create header
        self.create_header()

        # Status bar before main content: same pack-order rule as
        # ScrollableFrame — packing the expand=True content area
        # first let it claim the whole remaining cavity, squeezing the
        # side=BOTTOM status bar off the window entirely.
        self.create_status_bar()

        # Create main notebook
        self.create_main_notebook()

    def load_logo(self, path, size=(80, 50)):
        """Load an image file and resize it for the logo."""
        try:
            from PIL import Image, ImageTk
            image = Image.open(path)

            # Calculate dimensions to maintain aspect ratio
            orig_width, orig_height = image.size
            aspect_ratio = orig_width / orig_height

            if aspect_ratio > 1:  # Width is greater than height
                new_width = size[0]
                new_height = int(size[0] / aspect_ratio)
            else:  # Height is greater than or equal to width
                new_height = size[1]
                new_width = int(size[1] * aspect_ratio)

            # Make sure we don't exceed our target box
            new_width = min(new_width, size[0])
            new_height = min(new_height, size[1])

            # Resize the image while maintaining aspect ratio
            image = image.resize((new_width, new_height), Image.LANCZOS)
            return ImageTk.PhotoImage(image)

        except ImportError as e:
            # print() alone is invisible when launched from a double-clicked
            # .app (no attached terminal), so this also goes to the log file
            # the Logs button opens.
            logger.warning(
                "Could not import PIL/ImageTk for interpreter %s (%s) — logo "
                "image disabled, falling back to text. Install with: "
                "pip install pillow",
                sys.executable, e,
            )
            return None
        except Exception as e:
            logger.warning("Error loading logo image from %s: %s", path, e)
            return None

    def create_header(self):
        """Create professional header with logo."""
        header_frame = tk.Frame(self.main_container, bg=COLORS["bg_secondary"], height=90)
        header_frame.pack(fill=tk.X)
        header_frame.pack_propagate(False)

        # Inner container for content alignment
        inner_header = tk.Frame(header_frame, bg=COLORS["bg_secondary"])
        inner_header.pack(expand=True, fill=tk.BOTH)

        # Configure grid for proper layout
        inner_header.grid_columnconfigure(1, weight=1)
        inner_header.grid_rowconfigure(0, weight=1)

        # Logo section (left side)
        logo_frame = tk.Frame(inner_header, bg=COLORS["bg_secondary"], width=100)
        logo_frame.grid(row=0, column=0, padx=20, sticky="ns")
        logo_frame.grid_propagate(False)

        # Try to load the logo
        try:
            self.logo_image = self.load_logo(LOGO_PATH, size=(80, 50))
            if self.logo_image:
                logo_label = tk.Label(logo_frame,
                                    image=self.logo_image,
                                    bg=COLORS["bg_secondary"])
                logo_label.pack(pady=20)
            else:
                # Fallback to text logo
                logo_label = tk.Label(logo_frame,
                                    text="FD",
                                    font=font.Font(family="Segoe UI", size=20, weight="bold"),
                                    fg=COLORS["accent"],
                                    bg=COLORS["bg_secondary"])
                logo_label.pack(pady=20)
        except Exception as e:
            # Fallback to text logo
            logo_label = tk.Label(logo_frame,
                                text="FD",
                                font=font.Font(family="Segoe UI", size=20, weight="bold"),
                                fg=COLORS["accent"],
                                bg=COLORS["bg_secondary"])
            logo_label.pack(pady=20)

        # Title section (center-left)
        title_container = tk.Frame(inner_header, bg=COLORS["bg_secondary"])
        title_container.grid(row=0, column=1, sticky="w")

        # Main title
        title_font = font.Font(family="Segoe UI", size=26, weight="bold")
        title_label = tk.Label(title_container,
                              text="FASTRACK",
                              font=title_font,
                              fg=COLORS["text_primary"],
                              bg=COLORS["bg_secondary"])
        title_label.pack(anchor="w")

        # Header buttons (right side of header)
        buttons_frame = tk.Frame(inner_header, bg=COLORS["bg_secondary"])
        buttons_frame.grid(row=0, column=2, sticky="e", padx=28)

        # Button style - sized generously (padx/pady below) since the 1px
        # default in make_flat_button reads as a cramped, low-effort chip
        # when used for a whole row of header-level actions.
        btn_font = font.Font(family="Segoe UI", size=11)
        btn_padding = dict(padx=16, pady=9)

        # Refresh button
        refresh_btn = make_flat_button(
            buttons_frame, "Refresh", self.refresh_projects,
            bg=COLORS["bg_hover"], fg=COLORS["text_primary"],
            hover_bg=COLORS["border"], font=btn_font, **btn_padding,
        )
        refresh_btn.pack(side=tk.LEFT, padx=(0, 8), pady=15)
        self._add_header_hint(refresh_btn, "Refresh Projects (F5)")

        # Open Logs button
        logs_btn = make_flat_button(
            buttons_frame, "Logs", self.open_logs_folder,
            bg=COLORS["bg_hover"], fg=COLORS["text_primary"],
            hover_bg=COLORS["border"], font=btn_font, **btn_padding,
        )
        logs_btn.pack(side=tk.LEFT, padx=8, pady=15)
        self._add_header_hint(logs_btn, "Open Logs Folder (Ctrl+L)")

        # Settings button
        settings_btn = make_flat_button(
            buttons_frame, "Settings", self.open_settings,
            bg=COLORS["bg_hover"], fg=COLORS["text_primary"],
            hover_bg=COLORS["border"], font=btn_font, **btn_padding,
        )
        settings_btn.pack(side=tk.LEFT, padx=8, pady=15)
        self._add_header_hint(settings_btn, "Settings (Ctrl+,)")

        # Help button
        help_btn = make_flat_button(
            buttons_frame, "Help", self.open_help,
            bg=COLORS["bg_hover"], fg=COLORS["text_primary"],
            hover_bg=COLORS["border"], font=btn_font, **btn_padding,
        )
        help_btn.pack(side=tk.LEFT, padx=8, pady=15)
        self._add_header_hint(help_btn, "Keyboard Shortcuts (F1)")

        # Exit button (red) - set apart with a wider gap since it's the one
        # destructive action in the row and shouldn't sit shoulder-to-shoulder
        # with the routine ones next to it.
        exit_btn = make_flat_button(
            buttons_frame, "Exit", self.root.destroy,
            bg="#c0392b", fg="white", hover_bg="#e74c3c", hover_fg="white",
            font=btn_font, **btn_padding,
        )
        exit_btn.pack(side=tk.LEFT, padx=(20, 0), pady=15)

    def create_main_notebook(self):
        """Create the main content area (single unified view, no tabs needed)."""
        # Main container with padding
        main_content = tk.Frame(self.main_container, bg=COLORS["bg_primary"])
        main_content.pack(fill=tk.BOTH, expand=True, padx=30, pady=(15, 10))

        # Setup Project Manager with integrated project tracker, tools, and operations
        self.setup_project_manager(main_content)

    def _compute_sidebar_width(self):
        """Widest possible tool row across every category and subcategory, so
        a label is never clipped no matter which category is selected.
        Measured by building real (never-shown) probe rows via
        _create_tool_button itself, so this can't silently drift out of sync
        with that method's actual layout. Clamped to a sane range so one
        long name can't take over the window."""
        name_font = font.Font(family="Segoe UI", size=10)
        icon_font = font.Font(family="Segoe UI Emoji", size=14)

        # Measuring every distinct emoji icon costs ~0.5 s the first time a
        # process touches each glyph, and the answer only changes when the
        # tool list, fonts, display scaling or row layout change. So cache
        # it, keyed on exactly those inputs.
        signature = self._sidebar_width_signature(name_font, icon_font)
        cached = self.config_manager.config.get("sidebar_width_cache") or {}
        if cached.get("signature") == signature and isinstance(cached.get("width"), int):
            return cached["width"]

        probe_parent = tk.Frame(self.root)
        saved_tool_buttons, self.tool_buttons = self.tool_buttons, []

        def probe_chrome(icon_text, name_text, direct_run, mode_switch=False):
            for child in probe_parent.winfo_children():
                child.destroy()
            self._create_tool_button(probe_parent, "DATA", "__probe__", None,
                                      {"name": name_text, "icon": icon_text, "direct_run": direct_run,
                                       "mode_switch": mode_switch})
            probe_parent.update_idletasks()
            row_width = probe_parent.winfo_children()[0].winfo_reqwidth()
            return row_width - name_font.measure(name_text) - icon_font.measure(icon_text)

        chrome_with_gear = probe_chrome("X", "M", True)
        chrome_plain = probe_chrome("X", "M", False)
        chrome_with_gear_and_switch = probe_chrome("X", "M", True, mode_switch=True)

        widest = MIN_SIDEBAR_WIDTH = 280
        for cat in PIPELINE_CATEGORIES.values():
            scripts = list(cat.get("scripts", {}).values())
            for sub in cat.get("subcategories", {}).values():
                scripts.extend(sub.get("scripts", {}).values())
            for script in scripts:
                if script.get("mode_switch"):
                    chrome = chrome_with_gear_and_switch
                elif script.get("direct_run"):
                    chrome = chrome_with_gear
                else:
                    chrome = chrome_plain
                width = chrome + icon_font.measure(script.get("icon", "")) + name_font.measure(script.get("name", ""))
                widest = max(widest, width)

        probe_parent.destroy()
        self.tool_buttons = saved_tool_buttons

        # A row's own reqwidth (above) only covers the row itself. Between
        # left_panel_container's edge and tools_container there's also: the
        # ScrollableFrame's scrollbar (width=16), category_panel_outer's
        # padx=LEFT_CONTENT_INSET*2, category_panel's padx=1*2, and
        # tools_section's padx=10*2 - none of which the probe row sees. Plus
        # a small margin for font-metric rounding across platforms.
        outer_chrome = 16 + 2 * self.LEFT_CONTENT_INSET + 2 + 20
        width = max(MIN_SIDEBAR_WIDTH, min(440, widest + outer_chrome + 10))
        # The fold bar along the left edge comes on top.
        width += self.LEFT_RAIL_WIDTH
        self.config_manager.config["sidebar_width_cache"] = {"signature": signature, "width": int(width)}
        self.config_manager._save_config()
        return width

    def _sidebar_width_signature(self, name_font, icon_font):
        """Fingerprint of everything _compute_sidebar_width depends on."""
        import hashlib
        import inspect
        rows = []
        for key, cat in PIPELINE_CATEGORIES.items():
            scripts = list(cat.get("scripts", {}).values())
            for sub in cat.get("subcategories", {}).values():
                scripts.extend(sub.get("scripts", {}).values())
            rows.append((key, [(sc.get("icon", ""), sc.get("name", ""),
                                bool(sc.get("direct_run")), bool(sc.get("mode_switch")))
                               for sc in scripts]))
        parts = (
            rows,
            str(self.root.tk.call("tk", "scaling")),
            name_font.actual(), icon_font.actual(),
            # The row layout lives in code; editing it must invalidate the cache.
            inspect.getsource(self._create_tool_button),
            self.LEFT_CONTENT_INSET, self.LEFT_RAIL_WIDTH,
        )
        return hashlib.sha1(repr(parts).encode("utf-8")).hexdigest()

    def setup_project_manager(self, parent_frame):
        """Setup the unified Project Manager with categories, operations, and tools."""
        # Main container with two columns
        main_container = tk.Frame(parent_frame, bg=COLORS["bg_primary"])
        main_container.pack(fill=tk.BOTH, expand=True)

        # Left panel container - sized to fit the widest tool label across
        # every category (capped) so names are never clipped, rather than a
        # fixed width.
        self._sidebar_width = self._compute_sidebar_width()
        left_panel_container = tk.Frame(main_container, bg=COLORS["bg_card"], width=self._sidebar_width)
        left_panel_container.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 12), pady=0)
        left_panel_container.pack_propagate(False)
        self.left_panel_container = left_panel_container
        self._left_panel_collapsed = False

        # Fold handle: a full-height bar down the sidebar's left edge, the
        # same bar (shared_side_panel.ToggleBar) as the right-hand panels'.
        # Folded, the sidebar is just this bar. Clicking anywhere on it
        # toggles (Q).
        self.left_bar = ToggleBar(
            left_panel_container, on_toggle=self.toggle_left_panel,
            fold_glyph="«", unfold_glyph="»",
            hint="Show/Hide Sidebar: Q", hint_callback=self._show_hint)
        self.left_bar.frame.pack(side=tk.LEFT, fill=tk.Y)

        # Expanded state: a fixed header (like the Selected Project panel's)
        # above the scrolling body.
        self.left_content = tk.Frame(left_panel_container, bg=COLORS["bg_card"])
        self.left_content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Alignment rule, both side panels: text is left-aligned on the
        # content edge (the buttons' left edge), so "CATEGORIES" starts
        # exactly where the buttons do, in line with "OPERATIONS".
        cat_header_row = tk.Frame(self.left_content, bg=COLORS["bg_card"])
        cat_header_row.pack(fill=tk.X, pady=(6, 0))
        # The keyboard-focus bar runs through this row too (see
        # _left_indicator_hosts), so it covers the title. The gap below the
        # title is padding inside this row rather than above the body, so
        # the bar's two pieces meet without a break.
        self.cat_header_row = cat_header_row

        cat_header = self.cat_header = tk.Label(
            cat_header_row,
            text=self._section_heading("categories"),
            font=font.Font(family="Segoe UI", size=9, weight="bold"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"],
            bd=0, padx=0,   # text starts exactly on the content edge
        )
        # Top padding lines the title up with the bar's glyph.
        cat_header.pack(side=tk.LEFT, anchor="n", padx=(self.LEFT_CONTENT_INSET, 0),
                        pady=(4, self.LEFT_HEADER_GAP))

        # Keyboard-focus indicator for the right-hand area (project tracker /
        # sandbox browser). A real layout slot between the two columns rather
        # than an overlay on the panel: those panels are created lazily and
        # fill their frame, so an overlay gets buried under them. Must be
        # packed before any right-hand panel so it always keeps its width.
        # (12 + 3 = the 15px gap this column used to have on its own.)
        self.right_focus_strip = tk.Frame(main_container, bg=COLORS["bg_primary"], width=3)
        self.right_focus_strip.pack(side=tk.LEFT, fill=tk.Y)

        # Left panel body. Categories and Operations stay put; normally only
        # the Tools list scrolls (see tools_scroll below), so a long tool
        # list never pushes the category buttons out of view. When the
        # window is too short to fit them plus a usable Tools panel, the
        # whole body scrolls instead (see _sync_left_scroll).
        self.left_scroll_area = tk.Frame(self.left_content, bg=COLORS["bg_card"])
        self.left_scroll_area.pack(fill=tk.BOTH, expand=True)
        self.left_canvas = tk.Canvas(self.left_scroll_area, bg=COLORS["bg_card"],
                                     highlightthickness=0, bd=0)
        self.left_scrollbar = ttk.Scrollbar(
            self.left_scroll_area, orient="vertical", command=self.left_canvas.yview,
            style=clean_scrollbar_style(self.left_scroll_area, COLORS["bg_card"]))
        self.left_canvas.configure(yscrollcommand=self.left_scrollbar.set)
        self.left_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._left_scrollbar_shown = False
        left_panel = tk.Frame(self.left_canvas, bg=COLORS["bg_card"])
        self.left_panel = left_panel
        self._left_window = self.left_canvas.create_window((0, 0), window=left_panel, anchor="nw")
        self._left_sync_pending = False
        self._left_reveal_until = 0.0
        self.left_canvas.bind("<Configure>", self._queue_left_scroll_sync, add="+")

        # ═══════════════════════════════════════════════════════════
        # CATEGORIES SECTION (includes scope toggles)
        # ═══════════════════════════════════════════════════════════
        # Categories and Operations sit in one frame: one keyboard context
        # (the arrows move through both) with one focus bar down its left
        # edge; the Operations heading is only a divider inside it.
        self.selection_section = tk.Frame(left_panel, bg=COLORS["bg_card"])
        self.selection_section.pack(fill=tk.X, padx=self.LEFT_SECTION_PADX, pady=(0, 10))
        self.categories_section = tk.Frame(self.selection_section, bg=COLORS["bg_card"])
        self.categories_section.pack(fill=tk.X)

        # Scope toggles (Personal / Work) now live in the project tracker's
        # controls row, since they filter projects, not category tools. The
        # hub keeps a cached view of the current scope for code that still
        # reads it (folder-path resolution, keyboard shortcuts); writes go
        # through self.session and reach the tracker via its listener.
        self.scope_buttons = {}
        self.current_scopes = set(self.session.scopes)

        # Category buttons grid (2 columns, 3 rows)
        self.cat_grid = tk.Frame(self.categories_section, bg=COLORS["bg_card"])
        self.cat_grid.pack(fill=tk.X)

        # Store category button references (includes both categories and operations)
        self.category_buttons = {}
        # Cached view of categories, kept in sync with self.session via the
        # _on_session_change listener. The session is the source of truth;
        # writes go through it (toggle_category / set_categories).
        self.selected_categories = list(self.session.categories)

        # Configure grid columns to be equal
        self.cat_grid.columnconfigure(0, weight=1)
        self.cat_grid.columnconfigure(1, weight=1)

        # ═══════════════════════════════════════════════════════════
        # OPERATIONS SECTION
        # ═══════════════════════════════════════════════════════════
        self.operations_section = tk.Frame(self.selection_section, bg=COLORS["bg_card"])
        # More room above a title than below it, so it reads with its buttons.
        self.operations_section.pack(fill=tk.X, pady=(24, 0))

        # Operations header
        ops_header = self.ops_header = tk.Label(
            self.operations_section,
            text=self._section_heading("operations"),
            font=font.Font(family="Segoe UI", size=9, weight="bold"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_card"],
            bd=0, padx=0,
        )
        # On the content edge (the buttons' left edge), like "CATEGORIES"
        ops_header.pack(anchor="w", padx=(self.LEFT_CONTENT_INSET - self.LEFT_SECTION_PADX, 0),
                        pady=(0, self.LEFT_HEADER_GAP))

        # Operations buttons grid (2 columns)
        self.ops_grid = tk.Frame(self.operations_section, bg=COLORS["bg_card"])
        self.ops_grid.pack(fill=tk.X)

        # Configure grid columns to be equal
        self.ops_grid.columnconfigure(0, weight=1)
        self.ops_grid.columnconfigure(1, weight=1)

        # The buttons of both sections, in the user's layout.
        self._populate_selection_grids()

        # ═══════════════════════════════════════════════════════════
        # SELECTED CATEGORY PANEL (below operations, as separate panel)
        # ═══════════════════════════════════════════════════════════
        # Outer frame with border effect
        self.category_panel_outer = tk.Frame(left_panel, bg=COLORS["border"])

        # Inner panel with padding
        self.category_panel = tk.Frame(self.category_panel_outer, bg=COLORS["bg_secondary"])
        self.category_panel.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)

        # Directory & Notes buttons container (at bottom, pack first with side=BOTTOM)
        self.notes_button_container = tk.Frame(self.category_panel, bg=COLORS["bg_secondary"])

        # Create persistent notes button
        self._create_persistent_notes_button()

        # Tools section header
        self.tools_header = tk.Label(
            self.category_panel,
            text="TOOLS",
            font=font.Font(family="Segoe UI", size=9, weight="bold"),
            fg=COLORS["text_secondary"],
            bg=COLORS["bg_secondary"]
        )
        self.tools_header.pack(anchor="w", padx=10, pady=(10, self.LEFT_HEADER_GAP))

        # Scrollable tools list. The panel fills the sidebar down to the
        # bottom whatever the list's length, and the canvas asks for a
        # constant (token) height: switching category then only swaps the
        # rows inside the canvas. When the panel hugged its list, every
        # switch to a list of another length re-laid out the whole Tools
        # panel and moved the Directory/Notes buttons (~30-60 ms on
        # Windows). A list taller than the room it gets scrolls inside it.
        self.tools_section = tk.Frame(self.category_panel, bg=COLORS["bg_secondary"])
        self.tools_section.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 5))
        self.tools_scroll = ScrollableFrame(self.tools_section, bg=COLORS["bg_secondary"])
        self.tools_scroll.pack(fill=tk.BOTH, expand=True)
        self.tools_scroll.canvas.configure(height=1)
        self.tools_container = self.tools_scroll.get_frame()
        self._tools_scrollbar_shown = True
        self.tools_container.bind("<Configure>", self._sync_tools_scroll, add="+")
        self.tools_scroll.canvas.bind("<Configure>", self._sync_tools_scroll, add="+")
        # The whole-panel fallback needs to know when the panel's natural
        # height changes (tools swapped, category panel shown or hidden).
        for w in (self.tools_container, self.category_panel_outer, self.notes_button_container):
            w.bind("<Configure>", self._queue_left_scroll_sync, add="+")
            w.bind("<Map>", self._queue_left_scroll_sync, add="+")
            w.bind("<Unmap>", self._queue_left_scroll_sync, add="+")

        # ═══════════════════════════════════════════════════════════
        # RIGHT PANEL: Project Tracker (creative categories) OR
        #              Invoice Manager (Business category)
        # ═══════════════════════════════════════════════════════════
        # All panels share one slot: they are stacked on top of each other
        # in `right_stack` and the active one is raised (_raise_right_panel).
        # Raising only changes the stacking order, whereas unpacking and
        # re-packing a panel made Tk lay out and map its whole widget tree
        # again on every switch (Business/Sandbox/Data took 150-350 ms).
        # `_apply_categories` picks the panel from the active selection.
        self.right_stack = tk.Frame(main_container, bg=COLORS["bg_primary"])
        self.right_stack.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        self._right_panel_parent = self.right_stack
        self._right_panels = {}
        self._right_panel = None

        def stacked_panel(name):
            panel = tk.Frame(self.right_stack, bg=COLORS["bg_primary"])
            panel.place(x=0, y=0, relwidth=1, relheight=1)
            self._right_panels[name] = panel
            return panel

        # Shown when no panel applies (operations-only selection, or the
        # Invoice Manager popped out into its own window).
        stacked_panel("blank")

        self.tracker_panel = stacked_panel("tracker")
        self._raise_right_panel("tracker")

        # Embed the Project Tracker with status and hint callbacks. Pass
        # the shared session so scope state stays in lockstep.
        self.project_tracker = ProjectTrackerApp(
            self.tracker_panel,
            embedded=True,
            status_callback=self.update_status,
            hint_callback=self._show_hint,
            creation_start_callback=self._on_creation_start,
            creation_done_callback=self._on_project_creation_done,
            creation_cancel_callback=self._return_to_last_panel,
            session=self.session,
            defer_initial_refresh=True,  # flushed after _restore_session_state
        )
        # D can step into its Selected Project panel; keep that focus lit
        # when the panel's contents change.
        self.project_tracker.on_details_changed = self._refresh_details_focus
        # A project's Invoice step (without a WooCommerce order) opens the
        # Invoice Manager, which lives in the Business category.
        self.project_tracker.open_invoice_manager = lambda: self._select_category("BUSINESS")
        # "Show in list" in a project record: back to the project's category.
        self.project_tracker.on_show_project = self._show_project_category
        # A star set or cleared in the tracker shows on the Overview board.
        self.project_tracker.on_star_changed = self._refresh_overview_if_showing

        # Overview board: what you are working on, across every category.
        # Built on first show.
        self.overview_panel = stacked_panel("overview")
        self.overview = None  # populated by _ensure_overview

        # Invoice Manager panel — created here but built lazily on
        # first Business selection so launch stays fast for users who
        # never visit Business.
        self.invoice_manager_panel = stacked_panel("invoice")
        self.invoice_manager = None  # populated by _ensure_invoice_manager
        # Sticky: once construction fails (bad config etc.) we show a
        # placeholder and stop retrying on every tab switch.
        self._invoice_manager_failed = False
        # When the user pops the Invoice Manager out via its topbar
        # button, we destroy the embedded instance and reopen it in
        # this Toplevel; re-clicking Business raises it instead of
        # creating a duplicate embedded copy.
        self._detached_invoice_window = None
        self._detached_invoice_manager = None

        # Sandbox Browser panel — created here but built lazily on first
        # Sandbox selection, same reasoning as the Invoice Manager above.
        self.sandbox_browser_panel = stacked_panel("sandbox")
        self.sandbox_browser = None  # populated by _ensure_sandbox_browser

        # Data Manager panel - the editable data map, built lazily on
        # first Data Manager selection.
        self.data_apps_panel = stacked_panel("data")
        self.data_apps = None  # populated by _ensure_data_apps
        # Panels placed later sit on top: put the tracker back in front.
        self.tracker_panel.tkraise()

        # Restore state from last session (run once at startup)
        self._restore_session_state()

        if self.config_manager.config.get("left_panel_collapsed"):
            self._set_left_panel_collapsed(True, save=False)

        # Right after startup, build what a first visit would otherwise have
        # to build on the spot: every category's Tools list, the Data and
        # Sandbox panels (behind the visible panel). It runs in small slices
        # (one tool row, one data-map row) with input handled in between, so
        # it can run while someone is already navigating with the keyboard.
        # The Invoice Manager comes last, once input pauses; its WooCommerce
        # monitor and invoice scan wait until Business is first shown.
        self._last_input = time.monotonic()
        for seq in ("<KeyPress>", "<ButtonPress>"):
            self.root.bind_all(seq, self._note_user_input, add="+")
        self.root.after(self.PRELOAD_START_MS, self._preload_step)

        # Keep the project list in step with the folders on disk: sync once
        # after startup and whenever the window comes back to the front (a
        # folder made or moved in Explorer, or by another machine).
        self._last_project_sync = 0.0
        self.root.after(self.AUTO_SYNC_DELAY_MS, self._auto_sync_projects)
        self.root.bind("<Activate>", self._on_window_activate, add="+")

        # Startup apps closed and opened again later go back to their
        # monitor + desktop (StartupLauncher.ps1 -Watch). Off the UI thread:
        # it redeploys the launcher script first.
        self.root.after(self.REOPEN_WATCH_DELAY_MS, self._start_reopen_watch)

    AUTO_SYNC_DELAY_MS = 1000
    REOPEN_WATCH_DELAY_MS = 4000

    def _start_reopen_watch(self):
        def work():
            try:
                import startup_apps_manager as sam
                ok, detail = sam.start_reopen_watch()
                logger.info("Reopen watch: %s", detail)
            except Exception:
                logger.exception("Could not start the reopen watch")

        threading.Thread(target=work, daemon=True).start()
    AUTO_SYNC_MIN_GAP_S = 5.0

    def _on_window_activate(self, event=None):
        if event is not None and event.widget is not self.root:
            return  # <Activate> reaches every child through the root's tag
        self._auto_sync_projects()
        # Back from Darktable, Explorer, ...: the selected project may have
        # moved on a step.
        tracker = getattr(self, "project_tracker", None)
        if tracker is not None and hasattr(tracker, "refresh_progress"):
            try:
                tracker.refresh_progress()
            except Exception:
                logger.exception("Could not refresh the project's progress")
        # The board reads folders again when its last read is old.
        try:
            self._refresh_overview_if_showing()
        except Exception:
            logger.exception("Could not refresh the Overview board")

    def _auto_sync_projects(self):
        """Background project sync, at most every AUTO_SYNC_MIN_GAP_S."""
        tracker = getattr(self, "project_tracker", None)
        if tracker is None or not hasattr(tracker, "sync_projects"):
            return
        now = time.monotonic()
        if now - self._last_project_sync < self.AUTO_SYNC_MIN_GAP_S:
            return
        if getattr(tracker, "view_state", "PROJECT_LIST") != "PROJECT_LIST":
            return  # don't redraw under the creation form
        self._last_project_sync = now

        def synced(stats):
            if stats and any(stats.values()):
                self._refresh_overview_if_showing()
        tracker.sync_projects(on_done=synced)

    PRELOAD_START_MS = 300
    PRELOAD_GAP_MS = 5        # between slices, so input gets handled in between

    def _preload_jobs(self):
        """(label, done?, start) for everything worth building ahead, in
        order. start() returns a generator: one slice per step, its return
        value handed to the job's finish()."""
        # The operations first: Data and Business are the costliest first
        # visits, and S + an arrow reaches them within a second of startup.
        jobs = [(("data",), lambda: self.data_apps is not None, self._data_apps_builder)]
        for key in list(self.OPERATIONS_ORDER) + list(self.CATEGORY_ORDER):
            if key in PIPELINE_CATEGORIES:
                jobs.append((("tools", key),
                             lambda k=key: ((k,) in self._tools_pages
                                            or len(self._tools_pages) >= self.TOOLS_PAGE_CACHE_SIZE),
                             lambda k=key: self._tools_page_builder([k])))
        jobs.append((("sandbox",), lambda: self.sandbox_browser is not None,
                     lambda: self._single_step(lambda: self._ensure_sandbox_browser(quiet=True))))
        # Business last: its UI can't be built in slices (~0.3 s), so it
        # waits for a quiet moment (see QUIET_JOBS). Its WooCommerce monitor
        # and invoice scan only start when Business is first shown.
        jobs.append((("business",),
                     lambda: (self.invoice_manager is not None or self._invoice_manager_failed
                              or self._detached_invoice_window is not None),
                     self._invoice_manager_builder))
        return jobs

    # Jobs that run as one long step: only after this long without input.
    QUIET_JOBS = {("business",)}
    QUIET_MS = 500

    def _note_user_input(self, _event=None):
        self._last_input = time.monotonic()

    def _invoice_manager_builder(self):
        _invoice_manager_class()   # the import: one step
        yield
        self._ensure_invoice_manager(start_workers=False)

    @staticmethod
    def _single_step(fn):
        fn()
        return
        yield  # makes this a generator

    @staticmethod
    def _run_to_end(gen):
        """Run a builder generator to the end; return its return value."""
        while True:
            try:
                next(gen)
            except StopIteration as stop:
                return stop.value

    def _preload_step(self):
        """Run one slice of the current preload job, then schedule the next."""
        job = self._preload_job
        if job is None:
            for label, done, start in self._preload_jobs():
                if label in self._preload_failed or done():
                    continue
                job = self._preload_job = {"label": label, "gen": start()}
                break
            else:
                return  # everything is built
        if job["label"] in self.QUIET_JOBS:
            idle_ms = (time.monotonic() - self._last_input) * 1000
            if idle_ms < self.QUIET_MS:
                self.root.after(int(self.QUIET_MS - idle_ms) + 20, self._preload_step)
                return
        try:
            next(job["gen"])
            # Map the slice's widgets now, so the cost stays in this slice
            self.root.update_idletasks()
        except StopIteration as stop:
            self._preload_job = None
            self._finish_preload(job["label"], stop.value)
        except Exception:
            logger.exception("Preloading %s failed", job["label"])
            self._preload_failed.add(job["label"])
            self._preload_job = None
        self.root.after(self.PRELOAD_GAP_MS, self._preload_step)

    def _finish_preload(self, label, result):
        if label[0] == "tools":
            key = (label[1],)
            if key in self._tools_pages or len(self._tools_pages) >= self.TOOLS_PAGE_CACHE_SIZE:
                result["frame"].destroy()  # visited meanwhile, or no room
                return
            self._tools_pages[key] = result
            # Least recently used: real visits stay ahead of it.
            self._tools_pages.move_to_end(key, last=False)

    def _finish_pending_preload(self, label):
        """If the preload is part-way through `label`, finish it right now
        (someone is about to show it)."""
        job = self._preload_job
        if job is not None and job["label"] == label:
            self._preload_job = None
            try:
                self._finish_preload(label, self._run_to_end(job["gen"]))
            except Exception:
                logger.exception("Preloading %s failed", label)
                self._preload_failed.add(label)

    def _cancel_pending_tools_preload(self):
        job = self._preload_job
        if job is not None and job["label"][0] == "tools":
            self._preload_job = None
            job["gen"].close()

    # ----- collapsible panels ----------------------------------------

    # Folded sidebar: as wide as a folded right-hand panel
    LEFT_RAIL_WIDTH = SIDE_PANEL_RAIL_WIDTH
    # The sidebar's content edge: where the buttons, the Tools box and every
    # title start. Selection frame padding + the buttons' own grid padx.
    # Shared with the right-hand panels (shared_side_panel.SIDE_PANEL_PAD),
    # so text sits as far from the focus bar on both sides of the window.
    LEFT_CONTENT_INSET = SIDE_PANEL_PAD
    LEFT_SECTION_PADX = LEFT_CONTENT_INSET - 4
    # Below each section title (Categories, Operations, Tools) before its
    # buttons. Under "CATEGORIES" it is padding inside the header row, so
    # the keyboard-focus bar runs through it without a break.
    LEFT_HEADER_GAP = 16

    def _set_left_panel_collapsed(self, collapsed, save=True):
        self._left_panel_collapsed = bool(collapsed)
        self.left_bar.set_collapsed(self._left_panel_collapsed)
        if self._left_panel_collapsed:
            self.left_content.pack_forget()
            self.left_panel_container.configure(width=self.LEFT_RAIL_WIDTH)
            # Keyboard focus can't stay on a panel that is no longer shown.
            if self.focused_panel in self.LEFT_PANEL_ORDER:
                self.last_left_panel = self.focused_panel
                self.focused_panel = "tracker"
                self._update_panel_focus()
                self._focus_tracker_widget()
        else:
            self.left_content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            self.left_panel_container.configure(width=self._sidebar_width)
        if save:
            self.config_manager.config["left_panel_collapsed"] = self._left_panel_collapsed
            self.config_manager._save_config()

    def _sync_tools_scroll(self, _event=None):
        """Show the Tools panel's scrollbar only while the list is taller
        than the room it got. (The canvas is never sized to its content:
        see the tools list setup.)"""
        scroll = self.tools_scroll
        content_height = self.tools_container.winfo_reqheight()
        if scroll.scrollbar is None:
            return
        view_height = scroll.canvas.winfo_height()
        if view_height <= 1:  # not laid out yet
            return
        needed = content_height > view_height
        if needed == self._tools_scrollbar_shown:
            return
        self._tools_scrollbar_shown = needed
        if needed:
            scroll.scrollbar.pack(side="right", fill="y", before=scroll.canvas)
        else:
            scroll.scrollbar.pack_forget()
            scroll.canvas.yview_moveto(0)

    # How many tool buttons the Tools list keeps in view before the whole
    # left panel starts scrolling instead.
    MIN_VISIBLE_TOOLS = 4

    def _min_tools_height(self):
        """Height of the Tools list down to the bottom of its
        MIN_VISIBLE_TOOLS-th tool button (group headers included)."""
        height, rows = 0, 0
        page = self._tools_page
        rows_parent = page["frame"] if page is not None else self.tools_container
        for child in rows_parent.pack_slaves():
            # pack_info gives pady as an int (symmetric) or a tuple like
            # (8, 2) (asymmetric), not as Tcl's "8 2" string.
            pady = child.pack_info().get("pady", 0)
            pads = pady if isinstance(pady, (tuple, list)) else str(pady).split()
            pads = [int(p) for p in pads] or [0]
            height += child.winfo_reqheight() + pads[0] + pads[-1]
            if isinstance(child, tk.Frame):  # tool rows are frames, headers labels
                rows += 1
                if rows >= self.MIN_VISIBLE_TOOLS:
                    break
        return height

    def _queue_left_scroll_sync(self, _event=None):
        if not self._left_sync_pending:
            self._left_sync_pending = True
            self.root.after_idle(self._sync_left_scroll)

    def _sync_left_scroll(self):
        """Give the left panel the canvas's full height while that leaves
        the Tools list room for MIN_VISIBLE_TOOLS buttons; below that, keep the panel
        at that minimum and let the whole panel scroll."""
        self._left_sync_pending = False
        canvas = self.left_canvas
        try:
            view_h = canvas.winfo_height()
            if view_h <= 1:
                return
            natural = self.left_panel.winfo_reqheight()
            minimum = natural
            if self.category_panel_outer.winfo_ismapped():
                # The tools canvas asks only for a token height; below this
                # minimum the first MIN_VISIBLE_TOOLS rows would not fit.
                tools_h = int(self.tools_scroll.canvas.cget("height"))
                minimum = natural - tools_h + self._min_tools_height()
            needed = view_h < minimum
            if needed != self._left_scrollbar_shown:
                self._left_scrollbar_shown = needed
                if needed:
                    self._reveal_tools()
                    self.left_scrollbar.pack(side=tk.RIGHT, fill=tk.Y, before=canvas)
                else:
                    self.left_scrollbar.pack_forget()
                # The canvas width changes with the bar; size the panel
                # once that has settled.
                self._queue_left_scroll_sync()
                return
            height = minimum if needed else view_h
            canvas.itemconfigure(self._left_window, width=canvas.winfo_width(), height=height)
            canvas.configure(scrollregion=(0, 0, canvas.winfo_width(), height))
            if not needed:
                canvas.yview_moveto(0)
            elif time.monotonic() < self._left_reveal_until:
                # Scrolled to the top, a short window shows only the first
                # tool or so; scroll so the whole Tools panel is in view.
                canvas.yview_moveto(1.0)
        except tk.TclError:
            pass

    def _reveal_tools(self):
        """Scroll the whole left panel (when it overflows) so the Tools panel
        is fully in view. The panel's size settles over a few layout passes
        after a category switch or resize, so keep pinning it to the bottom
        for a moment rather than once (a single early scroll ends up short
        when the panel grows afterwards)."""
        self._left_reveal_until = time.monotonic() + 0.6
        self._queue_left_scroll_sync()
        for delay in (150, 400):
            self.root.after(delay, self._queue_left_scroll_sync)

    def _scroll_left_into_view(self, widget):
        """Scroll the whole left panel (only when it overflows) to show `widget`."""
        if not self._left_scrollbar_shown:
            return
        canvas = self.left_canvas
        try:
            total = self.left_panel.winfo_height()
            view = canvas.winfo_height()
            top = widget.winfo_rooty() - self.left_panel.winfo_rooty()
            bottom = top + widget.winfo_height()
            first = canvas.canvasy(0)
            if top < first:
                canvas.yview_moveto(top / total)
            elif bottom > first + view:
                canvas.yview_moveto((bottom - view) / total)
        except (tk.TclError, ZeroDivisionError):
            pass

    def _scroll_tool_into_view(self, widget):
        """Scroll the Tools list just enough to show `widget` (keyboard focus)."""
        self._scroll_left_into_view(self.tools_section)
        canvas = self.tools_scroll.canvas
        try:
            total = self.tools_container.winfo_height()
            view = canvas.winfo_height()
            if total <= view or total <= 1:
                return
            top = widget.winfo_rooty() - self.tools_container.winfo_rooty()
            bottom = top + widget.winfo_height()
            first = canvas.canvasy(0)
            if top < first:
                canvas.yview_moveto(top / total)
            elif bottom > first + view:
                canvas.yview_moveto((bottom - view) / total)
        except tk.TclError:
            pass

    def toggle_left_panel(self):
        """Collapse the categories/tools sidebar to a thin rail, or bring it back (Q)."""
        run_without_flicker(self.root, lambda: self._set_left_panel_collapsed(not self._left_panel_collapsed))

    def toggle_details_panel(self):
        """Collapse/expand the right-hand side panel (E): the tracker's
        Selected Project panel, the Sandbox browser's Selected Item panel,
        or the Data Manager's Selected Dataset panel."""
        tracker = getattr(self, "project_tracker", None)
        if tracker is not None and self._right_panel == "tracker":
            tracker.toggle_details_panel()
        elif self.sandbox_browser is not None and self._right_panel == "sandbox":
            run_without_flicker(self.root, self.sandbox_browser.toggle_details_panel)
        elif self.data_apps is not None and self._right_panel == "data":
            run_without_flicker(self.root, self.data_apps.toggle_details_panel)
        # Folding the side panel while it has keyboard focus hands focus
        # back to the list.
        self._refresh_details_focus()

    def _expand_left_panel_if_focused(self):
        """WASD moved keyboard focus into the sidebar: make sure it is visible."""
        if self._left_panel_collapsed and self.focused_panel in self.LEFT_PANEL_ORDER:
            run_without_flicker(self.root, lambda: self._set_left_panel_collapsed(False))

    def _nav_panel_up(self):
        super()._nav_panel_up()
        self._expand_left_panel_if_focused()

    def _nav_panel_down(self):
        super()._nav_panel_down()
        self._expand_left_panel_if_focused()

    def _nav_panel_left(self):
        super()._nav_panel_left()
        self._expand_left_panel_if_focused()

    # ----- right-panel swap helpers ---------------------------------

    def _ensure_invoice_manager(self, start_workers=True):
        """Lazy-create the embedded InvoiceManager on first Business select.

        If creation fails (typically a missing/invalid global_invoice
        config.json), show a placeholder in the right panel instead of
        propagating — otherwise startup would crash because session
        restore opens the Business tab automatically.
        """
        if self.invoice_manager is None and not self._invoice_manager_failed:
            try:
                self.invoice_manager = _invoice_manager_class()(
                    self.invoice_manager_panel, embedded=True,
                    on_detach=self._detach_invoice_manager,
                    start_workers=False,
                )
            except Exception as exc:
                logger.exception("Failed to start embedded Invoice Manager")
                self._invoice_manager_failed = True
                self._show_invoice_manager_error(exc)
                return
        # A preloaded instance has no WooCommerce monitor / invoice scan yet:
        # those start the first time Business is actually shown.
        if start_workers and self.invoice_manager is not None:
            self.invoice_manager.start_workers()

    def _show_invoice_manager_error(self, exc: Exception):
        """Render a placeholder inside the invoice panel when startup fails."""
        for w in self.invoice_manager_panel.winfo_children():
            w.destroy()
        wrap = tk.Frame(self.invoice_manager_panel, bg=COLORS["bg_primary"])
        wrap.pack(fill=tk.BOTH, expand=True, padx=24, pady=24)
        tk.Label(
            wrap, text="Invoice Manager unavailable",
            bg=COLORS["bg_primary"], fg=COLORS.get("fg_primary", "#fff"),
            font=("Segoe UI", 14, "bold"),
            anchor="w", justify="left",
        ).pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            wrap, text=str(exc),
            bg=COLORS["bg_primary"], fg=COLORS.get("fg_secondary", "#bbb"),
            font=("Consolas", 10),
            wraplength=600, anchor="w", justify="left",
        ).pack(fill=tk.X, pady=(0, 12))
        tk.Label(
            wrap,
            text=("Fix the issue above (typically: copy "
                  "modules/invoice_manager/core/config.json.example into "
                  "%LOCALAPPDATA%\\PipelineManager\\global_invoice\\config.json "
                  "and edit it) then restart the hub."),
            bg=COLORS["bg_primary"], fg=COLORS.get("fg_secondary", "#bbb"),
            font=("Segoe UI", 10),
            wraplength=600, anchor="w", justify="left",
        ).pack(fill=tk.X)

    def _ensure_sandbox_browser(self, quiet=False):
        """Lazy-create the embedded Sandbox Browser on first Sandbox select
        (or preload). quiet: don't log its initial "Sandbox refreshed"."""
        if self.sandbox_browser is not None:
            return
        root_path = join_native_path(get_rack_settings().get_work_drive(), "_Sandbox")
        self.sandbox_browser = SandboxBrowserPanel(
            self.sandbox_browser_panel, root_path,
            status_callback=None if quiet else self.update_status,
            hint_callback=self._show_hint,
            # One folded state for every category's side panel: the
            # tracker's setting is the source of truth.
            details_collapsed=self._shared_details_collapsed(),
            on_details_collapsed=self._set_shared_details_collapsed,
        )
        self.sandbox_browser.pack(fill=tk.BOTH, expand=True)
        self.sandbox_browser.status_callback = self.update_status

    def _ensure_data_apps(self):
        """Lazy-create the Data Manager's data map (or finish the preload
        that is building it)."""
        if self.data_apps is not None:
            return
        self._finish_pending_preload(("data",))
        if self.data_apps is None:
            self._run_to_end(self._data_apps_builder())

    def _data_apps_builder(self):
        """Build the data map in slices (a generator); self.data_apps is
        only set once it is complete."""
        def app_names():
            try:
                return sorted(a.name for a in load_workstation_apps())
            except Exception:
                logger.exception("Could not read the workstation apps catalog")
                return []

        panel = DataMapPanel(
            self.data_apps_panel, self._make_data_app_tool_row, resolve_tool_ref,
            launch_app=self._launch_data_app, app_names=app_names,
            tool_refs=all_tool_refs, status=self.update_status,
            accent=CATEGORY_COLORS.get("DATA", COLORS["accent"]),
            # One folded state for every category's side panel: the
            # tracker's setting is the source of truth.
            details_collapsed=self._shared_details_collapsed(),
            on_details_collapsed=self._set_shared_details_collapsed,
            hint=self._show_hint,
            build_now=False,
            # Each folder in the mapped software path (P:\Software) is a
            # software setup: its pipeline files
            pipeline_root=self.settings.get_mapped_software_path,
            app_folders=workstation_app_folders,
            # One folder per device (P:\Hardware): listed for the hardware
            # datasets the user adds, never scanned into datasets
            hardware_root=self.settings.get_mapped_hardware_path,
        )
        panel.pack(fill=tk.BOTH, expand=True)
        try:
            yield
            yield from panel.refresh_steps()
        except BaseException:
            panel.destroy()  # closed part-way: start again next time
            raise
        panel.on_details_changed = self._refresh_details_focus
        self.data_apps = panel

    def _launch_data_app(self, name):
        """Start a catalog app from the data map. Locating the exe can hit
        the registry, so it runs off the UI thread."""
        self.update_status(f"Launching {name}...")

        def work():
            try:
                error = launch_workstation_app(name)
            except Exception as e:
                logger.exception(f"Could not launch {name}")
                error = f"Could not launch {name}: {e}"
            if error:
                self.root.after(0, lambda: self.update_status(error, "error"))
            else:
                self.root.after(0, lambda: self.update_status(f"{name} launched.", "success"))

        threading.Thread(target=work, daemon=True).start()

    def _make_data_app_tool_row(self, parent, category_key, script_key, subcat_key, script_data):
        """A sidebar-style tool row for an app card. Kept out of the
        sidebar's keyboard-navigation list (self.tool_buttons)."""
        saved, self.tool_buttons = self.tool_buttons, []
        try:
            self._create_tool_button(parent, category_key, script_key, subcat_key, script_data)
        finally:
            self.tool_buttons = saved

    # ---- Overview board ----------------------------------------------------

    def _ensure_overview(self):
        if self.overview is None:
            self.overview = ProjectOverviewPanel(
                self.overview_panel, self.project_tracker,
                on_show_project=self._show_project_from_overview,
                categories=self._overview_categories,
                status_callback=self.update_status,
                hint_callback=self._show_hint,
            )
            self.overview.pack(fill=tk.BOTH, expand=True)
            # D can step into its Selected Project panel; keep that focus
            # lit when the panel's contents change.
            self.overview.on_details_changed = self._refresh_details_focus
        return self.overview

    def _overview_categories(self):
        """The board's columns: the project categories on the sidebar, in
        its order."""
        keys = [k for k in self.CATEGORY_ORDER + self.OPERATIONS_ORDER if k in CREATIVE_CATEGORIES]
        return [CREATIVE_CATEGORIES[k].get("category_key", k) for k in keys]

    def _show_overview_panel(self):
        """Swap the right-hand slot to the Overview board."""
        self._ensure_overview()
        self._raise_right_panel("overview")
        self.overview.on_shown()

    def _active_overview(self):
        overview = getattr(self, "overview", None)
        if overview is not None and self.right_panel_showing("overview"):
            return overview
        return None

    def _refresh_overview_if_showing(self):
        overview = self._active_overview()
        if overview is not None:
            overview.refresh()

    def _show_project_from_overview(self, project_id):
        """Double-click / Enter on a card: the project in its category,
        selected, with keyboard focus on the list."""
        tracker = self.project_tracker
        project = tracker.db.get_project_by_id(project_id)
        if project is None:
            return
        tracker.focus_project(project_id)
        key = self._project_category_key(project)
        if key:
            self.session.set_categories([key])
            self._flush_category_apply()
            tracker.select_project_by_id(project_id)
        self.focused_panel = "tracker"
        self._update_panel_focus()
        self._focus_tracker_widget()

    def toggle_star(self):
        """F: star or unstar the selected project(s), on the board or in
        the project list."""
        if not self._should_handle_keyboard():
            return
        overview = self._active_overview()
        if overview is not None:
            overview.toggle_star()
        elif self.right_panel_showing("tracker") and getattr(self, "project_tracker", None):
            self.project_tracker.toggle_star()

    def _show_data_apps_panel(self):
        """Swap the right-hand slot to the Data Manager's data map."""
        self._ensure_data_apps()
        self.data_apps.sync_details_collapsed(self._shared_details_collapsed())
        self._raise_right_panel("data")

    def _shared_details_collapsed(self):
        tracker = getattr(self, "project_tracker", None)
        return bool(getattr(tracker, "_details_collapsed", False))

    def _set_shared_details_collapsed(self, collapsed):
        """The Sandbox panel was folded/unfolded: apply it to the tracker's
        panel too (which also saves it)."""
        tracker = getattr(self, "project_tracker", None)
        if tracker is not None and tracker._details_collapsed != collapsed:
            tracker._set_details_collapsed(collapsed)

    def _show_sandbox_browser_panel(self):
        """Swap the right-hand slot to the Sandbox Browser."""
        just_created = self.sandbox_browser is None
        self._ensure_sandbox_browser()
        self.sandbox_browser.sync_details_collapsed(self._shared_details_collapsed())
        self._raise_right_panel("sandbox")
        if just_created:
            return  # it read the folder while being built
        # Re-read the folder from disk shortly after the panel is on screen,
        # not before: the switch itself stays instant, and flicking past
        # Sandbox with the keyboard skips the disk read altogether.
        job = getattr(self, "_sandbox_refresh_job", None)
        if job is not None:
            self.root.after_cancel(job)
        self._sandbox_refresh_job = self.root.after(60, self._refresh_sandbox_if_showing)

    def _refresh_sandbox_if_showing(self):
        self._sandbox_refresh_job = None
        if self.sandbox_browser is not None and self.right_panel_showing("sandbox"):
            self.sandbox_browser.refresh()

    def _show_invoice_manager_panel(self):
        """Swap the right-hand slot to the Invoice Manager.

        If the user has popped the Invoice Manager into its own
        floating window, raise that instead of re-embedding — we never
        want two copies running with separate AppState/monitors.
        """
        if self._detached_invoice_window is not None \
                and self._detached_invoice_window.winfo_exists():
            self._raise_right_panel("blank")
            self._detached_invoice_window.deiconify()
            self._detached_invoice_window.lift()
            self._detached_invoice_window.focus_set()
            return
        self._ensure_invoice_manager()
        self._raise_right_panel("invoice")
        self._update_business_context()

    # ---- the project you came from ----------------------------------------

    def _update_business_context(self):
        """Business shows the current project (the one last selected in the
        tracker) with what applies to it: a new invoice for it, its record,
        and the way back to it."""
        manager = self.invoice_manager
        if manager is None or not hasattr(manager, "set_project_context"):
            return
        project = self.session.project
        if not project:
            manager.set_project_context(None)
            return
        pid = project["id"]
        tracker = self.project_tracker
        on_invoice = None
        if project.get("client_work"):
            def on_invoice():
                row = tracker.db.get_project_by_id(pid)
                if row is not None and not tracker._open_project_invoice(row, state=manager.state):
                    messagebox.showinfo("Invoice", "This project can't be invoiced from here.",
                                        parent=self.root)
        manager.set_project_context(
            project, on_invoice=on_invoice,
            on_record=lambda: tracker.open_project_record(pid),
            on_back=lambda: self._back_to_project(pid))

    def _project_category_key(self, project: Dict) -> Optional[str]:
        category = archive_category_for(project.get("project_type", "")) or project.get("category")
        key = (category or "").upper()
        return key if key in CREATIVE_CATEGORIES else None

    def _back_to_project(self, project_id: str):
        """Leave Business for the project's category, with it selected."""
        tracker = self.project_tracker
        project = tracker.db.get_project_by_id(project_id)
        if project is None:
            return
        tracker.focus_project(project_id)
        self._show_project_category(project)

    def _show_project_category(self, project: Optional[Dict]):
        key = self._project_category_key(project or {})
        if key and key not in self.selected_categories:
            self.session.set_categories([key])
            self._flush_category_apply()

    def _detach_invoice_manager(self):
        """Pop the embedded Invoice Manager out into its own Toplevel.

        Tears down the embedded instance (stopping its WC monitor
        thread) so the floating copy is the sole owner of the
        AppState — otherwise both would poll WooCommerce in parallel.
        """
        # Stop the embedded WC monitor before we drop the reference.
        if self.invoice_manager is not None:
            try:
                monitor = self.invoice_manager.state.wc_monitor()
                if monitor is not None:
                    monitor.stop_monitoring()
            except Exception:
                logger.exception("Failed to stop embedded WC monitor")

        # Destroy embedded widgets and hide the slot.
        for w in self.invoice_manager_panel.winfo_children():
            w.destroy()
        self._raise_right_panel("blank")
        self.invoice_manager = None

        # Reopen as a floating Toplevel — standalone path applies its
        # own title/geometry/icon.
        win = tk.Toplevel(self.root)
        self._detached_invoice_window = win
        win.protocol("WM_DELETE_WINDOW", self._on_detached_invoice_closed)
        self._detached_invoice_manager = _invoice_manager_class()(win)
        win.lift()
        win.focus_set()

    def _on_detached_invoice_closed(self):
        """Clean up after the floating Invoice Manager window is closed.

        Stops the WC monitor so its polling thread doesn't outlive
        the window. Next Business click will lazy-create a fresh
        embedded instance via `_ensure_invoice_manager`.
        """
        if self._detached_invoice_manager is not None:
            try:
                monitor = self._detached_invoice_manager.state.wc_monitor()
                if monitor is not None:
                    monitor.stop_monitoring()
            except Exception:
                logger.exception("Failed to stop detached WC monitor")
        win = self._detached_invoice_window
        self._detached_invoice_window = None
        self._detached_invoice_manager = None
        if win is not None:
            try:
                win.destroy()
            except tk.TclError:
                pass

    def _show_tracker_panel(self):
        """Swap the right-hand slot back to the Project Tracker."""
        self._raise_right_panel("tracker")

    def _hide_right_panels(self):
        """Hide all right-hand slots (operations-only selection)."""
        self._raise_right_panel("blank")

    def _raise_right_panel(self, name):
        """Bring one stacked right-hand panel to the front."""
        if self._right_panel == name:
            return
        previous = self._right_panels.get(self._right_panel)
        self._right_panel = name
        self._right_panels[name].tkraise()
        # Keyboard focus must not stay on a widget that is now hidden behind
        # the new panel (keys and the Windows wheel go to the focus widget).
        if previous is not None:
            try:
                focused = self.root.focus_get()
            except (tk.TclError, KeyError):
                focused = None
            if focused is not None and str(focused).startswith(str(previous) + "."):
                self.root.focus_set()
        # The side panel that had keyboard focus may be gone with it.
        self._refresh_details_focus()

    def right_panel_showing(self, name):
        """True while the stacked right-hand panel `name` ("tracker",
        "invoice", "sandbox", "data" or "blank") is the one in front."""
        return self._right_panel == name

    def _restore_session_state(self):
        """Restore saved state from last session (category, scope, etc.).

        Scopes now live in the shared session (seeded from config at
        construction). If the hub's config has no scope key yet, migrate
        from the tracker's legacy per-tracker settings once.
        """
        if self.config_manager.config.get("filter_scopes") is None and \
                hasattr(self, 'project_tracker') and self.project_tracker is not None:
            legacy = getattr(self.project_tracker, 'filter_scopes', None)
            if legacy:
                self.session.set_scopes(legacy)
                self.config_manager.config["filter_scopes"] = sorted(legacy)
                self.config_manager._save_config()

        self._update_scope_button_styles()

        # Restore last selected categories (multi) from config, falling back
        # to the legacy single-category key.
        saved_list = self.config_manager.config.get("last_selected_categories")
        if saved_list is None:
            legacy = self.config_manager.config.get("last_selected_category")
            saved_list = [legacy] if legacy else []
        # Something is always selected: on a first run (or when the saved
        # category no longer exists) that is the first category.
        valid = [k for k in saved_list if k in self.NAV_ORDER] or [self._fallback_category()]
        self.session.set_categories(valid)
        # The session was seeded with these same values at __init__, so
        # set_categories may no-op and listeners never fire. Sync the UI
        # (button styles, tracker filter) explicitly so the saved
        # selection is visibly restored.
        self._apply_categories()
        self._flush_category_apply()

        # Restoring the category usually refreshed the tracker already; if it
        # didn't (Business/Sandbox selected), build the list once now.
        if getattr(self, 'project_tracker', None) is not None:
            self.project_tracker.flush_initial_refresh()

        # Ensure categories panel is focused by default, the arrow cursor on
        # the restored selection
        self.focused_panel = "categories"
        self.category_focus_index = 0
        self._sync_focus_to_selection()
        self._update_panel_focus()

    def _show_hint(self, text):
        """Show a hint in the status bar header."""
        if hasattr(self, 'header_hint_label'):
            self.header_hint_label.config(text=text)

    def _create_category_button(self, parent, category_key, category_data):
        """Create a square category selection button."""
        color = CATEGORY_COLORS.get(category_key, COLORS["accent"])
        icon = category_data.get("icon", "")
        name = category_data.get("name", category_key)

        shortcut = self.CATEGORY_SHORTCUTS.get(category_key, "")

        # Button container (square)
        btn_size = 115
        btn_frame = tk.Frame(
            parent,
            bg=COLORS["bg_secondary"],
            width=btn_size,
            height=btn_size,
            cursor="hand2"
        )
        btn_frame.pack_propagate(False)

        # Content
        content = tk.Frame(btn_frame, bg=COLORS["bg_secondary"])
        content.place(relx=0.5, rely=0.5, anchor="center")

        # Icon
        icon_label = tk.Label(
            content,
            text=icon,
            font=font.Font(family="Segoe UI Emoji", size=24),
            fg=color,
            bg=COLORS["bg_secondary"]
        )
        icon_label.pack()

        # Name
        name_label = tk.Label(
            content,
            text=name,
            font=font.Font(family="Segoe UI", size=10, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_secondary"]
        )
        name_label.pack(pady=(5, 0))

        # Store references
        self.category_buttons[category_key] = {
            "frame": btn_frame,
            "content": content,
            "icon": icon_label,
            "name": name_label,
            "color": color
        }

        # Hover and click effects
        def on_enter(e):
            if category_key not in self.selected_categories:
                btn_frame.configure(bg=COLORS["bg_hover"])
                content.configure(bg=COLORS["bg_hover"])
                icon_label.configure(bg=COLORS["bg_hover"], fg=color)
                name_label.configure(bg=COLORS["bg_hover"])
            # Show shortcut hint
            if shortcut and hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text=f"Shortcut: {shortcut}")

        def on_leave(e):
            if category_key not in self.selected_categories:
                btn_frame.configure(bg=COLORS["bg_secondary"])
                content.configure(bg=COLORS["bg_secondary"])
                icon_label.configure(bg=COLORS["bg_secondary"], fg=color)
                name_label.configure(bg=COLORS["bg_secondary"])
            # Clear shortcut hint
            if hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text="")

        def on_click(e):
            # Shift+click: toggle this category in the selection.
            # Plain click: collapse the selection to just this one.
            self.session.toggle_category(category_key, additive=event_has_shift(e))

        def on_right_click(e):
            self.open_category_settings(category_key)

        for widget in [btn_frame, content, icon_label, name_label]:
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)
            widget.bind("<Button-1>", on_click)
            if has_category_settings(category_key):
                widget.bind("<Button-3>", on_right_click)

        return btn_frame

    def _create_banner_button(self, parent, category_key, category_data):
        """Create a wide, short banner button (the "banner" style; the
        Sandbox ships with it).

        Unlike _create_category_button's square icon-over-name layout (which
        needs ~70px of vertical room), this lays icon and name out side by
        side on one line so it comfortably fits at half that height.
        """
        color = CATEGORY_COLORS.get(category_key, COLORS["accent"])
        icon = category_data.get("icon", "")
        name = category_data.get("name", category_key)

        btn_frame = tk.Frame(parent, bg=COLORS["bg_secondary"], height=58, cursor="hand2")
        btn_frame.pack_propagate(False)

        content = tk.Frame(btn_frame, bg=COLORS["bg_secondary"])
        content.place(relx=0.5, rely=0.5, anchor="center")

        icon_label = tk.Label(
            content,
            text=icon,
            font=font.Font(family="Segoe UI Emoji", size=18),
            fg=color,
            bg=COLORS["bg_secondary"]
        )
        icon_label.pack(side=tk.LEFT)

        name_label = tk.Label(
            content,
            text=name.upper(),
            font=font.Font(family="Segoe UI", size=12, weight="bold"),
            fg=COLORS["text_primary"],
            bg=COLORS["bg_secondary"]
        )
        name_label.pack(side=tk.LEFT, padx=(10, 0))

        self.category_buttons[category_key] = {
            "frame": btn_frame,
            "content": content,
            "icon": icon_label,
            "name": name_label,
            "color": color
        }

        shortcut = self.CATEGORY_SHORTCUTS.get(category_key, "")

        def on_enter(e):
            if category_key not in self.selected_categories:
                btn_frame.configure(bg=COLORS["bg_hover"])
                content.configure(bg=COLORS["bg_hover"])
                icon_label.configure(bg=COLORS["bg_hover"], fg=color)
                name_label.configure(bg=COLORS["bg_hover"])
            if shortcut and hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text=f"Shortcut: {shortcut}")

        def on_leave(e):
            if category_key not in self.selected_categories:
                btn_frame.configure(bg=COLORS["bg_secondary"])
                content.configure(bg=COLORS["bg_secondary"])
                icon_label.configure(bg=COLORS["bg_secondary"], fg=color)
                name_label.configure(bg=COLORS["bg_secondary"])
            if hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text="")

        def on_click(e):
            self.session.toggle_category(category_key, additive=event_has_shift(e))

        def on_right_click(e):
            self.open_category_settings(category_key)

        for widget in [btn_frame, content, icon_label, name_label]:
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)
            widget.bind("<Button-1>", on_click)
            if has_category_settings(category_key):
                widget.bind("<Button-3>", on_right_click)

        return btn_frame

    # ------------------------------------------------------------------
    # Sidebar layout (Rack Settings > Pipeline)
    # ------------------------------------------------------------------

    CATEGORY_SHORTCUTS = {
        "VISUAL": "Shift+V",
        "REALTIME": "Shift+R",
        "AUDIO": "Shift+A",
        "PHYSICAL": "Shift+P",
        "PHOTO": "Shift+H",
        "WEB": "Shift+W",
        "BUSINESS": "Shift+B",
        "DATA": "Shift+D",
        "OVERVIEW": "Shift+O",
    }

    def _load_sidebar_layout(self):
        """Take the section order and button styles from the current
        pipeline layout (menu keys are the UPPER-cased category keys)."""
        layout = pipeline_layout.current_layout()
        self._sidebar_layout = layout

        def menu_keys(section_key):
            return [k.upper() for k in pipeline_layout.section_items(layout, section_key)
                    if k.upper() in PIPELINE_CATEGORIES]

        self.CATEGORY_ORDER = menu_keys("categories")
        self.OPERATIONS_ORDER = menu_keys("operations")
        self._banner_keys = {
            k.upper() for s in layout["sections"] for k in s["items"]
            if pipeline_layout.item_style(layout, k) == pipeline_layout.STYLE_BANNER}

    def _section_heading(self, section_key):
        return pipeline_layout.section_title(self._sidebar_layout, section_key).upper()

    def _fallback_category(self):
        """What to select when nothing (valid) is: the first-run default if
        it is on the sidebar, else the first item there."""
        order = self.NAV_ORDER
        return self.DEFAULT_CATEGORY if self.DEFAULT_CATEGORY in order else order[0]

    def _populate_selection_grids(self):
        """(Re)build the buttons of both sidebar sections: tiles two per
        row, banners on a row of their own (same rows as the arrow keys
        use, see _category_grid_rows). An empty section hides."""
        self.category_buttons = {}
        for grid, order in ((self.cat_grid, self.CATEGORY_ORDER),
                            (self.ops_grid, self.OPERATIONS_ORDER)):
            for child in grid.winfo_children():
                child.destroy()
            rows = pipeline_layout.grid_rows(order, self._is_banner)
            for r, indices in enumerate(rows):
                for c, i in enumerate(indices):
                    key = order[i]
                    data = PIPELINE_CATEGORIES[key]
                    if self._is_banner(key):
                        btn = self._create_banner_button(grid, key, data)
                        btn.grid(row=r, column=0, columnspan=2, padx=4, pady=4, sticky="nsew")
                    else:
                        btn = self._create_category_button(grid, key, data)
                        btn.grid(row=r, column=c, padx=4, pady=4, sticky="nsew")
        # An empty section takes no room (its title would head nothing).
        if self.CATEGORY_ORDER:
            if not self.categories_section.winfo_ismapped():
                self.categories_section.pack(fill=tk.X, before=self.operations_section)
        else:
            self.categories_section.pack_forget()
        if self.OPERATIONS_ORDER:
            pad = (24, 0) if self.CATEGORY_ORDER else (0, 0)
            self.operations_section.pack(fill=tk.X, pady=pad)
        else:
            self.operations_section.pack_forget()
        self.cat_header.config(text=self._section_heading("categories")
                               if self.CATEGORY_ORDER else self._section_heading("operations"))
        self.ops_header.config(text=self._section_heading("operations"))
        # With Categories empty the fixed top title stands for Operations,
        # so don't repeat it inside the section.
        if self.CATEGORY_ORDER:
            if not self.ops_header.winfo_manager():
                self.ops_header.pack(anchor="w", before=self.ops_grid,
                                     padx=(self.LEFT_CONTENT_INSET - self.LEFT_SECTION_PADX, 0),
                                     pady=(0, self.LEFT_HEADER_GAP))
        else:
            self.ops_header.pack_forget()

    def apply_pipeline_layout(self):
        """Rack Settings > Pipeline was saved: show the new names, icons,
        colours, order and styles right away."""
        layout = pipeline_layout.reload_current()
        apply_label_overrides(pipeline_layout.label_overrides(layout))
        refresh_category_colors()
        refresh_category_labels()
        self._load_sidebar_layout()
        self._populate_selection_grids()
        # Tool pages carry category names/icons; rebuild them on next view.
        self._clear_tools_pages()
        order = self.NAV_ORDER
        kept = [k for k in self.selected_categories if k in order] or [self._fallback_category()]
        if kept != list(self.selected_categories):
            self.session.set_categories(kept)
        self._sync_focus_to_selection()
        self._apply_categories()
        self._flush_category_apply()
        self._update_panel_focus()

    @property
    def primary_category(self):
        """The last-clicked category in the selection, or None."""
        return self.selected_categories[-1] if self.selected_categories else None

    def _select_category(self, category_key):
        """Select a single category (collapse multi-selection to just this one)."""
        self.session.set_categories([category_key])

    def _on_session_change(self, change):
        """Shared-state listener. Sync cached views and re-render."""
        if change == CHANGE_CATEGORIES:
            self.selected_categories = list(self.session.categories)
            self._sync_focus_to_selection()   # e.g. a click: arrows continue from there
            self._apply_categories()
        elif change == CHANGE_SCOPES:
            self.current_scopes = set(self.session.scopes)
            self._apply_scopes()
        elif change == CHANGE_PROJECT:
            self._update_business_context()

    def _apply_categories(self):
        """Push the current category selection to the UI (buttons, tools, tracker)."""
        # Update button styles for every category.
        for key, btn_info in self.category_buttons.items():
            color = btn_info["color"]
            if key in self.selected_categories:
                btn_info["frame"].configure(bg=color)
                btn_info["content"].configure(bg=color)
                btn_info["icon"].configure(bg=color, fg="#ffffff")
                btn_info["name"].configure(bg=color, fg="#ffffff")
            else:
                btn_info["frame"].configure(bg=COLORS["bg_secondary"])
                btn_info["content"].configure(bg=COLORS["bg_secondary"])
                btn_info["icon"].configure(bg=COLORS["bg_secondary"], fg=color)
                btn_info["name"].configure(bg=COLORS["bg_secondary"], fg=COLORS["text_primary"])

        # Everything below is expensive (rebuilds the tool rows, writes the
        # config, swaps the right panel). Run it once after input pauses so
        # rapid WASD/arrow presses only pay for the final category.
        job = getattr(self, "_category_apply_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
        self._category_apply_job = self.root.after(30, self._run_category_apply)

    def _run_category_apply(self):
        self._category_apply_job = None
        self._apply_categories_heavy()

    def _flush_category_apply(self):
        """Run a pending deferred category update right now."""
        job = getattr(self, "_category_apply_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
            self._run_category_apply()

    def _apply_categories_heavy(self):
        # Update tools panel with every selected category.
        self._update_tools_panel(self.selected_categories)

        # Persist selection.
        self.config_manager.config["last_selected_category"] = self.primary_category
        self.config_manager.config["last_selected_categories"] = list(self.selected_categories)
        self.config_manager._save_config()

        # Swap the right panel between Project Tracker (creative
        # categories), Invoice Manager (Business), and the Sandbox
        # Browser (Sandbox). When the selection is operations-only with
        # none of those, everything hides.
        if hasattr(self, 'project_tracker') and self.project_tracker:
            creative_selected = [k for k in self.selected_categories if k in CREATIVE_CATEGORIES]
            business_selected = "BUSINESS" in self.selected_categories
            sandbox_selected = "SANDBOX" in self.selected_categories
            if creative_selected:
                # Creative wins when both creative + business are picked —
                # the tracker is the everyday view; users can still hit
                # the Business button alone to flip to invoices.
                self._show_tracker_panel()
                category_names = [
                    CREATIVE_CATEGORIES.get(k, {}).get("category_key", k) for k in creative_selected
                ]
                if hasattr(self.project_tracker, 'set_categories'):
                    self.project_tracker.set_categories(category_names)
            elif business_selected:
                self._show_invoice_manager_panel()
            elif sandbox_selected:
                self._show_sandbox_browser_panel()
            elif "DATA" in self.selected_categories:
                self._show_data_apps_panel()
            elif "OVERVIEW" in self.selected_categories:
                self._show_overview_panel()
            else:
                self._hide_right_panels()

        # The right-hand panel may have just changed (tracker/sandbox/invoices);
        # keep the keyboard-focus indicator in step with it.
        self._update_panel_indicator()

    def _set_scope(self, scope: str):
        """Keyboard/shortcut entry point: select a single scope."""
        self.session.set_scopes({scope})

    def _apply_scopes(self):
        """Update scope UI and persist. The tracker subscribes to the same
        session and updates itself; no direct push needed."""
        self._update_scope_button_styles()

        # Persist centrally.
        self.config_manager.config["filter_scopes"] = sorted(self.current_scopes)
        self.config_manager._save_config()

        # Update folder path based on new scope (if a category is selected)
        if hasattr(self, '_folder_category') and self._folder_category:
            self._update_notes_button(self._folder_category)

    def _update_scope_button_styles(self):
        """Update scope button visual states based on current selection."""
        if not hasattr(self, 'scope_buttons'):
            return
        for value, btn in self.scope_buttons.items():
            if value in self.current_scopes:
                # Selected state - highlighted
                btn.configure(bg=COLORS["accent"], fg="white")
            else:
                # Unselected state
                btn.configure(bg=COLORS["bg_secondary"], fg="white")

    # How many tools pages (one per category selection) stay built. Switching
    # back to a cached page only re-packs one frame instead of destroying and
    # recreating every row (~100 ms per switch on Windows, where each widget
    # is a native window).
    TOOLS_PAGE_CACHE_SIZE = 12

    def _update_tools_panel(self, category_keys):
        """Update the tools panel to show tools for all selected categories.

        Accepts a list of category keys (ordered; last entry is the primary
        category that drives the notes/folder buttons). For backward compat,
        a single string is also accepted.
        """
        if isinstance(category_keys, str):
            category_keys = [category_keys]

        self.tools_focus_index = 0

        valid_keys = [k for k in category_keys if k in PIPELINE_CATEGORIES]
        if not valid_keys:
            self.tool_buttons = []
            self._show_tools_page(None)
            self.category_panel_outer.pack_forget()
            return

        # Show the category panel in the left panel (full height)
        # Box edges on the content edge, in line with the buttons above
        self.category_panel_outer.pack(fill=tk.BOTH, expand=True,
                                       padx=self.LEFT_CONTENT_INSET, pady=(15, 15))

        key = tuple(valid_keys)
        if len(key) == 1:
            self._finish_pending_preload(("tools", key[0]))
        page = self._tools_pages.pop(key, None)
        if page is None:
            page = self._build_tools_page(valid_keys)
        else:
            # A Traktor tool's out/in mode (or its lock) can be changed from
            # the tool's own window while this page was hidden.
            for tool in page["tools"]:
                if tool.get("refresh_mode"):
                    tool["refresh_mode"]()
        self._tools_pages[key] = page  # most recently used goes last
        while len(self._tools_pages) > self.TOOLS_PAGE_CACHE_SIZE:
            _old_key, old = self._tools_pages.popitem(last=False)
            old["frame"].destroy()

        self._show_tools_page(page)
        self.tool_buttons = page["tools"]
        self.tools_scroll.canvas.yview_moveto(0)
        # If the whole panel scrolls, bring the new tools into view.
        self._reveal_tools()

        # Notes/folder buttons target the primary (last-clicked) category only.
        primary = valid_keys[-1]
        if primary in ("DATA", "OVERVIEW"):
            self.notes_button_container.pack_forget()
        else:
            # Packed before the tools list so it keeps its space when the
            # list has to shrink and scroll.
            self.notes_button_container.pack(fill=tk.X, side=tk.BOTTOM, padx=10, pady=(5, 10),
                                             before=self.tools_section)
            self._update_notes_button(primary)

    def _show_tools_page(self, page):
        """Swap the visible tools page (None hides the current one)."""
        current = self._tools_page
        if current is page:
            return
        if current is not None and current["frame"].winfo_exists():
            current["frame"].pack_forget()
        if page is not None:
            page["frame"].pack(fill=tk.X)
        self._tools_page = page

    def _clear_tools_pages(self):
        """Drop every cached tools page (tool definitions or settings changed);
        the current selection is rebuilt from scratch."""
        self._cancel_pending_tools_preload()
        for page in self._tools_pages.values():
            page["frame"].destroy()
        self._tools_pages.clear()
        self._tools_page = None
        self.tool_buttons = []
        if getattr(self, "selected_categories", None):
            self._update_tools_panel(self.selected_categories)

    def _build_tools_page(self, valid_keys):
        """Build the tool rows for one category selection into a new frame.
        Returns {"frame": frame, "tools": [tool_button dicts]}."""
        return self._run_to_end(self._tools_page_builder(valid_keys))

    def _tools_page_builder(self, valid_keys):
        """_build_tools_page in slices: a generator that yields after each
        tool row and returns the page. If it is closed part-way, the
        half-built frame is destroyed."""
        frame = tk.Frame(self.tools_container, bg=COLORS["bg_secondary"])
        page = {"frame": frame, "tools": []}
        steps = self._fill_tools_page_steps(frame, valid_keys)
        finished = False
        try:
            while True:
                saved_tools, self.tool_buttons = self.tool_buttons, page["tools"]
                try:
                    more = next(steps, StopIteration) is not StopIteration
                finally:
                    self.tool_buttons = saved_tools
                if not more:
                    finished = True
                    return page
                yield
        finally:
            if not finished:
                frame.destroy()

    def _fill_tools_page(self, parent, valid_keys):
        for _ in self._fill_tools_page_steps(parent, valid_keys):
            pass

    def _fill_tools_page_steps(self, parent, valid_keys):
        # Collect tools from every selected category. Each tool is tagged with
        # its source category so it keeps the right color accent. Project-
        # context scripts are surfaced in the project detail Actions section
        # instead, so skip them here.
        all_tools = []
        for category_key in valid_keys:
            category_data = PIPELINE_CATEGORIES[category_key]

            scripts = category_data.get("scripts", {})
            for script_key, script_data in scripts.items():
                if script_data.get("context") == "project":
                    continue
                if script_data.get("show_in_tools") is False:
                    continue
                all_tools.append((category_key, script_key, None, script_data))

            subcategories = category_data.get("subcategories", {})
            for subcat_key, subcat_data in subcategories.items():
                subcat_scripts = subcat_data.get("scripts", {})
                for script_key, script_data in subcat_scripts.items():
                    if script_data.get("context") == "project":
                        continue
                    if script_data.get("show_in_tools") is False:
                        continue
                    all_tools.append((category_key, script_key, subcat_key, script_data))

        if not all_tools:
            placeholder = tk.Label(
                parent,
                text="No tools available\nfor this category",
                font=font.Font(family="Segoe UI", size=10),
                fg=COLORS["text_secondary"],
                bg=COLORS["bg_card"],
                justify="center"
            )
            placeholder.pack(expand=True)
            return

        # Sort by priority within category, then keep categories in selection order.
        cat_order = {k: i for i, k in enumerate(valid_keys)}
        # Subcategories flagged tools_header (e.g. Business > Inventory)
        # sort after the category's other tools, grouped under a header.
        def headed_group(t):
            if not t[2]:
                return ""
            sub = PIPELINE_CATEGORIES[t[0]]["subcategories"].get(t[2], {})
            return t[2] if sub.get("tools_header") else ""

        all_tools.sort(key=lambda t: (
            cat_order[t[0]],
            headed_group(t),
            self._get_script_priority(t[1], t[3].get("name", ""))
        ))

        current_group = None
        for category_key, script_key, subcat_key, script_data in all_tools:
            group = (category_key, headed_group((category_key, script_key, subcat_key)))
            if group[1] and group != current_group:
                sub = PIPELINE_CATEGORIES[category_key]["subcategories"][group[1]]
                tk.Label(
                    parent,
                    text=f"{sub.get('icon', '')} {sub.get('name', group[1])}".strip().upper(),
                    font=font.Font(family="Segoe UI", size=8, weight="bold"),
                    fg=COLORS["text_secondary"],
                    bg=COLORS["bg_secondary"],
                    anchor="w",
                ).pack(fill=tk.X, pady=(8, 2))
            current_group = group
            self._create_tool_button(
                parent,
                category_key,
                script_key,
                subcat_key,
                script_data
            )
            yield

    def _get_traktor_mode(self, module_name):
        """Which mode (export/import) direct-run will replay for a Traktor
        sync tool (Traktor Music, Playlist or Drive Sync) - read straight
        from that script's own saved settings."""
        if not module_name:
            # _compute_sidebar_width()'s probe rows pass no module - they're
            # only measuring chrome width and are never shown or clicked.
            return "export"
        try:
            module = importlib.import_module(module_name)
            mode = module.ConfigManager().settings.last_mode
            return "import" if mode == "import" else "export"
        except Exception as e:
            logger.warning(f"Could not read {module_name} mode: {e}")
            return "export"

    def _is_mode_locked(self, module_name):
        """True when the tool's own settings lock its out/in switch."""
        if not module_name:
            return False
        try:
            module = importlib.import_module(module_name)
            return bool(getattr(module.ConfigManager().settings, "mode_locked", False))
        except Exception as e:
            logger.warning(f"Could not read {module_name} mode lock: {e}")
            return False

    def _set_traktor_mode(self, module_name, mode):
        """Save the mode; False if the tool has it locked (or saving failed)."""
        if not module_name or self._is_mode_locked(module_name):
            return False
        try:
            module = importlib.import_module(module_name)
            module.ConfigManager().update_settings(last_mode=mode)
            return True
        except Exception as e:
            logger.warning(f"Could not save {module_name} mode: {e}")
            return False

    def _create_mode_switch(self, parent, module_name):
        """Two stacked half-height segments acting as a single switch (only
        one selected at a time) - lets you pick which mode a Traktor sync
        tool's direct-run will replay (out=export, in=import) without
        opening the full tool. Each option keeps a consistent color
        (out=green, in=red) whether selected or not, so the two stay
        identifiable at a glance."""
        switch_font = font.Font(family="Segoe UI", size=8)
        out_color, in_color = COLORS["success"], COLORS["error"]

        switch_frame = tk.Frame(
            parent, bg=COLORS["bg_card"], cursor="hand2",
            highlightthickness=1, highlightbackground=COLORS["border"], highlightcolor=COLORS["border"]
        )
        switch_frame.pack(side=tk.LEFT, fill=tk.Y)

        out_label = tk.Label(switch_frame, text="out", font=switch_font)
        out_label.pack(fill=tk.BOTH, expand=True, padx=8, pady=(4, 1))
        in_label = tk.Label(switch_frame, text="in", font=switch_font)
        in_label.pack(fill=tk.BOTH, expand=True, padx=8, pady=(1, 4))

        def refresh(mode):
            # A locked tool keeps its mode: the option that isn't selected is greyed out.
            locked = self._is_mode_locked(module_name)
            idle_fg = "#484f58" if locked else COLORS["text_primary"]  # dim grey, still readable on the card
            cursor = "arrow" if locked else "hand2"
            for widget in (switch_frame, out_label, in_label):
                widget.configure(cursor=cursor)
            if mode == "export":
                out_label.configure(bg=out_color, fg=COLORS["bg_primary"])
                in_label.configure(bg=COLORS["bg_card"], fg=idle_fg)
            else:
                out_label.configure(bg=COLORS["bg_card"], fg=idle_fg)
                in_label.configure(bg=in_color, fg=COLORS["bg_primary"])

        def flash_locked():
            switch_frame.configure(highlightbackground=COLORS["error"], highlightcolor=COLORS["error"],
                                   highlightthickness=2)
            switch_frame.after(700, lambda: switch_frame.configure(
                highlightbackground=COLORS["border"], highlightcolor=COLORS["border"], highlightthickness=1))

        def select(mode):
            # A locked tool keeps its saved mode (untick "lock out/in" in the tool's header to change it).
            if self._is_mode_locked(module_name):
                flash_locked()
                logger.info(f"Mode switch {module_name}: click '{mode}' refused - mode is locked")
            else:
                saved = self._set_traktor_mode(module_name, mode)
                logger.info(f"Mode switch {module_name}: click '{mode}' -> saved={saved}, "
                            f"now '{self._get_traktor_mode(module_name)}'")
            refresh(self._get_traktor_mode(module_name))

        refresh(self._get_traktor_mode(module_name))
        out_label.bind("<Button-1>", lambda e: select("export"))
        in_label.bind("<Button-1>", lambda e: select("import"))
        return lambda: refresh(self._get_traktor_mode(module_name))

    def _create_tool_button(self, parent, category_key, script_key, subcat_key, script_data):
        """Create a professional tool button: an optional settings-gear chip
        (for tools that can run directly from this row) followed by a
        name/arrow chip that fills the rest of the row."""
        color = CATEGORY_COLORS.get(category_key, COLORS["accent"])
        icon = script_data.get("icon", "")
        name = script_data.get("name", script_key)
        has_gear = bool(script_data.get("direct_run"))

        # Fonts are cached: creating new Font objects per row on every
        # category switch is slow and leaks Tk font handles.
        if not hasattr(self, "_tool_icon_font"):
            self._tool_icon_font = font.Font(family="Segoe UI Emoji", size=14)
            self._tool_name_font = font.Font(family="Segoe UI", size=10)
        icon_font = self._tool_icon_font
        name_font = self._tool_name_font

        # Row frame with left color accent
        btn_frame = tk.Frame(parent, bg=COLORS["bg_secondary"], cursor="hand2")
        btn_frame.pack(fill=tk.X, pady=3)

        accent_bar = tk.Frame(btn_frame, bg=color, width=4)
        accent_bar.pack(side=tk.LEFT, fill=tk.Y)

        content = tk.Frame(btn_frame, bg=COLORS["bg_secondary"])
        content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=12, pady=10)

        gear_chip = None
        gear_label = None
        if has_gear:
            gear_chip = tk.Frame(
                content, bg=COLORS["bg_card"], cursor="hand2",
                highlightthickness=1, highlightbackground=COLORS["border"], highlightcolor=COLORS["border"]
            )
            gear_chip.pack(side=tk.LEFT, fill=tk.Y)
            gear_label = tk.Label(gear_chip, text="⚙️", font=icon_font, fg=COLORS["text_secondary"], bg=COLORS["bg_card"])
            gear_label.pack(padx=10, pady=6, fill=tk.Y, expand=True)

            spacer = tk.Frame(content, bg=COLORS["bg_secondary"], width=8)
            spacer.pack(side=tk.LEFT, fill=tk.Y)

        refresh_mode = None
        if script_data.get("mode_switch"):
            refresh_mode = self._create_mode_switch(content, script_data.get("module", ""))

            spacer2 = tk.Frame(content, bg=COLORS["bg_secondary"], width=8)
            spacer2.pack(side=tk.LEFT, fill=tk.Y)

        # Name/arrow chip - fills the remaining width of the row
        name_chip = tk.Frame(
            content, bg=COLORS["bg_card"], cursor="hand2",
            highlightthickness=1, highlightbackground=COLORS["border"], highlightcolor=COLORS["border"]
        )
        name_chip.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        icon_label = tk.Label(name_chip, text=icon, font=icon_font, fg=color, bg=COLORS["bg_card"])
        icon_label.pack(side=tk.LEFT, padx=(10, 0), pady=6)

        name_label = tk.Label(name_chip, text=name, font=name_font, fg=COLORS["text_primary"], bg=COLORS["bg_card"], anchor="w")
        name_label.pack(side=tk.LEFT, padx=(8, 0), pady=6, fill=tk.X, expand=True)

        arrow_label = tk.Label(name_chip, text=">", font=name_font, fg=COLORS["text_secondary"], bg=COLORS["bg_card"])
        arrow_label.pack(side=tk.RIGHT, padx=(0, 10), pady=6)

        # Hover effects - each chip highlights independently, since they
        # trigger different actions (gear opens settings, name runs directly)
        def on_gear_enter(e):
            gear_chip.configure(bg=COLORS["bg_hover"])
            gear_label.configure(bg=COLORS["bg_hover"], fg=color)

        def on_gear_leave(e):
            gear_chip.configure(bg=COLORS["bg_card"])
            gear_label.configure(bg=COLORS["bg_card"], fg=COLORS["text_secondary"])

        def on_gear_click(e):
            self.run_script(category_key, script_key, subcat_key)

        if has_gear:
            for widget in [gear_chip, gear_label]:
                widget.bind("<Enter>", on_gear_enter)
                widget.bind("<Leave>", on_gear_leave)
                widget.bind("<Button-1>", on_gear_click)

        def on_name_enter(e):
            name_chip.configure(bg=COLORS["bg_hover"])
            icon_label.configure(bg=COLORS["bg_hover"])
            name_label.configure(bg=COLORS["bg_hover"])
            arrow_label.configure(bg=COLORS["bg_hover"], fg=color)

        def on_name_leave(e):
            name_chip.configure(bg=COLORS["bg_card"])
            icon_label.configure(bg=COLORS["bg_card"])
            name_label.configure(bg=COLORS["bg_card"])
            arrow_label.configure(bg=COLORS["bg_card"], fg=COLORS["text_secondary"])

        def on_name_click(e):
            self.run_script(category_key, script_key, subcat_key,
                             direct_run=script_data.get("direct_run", False))

        for widget in [name_chip, icon_label, name_label, arrow_label]:
            widget.bind("<Enter>", on_name_enter)
            widget.bind("<Leave>", on_name_leave)
            widget.bind("<Button-1>", on_name_click)

        # Keyboard navigation (a side panel's W/S/arrows) stops on the row
        # once, as its name chip: Enter just runs the tool. The gear and the
        # out/in switch stay mouse-only.
        btn_frame._nav_item = name_chip

        # Store tool button reference for keyboard navigation
        self.tool_buttons.append({
            "name_chip": name_chip,
            "icon_label": icon_label,
            "name_label": name_label,
            "arrow_label": arrow_label,
            "category_key": category_key,
            "script_key": script_key,
            "subcat_key": subcat_key,
            "color": color,
            "refresh_mode": refresh_mode,
            "direct_run": script_data.get("direct_run", False),
        })

    def _create_persistent_notes_button(self):
        """Create persistent Open Directory and Open Notes buttons (called once during setup)."""
        parent = self.notes_button_container

        # Notepad yellow colors (store for hover effects)
        self._notepad_bg = "#FFF9C4"  # Light yellow (notepad color)
        self._notepad_hover = "#E6E0B0"  # Darker yellow for hover (less bright, not more saturated)
        notepad_accent = "#FFD54F"  # Golden accent
        self._notepad_text_color = "#5D4037"  # Brown text for notepad feel

        # Folder button colors (blue theme)
        self._folder_bg = "#E3F2FD"  # Light blue
        self._folder_hover = "#C5D9E8"  # Darker blue for hover (less bright, not more saturated)
        folder_accent = "#2196F3"  # Blue accent
        self._folder_text_color = "#1565C0"  # Dark blue text

        # Store current category for click handler
        self._notes_category = None
        self._folder_path = None
        self._folder_category = None

        # === TOP BUTTON: Open Directory ===
        self._folder_btn_frame = tk.Frame(parent, bg=self._folder_bg, cursor="hand2")
        self._folder_btn_frame.pack(fill=tk.X, pady=(0, 4))

        # Left accent bar (blue)
        folder_accent_bar = tk.Frame(self._folder_btn_frame, bg=folder_accent, width=4)
        folder_accent_bar.pack(side=tk.LEFT, fill=tk.Y)

        # Content area
        self._folder_content = tk.Frame(self._folder_btn_frame, bg=self._folder_bg)
        self._folder_content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=10, pady=8)

        # Folder icon
        self._folder_icon = tk.Label(
            self._folder_content,
            text="📂",
            font=font.Font(family="Segoe UI Emoji", size=12),
            fg=self._folder_text_color,
            bg=self._folder_bg
        )
        self._folder_icon.pack(side=tk.LEFT)

        # Text label
        self._folder_label = tk.Label(
            self._folder_content,
            text="Open Directory",
            font=font.Font(family="Segoe UI", size=9),
            fg=self._folder_text_color,
            bg=self._folder_bg,
            anchor="w"
        )
        self._folder_label.pack(side=tk.LEFT, padx=(6, 0), fill=tk.X, expand=True)

        # Folder button hover effects
        def on_folder_enter(e):
            self._folder_btn_frame.configure(bg=self._folder_hover)
            self._folder_content.configure(bg=self._folder_hover)
            self._folder_icon.configure(bg=self._folder_hover)
            self._folder_label.configure(bg=self._folder_hover)
            # Show shortcut hint in status bar
            if hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text="Shortcut: G or 0")

        def on_folder_leave(e):
            self._folder_btn_frame.configure(bg=self._folder_bg)
            self._folder_content.configure(bg=self._folder_bg)
            self._folder_icon.configure(bg=self._folder_bg)
            self._folder_label.configure(bg=self._folder_bg)
            # Clear shortcut hint
            if hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text="")

        def on_folder_click(e):
            if self._folder_category:
                # Check if project tracker is in archive mode
                is_archive_mode = False
                if hasattr(self, 'project_tracker') and self.project_tracker:
                    if hasattr(self.project_tracker, 'filter_toggles'):
                        statuses = self.project_tracker._get_active_statuses()
                        is_archive_mode = statuses == {"archived"}

                if is_archive_mode:
                    # Open archive directory
                    archive_path = self.settings.get_archive_path(self._folder_category)
                    self.open_folder(archive_path)
                elif self._folder_path:
                    # Open active directory
                    self.open_folder(self._folder_path)

        for widget in [self._folder_btn_frame, self._folder_content, self._folder_icon, self._folder_label]:
            widget.bind("<Enter>", on_folder_enter)
            widget.bind("<Leave>", on_folder_leave)
            widget.bind("<Button-1>", on_folder_click)

        # === BOTTOM BUTTON: Open Notes ===
        self._notes_btn_frame = tk.Frame(parent, bg=self._notepad_bg, cursor="hand2")
        self._notes_btn_frame.pack(fill=tk.X, pady=(0, 5))

        # Left accent bar (golden)
        accent_bar = tk.Frame(self._notes_btn_frame, bg=notepad_accent, width=4)
        accent_bar.pack(side=tk.LEFT, fill=tk.Y)

        # Content area
        self._notes_content = tk.Frame(self._notes_btn_frame, bg=self._notepad_bg)
        self._notes_content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=10, pady=8)

        # Notepad icon
        self._notes_icon = tk.Label(
            self._notes_content,
            text="📝",
            font=font.Font(family="Segoe UI Emoji", size=12),
            fg=self._notepad_text_color,
            bg=self._notepad_bg
        )
        self._notes_icon.pack(side=tk.LEFT)

        # Text label (will be updated when category changes)
        self._notes_label = tk.Label(
            self._notes_content,
            text="Open Notes",
            font=font.Font(family="Segoe UI", size=9),
            fg=self._notepad_text_color,
            bg=self._notepad_bg,
            anchor="w"
        )
        self._notes_label.pack(side=tk.LEFT, padx=(6, 0), fill=tk.X, expand=True)

        # Notes button hover effects
        def on_notes_enter(e):
            self._notes_btn_frame.configure(bg=self._notepad_hover)
            self._notes_content.configure(bg=self._notepad_hover)
            self._notes_icon.configure(bg=self._notepad_hover)
            self._notes_label.configure(bg=self._notepad_hover)
            # Show shortcut hint in status bar
            if hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text="Shortcut: N or .")

        def on_notes_leave(e):
            self._notes_btn_frame.configure(bg=self._notepad_bg)
            self._notes_content.configure(bg=self._notepad_bg)
            self._notes_icon.configure(bg=self._notepad_bg)
            self._notes_label.configure(bg=self._notepad_bg)
            # Clear shortcut hint
            if hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text="")

        def on_notes_click(e):
            if self._notes_category:
                self.open_note(self._notes_category)

        for widget in [self._notes_btn_frame, self._notes_content, self._notes_icon, self._notes_label]:
            widget.bind("<Enter>", on_notes_enter)
            widget.bind("<Leave>", on_notes_leave)
            widget.bind("<Button-1>", on_notes_click)

        # === Category settings (only for categories that have any) ===
        self._cat_settings_bg = COLORS["bg_card"]
        self._cat_settings_btn = tk.Frame(parent, bg=self._cat_settings_bg, cursor="hand2")
        tk.Frame(self._cat_settings_btn, bg=COLORS["text_secondary"], width=4).pack(side=tk.LEFT, fill=tk.Y)
        cat_settings_content = tk.Frame(self._cat_settings_btn, bg=self._cat_settings_bg)
        cat_settings_content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=10, pady=8)
        cat_settings_icon = tk.Label(cat_settings_content, text="⚙️",
                                     font=font.Font(family="Segoe UI Emoji", size=12),
                                     fg=COLORS["text_primary"], bg=self._cat_settings_bg)
        cat_settings_icon.pack(side=tk.LEFT)
        self._cat_settings_label = tk.Label(cat_settings_content, text="Settings",
                                            font=font.Font(family="Segoe UI", size=9),
                                            fg=COLORS["text_primary"], bg=self._cat_settings_bg, anchor="w")
        self._cat_settings_label.pack(side=tk.LEFT, padx=(6, 0), fill=tk.X, expand=True)
        cat_settings_widgets = [self._cat_settings_btn, cat_settings_content,
                                cat_settings_icon, self._cat_settings_label]

        def on_cat_settings_hover(bg):
            for w in cat_settings_widgets:
                w.configure(bg=bg)

        def on_cat_settings_click(e):
            if self._notes_category:
                self.open_category_settings(self._notes_category)

        for widget in cat_settings_widgets:
            widget.bind("<Enter>", lambda e: on_cat_settings_hover(COLORS["bg_hover"]))
            widget.bind("<Leave>", lambda e: on_cat_settings_hover(self._cat_settings_bg))
            widget.bind("<Button-1>", on_cat_settings_click)

    def open_category_settings(self, category_key):
        """Open the settings window of one category (e.g. Photo Settings)."""
        if not has_category_settings(category_key):
            return
        data = PIPELINE_CATEGORIES.get(category_key, {})
        name = data.get("name", category_key.title())
        dialog = CategorySettingsDialog(self.root, self.settings, category_key,
                                        title=name, icon=data.get("icon", ""))
        if dialog.show():
            self.update_status(f"{name} settings saved", "success")
            self._clear_tools_pages()

    def _update_notes_button(self, category_key):
        """Update the notes and folder buttons for the current category."""
        self._notes_category = category_key
        self._notes_label.configure(text=f"{category_key.title()} Notes")
        if has_category_settings(category_key):
            self._cat_settings_label.configure(text=f"{category_key.title()} Settings")
            self._cat_settings_btn.pack(fill=tk.X, pady=(0, 5), after=self._notes_btn_frame)
        else:
            self._cat_settings_btn.pack_forget()

        # Update folder button based on category's folder_path
        category_data = PIPELINE_CATEGORIES.get(category_key, {})
        folder_path = category_data.get('folder_path')

        if folder_path:
            # Categories that support _Personal subfolder
            categories_with_personal = ["visual", "realtime", "web", "photo"]

            # Treat "personal only" (just {"personal"}) as the personal-folder scope.
            personal_only = getattr(self, "current_scopes", set()) == {"personal"}

            # Adjust path based on current scope
            if personal_only and category_key.lower() in categories_with_personal:
                folder_path = os.path.join(folder_path, "_Personal")

            self._folder_path = folder_path
            self._folder_category = category_key
            # Show _Personal in label when in personal scope
            if personal_only and category_key.lower() in categories_with_personal:
                self._folder_label.configure(text=f"{category_key.title()} Personal")
            else:
                self._folder_label.configure(text=f"{category_key.title()} Directory")
            # Re-pack in correct order: folder button first, then notes button
            self._folder_btn_frame.pack(fill=tk.X, pady=(0, 4), before=self._notes_btn_frame)
        else:
            # Hide folder button for categories without folder_path (e.g., Data Manager)
            self._folder_path = None
            self._folder_category = None
            self._folder_btn_frame.pack_forget()

    def setup_grid_layout(self, parent_frame, categories):
        """Setup grid layout for categories."""
        # Create scrollable frame
        scroll_frame = ScrollableFrame(parent_frame, bg=COLORS["bg_primary"])
        scroll_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Get the actual frame to add content to
        content_frame = scroll_frame.get_frame()

        # Create grid of category cards
        columns = 3  # Number of columns in grid
        for i, (category_key, category_data) in enumerate(categories.items()):
            row = i // columns
            col = i % columns

            # Create category card
            card = self.create_category_card(content_frame, category_key, category_data)
            card.grid(row=row, column=col, padx=10, pady=10, sticky="nsew")

            # Configure grid weights for proper expansion
            content_frame.grid_columnconfigure(col, weight=1)

    def open_folder(self, folder_path):
        """Open a folder in the OS file browser."""
        try:
            # Special handling for Business category - open current quarter folder
            library_path = join_native_path(get_rack_settings().get_work_drive(), "_LIBRARY")
            if folder_path == library_path:
                # Get current year and quarter
                now = datetime.datetime.now()
                current_year = now.year
                current_quarter = (now.month - 1) // 3 + 1

                # Construct the quarterly folder path
                boekhouding_base = get_rack_settings().get_boekhouding_base()
                folder_path = join_native_path(boekhouding_base, str(current_year), f"Q{current_quarter}")

            if os.path.exists(folder_path):
                open_path(folder_path)
                self.update_status(f"Opened folder: {folder_path}", "info")
            else:
                self.update_status(f"Folder not found: {folder_path}", "warning")
        except Exception as e:
            self.update_status(f"Error opening folder: {e}", "error")

    def open_logs_folder(self):
        """Open the centralized logs folder in the OS file browser."""
        logs_folder = LOG_DIR
        try:
            # Create the folder if it doesn't exist
            os.makedirs(logs_folder, exist_ok=True)
            open_path(logs_folder)
            self.update_status(f"Opened logs folder: {logs_folder}", "info")
        except Exception as e:
            self.update_status(f"Error opening logs folder: {e}", "error")

    def _add_tooltip(self, widget, text):
        """Add a tooltip to a widget."""
        tooltip = None

        def show_tooltip(event):
            nonlocal tooltip
            x, y, _, _ = widget.bbox("insert") if hasattr(widget, 'bbox') else (0, 0, 0, 0)
            x += widget.winfo_rootx() + 25
            y += widget.winfo_rooty() + 25

            tooltip = tk.Toplevel(widget)
            tooltip.wm_overrideredirect(True)
            tooltip.wm_geometry(f"+{x}+{y}")

            label = tk.Label(
                tooltip,
                text=text,
                bg="#333333",
                fg="white",
                relief=tk.SOLID,
                borderwidth=1,
                font=("Segoe UI", 9),
                padx=8,
                pady=4
            )
            label.pack()

        def hide_tooltip(event):
            nonlocal tooltip
            if tooltip:
                tooltip.destroy()
                tooltip = None

        widget.bind("<Enter>", show_tooltip)
        widget.bind("<Leave>", hide_tooltip)

    def _add_header_hint(self, widget, text):
        """Add a hint that shows in the status bar header when hovering over a widget."""
        def show_hint(event):
            if hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text=text)

        def hide_hint(event):
            if hasattr(self, 'header_hint_label'):
                self.header_hint_label.config(text="")

        widget.bind("<Enter>", show_hint, add="+")
        widget.bind("<Leave>", hide_hint, add="+")

    def open_settings(self):
        """Open the settings dialog, or close it if it's already open.

        The dialog no longer closes itself on Save (so you can keep
        tweaking and saving without losing your place) — this toggle is
        how a second press of the Settings button/shortcut closes it.
        """
        existing = getattr(self, '_settings_dialog', None)
        if existing is not None and existing.dialog.winfo_exists():
            existing._cancel()
            return

        prev_on_bottom = self.settings.get_always_on_bottom()
        dialog = self._settings_dialog = SettingsDialog(
            self.root, self.settings, on_pipeline_saved=self.apply_pipeline_layout)
        saved = dialog.show()
        self._settings_dialog = None
        if saved:
            self.update_status("Settings saved", "success")
            # Reload path config to reflect changes
            self.settings = get_rack_settings()
            # Cached tool rows may reflect the old settings.
            self._clear_tools_pages()
            # Apply always-on-bottom change without restart
            new_on_bottom = self.settings.get_always_on_bottom()
            if new_on_bottom != prev_on_bottom:
                from shared_window_zorder import install_keep_on_bottom, uninstall_keep_on_bottom
                if new_on_bottom:
                    install_keep_on_bottom(self.root)
                else:
                    uninstall_keep_on_bottom(self.root)

    def open_help(self):
        """Open the keyboard shortcuts documentation."""
        shortcuts_path = os.path.join(SCRIPT_FILE_DIR, "SHORTCUTS.md")
        try:
            if os.path.exists(shortcuts_path):
                open_path(shortcuts_path)
                self.update_status("Opened keyboard shortcuts documentation", "info")
            else:
                self.update_status(f"Shortcuts file not found: {shortcuts_path}", "error")
        except Exception as e:
            self.update_status(f"Error opening shortcuts: {e}", "error")

    def refresh_projects(self):
        """Refresh what is on screen (F5 / header Refresh).

        Projects: sync with the folders on disk (non-destructive).
        Sandbox: re-read the folder. Business: reload the open section.
        Data: re-read the data map file.
        """
        panel = getattr(self, "_right_panel", "tracker")
        if panel == "sandbox" and self.sandbox_browser is not None:
            self.sandbox_browser.refresh()
            self.update_status("Sandbox refreshed", "success")
        elif panel == "invoice" and self.invoice_manager is not None:
            self.invoice_manager._reload_active()
            self.update_status("Business refreshed", "success")
        elif panel == "data" and getattr(self, "data_apps", None) is not None:
            self.data_apps.reload()
            self.update_status("Data map reloaded", "success")
        elif panel == "overview" and getattr(self, "overview", None) is not None:
            # Folders moved or made since: sync, then read every folder again.
            self._last_project_sync = time.monotonic()
            overview = self.overview
            self.project_tracker.sync_projects(on_done=lambda _stats: overview.refresh(rescan=True))
            self.update_status("Overview: reading the project folders again")
        elif getattr(self, "project_tracker", None):
            self._last_project_sync = time.monotonic()
            self.project_tracker.refresh_and_import(silent=True)
        else:
            self.update_status("Project Tracker not available", "error")

    def open_note(self, category_key):
        """Open or create a note file for a category."""
        try:
            # Create notes directory if it doesn't exist
            notes_dir = os.path.join(SCRIPT_FILE_DIR, "notes")
            os.makedirs(notes_dir, exist_ok=True)

            # Create note filename based on category key
            note_filename = f"{category_key.lower()}_notes.txt"
            note_path = os.path.join(notes_dir, note_filename)

            # Create the file if it doesn't exist
            if not os.path.exists(note_path):
                with open(note_path, 'w', encoding='utf-8') as f:
                    f.write(f"# Notes for {category_key}\n\n")
                self.update_status(f"Created new note file: {note_filename}", "info")

            # Open the note file with default text editor
            open_path(note_path)
            self.update_status(f"Opened notes: {note_filename}", "info")

        except Exception as e:
            self.update_status(f"Error opening note: {e}", "error")

    def create_category_card(self, parent, category_key, category_data):
        """Create a professional category card."""
        # Main card frame with border
        card_frame = tk.Frame(parent, bg=COLORS["bg_card"], relief=tk.FLAT, bd=0)
        card_frame.configure(highlightbackground=COLORS["border"], highlightthickness=1)

        # Card header with category color
        header_color = CATEGORY_COLORS.get(category_key, COLORS["accent"])
        header_frame = tk.Frame(card_frame, bg=header_color)
        header_frame.pack(fill=tk.X)

        # Make header clickable if folder_path exists (excluding Data Manager)
        folder_path = category_data.get('folder_path')
        if folder_path:
            header_frame.configure(cursor="hand2")

            # Hover effects for clickable header (will be updated later to include notepad icon)
            def on_header_enter(e):
                # Slightly lighten the header color on hover
                lighter_color = self._lighten_color(header_color)
                header_frame.configure(bg=lighter_color)
                header_container.configure(bg=lighter_color)
                header_content.configure(bg=lighter_color)
                text_container.configure(bg=lighter_color)
                icon_label.configure(bg=lighter_color)
                name_label.configure(bg=lighter_color)
                desc_label.configure(bg=lighter_color)

            def on_header_leave(e):
                # Return to original color
                header_frame.configure(bg=header_color)
                header_container.configure(bg=header_color)
                header_content.configure(bg=header_color)
                text_container.configure(bg=header_color)
                icon_label.configure(bg=header_color)
                name_label.configure(bg=header_color)
                desc_label.configure(bg=header_color)

            def on_header_click(e):
                self.open_folder(folder_path)

            header_frame.bind("<Enter>", on_header_enter)
            header_frame.bind("<Leave>", on_header_leave)
            header_frame.bind("<Button-1>", on_header_click)

        # Container frame to hold both header content and notepad icon
        header_container = tk.Frame(header_frame, bg=header_color)
        header_container.pack(fill=tk.X, padx=15, pady=15)

        # If clickable, bind events to header_container too
        if folder_path:
            header_container.configure(cursor="hand2")
            header_container.bind("<Enter>", lambda e: on_header_enter(e))
            header_container.bind("<Leave>", lambda e: on_header_leave(e))
            header_container.bind("<Button-1>", lambda e: on_header_click(e))

        # Category icon and name/description side by side, aligned to the left
        header_content = tk.Frame(header_container, bg=header_color)
        header_content.pack(side=tk.LEFT, anchor="w")  # Align to left

        # If clickable, bind events to header_content too
        if folder_path:
            header_content.configure(cursor="hand2")
            header_content.bind("<Enter>", lambda e: on_header_enter(e))
            header_content.bind("<Leave>", lambda e: on_header_leave(e))
            header_content.bind("<Button-1>", lambda e: on_header_click(e))

        # Icon on the left
        icon_font = font.Font(family="Segoe UI Emoji", size=20)
        icon_label = tk.Label(header_content,
                             text=category_data.get('icon', ''),
                             font=icon_font,
                             fg="#ffffff",
                             bg=header_color)
        icon_label.pack(side=tk.LEFT, anchor="n")  # Anchor to top

        # If clickable, bind events to icon too
        if folder_path:
            icon_label.configure(cursor="hand2")
            icon_label.bind("<Enter>", lambda e: on_header_enter(e))
            icon_label.bind("<Leave>", lambda e: on_header_leave(e))
            icon_label.bind("<Button-1>", lambda e: on_header_click(e))

        # Text container for name and description next to icon
        text_container = tk.Frame(header_content, bg=header_color)
        text_container.pack(side=tk.LEFT, padx=(5, 0), fill=tk.X, expand=True)

        # If clickable, bind events to text container too
        if folder_path:
            text_container.configure(cursor="hand2")
            text_container.bind("<Enter>", lambda e: on_header_enter(e))
            text_container.bind("<Leave>", lambda e: on_header_leave(e))
            text_container.bind("<Button-1>", lambda e: on_header_click(e))

        # Name on top in the text container
        name_font = font.Font(family="Segoe UI", size=13, weight="bold")
        name_label = tk.Label(text_container,
                             text=category_data['name'],
                             font=name_font,
                             fg="#ffffff",
                             bg=header_color,
                             anchor="w")
        name_label.pack(anchor="w", fill=tk.X)

        # If clickable, bind events to name label too
        if folder_path:
            name_label.configure(cursor="hand2")
            name_label.bind("<Enter>", lambda e: on_header_enter(e))
            name_label.bind("<Leave>", lambda e: on_header_leave(e))
            name_label.bind("<Button-1>", lambda e: on_header_click(e))

        # Description underneath the name in the same text container
        desc_font = font.Font(family="Segoe UI", size=9)
        desc_label = tk.Label(text_container,
                             text=category_data["description"],
                             font=desc_font,
                             fg="#ffffff",
                             bg=header_color,
                             justify=tk.LEFT,
                             anchor="w",
                             wraplength=280)
        desc_label.pack(anchor="w", fill=tk.X, pady=(2, 0))

        # If clickable, bind events to description label too
        if folder_path:
            desc_label.configure(cursor="hand2")
            desc_label.bind("<Enter>", lambda e: on_header_enter(e))
            desc_label.bind("<Leave>", lambda e: on_header_leave(e))
            desc_label.bind("<Button-1>", lambda e: on_header_click(e))

        # Notepad icon on the right side with background box
        notepad_container = tk.Frame(header_container, bg=header_color)
        notepad_container.pack(side=tk.RIGHT, anchor="e", padx=(10, 0))

        # Inner frame for the icon with darkened background
        notepad_bg_color = self._darken_color(header_color, 0.3)  # Darken header color by 30%
        notepad_hover_color = self._lighten_color(header_color, 0.15)  # Lighten slightly on hover

        notepad_frame = tk.Frame(notepad_container,
                                bg=notepad_bg_color,
                                cursor="hand2",
                                relief=tk.FLAT,
                                borderwidth=0)
        notepad_frame.pack(padx=2, pady=2)

        notepad_icon_font = font.Font(family="Segoe UI Emoji", size=18)
        notepad_icon = tk.Label(notepad_frame,
                               text="📝",
                               font=notepad_icon_font,
                               fg="#ffffff",
                               bg=notepad_bg_color,
                               cursor="hand2",
                               padx=6,
                               pady=4)
        notepad_icon.pack()

        # Notepad icon hover effects - change background only, no size change
        def on_notepad_enter(e):
            notepad_frame.configure(bg=notepad_hover_color)
            notepad_icon.configure(bg=notepad_hover_color)

        def on_notepad_leave(e):
            notepad_frame.configure(bg=notepad_bg_color)
            notepad_icon.configure(bg=notepad_bg_color)

        def on_notepad_click(e):
            # Stop event propagation to prevent header click
            self.open_note(category_key)
            return "break"

        notepad_frame.bind("<Enter>", on_notepad_enter)
        notepad_frame.bind("<Leave>", on_notepad_leave)
        notepad_frame.bind("<Button-1>", on_notepad_click)

        notepad_icon.bind("<Enter>", on_notepad_enter)
        notepad_icon.bind("<Leave>", on_notepad_leave)
        notepad_icon.bind("<Button-1>", on_notepad_click)

        # Update header hover effects to include notepad container background
        if folder_path:
            original_on_header_enter = on_header_enter
            original_on_header_leave = on_header_leave

            def on_header_enter(e):
                original_on_header_enter(e)
                lighter_color = self._lighten_color(header_color)
                notepad_container.configure(bg=lighter_color)

            def on_header_leave(e):
                original_on_header_leave(e)
                notepad_container.configure(bg=header_color)

            # Rebind the updated functions
            header_frame.unbind("<Enter>")
            header_frame.unbind("<Leave>")
            header_frame.bind("<Enter>", on_header_enter)
            header_frame.bind("<Leave>", on_header_leave)

            # Also update bindings for child widgets
            header_container.unbind("<Enter>")
            header_container.unbind("<Leave>")
            header_container.bind("<Enter>", lambda e: on_header_enter(e))
            header_container.bind("<Leave>", lambda e: on_header_leave(e))

            header_content.unbind("<Enter>")
            header_content.unbind("<Leave>")
            header_content.bind("<Enter>", lambda e: on_header_enter(e))
            header_content.bind("<Leave>", lambda e: on_header_leave(e))

            icon_label.unbind("<Enter>")
            icon_label.unbind("<Leave>")
            icon_label.bind("<Enter>", lambda e: on_header_enter(e))
            icon_label.bind("<Leave>", lambda e: on_header_leave(e))

            text_container.unbind("<Enter>")
            text_container.unbind("<Leave>")
            text_container.bind("<Enter>", lambda e: on_header_enter(e))
            text_container.bind("<Leave>", lambda e: on_header_leave(e))

            name_label.unbind("<Enter>")
            name_label.unbind("<Leave>")
            name_label.bind("<Enter>", lambda e: on_header_enter(e))
            name_label.bind("<Leave>", lambda e: on_header_leave(e))

            desc_label.unbind("<Enter>")
            desc_label.unbind("<Leave>")
            desc_label.bind("<Enter>", lambda e: on_header_enter(e))
            desc_label.bind("<Leave>", lambda e: on_header_leave(e))

        # Card body with scrollable content
        body_frame = tk.Frame(card_frame, bg=COLORS["bg_card"])
        body_frame.pack(fill=tk.BOTH, expand=True)

        # Collect and organize all scripts
        all_scripts = []

        # Direct scripts from category
        scripts = category_data.get("scripts", {})
        for script_key, script_data in scripts.items():
            all_scripts.append({
                'key': script_key,
                'data': script_data,
                'category_key': category_key,
                'subcat_key': None,
                'priority': self._get_script_priority(script_key, script_data['name'])
            })

        # Scripts from subcategories
        subcategories = category_data.get("subcategories", {})
        for subcat_key, subcat_data in subcategories.items():
            subcat_scripts = subcat_data.get("scripts", {})
            for script_key, script_data in subcat_scripts.items():
                all_scripts.append({
                    'key': script_key,
                    'data': script_data,
                    'category_key': category_key,
                    'subcat_key': subcat_key,
                    'subcat_name': subcat_data.get('name', ''),
                    'subcat_icon': subcat_data.get('icon', ''),
                    'priority': self._get_script_priority(script_key, script_data['name'])
                })

        # Sort by priority (folder structure first, then backup, then others)
        all_scripts.sort(key=lambda x: x['priority'])

        # Group scripts by type for display
        folder_scripts = [s for s in all_scripts if s['priority'] == 1]
        backup_scripts = [s for s in all_scripts if s['priority'] == 2]
        other_scripts = [s for s in all_scripts if s['priority'] >= 3]

        # Add folder structure scripts
        if folder_scripts:
            for script in folder_scripts:
                self.create_full_width_script_button(body_frame, script)

        # Add backup scripts
        if backup_scripts:
            for script in backup_scripts:
                self.create_full_width_script_button(body_frame, script)

        # Add other scripts (subcategory headers removed for cleaner UI)
        for script in other_scripts:
            self.create_full_width_script_button(body_frame, script)

        # If no scripts available
        if not all_scripts:
            no_scripts_font = font.Font(family="Segoe UI", size=9, slant="italic")
            no_scripts_label = tk.Label(body_frame,
                                       text="No scripts available yet",
                                       font=no_scripts_font,
                                       fg=COLORS["text_secondary"],
                                       bg=COLORS["bg_card"])
            no_scripts_label.pack(pady=20)

        return card_frame

    def _lighten_color(self, hex_color, factor=0.2):
        """Lighten a hex color by a given factor (0.0 to 1.0)."""
        try:
            # Remove the # if present
            hex_color = hex_color.lstrip('#')

            # Convert to RGB
            rgb = tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))

            # Lighten each component
            rgb_lightened = tuple(min(255, int(c + (255 - c) * factor)) for c in rgb)

            # Convert back to hex
            return '#{:02x}{:02x}{:02x}'.format(*rgb_lightened)
        except:
            # Return original color if conversion fails
            return hex_color

    def _darken_color(self, hex_color, factor=0.2):
        """Darken a hex color by a given factor (0.0 to 1.0)."""
        try:
            # Remove the # if present
            hex_color = hex_color.lstrip('#')

            # Convert to RGB
            rgb = tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))

            # Darken each component
            rgb_darkened = tuple(max(0, int(c * (1 - factor))) for c in rgb)

            # Convert back to hex
            return '#{:02x}{:02x}{:02x}'.format(*rgb_darkened)
        except:
            # Return original color if conversion fails
            return hex_color

    def _get_script_priority(self, script_key, script_name):
        """Get priority for script ordering (1=highest priority)."""
        # Check both script key and name for folder structure
        if 'folder_structure' in script_key.lower() or 'folder structure' in script_name.lower():
            return 1
        # Check for backup scripts
        elif 'backup' in script_key.lower() or 'backup' in script_name.lower():
            return 2
        # Formatting utilities sort last
        elif 'format' in script_key.lower() or 'format' in script_name.lower():
            return 4
        else:
            return 3

    def add_subcategory_header(self, parent, icon, name):
        """Add a subcategory header."""
        # Section title
        title_frame = tk.Frame(parent, bg=COLORS["bg_card"])
        title_frame.pack(fill=tk.X, padx=15, pady=(10, 2))

        title_font = font.Font(family="Segoe UI", size=10, weight="bold")
        title_label = tk.Label(title_frame,
                              text=f"{icon} {name}",
                              font=title_font,
                              fg=COLORS["accent"],
                              bg=COLORS["bg_card"])
        title_label.pack(anchor=tk.W)

    def create_full_width_script_button(self, parent, script):
        """Create a full-width script button with name and description."""
        script_data = script['data']

        # Button frame that spans full width
        button_frame = tk.Frame(parent, bg=COLORS["bg_secondary"], cursor="hand2")
        button_frame.pack(fill=tk.X, pady=2, padx=15)

        # Inner content frame for proper text alignment
        content_frame = tk.Frame(button_frame, bg=COLORS["bg_secondary"])
        content_frame.pack(fill=tk.BOTH, expand=True, padx=15, pady=8)

        # Add hover effect
        def on_enter(e):
            button_frame.configure(bg=COLORS["bg_hover"])
            content_frame.configure(bg=COLORS["bg_hover"])
            name_label.configure(bg=COLORS["bg_hover"])
            desc_label.configure(bg=COLORS["bg_hover"])

        def on_leave(e):
            button_frame.configure(bg=COLORS["bg_secondary"])
            content_frame.configure(bg=COLORS["bg_secondary"])
            name_label.configure(bg=COLORS["bg_secondary"])
            desc_label.configure(bg=COLORS["bg_secondary"])

        button_frame.bind("<Enter>", on_enter)
        button_frame.bind("<Leave>", on_leave)

        # Script name (left aligned, bold)
        name_font = font.Font(family="Segoe UI", size=10, weight="bold")
        name_label = tk.Label(content_frame,
                            text=f"{script_data.get('icon', '▶')} {script_data['name']}",
                            font=name_font,
                            fg=COLORS["text_primary"],
                            bg=COLORS["bg_secondary"],
                            cursor="hand2",
                            anchor="w",
                            justify=tk.LEFT)
        name_label.pack(anchor="w", fill=tk.X)

        # Script description (left aligned, smaller, secondary color)
        desc_font = font.Font(family="Segoe UI", size=8)
        desc_label = tk.Label(content_frame,
                            text=script_data.get('description', ''),
                            font=desc_font,
                            fg=COLORS["text_secondary"],
                            bg=COLORS["bg_secondary"],
                            cursor="hand2",
                            anchor="w",
                            justify=tk.LEFT,
                            wraplength=280)
        desc_label.pack(anchor="w", fill=tk.X, pady=(2, 0))

        # Make the entire frame clickable
        def run_script_wrapper(e=None):
            self.run_script(script['category_key'], script['key'], script.get('subcat_key'))

        button_frame.bind("<Button-1>", run_script_wrapper)
        content_frame.bind("<Button-1>", run_script_wrapper)
        name_label.bind("<Button-1>", run_script_wrapper)
        desc_label.bind("<Button-1>", run_script_wrapper)

        # Bind hover events to all elements
        content_frame.bind("<Enter>", on_enter)
        content_frame.bind("<Leave>", on_leave)
        name_label.bind("<Enter>", on_enter)
        name_label.bind("<Leave>", on_leave)
        desc_label.bind("<Enter>", on_enter)
        desc_label.bind("<Leave>", on_leave)

    def create_status_bar(self):
        """Create professional status bar."""
        status_container = tk.Frame(self.main_container, bg=COLORS["bg_secondary"])
        status_container.pack(fill=tk.X, side=tk.BOTTOM)

        # Collapsible status area - load saved state from config
        self.status_expanded = self.config_manager.config.get("status_log_expanded", True)

        # Status header bar
        header_bar = tk.Frame(status_container, bg=COLORS["border"], height=1)
        header_bar.pack(fill=tk.X)

        header_frame = tk.Frame(status_container, bg=COLORS["bg_secondary"], height=35)
        header_frame.pack(fill=tk.X)
        header_frame.pack_propagate(False)

        # Toggle button
        self.toggle_button = tk.Label(header_frame,
                                     text="▼ Status Log",
                                     font=font.Font(family="Segoe UI", size=10),
                                     fg=COLORS["text_primary"],
                                     bg=COLORS["bg_secondary"],
                                     cursor="hand2")
        self.toggle_button.pack(side=tk.LEFT, padx=30, pady=8)
        self.toggle_button.bind("<Button-1>", self.toggle_status)

        # Hint label for header buttons (right side of status bar)
        self.header_hint_label = tk.Label(header_frame,
                                         text="",
                                         font=font.Font(family="Segoe UI", size=9),
                                         fg=COLORS["text_secondary"],
                                         bg=COLORS["bg_secondary"])
        self.header_hint_label.pack(side=tk.RIGHT, padx=30, pady=8)

        # Status text container
        self.status_text_container = tk.Frame(status_container, bg=COLORS["bg_primary"], height=150)
        self.status_text_container.pack(fill=tk.X, padx=30, pady=(0, 10))
        self.status_text_container.pack_propagate(False)

        # Status text area
        self.status_text = tk.Text(self.status_text_container,
                                  bg=COLORS["bg_primary"],
                                  fg=COLORS["text_primary"],
                                  font=font.Font(family="Consolas", size=9),
                                  relief=tk.FLAT,
                                  wrap=tk.WORD,
                                  height=8,
                                  padx=10,
                                  pady=10)
        # Scrollbar packed before the text widget: a side=LEFT,
        # expand=True widget packed first can crush a fixed-width
        # side=RIGHT sibling packed after it down to ~1px instead of its
        # requested width (same fix as ScrollableFrame above).
        scrollbar = ttk.Scrollbar(self.status_text_container, command=self.status_text.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.status_text.pack(fill=tk.BOTH, expand=True, side=tk.LEFT)
        self.status_text.config(yscrollcommand=scrollbar.set)

        # Configure tags
        self.status_text.tag_configure("error", foreground=COLORS["error"])
        self.status_text.tag_configure("warning", foreground=COLORS["warning"])
        self.status_text.tag_configure("success", foreground=COLORS["success"])
        self.status_text.tag_configure("info", foreground=COLORS["text_primary"])
        self.status_text.tag_configure("timestamp", foreground=COLORS["text_secondary"])

        # Initial message
        self.update_status("FastRack ready", "info")

        # Warn about any missing optional dependencies
        self._check_optional_dependencies()

        # Warn about any configured paths that don't resolve
        self._check_configured_paths()

        # Apply saved collapse state
        if not self.status_expanded:
            self.status_text_container.pack_forget()
            self.toggle_button.config(text="▶ Status Log")

    def _check_configured_paths(self):
        """Validate configured drives/paths; warn in the status log if any are unreachable."""
        checks = [
            ("Active Drive", self.settings.get_work_drive()),
            ("Active Base", self.settings.get_active_base()),
            ("Archive Base", self.settings.get_archive_base()),
            ("Software (NAS)", self.settings.get_mapped_software_path()),
            ("Launchers Path", self.settings.get_launchers_base_path()),
        ]

        missing = []
        for label, value in checks:
            if not value:
                missing.append((label, "(not set)"))
                continue
            ok, msg = self.settings.validate_drive(value)
            if not ok:
                missing.append((label, f"{value} — {msg}"))

        if not missing:
            return

        self.update_status(
            f"{len(missing)} configured path(s) unreachable — open Settings (Ctrl+,) > Paths to fix",
            "warning",
        )
        for label, detail in missing:
            self.update_status(f"  - {label}: {detail}", "warning")
            logger.warning("Configured path unreachable: %s -> %s", label, detail)

    def _check_optional_dependencies(self):
        """Probe optional third-party deps; warn in the status log for any missing."""
        deps = [
            ("PIL", "Pillow", "logo and image processing"),
            ("requests", "requests", "WooCommerce order monitoring"),
            ("yaml", "PyYAML", "invoice template parsing"),
        ]
        if sys.platform == "win32":
            deps.append(("win32com", "pywin32", "Outlook integration, shortcut creation"))

        # find_spec answers "is it installed?" without importing the package
        # (importing requests/win32com just to check costs startup time).
        import importlib.util
        missing = []
        for module_name, pip_name, purpose in deps:
            try:
                found = importlib.util.find_spec(module_name) is not None
            except (ImportError, ValueError):
                found = False
            if not found:
                missing.append((pip_name, purpose))

        if not missing:
            return

        pip_names = " ".join(p for p, _ in missing)
        self.update_status(
            f"Missing optional dependencies — run: pip install {pip_names}",
            "warning",
        )
        for pip_name, purpose in missing:
            self.update_status(f"  - {pip_name}: needed for {purpose}", "warning")
            logger.warning("Missing optional dependency: %s (%s)", pip_name, purpose)

    def toggle_status(self, event=None):
        """Toggle status area visibility."""
        if self.status_expanded:
            self.status_text_container.pack_forget()
            self.toggle_button.config(text="▶ Status Log")
            self.status_expanded = False
        else:
            self.status_text_container.pack(fill=tk.X, padx=30, pady=(0, 10))
            self.toggle_button.config(text="▼ Status Log")
            self.status_expanded = True

        # Save state to config
        self.config_manager.config["status_log_expanded"] = self.status_expanded
        self.config_manager._save_config()

    # The status log keeps this many lines; older ones are dropped so a
    # chatty script can't make every insert slower over a long session.
    STATUS_MAX_LINES = 5000
    # Lines from worker threads are written in batches at most this often.
    STATUS_FLUSH_MS = 100

    def update_status(self, message, status_type="info"):
        """Append a line to the status log.

        Safe to call from worker threads (script runners stream every output
        line through here). Their lines are queued and written by the Tk
        thread in one batch per STATUS_FLUSH_MS, instead of each line
        touching the Text widget from the worker thread and forcing a redraw
        of the whole window. Calls from the Tk thread are written at once, as
        before, so a message shows up before a blocking operation starts.
        """
        entry = (datetime.datetime.now().strftime("%H:%M:%S"), str(message), status_type)
        with self._status_lock:
            self._status_pending.append(entry)
            if threading.current_thread() is not threading.main_thread():
                if self._status_flush_scheduled:
                    return
                self._status_flush_scheduled = True
                schedule = True
            else:
                schedule = False
        if schedule:
            try:
                self.root.after(self.STATUS_FLUSH_MS, self._flush_status)
            except (RuntimeError, tk.TclError):
                # Tk is gone or not running; the next Tk-thread call flushes.
                with self._status_lock:
                    self._status_flush_scheduled = False
            return
        if self._flush_status():
            self.root.update_idletasks()

    def _flush_status(self):
        """Write all queued status lines (Tk thread only). Returns True if
        anything was written."""
        with self._status_lock:
            entries, self._status_pending = self._status_pending, []
            self._status_flush_scheduled = False
        if not entries:
            return False
        text = getattr(self, "status_text", None)
        if text is None:
            # Status bar not built yet (early callbacks during layout):
            # keep the lines for the next flush.
            with self._status_lock:
                self._status_pending[:0] = entries
            return False
        for timestamp, message, status_type in entries:
            text.insert(tk.END, f"[{timestamp}] ", "timestamp")
            text.insert(tk.END, f"{message}\n", status_type)
        lines = int(text.index("end-1c").split(".")[0])
        if lines > self.STATUS_MAX_LINES + 500:  # trim in chunks, not per line
            text.delete("1.0", f"{lines - self.STATUS_MAX_LINES}.0")
        text.see(tk.END)
        return True

    def run_script(self, category_key, script_key, subcat_key=None, direct_run=False):
        """Run a script."""
        # Get script data
        category = PIPELINE_CATEGORIES.get(category_key, {})

        if subcat_key:
            script_data = category.get("subcategories", {}).get(subcat_key, {}).get("scripts", {}).get(script_key)
            config_key = f"{subcat_key}_{script_key}"
        else:
            script_data = category.get("scripts", {}).get(script_key)
            config_key = script_key

        if not script_data:
            self.update_status(f"Script not found: {script_key}", "error")
            return

        # Handle URL shortcuts - open in browser
        if "url" in script_data:
            import webbrowser
            webbrowser.open(script_data["url"])
            self.update_status(f"Opened: {script_data['name']}", "info")
            return

        if "path" not in script_data:
            self.update_status(f"Script not found: {script_key}", "error")
            return

        script_path = script_data["path"]

        # Get script configuration
        script_config = self.config_manager.get_script_config(category_key, config_key)

        # Update last run timestamp
        script_config["last_run"] = datetime.datetime.now().isoformat()
        self.config_manager.update_script_config(category_key, config_key, script_config)

        # Run the script
        self.update_status(f"Starting: {script_data['name']}", "info")

        # The tool's own fixed arguments (one script behind several tools,
        # e.g. Business > Channels), then any set in its settings.
        args = list(script_data.get("script_args", [])) + list(script_config.get("args", []))
        if direct_run:
            args.append("--auto-run")

        # One-click (direct-run) tasks get their own console window on Windows, so each task's live
        # progress stays separate; everything else keeps piping its output into the hub log.
        if direct_run and sys.platform == "win32":
            runner = lambda: ScriptRunner.run_in_console(
                script_path,
                args=args,
                env_vars=script_config.get("env_vars", {}),
                callback=self.update_status,
                title=f"FastRack - {script_data['name']}"
            )
        else:
            runner = lambda: ScriptRunner.run_script(
                script_path,
                args=args,
                env_vars=script_config.get("env_vars", {}),
                callback=self.update_status
            )

        # Run script in a separate thread
        threading.Thread(target=runner, daemon=True).start()

# ====================================
# MAIN APPLICATION ENTRY POINT
# ====================================

def _monitor_rect(root):
    """(left, top, right, bottom) of the monitor the window is mostly on,
    or None when that can't be asked (non-Windows, no HWND yet)."""
    if sys.platform != "win32":
        return None
    try:
        from ctypes import wintypes

        class _MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

        user32 = ctypes.windll.user32
        user32.MonitorFromWindow.restype = wintypes.HMONITOR
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
        hwnd = int(root.wm_frame(), 16)
        monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return None
        r = info.rcMonitor
        return r.left, r.top, r.right, r.bottom
    except (OSError, ValueError, AttributeError, tk.TclError):
        return None


def toggle_fullscreen(root):
    """F11: borderless fullscreen on the monitor the window is on *now*.

    Tk's own fullscreen on Windows always covers the primary monitor (it
    places the window at 0,0), so a window dragged to another monitor
    jumped back on F11. Note the monitor first, go fullscreen, then move
    the borderless window onto that monitor. Leaving fullscreen maximizes
    it there again (the hub's normal state).

    Keep-on-bottom only applies in fullscreen, so the pin is switched
    on or off here to match the new state."""
    from shared_window_zorder import on_fullscreen_changed
    if root.attributes("-fullscreen"):
        root.attributes("-fullscreen", False)
        try:
            root.state("zoomed")
        except tk.TclError:
            pass
        on_fullscreen_changed(root)
        return
    rect = _monitor_rect(root)
    if rect is not None:
        try:
            root.state("normal")
        except tk.TclError:
            pass
    root.attributes("-fullscreen", True)
    on_fullscreen_changed(root)
    if rect is None:
        return
    left, top, right, bottom = rect
    try:
        root.update_idletasks()
        hwnd = int(root.wm_frame(), 16)
        SWP_NOZORDER, SWP_NOACTIVATE = 0x0004, 0x0010
        ctypes.windll.user32.SetWindowPos(hwnd, 0, left, top, right - left, bottom - top,
                                          SWP_NOZORDER | SWP_NOACTIVATE)
    except (OSError, ValueError, AttributeError, tk.TclError):
        pass


def main():
    """Main application entry point."""
    # Setup logging when the app actually runs (not at import time)
    setup_logging("pipeline")
    removed_logs = prune_logs()
    if removed_logs:
        logger.info(f"Removed {removed_logs} old log files")

    root = tk.Tk()

    # Create main application
    app = ProfessionalPipelineGUI(root)

    # Back up the profile (invoice registry, project database, settings)
    # once a day into the synced work folder - see profile_backup.py.
    from profile_backup import AutoBackup
    AutoBackup(root, app.update_status).start()

    # Pin the hub to the bottom of the Windows z-order so it behaves
    # like a launcher pane — other apps and standalone module windows
    # always appear above, even when the user clicks on the hub.
    # Toggleable via rack_settings (ui.always_on_bottom).
    if get_rack_settings().get_always_on_bottom():
        from shared_window_zorder import install_keep_on_bottom
        install_keep_on_bottom(root)

    # Bind keyboard shortcuts - existing
    root.bind('<Control-comma>', lambda e: app.open_settings())
    root.bind('<Control-l>', lambda e: app.open_logs_folder())
    root.bind('<F5>', lambda e: app.refresh_projects())
    root.bind('<F1>', lambda e: app.open_help())
    root.bind('<F11>', lambda e: toggle_fullscreen(root))

    # ====================================
    # FASTRACK KEYBOARD NAVIGATION BINDINGS
    # ====================================

    # Number keys - Global filters (scope 1/2/3, status toggles 4/5/6)
    root.bind('1', lambda e: app._set_scope("personal") if app._should_handle_keyboard() else None)
    root.bind('2', lambda e: app._set_scope("client") if app._should_handle_keyboard() else None)
    root.bind('3', lambda e: app.session.set_scopes({"personal", "client"}) if app._should_handle_keyboard() else None)
    root.bind('4', lambda e: app._toggle_status_filter("active"))
    root.bind('5', lambda e: app._toggle_status_filter("sandbox"))
    root.bind('6', lambda e: app._toggle_status_filter("archived"))

    # Panel navigation (WASD)
    root.bind('w', lambda e: app._nav_panel_up())
    root.bind('W', lambda e: app._nav_panel_up())
    root.bind('s', lambda e: app._nav_panel_down())
    root.bind('S', lambda e: app._nav_panel_down())
    root.bind('a', lambda e: app._nav_panel_left())
    root.bind('A', lambda e: app._nav_panel_left())
    root.bind('d', lambda e: app._nav_panel_right())
    root.bind('D', lambda e: app._nav_panel_right())

    # In-panel navigation (Arrows)
    root.bind('<Up>', lambda e: app._nav_item_up())
    root.bind('<Down>', lambda e: app._nav_item_down())
    root.bind('<Left>', lambda e: app._nav_item_left())
    root.bind('<Right>', lambda e: app._nav_item_right())
    root.bind('<Return>', lambda e: app._on_enter_key())
    root.bind('<Shift-Return>', lambda e: app._on_enter_key(open_window=True))

    # Quick actions
    root.bind('g', lambda e: app._quick_open_folder())
    root.bind('G', lambda e: app._quick_open_folder())
    root.bind('0', lambda e: app._quick_open_folder())  # Alternative for G
    root.bind('n', lambda e: app._quick_open_notes())
    root.bind('N', lambda e: app._quick_open_notes())
    root.bind('.', lambda e: app._quick_open_notes())   # Alternative for N
    root.bind('`', lambda e: app._cycle_scope())
    root.bind('/', lambda e: app._focus_tracker_search())
    root.bind('<Escape>', lambda e: app._on_escape_key())

    # Category quick select (Shift+Key)
    root.bind('<Shift-V>', lambda e: app._quick_select_category('VISUAL'))
    root.bind('<Shift-R>', lambda e: app._quick_select_category('REALTIME'))
    root.bind('<Shift-A>', lambda e: app._quick_select_category('AUDIO'))
    root.bind('<Shift-P>', lambda e: app._quick_select_category('PHYSICAL'))
    root.bind('<Shift-H>', lambda e: app._quick_select_category('PHOTO'))
    root.bind('<Shift-W>', lambda e: app._quick_select_category('WEB'))
    root.bind('<Shift-B>', lambda e: app._quick_select_category('BUSINESS'))
    root.bind('<Shift-D>', lambda e: app._quick_select_category('DATA'))
    root.bind('<Shift-O>', lambda e: app._quick_select_category('OVERVIEW'))

    # Search shortcut
    root.bind('<Control-f>', lambda e: app._focus_tracker_search())
    root.bind('<Control-F>', lambda e: app._focus_tracker_search())

    # New project shortcut
    root.bind('<Control-n>', lambda e: app._new_project())
    root.bind('<Control-N>', lambda e: app._new_project())

    # Toggle project tracker between list and grid view
    root.bind('t', lambda e: app._toggle_tracker_view())
    root.bind('T', lambda e: app._toggle_tracker_view())

    # Collapse/expand the side panels (flanking WASD: Q = left sidebar,
    # E = Selected Project panel on the right)
    for key in ('q', 'Q'):
        root.bind(key, lambda e: app.toggle_left_panel() if app._should_handle_keyboard() else None)
    for key in ('e', 'E'):
        root.bind(key, lambda e: app.toggle_details_panel() if app._should_handle_keyboard() else None)

    # Open project deck shortcut
    root.bind('<Control-d>', lambda e: app.open_project_deck())
    root.bind('<Control-D>', lambda e: app.open_project_deck())
    # Project record: everything about the current project
    root.bind('<Control-i>', lambda e: app.open_project_record())
    root.bind('<Control-I>', lambda e: app.open_project_record())
    # Star / unstar: keep a project on the Overview board
    root.bind('f', lambda e: app.toggle_star())

    # Start the main loop
    root.mainloop()

if __name__ == "__main__":
    main()
