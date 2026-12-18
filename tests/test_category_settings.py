"""Tests for per-category settings (category_settings.py, RackSettings
category getters/setters, and the category settings window)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

import category_settings as cs  # noqa: E402
from rack_settings import RackSettings  # noqa: E402


def _settings(tmp_path) -> RackSettings:
    return RackSettings(config_path=str(tmp_path / "rack_config.json"))


def test_photo_has_affinity_template_setting():
    keys = [f.key for f in cs.fields_for("PHOTO")]
    assert keys == ["affinity_template"]
    assert cs.has_settings("photo") and cs.has_settings("PHOTO")
    assert not cs.has_settings("AUDIO")


def test_category_setting_round_trip_and_default(tmp_path):
    s = _settings(tmp_path)
    default = s.default_affinity_template()
    assert default.endswith("FD_StandardInsta.af")
    assert s.get_affinity_template() == default

    custom = str(tmp_path / "MyTemplate.af")
    s.set_category_setting("photo", "affinity_template", custom)
    assert s.get_affinity_template() == custom
    saved = json.loads((tmp_path / "rack_config.json").read_text(encoding="utf-8"))
    assert saved["photo"]["affinity_template"] == custom
    # Reloaded from disk, still there.
    assert _settings(tmp_path).get_affinity_template() == custom

    s.set_category_setting("photo", "affinity_template", "")
    assert s.get_affinity_template() == default


def test_settings_window_saves_field(tmp_path, tk_window):
    from ui_category_settings import CategorySettingsDialog

    s = _settings(tmp_path)
    template = tmp_path / "Insta.af"
    template.write_bytes(b"x")
    dialog = CategorySettingsDialog(tk_window, s, "PHOTO", title="Photo", icon="")
    field = cs.fields_for("PHOTO")[0]

    assert dialog.effective_value(field) == s.default_affinity_template()
    dialog.vars["affinity_template"].set(str(template))
    assert dialog.status_labels["affinity_template"].cget("text") == "OK"
    dialog._save()
    assert dialog.result is True
    assert s.get_affinity_template() == str(template)


def test_affinity_template_lives_with_affinitys_pipeline_files(tmp_path):
    s = _settings(tmp_path)
    software, active = tmp_path / "Software", tmp_path / "Active"
    s.set_mapped_software_path(str(software))
    s.set_active_base(str(active))
    current = software / "Affinity" / "Templates" / "FD_StandardInsta.af"
    legacy = active / "_LIBRARY" / "Templates" / "Affinity" / "FD_StandardInsta.af"
    assert Path(s.default_affinity_template()) == current
    # Not moved yet on this machine: the old place still works
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"af")
    assert Path(s.default_affinity_template()) == legacy
    # Moved: the software folder wins
    current.parent.mkdir(parents=True)
    current.write_bytes(b"af")
    assert Path(s.get_affinity_template()) == current
