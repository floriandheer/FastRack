"""The test run never touches the real profile (%LOCALAPPDATA%\\PipelineManager)."""

import os
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

import shared_appdata  # noqa: E402


def test_the_suite_runs_against_a_profile_of_its_own():
    profile = shared_appdata.get_appdata_path()
    assert profile == Path(os.environ["FASTRACK_APPDATA"])
    assert "PipelineManager" not in profile.parts


def test_every_profile_file_lands_in_the_test_profile():
    import project_focus
    import rack_settings
    import shared_logging
    profile = shared_appdata.get_appdata_path()
    assert project_focus.activity_path().parent == profile
    assert rack_settings.RackSettings().config_path.parent == profile
    assert Path(shared_logging.LOG_DIR).parent == profile


def test_a_macs_own_work_folder_is_out_of_reach(monkeypatch):
    """There FastRack goes to ~/_work, with the real projects, when a test gives it a work folder that isn't a path on a Mac."""
    import rack_settings
    monkeypatch.setattr(sys, "platform", "darwin")
    for folder in (rack_settings._default_active_base(), rack_settings._default_archive_base()):
        assert Path(tempfile.gettempdir()) in Path(folder).parents


def test_the_override_wins_on_every_platform(monkeypatch, tmp_path):
    monkeypatch.setenv("FASTRACK_APPDATA", str(tmp_path))
    for platform in ("win32", "darwin", "linux"):
        monkeypatch.setattr(sys, "platform", platform)
        assert shared_appdata.get_appdata_path() == tmp_path


def test_without_the_override_the_platform_folder_is_used(monkeypatch, tmp_path):
    monkeypatch.delenv("FASTRACK_APPDATA")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    assert shared_appdata.get_appdata_path() == tmp_path / "AppData" / "Local" / "PipelineManager"
