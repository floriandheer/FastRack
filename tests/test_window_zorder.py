"""The borderless-fullscreen hub must not be pushed to the bottom of the z-order.

Windows hides the taskbar by putting it right beneath the active fullscreen window; sinking the hub (which happened on
every <FocusIn>, so every time keyboard navigation moved focus) let the taskbar show over it again.
"""

import ctypes
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

import shared_window_zorder as z  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows z-order")


class FakeUser32:
    def __init__(self):
        self.moves = []

    def GetParent(self, _id):
        return 1234

    def SetWindowPos(self, hwnd, insert_after, *rest):
        self.moves.append((hwnd, insert_after))
        return 1

    def SetForegroundWindow(self, _hwnd):
        return 1


class FakeRoot:
    def __init__(self, fullscreen):
        self.fullscreen = fullscreen
        self.bindings = {}

    def attributes(self, name):
        assert name == "-fullscreen"
        return self.fullscreen

    def winfo_id(self):
        return 1

    def after(self, _ms, func):
        func()

    def bind(self, sequence, func, add=None):
        self.bindings.setdefault(sequence, []).append(func)

    def lift(self):
        pass


@pytest.fixture
def user32(monkeypatch):
    fake = FakeUser32()
    monkeypatch.setattr(ctypes.windll, "user32", fake)
    return fake


@pytest.mark.parametrize("fullscreen", [True, False])
def test_the_hub_is_never_sunk_so_the_taskbar_stays_hidden(user32, fullscreen):
    root = FakeRoot(fullscreen)
    z.install_keep_on_bottom(root)
    for handler in root.bindings["<FocusIn>"] * 3:         # keyboard navigation moving focus around
        handler()
    z.on_fullscreen_changed(root)
    assert (1234, z._HWND_BOTTOM) not in user32.moves
