"""Stored passwords move out of the settings files into the credential store, and stay usable."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "modules")]

import shared_secrets as secrets  # noqa: E402
from invoice_manager import wc_monitor  # noqa: E402
from invoice_manager.core import wc_bridge  # noqa: E402
import PipelineScript_Web_PublishStatic as publish  # noqa: E402


@pytest.fixture
def store():
    memory = secrets._MemoryStore()
    secrets._reset_for_tests(memory)
    yield memory.values
    secrets._reset_for_tests()


@pytest.fixture
def monitor_files(tmp_path, monkeypatch):
    """The WooCommerce monitor's config.json in a folder of the test's own."""
    monkeypatch.setattr(wc_monitor, "DATA_DIR", tmp_path)
    monkeypatch.setattr(wc_monitor, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(wc_monitor, "_LEGACY_DATA_DIR", tmp_path / "no-legacy")
    return tmp_path / "config.json"


def on_disk(path):
    return json.loads(path.read_text(encoding="utf-8"))


CREDENTIALS = {"consumer_key": "ck_live_1", "consumer_secret": "cs_live_2", "monitor_secret_key": "mk_3"}


def test_woocommerce_credentials_move_out_of_config_json(store, monitor_files):
    monitor_files.write_text(json.dumps({"woocommerce": {"url": "https://alles3d.be", **CREDENTIALS},
                                         "monitoring": {"poll_interval": 120}}), encoding="utf-8")
    config = wc_monitor.Config().config
    assert {k: config["woocommerce"][k] for k in CREDENTIALS} == CREDENTIALS   # the monitor can log in
    assert config["monitoring"]["poll_interval"] == 120
    saved = on_disk(monitor_files)["woocommerce"]
    assert saved["url"] == "https://alles3d.be"
    assert all(saved[k] == "" for k in CREDENTIALS)                            # no secret left in the file
    assert store == {f"woocommerce/{k}": v for k, v in CREDENTIALS.items()}
    again = wc_monitor.Config().config                                          # a restart reads them back
    assert {k: again["woocommerce"][k] for k in CREDENTIALS} == CREDENTIALS


def test_every_reader_of_config_json_gets_the_credentials(store, monitor_files):
    monitor_files.write_text(json.dumps({"woocommerce": {"url": "https://alles3d.be", **CREDENTIALS}}),
                             encoding="utf-8")
    wc_monitor.Config()
    assert all(v == "" for k, v in on_disk(monitor_files)["woocommerce"].items() if k in CREDENTIALS)
    assert wc_monitor.read_monitor_config()["woocommerce"]["consumer_secret"] == "cs_live_2"


def test_a_missing_config_json_does_not_lose_the_stored_credentials(store, monitor_files):
    store.update({f"woocommerce/{k}": v for k, v in CREDENTIALS.items()})
    config = wc_monitor.Config().config                                          # writes a fresh file
    assert monitor_files.exists() and config["woocommerce"]["consumer_secret"] == "cs_live_2"
    assert store["woocommerce/consumer_secret"] == "cs_live_2"


def test_clearing_a_credential_in_settings_removes_it(store, monitor_files):
    data = {"woocommerce": {"url": "https://alles3d.be", **CREDENTIALS}}
    wc_monitor.write_monitor_config(data)
    data["woocommerce"]["monitor_secret_key"] = ""
    wc_monitor.write_monitor_config(data)
    assert "woocommerce/monitor_secret_key" not in store and "woocommerce/consumer_key" in store


def test_without_a_credential_store_the_file_keeps_working(monitor_files, monkeypatch):
    secrets._reset_for_tests()
    monkeypatch.setattr(secrets, "_resolved", True)                              # no store at all
    try:
        monitor_files.write_text(json.dumps({"woocommerce": {"url": "u", **CREDENTIALS}}), encoding="utf-8")
        assert wc_monitor.Config().config["woocommerce"]["consumer_secret"] == "cs_live_2"
        assert on_disk(monitor_files)["woocommerce"]["consumer_secret"] == "cs_live_2"
    finally:
        secrets._reset_for_tests()


@pytest.fixture
def sites(tmp_path, monkeypatch):
    """Publish Static with two sites and its settings file in tmp_path."""
    def discovered(self):
        return {key: {"label": key, "export_dir": "", "dev_dir": "", "is_personal": False,
                      "is_wordpress": False, "has_wiki": False, "wiki_local_dir": "",
                      "wiki_remote_path": "", "ftp": {"protocol": "ftpes", "host": "", "port": 21,
                                                      "username": "", "password": "", "remote_path": "/"}}
                for key in ("floriandheer", "hyphen-v")}
    monkeypatch.setattr(publish.WebPublishConfig, "_discover_sites", discovered)
    monkeypatch.setattr(publish, "get_appdata_path", lambda: tmp_path)
    return tmp_path / "web_publish_config.json"


def test_ftp_passwords_move_out_of_the_publish_settings(store, sites):
    sites.write_text(json.dumps({"sites": {
        "floriandheer": {"ftp": {"protocol": "ftp", "host": "ftp.example", "username": "fd", "password": "pw-1"}},
        "hyphen-v": {"ftp": {"protocol": "ftp", "host": "ftp.example", "username": "hv", "password": "pw-2"}},
    }}), encoding="utf-8")
    config = publish.WebPublishConfig()
    assert config.get_site_config("floriandheer")["ftp"]["password"] == "pw-1"     # publishing still logs in
    assert config.get_site_config("hyphen-v")["ftp"]["protocol"] == "ftp"          # an existing site keeps its protocol
    assert {k: v["ftp"]["password"] for k, v in on_disk(sites)["sites"].items()} == {
        "floriandheer": "", "hyphen-v": ""}
    assert store == {"publish_static/floriandheer/ftp_password": "pw-1",
                     "publish_static/hyphen-v/ftp_password": "pw-2"}

    config.get_site_config("hyphen-v")["ftp"]["password"] = "pw-new"               # changed in Settings
    config.save()
    assert on_disk(sites)["sites"]["hyphen-v"]["ftp"]["password"] == ""
    assert publish.WebPublishConfig().get_site_config("hyphen-v")["ftp"]["password"] == "pw-new"


def test_new_sites_start_on_ftp_over_tls_and_plain_ftp_is_flagged():
    assert publish.PROTOCOLS[0] == "ftpes"
    assert "unencrypted" in publish.protocol_warning("ftp")
    assert publish.protocol_warning("ftpes") == publish.protocol_warning("sftp") == ""


def recorder(*statuses):
    calls = []

    def get(url, params=None, headers=None, **kw):
        calls.append(SimpleNamespace(params=dict(params or {}), headers=dict(headers or {}), kw=kw))
        return SimpleNamespace(status_code=statuses[len(calls) - 1])
    return get, calls


def test_the_monitor_secret_goes_in_a_header_not_the_url(monkeypatch):
    monkeypatch.setattr(wc_bridge, "_warned_old_endpoints", set())
    get, calls = recorder(200)
    response = wc_bridge.get_with_secret(get, "https://shop/wp-admin/admin-ajax.php",
                                         {"action": "pipeline_get_invoice", "order_id": 7}, "mk_3", timeout=30)
    assert response.status_code == 200 and len(calls) == 1
    assert calls[0].headers == {"X-Pipeline-Secret": "mk_3"} and "secret" not in calls[0].params
    assert calls[0].kw == {"timeout": 30}


def test_an_endpoint_not_updated_yet_still_works_and_says_so(monkeypatch, caplog):
    monkeypatch.setattr(wc_bridge, "_warned_old_endpoints", set())
    for _ in range(2):
        get, calls = recorder(403, 200)
        assert wc_bridge.get_with_secret(get, "https://shop/ajax", {"order_id": 7}, "mk_3").status_code == 200
        assert calls[1].params == {"order_id": 7, "secret": "mk_3"} and calls[1].headers == {}
    assert sum("only accepts the monitor secret in the URL" in r.message for r in caplog.records) == 1


def test_a_wrong_secret_is_not_retried_into_success(monkeypatch):
    monkeypatch.setattr(wc_bridge, "_warned_old_endpoints", set())
    get, calls = recorder(403, 403)
    assert wc_bridge.get_with_secret(get, "https://shop/ajax", {}, "wrong").status_code == 403
    assert wc_bridge._warned_old_endpoints == set()
