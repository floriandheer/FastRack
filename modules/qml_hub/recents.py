"""The tools used last, for "Run again" on the Overview and the first rows of Ctrl+K."""
import time

from PySide6.QtCore import Property, QObject, Signal, Slot

from pipeline_categories import CATEGORIES, current_tool_ref
from project_focus import describe_when
from ui_pipeline_categories import PIPELINE_CATEGORIES, resolve_tool_ref

SAVED_AS = "recent_tools"


class Recents(QObject):
    changed = Signal()
    KEEP, SHOWN = 20, 6

    def __init__(self, config_manager, project, run, parent=None):
        """project(id): that project, or None when it's gone. run(tool, window): starts one of list()."""
        super().__init__(parent)
        self._config, self._project, self._run, self._rows = config_manager, project, run, None
        self.at_hand = lambda _pid: False       # set by the hub: this project has its own place on the Overview, with its tools

    @property
    def _saved(self):
        saved = self._config.config.get(SAVED_AS)
        return [{**r, "tool": current_tool_ref(r.get("tool"))} for r in saved if isinstance(r, dict)] if isinstance(saved, list) else []

    def note(self, ref, project_id="", window=False):
        """This tool was used, for this project. ref: [CATEGORY, SUBTYPE or None, key], as all_tool_refs() has them."""
        ref = list(ref)
        rest = [r for r in self._saved if (r.get("tool"), r.get("project", "")) != (ref, project_id)]
        self._config.config[SAVED_AS] = [{"tool": ref, "project": project_id, "window": window, "when": time.time()}, *rest][:self.KEEP]
        self._config._save_config()
        self.refresh()

    def list(self):
        """The newest first, without tools and projects that are gone."""
        out = []
        for saved in self._saved:
            found, pid = resolve_tool_ref(saved.get("tool")), saved.get("project") or ""
            project = self._project(pid) if pid else None
            if found is None or pid and project is None:
                continue
            category, key, sub, script = found
            both = bool(script.get("direct_run")) or script.get("job") == "window"      # it also runs without its window
            window = both and bool(saved.get("window"))
            when = saved.get("when") if isinstance(saved.get("when"), (int, float)) else None
            out.append({"category": category, "key": key, "sub": sub or "", "pid": pid, "window": window, "both": both,
                        "name": script["name"], "about": (project or {}).get("project_name") or "", "icon": script["icon"],
                        "color": CATEGORIES[PIPELINE_CATEGORIES[category]["category_key"]]["color"],
                        "text": script["description"], "time": when or 0.0, "when": describe_when(when)})
        return out

    def refresh(self):
        """A project can be renamed or gone, and "just now" gets old."""
        rows = [r for r in self.list() if not self.at_hand(r["pid"])][:self.SHOWN]
        if rows != self._rows:
            self._rows = rows
            self.changed.emit()

    @Slot(int, bool)
    def again(self, row, window):
        """The way it was used: without its window, unless you had that open. window: that, whatever it was."""
        if 0 <= row < len(self._rows or ()):
            self._run(self._rows[row], window or self._rows[row]["window"])

    rows = Property("QVariantList", lambda s: s._rows or [], notify=changed)
