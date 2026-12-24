"""Shared test fixtures."""

import atexit
import gc
import os
import shutil
import site
import sys
import tempfile
from pathlib import Path

# Never read or write the user's real profile (%LOCALAPPDATA%\PipelineManager:
# settings, project database, project activity, logs). Set before any module
# is imported, since several work out their paths at import time.
_profile = Path(tempfile.mkdtemp(prefix="fastrack_profile_"))
os.environ["FASTRACK_APPDATA"] = str(_profile)
# Nor the real credential store (Windows Credential Manager / the Keychain):
# passwords saved by a test stay in that test process's memory.
os.environ["FASTRACK_SECRETS"] = "memory"

# Never read (or write) the user's real pipeline layout from a test: point it
# at an empty folder of the run's own, so every test sees the shipped layout.
_layout = Path(tempfile.mkdtemp(prefix="fastrack_layout_"))
os.environ["FASTRACK_PIPELINE_LAYOUT"] = str(_layout / "pipeline_layout.json")
# Nor the real invoice registry or saved invoice drafts (project_context).
_scratch = Path(tempfile.mkdtemp(prefix="fastrack_context_"))
os.environ["FASTRACK_INVOICE_DB"] = str(_scratch / "invoices.sqlite")
os.environ["FASTRACK_DRAFTS_DIR"] = str(_scratch / "invoice_drafts")

# Nor the real home folder: on a Mac the projects are in it (~/_work), and FastRack goes there when a test gives it a work
# folder that isn't a path on a Mac. What pip installed for this user stays where it is.
_home = Path(tempfile.mkdtemp(prefix="fastrack_home_"))
os.environ.setdefault("PYTHONUSERBASE", site.getuserbase())
os.environ["HOME"] = os.environ["USERPROFILE"] = str(_home)

# The run's own folders go when it ends, so they don't pile up in %TEMP%.
for _folder in (_profile, _layout, _scratch, _home):
    atexit.register(shutil.rmtree, _folder, ignore_errors=True)

if os.environ.get("FASTRACK_QT"):       # the same tests on the windows of the QML hub: from here on tkinter means tkqt.py
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))
    from qml_hub import tool
    tool.begin()

import tkinter as tk

import pytest


@pytest.fixture(scope="session")
def _tk_session_root():
    """One hidden Tk interpreter for the whole run. Creating and destroying many Tk() roots in one process
    makes Tk fail intermittently ("invalid command name tcl_findLibrary"), so window tests share this one."""
    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def tk_window(_tk_session_root):
    """A fresh hidden window (Toplevel) on the shared root, removed after the test."""
    window = tk.Toplevel(_tk_session_root)
    window.withdraw()
    yield window
    window.destroy()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item):
    """What a window leaves behind (fonts, pictures) goes right after its test. Python does that at any later moment otherwise,
    also in a thread of another test, where each of them waits a second for a main loop that a test doesn't have."""
    yield
    if "tk_window" in getattr(item, "fixturenames", ()):
        gc.collect()
