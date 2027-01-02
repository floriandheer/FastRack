"""The hub window: sidebar, tools, status log, and which panel shows."""
import datetime
import os
import sys
import threading
import time

from PySide6.QtCore import Property, QCoreApplication, QObject, Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication

import pipeline_layout
import quick_projects
from category_settings import has_settings as has_category_settings
from hub_commands import HubCommands
from pipeline_categories import CATEGORIES, apply_label_overrides
from rack_settings import get_rack_settings, join_native_path
from shared_logging import get_logger
from shared_open_path import open_path
from shared_tool_command import tool_command
from ui_config_manager import ConfigManager
from workstation_apps import app_folders as workstation_app_folders, load_apps as load_workstation_apps
from ui_pipeline_categories import (APP_VERSION, CREATIVE_CATEGORIES, PIPELINE_CATEGORIES, all_tool_refs,
                                    refresh_category_labels, resolve_tool_ref)
from ui_script_runner import ScriptRunner, console_python
from ui_session_state import CHANGE_CATEGORIES, CHANGE_PROJECT, CHANGE_SCOPES, SessionState

from . import system, tkqt
from .behind import StayBehind
from .business import Business
from .creation import Creation
from .datamap import DataMap
from .datamap import HARDWARE, SOFTWARE
from .place_list import GLANCE, LISTED, PlaceList
from .finder import Finder
from .forms import Forms, choices
from .frames import Frames, has_frame
from .jobs import Jobs
from .overview import ALL, Overview
from .recents import Recents
from .runtime import Dialogs, LinesModel, Loop
from .sandbox import Sandbox
from .settings import Settings
from .tracker import Tracker

logger = get_logger("pipeline")
BOTH = {"personal", "client"}
HOME = "OVERVIEW"
ON_TOP = ("Overview", "Sandbox")        # first on the strip, because they are about every category


class Hub(HubCommands, QObject):
    selectionChanged = Signal()
    scopesChanged = Signal()
    toolsChanged = Signal()
    statusChanged = Signal()
    hintChanged = Signal()
    lightChanged = Signal()
    refreshAsked = Signal(str)          # F5 on a panel that is loaded by its own controller
    _line = Signal(str, str, str)

    LOG_LINES = 5000
    PERSONAL_FOLDERS = {"VISUAL", "REALTIME", "WEB", "PHOTO"}      # categories with a _Personal folder

    def __init__(self, live=True):
        """live=False (a throwaway copy): no folder sync, profile backup or reopen watch."""
        super().__init__()
        self.root, self.live = Loop(self), live
        self._closing = False
        self._dialogs = Dialogs(self)
        self._dialogs.install()
        self._dialogs.window = self._asking_window
        self._log = LinesModel(self.LOG_LINES, self)
        self._line.connect(self._append)
        self._hint = ""
        self.config_manager, self.settings = ConfigManager(), get_rack_settings()
        self._use_color_scheme()
        config = self.config_manager.config
        self.session = SessionState(config.get("last_selected_categories") or [],
                                    config.get("filter_scopes") or sorted(BOTH))
        self._tracker = Tracker(self.root, self.session, self.update_status, self.set_hint)
        self._tracker.dialogs = self._dialogs
        self._jobs = self._tracker.jobs = Jobs(self.update_status, self._open_for_job, self)
        self._frames = self._tracker.frames = Frames(self._jobs, self.update_status, self._tracker._resolve_project_folder,
                                                       self._open_for_job, self)
        self._frames.kept.connect(self.refreshTools)
        self._tracker.show_in_category = self.showProject
        self._jobs.ended.connect(self._job_ended)
        self._jobs.changed.connect(self._tracker.detailsChanged)        # its buttons say what is running
        self._recents = self._tracker.recents = Recents(
            self.config_manager, self._tracker.db.get_project_by_id,
            lambda t, window: self.use((t["category"], t["sub"] or None, t["key"]), t["pid"], window), self)
        self._creation = self._tracker.creation = Creation(self._tracker)
        self._creation.created.connect(self._project_created)
        self._overview = Overview(self._tracker, self._board_categories)
        self._tracker.on_star_changed = self._overview._draw
        self._tracker.pick_on_overview = self._overview.select
        self._recents.at_hand = lambda pid: pid in self._overview._site_ids()
        self._overview.boardChanged.connect(self._recents.refresh)
        self._tracker.open_invoice_manager = lambda: self._business.front() or self.select("BUSINESS", False)
        self._keys = []                     # before _load_sidebar()
        self._sandbox = Sandbox(self._sandboxes, self._sandbox_projects, self.update_status, self.root)
        self._sandbox.copy_text = self.copy
        self._sandbox.flush_notes = self._tracker.notes.flush.emit
        self._forms = Forms(self)
        self._sandbox.ask, self._sandbox.make_real = self._dialogs.ask, self._make_real
        self._sandbox.ask_where, self._sandbox.show_project = self._ask_sandbox, self._from_sandbox
        self._creation.broughtAlong.connect(self._sandbox.bring)
        self._sandbox.brought.connect(self._tracker.refresh_progress)
        self._data_map = DataMap(self.root, self._forms, self.update_status, self.run_script, self._launch_data_app,
                                 self._app_names, all_tool_refs, self.settings.get_mapped_software_path,
                                 workstation_app_folders, self.settings.get_mapped_hardware_path, scan=live)
        data = self._data_map
        data.settings, data.projects, data.show_project = self.settings, lambda: self._tracker.db.data["projects"], self.showProject
        data.ask, data.flush_notes = self._dialogs.ask, self._tracker.notes.flush.emit
        data.start_job = lambda ref, order: self._frames.join(self._frames.run(ref, None, order))
        self._jobs.ended.connect(data.job_ended)
        self._data_map.nas_address, self._data_map.nas_settings = self.settings.get_nas, lambda: self.openSettings("", "Paths")
        self._business = Business(self)
        self._place_list = PlaceList(self)
        self._finder = Finder(self)
        self._behind = StayBehind()
        self._last_sync, self._settings_window = 0.0, None
        self._back = None                   # where showProject came from: (category, the board's filter)
        # Your project comes along to the Sandbox and Business. The category it is about, and the place to go back to:
        self._home, self._origin = "", ""
        self._tracker.stopped_passing = self.land
        self._load_sidebar()
        self.session.add_listener(self._session_changed)

        saved = self.session.categories
        self.session._categories = [k for k in saved if k in self._keys and k != HOME] or [
            HOME if HOME in saved and HOME in self._keys else self._fallback()]
        self._apply()

    def start(self):
        """Background work that belongs to a running hub, not to a test."""
        self.update_status("FastRack ready")
        self.root.after(200, self._check_configured_paths)
        self.root.after(400, self._check_optional_dependencies)
        if self.live:
            from profile_backup import AutoBackup
            AutoBackup(self.root, self.update_status).start()
            self.root.after(1000, self.activated)
            self.root.after(4000, self._start_reopen_watch)

    # ----- status log and hint line

    def update_status(self, message, status_type="info"):
        """Safe from any thread."""
        self._line.emit(datetime.datetime.now().strftime("%H:%M:%S"), str(message), status_type)

    @Slot(str, str, str)
    def _append(self, stamp, text, kind):
        self._log.add([{"time": stamp, "line": text, "kind": kind}])
        self.statusChanged.emit()

    @Slot(str)
    def set_hint(self, text):
        self._hint = text
        self.hintChanged.emit()

    @Slot(bool)
    def setLogOpen(self, is_open):
        self.config_manager.config["status_log_expanded"] = is_open
        self.config_manager._save_config()
        self.statusChanged.emit()

    @Slot(result=bool)
    def f11Pressed(self):
        """False for an F11 no one pressed: the Startup Apps watcher posts one to a window titled FastRack, which would
        take away the title bar. It then leaves the window maximized on its monitor."""
        if sys.platform != "win32":
            return True
        import ctypes
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x7A) & 0x8001)      # down, or pressed since last asked

    @Slot(bool)
    def rememberFullscreen(self, on):
        was_behind = self._behind.on
        self._stay_behind(on)
        if was_behind and not on:
            tkqt.main_window().raise_()     # it may be under other windows, with its title bar
        if self.config_manager.config.get("qml_fullscreen", False) != on:
            self.config_manager.config["qml_fullscreen"] = on
            self.config_manager._save_config()

    def _stay_behind(self, fullscreen):
        self._behind.set(fullscreen and self.settings.get_always_on_bottom(), tkqt.main_window())

    @Slot(bool)
    def setLight(self, on):
        """Light or dark mode, also for the windows that are open."""
        if on != self.light:
            self.config_manager.config["qml_light"] = on
            self.config_manager._save_config()
            self._use_color_scheme()
            self.lightChanged.emit()

    def _use_color_scheme(self):
        """For what isn't drawn with Theme.qml: Windows' title bars, menus, scroll bars, the file dialogs."""
        QGuiApplication.styleHints().setColorScheme(Qt.ColorScheme.Light if self.light else Qt.ColorScheme.Dark)

    @Slot(result=bool)
    def mayClose(self):
        """Not without asking while a job runs that isn't done yet. A server just stops."""
        names = [job.called for job in self._jobs.unfinished]
        if not names or self._closing:
            return not self._closing
        self._closing = True            # the window can be closed again while this question is up
        verb = "is" if len(names) == 1 else "are"
        answer = self._dialogs.ask("message", "Close FastRack?", f"{' and '.join(names)} {verb} still running, and would stop.",
                                   buttons=("Stop and close", "Cancel"), level="question")
        self._closing = False
        return answer == 0

    @Slot()
    def closing(self):
        """The main window closes: close the others too, and quit."""
        self._stay_behind(False)
        self._tracker.notes.flush.emit()
        self._frames.leave()            # Settings keeps what was being filled in
        self._dialogs.cancel_all()
        self._tracker.save_now()
        tkqt.close_all()
        self.business.closed()
        self.root.after(0, QCoreApplication.quit)

    @Slot()
    def takeKeys(self):
        """A window drawn in QML closes while it has the keys: a Mac would give them to no window at all."""
        system.keys_to(tkqt.main_window())

    @Slot(result=bool)
    def toFront(self):
        """The hub's window. False when a window that wants an answer first is open."""
        if QGuiApplication.modalWindow() is not None:
            return False
        if not tkqt.main_window().isActive():
            tkqt.to_front(tkqt.main_window())
        return True

    def _asking_window(self):
        """The window a question belongs to: the one in use, None for the hub's own."""
        window = QGuiApplication.focusWindow() or tkqt.front()
        return None if window is tkqt.main_window() or not window.isVisible() else window

    @staticmethod
    def _app_names():
        try:
            return sorted(a.name for a in load_workstation_apps())
        except Exception:
            logger.exception("Could not read the workstation apps catalog")
            return []

    # ----- sidebar

    def _load_sidebar(self):
        layout = pipeline_layout.current_layout()
        names = {key: pipeline_layout.section_items(layout, key) for key in ("categories", "operations")}
        top = [n for n in ON_TOP if any(n in section for section in names.values())]       # not when removed in Settings

        def tile(n):
            return {"key": n.upper(), "name": PIPELINE_CATEGORIES[n.upper()]["name"],
                    "icon": PIPELINE_CATEGORIES[n.upper()]["icon"], "color": CATEGORIES[n]["color"],
                    "shortcut": self.CATEGORY_SHORTCUTS.get(n.upper(), "")}
        self._sidebar = [{"key": "top", "title": "", "items": [tile(n) for n in top]}]
        for key, section in names.items():
            self._sidebar.append({"key": key, "title": pipeline_layout.section_title(layout, key), "items": [
                tile(n) for n in section if n not in ON_TOP and n.upper() not in LISTED and n.upper() in PIPELINE_CATEGORIES]})
        self._sidebar.append({"key": "last", "title": "", "items": [tile(n) for section in names.values() for n in section if n.upper() in LISTED]})
        self._keys = [i["key"] for s in self._sidebar for i in s["items"]]

    def _fallback(self):
        return "VISUAL" if "VISUAL" in self._keys else self._keys[0]

    def _board_categories(self):
        return [CREATIVE_CATEGORIES[k]["category_key"] for k in self._keys if k in CREATIVE_CATEGORIES]

    @Slot(str, bool)
    def select(self, key, additive):
        self._pick(key, additive)
        if key == "BUSINESS":
            self._business.front()
        elif key == "DATA":
            self._place_list.turn_to(GLANCE)

    def _pick(self, key, additive, walking=False):
        self._frames.leave()
        if key in self._keys:
            creative = key in CREATIVE_CATEGORIES
            if self._tracker.passing:
                self._tracker.take_back((self.session.project or {}).get("id"), creative)
            self._tracker.passing = walking and creative and key != self._home
            if key == HOME and not walking:
                self._origin = HOME
        if key == HOME:
            self._overview.category = ALL       # home shows every project
        if key == "SANDBOX" and key in self._keys:      # that of the category you were in. A press on it again: the general one
            here = "" if self.view == "sandbox" else self._home
            self._sandbox.show_in(here, self.session.project if here else None)
        if key in self._keys:
            self.session.toggle_category(key, additive and HOME not in (key, self.primary))

    @Slot(int)
    def moveCategory(self, by):
        """Up and Down on the strip. A category you only pass doesn't change the current project (see land)."""
        target = self._keys.index(self.primary) + by if self.primary in self._keys else 0      # Settings took it off
        if 0 <= target < len(self._keys):
            self._pick(self._keys[target], False, walking=True)
            self._place_list.home()

    @Slot()
    def land(self):
        """You go into the category that shows, or do something there: its project is the current one from now on."""
        if self._tracker.passing:
            self._tracker.passing = False
            self._landed()
            self.selectionChanged.emit()

    def _landed(self):
        if self.view != "projects" or self._tracker.passing:
            return
        self._home = self._origin = self.primary
        if self._tracker.selected_project:
            self.session.set_project(self._tracker._session_project(self._tracker.selected_project))

    @Slot()
    def compose(self):
        """A new invoice, which starts with the current project."""
        self._place_list.go("compose")

    def _session_changed(self, change):
        if change == CHANGE_CATEGORIES:
            self._back = None
            self._apply()
            self._landed()
            config = self.config_manager.config
            config["last_selected_category"], config["last_selected_categories"] = self.primary, self.session.categories
            self.config_manager._save_config()
        elif change == CHANGE_SCOPES:
            self.config_manager.config["filter_scopes"] = sorted(self.session.scopes)
            self.config_manager._save_config()
            self.scopesChanged.emit()
        elif change == CHANGE_PROJECT:
            if self.view == "overview" and self.session.project:        # picked there
                self._home, self._origin = self._project_category_key(self.session.project) or self._home, HOME
            self.selectionChanged.emit()

    def _apply(self, leave=True):
        if leave:
            self._frames.leave()
        self._creation.cancel()
        self._tools = self._build_tools()
        self.toolsChanged.emit()
        self._tracker.listing, self._overview.shown = self.view == "projects", self.view == "overview"
        creative = [CREATIVE_CATEGORIES[k]["category_key"] for k in self.session.categories if k in CREATIVE_CATEGORIES]
        if creative:
            self._tracker.set_categories(creative)
        elif self.view == "overview":
            self._overview.open()
        elif self.view == "sandbox":
            self._sandbox.refresh()
        elif self.view == "data":
            self._data_map.shown()
        self.selectionChanged.emit()
        self.scopesChanged.emit()       # the folder button's text

    @Slot("QVariantList")
    def setScopes(self, names):
        self.session.set_scopes(names)

    @Slot()
    def cycleScope(self):
        scopes = self.session.scopes
        self.session.set_scopes({"client"} if scopes == {"personal"} else BOTH if scopes == {"client"} else {"personal"})

    # ----- tools

    def use(self, ref, pid="", window=False):
        """A tool, by its [CATEGORY, SUBTYPE or None, key], with the project it works on if it needs one: as a click on its name
        does. window: its window, for one that can do without."""
        category, key, sub, script = resolve_tool_ref(ref)
        if not pid:
            self.run_script(category, key, sub, direct_run=bool(script["direct_run"]) and not window)
        elif window and script.get("job") == "window":
            self._tracker.openAction(pid, key)
        else:
            self._tracker.runAction(pid, key)

    def run_script(self, category_key, script_key, subcat_key=None, direct_run=False):
        self._recents.note((category_key, subcat_key, script_key), window=not direct_run)
        super().run_script(category_key, script_key, subcat_key, direct_run)

    @staticmethod
    def _saved_ref(ref):
        """run_script() has the tool before its subcategory; a saved reference to a tool, and its page, have it last."""
        category, key, sub = ref
        return category, sub, key

    def _start_tool(self, ref, script, args, config, direct_run):
        """One click on its name runs it with the last choices, or it has nothing to choose: a job in the bar at the bottom.
        Everything else has a page or a window."""
        if not direct_run and has_frame(script):
            self._frames.open(self._saved_ref(ref))
            return
        if not direct_run and not script.get("job"):
            super()._start_tool(ref, script, args, config, direct_run)
            return
        job = self._jobs.start("/".join(filter(None, self._saved_ref(ref))), script["name"], tool_command(script["path"], *args, python=console_python()),
                               icon=script["icon"], color=CATEGORIES[PIPELINE_CATEGORIES[ref[0]]["category_key"]]["color"],
                               env=config.get("env_vars"), again=lambda: self.run_script(*ref, direct_run=True),
                               window=None if script.get("job") else lambda _args: self.run_script(*ref))
        self._frames.join(job)

    def _open_for_job(self, path, args):
        """A job goes on in the window of another tool, or a page opens the window its tool has by itself."""
        threading.Thread(target=ScriptRunner.run_script, args=(path, args), kwargs={"callback": self.update_status}, daemon=True).start()

    def _job_ended(self, job):
        window = tkqt.main_window()
        if window is not None and not window.isActive() and (job.state_ == "failed" or job.took_ > 10):
            window.alert(0)             # its button on the taskbar flashes until you look
        if job.project:
            self._tracker.worked.emit(job.project)      # a step of the project may be done now
            self._tracker.sites.refresh()               # or a website published
        self._tracker.refresh_progress()

    def _build_tools(self):
        """The rows of the Tools list: by category, headed groups last, then priority.

        Not the tools that work on one project: those need its folder, and are in the Selected Project panel. Nor those of
        Business and the Data Manager: they are in the list with their pages (place_list.py)."""
        return self.tool_rows(*[c for c in self.session.categories if c not in LISTED])

    def tool_rows(self, *categories):
        out = []
        for category in categories:
            data, plain, headed = PIPELINE_CATEGORIES[category], [], {}
            for key, script in data["scripts"].items():
                plain.append((key, "", script))
            for sub_key, sub in data["subcategories"].items():
                target = headed.setdefault(sub["name"], []) if sub.get("tools_header") else plain
                target += [(key, sub_key, script) for key, script in sub["scripts"].items()]
            for title, entries in [("", plain), *headed.items()]:
                entries = [e for e in entries if e[2].get("show_in_tools") is not False and e[2].get("context") != "project"]
                entries.sort(key=lambda e: self._get_script_priority(e[0], e[2]["name"]))
                for i, (key, sub_key, script) in enumerate(entries):
                    module = script.get("module", "") if script.get("mode_switch") else ""
                    out.append({"category": category, "key": key, "sub": sub_key, "name": script["name"],
                                "icon": script["icon"], "hint": script["description"], "header": title if i == 0 else "",
                                "gear": script["direct_run"], "direct": script["direct_run"], "module": module,
                                "mode": self._get_traktor_mode(module) if module else "",
                                "locked": self._is_mode_locked(module) if module else False,
                                "color": CATEGORIES[data["category_key"]]["color"]})
        return out

    @Slot(int, bool)
    def runTool(self, index, window):
        """Run a tool as its name (window=False) or its gear (True) does."""
        if 0 <= index < len(self._tools):
            t = self._tools[index]
            self.run_script(t["category"], t["key"], t["sub"] or None, direct_run=t["direct"] and not window)

    @Slot(int, result="QVariantMap")
    def look(self, index):
        """The keyboard is at this row of the list beside the strip: what it is shows at once. Nothing runs and no window opens.
        What has no page in the hub gives its name and what Enter does, for GlancePage.qml; the rest gives {}."""
        if self._creation.active:
            return {}
        if self._place_list.place:
            return self._place_list.look_at(index)
        return self.look_at(self._tools[index]) if 0 <= index < len(self._tools) else {}

    def look_at(self, tool):
        ref = (tool["category"], tool["sub"] or None, tool["key"])
        paged = has_frame(resolve_tool_ref(ref)[3])
        if paged and self._frames.glance(ref):
            return {}
        self._frames.leave()
        return {"name": tool["name"], "icon": tool["icon"], "color": tool["color"], "button": "Show it" if paged else "Open",
                "says": "It is open in its own window." if paged else tool["hint"]}

    @Slot(result=int)
    def shownRow(self):
        """The row of the list that shows now, -1 when that isn't one of them."""
        if self._place_list.place:
            return self._place_list.shown_row()
        ref = getattr(self._frames.current, "ref", None)
        return next((i for i, t in enumerate(self._tools) if ref == (t["category"], t["sub"] or None, t["key"])), -1)

    @Slot(int, str, result=bool)
    def setMode(self, index, mode):
        tool = self._tools[index]
        saved = self._set_traktor_mode(tool["module"], mode)
        if saved:
            self._frames.turn((tool["category"], tool["sub"] or None, tool["key"]), mode)
        self.refreshTools()
        return saved

    def refreshTools(self):
        self._tools = self._build_tools()
        self.toolsChanged.emit()

    @Slot()
    def openCategoryFolder(self):
        if self.view == "sandbox":
            self.open_folder(self._sandbox.root_path)
            return
        if self._place_list.dataPage in (HARDWARE, SOFTWARE) and self.view == "data":
            self.open_folder(self.settings.get_mapped_hardware_path() if self._place_list.dataPage == HARDWARE else self.settings.get_mapped_software_path())
            return
        statuses = self._tracker._get_active_statuses()
        path = PIPELINE_CATEGORIES[self.primary].get("folder_path")
        if not path:
            return
        if statuses == {"archived"} and self.primary in CREATIVE_CATEGORIES:
            path = self.settings.get_archive_path(PIPELINE_CATEGORIES[self.primary]["category_key"])
        elif self.session.scopes == {"personal"} and self.primary in self.PERSONAL_FOLDERS:
            path = os.path.join(path, "_Personal")
        self.open_folder(path)

    def show_device(self, key=""):
        """The Hardware page, at that device."""
        if key:
            self._data_map.select(key)
        self._place_list.show_data(HARDWARE)

    @Slot()
    def openNotes(self):
        self.open_note(self.primary)

    @Slot()
    def openLogs(self):
        self.open_logs_folder()

    @Slot(str)
    def copy(self, text):
        self.root.clipboard_append(text)
        self.update_status(f"Copied: {text}")

    @Slot(str)
    def openPath(self, path):
        if not open_path(path):
            self.update_status(f"Failed to open {path}", "error")

    @Slot()
    def openHelp(self):
        self.open_help()

    # ----- settings

    @Slot(str)
    def openSettings(self, category, tab=""):
        """The page, at what a category has for itself, or at this section."""
        if self._creation.active:
            self.update_status("Create the new project first, or go back: then Settings opens", "warning")
            return
        page = self._frames.settings
        if page is None:
            page = Settings(self)
            self._frames.cover(page)
        if category or tab:
            page.go_to(tab or category.lower())

    def openSettingsWindow(self, category):
        """The window it was before, which nothing opens any more: phase 5 (docs/UI.md) takes it away. Of a category, or FastRack's own ("")."""
        if self._settings_window is not None and self._settings_window.winfo_exists():
            self._settings_window.lift()
            return
        if category:
            dialog = tkqt.load("ui_category_settings").CategorySettingsDialog(
                tkqt.desk(), self.settings, category, title=category.title(),
                icon=PIPELINE_CATEGORIES.get(category, {}).get("icon", ""))
        else:
            with tkqt.standing_in():
                dialog = tkqt.load("ui_settings_dialog").SettingsDialog(tkqt.desk(), self.settings)
        self._settings_window = dialog.dialog
        dialog.dialog.bind("<Destroy>", lambda _e: self.root.after(0, self._settings_closed, dialog, category))

    def _settings_closed(self, dialog=None, category=""):
        """Something may have been saved: read the files again, in place (others hold the same object)."""
        if dialog is not None and dialog.result:
            self.update_status(f"{PIPELINE_CATEGORIES[category]['name']} settings saved" if category else "Settings saved", "success")
        self.settings.config = self.settings._load_or_create()
        pipeline_layout.reload_current()
        self.settingsChanged()

    def settingsChanged(self):
        """What the page or the window saved, everywhere it shows."""
        self.stayBehind()
        self.sidebarChanged()
        if self.primary not in self._keys:          # it was taken off the sidebar
            self.session.set_categories([self._fallback()])
        self._tracker.reload()
        self._apply(leave=False)        # a tool that Settings was over stays
        self._business.settings_changed()

    def stayBehind(self):
        self._stay_behind(self.config_manager.config.get("qml_fullscreen", False))

    def sidebarChanged(self):
        """Names, icons and order, also while the Settings page is open."""
        apply_label_overrides(pipeline_layout.label_overrides(pipeline_layout.current_layout()))
        refresh_category_labels()
        self._load_sidebar()
        self.selectionChanged.emit()

    # ----- refresh and sync

    @Slot()
    def refresh(self):
        """F5: what is on screen, from disk."""
        view = self.view
        if self._frames.current is not None:
            self._frames.refresh()
        elif view == "overview":
            self._last_sync = time.monotonic()
            if self.live:
                self._tracker.sync_projects(on_done=lambda _stats: self._overview.refresh(rescan=True))
            else:
                self._overview.refresh(rescan=True)
            self.update_status("Overview: reading the project folders again")
        elif view == "projects":
            self._last_sync = time.monotonic()
            if self.live:
                self._tracker.refresh_and_import(silent=True)
            else:
                self._tracker.reload()
        else:
            self.refreshAsked.emit(view)
            done = {"sandbox": "Sandbox refreshed", "business": "Business refreshed", "data": "Data Manager refreshed"}
            if view in done:
                self.update_status(done[view], "success")

    @Slot()
    def activated(self):
        """The window came to the front: projects may have changed on disk or a step may be done."""
        self.refreshTools()
        self._frames.look_again()
        if self.live and time.monotonic() - self._last_sync > 5 and not self._creation.active:
            self._last_sync = time.monotonic()
            self._tracker.sync_projects(on_done=lambda s: self._overview.refresh() if s and any(s.values())
                                        and self.view == "overview" else None)
        self._tracker.refresh_progress()
        if self.view == "overview":
            self._overview.refresh()
        else:
            self._tracker.sites.refresh()
        if self.view == "data":
            self._data_map.shown()
        if self.view == "sandbox":
            self._sandbox.refresh()         # a file was saved in another program

    # ----- projects

    @Slot()
    def newProject(self):
        if self.view == "sandbox":
            self.new_quick()
            return
        self.land()
        creative = [k for k in self.session.categories if k in CREATIVE_CATEGORIES]
        if len(creative) == 1:
            self._frames.leave()
            self._creation.start(CREATIVE_CATEGORIES[creative[0]]["category_key"])
            self.selectionChanged.emit()

    def new_project(self, category, subtype=""):
        """The form, in that category."""
        self.select(category, False)
        self.newProject()
        if subtype:
            self._creation.choose(subtype)

    def new_quick(self):
        """The Sandbox, with the keys in the field for the name of a quick project."""
        self._frames.leave()
        if self.view != "sandbox":
            self.select("SANDBOX", False)
        self._sandbox.new_quick()

    def _sandboxes(self):
        """The general sandbox and that of every category on the sidebar: (key, name, folder)."""
        return [("", "General", join_native_path(self.settings.get_work_drive(), "_Sandbox"))] + [
            (k, PIPELINE_CATEGORIES[k]["name"], join_native_path(self.settings.get_work_path(CREATIVE_CATEGORIES[k]["category_key"]), "_Sandbox"))
            for k in self._keys if k in CREATIVE_CATEGORIES]

    def _sandbox_projects(self):
        return {Sandbox.path_of(path): p for p in self._tracker.db.data["projects"]
                if p.get("status") == "active" and (p.get("metadata") or {}).get("is_sandbox")
                for path in map(str, self._tracker._folder_candidates(p)) if path}

    def _likely(self, info, keys):
        own = quick_projects.category_of(info)
        return next((k for k in keys if CREATIVE_CATEGORIES[k]["category_key"] == own), keys[0])

    def _ask_sandbox(self, path, now, info):
        """Which sandbox a quick project goes to, or None."""
        places = [(key, name) for key, name, _folder in self._sandboxes() if key != now]
        keys = [key for key, _name in places if key]
        if not places:
            return None
        action, values = self._forms.ask({
            "title": f"Move {quick_projects.title(path)}", "sub": "It stays a quick project, without client or steps.", "save": "Move",
            "fields": [{"name": "place", "label": "To the sandbox of", "kind": "pick", "choices": choices((k or "GENERAL", n) for k, n in places)}],
            "values": {"place": (self._likely(info, keys) if keys and not now else "GENERAL")}})
        key = values.get("place") if action == "save" else None
        return "" if key == "GENERAL" else key

    def _from_sandbox(self, pid, command):
        """A real project that is in a sandbox: shown in its category, where the command is done."""
        self.showProject(pid)
        if command:
            self._tracker.do(command)

    def _make_real(self, path, place, info):
        """A quick project becomes a real one: which category, if its sandbox doesn't say so, and then its form."""
        keys = [k for k in self._keys if k in CREATIVE_CATEGORIES]
        if not keys:
            return
        name = quick_projects.title(path)
        action, values = ("save", {"category": place}) if place in keys else self._forms.ask({
            "title": f"Make {name} a project", "sub": "Next comes the form of a new project. Its files go along when that is made.", "save": "Next",
            "fields": [{"name": "category", "label": "Category", "kind": "pick", "choices": choices((k, PIPELINE_CATEGORIES[k]["name"]) for k in keys)}],
            "values": {"category": self._likely(info, keys)}})
        if action == "save" and values.get("category") in keys:
            self.new_project(values["category"])
            if self._creation.ready:
                self._creation.bring(path, name)

    def _project_created(self, _data):
        self.selectionChanged.emit()

    @Slot(str)
    def showProject(self, pid):
        """From the Overview (or Business, or the Sandbox) to the project in its category, selected. goBack() returns."""
        project = self._tracker.db.get_project_by_id(pid)
        if project is None:
            return
        origin = (self.primary, self._overview.category) if self.view not in ("projects", "blank") else None
        self._frames.leave()
        self._tracker.passing = False
        self._tracker.focus_project(pid)
        category = self._project_category_key(project)
        if category:
            self.session.set_categories([category])
            self._tracker.select_project_by_id(pid)
            self._landed()
            self._back = origin
            self.selectionChanged.emit()

    @Slot()
    def goBack(self):
        """To where showProject came from, as it was; forgotten once you go somewhere else yourself. From the Sandbox, Business
        and the Data Manager: to the project you brought, where you had selected it."""
        if self._back is not None and self._back[0] in self._keys:
            category, self._overview.category = self._back
            self.session.set_categories([category])
        elif self._comes_from():
            project, back = self.session.project, self._origin
            self._frames.leave()
            if back != HOME and project and self._project_category_key(project) == back:
                self.showProject(project["id"])
                self._back = None
                self.selectionChanged.emit()
            else:
                self.session.set_categories([back])

    def _comes_from(self):
        """The place to go back to from a page that isn't about projects."""
        return self._origin if self.view in ("sandbox", "business", "data") and self._origin in self._keys else ""

    def _back_label(self):
        if self._back:
            return PIPELINE_CATEGORIES[self._back[0]]["name"]
        place, brought = self._comes_from(), self._brought()
        return "" if not place else brought or PIPELINE_CATEGORIES[place]["name"]

    def _brought(self):
        """The name of the project that came along, unless you were last in a category without one."""
        project = self.session.project
        if not project or self._project_category_key(project) != self._home:
            return ""
        name = project.get("name") or ""
        return name if len(name) <= 32 else name[:31].rstrip() + "\u2026"

    # ----- properties

    @property
    def primary(self):
        return self.session.primary_category or self._fallback()

    @Property(str, notify=selectionChanged)
    def view(self):
        keys = self.session.categories
        if any(k in CREATIVE_CATEGORIES for k in keys):
            return "projects"
        for key in ("BUSINESS", "SANDBOX", "DATA", "OVERVIEW"):
            if key in keys:
                return key.lower()
        return "blank"

    @Property(str, notify=scopesChanged)
    def folderLabel(self):
        if self.view == "data" and self._place_list.dataPage in (HARDWARE, SOFTWARE):
            return self._place("folder")
        if not PIPELINE_CATEGORIES[self.primary].get("folder_path"):
            return ""
        personal = self.session.scopes == {"personal"} and self.primary in self.PERSONAL_FOLDERS
        return self._place("personal folder" if personal else "folder")

    def _place(self, what):
        """"Folder" beside the page's title; "Web folder" when several categories are selected."""
        return f"{PIPELINE_CATEGORIES[self.primary]['name']} {what}" if len(self.session.categories) > 1 else what.capitalize()

    notesLabel = Property(str, lambda s: s._place("notes"), notify=selectionChanged)
    settingsLabel = Property(str, lambda s: s._place("settings"), notify=selectionChanged)
    backLabel = Property(str, _back_label, notify=selectionChanged)
    passingWith = Property(str, lambda s: s._brought() if s._tracker.passing else "", notify=selectionChanged)
    selected = Property("QVariantList", lambda s: s.session.categories, notify=selectionChanged)
    primaryKey = Property(str, lambda s: s.primary, notify=selectionChanged)
    title = Property(str, lambda s: ", ".join(PIPELINE_CATEGORIES[k]["name"] for k in s.session.categories),
                     notify=selectionChanged)
    currentProject = Property("QVariantMap", lambda s: s.session.project or {}, notify=selectionChanged)
    scopes = Property("QVariantList", lambda s: sorted(s.session.scopes), notify=scopesChanged)
    sidebar = Property("QVariantList", lambda s: s._sidebar, notify=selectionChanged)
    tools = Property("QVariantList", lambda s: s._tools, notify=toolsChanged)
    listTitle = Property(str, lambda s: "Pages" if s.view in ("business", "data") else "Tools",
                          notify=selectionChanged)
    hasSettings = Property(bool, lambda s: has_category_settings(s.primary), notify=selectionChanged)
    hint = Property(str, lambda s: s._hint, notify=hintChanged)
    log = Property(QObject, lambda s: s._log, constant=True)
    lastLine = Property(str, lambda s: s._log.rows[-1]["line"] if s._log.rows else "", notify=statusChanged)
    lastKind = Property(str, lambda s: s._log.rows[-1]["kind"] if s._log.rows else "", notify=statusChanged)
    logOpen = Property(bool, lambda s: bool(s.config_manager.config.get("status_log_expanded", True)),
                       notify=statusChanged)
    version = Property(str, lambda s: APP_VERSION, constant=True)
    light = Property(bool, lambda s: bool(s.config_manager.config.get("qml_light", False)), notify=lightChanged)
    mac = Property(bool, lambda s: system.MAC, constant=True)
    dialogs = Property(QObject, lambda s: s._dialogs, constant=True)
    tracker = Property(QObject, lambda s: s._tracker, constant=True)
    notes = Property(QObject, lambda s: s._tracker.notes, constant=True)
    creation = Property(QObject, lambda s: s._creation, constant=True)
    jobs = Property(QObject, lambda s: s._jobs, constant=True)
    frames = Property(QObject, lambda s: s._frames, constant=True)
    recents = Property(QObject, lambda s: s._recents, constant=True)
    finder = Property(QObject, lambda s: s._finder, constant=True)
    forms = Property(QObject, lambda s: s._forms, constant=True)
    dataMap = Property(QObject, lambda s: s._data_map, constant=True)
    sandbox = Property(QObject, lambda s: s._sandbox, constant=True)
    overview = Property(QObject, lambda s: s._overview, constant=True)
    placeList = Property(QObject, lambda s: s._place_list, constant=True)
    business = Property(QObject, lambda s: s._business, constant=True)
