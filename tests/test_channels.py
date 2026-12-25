"""Channels (Business > Channels): a project's publish folder is linked into a
website - a folder junction, never a copy - and taking it off the site only
removes that link. Social posts are marked posted inside the project.

Every folder lives in tmp_path; no real site, project or database is touched.
"""

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))

import shared_channels as ch  # noqa: E402


def touch(folder: Path, *names):
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_bytes(b"x")


@pytest.fixture
def site(tmp_path, monkeypatch):
    """A WordPress install every site channel points at."""
    root = tmp_path / "site"
    (root / "wp-content" / "uploads").mkdir(parents=True)
    monkeypatch.setattr(ch, "site_root", lambda name: root)
    monkeypatch.setattr(ch, "_rack", lambda: SimpleNamespace(
        convert_to_work_drive_path=lambda p: p, get_work_path=lambda c: str(tmp_path / c)))
    return root


def dj(folder, status="active"):
    return {"project_type": "Audio-DJ", "path": str(folder), "status": status,
            "client_name": "Personal", "metadata": {"is_personal": True}}


# --- Which projects feed which channel ----------------------------------------

def test_each_channel_takes_its_own_projects():
    product = {"project_type": "Physical", "metadata": {"physical_subtype": "Product"}}
    order = {"project_type": "Physical", "metadata": {"physical_subtype": "Order"}}
    render = {"project_type": "FX", "metadata": {}}
    shoot = {"project_type": "Photo", "metadata": {}}
    assert ch.feeds("webshop", product) and not ch.feeds("webshop", order)
    assert ch.feeds("portfolio", render) and not ch.feeds("portfolio", shoot)
    assert ch.feeds("hyphenv", dj("x")) and not ch.feeds("hyphenv", render)
    assert ch.feeds("social", shoot) and not ch.feeds("social", product)


def test_link_names_are_web_safe():
    assert ch.link_name("2026-12-03_Zele_Nikon Z7II Ontdekken") == "2026-12-03_Zele_Nikon-Z7II-Ontdekken"
    assert ch.link_name("2026-12-12_Meerskant_Ruben & Brax") == "2026-12-12_Meerskant_Ruben-Brax"


# --- Site channels: publish is a link, never a copy ----------------------------

def test_without_a_publish_folder_a_project_is_not_ready(site, tmp_path):
    item = ch.item_for("hyphenv", dj(tmp_path / "set"), folder=tmp_path / "set")
    assert item.state == ch.NOT_READY and item.summary() == "no publish folder yet"


def test_publishing_links_the_folder_into_the_site(site, tmp_path):
    folder = tmp_path / "2026-04-25_DJ_Set"
    touch(folder / "_publish", "set.mp3", "cover.jpg", "notes.txt")
    item = ch.item_for("hyphenv", dj(folder), folder=folder)
    assert item.state == ch.READY and item.files == ["cover.jpg", "set.mp3"]

    link = ch.publish(item)
    assert link == site / "wp-content" / "uploads" / "fastrack" / "hyphenv" / "2026-04-25_DJ_Set"
    assert os.path.isjunction(link) or os.path.islink(link)
    assert sorted(os.listdir(link)) == ["cover.jpg", "notes.txt", "set.mp3"]   # the project's own files
    (folder / "_publish" / "set.mp3").write_bytes(b"new master")
    assert (link / "set.mp3").read_bytes() == b"new master"                     # one file, not two
    assert ch.item_for("hyphenv", dj(folder), folder=folder).state == ch.LINKED


def test_publishing_rechecks_for_web_audio_before_creating_a_link(site, tmp_path):
    folder = tmp_path / "set"
    source = folder / "_publish"
    touch(source, "set.opus", "cover.jpg", "master.wav")
    item = ch.item_for("hyphenv", dj(folder), folder=folder)
    assert item.state == ch.READY
    (source / "set.opus").unlink()
    assert ch.item_for("hyphenv", dj(folder), folder=folder).state == ch.NOT_READY
    with pytest.raises(ch.PublishError, match="Add web audio"):
        ch.publish(item)
    assert not os.path.lexists(item.link)


def test_taking_it_off_the_site_removes_only_the_link(site, tmp_path):
    folder = tmp_path / "set"
    touch(folder / "_publish", "set.mp3")
    item = ch.item_for("hyphenv", dj(folder), folder=folder)
    link = ch.publish(item)
    ch.unpublish(item)
    assert not os.path.lexists(link)
    assert (folder / "_publish" / "set.mp3").read_bytes() == b"x"


def test_a_real_folder_in_the_link_spot_is_never_removed(site, tmp_path):
    folder = tmp_path / "set"
    touch(folder / "_publish", "set.mp3")
    item = ch.item_for("hyphenv", dj(folder), folder=folder)
    touch(item.link, "someone_elses.mp3")
    with pytest.raises(ch.PublishError):
        ch.unpublish(item)
    assert (item.link / "someone_elses.mp3").exists()


def test_a_moved_project_shows_a_broken_link_and_publish_fixes_it(site, tmp_path):
    active, archive = tmp_path / "Active" / "set", tmp_path / "Archive" / "set"
    touch(active / "_publish", "set.mp3")
    ch.publish(ch.item_for("hyphenv", dj(active), folder=active))
    archive.parent.mkdir(parents=True)
    active.rename(archive)                       # archived: the folder moved

    item = ch.item_for("hyphenv", dj(archive, "archived"), folder=archive)
    assert item.state == ch.BROKEN
    ch.publish(item)
    assert ch.item_for("hyphenv", dj(archive, "archived"), folder=archive).state == ch.LINKED


def test_the_webshop_uses_the_products_publish_folder(site, tmp_path):
    folder = tmp_path / "2025-04-19_3DPrint_Sleutelhoes"
    touch(folder / "02_Production" / "Documentation" / "Product_Photo" / "Publish", "front.webp")
    product = {"project_type": "Physical", "path": str(folder), "metadata": {"physical_subtype": "Product"}}
    item = ch.item_for("webshop", product, folder=folder)
    assert item.state == ch.READY and item.files == ["front.webp"]


def test_the_queue_lists_what_waits_and_what_is_published(site, tmp_path):
    ready, empty = tmp_path / "2026_b", tmp_path / "2025_a"
    touch(ready / "_publish", "set.mp3")
    empty.mkdir()
    projects = [dj(empty), dj(ready), {"project_type": "Photo", "path": str(ready)}]
    assert [i.name for i in ch.queue("hyphenv", projects)] == ["2026_b"]
    assert [i.name for i in ch.queue("hyphenv", projects, include_not_ready=True)] == ["2026_b", "2025_a"]


def test_the_site_folder_is_the_web_project_else_laragon(tmp_path, monkeypatch):
    web, laragon = tmp_path / "Web", tmp_path / "laragon" / "www"
    (web / "_Personal" / "hyphen-v" / "02_Development" / "wp-content").mkdir(parents=True)
    (laragon / "alles3d" / "wp-content").mkdir(parents=True)
    monkeypatch.setattr(ch, "_rack", lambda: SimpleNamespace(get_work_path=lambda c: str(web)))
    monkeypatch.setattr(ch, "laragon_www", lambda: laragon)
    assert ch.site_root("hyphen-v") == web / "_Personal" / "hyphen-v" / "02_Development"
    assert ch.site_root("alles3d") == laragon / "alles3d"
    assert ch.site_root("nope") is None


def test_the_media_library_helper_installs_and_knows_when_it_is_out_of_date(site):
    assert ch.helper_state(site) == "missing"
    ch.install_helper(site)
    assert (site / "wp-content" / "mu-plugins" / "fastrack-media.php").is_file()
    assert ch.helper_state(site) == "installed"
    ch.helper_path(site).write_text("<?php // old")
    assert ch.helper_state(site) == "outdated"


# --- Social posts ---------------------------------------------------------------

def test_post_images_wait_until_marked_posted(tmp_path):
    shoot = tmp_path / "2026-12-03_Zele_Nikon"
    touch(shoot / "_aff", "DSC_0093.jpg", "DSC_0124.jpg", "DSC_0093.af")
    project = {"project_type": "Photo", "path": str(shoot), "metadata": {}}
    item = ch.item_for("social", project, folder=shoot)
    assert item.state == ch.READY and item.summary() == "2 files, 2 to post"

    ch.mark_posted(item, ["DSC_0093.jpg"])
    item = ch.item_for("social", project, folder=shoot)
    assert item.summary() == "2 files, 1 to post"

    ch.mark_posted(item, ["DSC_0124.jpg"])
    assert ch.item_for("social", project, folder=shoot).state == ch.LINKED
    assert (shoot / "_aff" / ch.POSTED_FILE).is_file()      # kept in the project

    ch.mark_posted(item, ["DSC_0124.jpg"], posted=False)
    assert ch.item_for("social", project, folder=shoot).state == ch.READY


# --- Business > Channels ---------------------------------------------------------

def test_business_has_a_channels_group_that_opens_each_channel():
    from ui_pipeline_categories import PIPELINE_CATEGORIES
    group = PIPELINE_CATEGORIES["BUSINESS"]["subcategories"]["CHANNELS"]
    scripts = group["scripts"]
    assert [s["script_args"] for s in scripts.values()] == [["--channel", k] for k in ch.CHANNELS]
    for script in scripts.values():
        assert Path(script["path"]).name == "PipelineScript_Business_Channels.py"
        assert Path(script["path"]).is_file()


def test_the_hub_passes_a_tools_own_arguments(monkeypatch):
    import hub_commands
    ran = []
    monkeypatch.setattr(hub_commands.ScriptRunner, "run_script",
                        staticmethod(lambda path, args=None, **kw: ran.append((Path(path).name, args))))
    monkeypatch.setattr(hub_commands.threading, "Thread",
                        lambda target, daemon=None: SimpleNamespace(start=target))
    fake = SimpleNamespace(
        update_status=lambda *a, **k: None,
        config_manager=SimpleNamespace(get_script_config=lambda c, k: {},
                                       update_script_config=lambda *a: None),
        _start_tool=lambda *a: hub_commands.HubCommands._start_tool(fake, *a))
    hub_commands.HubCommands.run_script(fake, "BUSINESS", "channel_hyphenv", "CHANNELS")
    assert ran == [("PipelineScript_Business_Channels.py", ["--channel", "hyphenv"])]


def test_the_channels_window_opens_on_a_channel(tk_window, site, tmp_path, monkeypatch):
    import PipelineScript_Business_Channels as app_mod
    folder = tmp_path / "2026_set"
    touch(folder / "_publish", "set.mp3")
    monkeypatch.setattr(app_mod, "ProjectDatabase",
                        lambda: SimpleNamespace(get_all_projects=lambda status: [dj(folder)]))
    app = app_mod.ChannelsApp(tk_window, channel="hyphenv", project_folder=str(folder))
    assert [i.name for i in app.items.values()] == ["2026_set"]
    assert app.tree.selection()                      # the project it was opened for
    app.publish()
    assert next(iter(app.items.values())).state == ch.LINKED
