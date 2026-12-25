"""The pages of the tools for websites (qml_hub/web_tools.py)."""
import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from test_qml_computer import bar  # noqa: F401 (a fixture)
from test_qml_frames import files, fresh, windows_tool, words  # noqa: F401 (fresh: a fixture)
from test_qml_hub import clean, env, make  # noqa: F401 (fixtures)
from test_qml_hub_more import click, named
from test_qml_more_tools import settled, shown

CONFIG = "<?php define('DB_NAME', 'shop'); define('DB_USER', 'root'); define('DB_PASSWORD', ''); define('DB_HOST', 'localhost'); $table_prefix = 'wp_';"


@pytest.fixture
def shop(env, tmp_path, monkeypatch):
    """A website project, its folder, and where its backups go."""
    import PipelineScript_Web_DevBackup as wordpress
    import project_identity
    project = make(env, "WEB", client="Me", name="shop")
    folder = project_identity.folder_path(project["path"])
    files(folder, **{"02_Development__index_dot_md": 1, "03_Publish__index_dot_html": 1})
    project_identity.ensure(folder, project["id"])
    monkeypatch.setattr(wordpress.DevBackupConfig, "get_backup_root", lambda self: str(tmp_path / "backups"))
    return project, folder, tmp_path / "backups"


def opened(env, ref, project):
    env.hub.frames.open(ref, project)
    frame = env.hub.frames.current
    settled(frame)
    return frame


def test_backups_of_a_website(env, shop, tmp_path, monkeypatch, bar):
    import PipelineScript_Web_Backups as tool
    import PipelineScript_Web_PublishStatic as publish
    project, folder, _backups = shop
    monkeypatch.setattr(tool, "website", lambda folder: project)
    monkeypatch.setattr(publish.WebPublishConfig, "get_site_config", lambda self, key: {"export_dir": str(folder / "03_Publish")})
    frame = opened(env, ("WEB", None, "website_backups"), project)
    assert words(env, "toolTitle") == "Backup Manager" and words(env, "toolGo") == "Back up both"
    assert named(env, "toolSides") is not None and named(env, "toolSettings") is None, "two sides, and nothing to set on this one"
    frame.tick("pub")
    assert words(env, "toolGo") == "Back up the site"
    frame.tick("pub")
    assert tool.run_order(str(folder), **frame.order(frame.chosen)) == 0 and bar["text"] == "2 backups made and checked"
    frame.put("side", "in")
    settled(frame)
    assert {r["about"] for r in frame.rows.rows} == {"The site", "What was published"} and frame.one and len(frame.chosen) == 1
    started = []
    monkeypatch.setattr(frame, "launch", started.append)
    click(env, named(env, "toolAlso-check"))
    assert tool.run_order(str(folder), **started[0]) == 0 and bar["text"].startswith("This backup is fine")
    frame.put("into", str(tmp_path))
    settled(frame)
    assert words(env, "toolGo") == "Restore as a copy" and tool.run_order(str(folder), **frame.order(frame.chosen)) == 0
    assert "Restored in" in bar["text"] and (folder / "02_Development/index.md").exists()
    Path(frame.chosen[0]).write_bytes(b"broken")
    assert tool.run_order(str(folder), check=frame.chosen[0]) == 1 and bar["problem"]


def test_a_wordpress_site_and_laragon(env, shop, tmp_path, monkeypatch, bar):
    import PipelineScript_Web_DevBackup as tool
    project, folder, backups = shop
    laragon = tmp_path / "laragon"
    name = folder.name
    files(laragon, etc__a_dot_ini=1)
    for site in (name, "another"):
        files(laragon / "www" / site, index_dot_php=1)
        (laragon / "www" / site / "wp-config.php").write_text(CONFIG)
    monkeypatch.setattr(tool.DevBackupConfig, "get_laragon_path", lambda self: str(laragon))
    monkeypatch.setattr(tool.DevBackupConfig, "get_site_backup_dir", lambda self, site, personal=None: str(backups / site))
    monkeypatch.setattr(tool.MysqlManager, "dump_database", lambda self, site, path, on_output=None: (Path(path).write_text("sql"), (True, "ok"))[1])
    monkeypatch.setattr(tool.MysqlManager, "restore_database", lambda self, site, path, on_output=None: (True, "ok"))
    asked = []
    from tkinter import messagebox
    monkeypatch.setattr(messagebox, "askyesno", lambda title, text, **more: asked.append((title, text)) or False)

    frame = opened(env, windows_tool(monkeypatch, "devbackup_wordpress"), project)
    assert [(r["name"], r["on"]) for r in frame.rows.rows] == [(name, True), ("another", False), ("The settings of Laragon", False)]
    assert words(env, "toolGo") == f"Back up {name}"
    frame.tick("")
    assert words(env, "toolGo") == "Back up 2" and tool.run_order(**frame.order(frame.chosen)) == 0 and bar["text"] == "2 backups made and checked"
    assert len(list(backups.rglob("*.zip"))) == 2
    assert tool.run_order(sites=["gone", "another"]) == 0 and bar["attention"] and "gone: not there any more" in bar["text"]

    frame.put("side", "in")
    settled(frame)
    assert words(env, "toolGo") == f"Restore {name}" and len(frame.chosen) == 1
    page = laragon / "www" / name / "index.php"
    page.write_text("broken")
    click(env, named(env, "toolGo"))
    assert asked[0][0] == f"Restore {name}?" and "can't be undone" in asked[0][1] and not frame.running_ and page.read_text() == "broken"
    assert tool.run_order(**frame.order(frame.chosen)) == 0 and page.read_text() != "broken" and "Restored" in bar["text"]
    frame.tick(frame.rows.rows[-1]["key"])
    assert words(env, "toolGo") == "Restore Laragon"
    (laragon / "etc/a.ini").write_text("broken")
    assert tool.run_order(**frame.order(frame.chosen)) == 0 and (laragon / "etc/a.ini").read_text() != "broken"


def test_sites_of_laragon_on_the_work_drive(env, tmp_path, monkeypatch, bar):
    import PipelineScript_Web_LaragonWorkspace as tool
    www, work = tmp_path / "www", tmp_path / "work"
    files(www, shop__index_dot_php=1, alles3d__index_dot_php=1)
    if sys.platform != "win32":
        monkeypatch.setattr(tool.JunctionManager, "is_junction", staticmethod(os.path.islink))
        monkeypatch.setattr(tool.JunctionManager, "_mklink_junction", staticmethod(lambda link, target: (os.symlink(target, link), (True, "OK"))[1]))
    monkeypatch.setattr(tool.JunctionManager, "compute_target_path", staticmethod(
        lambda name, category: str(work / ("_Personal" if category == "personal" else "") / name / "02_Development")))
    config = tool.LaragonConfig()
    config.config.update(laragon_www_path=str(www), projects={})
    config.save()
    try:
        frame = shown(env, windows_tool(monkeypatch, "backup_laragon"))
        assert words(env, "toolGo") == "Move" and not frame.can and "_Personal" in frame.rows.rows[0]["about"] and "_Personal" not in frame.rows.rows[1]["about"]
        frame.tickAll()
        assert words(env, "toolGo") == "Move 2 sites" and tool.run_order(**frame.order(frame.chosen)) == 0 and bar["text"] == "2 sites linked"
        assert (work / "shop/02_Development/index.php").exists() and (www / "shop/index.php").exists()
        frame.refresh()
        settled(frame)
        assert "2 sites linked, all fine" in words(env, "toolEmpty")
        (www / "shop").unlink() if sys.platform != "win32" else (www / "shop").rmdir()
        frame.put("side", "new")
        settled(frame)
        assert words(env, "toolGo") == "Link 1 site" and tool.run_order(**frame.order(frame.chosen)) == 0 and (www / "shop/index.php").exists()
        (work / "shop").rename(work / "moved")
        frame.refresh()
        settled(frame)
        assert "1 link not right: shop" in words(env, "toolEmpty") and frame.warns
    finally:
        config.config_file.unlink(missing_ok=True)
