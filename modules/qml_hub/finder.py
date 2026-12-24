"""Ctrl+K: one box to find and start anything (FindBox.qml).

start() lists what there is, search() picks from it. Every typed word has to fit: the start of a name comes before the start
of another word in it, that before letters inside, and those before what is said about it (its client, category, description).
Among equals comes first what you used or worked on last.
"""
import re
import unicodedata

from PySide6.QtCore import Property, QObject, Signal, Slot

import project_focus
from category_settings import has_settings
from pipeline_categories import category_color, category_display_name
from project_commands import PROJECT_ACTION_PREDICATES, action_fits
from rack_settings import join_native_path
from shared_creator_registry import get_subtype_display_name, get_subtypes_for_category
from shared_logging import get_logger
from ui_pipeline_categories import CREATIVE_CATEGORIES, PIPELINE_CATEGORIES, all_tool_refs, data_apps, resolve_tool_ref

from . import cards
from .runtime import RowsModel

logger = get_logger("pipeline")
MOST = 30                   # rows
PER_TOOL = 4                # projects with it, for a tool that works on one
LOOKS = 12                  # projects whose folder is read for that, per search

# Among equals, in this order.
USED, PAGE, HERE, TOOL, PROJECT, NEW, FOLDER, SETTINGS, COMMAND, ARCHIVED = range(10)

# The tabs of Settings and the sections of Business, with what they are about: that finds them too.
TABS = {"General": "updates always on bottom", "Paths": "folders active archive work base NAS bookkeeping",
        "Drives": "drive letters mapping network", "Software Defaults": "versions programs new projects",
        "Startup Apps": "autostart start with Windows monitors", "Workstation Apps": "programs install catalog",
        "Pipeline": "sidebar categories sections folder templates"}
SECTIONS = {"dashboard": ("Dashboard", "\U0001f4ca", "Invoices and money at a glance"), "compose": ("Compose", "\u2795", "Write a new invoice"),
            "outgoing": ("Outgoing", "\U0001f4e4", "Invoices you sent"),
            "incoming": ("Incoming", "\U0001f4e5", "Invoices and receipts you got: costs, expenses"),
            "orders": ("Orders", "\U0001f6d2", "Orders of the webshop"), "companies": ("Companies", "\U0001f3e2", "Your own companies"),
            "settings": ("Business settings", "\u2699", "Settings of the invoices, numbering, mail and webshop")}

LETTERS = str.maketrans({"đ": "d", "Đ": "D", "ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "ß": "ss", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE"})
BORDER = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|(?<=\d)(?=[^\W\d_])|(?<=[^\W\d_])(?=\d)")


def words(text):
    """"VitePress-Übung_3D" as ["vite", "press", "ubung", "3", "d"]."""
    text = unicodedata.normalize("NFKD", str(text or "").translate(LETTERS))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+", BORDER.sub(" ", text).casefold())


def starts(parts):
    """What can be typed for these words, from the start of any of them: "vitepress" and "press"."""
    return ["".join(parts[i:]) for i in range(len(parts))]


def joined(*parts):
    return " \u00b7 ".join(filter(None, parts))


class Entry:
    """Something to find. go() is Enter, other() Shift+Enter; `does` and `also` say what they do. panel: where the keys go on
    after Enter, "" for where they were. more: words that find it too (own: only with one of its name), text: what it is, for the
    line below the list."""

    def __init__(self, order, kind, name, go, *, about="", icon="", color="#8b949e", other=None, does="open it", also="",
                 more="", own=False, text="", recent=0.0, panel=""):
        self.order, self.name, self.go, self.other, self.own, self.recent, self.panel = order, name, go, other, own, recent, panel
        self.row = {"kind": kind, "name": name, "about": about, "icon": icon, "tint": color, "text": text, "heading": "",
                    "keys": joined(f"Enter: {does}", other and f"Shift+Enter: {also}")}
        self.words = words(name)
        self.names, self.more, self.text = starts(self.words), starts(words(more)), words(text)

    def fits(self, typed):
        """How well one typed word fits, the least the best. None when it doesn't."""
        if self.names and self.names[0].startswith(typed):
            return 0
        if any(n.startswith(typed) for n in self.names):
            return 1
        if len(typed) > 1 and any(typed in w for w in self.words):
            return 2
        if any(m.startswith(typed) for m in self.more):
            return 3
        return 5 if len(typed) > 2 and any(t.startswith(typed) for t in self.text) else None

    def score(self, typed):
        """The same for all of them together."""
        found = [self.fits(t) for t in typed]
        if None in found or self.own and min(found) > 2:
            return None
        return -1 if self.names and "".join(typed) == self.names[0] else sum(found)


class Finder(QObject):
    changed = Signal()

    def __init__(self, hub):
        super().__init__(hub)
        self._hub, self._all, self._project_tools, self._found = hub, [], [], []
        self._projects, self._used = {}, {}                     # {id: (project, its entry)}, {(tool, project id): when}
        self._holds, self._folders, self._looks = {}, {}, 0     # what _look() saw since the box opened
        self._model = RowsModel(("kind", "name", "about", "icon", "tint", "text", "keys", "heading"), self, id_key=None)

    # ----- the box

    @Slot()
    def start(self):
        """It opens: what there is now, and the last jobs first."""
        hub = self._hub
        self._holds, self._folders = {}, {}
        self._used = {(self._ref(u), u["pid"]): u["time"] for u in hub.recents.list()}
        self._projects = {p["id"]: (p, self._project(p)) for p in hub.tracker.db.data["projects"] if hub._project_category_key(p) in hub._keys}
        tools = [(tuple(ref), resolve_tool_ref(ref)[3]) for ref, _label in all_tool_refs() if ref[0] in hub._keys]
        self._project_tools = [(ref, script, Entry(TOOL, "Tool", script["name"], None, more=self._place(ref), text=script["description"]))
                               for ref, script in tools if script.get("context") == "project"]
        self._all = [entry for _project, entry in self._projects.values()]
        self._all += [self._tool(ref, script) for ref, script in tools if script.get("context") != "project"]
        for make in (self._pages, self._buttons, self._running, self._categories, self._settings, self._programs):
            self._all += make()
        self.search("")

    @Slot(str)
    def search(self, text):
        typed, self._looks = words(text), 0
        if typed:
            found = [(score, e) for e in self._all if (score := e.score(typed)) is not None] + self._with_projects(typed)
            found.sort(key=lambda f: (f[0], f[1].order, -f[1].recent, len(f[1].name), f[1].name.lower(), f[1].row["about"].lower()))
            self._found = [e for _score, e in found[:MOST]]
        else:
            self._found = [] if text.strip() else self._usual()
        self._model.set_rows([e.row for e in self._found])
        self.changed.emit()

    @Slot(int, bool, result=str)
    def run(self, row, other):
        """Enter on that row, or Shift+Enter (other). Returns Entry.panel."""
        if not 0 <= row < len(self._found):
            return ""
        entry = self._found[row]
        if other and entry.other:
            entry.other()
            return ""
        entry.go()
        return entry.panel

    rows = Property(QObject, lambda s: s._model, constant=True)
    headings = Property(int, lambda s: sum(bool(e.row["heading"]) for e in s._found), notify=changed)

    def _usual(self):
        """Nothing typed: the last jobs, then what the selected project offers."""
        out, there = [], set()
        for used in self._hub.recents.list()[:self._hub.recents.SHOWN]:
            ref, pid = self._ref(used), used["pid"]
            if ref[0] in self._hub._keys and (not pid or pid in self._projects):
                entry = self._tool(ref, resolve_tool_ref(ref)[3], pid, used["window"])
                entry.row.update(kind=used["when"], about=joined(used["about"], used["window"] and "its window"))
                there.add((ref[2], pid))
                out.append(entry)
        if out:
            out[0].row["heading"] = "LAST USED"
        project = self._details()
        if project:
            buttons = self._buttons()
            first = buttons[:1] if project["nextStep"] or project["ready"] else []
            tools = [self._tool(ref, script, project["pid"]) for action in project["actions"] for ref, script, _entry in self._project_tools
                     if ref[2] == action["key"] and (ref[2], project["pid"]) not in there]
            here = first + tools + [b for b in buttons if b.name == "Open folder"]
            for entry in here:
                entry.row.update(about="", kind=entry.row["kind"] if entry in tools else "")
            here[0].row["heading"] = joined("SELECTED PROJECT", project["name"])
            out += here
        return out or self._pages()

    # ----- tools

    @staticmethod
    def _ref(used):
        return used["category"], used["sub"] or None, used["key"]

    def _color(self, key):
        return category_color(PIPELINE_CATEGORIES[key]["category_key"])

    @staticmethod
    def _place(ref):
        """Where a tool is: "Business \u00b7 Channels"."""
        category = PIPELINE_CATEGORIES[ref[0]]
        sub = category["subcategories"][ref[1]]["name"] if ref[1] else ""
        return joined(category["name"], sub if sub != category["name"] else "")

    def _tool(self, ref, script, pid="", window=False):
        """One tool, with the project it works on if it needs one. window: open its window, though it can do without."""
        hub, direct = self._hub, bool(script.get("direct_run"))
        both = direct or script.get("job") == "window"
        about = (self._projects[pid][0].get("project_name") or "") if pid else self._place(ref)
        if script.get("mode_switch") and script.get("module"):          # as its switch in the sidebar says
            about = joined(about, {"export": "out", "import": "in"}.get(hub._get_traktor_mode(script["module"])))
        does = "open it in the browser" if "url" in script else "open its window" if both and window else "run it" if both or script.get("job") else "open it"
        recent = self._used.get((ref, pid), 0.0)
        return Entry(USED if recent else TOOL, "Tool", script["name"], lambda: hub.use(ref, pid, window), about=about, icon=script["icon"],
                     color=self._color(ref[0]), more=self._place(ref), text=script["description"], recent=recent, does=does,
                     other=(lambda: hub.use(ref, pid, True)) if both and not window else None, also="its window")

    def _with_projects(self, typed):
        """The tools that work on a project. "dev hobo": with the projects whose name has the rest. "dev" alone: with the
        selected one, the ones you used it for, and the ones you worked on last."""
        out, selected = [], self._details().get("pid")
        for ref, script, tool in self._project_tools:
            fits = {t: tool.fits(t) for t in typed}
            if all(f in (None, 3) for f in fits.values()):              # nothing of its own, at most its category
                continue
            rest, found = [t for t in typed if fits[t] is None], []
            for pid, (project, entry) in self._projects.items():
                if self._hub._project_category_key(project) == ref[0] and (project.get("status") != "archived" or pid == selected):
                    score = entry.score(rest) if rest else 0
                    if score is not None:
                        order = USED if (ref, pid) in self._used else HERE if pid == selected else TOOL
                        first = (pid != selected, order, -self._used.get((ref, pid), 0.0))
                        found.append((score, first, -entry.recent, pid, project, order))
            own = sum(f for f in fits.values() if f is not None) if rest else tool.score(typed)
            shown = 0
            for score, _first, recent, pid, project, order in sorted(found, key=lambda f: f[:4]):
                if shown < PER_TOOL and action_fits(project, script, lambda name, project=project: self._look(name, project)):
                    shown += 1
                    entry = self._tool(ref, script, pid)
                    entry.order, entry.recent = order, entry.recent or -recent
                    out.append((own + score, entry))
        return out

    def _look(self, name, project):
        """Does this applies_when predicate hold for the project? It may read its folder: only for a few per search."""
        pid = project["id"]
        if (name, pid) not in self._holds:
            if self._looks >= LOOKS:
                return False
            self._looks += 1
            if pid not in self._folders:
                self._folders[pid] = self._hub.tracker._resolve_project_folder(project)
            try:
                self._holds[name, pid] = bool(PROJECT_ACTION_PREDICATES[name](project, self._folders[pid]))
            except Exception as exc:
                logger.warning(f"applies_when {name!r} raised: {exc}")
                self._holds[name, pid] = False
        return self._holds[name, pid]

    def _programs(self):
        """The programs that the Data Manager starts."""
        if "DATA" not in self._hub._keys:
            return []
        return [Entry(TOOL, "Program", app["name"], lambda name=app["launch"]: self._hub._launch_data_app(name), about="Data Manager",
                      icon=app["icon"], color=self._color("DATA"), text=app["description"], does="start it") for app in data_apps() if app["launch"]]

    # ----- projects

    def _project(self, p):
        hub, look, archived = self._hub, cards.card(p), p.get("status") == "archived"
        meta, category = p.get("metadata") or {}, category_display_name(project_focus.category_of(p) or "")
        kind = look["about"] if look["about"] != category else ""
        return Entry(ARCHIVED if archived else PROJECT, "Project", p.get("project_name") or "-", lambda: hub.showProject(p["id"]),
                     about=joined(p.get("client_name"), category if category not in kind else "", kind, look["state"]), icon=look["icon"], color=look["color"], text=p.get("path") or "",
                     more=" ".join(str(x or "") for x in (p.get("client_name"), category, kind, look["state"], meta.get("location"), p.get("date_created"),
                                                          meta.get("woo_order_number"))),
                     other=lambda: hub.tracker.openFolderOf(p["id"]), does=f"show it in {category}", also="open its folder", panel="content",
                     recent=project_focus.last_activity(p, project_focus.activity_log().get(p["id"]))[0] or 0.0)

    def _details(self):
        """What the Selected Project panel shows, if there is one on this page."""
        return self._hub.tracker.details if self._hub.view in ("overview", "projects") else {}

    def _buttons(self):
        """The buttons of the Selected Project panel, the green one first."""
        d, tracker = self._details(), self._hub.tracker
        if not d:
            return []
        box, active = "\U0001f4e6", d["active"]
        buttons = [("nextStep", ("Confirm " if d["nextConfirm"] else "Next: ") + d["nextStep"], "\u25b6", "The next step (R)") if d["nextStep"] else
                   ("archive", "Archive\u2026", box, "Every step is done (R)") if d["ready"] else None,
                   ("open", "Open folder", "\U0001f4c2", "Its folder"),
                   ("record", "Full record", "\U0001f4cb", "Everything about it in one window (Ctrl+I)"),
                   ("deck", "Pop out", "\U0001f4cc", "Its tools in a small window that stays on top (Ctrl+D)"),
                   ("star", "Remove the star" if d["starred"] else "Star", "\u2b50", "Starred projects stay on the Overview (F)"),
                   ("document", "Details document" if d["hasDetails"] else "Create document", "\U0001f4c4", "Its own details document"),
                   ("print", "Print", "\U0001f5a8", "Its details as a receipt"),
                   d["order"] and ("order", "Order details", "\U0001f6d2", "The order it came from"),
                   d["canInvoice"] and ("invoice", "Invoice", "\U0001f9fe", "The invoice for it"),
                   d["website"] and ("website", "Open the website", "\U0001f310", d["website"]),
                   ("rename", "Rename\u2026", "\u270f", "Give it another name"),
                   ("log", "Add to notes\u2026", "\U0001f4dd", "A line about it in its category's notes"),
                   active and not d["ready"] and ("archive", "Archive\u2026", box, "Move it to the archive"),
                   d["archived"] and ("restore", "Restore\u2026", box, "Back from the archive"),
                   active and d["sandbox"] and ("promote", "Promote\u2026", box, "From the sandbox to the active projects")]
        color = self._projects[d["pid"]][1].row["tint"] if d["pid"] in self._projects else "#8b949e"
        return [Entry(HERE, "Selected project", name, lambda command=command: tracker.do(command), about=d["name"], icon=icon, color=color,
                      more=f"{d['name']} {d['client']}", own=True, text=text, does="do it") for command, name, icon, text in filter(None, buttons)]

    def _running(self):
        jobs = self._hub.jobs
        return [Entry(HERE, "Running", f"Stop {job.title}", lambda job=job: jobs.stop(job.id), about=job.about_, icon=job.icon_, color=job.color_,
                      more=job.about_, text=job.words, does="stop it", other=lambda job=job: jobs.show(job.id), also="show what it says")
                for job in jobs.running]

    # ----- pages, folders, notes and settings

    def _pages(self):
        hub, out = self._hub, []
        for key in hub._keys:
            category = PIPELINE_CATEGORIES[key]
            out.append(Entry(PAGE, "Page", category["name"], lambda key=key: hub.select(key, False), icon=category["icon"], color=self._color(key),
                             text=category["description"], does="go there", panel="content"))
        if "BUSINESS" in hub._keys:
            for key, (name, icon, text) in SECTIONS.items():
                order, kind = (SETTINGS, "Settings") if key == "settings" else (PAGE, "Page")
                out.append(Entry(order, kind, name, lambda key=key: hub.business.go(key), about="Business", icon=icon, color=self._color("BUSINESS"),
                                 more="Business", text=text, does="go there", panel="content"))
        return out

    def _categories(self):
        """Of every category its folders, notes and settings, and a new project in it."""
        hub, out = self._hub, []
        for key in hub._keys:
            category, color = PIPELINE_CATEGORIES[key], self._color(key)
            name, own, path = category["name"], category["category_key"], category.get("folder_path")
            folders = []
            if path:
                folders.append(("folder", "This quarter" if key == "BUSINESS" else path, lambda path=path: path))
            if path and key in hub.PERSONAL_FOLDERS:
                personal = join_native_path(path, "_Personal")
                folders.append(("personal folder", personal, lambda personal=personal: personal))
            if key in CREATIVE_CATEGORIES:
                folders.append(("archive folder", "", lambda own=own: hub.settings.get_archive_path(own)))
                kinds = list(get_subtypes_for_category(own))
                for kind in ["", *(kinds if len(kinds) > 1 else [])]:
                    out.append(Entry(NEW, "New project", f"New {get_subtype_display_name(kind) if kind else name} project",
                                     lambda key=key, kind=kind: hub.new_project(key, kind), about=name if kind else "choose the kind" if len(kinds) > 1 else "",
                                     icon="\u2795", color=color, more=f"{name} create add", does="fill in its form"))
            for what, about, where in folders:
                out.append(Entry(FOLDER, "Folder", f"{name} {what}", lambda where=where: hub.open_folder(where()), about=about, icon="\U0001f4c2", color=color))
            out.append(Entry(FOLDER, "Notes", f"{name} notes", lambda key=key: hub.open_note(key), icon="\U0001f4dd", color=color))
            if has_settings(key):
                out.append(Entry(SETTINGS, "Settings", f"{name} settings", lambda key=key: hub.openSettings(key), icon="\u2699", color=color))
        out.append(Entry(FOLDER, "Folder", "Logs folder", hub.openLogs, icon="\U0001f4c2", text="What FastRack and its tools wrote down (Ctrl+L)"))
        return out

    def _settings(self):
        hub = self._hub
        return [Entry(SETTINGS, "Settings", "Settings", lambda: hub.openSettings(""), icon="\u2699", more="options preferences", text="Ctrl+,"),
                *[Entry(SETTINGS, "Settings", tab, lambda tab=tab: hub.openSettings("", tab), about="Settings", icon="\u2699", more="settings", text=text)
                  for tab, text in TABS.items() if tab != "Startup Apps" or not hub.mac],
                Entry(COMMAND, "Command", "Refresh", hub.refresh, icon="\U0001f504", text="What's on screen, from the disk (F5)", does="do it"),
                Entry(COMMAND, "Command", "Dark mode" if hub.light else "Light mode", lambda: hub.setLight(not hub.light), icon="\U0001f313",
                      text="Dark or light colours", more="theme colours", does="switch"),
                Entry(COMMAND, "Command", "Help", hub.openHelp, icon="\u2753", text="Keyboard shortcuts (F1)", more="keys keyboard shortcuts")]
