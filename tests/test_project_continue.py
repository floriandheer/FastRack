"""Continue (project_continue.py) and which button is green (qml_hub/panel.py), without a window."""
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "modules")]

import project_workflow
from project_continue import is_work_file, newest_work_file
from qml_hub import panel

NOW = 1_800_000_000


def put(root, name, age, now=NOW):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    os.utime(path, (now - age, now - age))
    return str(path)


def test_the_file_saved_last_wins(tmp_path):
    put(tmp_path, "02_Production/logo_v1.blend", 500)
    newest = put(tmp_path, "02_Production/Houdini/deep/er/sim.hipnc", 100)
    put(tmp_path, "notes.txt", 1)
    put(tmp_path, "02_Production/render.png", 1)
    assert newest_work_file(tmp_path, now=NOW) == newest


@pytest.mark.parametrize("name", [
    "03_Outgoing/final.blend", "00_Incoming/client.psd", "Song Project/Backup/Song [2026-01-01].als", "_Renders/Final/a.aep",
    "02_Production/backup/sim_bak3.hip", "02_Production/sim_bak3.hip", "_LIBRARY/Pipeline/setup.blend", "Production/Exports/x.toe",
    "node_modules/a/b.psd", "~scene.blend", "scene.blend1", "scene-autosave.kra", "scene_autosave.blend"])
def test_backups_and_deliveries_are_not_work(tmp_path, name):
    work = put(tmp_path, "02_Production/work.blend", 900)
    put(tmp_path, name, 10)
    assert newest_work_file(tmp_path, now=NOW) == work


def test_a_wrong_clock_a_missing_folder_and_a_huge_one(tmp_path):
    work = put(tmp_path, "a.als", 900)
    put(tmp_path, "z.als", -90 * 86400)
    assert newest_work_file(tmp_path, now=NOW) == work
    assert newest_work_file(tmp_path / "gone") == newest_work_file("") == newest_work_file(None) == ""
    for i in range(30):
        put(tmp_path, f"many/{i}.txt", 1)
    put(tmp_path, "many/deep/new.als", 1)
    assert newest_work_file(tmp_path, max_entries=10, now=NOW) == work
    assert is_work_file("Set.ALS") and not is_work_file(".als")


# ----- the green button

def step(action, state=project_workflow.NEXT):
    return project_workflow.StepState("s", "Do it", "", action, "", state, "")


def green(kind, *steps, tools=(), website="", work="", status="active", server=None):
    data = SimpleNamespace(work_file=work, website=website, actions=[("X", t, None, {}) for t in tools])
    row = panel.green({"project_type": kind, "status": status}, project_workflow.WorkflowState(list(steps)), data, server)
    return row["command"], row["text"]


def test_the_green_button():
    done, ticks, folder, tool = step("confirm", project_workflow.DONE), step("confirm"), step("open_folder"), step("some_tool")
    vfx, web = "Visual-Visual Effects", "Web"
    assert green(vfx, tool, work="/a/b.blend") == ("nextStep", "Do it")
    assert green(vfx, step("invoice")) == ("nextStep", "Do it\u2026")
    assert green(vfx, ticks, work="/a/b.blend") == green(vfx, folder, work="/a/b.blend") == ("continue", "Continue b.blend")
    assert green(vfx, ticks) == green(vfx) == ("open", "Open folder")
    assert green(vfx, done, work="/a/b.blend") == ("archive", "Archive\u2026")
    assert green(vfx, done, status="archived") == ("open", "Open folder")
    # A website: never Publish, and one that is finished is still worked on.
    both = ("publish_static", "vitepress_dev")
    assert green(web, ticks, tools=both) == green(web, done, tools=both) == ("tool:vitepress_dev", "Dev Server")
    assert green(web, tools=both, server=SimpleNamespace(address_="http://x")) == ("tool:vitepress_dev", "Open site")
    assert green(web, tools=both, server=SimpleNamespace(address_=""))[1] == "Dev Server is starting"
    assert green(web, ticks, tools=("publish_static",), website="https://x.be") == ("website", "Open website")
    assert green(web, ticks, tools=("publish_static",)) == ("open", "Open folder")
    assert panel.green({"project_type": web}, None, None) is None       # its folder is being read
