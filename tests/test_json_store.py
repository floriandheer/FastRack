"""shared_json_store: settings and stores survive crashes, damage and locked files."""

import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

import shared_json_store as js  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_session(monkeypatch):
    """Each test starts a session with nothing protected."""
    monkeypatch.setattr(js, "_protected", set())


def corrupt_copies(path):
    return sorted(p.name for p in path.parent.iterdir() if ".corrupt-" in p.name)


def test_write_then_read_with_the_callers_formatting(tmp_path):
    path = tmp_path / "nested" / "settings.json"
    js.write_json(path, {"name": "Café ✓", "n": [1, 2]}, indent=4, ensure_ascii=False)
    assert js.read_json(path) == {"name": "Café ✓", "n": [1, 2]}
    assert '    "name": "Café ✓"' in path.read_text(encoding="utf-8")
    js.write_json(path, {"name": "Café"})
    assert path.read_text(encoding="utf-8") == '{"name": "Caf\\u00e9"}'   # json.dump's own defaults
    assert [p.name for p in path.parent.iterdir()] == ["settings.json"]   # no temporary files left


def test_a_failed_write_leaves_the_old_file_whole(tmp_path):
    path = tmp_path / "settings.json"
    js.write_json(path, {"keep": "me"})
    with pytest.raises(TypeError):
        js.write_json(path, {"half": "written", "then": object()})        # fails partway through dumping
    assert js.read_json(path) == {"keep": "me"}
    assert [p.name for p in tmp_path.iterdir()] == ["settings.json"]


def test_a_reader_holding_the_file_only_delays_the_write(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    js.write_json(path, {"v": 1})
    real, calls = os.replace, []

    def busy_twice(src, dst):
        calls.append(dst)
        if len(calls) <= 2:
            raise PermissionError(32, "being used by another process")
        real(src, dst)

    monkeypatch.setattr(js.os, "replace", busy_twice)
    monkeypatch.setattr(js.sys, "platform", "win32")
    monkeypatch.setattr(js, "_REPLACE_WAIT", 0)
    js.write_json(path, {"v": 2})
    assert len(calls) == 3 and js.read_json(path) == {"v": 2}


def test_missing_files_give_the_default_or_say_so(tmp_path):
    path = tmp_path / "none.json"
    assert js.read_json(path, default=dict) == {}
    shared = {"tags": {}}
    first = js.read_json(path, default=shared)
    first["tags"]["x"] = 1
    assert shared == {"tags": {}}                                          # defaults are copied
    with pytest.raises(FileNotFoundError):
        js.read_json(path)


@pytest.mark.parametrize("damage", [b'{"version": "1.0", "projec', b"", b"\xff\xfe\x00garbage"])
def test_a_damaged_file_is_kept_aside_and_replaced_by_the_default(tmp_path, damage):
    path = tmp_path / "project_database.json"
    path.write_bytes(damage)
    assert js.read_json(path, default=lambda: {"projects": []}) == {"projects": []}
    [kept] = corrupt_copies(path)
    assert (tmp_path / kept).read_bytes() == damage and not path.exists()
    js.write_json(path, {"projects": []})                                  # the next save starts afresh
    assert js.read_json(path) == {"projects": []}


def test_damaged_files_never_overwrite_an_earlier_kept_copy(tmp_path):
    path = tmp_path / "store.json"
    for n in range(3):
        path.write_text("not json %d" % n, encoding="utf-8")
        js.read_json(path, default=dict)
    assert len(corrupt_copies(path)) == 3


def test_without_a_default_a_damaged_file_raises_after_being_kept(tmp_path):
    path = tmp_path / "store.json"
    path.write_text("{oops", encoding="utf-8")
    with pytest.raises(js.CorruptJSON) as caught:
        js.read_json(path)
    assert caught.value.kept.exists() and isinstance(caught.value, ValueError)


def test_well_formed_json_of_the_wrong_shape_counts_as_damaged(tmp_path):
    path = tmp_path / "sandbox_tags.json"
    path.write_text('["not", "a", "store"]', encoding="utf-8")
    store = js.read_json(path, default={"tags": {}}, valid=lambda d: isinstance(d["tags"], dict))
    assert store == {"tags": {}} and len(corrupt_copies(path)) == 1


def test_an_unreadable_file_is_never_overwritten_in_that_session(tmp_path, monkeypatch):
    path = tmp_path / "rack_config.json"
    js.write_json(path, {"drives": {"work": "I:"}})
    real = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda self: (
        (_ for _ in ()).throw(PermissionError(13, "locked")) if self == path else real(self)))
    with pytest.raises(js.UnreadableJSON) as caught:
        js.read_json(path, default=dict)
    assert isinstance(caught.value, OSError)                               # existing `except OSError` see it
    with pytest.raises(js.UnreadableJSON, match="not replaced"):
        js.write_json(path, {"drives": {}})                                # the store's defaults
    monkeypatch.setattr(Path, "read_bytes", real)
    assert js.read_json(path) == {"drives": {"work": "I:"}}                # the real file is intact
    js.write_json(path, {"drives": {"work": "J:"}})                        # read fine now: writable again


def test_protected_files_can_be_written_once_they_are_gone(tmp_path):
    path = tmp_path / "x.json"
    path.write_text("{}", encoding="utf-8")
    js.protect(path, "test")
    with pytest.raises(js.UnreadableJSON):
        js.write_json(path, {})
    path.unlink()
    js.write_json(path, {"fresh": True})
    assert js.read_json(path) == {"fresh": True}


def test_a_byte_order_mark_from_a_windows_editor_is_fine(tmp_path):
    path = tmp_path / "edited.json"
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps({"ok": 1}).encode())
    assert js.read_json(path) == {"ok": 1}


def test_a_file_that_must_not_start_afresh_stays_put_and_raises(tmp_path):
    path = tmp_path / "processed_orders.json"
    path.write_text('{"1201": {"processed_at": "2026-', encoding="utf-8")
    with pytest.raises(js.CorruptJSON, match="left in place"):
        js.read_json(path, default=dict, set_aside=False)
    assert path.read_text(encoding="utf-8").startswith('{"1201"') and corrupt_copies(path) == []
    with pytest.raises(js.UnreadableJSON):
        js.write_json(path, {"1300": {}})                                  # not replaced by a new list
