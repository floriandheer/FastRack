"""shared_secrets: passwords live in the credential store, never in settings files."""

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

import shared_secrets as secrets  # noqa: E402
from shared_secrets import SecretField  # noqa: E402

WC = [SecretField(("woocommerce", "consumer_key"), "woocommerce/consumer_key"),
      SecretField(("woocommerce", "consumer_secret"), "woocommerce/consumer_secret")]


@pytest.fixture
def store():
    """A fresh in-memory store, as the suite uses everywhere."""
    memory = secrets._MemoryStore()
    secrets._reset_for_tests(memory)
    yield memory.values
    secrets._reset_for_tests()


@pytest.fixture
def no_store(monkeypatch):
    secrets._reset_for_tests()
    monkeypatch.setattr(secrets, "_resolved", True)       # resolved to "nothing"
    yield
    secrets._reset_for_tests()


def test_the_suite_never_reaches_the_real_store():
    assert os.environ["FASTRACK_SECRETS"] == "memory"
    secrets._reset_for_tests()
    assert isinstance(secrets._backend(), secrets._MemoryStore)


def test_a_password_still_in_the_file_moves_into_the_store(store):
    config = {"woocommerce": {"url": "https://shop", "consumer_key": "ck_1", "consumer_secret": "cs_2"}}
    assert secrets.fill(config, WC) is True                       # caller saves the file without it
    assert store == {"woocommerce/consumer_key": "ck_1", "woocommerce/consumer_secret": "cs_2"}
    assert config["woocommerce"]["consumer_secret"] == "cs_2"     # still usable in memory


def test_saving_leaves_the_fields_empty_and_loading_fills_them(store):
    config = {"woocommerce": {"url": "https://shop", "consumer_key": "ck_1", "consumer_secret": "cs_2"}}
    on_disk = secrets.strip(config, WC)
    assert on_disk == {"woocommerce": {"url": "https://shop", "consumer_key": "", "consumer_secret": ""}}
    assert config["woocommerce"]["consumer_key"] == "ck_1"        # the caller's dict is untouched
    loaded = {"woocommerce": dict(on_disk["woocommerce"])}
    assert secrets.fill(loaded, WC) is False                       # nothing left to move
    assert loaded == config


def test_clearing_a_password_removes_it_from_the_store(store):
    secrets.strip({"woocommerce": {"consumer_key": "ck_1", "consumer_secret": "cs_2"}}, WC)
    secrets.strip({"woocommerce": {"consumer_key": "ck_1", "consumer_secret": ""}}, WC)
    assert store == {"woocommerce/consumer_key": "ck_1"}


def test_fields_a_config_does_not_have_are_left_alone(store):
    config = {"monitoring": {"poll_interval": 300}}
    assert secrets.fill(config, WC) is False
    assert secrets.strip(config, WC) == config and store == {}


def test_a_value_the_store_refuses_stays_in_the_file(store, monkeypatch):
    def refuse(name, value):
        raise secrets.SecretStoreError("Credential Manager is locked")
    monkeypatch.setattr(secrets, "put", refuse)
    config = {"woocommerce": {"consumer_key": "ck_1", "consumer_secret": "cs_2"}}
    assert secrets.strip(config, WC) == config                     # never dropped
    assert secrets.fill(config, WC) is False                       # nothing moved either


def test_without_a_store_everything_stays_as_it_was(no_store):
    config = {"woocommerce": {"consumer_key": "ck_1", "consumer_secret": "cs_2"}}
    assert not secrets.available() and secrets.store_label() == "the settings file"
    assert secrets.fill(config, WC) is False
    assert secrets.strip(config, WC) == config
    assert secrets.get("woocommerce/consumer_key") == ""
    with pytest.raises(secrets.SecretStoreError):
        secrets.put("woocommerce/consumer_key", "x")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Credential Manager")
def test_the_windows_store_is_used_on_windows(monkeypatch):
    """Only which store is picked: no credential is written."""
    monkeypatch.delenv("FASTRACK_SECRETS")
    secrets._reset_for_tests()
    try:
        assert isinstance(secrets._backend(), secrets._WindowsCredentials)
        assert secrets.store_label() == "Windows Credential Manager"
    finally:
        secrets._reset_for_tests()
