"""The tools in the look of the QML hub (modules/qml_hub/tool.py): every PipelineScript in light and dark mode, and how
their windows behave.

Each runs in a process of its own, walled in by qml_tool_driver.py, on a temporary profile, home and work folder. They all
run at once before the first test; a test then looks at one report. FASTRACK_SHOTS=<folder> keeps the reports and pictures.
"""
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "modules"
sys.path[:0] = [p for p in (str(ROOT), str(MODULES)) if p not in sys.path]

import pipeline_categories      # noqa: E402

SCREENS = [{"name": n, "x": x, "y": 0, "width": w, "height": h, "logicalDpi": 96, "logicalBaseDpi": 96, "dpr": d}
           for n, x, w, h, d in (("left", 0, 1920, 1080, 1), ("right", 1920, 1280, 720, 1.5))]
NO_WINDOW = {"Web_DevServer", "Write_OpenObsidian", "Write_QuickWrite", "Data_OpenSyncthing"}   # they start something else
ASKS = {"Photo_EditInAffinity", "Photo_OpenExportIrfanView", "Photo_OpenRootDarktable", "Physical_PublishToWebshop",
        "Web_Backups"}                      # without a program or a folder they only say so
OWN_WINDOW = {"Business_InvoiceManager"}    # part of the hub itself: test_qml_windows.py
SPECS = [spec for cat in pipeline_categories.CATEGORIES.values()
         for part in (cat.get("category_scripts"), *(sub.get("scripts") for sub in cat.get("subtypes", {}).values())) for spec in part or ()]
WINDOWS_ONLY = [s for s in SPECS if "darwin" not in s.get("platforms", ["darwin"])]     # a Mac's hub doesn't show them
HIDDEN = {s["module"].removeprefix("PipelineScript_") for s in WINDOWS_ONLY}
GONE = HIDDEN if sys.platform != "win32" else set()
TOOLS = sorted({p.stem.removeprefix("PipelineScript_") for p in MODULES.glob("PipelineScript_*.py")} - GONE)
SAY = sorted((ASKS - {"Photo_EditInAffinity"}) & set(TOOLS))
WINDOWS = [t for t in TOOLS if t not in NO_WINDOW | ASKS | OWN_WINDOW]

# What to do in a tool: name -> (tool or a script of its own, light mode, steps).
STEPS = {}


def steps(name, tool, light=False):
    def add(fn):
        STEPS[name] = tool, light, fn.__doc__
        return fn
    return add


def start(folder, tool, body=None, light=False, args=(), files=None, mac=False):
    """The report of one run. files: {path below the folder: text or bytes} it finds there. mac: as if on a Mac."""
    def seen(path):         # "/Users/...": a whole path on a Mac, and Windows finds it too, on the drive of the folder
        return path.as_posix()[len(path.drive):] if mac else str(path)
    folder.mkdir(parents=True)
    profile, home, work, roaming = (folder / n for n in ("profile", "home", "work", "roaming"))
    for p in (profile / "global_invoice", home, roaming / "obsidian", folder / "vault/Lists",
              *(work / n for n in ("Visual", "Audio", "Physical", "Photo/Shoot", "Web/Shop/03_Publish", "RealTime", "_Sandbox"))):
        p.mkdir(parents=True)
    (profile / "config.json").write_text(json.dumps({"qml_light": light, "scripts": {}}))
    (profile / "rack_config.json").write_text(json.dumps({"drives": {
        "work": seen(work), "active_base": seen(work), "archive_base": seen(folder / "archive")}}))
    shutil.copy(MODULES / "invoice_manager/core/config.json.example", profile / "global_invoice/config.json")
    (roaming / "obsidian/obsidian.json").write_text(json.dumps({"vaults": {"a": {"path": seen(folder / "vault"), "open": True}}}))
    (folder / "vault/Lists/Groceries.md").write_text("- [ ] Bread\n- [x] Milk\n")
    (folder / "screens.json").write_text(json.dumps({"screens": SCREENS}))
    for name, text in (files or {}).items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    script = tool if os.path.isabs(tool) else str(MODULES / f"PipelineScript_{tool}.py")
    report, todo = folder / "report.json", folder / "steps.py"
    if body:
        todo.write_text(body, encoding="utf-8")
    env = dict(os.environ, FASTRACK_APPDATA=seen(profile), FASTRACK_SECRETS="memory", PRETEND_MAC="1" if mac else "",
               FASTRACK_PIPELINE_LAYOUT=seen(profile / "pipeline_layout.json"), FASTRACK_INVOICE_DB=seen(profile / "invoices.sqlite"),
               FASTRACK_DRAFTS_DIR=seen(profile / "drafts"), USERPROFILE=seen(home), HOME=seen(home), APPDATA=str(roaming),
               QT_QPA_PLATFORM="offscreen:configfile=screens.json", QT_QPA_FONTDIR="C:/Windows/Fonts",
               PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    try:
        done = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "tests/qml_tool_driver.py"), script,
                               str(todo) if body else "-", str(report), *(seen(Path(a)) if mac else a for a in args)], cwd=folder, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=25,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        output = done.stdout + done.stderr
    except subprocess.TimeoutExpired as exc:
        output = f"did not end\n{exc.stdout}\n{exc.stderr}"
    return SimpleNamespace(**{"shots": {}, "error": output, "warnings": [], "blocked": [], "code": None, "question": None, "still_there": [],
                              **(json.loads(report.read_text(encoding="utf-8")) if report.exists() else {})}, output=output)


class Reports:
    """report = reports[tool, light] or reports[name of its steps]"""

    def __init__(self, base, pool):
        self.base, self.pool, self.runs = base, pool, {}

    def begin(self, key):
        if key not in self.runs:
            if isinstance(key, str):
                (tool, light, body), name, args = STEPS[key], key, ()
                if tool.startswith("import "):
                    path = self.base / f"{name}.py"
                    path.write_text(tool, encoding="utf-8")
                    tool = str(path)
            else:
                (tool, light), body, name = key, None, f"{key[0]}-{'light' if key[1] else 'dark'}"
                args = [str(self.base / name / "work/Photo/Shoot")] if tool.startswith(("Photo_", "Physical_")) else ()
            self.runs[key] = self.pool.submit(start, self.base / name, tool, body, light, args)
        return self.runs[key]

    def __getitem__(self, key):
        if isinstance(key, str) and STEPS[key][0] in GONE:
            pytest.skip("this tool needs Windows")
        return self.begin(key).result()


@pytest.fixture(scope="module")
def reports(request, tmp_path_factory):
    base = Path(os.environ["FASTRACK_SHOTS"]) if os.environ.get("FASTRACK_SHOTS") else tmp_path_factory.mktemp("tools")
    with concurrent.futures.ThreadPoolExecutor(min(12, max(2, (os.cpu_count() or 4) // 3))) as pool:
        out = Reports(base, pool)
        if sum(i.path == request.path for i in request.session.items) > len(WINDOWS):       # the whole file: all at once
            for key in [*(s for s in STEPS if STEPS[s][0] not in GONE), *((t, light) for t in WINDOWS + SAY for light in (False, True))]:
                out.begin(key)
        yield out


def fine(run):
    assert not run.error, f"{run.error}\n{run.output}"
    assert not [w for w in run.warnings if not w.startswith("This plugin does not support")], run.warnings
    assert run.still_there == [], "this should go before the process ends"


# ----- every tool

@pytest.mark.parametrize("light", (False, True), ids=("dark", "light"))
@pytest.mark.parametrize("tool", WINDOWS)
def test_tool_opens(reports, tool, light):
    from PySide6.QtGui import QImage
    run = reports[tool, light]
    fine(run)
    assert run.code == 0
    assert run.cut == [], "buttons and fields that can't be seen whole"
    if sys.platform == "darwin":
        names = {s["name"] for s in SPECS if s.get("module") == f"PipelineScript_{tool}"}
        assert run.called in (names or {"FastRack"}), "in the Dock and the menu bar, not Python"
    picture = QImage(run.shots["window"])
    assert picture.width() > 300 and picture.height() > 150
    # The page's corners: dark in dark mode, light in light mode, whatever colours the tool asked for.
    w, h = picture.width() - 4, picture.height() - 4
    values = [picture.pixelColor(x, y).lightness() for x, y in ((3, 3), (w, 3), (3, h), (w, h))]
    assert min(values) > 200 if light else max(values) < 60, values


def test_a_script_that_is_in_the_list_more_than_once(monkeypatch):
    """The five of Channels are one script with other arguments. Each has its own icon, colour and name."""
    from qml_hub.toolhost import Host
    script = str(MODULES / "PipelineScript_Business_Channels.py")
    for channel, name in (("social", "Social post"), ("portfolio", "Portfolio")):
        monkeypatch.setattr(sys, "argv", [script, "--channel", channel, "a folder"])
        (icon, colour), called = Host._find()
        assert (called, colour) == (name, pipeline_categories.CATEGORIES["Business"]["color"]) and icon
    monkeypatch.setattr(sys, "argv", [script])
    assert Host._find()[1], "without arguments it is still one of them"


@pytest.mark.parametrize("tool", SAY)
def test_tool_that_only_says_something(reports, tool):
    for light in (False, True):
        run = reports[tool, light]
        fine(run)
        assert run.question["message"] and "question" in run.shots


# ----- how their windows behave

@steps("titles", "Audio_FormatTitles")
def test_format_titles(reports):
    """
from PySide6.QtGui import QGuiApplication
QGuiApplication.clipboard().setText("THE SOUND OF A DRUM")
click(find("Format Clipboard Now"))
report["text"] = QGuiApplication.clipboard().text()
report["above"] = bool(root._popup.flags() & Qt.WindowStaysOnTopHint)
QTest.keyClick(root._popup, Qt.Key_Escape)
wait(50)
report["open"] = root.winfo_exists()
"""
    run = reports["titles"]
    fine(run)
    assert run.text == "The Sound of a Drum"
    assert run.above
    assert run.open, "Escape must not end a tool that has no use for it"


@steps("notes", "Data_PrintNotes", light=True)
def test_print_notes(reports):
    """
from PySide6.QtGui import QImage
notes = app("PrintNotesApp")
tree = notes.tree
shown = [iid for iid, _depth in tree._shown()]
row = next(i for i, iid in enumerate(shown) if iid in notes.item_path)
note = shown[row]
at = tkqt.HEADER + tkqt.ROW * row + tkqt.ROW // 2
click(tree, 60, at)
report["ticked"] = [p.stem for p in notes.checked], tree.item(note, "text")[0]
wait(200)
shot("ticked")
QTest.keyClick(root._popup, Qt.Key_Space)
wait(50)
report["space"] = [p.stem for p in notes.checked]
"""
    run = reports["notes"]
    fine(run)
    assert run.ticked == [["Groceries"], "☑"]
    assert run.space == []


@steps("musicbee", "Audio_MusicBeeCleanup")
def test_musicbee_ticks(reports):
    """
import shared_musicbee_playlists as mb
tool = app("CleanupApp")
wait(600)
tool.tree.delete(*tool.tree.get_children())
row = mb.FixRow("List", "list.m3u", "missing", "a.mp3", "Remove", "remove")
tool.rows = {"1": row}
tool.tree.insert("", "end", iid="1", values=("☐", "List", "missing", "a.mp3", "", "", "", "", "Remove"))
wait(100)
at = tkqt.HEADER + tkqt.ROW // 2
click(tool.tree, 20, at)
report["tick"] = row.checked
click(tool.tree, 300, at)
report["beside"] = row.checked
QTest.keyClick(root._popup, Qt.Key_Return)
wait(50)
report["enter"] = row.checked
"""
    run = reports["musicbee"]
    fine(run)
    assert (run.tick, run.beside, run.enter) == (True, True, False)


@steps("displays", "Global_DisplayProfiles")
def test_identify_displays(reports):
    """
from types import SimpleNamespace as N
tool = app("DisplayProfilesManager")
tool.displays = [N(stable_id=n, x=x, y=0, width=1920, height=1080, place=n, model="Screen", serial="123456789") for n, x in (("Left", 0), ("Right", 1920))]
tool.store.settings_for = lambda d: N(label=d.place)
tool._identify()
wait(200)
signs = [w._popup for w in tool._identify_windows]
report["signs"] = [[s.isVisible(), bool(s.flags() & Qt.FramelessWindowHint), bool(s.flags() & Qt.WindowStaysOnTopHint),
                    s.x() + s.width() // 2, s.y() + s.height() // 2] for s in signs]
shot("sign", signs[0])
QTest.mouseClick(signs[0], Qt.LeftButton, Qt.NoModifier, signs[0].contentItem().boundingRect().center().toPoint())
wait(50)
report["left"] = [w.winfo_exists() for w in tool._identify_windows]
"""
    run = reports["displays"]
    fine(run)
    for (shown, bare, above, x, y), (cx, cy) in zip(run.signs, ((960, 540), (1920 + 640, 360))):
        assert shown and bare and above
        assert abs(x - cx) < 3 and abs(y - cy) < 3, "in the middle of its screen, also of one that is scaled"
    assert run.left == [False, True]


DIALOGS = {     # name: tool, its class, what opens its window, the button that has to be on it
    "backup_dev": ("Web_DevBackup", "DevBackupUI", "tool._open_settings()", "Save"),
    "laragon": ("Web_LaragonWorkspace", "LaragonManagerUI", "tool._open_settings()", "Save"),
    "publish": ("Web_PublishStatic", "PublishStaticUI", "tool._open_settings()", "Save"),
    "resolume": ("RealTime_ResolumeSync", "ResolumeSyncUI", "tool._open_settings()", "Save"),
    "poweramp": ("Audio_PowerAmpSync", "PowerAmpSyncApp", "tool._show_adb_help()", "Close"),
    "stems": ("Audio_TraktorPlaylistSync", "TraktorPlaylistSyncUI", "tool._setup_machine_profile()", "Save"),
}
for _name, (_tool, _app, _open, _button) in DIALOGS.items():
    for _light in (False, True):
        STEPS[f"{_name}-{_light}"] = _tool, _light, f"""
tool = app({_app!r})
def check(top):
    report["title"] = top.title()
    report["buttons"] = [w._text() for w in every(top) if isinstance(w, tkqt.Button)]
    report["over"] = top._popup.transientParent() is root._popup
pop(lambda: {_open}, "dialog", check)
"""


@pytest.mark.parametrize("name", DIALOGS)
def test_dialogs_of_the_tools(reports, name):
    for light in (False, True):
        run = reports[f"{name}-{light}"]
        fine(run)
        assert run.title and run.over and run.cut == []
        assert any(DIALOGS[name][3] in b for b in run.buttons), run.buttons


@steps("light", "Global_Cleanup")
def test_follows_the_hub_while_open(reports):
    """
import json, os
from pathlib import Path
config = Path(os.environ["FASTRACK_APPDATA"], "config.json")
report["before"] = root._popup.color().lightness()
config.write_text(json.dumps({"qml_light": True, "scripts": {}}))
wait(1400)
report["after"] = root._popup.color().lightness()
"""
    run = reports["light"]
    fine(run)
    assert run.before < 60 and run.after > 200


@steps("widgets", '''import threading
import tkinter as tk
from tkinter import messagebox, ttk
from shared_color_button import make_button

root = tk.Tk()
root.title("Made up")
log = tk.Text(root, height=6)
log.tag_configure("bad", foreground="#ff0000")
log.tag_configure("good", foreground="green", font=("Segoe UI", 10, "bold"))
log.pack()
bar = ttk.Progressbar(root, mode="determinate", maximum=10)
bar.pack(fill="x")
names = tk.Listbox(root, height=4)
for name in ("one", "two", "three"):
    names.insert(tk.END, name)
names.pack()
go = make_button(root, text="Go", bg="#2ecc71", fg="black", command=lambda: threading.Thread(target=work, daemon=True).start())
go.pack()
picked, answers = [], []        # the test reads these
names.bind("<<ListboxSelect>>", lambda e: picked.append(names.curselection()))
root.bind("<Control-l>", lambda e: log.delete("1.0", tk.END))
root.bind("<FocusIn>", lambda e: picked.append(e.widget is root))


def work():
    for i in range(1, 11):
        log.insert(tk.END, f"line {i}\\n", "bad" if i % 2 else "good")
        bar.configure(value=i)
        root.update_idletasks()
    bar.pack_forget()
    bar.pack(fill="x")
    answers.append(messagebox.askyesno("Sure?", "From another thread?"))


root.mainloop()
''')
def test_widgets(reports):
    """
import __main__
log, names, bar = (next(w for w in every(root) if type(w).__name__ == n) for n in ("Text", "Listbox", "Progressbar"))
names_of = names._binds["<<ListboxSelect>>"][0].__globals__

def reply():
    report["asked"] = dict(dialogs.current)
    dialogs.answer(0, "")
QTimer.singleShot(600, reply)
click(find("Go"))
wait(800)
report["answers"] = names_of["answers"]
report["text"] = log.get("1.0", "end")
report["bar"] = bar.cget("value")
report["fill"] = find("Go")._item.property("fill").name()
shot()
click(names, 20, 40)
report["row"] = list(names.curselection())
report["active"] = names_of["picked"][0]
names.focus_set()
QTest.keyClick(root._popup, Qt.Key_L, Qt.ControlModifier)
wait(50)
report["cleared"] = log.get("1.0", "end")
"""
    run = reports["widgets"]
    fine(run)
    assert run.asked["message"] == "From another thread?" and run.answers == [True]
    assert run.active is True, "the window says when it is in use"
    assert run.text.split("\n")[:10] == [f"line {i}" for i in range(1, 11)]
    assert run.bar == 10
    assert run.fill == "#20743b", "the hub's green"
    assert run.row == [1]
    assert run.cleared.strip() == ""


@steps("busy", """import time
import tkinter as tk
root = tk.Tk()
status = tk.StringVar(value="ready")
tk.Label(root, textvariable=status, width=40).pack()
log = tk.Text(root, height=5)
log.pack()
order = []


def work():
    root.after(0, order.append, "after")
    for i in range(6):
        time.sleep(0.12)
        status.set(f"step {i}")
        log.insert("end", f"step {i}\\n")
        root.update_idletasks()
        order.append(log._item.property("value").count("step"))


tk.Button(root, text="Work", command=work).pack()
root.mainloop()
""")
def test_long_work_shows_how_far_it_is(reports):
    """
click(find("Work"))
wait(100)
report["order"] = root._kids[1]._body and find("Work").cget("command").__globals__["order"]
"""
    run = reports["busy"]
    fine(run)
    assert run.order == [1, 2, 3, 4, 5, 6, "after"], "the window follows at every step, and after() waits its turn"


# ----- the parts

def test_tones():
    from qml_hub import tones
    assert tones.button("#27ae60") == tones.FILLS["green"] and tones.button("#e74c3c") == tones.FILLS["red"]
    assert tones.button("#95a5a6") == tones.BUTTON
    assert tones.surface("#2c3e50") == tones.RAISED and tones.surface("white") == "" and tones.surface(tones.PAPER) == tones.PAPER
    assert tones.ink("blue") == tones.INKS["blue"], "pure blue stays blue"
    assert tones.ink("black") == tones.FG and tones.ink("gray") == tones.MUTED
    assert tones.ink("black", tones.FILLS["green"]) == "#ffffff"


def test_a_tool_without_a_window_never_loads_qt(tmp_path):
    script = tmp_path / "plain.py"
    script.write_text("import sys\nprint('PySide6' in sys.modules, sys.argv[1:], __name__)\nsys.exit(3)\n")
    done = subprocess.run([sys.executable, str(MODULES / "qml_hub/tool.py"), str(script), "a b"], capture_output=True, text=True)
    assert (done.returncode, done.stdout.strip()) == (3, "False ['a b'] __main__")


# ----- starting them

def test_one_click_run_without_a_window(tmp_path):
    """Traktor Sync's button in the hub: a hidden window, a worker thread, no questions, and an exit code."""
    box = tmp_path / "run"
    song = box / "music/song.mp3"
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict><key>Major Version</key><integer>1</integer><key>Music Folder</key><string>file://localhost/{(box / "music").as_posix().lstrip("/")}/</string>
<key>Tracks</key><dict><key>1</key><dict><key>Track ID</key><integer>1</integer><key>Name</key><string>Song</string><key>Artist</key><string>Me</string>
<key>Location</key><string>file://localhost/{song.as_posix().lstrip("/")}</string></dict></dict>
<key>Playlists</key><array><dict><key>Name</key><string>1 Set</string><key>Playlist ID</key><integer>7</integer>
<key>Playlist Items</key><array><dict><key>Track ID</key><integer>1</integer></dict></array></dict></array></dict></plist>"""
    settings = {"itunes_xml_path": str(box / "itunes.xml"), "dj_library_path_local": str(box / "dj"),
                "export_xml_path_local": str(box / "dj.xml"), "playlist_doctor_enabled": False}
    run = start(box, "Audio_TraktorSync", args=["--auto-run"], files={
        "music/song.mp3": "not really music", "itunes.xml": xml, "profile/traktor_sync_config.json": json.dumps(settings)})
    fine(run)
    assert run.code == 0 and run.question is None and not run.shots, run.output
    assert (box / "dj.xml").is_file() and list((box / "dj").rglob("song.mp3"))
    failed = start(tmp_path / "none", "Audio_TraktorSync", args=["--auto-run"],
                   files={"itunes.xml": "<broken", "profile/traktor_sync_config.json": json.dumps(
                       {**settings, "itunes_xml_path": str(tmp_path / "none/itunes.xml")})})
    assert failed.code == 1 and failed.question is None and "Traceback" not in failed.output, failed.output


def test_only_the_qml_hub_starts_tools_through_the_host(monkeypatch):
    import shared_tool_command as stc
    monkeypatch.delenv(stc.ENV, raising=False)
    assert stc.tool_command("a.py", "x") == [sys.executable, "a.py", "x"], "Tk's hub: a Tk window, as before"
    monkeypatch.setenv(stc.ENV, "")         # so it is gone again after the test
    stc.use_qml()
    assert stc.tool_command("a.py", "x") == [sys.executable, str(MODULES / "qml_hub/tool.py"), "a.py", "x"]
    monkeypatch.setattr(stc.qt_setup, "add_path", lambda: False)
    assert stc.tool_command("a.py") == [sys.executable, "a.py"], "a Python without PySide6"


def test_a_tool_runs_in_the_python_that_runs_the_hub(tmp_path):
    """The hub runs in the system's Python, with PySide6 from .venv-qml: so does a tool it starts, and one that opens another."""
    import qt_setup
    if not qt_setup.PACKAGES.is_dir():
        pytest.skip("PySide6 isn't in .venv-qml")
    script = tmp_path / "PipelineScript_X.py"
    script.write_text("""import sys
import tkinter as tk
from shared_tool_command import HOST, tool_command
root = tk.Tk()
print(type(root).__module__, sys.prefix == sys.base_prefix, tool_command("b.py")[1] == str(HOST))
root.destroy()
""", encoding="utf-8")
    done = subprocess.run([sys._base_executable, str(MODULES / "qml_hub/tool.py"), str(script)], capture_output=True, text=True,
                          env=dict(os.environ, FASTRACK_UI="qml", QT_QPA_PLATFORM="offscreen"), timeout=25)
    assert done.stdout.split() == ["qml_hub.tkqt", "True", "True"], done.stdout + done.stderr


@pytest.mark.skipif(sys.platform != "darwin", reason="a Mac's Dock")
def test_a_tool_over_a_fullscreen_hub_has_no_icon_in_the_dock(tmp_path):
    """With an icon, a Mac shows its windows on another desktop, and stays there when they close."""
    script, config = tmp_path / "PipelineScript_X.py", tmp_path / "config.json"
    script.write_text(f"""import json, tkinter as tk
from pathlib import Path
from qml_hub.system import _mac
root, seen, hub = tk.Tk(), [], Path({str(config)!r})
root.withdraw()

def look(then=None):
    seen.append("without" if _mac(_mac(b"NSApplication", b"sharedApplication"), b"activationPolicy") else "with")
    root.after(1300, look) if then else root.destroy()
    if then:
        hub.write_text(json.dumps(then))
root.after(50, look, {{"qml_fullscreen": False}})
root.mainloop()
print(*seen)
""", encoding="utf-8")
    seen = {}
    for fullscreen in (True, False):
        config.write_text(json.dumps({"qml_fullscreen": fullscreen}))
        done = subprocess.run([sys.executable, str(MODULES / "qml_hub/tool.py"), str(script)], capture_output=True, text=True, timeout=25,
                              env=dict(os.environ, FASTRACK_UI="qml", QT_QPA_PLATFORM="cocoa", FASTRACK_APPDATA=str(tmp_path)))
        seen[fullscreen] = done.stdout.split() or done.stderr
    assert seen == {True: ["without", "with"], False: ["with", "with"]}, "it gets one when the hub is a window again"


def test_every_way_to_start_a_tool(monkeypatch, tmp_path):
    """The hub's list, its one-click buttons, a project's tools, and tools that open another one."""
    import PipelineScript_Audio_TraktorDriveSync as drive
    import PipelineScript_Business_Channels as channels
    import project_commands
    import shared_console_runner
    import shared_tool_command as stc
    import ui_script_runner
    monkeypatch.setenv(stc.ENV, "qml")
    started = []

    def popen(command, **_options):
        started.append(command)
        raise OSError("not in a test")
    script = tmp_path / "PipelineScript_X.py"
    script.write_text("")
    with monkeypatch.context() as m:
        m.setattr(subprocess, "Popen", popen)
        m.setattr(subprocess, "call", lambda command: started.append(command) or 0)
        ui_script_runner.ScriptRunner.run_script(str(script), ["a"])
        shared_console_runner.main(["title", "0", str(script), "a"])
        tracker = SimpleNamespace(_resolve_project_folder=lambda _p: "folder", _update_status=print)
        m.setattr(project_commands.messagebox, "showerror", lambda *a: None)
        project_commands.ProjectCommands._run_project_action_for(tracker, {}, {"path": str(script), "name": "X"})
        m.setattr("PipelineScript_Audio_TraktorPlaylistSync.ConfigManager", lambda: SimpleNamespace(update_settings=lambda **_o: None))
        for call in (lambda: drive.open_playlist_review("f", "d"), lambda: channels.ChannelsApp.open_import(SimpleNamespace())):
            with pytest.raises(OSError):
                call()
    assert len(started) == 5
    assert all(c[:2] == [sys.executable, str(stc.HOST)] and "PipelineScript_" in c[2] for c in started), started


def test_the_hub_runs_a_tool_to_its_end(monkeypatch, tmp_path):
    """Nothing stubbed: run_script starts tool.py, the script opens its window, prints, closes, and the hub hears of it."""
    import threading

    import shared_tool_command as stc
    from ui_script_runner import ScriptRunner
    script = tmp_path / "PipelineScript_X.py"
    script.write_text("""import sys
import tkinter as tk
root = tk.Tk()
tk.Label(root, text="\\U0001f512 Hello").pack()
root.after(100, root.destroy)
root.mainloop()
print("PySide6" in sys.modules, *sys.argv[1:], "\\u2713")
""", encoding="utf-8")
    said, done = [], threading.Event()

    def heard(text, level):
        said.append((level, text))
        if level in ("success", "error"):
            done.set()
    monkeypatch.setenv(stc.ENV, "qml")
    ScriptRunner.run_script(str(script), ["a b"], {"QT_QPA_PLATFORM": "offscreen", "QT_QPA_FONTDIR": "C:/Windows/Fonts"}, heard)
    assert done.wait(20)
    assert said[1:] == [("info", "True a b \u2713"), ("success", "\u2713 Completed: PipelineScript_X.py")], said
