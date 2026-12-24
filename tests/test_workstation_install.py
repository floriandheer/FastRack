"""Settings > Workstation Apps: the Install button per app."""
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))
import ui_settings_dialog as usd  # noqa: E402
import workstation_apps as wa  # noqa: E402

WINGET_APP = wa.App(name="Tool", why="test", install_method="winget", winget_id="Vendor.Tool", url="https://example.com")
MANUAL_APP = wa.App(name="Manual", why="test", url="https://example.com")


def _buttons(window, app, installed):
    dlg = usd.SettingsDialog.__new__(usd.SettingsDialog)
    dlg._wa, dlg.dialog = wa, window
    dlg._build_app_row(window, app, wa, installed)
    row = window.winfo_children()[-1]
    return {str(w.cget("text")): w for w in row.winfo_children() if hasattr(w, "invoke")}


@pytest.mark.parametrize("platform, app, installed, expected", [
    ("win32", WINGET_APP, False, {"Install", "Download"}),
    ("win32", WINGET_APP, True, {"Download"}),
    ("win32", MANUAL_APP, False, {"Download"}),
    ("darwin", WINGET_APP, False, {"Download"}),
])
def test_install_only_where_winget_can(tk_window, monkeypatch, platform, app, installed, expected):
    monkeypatch.setattr(sys, "platform", platform)
    assert set(_buttons(tk_window, app, installed)) == expected


@pytest.mark.parametrize("platform, brew, said", [("win32", "", "winget"), ("darwin", "tool", "brew"), ("darwin", "", "manual")])
def test_a_missing_app_says_how_it_comes_on_this_system(tk_window, monkeypatch, platform, brew, said):
    monkeypatch.setattr(sys, "platform", platform)
    _buttons(tk_window, replace(WINGET_APP, brew_id=brew), False)
    texts = [str(w.cget("text")) for w in tk_window.winfo_children()[-1].winfo_children()]
    assert f"missing ({said}) \u2014 test" in texts


def test_install_starts_winget_for_that_app(tk_window, monkeypatch):
    launched, shown = [], []
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "CREATE_NEW_CONSOLE", 16, raising=False)
    monkeypatch.setattr(subprocess, "Popen", lambda argv, **kw: launched.append((argv, kw)))
    monkeypatch.setattr(usd.messagebox, "showinfo", lambda title, *a, **k: shown.append(title))
    monkeypatch.setattr(usd.messagebox, "showwarning", lambda title, *a, **k: shown.append(title))
    monkeypatch.setattr(wa, "winget_available", lambda: True)
    install = _buttons(tk_window, WINGET_APP, False)["Install"]
    install.invoke()
    assert launched[0][0][:6] == ["cmd", "/k", "winget", "install", "--id", "Vendor.Tool"]
    assert launched[0][1]["creationflags"] == 16 and shown == ["Install Started"]

    monkeypatch.setattr(wa, "winget_available", lambda: False)
    install.invoke()
    assert len(launched) == 1 and shown[-1] == "winget unavailable"
