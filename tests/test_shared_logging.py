"""Old daily logs are removed; everything else in the folder stays."""

import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import shared_logging  # noqa: E402


def test_only_daily_logs_past_the_limit_are_removed(tmp_path):
    def name(days):
        return f"pipeline_{date.today() - timedelta(days=days)}.log"

    kept = {name(0), name(89), name(90), "startup_launcher.log", "notes_2020-01-01.txt",
            "pipeline_2020-13-45.log"}
    for each in kept | {name(91), "web_devserver_2020-01-01.log"}:
        (tmp_path / each).write_text("x", encoding="utf-8")
    assert shared_logging.prune_logs(str(tmp_path)) == 2
    assert {p.name for p in tmp_path.iterdir()} == kept


def test_a_missing_log_folder_is_fine(tmp_path):
    assert shared_logging.prune_logs(str(tmp_path / "none")) == 0
