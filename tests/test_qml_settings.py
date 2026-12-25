"""The Settings page of the hub (qml_hub/settings.py, settings_pages.py, SettingsPage.qml): it saves at once, undoes and searches."""
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "modules")]

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from test_qml_hub import env, until  # noqa: F401  the hub on a temporary profile

import pipeline_layout
import rack_settings
import startup_apps_manager as startup


def items(root, name):
    out, todo = [], [root]
    while todo:
        item = todo.pop()
        if item.objectName() == name:
            out.append(item)
        todo += item.childItems()
    return out


def item(env, name):
    """The one that shows. A row has a place for every kind of cell, and only one of them is used."""
    return next(i for i in items(env.window.contentItem(), name) if i.isVisible())


def key(env, *keys, held=Qt.NoModifier):
    for k in keys:
        QTest.keyClick(env.window, k, held)
    QTest.qWait(30)


def write(env, text):
    for letter in text:
        QTest.keyClick(env.window, letter)
    QTest.qWait(30)


def saved():
    return json.loads(Path(rack_settings.get_rack_settings().config_path).read_text(encoding="utf-8"))


@pytest.fixture
def at(env, tmp_path, monkeypatch):
    """Opens Settings on a section: at("Paths"). setup_config.json is one of its own."""
    from qml_hub import settings_pages
    shutil.copy(ROOT / "setup_config.json.example", tmp_path)
    (tmp_path / "setup_config.json").write_text(json.dumps({"drive_mappings": [{"drive_letter": "M:", "target_path": "D:\\music", "label": "Music", "own": 1}], "other": 5}))
    monkeypatch.setattr(settings_pages.Drives, "_project_root", lambda _s: str(tmp_path))
    monkeypatch.setattr(settings_pages.Setup, "_project_root", lambda _s: str(tmp_path))
    monkeypatch.setattr(startup, "start_reopen_watch", lambda: (True, ""))
    layout = pipeline_layout.current_layout()

    def go(section=""):
        env.hub.openSettings("", section)
        QTest.qWait(60)
        return env.hub.frames.settings
    yield go
    env.hub.frames.leave()
    pipeline_layout.save_layout(layout)
    env.hub.sidebarChanged()
    QTest.qWait(30)
    assert not env.warnings, env.warnings[:5]


def test_a_field_saves_when_you_leave_it_and_undo_brings_it_back(env, at):
    page = at("Software versions")
    before = saved()["software_defaults"]["houdini"]
    field = item(env, "set-software/houdini-version")
    field.forceActiveFocus()
    field.selectAll()
    write(env, "21.5")
    assert saved()["software_defaults"]["houdini"] == before            # not every letter
    key(env, Qt.Key_Tab)
    assert saved()["software_defaults"]["houdini"] == "21.5" and page.result == "Saved: Houdini"
    assert item(env, "set-software/blender-version").hasActiveFocus()
    key(env, Qt.Key_Escape)                                             # out of the field, and the page stays
    key(env, Qt.Key_Z, held=Qt.ControlModifier)
    assert saved()["software_defaults"]["houdini"] == before and item(env, "set-software/houdini-version").property("text") == before
    assert not page.undoes


@pytest.mark.parametrize("leave", ["back", "category", "section", "escape"])
def test_what_you_were_typing(env, at, leave):
    """It is kept when you go somewhere else, and not after Esc."""
    page = at("Software versions")
    before = saved()["software_defaults"]["reaper"]
    field = item(env, "set-software/reaper-version") if items(env.window.contentItem(), "set-software/reaper-version") else None
    if field is None:
        items(env.window.contentItem(), "settingsRows")[0].setProperty("contentY", 500)
        QTest.qWait(50)
        field = item(env, "set-software/reaper-version")
    field.forceActiveFocus()
    field.selectAll()
    write(env, "7" + leave)
    {"back": page.close, "category": lambda: env.hub.select("WEB", False), "section": lambda: page.go_to("paths"),
     "escape": lambda: key(env, Qt.Key_Escape)}[leave]()
    QTest.qWait(60)
    assert saved()["software_defaults"]["reaper"] == (before if leave == "escape" else "7" + leave)


def test_opens_where_you_ask_and_goes_back(env, at):
    page = at()
    assert page.section == "general"
    key(env, Qt.Key_Down)
    assert page.section == "paths"
    env.hub.openSettings("PHOTO")
    assert env.hub.frames.settings is page and page.section == "photo"
    key(env, Qt.Key_Escape)
    assert env.hub.frames.current is None


def test_it_comes_over_a_tool_that_is_open(env, at):
    from qml_hub.frames import has_frame
    from ui_pipeline_categories import all_tool_refs, resolve_tool_ref
    ref = next(ref for ref, _ in all_tool_refs() if has_frame(resolve_tool_ref(ref)[3]) and resolve_tool_ref(ref)[3].get("context") != "project")
    tool = env.hub.frames.open(tuple(ref))
    page = at("Software versions")
    assert env.hub.frames.current is page
    page.put("software/godot", "version", "9")
    page.close()
    QTest.qWait(80)
    assert env.hub.frames.current is tool
    env.hub.frames.leave()


def test_search_finds_settings_in_every_section(env, at):
    page = at()
    key(env, Qt.Key_Slash)
    write(env, "ableton")
    assert [r["id"] for r in page.rows_.rows][:3] == ["software/", "software/Audio", "software/ableton"]
    page.search("archive folder")
    assert "paths/archive_base" in [r["id"] for r in page.rows_.rows]
    page.search("woocommerce")
    assert "paths/business" in [r["id"] for r in page.rows_.rows]
    page.search("no such thing")
    assert not page.rows_.rows and item(env, "settingsEmpty").isVisible()
    page.search("templates")
    assert sum(r["id"].startswith("sidebar/template-") for r in page.rows_.rows) > 3


def test_a_folder_that_is_not_there_is_kept_and_says_so(env, at, tmp_path):
    page = at("Paths")
    page.put("paths/archive_base", "path", str(tmp_path / "gone"))
    note = lambda: next(r for r in page.rows_.rows if r["id"] == "paths/archive_base")["note"]
    until(lambda: note())
    assert saved()["drives"]["archive_base"] == str(tmp_path / "gone")
    page.undo()
    until(lambda: not note())
    assert saved()["drives"]["archive_base"] == str(env.archive)


def test_defaults_ask_first(env, at):
    page = at("Paths")
    before = saved()
    env.answers.next = [1]
    page.press("paths/reset", "reset")
    assert saved() == before
    env.answers.next = [0]
    page.press("paths/reset", "reset")
    assert saved()["drives"]["work"] == rack_settings.RackSettings.DEFAULT_CONFIG["drives"]["work"]
    page.undo()
    assert saved() == before


def test_the_sidebar_changes_at_once(env, at):
    page = at("Sidebar")
    page.put("sidebar/Audio", "name", "Sound")
    page.press("sidebar/Audio", "over")
    assert "Sound" in [i["name"] for i in env.hub.sidebar[2]["items"]] and env.hub.frames.current is page
    page.press("sidebar/Audio", "remove")
    assert "Sound" not in str(env.hub.sidebar)
    for _ in range(3):
        page.undo()
    assert "Audio" in [i["name"] for i in env.hub.sidebar[1]["items"]]


def test_the_page_you_were_on_can_leave_the_sidebar(env, at):
    env.hub.select("AUDIO", False)
    page = at("Sidebar")
    page.press("sidebar/Audio", "remove")
    env.hub.moveCategory(0, 1)
    page.close()
    QTest.qWait(80)
    assert env.hub.primary != "AUDIO"


def test_drive_letters(env, at, tmp_path):
    page, file = at("Drives"), tmp_path / "setup_config.json"
    page.press("drives/list", "add")
    page.put("drives/1", "label", "Plugins")                            # nothing to save yet, and it stays on the page
    assert len(json.loads(file.read_text())["drive_mappings"]) == 1
    page.put("drives/1", "drive_letter", "p")
    page.put("drives/1", "target_path", "D:/plugins")
    now = json.loads(file.read_text())
    assert now["other"] == 5 and now["drive_mappings"][0]["own"] == 1
    assert now["drive_mappings"][1] == {"drive_letter": "P:", "target_path": "D:\\plugins", "label": "Plugins", "description": ""}
    assert startup.load_config()["wait_for_drives"] == ["M:", "P:"]
    page.press("drives/0", "remove")
    page.undo()
    assert [m["drive_letter"] for m in json.loads(file.read_text())["drive_mappings"]] == ["M:", "P:"]


def test_a_damaged_file_is_not_written_over(env, at, tmp_path):
    from qml_hub import settings_pages
    page = at()
    (tmp_path / "setup_config.json").write_text("{ broken")
    env.answers.next = ["ok"]
    page.go_to("drives")
    page.press("drives/list", "add")
    page.put("drives/0", "drive_letter", "X")
    assert (tmp_path / "setup_config.json").read_text() == "{ broken" and page.tone == "error"
    startup.config_path().write_text("{ broken")
    try:
        assert not settings_pages.Startup.readable()
    finally:
        startup.config_path().unlink()


def test_website_login_before_the_first_publish(env, at):
    import shared_secrets
    for name in ("shop", "blog"):
        (env.work / "Web" / name / "03_Publish").mkdir(parents=True, exist_ok=True)
    page = at("Websites")
    row = lambda id: next((r for r in page.rows_.rows if r["id"] == f"websites/{id}"), None)
    until(lambda: row("shop|"))
    page.press("websites/shop|", "fold")
    QTest.qWait(50)
    page.put("websites/shop|host", "host", "ftp.example.com")
    page.put("websites/shop|login", "username", "me")
    page.put("websites/shop|login", "password", "not-a-real-one")
    page.put("websites/shop|protocol", "protocol", "sftp")
    file = Path(os.environ["FASTRACK_APPDATA"]) / "web_publish_config.json"
    ftp = json.loads(file.read_text())["sites"]["shop"]["ftp"]
    assert (ftp["host"], ftp["username"], ftp["port"], ftp["password"]) == ("ftp.example.com", "me", 22, "")
    assert shared_secrets.get("publish_static/shop/ftp_password") == "not-a-real-one"
    assert item(env, "set-websites/shop|login-password").property("displayText") != "not-a-real-one"
    page.search("not-a-real-one")
    assert not page.rows_.rows
    page.search("")
    page.press("websites/blog|", "fold")
    page.put("websites/blog|copy", "from", "shop")
    assert shared_secrets.get("publish_static/blog/ftp_password") == "not-a-real-one"
    page.put("websites/shop|host", "port", "lots")
    assert page.tone == "error" and json.loads(file.read_text())["sites"]["shop"]["ftp"]["port"] == 22


def test_a_website_on_a_drive_that_is_off_keeps_its_login(env):
    import PipelineScript_Web_PublishStatic as publish
    (env.work / "Web" / "away" / "03_Publish").mkdir(parents=True)
    config = publish.WebPublishConfig()
    config.config["sites"]["away"]["ftp"]["host"] = "ftp.example.com"
    assert config.save()
    (env.work / "Web").rename(env.work / "Web_off")
    try:
        publish.WebPublishConfig().set_winscp_path("x")
    finally:
        (env.work / "Web_off").rename(env.work / "Web")
    assert publish.WebPublishConfig().get_site_config("away")["ftp"]["host"] == "ftp.example.com"


def test_startup_apps(env, at, monkeypatch):
    from qml_hub import settings_pages
    monkeypatch.setattr(settings_pages.Startup, "there", lambda _s: True)
    monkeypatch.setattr(startup, "is_task_installed", lambda: False)
    monkeypatch.setattr(startup, "check_dependencies", lambda: [{"name": "AutoHotkey v2", "ok": False, "required": True, "detail": "not found", "install_label": "Install", "install_action": "ahk"}])
    monkeypatch.setattr(startup, "detect_monitors", lambda: [{"index": i, "width": 2560, "height": 1440, "primary": i == 1} for i in (1, 2)])
    page = at("Startup apps")
    until(lambda: any("need-" in r["id"] for r in page.rows_.rows))
    page.put("startup/on", "enabled", True)
    page.put("startup/add", "app", "Blender")
    page.put("startup/add", "app", "Reaper")
    page.put("startup/1", "monitor", "Monitor 2")
    page.press("startup/1", "up")
    now = json.loads(startup.config_path().read_text())
    assert now["enabled"] and [(a["label"], a["monitor"], a["launch_order"]) for a in now["apps"]] == [("Reaper", 2, 0), ("Blender", 1, 1)]
    page.press("startup/0", "remove")
    page.undo()
    assert len(json.loads(startup.config_path().read_text())["apps"]) == 2
    startup.config_path().unlink()


def test_every_section_draws(env, at):
    from qml_hub import finder
    page = at()
    for section in page.sections:
        page.go_to(section["key"])
        QTest.qWait(60)
        assert page.rows_.rows, section
    assert {s["title"] for s in page.sections} == set(finder.TABS) - (set() if sys.platform == "win32" else {"Startup apps"})


def test_profile_backup_now(env, at, tmp_path):
    page = at("General")
    page.put("general/backup-folder", "folder", str(tmp_path))
    page.press("general/backup-now", "now")
    until(lambda: "Backed up" in page.result)
    until(lambda: "Last backup" in next(r for r in page.rows_.rows if r["id"] == "general/backup-now")["note"])
    page.put("general/light", "light", "light")
    assert env.hub.light
    page.undo()
    page.undo()
    assert not env.hub.light and not saved()["profile_backup"]["folder"]


def test_not_over_a_new_project_you_are_filling_in(env):
    env.hub.select("AUDIO", False)
    env.hub.newProject()
    env.hub.openSettings("")
    assert env.hub.frames.current is None and env.hub.creation.active
    env.hub.creation.cancel()
