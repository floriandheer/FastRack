"""When the data of the Data Manager was last copied: what its rows say, and which of them are late.

A copying tool writes the moment down itself when it went well (note()), so it counts from its own window too. Resolume Sync keeps its
own date. The rest is read where it is: the newest backup of FastRack and of each website, the settings of programs beside their copy
on the NAS, and what Syncthing says. gather() reads all of that and takes time (the NAS can be asleep): call it on a thread. state() only
compares. What was copied outside FastRack is not known, and says so.
"""
import json
import ssl
import sqlite3
import time
import urllib.request
import xml.etree.ElementTree as ET
from contextlib import closing
from datetime import datetime
from pathlib import Path

from project_focus import describe_when
from shared_appdata import get_appdata_path
from shared_json_store import locked, read_json, write_json
from shared_logging import get_logger

logger = get_logger("pipeline")
DAY = 86400
USUAL = 7                                   # days: later than that is late, unless the dataset says something else (its "due")
LIMITS = (("", f"{USUAL} days"), ("1", "1 day"), ("3", "3 days"), ("14", "2 weeks"), ("30", "a month"), ("90", "3 months"), ("never", "Never"))
CLOUD, PHONE, DRIVE, RESOLUME, SOFTWARE = "backup_musicbee", "poweramp_sync", "traktor_drive_sync", "resolume_sync", "software_sync"
BACKUPS = (CLOUD, RESOLUME)                 # a safety copy. The others take the data along: they are only late when you ask for that
EXPORTS = (PHONE, DRIVE)


def runs_path() -> Path:
    return get_appdata_path() / "data_runs.json"


def runs() -> dict:
    """{name of the tool, or software_sync/program: when it last went well}"""
    try:
        saved = read_json(runs_path(), default={})
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in saved.items() if isinstance(v, (int, float))} if isinstance(saved, dict) else {}


def note(*names, when=None) -> None:
    """These went well just now. Never in the way of the tool that says so."""
    try:
        with locked(runs_path()):
            write_json(runs_path(), {**runs(), **dict.fromkeys(names, when or time.time())}, indent=1)
    except (OSError, ValueError) as why:
        logger.warning(f"Could not keep when {', '.join(names)} was done: {why}")


# ---------------------------------------------------------------- reading

def _resolume():
    from PipelineScript_RealTime_ResolumeSync import ResolumeSyncConfig
    said = ResolumeSyncConfig().get("last_push_at")
    return datetime.strptime(said, "%Y-%m-%d %H:%M:%S").timestamp() if said else None


def _profile(settings):
    """{"when", "off"}: the newest backup of FastRack's own data, and why there are none made."""
    import profile_backup
    root, why = profile_backup.resolve_root(settings.get_profile_backup_folder(), settings.get_active_base())
    when = profile_backup.latest(profile_backup.machine_folder(root)) if root else None
    return {"when": when.timestamp() if when else None, "off": why or ("" if settings.get_profile_backup_enabled() else "Switched off in Settings > General")}


def _websites(projects):
    """[{"pid", "name", "when"}] of the sites you keep working on. Only reads: a site without backups gets no folder for them."""
    import backup_manager
    from PipelineScript_Web_DevBackup import DevBackupConfig
    from website_family import on_the_board
    sites = [p for p in projects if on_the_board(p)]
    catalog, folders = backup_manager.Catalog(get_appdata_path(), DevBackupConfig().get_backup_root()), {}
    if sites and catalog.path.is_file():
        with closing(sqlite3.connect(catalog.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            folders = dict(db.execute("SELECT project_id, folder FROM collections WHERE root=?", (catalog.key,)))
    out = []
    for site in sites:
        folder = folders.get(site["id"])
        made = [backup_manager.history(catalog.root / folder, kind)[:1] for kind in ("dev", "pub")] if folder else []
        out.append({"pid": site["id"], "name": site.get("project_name") or "-", "when": max((m[0][0].timestamp() for m in made if m), default=None)})
    return sorted(out, key=lambda s: s["when"] or 0)


def _software(settings):
    """{program: {"label", "copies": what has to go to the NAS, "kept": when the newest settings there were made, None for nothing}}"""
    import PipelineScript_Global_SoftwareSync as software
    if not Path(settings.get_mapped_software_path()).is_dir():
        return {}
    programs, out = software.load_programs(settings), {}
    for entry in software.entries(programs):
        key = entry["key"].split("/")[0]
        about = out.setdefault(key, {"label": programs[key].get("label", key), "copies": [], "kept": None})
        if entry["status"] in ("local newer", "local only"):
            about["copies"].append({"name": f"{entry['name']} {entry['profile']}", "program": key, "patterns": entry["patterns"], "from": entry["source"], "to": [entry["mapped"]]})
        kept = software._newest_mtime(entry["mapped"], entry["patterns"])
        about["kept"] = max(filter(None, (about["kept"], kept)), default=None)
    return out


def _syncthing():
    """{"now": "off", "on", "alone", "busy", "same" or "away", "part", "when"}: about everything it syncs, not one folder."""
    from PipelineScript_Data_OpenSyncthing import config_path, gui_url, is_running
    url = gui_url()
    if not is_running(url):
        return {"now": "off"}
    try:
        secret = ET.parse(config_path()).getroot().findtext("gui/apikey") or ""
    except (OSError, ET.ParseError):
        secret = ""
    if not secret:
        return {"now": "on"}
    context = ssl.create_default_context()          # its own certificate, on this computer
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE

    def ask(what):
        with urllib.request.urlopen(urllib.request.Request(f"{url}rest/{what}", headers={"X-API-Key": secret}), timeout=4, context=context) as answer:
            return json.load(answer)
    try:
        me = ask("system/status")["myID"]
        others = {k: v for k, v in ask("system/connections")["connections"].items() if k != me}
        if not others:
            return {"now": "alone"}
        here = [k for k, v in others.items() if v.get("connected")]
        if here:
            part = min(ask(f"db/completion?device={k}")["completion"] for k in here)
            return {"now": "same" if part >= 100 else "busy", "part": int(part)}
        seen = [datetime.fromisoformat(s["lastSeen"][:19] + "+00:00" if s["lastSeen"].endswith("Z") else s["lastSeen"]).timestamp()
                for k, s in ask("stats/device").items() if k in others]
        return {"now": "away", "when": next((s for s in sorted(seen, reverse=True) if s > DAY), None)}
    except (OSError, ValueError, KeyError, TypeError) as why:
        logger.info(f"Syncthing doesn't say how far it is: {why}")
        return {"now": "on"}


def gather(settings, projects, syncthing=True, software=True) -> dict:
    """On a thread. What can't be read is left out, and the rest is there."""
    out = {"runs": runs()}
    for name, read, wanted in (("resolume", _resolume, True), ("profile", lambda: _profile(settings), True), ("websites", lambda: _websites(projects), True),
                               ("software", lambda: _software(settings), software), ("syncthing", _syncthing, syncthing)):
        if wanted:
            try:
                out[name] = read()
            except Exception as why:
                logger.warning(f"Data Manager: when {name} was copied can't be read: {why}")
    return out


# --------------------------------------------------------------- comparing

def days(dataset):
    """After how many days it is late. None: never."""
    said = dataset.get("due", "")
    return None if said == "never" else int(said) if said.isdigit() else USUAL


def said(when, now=None) -> str:
    text = describe_when(when, now)
    return text[:1].upper() + text[1:]


def program_of(dataset, facts):
    """(key, what is known) of the program whose settings Software Config Sync keeps, for this dataset."""
    from shared_pipeline_files import resembles
    names = [dataset.get(f) or "" for f in ("folder", "name", "app")]
    return next(((k, v) for k, v in facts.get("software", {}).items() if any(resembles(v["label"], n) for n in names)), ("", None))


def state(dataset, kind, facts, tools, locations, by_syncthing=False, now=None) -> dict:
    """What a row says. tools: the names of its tools that there are on this computer. locations: {key: name}.

    text; tone: ok, due (yellow) or none (grey); hint; does: what can back it up with one click ("" when nothing can)."""
    now = now or time.time()
    limit = days(dataset)

    def out(text, tone="none", hint="", does=""):
        return {"text": text, "tone": "none" if tone == "due" and limit is None else tone, "hint": hint, "does": does}

    def dated(when, hint, does="", late=True, unknown="Not known yet"):
        if when is None:
            return out(unknown, "due" if late else "none", hint if unknown != "Not known yet" else "FastRack keeps the date from now on: it shows after the next time", does)
        return out(said(when, now), "due" if late and limit is not None and now - when > limit * DAY else "ok", hint, does)

    if not facts:
        return out("Looking\u2026")
    if dataset.get("watch") == "profile":
        about = facts.get("profile")
        if about is None:
            return out("Not known")
        return dated(about["when"], about["off"] or "Settings, projects and invoices: once a day, while FastRack is open", "" if about["when"] is None and about["off"] else "profile", unknown="Never")
    if dataset.get("watch") == "websites":
        sites = facts.get("websites")
        if not sites:
            return out("Not known" if sites is None else "No websites")
        return dated(sites[0]["when"], f"{sites[0]['name']} is the one without a backup for the longest", unknown="Never")
    known = facts.get("runs", {})
    if CLOUD in tools:
        return dated(known.get(CLOUD), "The last backup to the cloud that went well", CLOUD)
    if RESOLUME in tools:
        return dated(facts.get("resolume"), "The last time it went to the NAS", RESOLUME)
    key, program = program_of(dataset, facts)
    if program is not None and kind == "software":
        if not program["copies"]:
            return out("Same as the copy", "ok", "Its settings here and on the NAS are the same")
        last = max(filter(None, (known.get(f"{SOFTWARE}/{key}"), program["kept"])), default=None)
        seen = dated(last, "Its settings here are newer than the copy on the NAS", SOFTWARE, unknown="Never")
        return {**seen, "text": "Newer settings here" if last else "No copy yet"}
    if by_syncthing:
        about = facts.get("syncthing") or {"now": ""}
        whole = "Everything that Syncthing keeps the same. It also passes on what you delete"
        return {"off": lambda: out("Syncthing is off", "due", "Start it with its button in the panel"), "alone": lambda: out("No other device", "due", "Syncthing knows no other device to sync with"),
                "same": lambda: out("In sync now", "ok", whole), "busy": lambda: out(f"Syncing, {about['part']}%", "ok", whole),
                "away": lambda: dated(about["when"], "The last time Syncthing saw another device", unknown="No device seen"),
                "on": lambda: out("Syncthing is on", "ok", "It doesn't say how far it is")}.get(about["now"], lambda: out("Not known"))()
    for name, where in ((DRIVE, "the drive"), (PHONE, "the phone")):
        if name in tools:
            return dated(known.get(name), f"The last time it went to {where}. That is no safety copy", late=dataset.get("due", "") not in ("", "never"))
    places = dataset.get("places", [])
    if kind != "data":
        return out("")
    if not places:
        return out("Not set up", hint="Say where it lives: the gear beside the title")
    if all(p["role"] == "master" for p in places):
        return out(f"Only on {locations.get(places[0]['location'], 'one place')}" if len(places) == 1 else "No backup", "due", "There is no second copy, as far as you wrote down")
    return out("Not known", hint="It is copied outside FastRack, so FastRack can't tell when")


def copies(dataset, facts, tools, names, now=None) -> list:
    """[{"text", "when"}] for the panel: every tool that copies it, and when it last did."""
    known = {**facts.get("runs", {}), RESOLUME: facts.get("resolume")}
    return [{"text": names[t], "when": said(known.get(t), now) or "Not known yet"} for t in tools if t in BACKUPS + EXPORTS]
