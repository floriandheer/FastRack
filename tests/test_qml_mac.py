"""The Qt hub and its tools on a Mac, as far as Windows can tell: with another sys.platform, a Mac's paths, and without what
only Windows has (pretend_mac in qml_tool_driver.py). Only a real Mac can show its fonts, its windows and its keys.
"""
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

pytest.importorskip("PySide6")
if sys.platform != "win32":
    pytest.skip("on a Mac the other tests say it", allow_module_level=True)

from test_qml_tools import ASKS, MODULES, OWN_WINDOW, ROOT, TOOLS, fine, start

import pipeline_categories


SPECS = [spec for cat in pipeline_categories.CATEGORIES.values()
         for part in (cat.get("category_scripts"), *(sub.get("scripts") for sub in cat.get("subtypes", {}).values())) for spec in part or ()]
WINDOWS_ONLY = [s for s in SPECS if "darwin" not in s.get("platforms", ["darwin"])]
HIDDEN = {s["module"].removeprefix("PipelineScript_") for s in WINDOWS_ONLY}
STARTS = {"Write_OpenObsidian", "Write_QuickWrite", "Data_OpenSyncthing", "Web_DevServer"}      # another program
METADATA = {"Visual_AddTxtToMetadata"}      # pyexiv2 itself wants to know which Mac
MINE = [t for t in TOOLS if t not in HIDDEN | STARTS | OWN_WINDOW | METADATA]

HUB = '''
import json, logging, os, sys
from pathlib import Path
root, out = Path(sys.argv[1]), Path(sys.argv[2])
sys.path[:0] = [str(root), str(root / "modules"), str(root / "tests")]
import qml_tool_driver as driver
from PySide6.QtCore import qInstallMessageHandler
from PySide6.QtTest import QTest
assert driver.inside(os.environ["FASTRACK_APPDATA"]) and driver.inside(Path.home())
driver.pretend_mac()
report = {"said": [], "pages": {}, "settings": {}, "blocked": driver.blocked}

class Said(logging.Handler):
    def emit(self, record):
        if record.levelno >= logging.WARNING:
            report["said"].append(self.format(record))
logging.getLogger().addHandler(Said())
qInstallMessageHandler(lambda _kind, _context, text: report["said"].append("Qt: " + text))
sys.addaudithook(driver.wall)
import fastrack_hub
app, engine, window, hub = fastrack_hub.create(live=False)
hub.dialogs.auto = lambda kind, title, message, initial: report["said"].append(f"asked: {title}: {message}")
window.resize(1500, 900)
window.show()

def texts(item):
    if item.isVisible():
        if isinstance(item.property("text"), str):
            yield item.property("text")
        for kid in item.childItems():
            yield from texts(kid)

def look(name):
    QTest.qWait(300)
    report["pages"][name] = [t for t in texts(window.contentItem()) if t]
    window.grabWindow().save(str(out.with_name(f"{name}.png")))

work = Path(json.loads(Path(os.environ["FASTRACK_APPDATA"], "rack_config.json").read_text())["drives"]["work"])
made = {}
for kind, folder, files in (("Visual-Graphic Design", "Visual/Label", ()), ("Audio-DJ", "Audio/2026-12-06_DJ_Set", ()),
                            ("Photo", "Photo/2026-12-13_Evening", ("RAW/a.nef",)), ("Physical", "Physical/2026-12-01_3DPrint_Lamp", ("Production/lamp.stl",)),
                            ("Web", "Web/_Personal/Docs", ("02_Development/package.json",)), ("Realtime-Godot", "Realtime/Game", ())):
    for name in files:
        (work / folder / name).parent.mkdir(parents=True, exist_ok=True)
        (work / folder / name).write_text("x")
    (work / folder).mkdir(parents=True, exist_ok=True)
    made[kind] = hub.tracker.db.register_project({"project_name": "Made up", "client_name": "Personal", "project_type": kind,
        "date_created": "2026-12-06", "path": (work / folder).as_posix(), "status": "active", "metadata": {}})
hub.tracker.reload()
for key in ("OVERVIEW", "SANDBOX", "DATA", "VISUAL", "REALTIME", "AUDIO", "PHYSICAL", "PHOTO", "WEB"):
    hub.select(key, False)
    mine = [pid for kind, pid in made.items() if kind.upper().startswith(key)]
    if mine:
        hub.tracker.select_project_by_id(mine[0])
    look(key)
hub.newProject()
look("new")
hub.creation.cancel()
hub.select("BUSINESS", False)
look("BUSINESS")
for key in list(hub.business.invoice_manager.sidebar._items):
    hub.business.invoice_manager.navigate(key)
    look(key)
from qml_hub import tkqt
hub.openSettings("")
QTest.qWait(300)
book = next(w for w in hub._settings_window.winfo_children() if isinstance(w, tkqt.Notebook))

def every(w):
    yield w._text() if hasattr(w, "_text") else ""
    for kid in w.winfo_children():
        yield from every(kid)
for i, (tab, title) in enumerate(book._tabs):
    book.select(i)
    QTest.qWait(400)
    for _ in range(100):        # what is installed is looked up beside it
        report["settings"][title] = " ".join(t for t in every(tab) if t)
        if "Checking" not in report["settings"][title]:
            break
        QTest.qWait(100)
    tkqt.front().grabWindow().save(str(out.with_name(f"settings{i}.png")))
hub._settings_window._close_asked()
from qml_hub import system
report["fonts"] = [system.TEXT, system.MONO, system.EMOJI, app.font().family()]
report["done"] = True
out.write_text(json.dumps(report, default=str), encoding="utf-8")
sys.stdout.flush()
os._exit(0)
'''


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """Everything at once: name -> its report."""
    base = tmp_path_factory.mktemp("mac")

    def tool(name):
        args = [str(base / name / "work/Photo/Shoot")] if name.startswith(("Photo_", "Physical_")) else ()
        return start(base / name, name, args=args, mac=True)
    with ThreadPoolExecutor(min(12, max(2, (os.cpu_count() or 4) // 3))) as pool:
        yield {"hub": pool.submit(hub, base / "hub"), **{t: pool.submit(tool, t) for t in MINE}}


def hub(folder):
    profile, home, work = (folder / n for n in ("profile", "home", "work"))
    for path in (profile / "global_invoice", home, work / "Realtime", work / "_Sandbox"):
        path.mkdir(parents=True)

    def seen(path):
        return path.as_posix()[len(path.drive):]
    (profile / "config.json").write_text('{"scripts": {}}')
    (profile / "rack_config.json").write_text(json.dumps({"drives": {
        "work": seen(work), "active_base": seen(work), "archive_base": seen(folder / "archive")}}))
    shutil.copy(MODULES / "invoice_manager/core/config.json.example", profile / "global_invoice/config.json")
    report = folder / "report.json"
    env = dict(os.environ, FASTRACK_APPDATA=seen(profile), FASTRACK_SECRETS="memory", FASTRACK_UI="qml",
               FASTRACK_PIPELINE_LAYOUT=seen(profile / "pipeline_layout.json"), FASTRACK_INVOICE_DB=seen(profile / "invoices.sqlite"),
               FASTRACK_DRAFTS_DIR=seen(profile / "drafts"), USERPROFILE=seen(home), HOME=seen(home), QT_QPA_PLATFORM="offscreen",
               QT_QPA_FONTDIR="C:/Windows/Fonts", PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    done = subprocess.run([sys.executable, "-X", "utf8", "-c", HUB, str(ROOT), seen(report)], cwd=folder, env=env, timeout=60,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
    assert report.exists(), done.stdout + done.stderr
    return json.loads(report.read_text(encoding="utf-8"))


def test_every_page(runs):
    run = runs["hub"].result()
    assert run["done"] and [t for t in run["said"] if t != "WC monitor config.json not found; cannot load credentials"] == []
    assert run["blocked"] == [], "started or changed something by itself"
    assert run["fonts"] == ["Verdana", "Menlo", "Noto Emoji", "Verdana"]
    for name, texts in run["pages"].items():
        assert texts, name
        assert not [t for t in texts if "Ctrl" in t or "Explorer" in t], f"{name}: a Mac has other keys, and Finder"
    assert any("⌘D: pop out" in t for t in run["pages"]["BUSINESS"])


def test_no_settings_that_do_nothing(runs):
    tabs = runs["hub"].result()["settings"]
    assert list(tabs) == ["General", "Paths", "Drives", "Software Defaults", "Workstation Apps", "Pipeline"]
    assert "Profile Backup" in tabs["General"] and "fullscreen" not in tabs["General"]
    assert "KeePassXC" in tabs["Workstation Apps"]


def test_tools_that_need_windows_are_not_there(runs):
    pages = runs["hub"].result()["pages"]
    shown = {t for name in pages for t in pages[name]}
    gone = {s["name"] for s in WINDOWS_ONLY}
    assert len(gone) == 9 and not gone & shown, gone & shown


@pytest.mark.parametrize("tool", MINE)
def test_tool_opens(runs, tool):
    run = runs[tool].result()
    fine(run)
    assert run.question["message"] if tool in ASKS else run.code == 0 and run.shots["window"]
    assert run.cut == [], "buttons and fields that can't be seen whole"
