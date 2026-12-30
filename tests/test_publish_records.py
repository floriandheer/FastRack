"""Several of FastRack's programs keep web_publish_config.json: none undoes what another noted about an upload."""
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import PipelineScript_Web_PublishStatic as publish  # noqa: E402
import shared_json_store as js  # noqa: E402


@pytest.fixture
def file(tmp_path, monkeypatch):
    def sites(self):
        return {key: {"label": key, "export_dir": str(tmp_path / key), "ftp": {
            "protocol": "ftpes", "host": "ftp.example", "port": 21, "username": "u", "password": "", "remote_path": f"/{key}"}}
            for key in ("hobi", "wiki")}

    monkeypatch.setattr(publish.WebPublishConfig, "_discover_sites", sites)
    monkeypatch.setattr(publish, "get_appdata_path", lambda: tmp_path)
    for key in ("hobi", "wiki"):
        (tmp_path / key).mkdir()
        (tmp_path / key / "index.html").write_text("x")
    return tmp_path / "web_publish_config.json"


def saved(file, key):
    return json.loads(file.read_text(encoding="utf-8"))["sites"][key]


def upload(key, during=lambda: None, code=0):
    """Publish's upload in a program of its own: it read the settings itself. during(): what happens meanwhile."""
    config, said = publish.WebPublishConfig(), []

    class WinSCP(publish.WinSCPManager):
        def find_winscp(self):
            return "winscp"

        def execute_script(self, _path, _script, on_output=None):
            during()
            return code

    flow = publish.PublishWorkflow(config, WinSCP(config), key, publish._AtOnce, {
        "on_output": said.append, "on_complete": lambda *_: None})
    flow._cancel.wait = lambda _s: False
    return flow._ftp_upload(exclude_wiki=False), said


def test_two_sites_published_at_the_same_time_are_both_published(file):
    # wiki starts while hobi uploads, and ends after it
    started, hobi_done = threading.Event(), threading.Event()

    def wiki():
        upload("wiki", during=lambda: (started.set(), hobi_done.wait(10)))

    other = threading.Thread(target=wiki)
    assert upload("hobi", during=lambda: (other.start(), started.wait(10)))[0]
    assert saved(file, "wiki")["upload_cut_off"] is True
    hobi_done.set()
    other.join(10)
    for key in ("hobi", "wiki"):
        assert saved(file, key)["published_at"] and "upload_cut_off" not in saved(file, key)


def test_saving_the_settings_keeps_what_was_published_since(file):
    settings = publish.WebPublishConfig()           # open since before the upload
    assert upload("hobi")[0]
    settings.config["sites"]["hobi"]["ftp"]["host"] = "new.example"
    assert settings.save()
    assert saved(file, "hobi")["published_at"] and saved(file, "hobi")["ftp"]["host"] == "new.example"


def test_an_upload_keeps_the_settings_that_changed_meanwhile(file):
    def change():
        settings = publish.WebPublishConfig()
        settings.config["sites"]["hobi"]["ftp"]["host"] = "new.example"
        settings.save()

    assert upload("hobi", during=change)[0]
    assert saved(file, "hobi")["ftp"]["host"] == "new.example" and saved(file, "hobi")["published_at"]


def test_an_upload_that_failed_stays_unfinished(file):
    assert not upload("hobi", code=1)[0]
    publish.WebPublishConfig().save()
    assert saved(file, "hobi")["upload_cut_off"] is True and "published_at" not in saved(file, "hobi")


def test_it_says_when_the_result_could_not_be_saved(file, monkeypatch):
    def locked_away():
        monkeypatch.setattr(publish, "write_json", lambda *_a, **_k: (_ for _ in ()).throw(PermissionError("in use")))

    done, said = upload("hobi", during=locked_away)
    assert done and any("couldn't save" in line for line in said)


def test_one_at_a_time_and_never_for_ever(tmp_path):
    path, order = tmp_path / "a.json", []

    def second():
        with js.locked(path):
            order.append("second")

    with js.locked(path):
        other = threading.Thread(target=second)
        other.start()
        other.join(0.3)
        order.append("first")
        with js.locked(path, wait=0.1):         # still in use: it goes on
            order.append("without")
    other.join(10)
    assert order == ["first", "without", "second"]
