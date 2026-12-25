"""Your ongoing websites (website_family.py), for their place on the Overview and for the panel: a worker reads what is online."""
import copy
import threading

from PySide6.QtCore import QObject, Signal, Slot

import project_focus
import website_family
from invoice_manager.order_project_linker import get_website_url
from project_paths import existing_folder
from shared_appdata import get_appdata_path
from shared_json_store import read_json
from shared_logging import get_logger
from shared_wordpress import is_wordpress_project

from .panel import button

logger = get_logger("pipeline")


def status(online):
    """(what a site's tile says, does it need attention)."""
    if online is None:
        return "", False
    if online.cut_off:
        return "Upload not finished", True
    if online.published is None:
        return "Not published from here yet", False
    if online.changed:
        return "Changes not online yet", True
    return f"Published {project_focus.describe_when(online.published)}", False


class Sites(QObject):
    changed = Signal()
    _read = Signal(object)

    def __init__(self, tracker):
        super().__init__()
        self.tracker = tracker
        self._online, self._addresses = {}, {}      # by project id, as last read
        self._running = self._again = False
        self._read.connect(self._accept)

    def _projects(self):
        return [p for p in self.tracker.db.data["projects"] if website_family.is_website(p)]

    def refresh(self):
        """Read the folders again; changed says when that is done."""
        if self._running:
            self._again = True
            return
        projects = copy.deepcopy(self._projects())
        if not projects:
            return
        paths = {p["id"]: self.tracker._folder_candidates(p) for p in projects}
        self._running = True

        def work():
            online, addresses = {}, {}
            try:
                config = read_json(get_appdata_path() / "web_publish_config.json", default=dict, valid=lambda d: isinstance(d, dict))
            except Exception as exc:
                logger.warning(f"Could not read when the websites were published: {exc}")
                config = {}
            for project in projects:
                pid = project["id"]
                try:
                    addresses[pid] = get_website_url(project)
                    if website_family.on_the_board(project):
                        folder = existing_folder(paths[pid])
                        name = folder.replace("\\", "/").rstrip("/").rpartition("/")[2]
                        online[pid] = website_family.online(folder, (config.get("sites") or {}).get(name) or {}, is_wordpress_project(folder))
                except Exception as exc:
                    logger.warning(f"Could not read the website {project.get('path')}: {exc}")
            self._read.emit((online, addresses))

        threading.Thread(target=work, name="websites", daemon=True).start()

    @Slot(object)
    def _accept(self, found):
        self._running = False
        self._online, self._addresses = found
        self.changed.emit()
        if self._again:
            self._again = False
            self.refresh()

    def _under(self):
        return website_family.parents(self._projects(), self._addresses)

    def rows(self):
        """The families for the Overview, each a list of tiles with the parent first. Always in the same order."""
        shown = [p for p in self._projects() if website_family.on_the_board(p)]
        out = []
        for family in website_family.families(shown, self._under()):
            out.append([self._tile(p) for p in family])
        return out

    def _tile(self, project):
        words, waiting = status(self._online.get(project["id"]))
        return {"pid": project["id"], "name": project.get("project_name") or "-", "status": words, "waiting": waiting}

    def about(self, project):
        """What the panel shows of an ongoing site in place of the steps; {} for any other project."""
        if not website_family.is_ongoing(project):
            return {}
        pid, online = project["id"], self._online.get(project["id"])
        by_id, under = {p["id"]: p for p in self._projects()}, self._under()
        words, waiting = status(online)
        note = ""
        if online is not None:
            if online.cut_off:
                note = "Publish again to finish it"
            elif online.changed:
                note = f"Published {project_focus.describe_when(online.published)}. Since then: {online.changed}"
            elif online.wordpress:
                note = "FastRack can't see changes inside WordPress until you export them"
            elif online.published:
                note = "Nothing has changed since"
        family = [] if pid not in under else [by_id[under[pid]]]
        family += [p for p in website_family.families(list(by_id.values()), {k: v for k, v in under.items() if v == pid}) for p in p[1:]]
        return {"status": words or "Reading the folder\u2026", "waiting": waiting, "note": note,
                "familyName": "PART OF" if pid in under else "SITES UNDER IT", "family": [self._tile(p) for p in family]}

    def commands(self, project):
        """For the More menu of a website."""
        ongoing = website_family.is_ongoing(project)
        rows = [button("ongoing", "Show progress steps" if ongoing else "Mark as ongoing", "\U0001f501",
                       "For a site that gets finished and delivered" if ongoing else "For a site that is never finished: no steps, "
                       "and a fixed place on the Overview", apart=True)]
        if not ongoing:
            return rows
        under, projects = self._under(), self._projects()
        by_id = {p["id"]: p for p in projects}
        if project["id"] in under:
            return rows + [button("under:", f"Take out from under {by_id[under[project['id']]].get('project_name')}", "\U0001f517",
                                  "It gets its own place on the Overview")]
        if project["id"] not in under.values():
            tops = [f[0] for f in website_family.families([p for p in projects if website_family.on_the_board(p)], under)]
            rows += [button(f"under:{p['id']}", f"Put under {p.get('project_name')}", "\U0001f517",
                            "Next to it on the Overview. Publishing the site above it leaves this one alone")
                     for p in tops if p["id"] != project["id"]]
        return rows

    def do(self, project, command):
        """The commands above. Saves in the project's metadata."""
        if command == "ongoing":
            change = {website_family.ONGOING_KEY: not website_family.is_ongoing(project)}
        else:
            change = {website_family.PARENT_KEY: command.partition(":")[2]}
        self.tracker.db.update_project_metadata(project["id"], change)
        self.changed.emit()
        self.refresh()
