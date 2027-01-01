"""The jobs in the bar at the bottom of the hub: tools that run without a window (qml_hub/jobs.py, process.py, shared_job.py)."""
import os
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QMetaObject, Qt
from PySide6.QtTest import QTest

from test_qml_hub import ROOT, Program, clean, env, key, make, until  # noqa: F401 (fixtures)
from test_qml_hub_more import button, click, items


# ----- with real programs

@pytest.fixture
def bar(env, monkeypatch):
    """Jobs of its own, that really start programs."""
    from qml_hub import jobs, process
    monkeypatch.setattr(jobs, "Program", process.Program)
    said, windows = [], []
    monkeypatch.setattr(jobs.webbrowser, "open", lambda url: said.append(("browser", url)))
    bar = jobs.Jobs(lambda text, kind="info": said.append((kind, text)), lambda *a: windows.append(a))
    bar.said, bar.windows = said, windows
    yield bar
    for job in bar._all:
        if job.running:
            job.program.end(now=True)


def tool(tmp_path, name, text):
    """The command for a tool with this in it."""
    path = tmp_path / f"{name}.py"
    path.write_text(f"import os, subprocess, sys, time\nsys.path.insert(0, {str(ROOT / 'modules')!r})\nimport shared_job\n{text}", encoding="utf-8")
    return [sys.executable, str(path)]


def lines(job):
    return [r["line"] for r in job.log_.rows]


def test_a_tool_says_how_far_it_is_and_how_it_ended(bar, tmp_path):
    good = bar.start("good", "Sync", tool(tmp_path, "good", """
for i in range(4):
    shared_job.progress(i, 4)
    print("track", i, "\\x1b[32mgr\\u00fcn\\x1b[0m")
    time.sleep(0.12)
shared_job.result(shared_job.numbers(copied=4, unchanged=0, failed=0))
"""))
    seen = []
    good.changed.connect(lambda: seen.append((good.words, round(good.part_, 2))))
    bad = bar.start("bad", "Publish", tool(tmp_path, "bad", """
from shared_logging import setup_logging
log = setup_logging("x")
log.info("hello")
try:
    {}["key"]
except Exception:
    log.exception("It went wrong")
sys.exit(3)
"""), about="Site")
    told = bar.start("told", "Build", tool(tmp_path, "told", 'print("noise"); shared_job.problem("Install Node.js first"); sys.exit(1)'))
    odd = bar.start("odd", "Odd", tool(tmp_path, "odd", 'shared_job.result("2 copied, 1 failed", attention=True)'))
    gone = bar.start("gone", "Gone", [str(tmp_path / "no_such_program")])
    until(lambda: not any(j.running for j in (good, bad, told, odd)), 20000)
    assert (good.state_, good.words) == ("done", "4 copied") and lines(good) == [f"track {i} gr\u00fcn" for i in range(4)]
    assert ("1 of 4", 0.25) in seen and ("3 of 4", 0.75) in seen
    assert (bad.state_, bad.words) == ("failed", "It went wrong: KeyError: 'key'")
    assert [r["kind"] for r in bad.log_.rows][:2] == ["info", "error"] and bad.log_.rows[0]["line"] == "hello"
    assert (told.state_, told.words) == ("failed", "Install Node.js first")
    assert (odd.state_, odd.words) == ("attention", "2 copied, 1 failed")
    assert gone.state_ == "failed" and "could not start" in gone.words
    assert ("success", "Sync: 4 copied") in bar.said and ("error", "Build failed: Install Node.js first") in bar.said
    assert ("warning", "Odd: 2 copied, 1 failed") in bar.said


def test_a_server_opens_in_the_browser_and_stops_with_all_it_started(bar, tmp_path):
    alive = tmp_path / "alive"
    server = bar.start("s", "Dev Server", tool(tmp_path, "server", f"""
subprocess.Popen([sys.executable, "-c", '''import time
while True:
    open("{alive.as_posix()}", "w").close(); time.sleep(0.05)'''])
shared_job.address("http://localhost:5173/docs/")
time.sleep(60)
"""))
    until(lambda: server.address_ and alive.exists(), 20000)
    assert server.words == "localhost:5173/docs" and server not in bar.unfinished
    assert bar.start("s", "Dev Server", ["never started"]) is server        # it runs: that opens it again
    assert [t for k, t in bar.said if k == "browser"] == ["http://localhost:5173/docs/"] * 2
    bar.stop(server.id)
    until(lambda: not server.running)
    assert (server.state_, server.words, server.address_) == ("stopped", "Stopped", "")
    until(lambda: _gone(alive))


def _gone(path):
    """Nobody makes this file any more."""
    path.unlink(missing_ok=True)
    time.sleep(0.2)
    return not path.exists()


TIDY = """
shared_job.on_stop(seconds=20)
print("the input of a child is empty:", subprocess.run([sys.executable, "-c", "import sys; print(repr(sys.stdin.read()))"],
                                                       capture_output=True, text=True).stdout.strip())
try:
    for i in range(1000):
        shared_job.progress(i, 1000)
        time.sleep(0.02)
except shared_job.Stopped:
    open(sys.argv[1], "w").close()
    sys.exit(1)
"""


def test_a_tool_that_asks_for_time_ends_tidily(bar, tmp_path):
    one, two = tmp_path / "one", tmp_path / "two"
    job = bar.start("t", "Drive Sync", [*tool(tmp_path, "tidy", TIDY), str(one)])
    until(lambda: job.part_ > 0, 20000)
    assert lines(job) == ["the input of a child is empty: ''"] and bar.unfinished == [job]
    bar.stop(job.id)
    until(lambda: not job.running)
    assert job.state_ == "stopped" and job.words.startswith("Stopped at ") and job.words.endswith(" of 1000") and one.exists()
    # The same when FastRack closes: it waits for this one, and not for one that asked for nothing.
    job = bar.start("t", "Drive Sync", [*tool(tmp_path, "tidy", TIDY), str(two)])
    other = bar.start("o", "Build", tool(tmp_path, "other", "time.sleep(60)"))
    until(lambda: job.part_ > 0, 20000)
    began = time.monotonic()
    bar.finish()
    assert two.exists() and time.monotonic() - began < 10
    assert all(j.program._process.poll() is not None for j in (job, other))


def test_what_a_job_leaves_running_on_purpose_goes_on(bar, tmp_path):
    later = tmp_path / "later"
    job = bar.start("l", "Opens something", tool(tmp_path, "leaves", f"""
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(2.5); open('{later.as_posix()}', 'w').close()"], stdout=subprocess.DEVNULL)
"""))
    until(lambda: not job.running, 20000)
    assert job.state_ == "done" and not later.exists()
    until(later.exists)


def test_a_job_goes_on_in_a_window(bar, tmp_path):
    asked = []
    job = bar.start("w", "Publish", tool(tmp_path, "asks", 'shared_job.needs_window("the login is missing", "--settings")'), window=asked.append)
    until(lambda: asked, 20000)
    assert asked == [["--settings"]] and not bar.shown and ("warning", "Publish: the login is missing") in bar.said
    script = ROOT / "modules" / "PipelineScript_Audio_TraktorPlaylistSync.py"
    job = bar.start("o", "Drive Sync", tool(tmp_path, "opens", f"""
shared_job.open_tool({str(script)!r}, "a")
shared_job.open_tool({str(tmp_path / "asks.py")!r})
"""))
    until(lambda: not job.running, 20000)
    assert bar.windows == [(str(script), ["a"])]        # only FastRack's own


def test_outside_the_hub_a_tool_says_nothing_extra(tmp_path):
    import subprocess
    command = tool(tmp_path, "alone", 'shared_job.on_stop(); shared_job.progress(1, 2); shared_job.result("x"); print(shared_job.open_tool("y"))')
    environment = {k: v for k, v in os.environ.items() if k != "FASTRACK_JOB"}
    assert subprocess.run(command, capture_output=True, text=True, env=environment, stdin=subprocess.DEVNULL).stdout == "False\n"


# ----- in the hub

def chips(env):
    return [(j.name, j.state, j.text) for j in env.hub.jobs.shown]


@pytest.fixture
def one_click(env):
    """The first one-click tool of Audio: its row."""
    env.hub.select("AUDIO", False)
    index, row = next((i, t) for i, t in enumerate(env.hub.tools) if t["direct"])
    return type("Row", (), dict(index=index, name=row["name"], run=lambda *_: env.hub.runTool(index, False)))()


@pytest.fixture
def panel(env):
    panel = env.window.findChild(object, "jobPanel") or next(o for o in env.window.children() if o.objectName() == "jobPanel")
    yield panel
    panel.close()
    QTest.qWait(200)


def test_a_click_on_a_tool_shows_it_in_the_bar(env, one_click, panel, monkeypatch):
    from qml_hub import jobs, music_tools
    monkeypatch.setattr(jobs.Jobs, "STAYS", 300)
    monkeypatch.setattr(music_tools.MusicSync, "next_", classmethod(lambda _cls, _side: None))      # with a next step it would stay
    one_click.run()
    program = Program.started[0]
    assert program.env["FASTRACK_JOB"] == "1" and Path(program.command[0]).name.lower().startswith("python") and "pythonw" not in program.command[0].lower()
    program.say("2026-12-24 22:10:11,123 [INFO] copying", done=3, total=10, text="")
    assert chips(env) == [(one_click.name, "running", "3 of 10")]
    chip = items(env.window.contentItem(), lambda i: i.objectName() == "job")[0]
    click(env, chip)
    until(lambda: panel.property("opened"))
    texts = [i.property("text") for i in items(panel.property("contentItem"), lambda i: i.property("text"))]
    assert one_click.name in texts and "copying" in texts and "Stop" in texts
    click(env, chip)                        # again: it closes
    until(lambda: not panel.property("visible"))
    program.say(result="10 copied", attention=False)
    program.finish()
    assert chips(env) == [(one_click.name, "done", "10 copied")]
    assert env.hub.lastLine == f"{one_click.name}: 10 copied"
    until(lambda: not chips(env))           # by itself
    assert env.hub.jobs.count               # J still shows it


def test_a_failure_stays_until_you_take_it_away(env, one_click, panel, monkeypatch):
    from qml_hub import jobs
    monkeypatch.setattr(jobs.Jobs, "STAYS", 1)
    one_click.run()
    Program.started[0].say(problem="Connect the drive, then run it again")
    Program.started[0].finish(1)
    QTest.qWait(100)
    assert chips(env) == [(one_click.name, "failed", "Connect the drive, then run it again")]
    key(env, Qt.Key_J)
    until(lambda: panel.property("opened"))
    QTest.qWait(600)                        # "Run again" has just come in the place of "Stop": a click meant for that one does nothing
    key(env, Qt.Key_Return)                 # its green button
    assert len(Program.started) == 2 and chips(env) == [(one_click.name, "running", "")]     # in place of the one that failed
    key(env, Qt.Key_Right)
    texts = [b[1] for b in panel.property("buttons").toVariant()]
    assert texts == ["Copy output", "Open its window", "Stop"]
    key(env, Qt.Key_Right), key(env, Qt.Key_Right), key(env, Qt.Key_Return)
    assert chips(env) == [(one_click.name, "stopped", "Stopped")]
    key(env, Qt.Key_Escape)
    until(lambda: not panel.property("visible"))
    assert env.window.activeFocusItem() is not None


def test_the_cross_takes_it_away_and_the_square_stops(env, one_click):
    one_click.run()
    end = lambda: items(env.window.contentItem(), lambda i: i.objectName() == "jobEnd")[0]
    QTest.qWait(60)
    click(env, end())
    until(lambda: chips(env) == [(one_click.name, "stopped", "Stopped")])
    click(env, end())
    until(lambda: not chips(env))


def test_the_tools_of_a_website_run_in_the_bar(env, monkeypatch):
    """Dev Server and Build have no window; a right-click on Publish opens the one it has."""
    import subprocess
    import project_focus
    project = make(env, "WEB", "Acme", "Site")
    folder = Path(project["path"])
    dev = next(folder.glob("*Development"), folder / "02_Development")
    dev.mkdir(exist_ok=True)
    (dev / "package.json").write_text('{"scripts": {"docs:dev": "x", "docs:build": "y"}}')
    env.tracker.refresh_progress()
    actions = lambda: {a["command"][5:]: a for a in env.tracker.details.get("more", []) if a["command"].startswith("tool:")}
    until(lambda: "vitepress_dev" in actions())
    env.tracker.runAction(project["id"], "vitepress_dev")
    program = Program.started[0]
    assert program.command[-2:] == [str(ROOT / "modules" / "PipelineScript_Web_DevServer.py"), str(folder)]
    program.say(address="http://localhost:5173/")
    assert chips(env) == [("Dev Server", "running", "localhost:5173")]
    until(lambda: "running" in actions()["vitepress_dev"]["text"])
    assert button(env, "Open site")                 # the green button: it is up
    assert project_focus.activity_log().get(project["id"])["what"] == "Ran Dev Server"
    env.tracker.runAction(project["id"], "vitepress_build")
    assert Program.started[1].command[-1] == "--build"
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda command, *a, **k: started.append(command))
    QMetaObject.invokeMethod(button(env, "Publish"), "rightClicked")
    assert started[0][-3:] == [str(ROOT / "modules" / "PipelineScript_Web_PublishStatic.py"), str(folder), "--window"]
    env.tracker.runAction(project["id"], "publish_static")
    Program.started[2].say(window=["--settings"], why="where to upload it isn't filled in yet")
    Program.started[2].finish()
    assert started[1][-2:] == ["--window", "--settings"] and len(started) == 2
    assert [c[0] for c in chips(env)] == ["Dev Server", "Build"]


def test_closing_asks_while_a_job_runs(env, one_click):
    hub = env.hub
    assert hub.mayClose()
    one_click.run()
    env.answers.next = [1]
    assert not hub.mayClose()
    title, text = env.answers.asked[0]
    assert title == "Close FastRack?" and one_click.name in text
    env.answers.next = [0]
    assert hub.mayClose()
    Program.started[0].say(address="http://localhost:1/")       # a server just stops
    assert hub.mayClose()


def test_no_warnings_from_the_bar(env):
    assert env.warnings == []
