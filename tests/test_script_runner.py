"""ScriptRunner.run_script: a tool's output reaches the hub without ever stalling the tool."""

import sys
import threading
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

from ui_script_runner import ScriptRunner  # noqa: E402


def run(tmp_path, source, timeout=30):
    """Run `source` as a tool; return the (message, level) pairs once it reports finishing."""
    script = tmp_path / "tool.py"
    script.write_text(source, encoding="utf-8")
    lines, finished = [], threading.Event()

    def callback(message, level):
        lines.append((message, level))
        if message.startswith(("✓ Completed", "✗ Failed")):
            finished.set()

    assert ScriptRunner.run_script(str(script), callback=callback)
    assert finished.wait(timeout), f"the tool never finished; the hub saw {lines[-3:]}"
    return lines


def test_a_tool_writing_a_lot_to_stderr_keeps_running(tmp_path):
    # Like a Tk tool whose callback keeps raising: tracebacks pile up on
    # stderr while the window stays open. ~150 KB is far more than a pipe holds.
    lines = run(tmp_path, (
        "import sys\n"
        "for i in range(2000):\n"
        "    sys.stderr.write('Traceback (most recent call last): ValueError boom %d\\n' % i)\n"
        "print('tool finished normally', flush=True)\n"
    ))
    assert ("tool finished normally", "info") in lines
    assert sum(level == "error" for _, level in lines) == 2000  # every traceback line, no failure line
    assert lines[-1][1] == "success"


def test_text_outside_the_windows_code_page_comes_through(tmp_path):
    # U+1F3B5 encodes with a 0x8F byte, which cp1252 cannot decode.
    lines = run(tmp_path, "print('Synced 🎵 ✓ Ⅻ playlists')\n")
    assert ("Synced 🎵 ✓ Ⅻ playlists", "info") in lines
    assert lines[-1][1] == "success"


def test_warnings_are_left_out_and_errors_reported(tmp_path):
    lines = run(tmp_path, (
        "import sys, warnings\n"
        "warnings.warn('old api', DeprecationWarning, stacklevel=1)\n"
        "sys.stderr.write('real problem\\n')\n"
        "sys.exit(3)\n"
    ))
    messages = [m for m, _ in lines]
    assert not any("DeprecationWarning" in m or "old api" in m for m in messages)
    assert ("real problem", "error") in lines
    assert lines[-1] == ("✗ Failed (exit code 3): tool.py", "error")
