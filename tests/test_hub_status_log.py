"""The hub's status log (update_status) and the sidebar's Tools-height probe."""

import sys
import threading
import tkinter as tk
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))

from fastrack_hub_tk import ProfessionalPipelineGUI  # noqa: E402


class FakeRoot:
    """Records after() calls instead of running a Tk event loop."""

    def __init__(self):
        self.scheduled = []
        self.idle_updates = 0

    def after(self, ms, fn):
        self.scheduled.append((ms, fn))

    def update_idletasks(self):
        self.idle_updates += 1


def make_hub(window, with_text=True):
    hub = object.__new__(ProfessionalPipelineGUI)
    hub.root = FakeRoot()
    hub._status_lock = threading.Lock()
    hub._status_pending = []
    hub._status_flush_scheduled = False
    if with_text:
        hub.status_text = tk.Text(window)
    return hub


def log_lines(hub):
    return [line.split("] ", 1)[1] for line in hub.status_text.get("1.0", "end-1c").splitlines()]


def in_thread(fn):
    t = threading.Thread(target=fn)
    t.start()
    t.join()


def test_tk_thread_line_is_written_at_once(tk_window):
    hub = make_hub(tk_window)
    hub.update_status("hello", "success")
    assert log_lines(hub) == ["hello"]
    assert hub.root.idle_updates == 1
    assert hub.root.scheduled == []


def test_worker_lines_are_batched_into_one_flush(tk_window):
    hub = make_hub(tk_window)

    def worker():
        for i in range(50):
            hub.update_status(f"line {i}")

    in_thread(worker)
    # Nothing touched the widget from the worker; one flush is scheduled.
    assert log_lines(hub) == []
    assert len(hub.root.scheduled) == 1
    ms, flush = hub.root.scheduled[0]
    assert ms == ProfessionalPipelineGUI.STATUS_FLUSH_MS
    flush()
    assert log_lines(hub) == [f"line {i}" for i in range(50)]
    # The next worker line schedules a new flush.
    in_thread(lambda: hub.update_status("more"))
    assert len(hub.root.scheduled) == 2


def test_tk_thread_line_keeps_order_after_queued_worker_lines(tk_window):
    hub = make_hub(tk_window)
    in_thread(lambda: hub.update_status("from worker"))
    hub.update_status("from tk")
    assert log_lines(hub) == ["from worker", "from tk"]


def test_lines_before_the_status_bar_exists_are_kept(tk_window):
    hub = make_hub(tk_window, with_text=False)
    hub.update_status("early")
    hub.status_text = tk.Text(tk_window)
    hub.update_status("later")
    assert log_lines(hub) == ["early", "later"]


def test_log_is_trimmed_to_max_lines(tk_window, monkeypatch):
    monkeypatch.setattr(ProfessionalPipelineGUI, "STATUS_MAX_LINES", 10)
    hub = make_hub(tk_window)
    for i in range(600):
        hub.update_status(f"line {i}")
    lines = log_lines(hub)
    assert len(lines) <= 10 + 500
    assert lines[-1] == "line 599"
    assert lines == [f"line {i}" for i in range(600 - len(lines), 600)]


def test_min_tools_height_handles_asymmetric_pady(tk_window):
    """pack_info() gives pady as an int or a tuple; a tuple used to crash
    the probe (and with it the left panel's scroll sync)."""
    hub = object.__new__(ProfessionalPipelineGUI)
    page = tk.Frame(tk_window)
    hub._tools_page = {"frame": page, "tools": []}
    header = tk.Label(page, text="HEADER")
    header.pack(pady=(8, 2))
    rows = []
    for _ in range(5):
        row = tk.Frame(page, height=20)
        row.pack(pady=3)
        rows.append(row)
    tk_window.update_idletasks()
    expected = header.winfo_reqheight() + 8 + 2 + sum(
        r.winfo_reqheight() + 6 for r in rows[:ProfessionalPipelineGUI.MIN_VISIBLE_TOOLS])
    assert hub._min_tools_height() == expected
