"""The version FastRack shows is the newest one in the changelog."""

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

from ui_pipeline_categories import APP_VERSION  # noqa: E402


def test_app_version_is_the_newest_changelog_entry():
    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    newest = re.search(r"^## \[(.+?)\]", changelog, re.MULTILINE).group(1)
    assert APP_VERSION == newest, "raise APP_VERSION and the changelog together (see Version Numbering)"
