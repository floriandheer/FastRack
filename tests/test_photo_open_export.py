"""Open export: the first picture of _export goes to XnView MP, on Windows and on a Mac."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import PipelineScript_Photo_OpenExport as tool  # noqa: E402


@pytest.fixture
def run(monkeypatch, tmp_path):
    """run(platform, installed): the command it started and what it said."""
    export = tmp_path / "_Export"
    export.mkdir()
    for name in ("IMG_10.jpg", "IMG_2.jpg", "notes.txt"):
        (export / name).write_bytes(b"x")

    def go(platform, installed=True):
        ran, said = [], []
        monkeypatch.setattr(tool, "sys", SimpleNamespace(platform=platform, argv=["x", str(tmp_path)], exit=sys.exit))
        monkeypatch.setattr(tool, "setup_shared_logging", lambda *a: None)
        monkeypatch.setattr(tool, "show_message", lambda title, words, error=True: said.append(words))
        monkeypatch.setattr(tool, "resolve_exe_path", lambda app: "xnviewmp.exe" if installed else None)
        monkeypatch.setattr(tool.subprocess, "Popen", lambda command, **_k: ran.append(command))
        monkeypatch.setattr(tool.subprocess, "run", lambda command, **_k: ran.append(command) or SimpleNamespace(
            returncode=0 if installed else 1, stderr="Unable to find application named"))
        try:
            tool.main()
        except SystemExit:
            pass
        return ran, said
    go.first = str(export / "IMG_2.jpg")
    return go


def test_windows(run):
    assert run("win32") == ([["xnviewmp.exe", run.first]], [])


def test_mac(run):
    assert run("darwin") == ([["open", "-a", "XnViewMP", run.first]], [])


@pytest.mark.parametrize("platform", ("win32", "darwin"))
def test_not_installed(run, platform):
    _ran, said = run(platform, installed=False)
    assert len(said) == 1 and said[0].startswith("XnView MP was not found")
