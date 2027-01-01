"""The address of the NAS: what somebody may fill in, and what is opened on each system. The buttons: test_qml_nas.py."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "modules")]

import shared_nas as nas


@pytest.mark.parametrize("text, want", [
    (r"\\BoxOne", ("BoxOne", "")), ("BoxOne", ("BoxOne", "")), (" 192.0.2.7 ", ("192.0.2.7", "")), ("//BoxOne/", ("BoxOne", "")),
    ("smb://boxone/My work", ("boxone", "My work")), (r"\\BoxOne\work\old", ("BoxOne", "work/old")), ("", ("", "")), (None, ("", ""))])
def test_an_address_in_any_way_of_writing_it(text, want):
    assert nas.split_address(text) == want


@pytest.mark.parametrize("text", ["-a", "two words", "http://boxone", r"D:\work", "a;b"])
def test_what_is_no_address(text):
    with pytest.raises(ValueError):
        nas.split_address(text)


def test_a_web_address():
    assert nas.web_address("boxone:5000") == "http://boxone:5000"
    assert nas.web_address("boxone:5001/") == "https://boxone:5001/"
    assert nas.web_address("https://example.com/x") == "https://example.com/x"
    assert nas.web_address("") == ""
    for wrong in ("file:///etc", "http://", "http://a b", "http://a:port"):
        with pytest.raises(ValueError):
            nas.web_address(wrong)


@pytest.mark.parametrize("system, there, text, want", [
    ("win32", "BoxOne", r"\\BoxOne", r"\\BoxOne"), ("win32", "BoxOne", r"\\BoxOne\work\old", r"\\BoxOne\work\old"),
    ("darwin", "BoxOne", r"\\BoxOne", "smb://BoxOne"), ("darwin", "BoxOne.local", r"\\BoxOne\My work", "smb://BoxOne.local/My%20work"),
    ("win32", "", "BoxOne", None)])
def test_the_folder_as_each_system_opens_it(monkeypatch, system, there, text, want):
    monkeypatch.setattr(nas.sys, "platform", system)
    monkeypatch.setattr(nas, "_answers", lambda host, port: (host, port) == (there, 445))
    assert nas.find_folder(text) == want


def test_the_web_interface(monkeypatch):
    up = {("192.0.2.7", 5001)}
    monkeypatch.setattr(nas, "_answers", lambda host, port: (host, port) in up)
    assert nas.find_web("192.0.2.7") == "https://192.0.2.7:5001/"
    up.add(("192.0.2.7", 5000))
    assert nas.find_web("192.0.2.7") == "http://192.0.2.7:5000/"
    assert nas.find_web("192.0.2.9") is None
    assert nas.find_web("", "https://example.com") == "https://example.com"
