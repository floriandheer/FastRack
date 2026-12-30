"""Ongoing websites: which they are, which sit under which, what is online, and that publishing one never removes another."""
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import PipelineScript_Web_PublishStatic as ps  # noqa: E402
import project_workflow  # noqa: E402
import website_family as wf  # noqa: E402


def site(name, client="Personal", **meta):
    return {"id": name, "project_name": name, "client_name": client, "project_type": "Web", "status": "active",
            "path": f"I:\\Web\\_Personal\\{name}", "metadata": meta}


def ftp(folder="/", host="ftp.example.com", login="me"):
    return {"ftp": {"host": host, "username": login, "remote_path": folder}}


MAIN, WIKI, HOBI = site("floriandheer"), site("wiki"), site("hobi")
ADDRESSES = {"floriandheer": "https://www.example.com", "wiki": "https://example.com/wiki/", "hobi": "hobi.example.com"}


def test_personal_sites_are_ongoing_and_client_sites_have_steps(tmp_path):
    assert wf.is_ongoing(MAIN) and not wf.is_ongoing(site("bakery", "Acme"))
    assert wf.is_ongoing(site("bakery", "Acme", ongoing=True)) and not wf.is_ongoing(site("old", ongoing=False))
    assert not wf.is_ongoing(site("try", is_sandbox=True)) and not wf.is_ongoing(dict(MAIN, project_type="Photo"))
    assert project_workflow.assess(MAIN, str(tmp_path)) is None
    assert project_workflow.assess(site("bakery", "Acme"), str(tmp_path)).steps


def test_a_family_follows_from_the_addresses_or_from_your_choice():
    sites = [HOBI, site("alles"), WIKI, MAIN]
    under = wf.parents(sites, ADDRESSES)
    assert under == {"wiki": "floriandheer", "hobi": "floriandheer"}
    assert [[p["id"] for p in f] for f in wf.families(sites, under)] == [["floriandheer", "hobi", "wiki"], ["alles"]]
    assert wf.parents([MAIN, site("wiki", parent_site="")], ADDRESSES) == {}
    assert wf.parents([MAIN, site("other", parent_site="floriandheer")], {}) == {"other": "floriandheer"}
    assert wf.parents([site("a", parent_site="b"), site("b", parent_site="a")], {}) == {}
    assert wf.parents([MAIN, site("x")], {"floriandheer": "example.com", "x": "notexample.com"}) == {}


def test_publishing_a_parent_keeps_its_children():
    sites = {"floriandheer": ftp("/www"), "wiki": ftp("/www/docs"), "hobi": ftp(login="other"), "client": ftp("/www/x", host="elsewhere")}
    assert wf.folders_to_keep("floriandheer", sites, [MAIN, WIKI, HOBI], ADDRESSES) == ["docs", "hobi"]
    assert wf.folders_to_keep("wiki", sites, [MAIN, WIKI, HOBI], ADDRESSES) == []
    # a child without a login of its own yet, and one that isn't in Publish at all
    assert wf.folders_to_keep("floriandheer", {"floriandheer": ftp()}, [MAIN, WIKI, HOBI], ADDRESSES) == ["hobi", "wiki"]
    # taken out of the family on the Overview, but still in its folder online
    assert wf.folders_to_keep("floriandheer", {"floriandheer": ftp()}, [MAIN, site("wiki", parent_site="")], ADDRESSES) == ["wiki"]
    # three deep: the middle one keeps the lowest
    deep = [MAIN, WIKI, site("notes")]
    assert wf.folders_to_keep("wiki", {"wiki": ftp()}, deep, dict(ADDRESSES, notes="example.com/wiki/notes")) == ["notes"]


def test_sites_in_folders_beside_each_other_are_a_family_too():
    """hobi.example.com in a folder next to example.com's: nothing to protect, so a page called hobi is published as any other."""
    sites = {"floriandheer": ftp("/floriandheer"), "hobi": ftp("/hobi"), "wiki": ftp("/wiki")}
    addresses = dict(ADDRESSES, wiki="https://wiki.example.com")
    assert wf.parents([MAIN, WIKI, HOBI], addresses) == {"wiki": "floriandheer", "hobi": "floriandheer"}
    for name in sites:
        assert wf.folders_to_keep(name, sites, [MAIN, WIKI, HOBI], addresses) == []
    # the folder above them all would remove every one
    assert wf.folders_to_keep("floriandheer", dict(sites, floriandheer=ftp("/")), [MAIN, WIKI, HOBI], addresses) == ["hobi", "wiki"]


def test_two_sites_in_one_place_are_not_published():
    with pytest.raises(wf.SamePlace, match="hobi"):
        wf.folders_to_keep("floriandheer", {"floriandheer": ftp("/"), "hobi": ftp("")}, [MAIN, HOBI], ADDRESSES)


def test_the_upload_leaves_the_other_sites_alone():
    script = ps.WinSCPManager.build_upload_script(
        type("M", (), {"_build_open_command": lambda *_: "open"})(), {}, "I:\\site", "/www", True, True, keep=["hobi", "a;b/c"])
    uploads = [line for line in script.splitlines() if line.startswith("synchronize")]
    assert len(uploads) == 2 and all(" -delete " in line for line in uploads)
    for line in uploads:
        assert line.endswith('-filemask="|brainii/;./hobi/;/www/hobi/;I:\\site\\hobi\\;./a?b/c/;/www/a?b/c/;I:\\site\\a?b\\c\\"')
    assert wf.keep_masks(["hobi"], "I:\\site", "/")[1] == "/hobi/"
    assert wf.keep_masks(["hobi"], "I:\\site", "www/")[1] == "*/www/hobi/"


def note(site, facts):
    site.update(facts)
    for key in [k for k in facts if facts[k] is None]:
        del site[key]
    return True


@pytest.fixture
def workflow(tmp_path, monkeypatch):
    export = tmp_path / "export"
    export.mkdir()
    (export / "index.html").write_text("x")
    said, ended, scripts = [], [], []
    config = type("C", (), {"config": {"sites": {"floriandheer": dict(ftp(), export_dir=str(export)), "hobi": ftp("/hobi")}},
                            "get_site_config": lambda s, key: s.config["sites"][key], "get_site_backup_dir": lambda *_: "",
                            "note_upload": lambda s, key, **facts: note(s.config["sites"][key], facts)})()
    winscp = type("W", (ps.WinSCPManager,), {"find_winscp": lambda s: "winscp",
                  "execute_script": lambda s, _path, script, on_output=None: scripts.append(script) or 0})(config)
    for name in ("floriandheer", "hobi"):
        config.config["sites"][name]["ftp"]["password"] = ""
    monkeypatch.setattr(ps, "website_projects", lambda: ([MAIN, HOBI, WIKI], ADDRESSES))
    flow = ps.PublishWorkflow(config, winscp, "floriandheer", ps._AtOnce, {
        "on_output": said.append, "on_complete": lambda ok, text: ended.append((ok, text))})
    monkeypatch.setattr(flow, "_wait_for_stable_export", lambda *_a, **_k: True, raising=False)
    return type("F", (), dict(flow=flow, config=config, said=said, ended=ended, scripts=scripts))


def test_publish_checks_first_and_remembers_when(workflow):
    assert workflow.flow._validate(), workflow.ended
    assert workflow.flow._ftp_upload(exclude_wiki=False)
    assert "./hobi/" in workflow.scripts[0] and "./wiki/" in workflow.scripts[0]
    assert any("/hobi/, /wiki/" in line for line in workflow.said)
    kept = workflow.config.config["sites"]["floriandheer"]
    assert time.time() - kept["published_at"] < 60 and kept["published_content"] <= kept["published_at"] + 1
    assert "upload_cut_off" not in kept


def test_publish_stops_when_it_cannot_be_sure(workflow, monkeypatch):
    workflow.config.config["sites"]["hobi"]["ftp"]["remote_path"] = "/"
    assert not workflow.flow._validate() and "hobi is uploaded to the same folder" in workflow.ended[-1][1]

    def broken():
        raise OSError("locked")
    monkeypatch.setattr(ps, "website_projects", broken)
    assert not workflow.flow._validate() and "locked" in workflow.ended[-1][1]
    assert workflow.scripts == []


def test_what_is_online(tmp_path):
    folder = tmp_path / "Web" / "_Personal" / "wiki"
    page, built = folder / "02_Development" / "en" / "page.md", folder / "03_Publish" / "wiki" / "index.html"
    now = time.time()
    for path, when in ((page, now - 900), (built, now - 600)):
        path.parent.mkdir(parents=True)
        path.write_text("x")
        os.utime(path, (when, when))
    assert wf.online(str(folder), {}).published is None
    zipped = tmp_path / "Web" / "_Backups" / "_Personal" / "wiki" / "pub_1.zip"
    zipped.parent.mkdir(parents=True)
    zipped.write_text("x")
    assert wf.online(str(folder), {}).published == zipped.stat().st_mtime       # from before FastRack kept it
    record = {"published_at": now - 500, "published_content": now - 600}
    assert not wf.online(str(folder), record).waiting
    os.utime(page, (now - 550, now - 550))          # edited after the build that went online
    assert wf.online(str(folder), record).changed == "en/page.md"
    assert wf.online(str(folder), record, wordpress=True).changed == ""
    os.utime(built, (now, now))
    assert wf.online(str(folder), record, wordpress=True).changed == "a new export"
    assert wf.online(str(folder), dict(record, upload_cut_off=True)).cut_off
