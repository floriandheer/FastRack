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
import tkinter as tk
from tkinter import ttk, font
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
from shared_side_panel import ToggleBar
from rack_settings import get_rack_settings, join_native_path
from shared_open_path import open_path
from shared_scrollable_frame import ScrollableFrame
from shared_scrollbar_style import apply_clean_scrollbars, clean_scrollbar_style
from shared_wheel_scroll import install_wheel_scrolling

from ui_theme import COLORS, make_flat_button
from ui_pipeline_categories import APP_NAME, APP_VERSION, LOGO_PATH, PIPELINE_CATEGORIES
from ui_config_manager import ConfigManager
from ui_settings_dialog import SettingsDialog
from ui_category_settings import CategorySettingsDialog
from category_settings import has_settings as has_category_settings
from ui_script_runner import ScriptRunner
from ui_keyboard_navigator import KeyboardNavigatorMixin
from ui_session_state import SessionState

# Get logger reference (configured in main())
logger = get_logger("pipeline")

# Import Project Tracker for embedded use (from top-level file)
from fastrack_project_explorer import ProjectTrackerApp


# The window's parts, as mixins of ProfessionalPipelineGUI
from ui_hub_preload import HubPreloadMixin
from ui_hub_side_panels import HubSidePanelsMixin
from ui_hub_right_panel import HubRightPanelMixin
from ui_hub_sidebar import HubSidebarMixin
from ui_hub_tools import HubToolsMixin
from ui_hub_notes import HubNotesMixin
from ui_hub_status import HubStatusMixin



# ====================================
# PROFESSIONAL GUI IMPLEMENTATION
# ====================================

class ProfessionalPipelineGUI(
    HubPreloadMixin, HubSidePanelsMixin, HubRightPanelMixin, HubSidebarMixin, HubToolsMixin,
    HubNotesMixin, HubStatusMixin, KeyboardNavigatorMixin,
):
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
