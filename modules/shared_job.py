"""How a tool that runs without a window tells the bar at the bottom of FastRack how it goes (qml_hub/jobs.py).

FastRack starts such a tool with FASTRACK_JOB=1 and reads what it prints: the lines made here are for the bar, the rest is the job's
output. Started in another way, from a terminal for example, `active` is False and these functions do nothing.

    shared_job.progress(3, 10)                          "3 of 10", and a line that grows
    shared_job.result("3 playlists synced, 1 skipped")  how it ended: one line with the numbers
    shared_job.problem("Connect the drive, then run it again")      why it failed and what to do; it still ends with an exit code
"""
import json
import os
import re
import sys
import tempfile
import threading
import time

MARK = "\x1e"           # "record separator": no program prints it by itself
active = os.environ.pop("FASTRACK_JOB", "") == "1"      # taken out: what the tool starts is not a job
ORDER = "--order"
stopping = threading.Event()                            # Stop was pressed, for a tool that called on_stop()

COLOURS = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")

_lock, _last, _raises = threading.Lock(), 0.0, False
if active:
    # The hub's orders come in here. What the tool starts gets an empty input: a program that starts with a pipe that is being
    # read waits for that, on Windows.
    _orders, _nothing = os.dup(0), os.open(os.devnull, os.O_RDONLY)
    os.dup2(_nothing, 0)
    os.close(_nothing)


class Stopped(Exception):
    """Stop was pressed: end tidily. See progress()."""


def numbers(**counts):
    """The numbers in one line, without the zeros: numbers(copied=12, unchanged=2148, failed=0) is "12 copied, 2148 unchanged"."""
    return ", ".join(f"{n} {what}" for what, n in counts.items() if n) or "nothing to do"


def many(n, what):
    """many(1, "file") is "1 file", many(3, "file") is "3 files"."""
    return f"{n} {what}" + ("" if n == 1 else "s")


def size(count):
    """1234567 as "1.2 MB"."""
    for unit in ("bytes", "KB", "MB"):
        if count < 1000:
            break
        count /= 1000
    else:
        unit = "GB"
    return f"{count:.0f} {unit}" if unit == "bytes" or count >= 100 else f"{count:.1f} {unit}"


def plain(line):
    """What a program prints, without its codes for colours."""
    return COLOURS.sub("", line)


def _tell(**facts):
    if active:
        with _lock:
            sys.stdout.write(MARK + json.dumps(facts) + "\n")
            sys.stdout.flush()


def progress(done, total=0, text=""):
    """How far it is. Without a total the line only moves. text: what to say instead of "3 of 10".

    In a tool that called on_stop() without a function, this raises Stopped once Stop was pressed."""
    global _last
    if _raises and stopping.is_set():
        raise Stopped
    if active and (time.monotonic() - _last > 0.1 or done == total):        # a line per file would only keep both busy
        _last = time.monotonic()
        _tell(done=done, total=total, text=text)


def result(text, attention=False):
    """How it ended. It leaves the bar by itself, except when it asks for attention: something was left out or went wrong."""
    _tell(result=text, attention=attention)


def problem(text):
    """Why it failed and what to do about it."""
    _tell(problem=text)


def address(url):
    """Where the server that runs here is. FastRack opens it in the browser, now and each time the tool is started again."""
    _tell(address=url)


def needs_window(why, *args):
    """It can't go on by itself: FastRack opens the tool's own window, with these arguments. The tool ends after this."""
    _tell(window=list(args), why=why)


def open_tool(script, *args):
    """Opens another tool of FastRack, to go on in. What a job starts itself ends with it, so the hub does this. False outside a job."""
    _tell(open=str(script), args=list(args))
    return active


def write_order(**what):
    """What was chosen on a tool's page in FastRack (qml_hub/frames.py), in a file: a list of files can be too long for a command line.
    Returns the arguments for the tool."""
    with tempfile.NamedTemporaryFile("w", suffix=".json", prefix="fastrack-order-", delete=False, encoding="utf-8") as file:
        json.dump(what, file)
    return [ORDER, file.name]


def order():
    """The tool's side of write_order(): what was chosen, or None when it was started in another way. Only the first time."""
    if ORDER not in sys.argv[:-1]:
        return None
    at = sys.argv.index(ORDER)
    path = sys.argv[at + 1]
    del sys.argv[at:at + 2]
    with open(path, encoding="utf-8") as file:
        what = json.load(file)
    os.remove(path)
    return what


def on_stop(fn=None, seconds=6):
    """Stop was pressed or FastRack closes: sets `stopping`, and calls fn() on a thread of its own. The tool then has this many seconds
    to end tidily. Without fn, the next progress() raises Stopped. A tool that doesn't call this is ended at once."""
    global _raises
    if not active:
        return
    _raises = fn is None
    _tell(tidy=seconds)

    def wait():
        os.read(_orders, 100)       # nothing comes when FastRack is gone: then too
        stopping.set()
        if fn:
            fn()
    threading.Thread(target=wait, name="job-stop", daemon=True).start()
