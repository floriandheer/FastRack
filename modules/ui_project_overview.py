"""The Overview: what you are working on, across every category.

Three columns, like the project tracker's:

* CATEGORIES: "All categories", then every project category with how many of
  its projects are on the board. Picking one narrows the list.
* the list: the projects on the board (project_focus decides: starred, worked
  on recently, or every open project of a cleaned-up category), starred
  first, then the most recently worked on. A row shows the client, the
  category, when it was last worked on and the project's next step.
* SELECTED PROJECT: its progress through its workflow, the next step as the
  one primary button (✓ beside it ticks a step the folder can't show), and
  its paths and documents.

Click a row to select it (it becomes the current project, for Business and
Ctrl+I); double-click it, or Enter, to show it in its category. F stars or
unstars it, G opens its folder. Up/Down move through the list, Left/Right
through the categories, D into the side panel.

The board draws at once from what is known (the project store and the
activity file), then reads the folders on a worker thread and redraws when
anything changed: the newest change in each open project's folder (at most
every SCAN_MAX_AGE_S, F5 forces it) and the workflow of the projects on it.
"""

import copy
import threading
import time
import tkinter as tk
from tkinter import font as tkfont, ttk
from typing import Callable, Dict, List, Optional

import project_focus
from project_reads import SelectionReader
from project_paths import existing_folder
import project_workflow
from pipeline_categories import category_display_name
from shared_colors import (ACCENT, BG_DARKEST, BG_HOVER, BG_RAISED_1, BORDER,
                           SUCCESS, TEXT_PRIMARY, WARNING)
from shared_logging import get_logger
from shared_scrollable_frame import ScrollableFrame
from shared_side_panel import SIDE_PANEL_PAD
from ui_theme import make_flat_button, make_icon_button

logger = get_logger(__name__)

STAR_ON, STAR_OFF = "\u2605", "\u2606"   # ★ ☆
STAR_FG = "#e3b341"
FOLD_OPEN, FOLD_CLOSED = "\u25be", "\u25b8"   # ▾ ▸

RECENT_CHOICES = (3, 7, 14, 30, 60, 90)
FEW_CHOICES = (0, 3, 5, 8, 10, 15)

# Settings (tracker_settings.json).
SETTING_AUTO = "overview_auto"
SETTING_RECENT = "overview_recent_days"
SETTING_FEW = "overview_few"
SETTING_FILTER = "overview_category"
SETTING_PATHS_OPEN = "overview_paths_open"

ALL = "*"                       # the "All categories" filter

LIST_BG = BG_DARKEST
FILTER_BG = SIDE_PANEL_BG = BG_RAISED_1
ITEM_BG_SELECTED = "#1c314b"
TEXT_SECONDARY = "#a5b1c2"  # readable on the selected row as well as the list
PRIMARY_BG, PRIMARY_HOVER = "#20743b", "#238442"
SECONDARY_BG, SECONDARY_HOVER = BG_HOVER, BORDER
CATEGORY_COLORS = {"Photo": "#48d6a8", "Audio": "#cd96ff", "Physical": "#fa8dc1",
                   "Web": "#57c9de", "Visual": "#ffae73", "RealTime": "#a7adff"}

STEP_LOOK = {
    project_workflow.DONE: ("✓", SUCCESS, TEXT_PRIMARY),
    project_workflow.SKIPPED: ("–", TEXT_SECONDARY, TEXT_SECONDARY),
    project_workflow.NEXT: ("•", ACCENT, TEXT_PRIMARY),
    project_workflow.TODO: ("", TEXT_SECONDARY, TEXT_SECONDARY),
    project_workflow.BLOCKED: ("!", WARNING, TEXT_PRIMARY),
    project_workflow.UNKNOWN: ("?", WARNING, TEXT_PRIMARY),
}


def _needs_repair(step):
    note = (step.note or "").lower()
    return step.state == project_workflow.NEXT and ("needs repair" in note or "broken link" in note)


def next_step_line(state: Optional[project_workflow.WorkflowState], project: Dict):
    """(text, colour) of the list's NEXT STEP column: the next step; "Ready
    to archive" once every step is done; a step that is stuck, in amber; a
    saved invoice draft in green. ("", ...) without a workflow."""
    if state is None or not state.steps:
        return "", TEXT_SECONDARY
    step = state.next_step
    if step is not None:
        note = (step.note or "").lower()
        if step.action == "invoice" and "draft" in note:
            return "Invoice: draft saved", SUCCESS
        if _needs_repair(step):
            return "Repair link", WARNING
        return step.name, ACCENT
    if state.complete:
        if project.get("status") == "active":
            return "Ready to archive", ACCENT
        return "All steps done", SUCCESS
    stuck = next((s for s in state.steps
                  if s.state in (project_workflow.BLOCKED, project_workflow.UNKNOWN)), None)
    if stuck is not None:
        why = stuck.reason or stuck.note
        return (f"{stuck.name}: {why}" if why else stuck.name), WARNING
    return "", TEXT_SECONDARY


def _read_overview_selection(project, paths):
    folder = existing_folder(paths)
    try:
        return folder, project_workflow.assess(project, folder)
    except Exception as exc:
        logger.warning(f"Overview: could not read the workflow of {project.get('path')}: {exc}")
        return folder, None


class ProjectOverviewPanel(tk.Frame):
    """The Overview. `tracker` is the ProjectTrackerApp: its project store,
    settings, session and project helpers (folder, record, steps, archive)
    are shared."""

    SCAN_MAX_AGE_S = 10 * 60

    def __init__(self, parent, tracker, *, on_show_project: Callable[[str], None],
                 categories: Optional[Callable[[], List[str]]] = None,
                 status_callback: Optional[Callable[[str, str], None]] = None,
                 hint_callback: Optional[Callable[[str], None]] = None):
        super().__init__(parent, bg=LIST_BG)
        self.tracker = tracker
        self.on_show_project = on_show_project
        self._categories = categories
        self.status_callback = status_callback
        self.hint_callback = hint_callback
        # Called when the side panel's contents change (the hub re-lights
        # its keyboard focus there).
        self.on_details_changed: Optional[Callable[[], None]] = None

        settings = tracker.settings
        self.auto = bool(settings.get(SETTING_AUTO, True))
        self.recent_days = int(settings.get(SETTING_RECENT, project_focus.DEFAULT_RECENT_DAYS))
        self.few = int(settings.get(SETTING_FEW, project_focus.DEFAULT_FEW))
        self.category = settings.get(SETTING_FILTER, ALL) or ALL
        self.paths_open = bool(settings.get(SETTING_PATHS_OPEN, False))

        self.board: Optional[project_focus.Board] = None
        self.selected_id: Optional[str] = None
        self._rows: Dict[str, Dict] = {}        # project id -> row widgets
        self._order: List[str] = []             # project ids, top to bottom
        self._filters: Dict[str, Dict] = {}     # category (or ALL) -> filter row widgets
        self._states: Dict[str, Optional[project_workflow.WorkflowState]] = {}
        self._folders = {}
        self._selection_reader = SelectionReader(self, _read_overview_selection, self._accept_selection)
        self._selection_updates = set()
        self._details_for: Optional[str] = None
        self._details_wraps: List[tk.Label] = []
        self._step_labels = []
        self._details_title = self._details_star_btn = None
        self._details_collapsed = False         # never folded (hub keyboard navigation)
        self._worker_running = False
        self._worker_again = None               # a rescan asked for while one runs
        self._wrap_job = None

        self._build()

    # ------------------------------------------------------------------ build

    def _build(self):
        # Left: the categories.
        # Reserve enough space for the label, a three-digit count, icon and insets.
        measure = tkfont.Font(self, family="Segoe UI Semibold", size=10).measure
        self._rail_min = max(170, measure("All projects") + measure("999") + 79)
        self.filter_col = tk.Frame(self, bg=FILTER_BG, width=self._rail_min)
        self.filter_col.pack(side=tk.LEFT, fill=tk.Y)
        self.filter_col.pack_propagate(False)
        tk.Label(self.filter_col, text="CATEGORIES", bg=FILTER_BG, fg=TEXT_SECONDARY,
                 font=("Segoe UI", 8), anchor="w").pack(fill=tk.X, padx=18, pady=(16, 8))
        self.filter_scroll = self._scroll_area(self.filter_col, FILTER_BG)
        self.filter_scroll.pack(fill=tk.BOTH, expand=True)
        self.filter_list = tk.Frame(self.filter_scroll.get_frame(), bg=FILTER_BG)
        self.filter_list.pack(fill=tk.X, padx=12)
        self._build_show_box()
        tk.Frame(self, bg=BORDER, width=1).pack(side=tk.LEFT, fill=tk.Y)

        # Right: the selected project.
        self.details_frame = tk.Frame(self, bg=SIDE_PANEL_BG, width=320)
        self.details_frame.pack(side=tk.RIGHT, fill=tk.Y)
        self.details_frame.pack_propagate(False)
        self._build_details()
        tk.Frame(self, bg=BORDER, width=1).pack(side=tk.RIGHT, fill=tk.Y)

        # Middle: the list.
        center = tk.Frame(self, bg=LIST_BG)
        center.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        head = tk.Frame(center, bg=LIST_BG)
        head.pack(fill=tk.X, padx=23, pady=(14, 0))
        titles = tk.Frame(head, bg=LIST_BG)
        titles.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.title_label = tk.Label(titles, text="", bg=LIST_BG, fg=TEXT_PRIMARY,
                                    font=("Segoe UI", 13, "bold"), anchor="w")
        self.title_label.pack(fill=tk.X)
        self.subtitle_label = tk.Label(titles, text="", bg=LIST_BG, fg=TEXT_SECONDARY,
                                       font=("Segoe UI", 9), anchor="w", justify="left")
        self.subtitle_label.pack(fill=tk.X, pady=(2, 0))

        # Column headings, then the rows (one grid, so the columns line up).
        tk.Frame(center, bg=LIST_BG, height=16).pack(fill=tk.X)
        self.scroll = self._scroll_area(center, LIST_BG)
        self.scroll.pack(fill=tk.BOTH, expand=True, padx=(14, 12), pady=(0, 10))
        self.body = self.scroll.get_frame()
        self.body.grid_columnconfigure(0, weight=5, uniform="overview")
        self.body.grid_columnconfigure(1, weight=4, uniform="overview")
        self.body.bind("<Configure>", self._queue_wrap, add="+")
        self.scroll.canvas.bind("<Configure>", self._queue_wrap, add="+")
        self.details_scroll.canvas.bind("<Configure>", self._queue_wrap, add="+")

        self.empty_label = tk.Label(self.body, text="", bg=LIST_BG, fg=TEXT_SECONDARY,
                                    font=("Segoe UI", 10), justify="left", anchor="w")

        self.bind("<Configure>", self._on_resize, add="+")
        self._style_modes()

    @staticmethod
    def _scroll_area(parent, bg):
        """Keep the scrollbar out of the layout until it is needed."""
        area = ScrollableFrame(parent, bg=bg)
        bar = area.scrollbar
        # Derive a slim scrollbar without changing other hub panels.
        style = ttk.Style(area)
        name = f"Overview.{bar.cget('style')}"
        trough, options = style.layout(bar.cget("style"))[0]
        thumb = [part for part in options.get("children", []) if part[0].endswith(".thumb")]
        if thumb:
            style.layout(name, [(trough, {"sticky": "nswe", "children": thumb})])
        style.configure(name, width=8, arrowsize=8, troughcolor=bg, bordercolor=bg)
        for option in ("background", "lightcolor", "darkcolor"):
            style.map(name, **{option: [("active", "#647489"), ("!active", "#414d5e")]})
        bar.configure(style=name)

        def update(first, last):
            bar.set(first, last)
            if float(first) <= 0 and float(last) >= 1:
                bar.pack_forget()
            elif not bar.winfo_manager():
                bar.pack(side=tk.RIGHT, fill=tk.Y, before=area.canvas)

        area.canvas.configure(yscrollcommand=update)
        return area

    def _build_show_box(self):
        """Under the categories: what is on the board (starred only, or
        starred + automatic) and the two numbers of the automatic rules."""
        rail = self.filter_scroll.get_frame()
        self.busy_label = tk.Label(rail, text="", bg=FILTER_BG, fg=TEXT_SECONDARY,
                                   font=("Segoe UI", 8), anchor="w")
        self.busy_label.pack(side=tk.BOTTOM, fill=tk.X, padx=16, pady=(4, 8))
        self.settings_toggle = make_flat_button(
            rail, "▸  Board settings", self._toggle_settings, bg=FILTER_BG, fg=TEXT_SECONDARY,
            hover_bg=BG_HOVER, hover_fg=ACCENT, font=("Segoe UI Semibold", 9),
            padx=7, pady=7, anchor="w")
        self.settings_toggle.pack(fill=tk.X, padx=12, pady=(15, 2))
        self.settings_box = box = tk.Frame(rail, bg=FILTER_BG)
        self.mode_buttons = {}
        for auto, text, hint in (
                (False, f"{STAR_ON}  Starred", "Only the projects you starred"),
                (True, "Starred + automatic",
                 "Also what you worked on lately, and every open project of a cleaned-up category")):
            btn = make_flat_button(box, text, lambda a=auto: self.set_auto(a),
                                   bg=BG_HOVER, fg=TEXT_SECONDARY, hover_bg=BORDER,
                                   hover_fg=ACCENT, font=("Segoe UI", 9), padx=5, pady=4, anchor="w")
            btn.configure(wraplength=self._rail_min - 54, justify="left")
            btn.pack(fill=tk.X, padx=8, pady=1)
            self._hint(btn, hint)
            self.mode_buttons[auto] = btn

        # The automatic rules, with their two numbers.
        self.rules_box = tk.Frame(box, bg=FILTER_BG)

        def line(text, chip):
            row = tk.Frame(self.rules_box, bg=FILTER_BG)
            row.pack(fill=tk.X, pady=(8, 0))
            tk.Label(row, text=text, bg=FILTER_BG, fg=TEXT_SECONDARY, font=("Segoe UI", 8),
                     anchor="w", justify="left", wraplength=self._rail_min - 52).pack(fill=tk.X)
            holder = tk.Frame(row, bg=FILTER_BG)
            holder.pack(fill=tk.X, pady=(2, 0))
            return chip(holder)

        self.recent_btn = line("Include recent work", lambda parent: self._choice_button(
            parent, RECENT_CHOICES, lambda: self.recent_days, self.set_recent_days,
            lambda v: f"{v} days ▾"))
        self.few_btn = line("Include whole categories with",
                            lambda parent: self._choice_button(
                                parent, FEW_CHOICES, lambda: self.few, self.set_few,
                                lambda v: "none (off) ▾" if v == 0 else f"{v} open or fewer ▾"))

    def _toggle_settings(self):
        if self.settings_box.winfo_manager():
            self.settings_box.pack_forget()
            self.settings_toggle.config(text="▸  Board settings")
        else:
            self.settings_box.pack(fill=tk.X, padx=8)
            self.settings_toggle.config(text="▾  Board settings")
            self.filter_scroll.canvas.update_idletasks()
            self.filter_scroll.canvas.yview_moveto(1)

    def _choice_button(self, parent, choices, get, set_, label):
        """A value in the rules sentence that opens a menu of choices."""
        holder = {}

        def open_menu():
            btn = holder["btn"]
            menu = tk.Menu(btn, tearoff=False, bg=LIST_BG, fg=TEXT_PRIMARY,
                           activebackground=BG_HOVER, activeforeground=ACCENT)
            for value in choices:
                mark = "\u2713 " if value == get() else "   "
                menu.add_command(label=mark + label(value), command=lambda v=value: set_(v))
            try:
                menu.tk_popup(btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height())
            finally:
                menu.grab_release()

        btn = make_flat_button(parent, label(get()), open_menu, bg=BG_HOVER, fg=ACCENT,
                               hover_bg=BORDER, font=("Segoe UI", 9, "bold"), padx=6, pady=1)
        btn.pack(side=tk.LEFT, padx=2)
        holder["btn"] = btn
        btn._label_for = label
        return btn

    def _build_details(self):
        bg = SIDE_PANEL_BG
        pad = SIDE_PANEL_PAD
        tk.Label(self.details_frame, text="SELECTED PROJECT", bg=bg, fg=TEXT_SECONDARY,
                 font=("Segoe UI", 8), anchor="w").pack(fill=tk.X, padx=pad, pady=(16, 0))
        self.details_scroll = self._scroll_area(self.details_frame, bg)
        self.details_scroll.pack(fill=tk.BOTH, expand=True)
        self.details_body = self.details_scroll.get_frame()
        self.details_content = self.details_frame   # the hub's keyboard-focus bar goes here
        self.details_empty = tk.Label(self.details_body, text="Select a project to see where it is.",
                                      bg=bg, fg=TEXT_SECONDARY, font=("Segoe UI", 9), anchor="w",
                                      justify="left")
        self.details_sections = tk.Frame(self.details_body, bg=bg)

    def _hint(self, widget, text):
        if not self.hint_callback:
            return
        widget.bind("<Enter>", lambda e: self.hint_callback(text() if callable(text) else text),
                    add="+")
        widget.bind("<Leave>", lambda e: self.hint_callback(""), add="+")

    def _status(self, message, kind="info"):
        if self.status_callback:
            self.status_callback(message, kind)

    def _on_resize(self, event=None):
        if event is not None and event.widget is not self:
            return
        total = self.winfo_width()
        # Leave room for both text columns when the hub sidebar is expanded.
        rail = max(self._rail_min, min(220, round(total * .17)))
        if int(self.filter_col.cget("width")) != rail:
            self.filter_col.configure(width=rail)
        width = min(434, max(255, round(total * .34)))
        if int(self.details_frame.cget("width")) != width:
            self.details_frame.configure(width=width)
            self._queue_wrap()

    # ------------------------------------------------------------- settings

    def set_auto(self, auto: bool):
        auto = bool(auto)
        if auto == self.auto:
            return
        self.auto = auto
        self.tracker.settings.set(SETTING_AUTO, auto)
        self._style_modes()
        self.refresh()

    def set_recent_days(self, days: int):
        self.recent_days = int(days)
        self.tracker.settings.set(SETTING_RECENT, self.recent_days)
        self.recent_btn.config(text=self.recent_btn._label_for(self.recent_days))
        self.refresh()

    def set_few(self, few: int):
        self.few = int(few)
        self.tracker.settings.set(SETTING_FEW, self.few)
        self.few_btn.config(text=self.few_btn._label_for(self.few))
        self.refresh()

    def set_category(self, category: str):
        """Narrow the list to one category (ALL: every category)."""
        category = category or ALL
        if category == self.category:
            return
        self.category = category
        self.scroll.canvas.yview_moveto(0)
        self.tracker.settings.set(SETTING_FILTER, category)
        self._render()

    def _style_modes(self):
        for auto, btn in self.mode_buttons.items():
            on = auto == self.auto
            btn.configure(bg=ITEM_BG_SELECTED if on else FILTER_BG, fg=ACCENT if on else TEXT_SECONDARY,
                          hover_bg=SECONDARY_HOVER)
        if self.auto:
            self.rules_box.pack(fill=tk.X, padx=10)
        else:
            self.rules_box.pack_forget()

    # ---------------------------------------------------------------- data

    def _category_order(self) -> List[str]:
        if self._categories is not None:
            try:
                order = list(self._categories())
                if order:
                    return order
            except Exception:
                logger.exception("Overview: could not read the category order")
        from pipeline_categories import creative_categories
        return creative_categories()

    def _projects(self) -> List[Dict]:
        return list(self.tracker.db.get_all_projects(status="all"))

    def _activity(self) -> Dict[str, Dict]:
        log = project_focus.activity_log()
        return {p.get("id"): log.get(p.get("id")) for p in self._projects()}

    def compute(self) -> project_focus.Board:
        return project_focus.pick_board(
            self._projects(), self._activity(), auto=self.auto, recent_days=self.recent_days,
            few=self.few, categories=self._category_order())

    def refresh(self, rescan: bool = False):
        """Redraw from what is known, then read folders in the background
        (only stale ones unless rescan)."""
        self.board = self.compute()
        self._render()
        self._start_worker(force=rescan)

    def on_shown(self):
        """The board came to the front (or the window did): redraw, and read
        the folders again when the last read is old. Nothing selected yet:
        the current project, when it is on the board."""
        self.refresh()
        if self.selected_id is None:
            session = getattr(self.tracker, "session", None)
            current = (getattr(session, "project", None) or {}).get("id")
            if current in self._rows:
                self.select(current, focus=False)

    def visible_picks(self) -> List[project_focus.Pick]:
        """The rows of the list, in order: the chosen category's projects, or
        every category's, starred first, then the most recently worked on."""
        if self.board is None:
            return []
        if self.category == ALL:
            picks = [p for c in self.board.columns for p in c.picks]
            picks.sort(key=lambda p: (not p.starred, -(p.when or 0),
                                      (p.project.get("project_name") or "").lower()))
            return picks
        column = self._column(self.category)
        return list(column.picks) if column else []

    def _column(self, category: str) -> Optional[project_focus.Column]:
        if self.board is None:
            return None
        return next((c for c in self.board.columns if c.category == category), None)

    # -------------------------------------------------------------- worker

    def _stale(self, entry: Dict, now: float, force: bool) -> bool:
        return force or not entry.get("scanned") or now - entry["scanned"] > self.SCAN_MAX_AGE_S

    def _resolve(self, project: Dict) -> Optional[str]:
        try:
            return self.tracker._resolve_project_folder(project)
        except Exception:
            return project.get("path")

    def _start_worker(self, force: bool = False):
        """Read on a worker thread: the folders of open projects that are
        stale, then the workflow of every project that ends up on the board.
        Tk is only touched from here (the result is polled)."""
        if self._worker_running:
            self._worker_again = bool(self._worker_again) or force
            return
        now = time.time()
        log = project_focus.activity_log()
        projects = copy.deepcopy(self._projects())
        self._selection_updates.clear()
        paths = {p["id"]: self.tracker._folder_candidates(p) for p in projects}
        stale = [p["id"] for p in project_focus.scan_candidates(projects)
                 if self._stale(log.get(p.get("id")), now, force)]
        activity = {p.get("id"): log.get(p.get("id")) for p in projects}
        settings = dict(auto=self.auto, recent_days=self.recent_days, few=self.few,
                        categories=self._category_order())
        result: Dict = {}

        def work():
            try:
                resolved = {pid: existing_folder(paths[pid]) for pid in stale}
                scans = {pid: project_focus.newest_change(folder) for pid, folder in resolved.items()}
                merged = {pid: dict(entry) for pid, entry in activity.items()}
                for pid, newest in scans.items():
                    merged.setdefault(pid, {})["folder"] = newest
                board = project_focus.pick_board(projects, merged, **settings)
                states = {}
                for column in board.columns:
                    for pick in column.picks:
                        pid = pick.project.get("id")
                        try:
                            if pid not in resolved:
                                resolved[pid] = existing_folder(paths[pid])
                            states[pid] = project_workflow.assess(pick.project, resolved[pid])
                        except Exception as exc:
                            logger.debug(f"Overview: no workflow for {pid}: {exc}")
                            states[pid] = None
                result.update(scans=scans, states=states, folders=resolved)
            except Exception as exc:   # pragma: no cover - reported, never raised into Tk
                result["error"] = exc
            result["done"] = True

        def poll():
            if not result.get("done"):
                try:
                    self.after(40, poll)
                except tk.TclError:
                    self._worker_running = False
                return
            self._worker_running = False
            self._finish_worker(result, now)

        self._worker_running = True
        self.busy_label.config(text="Reading project folders\u2026" if stale else "")
        threading.Thread(target=work, name="overview-scan", daemon=True).start()
        self.after(40, poll)

    def _finish_worker(self, result: Dict, started: float):
        try:
            self.busy_label.config(text="")
        except tk.TclError:
            return
        if "error" in result:
            logger.error(f"Overview: reading project folders failed: {result['error']}")
            self._status("Overview: could not read the project folders", "error")
        else:
            if result["scans"]:
                project_focus.activity_log().record_scans(result["scans"], when=started)
            # A more recent selection read takes precedence over this scan.
            for pid in self._selection_updates:
                result["states"].pop(pid, None)
                result["folders"].pop(pid, None)
            folder_changed = (self._details_for in result["folders"] and
                              self._folders.get(self._details_for) != result["folders"][self._details_for])
            self._folders.update(result["folders"])
            states_changed = any(
                pid not in self._states
                or self._signature(self._states[pid]) != self._signature(state)
                for pid, state in result["states"].items())
            self._states.update(result["states"])
            board = self.compute()
            if folder_changed or states_changed or self._board_signature(board) != self._board_signature(self.board):
                self.board = board
                self._render()
        again, self._worker_again = self._worker_again, None
        if again is not None:
            self._start_worker(force=again)

    @staticmethod
    def _signature(state):
        if state is None:
            return None
        return tuple((s.key, s.state, s.note, s.reason, s.ticked) for s in state.steps)

    @staticmethod
    def _board_signature(board):
        if board is None:
            return None
        return tuple((c.category, c.open_count, c.settled,
                      tuple((p.project.get("id"), tuple(p.reasons), p.when,
                             p.project.get("project_name"), p.project.get("client_name"))
                            for p in c.picks))
                     for c in board.columns)

    # -------------------------------------------------------------- render

    def _render(self):
        """Draw the categories, the list and the side panel from self.board."""
        self._render_filters()
        self._render_heading()
        self._render_list()
        if self.selected_id not in self._rows:
            self.selected_id = None
        self._paint_selection()
        self._show_details(self.selected_id, reassess=False)
        self._queue_wrap()

    def _render_filters(self):
        for child in self.filter_list.winfo_children():
            child.destroy()
        self._filters = {}
        board = self.board
        if board is None:
            return
        if self.category != ALL and self._column(self.category) is None:
            self.category = ALL       # its category left the sidebar
        self._filter_row(ALL, "All projects", board.count, ACCENT,
                         "Every category's projects on the board")
        for column in board.columns:
            name = column.category
            hint = f"{category_display_name(name)}: {self._column_subtitle(column)}"
            self._filter_row(name, category_display_name(name),
                             len(column.picks), CATEGORY_COLORS.get(name, ACCENT), hint,
                             muted=not column.picks)

    @staticmethod
    def _category_icon(parent, key, bg, color):
        """Small single-colour outlines, independent of the platform emoji font."""
        icon = tk.Canvas(parent, width=16, height=16, highlightthickness=0, bg=bg, cursor="hand2")

        def line(*points):
            icon.create_line(*points, fill=color, joinstyle=tk.ROUND)

        if key == "Photo":
            line(1, 5, 5, 5, 6, 3, 10, 3, 11, 5, 15, 5, 15, 13, 1, 13, 1, 5)
            icon.create_oval(5, 6, 11, 12, outline=color)
        elif key == "Audio":
            icon.create_arc(2, 2, 14, 14, start=0, extent=180, style=tk.ARC, outline=color)
            for x in (2, 11):
                icon.create_rectangle(x, 8, x + 3, 14, outline=color)
        elif key == "Physical":
            line(8, 1, 14, 4, 14, 11, 8, 15, 2, 11, 2, 4, 8, 1)
            line(2, 4, 8, 8, 14, 4)
            line(8, 8, 8, 15)
        elif key == "Web":
            icon.create_oval(1, 1, 15, 15, outline=color)
            icon.create_oval(5, 1, 11, 15, outline=color)
            line(1, 8, 15, 8)
        elif key == "Visual":
            icon.create_rectangle(1, 2, 15, 14, outline=color)
            icon.create_oval(4, 4, 7, 7, outline=color)
            line(1, 13, 6, 9, 8, 11, 12, 7, 15, 10)
        elif key == "RealTime":
            line(9, 1, 3, 9, 8, 9, 7, 15, 14, 6, 9, 6, 9, 1)
        else:
            line(1, 5, 8, 1, 15, 5, 8, 9, 1, 5)
            for y in (8, 11):
                line(1, y, 8, y + 4, 15, y)
        return icon

    def _filter_row(self, key, name, count, color, hint, muted=False):
        selected = key == self.category
        bg = ITEM_BG_SELECTED if selected else FILTER_BG
        row = tk.Frame(self.filter_list, bg=bg, cursor="hand2")
        row.pack(fill=tk.X, pady=2)
        bar = tk.Frame(row, bg=ACCENT if selected else bg, width=3)
        bar.pack(side=tk.LEFT, fill=tk.Y)
        icon_lbl = self._category_icon(row, key, bg, color)
        icon_lbl.pack(side=tk.LEFT, padx=(7, 6), pady=10)
        fg = TEXT_SECONDARY if muted and not selected else TEXT_PRIMARY
        name_lbl = tk.Label(row, text=name, bg=bg, fg=fg,
                            font=("Segoe UI Semibold" if selected else "Segoe UI", 10),
                            anchor="w", cursor="hand2")
        count_lbl = tk.Label(row, text=str(count), bg=bg,
                             fg=TEXT_SECONDARY, font=("Segoe UI", 9),
                             cursor="hand2")
        count_lbl.pack(side=tk.RIGHT, padx=(3, 9))
        name_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)
        surface = [row, icon_lbl, name_lbl, count_lbl]
        for w in surface:
            w.bind("<Button-1>", lambda e, k=key: self.set_category(k))
            self._hint(w, hint)
            if not selected:
                w.bind("<Enter>", lambda e: self._tint(surface + [bar], BG_HOVER), add="+")
                w.bind("<Leave>", lambda e: self._tint(surface + [bar], FILTER_BG), add="+")
        self._filters[key] = {"surface": surface, "bar": bar, "count": count_lbl}

    def _column_subtitle(self, column: project_focus.Column) -> str:
        n, shown = column.open_count, len(column.picks)
        if n == 0:
            return "no open projects"
        open_text = f"{n} open project{'s' if n != 1 else ''}"
        if column.settled:
            return f"all {n} open projects" if n != 1 else "its one open project"
        if not self.auto:
            return f"{shown} starred \u00b7 {open_text}"
        if self.few == 0:
            return f"{shown} of {open_text}"
        return f"{shown} of {open_text} \u00b7 all show at {self.few} or fewer"

    def _render_heading(self):
        board = self.board
        if self.category == ALL:
            self.title_label.config(text="All projects")
            if board is None:
                text = ""
            elif self.auto:
                text = (f"Starred, worked on in the last {self.recent_days} days, or in small categories"
                        if self.few else
                        f"Starred or worked on in the last {self.recent_days} days")
            else:
                text = "The projects you starred"
            self.subtitle_label.config(text=text)
            return
        column = self._column(self.category)
        self.title_label.config(text=category_display_name(self.category))
        subtitle = self._column_subtitle(column) if column else ""
        self.subtitle_label.config(text=subtitle[:1].upper() + subtitle[1:])

    def _render_list(self):
        for child in self.body.winfo_children():
            if child is not self.empty_label:
                child.destroy()
        self._rows = {}
        self._order = []
        picks = self.visible_picks()
        if not picks:
            self.empty_label.config(text=self._empty_text())
            self.empty_label.grid(row=0, column=0, columnspan=2, sticky="w", pady=(24, 0))
            return
        self.empty_label.grid_forget()

        for col, text in ((0, "PROJECT"), (1, "NEXT STEP")):
            tk.Label(self.body, text=text, bg=LIST_BG, fg=TEXT_SECONDARY,
                     font=("Segoe UI", 8), anchor="w").grid(
                row=0, column=col, sticky="ew", padx=(10, 0), pady=(0, 6))
        tk.Frame(self.body, bg=BORDER, height=1).grid(row=1, column=0, columnspan=2, sticky="ew")
        for i, pick in enumerate(picks):
            self._row(pick, 2 + 2 * i)

    def _empty_text(self) -> str:
        if self.category == ALL:
            if not self.auto:
                return (f"Nothing starred yet.\n\nStar the projects you are working on: "
                        f"{STAR_OFF} Star in the project panel, or F in the project list.")
            return "Nothing on the board: nothing starred, and nothing worked on lately."
        column = self._column(self.category)
        n = column.open_count if column else 0
        if n == 0:
            return f"{category_display_name(self.category)} has no open projects."
        return (f"Nothing here yet: star one of its {n} open project{'s' if n != 1 else ''} "
                f"(F in its project list).")

    def _row(self, pick: project_focus.Pick, grid_row: int):
        project = pick.project
        pid = project["id"]
        left = tk.Frame(self.body, bg=LIST_BG, cursor="hand2")
        left.grid(row=grid_row, column=0, sticky="nsew")
        right = tk.Frame(self.body, bg=LIST_BG, cursor="hand2")
        right.grid(row=grid_row, column=1, sticky="nsew")
        tk.Frame(self.body, bg=LIST_BG, height=3).grid(row=grid_row + 1, columnspan=2)
        bar = tk.Frame(left, bg=LIST_BG, width=3, cursor="hand2")
        bar.pack(side=tk.LEFT, fill=tk.Y)

        top = tk.Frame(left, bg=LIST_BG, cursor="hand2")
        top.pack(fill=tk.X, padx=(7, 6), pady=(8, 0))
        surface = [left, right, top]
        if pick.starred:
            star = tk.Label(top, text=STAR_ON, bg=LIST_BG, fg=STAR_FG,
                            font=("Segoe UI Symbol", 10), cursor="hand2", padx=0)
            star.pack(side=tk.LEFT, padx=(0, 5))
            surface.append(star)
        name = tk.Label(top, text=project.get("project_name") or "-", bg=LIST_BG, fg=TEXT_PRIMARY,
                        font=("Segoe UI Semibold", 10), anchor="w", justify="left", cursor="hand2")
        name.pack(side=tk.LEFT, fill=tk.X, expand=True)
        sub = tk.Label(left, text=self._row_subline(pick), bg=LIST_BG, fg=TEXT_SECONDARY,
                       font=("Segoe UI", 9), anchor="w", justify="left", cursor="hand2")
        sub.pack(fill=tk.X, padx=(7, 6), pady=(0, 8))

        step_text, step_fg = next_step_line(self._states.get(pid), project)
        step_row = tk.Frame(right, bg=LIST_BG, cursor="hand2")
        step_row.pack(fill=tk.X, expand=True, padx=(10, 6), pady=9)
        dot = tk.Label(step_row, text="\u25cf" if step_text else "", bg=LIST_BG, fg=step_fg,
                       font=("Segoe UI", 8), cursor="hand2")
        dot.pack(side=tk.LEFT)
        step = tk.Label(step_row, text=step_text, bg=LIST_BG, fg=step_fg, font=("Segoe UI", 9),
                        anchor="w", justify="left", cursor="hand2")
        step.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))
        surface += [name, sub, step_row, dot, step]

        for w in surface + [bar]:
            for event, color in (("<Enter>", BG_HOVER), ("<Leave>", LIST_BG)):
                w.bind(event, lambda e, c=color: self._tint(surface + [bar], c)
                       if self.selected_id != pid else None, add="+")
            w.bind("<Button-1>", lambda e, i=pid: self.select(i))
            w.bind("<Double-1>", lambda e, i=pid: self.show_project(i))
        self._hint(left, "Double-click or Enter: show it in its category  \u00b7  "
                         "F: star  \u00b7  G: open its folder")
        self._rows[pid] = {"bar": bar, "surface": surface, "left": left, "right": right, "pick": pick,
                           "name": name, "sub": sub, "step": step, "dot": dot}
        self._order.append(pid)

    def _row_subline(self, pick: project_focus.Pick) -> str:
        project = pick.project
        parts = [project.get("client_name") or ""]
        if self.category == ALL:
            parts.append(category_display_name(project_focus.category_of(project) or ""))
        if project_focus.is_sandbox(project):
            parts.append("Sandbox")
        parts.append(self._when_text(pick))
        return " \u00b7 ".join(p for p in parts if p)

    @staticmethod
    def _when_text(pick) -> str:
        if pick.when is None:
            return ""
        when = project_focus.describe_when(pick.when)
        if pick.what == "Project date":
            return f"dated {when}"
        return f"{pick.what} {when}"

    def _queue_wrap(self, _event=None):
        if self._wrap_job is not None:
            return
        try:
            self._wrap_job = self.after(30, self._apply_wrap)
        except tk.TclError:
            self._wrap_job = None

    def _apply_wrap(self):
        """Wrap the rows' and the side panel's text to their widths."""
        self._wrap_job = None
        width = self.scroll.canvas.winfo_width()
        if width > 1:
            self.subtitle_label.configure(wraplength=max(80, width - 18))
            self.empty_label.configure(wraplength=max(80, width - 18))
            left = max(80, width * 5 // 9 - 24)
            right = max(60, width * 4 // 9 - 36)
            for row in self._rows.values():
                for label, wrap in ((row["name"], left - 20), (row["sub"], left),
                                    (row["step"], right)):
                    if int(label.cget("wraplength") or 0) != wrap:
                        label.configure(wraplength=wrap)
        panel = int(self.details_frame.cget("width")) - 2 * SIDE_PANEL_PAD - 14
        self.details_empty.configure(wraplength=max(80, panel))
        for label, note in self._step_labels:
            available = panel - 32
            if note is not None:
                note.configure(wraplength=max(70, available // 2))
                available -= note.winfo_reqwidth()
            label.configure(wraplength=max(70, available))
        for label in self._details_wraps:
            try:
                label.configure(wraplength=max(80, panel))
            except tk.TclError:
                pass
        if self._details_title is not None and self._details_star_btn is not None:
            try:
                self._details_title.configure(
                    wraplength=max(80, panel - self._details_star_btn.winfo_reqwidth() - 10))
            except tk.TclError:
                pass

    # ----------------------------------------------------------- selection

    @staticmethod
    def _tint(widgets, color):
        for widget in widgets:
            widget.configure(bg=color)

    def _paint_selection(self):
        for pid, row in self._rows.items():
            bg = ITEM_BG_SELECTED if pid == self.selected_id else LIST_BG
            self._tint(row["surface"], bg)
            row["bar"].configure(bg=ACCENT if pid == self.selected_id else bg)

    def select(self, project_id: Optional[str], focus: bool = True):
        """Select a row: the side panel shows it, and it becomes the
        session's current project."""
        if project_id not in self._rows:
            return
        changed = project_id != self.selected_id
        self.selected_id = project_id
        self._paint_selection()
        self._scroll_into_view(project_id)
        if changed:
            self._show_details(project_id)
        project = self.tracker.db.get_project_by_id(project_id)
        session = getattr(self.tracker, "session", None)
        if project is not None and session is not None and hasattr(session, "set_project"):
            session.set_project(self.tracker._session_project(project))
        if focus:
            self.focus_board()

    def selected_project(self) -> Optional[Dict]:
        if not self.selected_id:
            return None
        return self.tracker.db.get_project_by_id(self.selected_id)

    def focus_board(self):
        try:
            self.scroll.canvas.focus_set()
        except tk.TclError:
            pass

    def move_selection(self, dx: int, dy: int):
        """Up/Down: through the list. Left/Right: the previous/next category
        (All categories first)."""
        if dx:
            keys = [ALL] + [c.category for c in (self.board.columns if self.board else [])]
            i = keys.index(self.category) if self.category in keys else 0
            i = max(0, min(len(keys) - 1, i + (1 if dx > 0 else -1)))
            self.set_category(keys[i])
            return
        if not self._order:
            return
        if self.selected_id not in self._order:
            self.select(self._order[0])
            return
        i = self._order.index(self.selected_id) + (1 if dy > 0 else -1 if dy < 0 else 0)
        self.select(self._order[max(0, min(len(self._order) - 1, i))])

    def _scroll_into_view(self, project_id):
        row = self._rows.get(project_id)
        if not row:
            return
        canvas = self.scroll.canvas
        try:
            self.update_idletasks()
            widget = row["left"]
            top = widget.winfo_rooty() - self.body.winfo_rooty()
            bottom = top + widget.winfo_height()
            total = max(1, self.body.winfo_height())
            view_top, view_bottom = canvas.yview()
            if top / total < view_top:
                canvas.yview_moveto(max(0.0, (top - 8) / total))
            elif bottom / total > view_bottom:
                visible = (view_bottom - view_top) * total
                canvas.yview_moveto(max(0.0, (bottom + 8 - visible) / total))
        except tk.TclError:
            pass

    # ---------------------------------------------------------- side panel

    def details_nav_area(self):
        """(frame holding the side panel's clickables, its scroll canvas, the
        scrolled frame), for the hub's keyboard navigation (D)."""
        scroll = self.details_scroll
        return scroll.scrollable_frame, scroll.canvas, scroll.scrollable_frame

    def _show_details(self, project_id: Optional[str], reassess: bool = True):
        """Fill the side panel for a project (None: the empty prompt). The
        workflow is read again from its folder unless reassess is False."""
        for child in self.details_sections.winfo_children():
            child.destroy()
        self._details_wraps = []
        self._step_labels = []
        self._details_title = self._details_star_btn = None
        project = self.tracker.db.get_project_by_id(project_id) if project_id else None
        if project_id != self._details_for:
            self._selection_reader.cancel()
            self.details_scroll.canvas.yview_moveto(0)
        self._details_for = project_id if project else None
        if project is None:
            self.details_sections.pack_forget()
            self.details_empty.pack(fill=tk.X, padx=SIDE_PANEL_PAD, pady=(10, 0))
            self._details_changed()
            return
        self.details_empty.pack_forget()
        self.details_sections.pack(fill=tk.X)
        if reassess or (project_id not in self._states and not self._worker_running):
            self._selection_reader.request(project, self.tracker._folder_candidates(project))
        self._fill_details(project, self._states.get(project_id))
        self._queue_wrap()
        self._details_changed()

    def _accept_selection(self, snapshot, result):
        pid = snapshot["id"]
        if pid != self._details_for:
            return
        project = self.tracker.db.get_project_by_id(pid)
        if project != snapshot:
            if project:
                self._selection_reader.request(project, self.tracker._folder_candidates(project))
            return
        folder, state = result
        changed = (pid not in self._states or self._signature(state) != self._signature(self._states[pid])
                   or self._folders.get(pid) != folder)
        self._selection_updates.add(pid)
        self._folders[pid] = folder
        self._states[pid] = state
        if changed:
            self._update_row_step(pid)
            self._show_details(pid, reassess=False)

    def _assess(self, project):
        try:
            return project_workflow.assess(project, self._resolve(project))
        except Exception as exc:
            logger.warning(f"Overview: could not read the workflow of {project.get('path')}: {exc}")
            return None

    def _details_changed(self):
        if callable(self.on_details_changed):
            try:
                self.on_details_changed()
            except Exception:
                logger.exception("Overview: on_details_changed failed")

    def _update_row_step(self, project_id):
        row = self._rows.get(project_id)
        if not row:
            return
        text, fg = next_step_line(self._states.get(project_id), row["pick"].project)
        row["step"].configure(text=text, fg=fg)
        row["dot"].configure(text="\u25cf" if text else "", fg=fg)

    def _primary_button(self, parent, text, command):
        button = make_flat_button(parent, text, command, bg=PRIMARY_BG, fg="white",
                                  hover_bg=PRIMARY_HOVER, font=("Segoe UI Semibold", 10),
                                  padx=8, pady=10, justify="center")
        button.bind("<Configure>", lambda e: button.configure(wraplength=max(60, e.width - 22)))
        return button

    def _fill_details(self, project: Dict, state):
        bg = SIDE_PANEL_BG
        pad = SIDE_PANEL_PAD
        box = self.details_sections
        pid = project["id"]
        pick = self.board.find(pid) if self.board else None

        title_row = tk.Frame(box, bg=bg)
        title_row.pack(fill=tk.X, padx=pad, pady=(5, 0))
        starred = project_focus.is_starred(project)
        star_btn = make_flat_button(
            title_row, f"{STAR_ON}  Starred" if starred else f"{STAR_OFF}  Star",
            lambda: self.toggle_star(pid), bg=bg, fg=STAR_FG if starred else TEXT_SECONDARY,
            hover_bg=SECONDARY_BG, hover_fg=ACCENT, font=("Segoe UI", 9), padx=8, pady=3)
        star_btn.pack(side=tk.RIGHT, anchor="n", padx=(8, 0))
        self._hint(star_btn, "Unstar (F)" if starred else "Star: keep it on the board (F)")
        title = tk.Label(title_row, text=project.get("project_name") or "-", bg=bg, fg=TEXT_PRIMARY,
                         font=("Segoe UI", 13, "bold"), anchor="w", justify="left")
        title.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._details_title, self._details_star_btn = title, star_btn

        category = project_focus.category_of(project) or ""
        facts = " \u00b7 ".join(p for p in (project.get("client_name"),
                                            category_display_name(category) if category else "",
                                            project.get("date_created")) if p)
        status = "Sandbox" if project_focus.is_sandbox(project) else \
            ("Archived" if project.get("status") == "archived" else "Active")
        if pick is not None and pick.when is not None:
            status += f" \u00b7 {self._when_text(pick)}"
        for text in (facts, status):
            lbl = tk.Label(box, text=text, bg=bg, fg=TEXT_SECONDARY, font=("Segoe UI", 9),
                           anchor="w", justify="left")
            lbl.pack(fill=tk.X, padx=pad)
            self._details_wraps.append(lbl)

        if state is not None and state.steps:
            tk.Frame(box, bg=BORDER, height=1).pack(fill=tk.X, padx=pad, pady=(14, 10))
            head = tk.Frame(box, bg=bg)
            head.pack(fill=tk.X, padx=pad, pady=(0, 6))
            tk.Label(head, text="PROGRESS", bg=bg, fg=TEXT_SECONDARY,
                     font=("Segoe UI", 8)).pack(side=tk.LEFT)
            tk.Label(head, text=f"{state.done_count} of {state.required_count}", bg=bg,
                     fg=TEXT_SECONDARY, font=("Segoe UI", 8)).pack(side=tk.RIGHT)
            for step in state.steps:
                self._progress_row(box, project, step)

        # The one primary button: the next step, else Archive once every
        # step is done, else Open Folder.
        primary = tk.Frame(box, bg=bg)
        primary.pack(fill=tk.X, padx=pad, pady=(14, 0))
        step = state.next_step if state else None
        open_folder_primary = False
        if step is not None:
            if step.allow_tick:
                tick = make_flat_button(primary, "\u2713", lambda: self.tick_step(pid, step.key),
                                        bg=SECONDARY_BG, fg=TEXT_PRIMARY, hover_bg=SECONDARY_HOVER,
                                        font=("Segoe UI", 10, "bold"), padx=10, pady=7)
                tick.pack(side=tk.RIGHT, fill=tk.Y, padx=(4, 0))
                self._hint(tick, f"Mark \u201c{step.name}\u201d as done")
            action = "Repair site link" if _needs_repair(step) else step.name
            btn = self._primary_button(primary, action, lambda: self.run_next_step(pid))
            self._hint(btn, f"Next step: {action}")
        elif state is not None and state.steps and state.complete \
                and project.get("status") == "active":
            btn = self._primary_button(primary, "Archive", lambda: self.archive(pid))
            self._hint(btn, "Every step is done: move it to the archive")
        else:
            btn = self._primary_button(primary, "Open Folder",
                                       lambda: self.open_folder(pid))
            open_folder_primary = True
        btn.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Paths & documents (folds; remembered)
        tk.Frame(box, bg=BORDER, height=1).pack(fill=tk.X, padx=pad, pady=(14, 8))
        glyph = FOLD_OPEN if self.paths_open else FOLD_CLOSED
        toggle = make_flat_button(box, f"{glyph}  Paths & documents", self.toggle_paths,
                                  bg=bg, fg=TEXT_PRIMARY, hover_bg=SECONDARY_BG, hover_fg=ACCENT,
                                  font=("Segoe UI Semibold", 9), padx=4, pady=3, anchor="w")
        toggle.pack(fill=tk.X, padx=(pad - 4, pad))
        if self.paths_open:
            self._paths_section(box, project, open_folder_primary)
        tk.Frame(box, bg=bg, height=pad).pack(fill=tk.X)

    def _progress_row(self, box, project, step):
        """One checklist row: glyph, step name, and on the right what the
        folder showed. A step that can be ticked is ticked (or unticked) by
        clicking its row, as in the tracker."""
        bg = SIDE_PANEL_BG
        glyph, glyph_fg, name_fg = STEP_LOOK.get(step.state, STEP_LOOK[project_workflow.TODO])
        full_note = step.reason or step.note or ""
        if step.optional and step.state in (project_workflow.NEXT, project_workflow.TODO):
            full_note = f"Optional \u00b7 {full_note}" if full_note else "Optional"
        if _needs_repair(step):
            glyph, glyph_fg, full_note = "!", WARNING, "Broken link"
        row = tk.Frame(box, bg=bg)
        row.pack(fill=tk.X, padx=SIDE_PANEL_PAD, pady=5)
        parts = [row]
        g = tk.Canvas(row, width=16, height=16, bg=bg, highlightthickness=0)
        g.create_oval(1, 1, 14, 14, outline=glyph_fg)
        g.create_text(8, 8, text=glyph, fill=glyph_fg, font=("Segoe UI Symbol", 8))
        g.pack(side=tk.LEFT, padx=(0, 7))
        weight = "bold" if step.state == project_workflow.NEXT else "normal"
        n = tk.Label(row, text=step.name, bg=bg, fg=name_fg, font=("Segoe UI", 9, weight),
                     anchor="w", justify="left", padx=0)
        n.pack(side=tk.LEFT, fill=tk.X, expand=True)
        parts += [g, n]
        nl = None
        if full_note:
            nl = tk.Label(row, text=full_note, bg=bg, fg=TEXT_SECONDARY, font=("Segoe UI", 9),
                          anchor="e", justify="right", padx=0)
            nl.pack(side=tk.RIGHT, padx=(6, 0))
            parts.append(nl)
        self._step_labels.append((n, nl))
        if full_note:
            for part in parts:
                self._hint(part, full_note)
        if not step.allow_tick or (not step.ticked and step.state not in (
                project_workflow.NEXT, project_workflow.TODO)):
            return
        value = not step.ticked
        hint = (f"Click: mark \u201c{step.name}\u201d as done" if value
                else f"Click: untick \u201c{step.name}\u201d")
        for w in parts:
            w.configure(cursor="hand2")
            w.bind("<Button-1>", lambda e, k=step.key, v=value: self.tick_step(project["id"], k, v))
        self._hint(row, hint)

    def _paths_section(self, box, project, open_folder_primary):
        bg = SIDE_PANEL_BG
        pad = SIDE_PANEL_PAD
        pid = project["id"]
        folder = self._folders.get(pid, project.get("path")) or ""
        tk.Label(box, text="Folder", bg=bg, fg=TEXT_SECONDARY, font=("Segoe UI", 8),
                 anchor="w").pack(fill=tk.X, padx=pad, pady=(8, 0))
        link = tk.Label(box, text=folder or "-", bg=bg, fg=ACCENT, font=("Segoe UI", 9),
                        cursor="hand2", anchor="w", justify="left")
        link.pack(fill=tk.X, padx=pad)
        link.bind("<Button-1>", lambda e: self.open_folder(pid))
        link.bind("<Button-3>", lambda e: self._copy(folder))
        self._hint(link, "Click: open  \u00b7  Right-click: copy path")
        self._details_wraps.append(link)

        buttons = tk.Frame(box, bg=bg)
        buttons.pack(fill=tk.X, padx=pad, pady=(10, 0))
        category = project_focus.category_of(project) or ""
        items = []
        if not open_folder_primary:
            items.append(("\U0001F4C2", "Open Folder  (G)", lambda: self.open_folder(pid)))
        items += [
            ("\U0001F4CB", "Project record  (Ctrl+I)",
             lambda: self.tracker.open_project_record(pid)),
            ("\u29c9", "Pop out  (Ctrl+D)", lambda: self.pop_out(pid)),
            ("\u2197", f"Show in {category_display_name(category) or 'its category'}  (Enter)",
             lambda: self.show_project(pid)),
        ]
        for icon, text, command in items:
            make_icon_button(buttons, icon, text, command, bg=SECONDARY_BG, fg=TEXT_PRIMARY,
                             hover_bg=SECONDARY_HOVER, font=("Segoe UI", 9),
                             icon_font=("Segoe UI Emoji", 10), padx=10, pady=5,
                             icon_width=20, gap=6).pack(fill=tk.X, pady=2)

    def _copy(self, text):
        if not text:
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
            self._status(f"Copied: {text}")
        except tk.TclError:
            pass

    def toggle_paths(self):
        self.paths_open = not self.paths_open
        self.tracker.settings.set(SETTING_PATHS_OPEN, self.paths_open)
        self._show_details(self._details_for, reassess=False)

    # ------------------------------------------------------------- actions

    def activate_selected(self):
        if self.selected_id:
            self.show_project(self.selected_id)

    def show_project(self, project_id: str):
        self.on_show_project(project_id)

    def _project(self, project_id: Optional[str]) -> Optional[Dict]:
        project_id = project_id or self.selected_id
        return self.tracker.db.get_project_by_id(project_id) if project_id else None

    def toggle_star(self, project_id: Optional[str] = None):
        project_id = project_id or self.selected_id
        if not project_id:
            return
        tracker = self.tracker
        if hasattr(tracker, "toggle_star"):
            tracker.toggle_star([project_id])     # also updates the tracker's views
        else:
            project_focus.toggle_star(tracker.db, project_id)
            self.refresh()

    def open_folder(self, project_id: Optional[str] = None):
        project = self._project(project_id)
        if project is not None:
            self.tracker._open_project_folder(project)

    def pop_out(self, project_id: Optional[str] = None):
        project = self._project(project_id)
        if project is not None and hasattr(self.tracker, "open_deck_for"):
            self.tracker.open_deck_for(project)

    def _after_work(self, project_id: str):
        """Something was done to the project: read it again, and redraw."""
        project = self._project(project_id)
        if project is not None:
            if project_id == self._details_for:
                self._selection_reader.cancel()
            self._selection_updates.add(project_id)
            self._states[project_id] = self._assess(project)
        self.refresh()

    def run_next_step(self, project_id: Optional[str] = None):
        """Do the project's next step (the primary button), as the tracker's
        Selected Project panel does."""
        project = self._project(project_id)
        if project is None:
            return
        state = self._assess(project)
        step = state.next_step if state else None
        if step is not None:
            self.tracker._run_workflow_step(project, step)
        self._after_work(project["id"])

    def tick_step(self, project_id: str, key: str, ticked: bool = True):
        project = self._project(project_id)
        if project is not None and self.tracker._set_step_ticked(key, ticked, project=project):
            self._after_work(project_id)

    def archive(self, project_id: Optional[str] = None):
        """Archive a project whose steps are all done; it leaves the board."""
        project = self._project(project_id)
        if project is None or not hasattr(self.tracker, "archive_project"):
            return
        if self.tracker.archive_project(project):
            if self.selected_id == project["id"]:
                self.selected_id = None
            try:
                self.tracker.refresh_project_list()
            except Exception:
                logger.exception("Overview: could not refresh the project list")
            self.refresh()
