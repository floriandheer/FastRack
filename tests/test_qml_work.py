"""The tools at work in the windows of the QML hub: each does what it's for, on made-up files. test_qml_tools.py looks at the
windows themselves, and test_qml_twice.py runs the tools' older tests on these windows too.

Walled in by qml_tool_driver.py: nothing outside the temporary folder is written, and rclone, WinSCP, npm and MySQL are
stand-ins that say what the real ones say. Real are the copies and links that Windows makes itself, in the temporary folder.
"""
import concurrent.futures
import io
import os
import re
import zipfile
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PIL import Image

from test_qml_tools import GONE, fine, start

WORK = {}


def work(tool, args=(), files=None, first="", tries=None):
    """What a test's tool gets and finds. The test's docstring is what happens in the window (see qml_tool_driver.py), after
    `first`. tries: what the tool asks for that the wall refuses, and that it can do without."""
    def add(fn):
        WORK[fn.__name__] = tool, first + fn.__doc__, args, files, tries
        return fn
    return add


@pytest.fixture(scope="module")
def runs(request, tmp_path_factory):
    base, begun = tmp_path_factory.mktemp("work"), {}
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        def begin(name):
            if name not in begun:
                tool, body, args, files, _tries = WORK[name]
                begun[name] = pool.submit(start, base / name, tool, body, False, [str(base / name / a) for a in args], files)
            return begun[name]
        if sum(i.path == request.path for i in request.session.items) > 1:
            for name in WORK:
                if WORK[name][0] not in GONE:
                    begin(name)
        yield lambda name: (begin(name).result(), base / name)


@pytest.fixture
def ran(request, runs):
    """The report of this test's tool, and its folder."""
    if WORK[request.node.name][0] in GONE:
        pytest.skip("this tool needs Windows")
    run, folder = runs(request.node.name)
    fine(run)
    tries = WORK[request.node.name][-1]
    assert [b for b in run.blocked if not (tries and re.search(tries, b))] == []
    return run, folder


def names(folder):
    return sorted(p.relative_to(folder).as_posix() for p in Path(folder).rglob("*") if p.is_file())


# ----- photos

@work("Photo_ImportFromCard", ["work/Photo/Shoot"], {
    "card/DCIM/100NIKON/DSC_0001.JPG": "one", "card/DCIM/100NIKON/DSC_0001.NEF": "raw one", "card/DCIM/100NIKON/DSC_0002.NEF": "raw two",
    "work/Photo/Shoot/DSC_0001.JPG": "one"})
def test_photos_from_a_card(ran):
    """
said = []
dialogs.auto = lambda kind, title, message, initial: said.append(message) or 0
card = app("ImportFromCardDialog")
card.source_var.set(str(folder / "card/DCIM"))
click(find("Delete pictures from the card"))
report["plan"] = card.summary_var.get()
shot("plan")
click(find("Import", "Button"))
until(lambda: said, "the pictures to be copied")
report["said"] = said
"""
    run, folder = ran
    assert names(folder / "work/Photo/Shoot") == ["DSC_0001.JPG", "RAW/DSC_0001.NEF", "RAW/DSC_0002.NEF"]
    assert names(folder / "card") == [], "copied, and then gone from the card"
    assert "2 RAW file(s)" in run.said[0]


@work("Photo_RawCleanup", ["work/Photo/Shoot"], {
    "work/Photo/Shoot/A.jpg": "a", "work/Photo/Shoot/RAW/A.NEF": "raw a", "work/Photo/Shoot/RAW/B.NEF": "raw b"})
def test_raw_files_without_a_picture(ran):
    """
import os
asked = report["asked"] = []
dialogs.auto = lambda kind, title, message, initial: asked.append(message) or 0
type(app("PhotoRawCleanup")).delete_orphaned.__globals__["to_trash"] = lambda paths: [None for p in paths if os.remove(p)]     # not in the real one
click(find("Scan", "Button"))
report["found"] = app("PhotoRawCleanup").results_text.get("1.0", "end").split()
click(find("Delete Orphaned RAW Files", "Button"))
"""
    run, folder = ran
    assert run.found == [os.path.join("RAW", "B.NEF")] and "Move 1 RAW file(s) to the" in run.asked[0]
    assert names(folder / "work/Photo/Shoot") == ["A.jpg", "RAW/A.NEF"]


# ----- cleaning up

@work("Global_Cleanup", files={
    "mess/keep/note.txt": "x", "mess/a/b/c/d/deep.txt": "deep", "mess/.DS_Store": "x", "mess/keep/Thumbs.db": "x", "mess/keep/old.bak": "x",
    "tmp/new.tmp": "x", "tmp/old.tmp": "x"})
def test_cleaning_up(ran):
    """
import os, time
asked = report["asked"] = []
dialogs.auto = lambda kind, title, message, initial: asked.append(message) or 0
cleaner, mess = app("UnifiedCleaner"), folder / "mess"
(mess / "empty/inside").mkdir(parents=True)
os.utime(folder / "tmp/old.tmp", (1e9, 1e9))
cleaner.folder_path.set(str(mess))
click(find("Scan Folders"))
until(lambda: cleaner.status_var.get() == "Scan complete", "the scan")       # its thread writes in the window itself
report["empty"] = cleaner.empty_text.get("1.0", "end")
report["nested"] = cleaner.nested_text.get("1.0", "end")
shot("scan")
cleaner.clean_empty_btn.invoke()
cleaner.unnest_btn.invoke()
cleaner.file_folder_var.set(str(mess))
cleaner.custom_ext_var.set("bak")
cleaner.clean_files()
until(lambda: "Complete" in cleaner.status_var.get(), "the files to go")
report["files"] = cleaner.file_results_text.get("1.0", "end")
cleaner.temp_dir_var.set(str(folder / "tmp"))
cleaner.clean_temp_files_ui()
until(lambda: "temp files" in cleaner.status_var.get() and "Complete" in cleaner.status_var.get(), "the old files to go")
report["temp"] = cleaner.temp_results_text.get("1.0", "end")
"""
    run, folder = ran
    assert os.path.join("empty", "inside") in run.empty and f"Contains only: {os.path.join('b', 'c', 'd')}" in run.nested
    assert not (folder / "mess/empty").exists()
    assert names(folder / "mess") == ["a/deep.txt", "keep/note.txt"] or names(folder / "mess") == ["a/d/deep.txt", "keep/note.txt"]
    assert "Removed 1 custom extension files" in run.files
    assert names(folder / "tmp") == ["new.tmp"] and "Removed 1 files" in run.temp


# ----- copies to elsewhere

@work("RealTime_ResolumeSync", files={"Resolume Avenue/Compositions/Show.avc": "new", "nas/Resolume/Compositions/Gone.avc": "old"},
      tries="tasklist")     # is Resolume running?
def test_resolume_to_the_nas_and_back(ran):
    """
asked = report["asked"] = []
dialogs.auto = lambda kind, title, message, initial: asked.append(title) or 0
ui = app("ResolumeSyncUI")
ui.config.set("local_path", str(folder / "Resolume Avenue"))
ui.config.set("nas_path", str(folder / "nas/Resolume"))
nas = folder / "nas/Resolume/Compositions"
ui.dry_run_var.set(True)
ui._on_push()
until(lambda: "dry-run" in ui.status_var.get(), "the rehearsal")
report["rehearsed"] = sorted(p.name for p in nas.iterdir())
ui.dry_run_var.set(False)
ui._on_push()
until(lambda: "OK" in ui.status_var.get() and "dry-run" not in ui.status_var.get(), "the copy")
report["pushed"] = sorted(p.name for p in nas.iterdir())
(nas / "Show.avc").write_text("newer on the NAS")
until(lambda: not ui.operation_running, "the end")
wait(100)
ui._on_pull()
until(lambda: "NAS → Local" in ui.status_var.get() and "OK" in ui.status_var.get(), "the way back")
report["log"] = ui.output_text.get("1.0", "end") if hasattr(ui, "output_text") else ""
shot("done")
"""
    run, folder = ran
    assert run.rehearsed == ["Gone.avc"] and run.pushed == ["Show.avc"]
    assert (folder / "Resolume Avenue/Compositions/Show.avc").read_text() == "newer on the NAS"
    assert len(run.asked) == 2, "asked before each copy, not before the rehearsal"


LIBRARY = """<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>Music Folder</key><string>file://localhost/C:/Music/DJ%20Library/</string>
<key>Tracks</key><dict><key>1</key><dict><key>Track ID</key><integer>1</integer><key>Name</key><string>One</string>
<key>Location</key><string>file://localhost/C:/Music/DJ%20Library/One.flac</string></dict></dict></dict></plist>"""


@work("Audio_TraktorDriveSync", files={"pc/DJ Library/One.flac": "one", "pc/DJ Library.xml": LIBRARY, "drive/readme.txt": "x"})
def test_music_to_a_drive_and_onto_the_laptop(ran):
    """
said = report["said"] = []
dialogs.auto = lambda kind, title, message, initial: said.append(f"{title}: {message}") or 0
ui, drive = app("DriveSyncUI"), folder / "drive/DJ Transfer"
ui.exp_library.set(str(folder / "pc/DJ Library"))
ui.exp_xml.set(str(folder / "pc/DJ Library.xml"))
ui.exp_bundle.set(str(drive))
ui.export_btn.invoke()
until(lambda: said and not ui.busy, "the music to be on the drive")
report["log"] = ui.log_text.get("1.0", "end")
shot("exported")
ui.imp_bundle.set(str(drive))
ui.imp_library.set(str(folder / "laptop/DJ Library"))
ui.imp_xml.set(str(folder / "laptop/DJ Library.xml"))
ui.import_btn.invoke()
until(lambda: len(said) == 2 and not ui.busy, "the music to be on the laptop")
"""
    run, folder = ran
    assert run.said[0].startswith("Export complete") and run.said[1].startswith("Import complete"), run.said
    assert "Traktor playlists skipped" in run.log
    assert (folder / "laptop/DJ Library/One.flac").read_text() == "one"
    assert "laptop/DJ%20Library/One.flac" in (folder / "laptop/DJ Library.xml").read_text(encoding="utf-8")


NML = """<?xml version="1.0" encoding="UTF-8" standalone="no" ?>
<NML VERSION="19"><COLLECTION ENTRIES="2">
<ENTRY TITLE="One" ARTIST="A"><LOCATION DIR="/:DJ/:" FILE="One.flac" VOLUME="C:"></LOCATION></ENTRY>
<ENTRY TITLE="Two" ARTIST="B"><LOCATION DIR="/:DJ/:" FILE="Two.flac" VOLUME="C:"></LOCATION></ENTRY>
</COLLECTION>
<PLAYLISTS><NODE TYPE="FOLDER" NAME="$ROOT"><SUBNODES COUNT="1">
<NODE TYPE="PLAYLIST" NAME="Warmup"><PLAYLIST ENTRIES="2" TYPE="LIST">
<ENTRY><PRIMARYKEY TYPE="TRACK" KEY="C:/:DJ/:One.flac"></PRIMARYKEY></ENTRY>
<ENTRY><PRIMARYKEY TYPE="TRACK" KEY="C:/:DJ/:Two.flac"></PRIMARYKEY></ENTRY>
</PLAYLIST></NODE></SUBNODES></NODE></PLAYLISTS></NML>
"""
EMPTY = re.sub(r"(?s)<PLAYLISTS>.*</PLAYLISTS>", '<PLAYLISTS><NODE TYPE="FOLDER" NAME="$ROOT"><SUBNODES COUNT="0"></SUBNODES></NODE></PLAYLISTS>',
               NML).replace("/:DJ/:", "/:Laptop/:")


@work("Audio_TraktorPlaylistSync", files={"pc/collection.nml": NML, "laptop/collection.nml": EMPTY},
      tries=r"tasklist|'ps'|(startfile|'open').*[\\/]usb\b")       # is Traktor running?, and the folder in Explorer or Finder
def test_traktor_playlists_from_one_computer_to_another(ran):
    """
said = report["said"] = []
dialogs.auto = lambda kind, title, message, initial: said.append(f"{title}: {message}") or 0
import __main__ as tool
ui = app("TraktorPlaylistSyncUI")

def computer(name, prefix):
    ui.machine_profile = tool.MachineProfile(name, "C:", prefix)
    ui.nml_path_var.set(str(folder / name / "collection.nml"))
    ui._load_nml(silent=False)

computer("pc", "/:DJ/:")
ui.output_dir_var.set(str(folder / "usb"))
ui._select_all()
shot("playlists")
ui._export()
computer("laptop", "/:Laptop/:")
exported = next((folder / "usb").glob("PlaylistSync_pc_*.nml"))
ui.import_path_var.set(str(exported))
ui._load_import_file(str(exported))
ui._select_all_import()
shot("import")
ui._do_import()
"""
    run, folder = ran
    titles = [s.split(":")[0] for s in run.said]
    assert titles == ["Export Complete", "Import", "Import Complete"], run.said
    merged = (folder / "laptop/collection.nml").read_text(encoding="utf-8")
    assert 'NAME="Warmup"' in merged and "C:/:Laptop/:One.flac" in merged and "/:DJ/:" not in merged
    assert len(list((folder / "laptop").rglob("collection*"))) == 2, "with a backup of the one before"


@work("Audio_Backup", files={"music/One.flac": "one", "music/Two.flac": "two"})
def test_music_to_the_cloud(ran):
    """
said = report["said"] = []
dialogs.auto = lambda kind, title, message, initial: said.append(f"{title}: {message}") or 0

def rclone(args):
    if "version" in args:
        return "rclone v1.68.0\\n", 0
    if args[1] in ("copy", "sync"):
        return ("2026/01/01 10:00:00 INFO  : One.flac: Copied (new)\\n2026/01/01 10:00:01 INFO  : Two.flac: Copied (new)\\n"
                "Transferred:   \\t    1.500 KiB / 1.500 KiB, 100%, 700 B/s, ETA 0s\\nTransferred:            2 / 2, 100%\\n"), 0
    return "[]" if "lsjson" in args else "", 0

programs(rclone)
ui = app("MusicBeeBackupApp")
ui._check_rclone()
ui.source_var.set(str(folder / "music"))
ui.dest_var.set("cloud:Music")
ui._run_preview()
until(lambda: "Preview completed" in ui.log_text.get("1.0", "end"), "the preview")
report["preview"] = ui.log_text.get("1.0", "end")
wait(100)
ui._run_backup()
until(lambda: any("Complete" in s for s in said), "the copy")
wait(100)
report["log"] = ui.log_text.get("1.0", "end")
shot("done")
"""
    run, _folder = ran
    assert "Files that would be transferred: 2" in run.preview
    assert any("cloud:Music" in args for args in run.ran)
    assert "Files transferred: 2" in run.log and "1.50 KB" in run.log.replace("1.5 KB", "1.50 KB")
    assert any(s.startswith("Confirm") for s in run.said)


# ----- pictures

def picture(kind):
    out = io.BytesIO()
    Image.new("RGB", (40, 30), "#336699").save(out, kind)
    return out.getvalue()


@work("Visual_AddTxtToMetadata", files={
    "art/render.png": picture("PNG"), "art/render.txt": "A lamp in the evening", "art/photo.jpg": picture("JPEG"), "art/photo.txt": "A chair"})
def test_captions_into_pictures(ran):
    """
import os
ui = app("ImageMetadataApp")
type(ui).process_images.__globals__["to_trash"] = lambda paths: [None for p in paths if os.remove(p)]       # not in the real one
ui.image_dir_var.set(str(folder / "art"))
ui.dest_dir_var.set(str(folder / "out"))
click(find("Add text"))
until(lambda: "Processed" in ui.status_var.get(), "the captions")
shot("done")
report["log"] = ui.log_text.get("1.0", "end")
"""
    run, folder = ran
    assert "Processed 2 images" in run.log
    assert names(folder / "out") == ["photo.jpg", "render.jpg"] and names(folder / "art") == ["photo.jpg", "render.png"]
    assert [Image.open(folder / "out" / n).getexif().get(270) for n in ("photo.jpg", "render.jpg")] == ["A chair", "A lamp in the evening"]


# ----- websites

SITE = {"laragon/www/shop/wp-config.php": "<?php define('DB_NAME', 'shop'); define('DB_USER', 'root'); define('DB_PASSWORD', ''); "
                                          "define('DB_HOST', 'localhost'); $table_prefix = 'wp_';",
        "laragon/www/shop/index.php": "<?php // first", "laragon/www/shop/wp-content/themes/a/style.css": "a {}"}


@work("Web_LaragonWorkspace", files=SITE)
def test_a_laragon_site_linked_to_the_work_drive(ran):
    """
said = report["said"] = []
dialogs.auto = lambda kind, title, message, initial: said.append(message) or 0
ui = app("LaragonManagerUI")
ui.config.set_www_path(str(folder / "laragon/www"))
ui._refresh_project_list()
row = lambda: ui.tree.item(ui.tree.get_children()[0], "values")
report["before"] = list(row())
ui.tree.selection_set(ui.tree.get_children()[0])

def link():
    report["target"] = find("Target Path", "LabelFrame") and app("LinkProjectDialog").target_var.get()
    assert report["target"].startswith(str(folder)), report["target"]
    shot("link")
    click(find("Link", "Button"))
QTimer.singleShot(300, link)
ui.link_btn.invoke()
until(lambda: row()[1] == "Linked", "the link")
report["after"] = list(row())
ui.verify_btn.invoke()
wait(200)
shot("done")
"""
    run, folder = ran
    link, target = folder / "laragon/www/shop", Path(run.target)
    assert run.before[:2] == ["shop", "Not linked"] and run.after[:2] == ["shop", "Linked"]
    assert link.is_junction() and names(target) == names(link) and (target / "index.php").exists()


@work("Web_DevBackup", files={**SITE, "laragon/bin/mysql/mysql-8/bin/mysqldump.exe": "", "laragon/bin/mysql/mysql-8/bin/mysql.exe": ""})
def test_a_website_backed_up_and_put_back(ran):
    """
said = report["said"] = []
dialogs.auto = lambda kind, title, message, initial: said.append(message) or 0
programs(lambda args: ("CREATE TABLE wp_posts (id int);\\n", 0) if "mysqldump" in args[0] else ("", 0))
ui = app("DevBackupUI")
ui.config.set_laragon_path(str(folder / "laragon"))
ui.config.set_backup_root(str(folder / "backups"))
ui._refresh_sites()
ui.tree.selection_set(ui.tree.get_children()[0])
ui.backup_sel_btn.invoke()
until(lambda: "complete" in ui.status_var.get() or "found" in ui.status_var.get(), "the backup")
until(lambda: str(ui.tree.item(ui.tree.get_children()[0], "values")[3]) == "1", "the list to count it")
report["zip"] = [str(p) for p in (folder / "backups").rglob("*.zip")]
site = folder / "laragon/www/shop/index.php"
site.write_text("<?php // broken")
ui.tree.selection_set(ui.tree.get_children()[0])
wait(100)

def pick():
    shot("pick")
    click(find("Restore", "Button"))
QTimer.singleShot(300, pick)
ui.restore_btn.invoke()
until(lambda: ui.status_var.get().startswith("Restored"), "the site to be back")
shot("done")
report["back"] = site.read_text()
"""
    run, _folder = ran
    assert len(run.zip) == 1 and run.back == "<?php // first"
    with zipfile.ZipFile(run.zip[0]) as saved:
        assert "files/index.php" in saved.namelist() and any(b"CREATE TABLE" in saved.read(n) for n in saved.namelist() if n.endswith(".sql"))
    assert "OVERWRITE" in run.said[-1], "asked before it was put back"


@work("Web_PublishStatic", files={
    "winscp.com": "", "work/Web/Shop/02_Development/package.json": '{"scripts": {"docs:build": "vitepress build"}}',
    "work/Web/Shop/02_Development/index.md": "# Shop", "work/Web/Shop/03_Publish/index.html": "<h1>Old</h1>"})
def test_a_website_published(ran):
    """
import os, time
asked = report["asked"] = []
dialogs.auto = lambda kind, title, message, initial: asked.append(title) or 0
page, scripts = folder / "work/Web/Shop/03_Publish/index.html", report.setdefault("scripts", [])

def program(args):
    if "npm" in args[0]:
        page.write_text("<h1>New</h1>")
        os.utime(page, (time.time() - 60, time.time() - 60))        # or it waits until nothing has changed for 10 s
        return "vitepress build\\nbuild complete in 1.2s\\n", 0
    scripts.append(Path(args[-1].split("=", 1)[1]).read_text(encoding="utf-8"))
    return "Connecting to host...\\nindex.html | 100%\\n", 0

programs(program)
os.utime(page, (time.time() - 9000, time.time() - 9000))
os.utime(folder / "work/Web/Shop/02_Development/index.md", (time.time() - 100, time.time() - 100))
os.utime(folder / "work/Web/Shop/02_Development/package.json", (time.time() - 9000, time.time() - 9000))
ui = app("PublishStaticUI")
ui.config.set_winscp_path(str(folder / "winscp.com"))
ui.config.config["sites"]["Shop"]["ftp"].update(host="ftp.example.com", username="made-up", password="made up")
ui.start_btn.invoke()
until(lambda: not ui.publish_running, "the site to be published", 25)
report["log"] = ui.output_text.get("1.0", "end")
report["steps"] = [icon.cget("text").strip() for icon, _label in ui.step_labels]
shot("done")
"""
    run, folder = ran
    assert run.asked == ["Build outdated"], "asked from its thread, answered in the window"
    assert "Publish completed successfully!" in run.log and run.steps == ["ok"] * len(run.steps) and len(run.steps) >= 4, run.log
    assert "synchronize" in run.scripts[0] and "ftp.example.com" in run.scripts[0]
    assert any(p.suffix == ".zip" for p in folder.rglob("*.zip")), "a backup of what was published"


# ----- the receipt printer

PRINTER = '''
import shared_receipt_printer as rp
sent = []
rp.send_raw = lambda printer, data, *_a: sent.append((printer, len(data)))
'''


@work("Sandbox_Receipts", first=PRINTER)
def test_a_receipt_is_printed(ran):
    """
ui = app("ReceiptLauncher")
dialogs.auto = lambda *_a: 0
next(i for i in range(len(ui.scripts)) if ui._select(i) or ui.receipt)      # the text of the first one isn't in git
ui.printer.var.set("Made-up printer")
click(ui.print_btn)
click(ui.print_btn)
until(lambda: sent and "Sent" in ui.status.cget("text"), "the receipt")
report.update(sent=sent, status=ui.status.cget("text"), pressable=ui.print_btn.cget("state") != "disabled")
shot("done")
"""
    run, _folder = ran
    assert [printer for printer, _size in run.sent] == ["Made-up printer"] and run.sent[0][1] > 200
    assert run.status.startswith("Sent ") and not run.pressable, "no second one by a second click"


@work("Data_PrintNotes", first=PRINTER)
def test_notes_are_printed(ran):
    """
ui = app("PrintNotesApp")
ui._load_vault()
note = next(i for top in ui.tree.get_children() for i in (top, *ui.tree.get_children(top)) if "Groceries" in ui.tree.item(i, "text"))
ui._toggle(note)
ui.printer.var.set("Made-up printer")
click(ui.print_btn)
until(lambda: sent and "Sent" in ui.status.cget("text"), "the note")
report.update(sent=sent, status=ui.status.cget("text"))
"""
    run, _folder = ran
    assert [printer for printer, _size in run.sent] == ["Made-up printer"] and "Groceries" in run.status


# ----- the rest

@work("Audio_FormatGenres")
def test_genres_on_the_clipboard(ran):
    """
from PySide6.QtGui import QGuiApplication
board = QGuiApplication.clipboard()
board.setText("House, deep house / Techno|house")
click(find("Format Clipboard Now"))
report["once"] = board.text()
board.setText("Jazz / Soul")
until(lambda: board.text() == "Jazz;Soul" or board.text() == "Jazz; Soul", "the clipboard to be put right by itself")
"""
    run, _folder = ran
    assert [g.strip().lower() for g in run.once.split(";")] == ["house", "deep house", "techno"]


@work("Global_SoftwareSync")
def test_settings_of_programs_to_the_nas_and_back(ran):
    """
ui = app("SoftwareSyncManager")
local, nas = folder / "home/Documents/tool9.5", folder / "nas/tool"
(local / "keys").mkdir(parents=True)
(local / "keys/mine.txt").write_text("ctrl+k")
ui.manifest = {"tool": {"label": "Tool", "version_pattern": r"(\\d+\\.\\d+)", "install_scan": str(folder / "home/Documents"),
                        "config_dir": str(folder / "home/Documents/tool{version}"),
                        "profiles": [{"name": "keys", "source": "{config_dir}/keys", "mapped": str(nas / "{version}/keys")}]}}
ui._scan_status()
row = lambda: ui.tree.item(ui.tree.get_children()[0], "values")
report["states"] = [row()[5]]
ui.tree.selection_set(ui.tree.get_children()[0])
click(find("Push Selected"))
report["states"].append(row()[5])
(local / "keys/mine.txt").unlink()
click(find("Pull All from NAS"))
report["states"].append(row()[5])
report["back"] = (local / "keys/mine.txt").read_text()
shot("done")
"""
    run, _folder = ran
    assert run.states == ["local only", "synced", "synced"] and run.back == "ctrl+k"
