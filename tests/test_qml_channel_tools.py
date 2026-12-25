"""The pages of Channels (qml_hub/channel_tools.py)."""
import os
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from test_qml_computer import bar  # noqa: F401 (a fixture)
from test_qml_frames import files, fresh, words  # noqa: F401 (fresh: a fixture)
from test_qml_hub import Program, clean, env, make  # noqa: F401 (fixtures)
from test_qml_hub_more import click, named
from test_qml_more_tools import settled, shown


@pytest.fixture
def ch(tmp_path, monkeypatch):
    import shared_channels
    (tmp_path / "site/wp-content").mkdir(parents=True)
    monkeypatch.setattr(shared_channels, "site_root", lambda name: tmp_path / "site")
    return shared_channels


def test_a_project_on_a_website(env, ch, tmp_path, monkeypatch, bar):
    import PipelineScript_Business_Channels as tool
    from tkinter import messagebox
    done, bare = make(env, "VISUAL", name="Logo"), make(env, "VISUAL", name="Bare")
    files(Path(done["path"]) / "_publish", a_dot_png=1, b_dot_png=1)
    frame = shown(env, ("BUSINESS", "Channels", "channel_portfolio"))
    assert words(env, "toolTitle") == "Portfolio" and words(env, "toolGo") == "Publish" and not frame.can
    assert [(r["about"], r["detail"], r["on"]) for r in frame.rows.rows] == [("not on the site yet", "2 files", False)]
    started = []
    monkeypatch.setattr(frame, "launch", started.append)
    click(env, named(env, "toolAlso-helper"))
    assert tool.run_order(**started.pop()) == 0 and (tmp_path / "site/wp-content/mu-plugins/fastrack-media.php").exists()

    frame.tick(done["id"])
    assert words(env, "toolGo") == "Publish 1 project" and named(env, "toolAlso-off") is None
    assert tool.run_order(**frame.order(frame.chosen)) == 0 and bar["text"] == "1 project on the site of this computer"
    link = next((tmp_path / "site/wp-content/uploads/fastrack/portfolio").iterdir())
    assert sorted(os.listdir(link)) == ["a.png", "b.png"]
    frame.refresh()
    settled(frame)
    assert frame.rows.rows[0]["about"] == "on the site" and not frame.can and named(env, "toolAlso-media") is not None
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: False)
    click(env, named(env, "toolAlso-off"))
    assert not started
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    click(env, named(env, "toolAlso-off"))
    assert tool.run_order(**started.pop()) == 0 and "taken off" in bar["text"] and not os.path.lexists(link) and (Path(done["path"]) / "_publish/a.png").exists()

    frame.put("all", True)
    settled(frame)
    from qml_hub import channel_tools
    opened = []
    monkeypatch.setattr(channel_tools, "open_path", opened.append)
    frame.tick(done["id"])
    frame.tick(bare["id"])
    click(env, named(env, "toolAlso-make"))
    assert opened == [str(Path(bare["path"]) / "_publish")] and Path(opened[0]).is_dir()


def test_images_to_post(env, ch, bar):
    import PipelineScript_Business_Channels as tool
    shoot = make(env, "PHOTO", location="Zele", activity="Walk")
    files(Path(shoot["path"]) / "_aff", one_dot_jpg=1, two_dot_jpg=1)
    frame = shown(env, ("BUSINESS", "Channels", "channel_social"))
    assert [r["name"] for r in frame.rows.rows] == ["one.jpg", "two.jpg"] and words(env, "toolGo") == "Mark as posted"
    frame.tick(frame.rows.rows[0]["key"])
    assert words(env, "toolGo") == "Mark 1 as posted" and tool.run_order(**frame.order(frame.chosen)) == 0
    frame.refresh()
    settled(frame)
    assert [r["name"] for r in frame.rows.rows] == ["two.jpg"]
    frame.put("all", True)
    settled(frame)
    assert [(r["name"], r["detail"]) for r in frame.rows.rows] == [("one.jpg", "posted"), ("two.jpg", "")]
    frame.tick(frame.rows.rows[0]["key"])
    click(env, named(env, "toolAlso-unmark"))
    assert Program.started and bar["text"] == "1 image marked as posted"


def test_from_a_project(env, ch):
    project = make(env, "VISUAL", name="Logo")
    files(Path(project["path"]) / "_publish", a_dot_png=1)
    make(env, "VISUAL", name="Other")
    env.hub.frames.open(("BUSINESS", "Channels", "channel_portfolio"), project)
    settled(env.hub.frames.current)
    assert words(env, "toolGo") == "Publish 1 project"


def test_a_tool_without_anything_to_choose(env):
    """No window of its own, so the bar says how it went."""
    from ui_pipeline_categories import all_tool_refs
    env.hub.use(next(ref for ref, _label in all_tool_refs() if ref[2] == "quick_write"))
    assert Program.started and Program.started[-1].command[-1].endswith("PipelineScript_Write_QuickWrite.py")
