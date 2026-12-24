"""The tests that work in a window, once more on the windows of the QML hub (FASTRACK_QT, see conftest.py): the tools, Settings
and the invoice windows have to do the same there. Each file runs in a process of its own."""
import concurrent.futures
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
HERE = Path(__file__).resolve().parent
# About the Tk hub's own windows, or about how Tk draws: they go when that hub goes.
OLD_HUB = {"test_color_button", "test_data_map", "test_header_alignment", "test_hub_status_log", "test_mode_lock", "test_physical_kinds",
           "test_project_context", "test_project_explorer_grid", "test_project_overview", "test_project_workflow", "test_sandbox_notes",
           "test_wheel_scroll"}
FILES = sorted(p.stem for p in HERE.glob("test_*.py") if not p.stem.startswith("test_qml_") and p.stem not in OLD_HUB
               and re.search(r"\btk_window\b", p.read_text(encoding="utf-8")))


def again(name):
    env = dict(os.environ, FASTRACK_QT="1", QT_QPA_PLATFORM="offscreen", QT_QPA_FONTDIR="C:/Windows/Fonts", PYTHONIOENCODING="utf-8")
    for own in ("FASTRACK_APPDATA", "FASTRACK_PIPELINE_LAYOUT", "FASTRACK_INVOICE_DB", "FASTRACK_DRAFTS_DIR"):
        env.pop(own, None)          # its conftest.py makes its own
    return subprocess.run([sys.executable, "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short", f"{name}.py"], cwd=HERE,
                          env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


@pytest.fixture(scope="module")
def runs(request):
    begun = {}
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        def begin(name):
            if name not in begun:
                begun[name] = pool.submit(again, name)
            return begun[name]
        if sum(i.path == request.path for i in request.session.items) > 1:
            for name in FILES:
                begin(name)
        yield lambda name: begin(name).result()


@pytest.mark.parametrize("name", FILES)
def test_does_the_same_on_qt(runs, name):
    done = runs(name)
    assert done.returncode == 0, done.stdout[-5000:] + done.stderr[-2000:]
    assert re.search(r"\d+ passed", done.stdout), done.stdout[-500:]
