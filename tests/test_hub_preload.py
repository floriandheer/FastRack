"""The hub's background preload: it builds panels in small slices right after
startup, so keyboard navigation never waits on a whole panel being built.
Runs without a Tk event loop: after() calls are recorded and stepped by hand."""

import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))

from fastrack_hub_tk import ProfessionalPipelineGUI  # noqa: E402


class FakeRoot:
    def __init__(self):
        self.scheduled = []

    def after(self, ms, fn):
        self.scheduled.append((ms, fn))

    def update_idletasks(self):
        pass


def make_hub(jobs):
    hub = object.__new__(ProfessionalPipelineGUI)
    hub.root = FakeRoot()
    hub._preload_job = None
    hub._preload_failed = set()
    hub._last_input = 0.0
    hub._preload_jobs = lambda: jobs
    hub.finished = []
    hub.built = set()

    def finish(label, result):
        hub.finished.append((label, result))
        hub.built.add(label[0])     # what the real finish does: the item now exists
    hub._finish_preload = finish
    return hub


def step(hub):
    """Run the next scheduled preload step; False when nothing is scheduled."""
    if not hub.root.scheduled:
        return False
    _ms, fn = hub.root.scheduled.pop(0)
    fn()
    return True


def builder(log, name, slices):
    def gen():
        for i in range(slices):
            log.append(f"{name}{i}")
            yield
        return name.upper()
    return gen


def test_one_slice_per_step_then_the_next_job():
    log, jobs = [], []
    hub = make_hub(jobs)
    jobs += [(("a",), lambda: "a" in hub.built, builder(log, "a", 3)),
             (("b",), lambda: "b" in hub.built, builder(log, "b", 2))]
    hub._preload_step()
    assert log == ["a0"]
    step(hub)
    assert log == ["a0", "a1"]
    while step(hub):
        pass
    assert log == ["a0", "a1", "a2", "b0", "b1"]
    assert hub.finished == [(("a",), "A"), (("b",), "B")]


def test_a_job_that_is_already_done_is_skipped():
    log = []
    hub = make_hub([(("a",), lambda: True, builder(log, "a", 2)),
                    (("b",), lambda: False, builder(log, "b", 1))])
    hub._preload_step()
    assert log == ["b0"]


def test_a_failing_job_is_not_retried():
    calls = []

    def broken():
        calls.append(1)
        raise RuntimeError("boom")
        yield

    hub = make_hub([(("x",), lambda: False, broken)])
    hub._preload_step()
    while step(hub):
        pass
    assert calls == [1] and ("x",) in hub._preload_failed and hub.finished == []


def test_showing_a_half_built_item_finishes_it_at_once():
    log = []
    hub = make_hub([(("a",), lambda: False, builder(log, "a", 4))])
    hub._preload_step()                      # one slice done
    hub._finish_pending_preload(("a",))      # the user selects it now
    assert log == ["a0", "a1", "a2", "a3"]
    assert hub.finished == [(("a",), "A")] and hub._preload_job is None


def test_finishing_another_item_leaves_the_running_job_alone():
    log = []
    hub = make_hub([(("a",), lambda: False, builder(log, "a", 3))])
    hub._preload_step()
    hub._finish_pending_preload(("b",))
    assert log == ["a0"] and hub._preload_job is not None


def test_a_quiet_job_waits_for_a_pause_in_input():
    log = []
    hub = make_hub([(("business",), lambda: False, builder(log, "biz", 1))])
    hub._last_input = time.monotonic()       # a key was just pressed
    hub._preload_step()
    assert log == []
    ms, _fn = hub.root.scheduled[0]
    assert ms >= hub.QUIET_MS - 50
    hub._last_input = time.monotonic() - 10  # quiet for a while
    step(hub)
    assert log == ["biz0"]


def test_a_tools_page_closed_part_way_destroys_its_frame():
    destroyed = []

    class FakeFrame:
        def __init__(self, *a, **k):
            pass

        def destroy(self):
            destroyed.append(1)

    import fastrack_hub_tk
    hub = object.__new__(ProfessionalPipelineGUI)
    hub.tools_container = None
    hub.tool_buttons = ["visible"]

    def fill(parent, keys):
        for i in range(3):
            hub.tool_buttons.append(i)
            yield

    hub._fill_tools_page_steps = fill
    orig = fastrack_hub_tk.tk.Frame
    fastrack_hub_tk.tk.Frame = FakeFrame
    try:
        gen = hub._tools_page_builder(["VISUAL"])
        next(gen)
        assert hub.tool_buttons == ["visible"]      # rows went into the page, not the shown list
        gen.close()
        assert destroyed == [1]
        page = ProfessionalPipelineGUI._run_to_end(hub._tools_page_builder(["VISUAL"]))
        assert page["tools"] == [0, 1, 2] and destroyed == [1]
    finally:
        fastrack_hub_tk.tk.Frame = orig


def test_opening_the_incoming_scanner_does_not_import_invoice2data():
    code = ("import sys; sys.path[:0] = [r'%s', r'%s']\n"
            "import invoice_manager.incoming_scanner as s\n"
            "print('invoice2data' in sys.modules, 'dateparser' in sys.modules)"
            % (REPO_ROOT, REPO_ROOT / "modules"))
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert out.stdout.split() == ["False", "False"], out.stderr
