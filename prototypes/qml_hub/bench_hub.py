"""Time the real QML hub on a copy of the profile, like bench.py times the prototype. Run it alone, on an unlocked screen.

--grab also works on a locked screen: it times the work plus one off-screen render (with its copy back), not the display.
"""
import os
import sys
import time
from statistics import median

os.environ["QSG_RENDER_LOOP"] = "basic"
from pathlib import Path  # noqa: E402
start = time.perf_counter()
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "modules"), str(ROOT / "tests")]
from qml_hub.snapshot import use_snapshot  # noqa: E402
copy = use_snapshot()
from qml_business_demo import seed  # noqa: E402
import fastrack_hub_qml  # noqa: E402

seed(copy / "books")
app, engine, window, hub = fastrack_hub_qml.create(live=False)

from PySide6.QtCore import QCoreApplication, QEventLoop  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

clock = time.perf_counter
frame = {"synced": True, "shown": None}


def synced():       # the frame being drawn has the change
    frame["synced"] = True


def swapped():
    if frame["synced"] and frame["shown"] is None:
        frame["shown"] = clock()


window.afterSynchronizing.connect(synced)
window.frameSwapped.connect(swapped)


def timed(action):
    """(ms the action blocked the UI, ms until its frame was shown)"""
    if "--grab" in sys.argv:
        begin = clock()
        action()
        QCoreApplication.processEvents()
        blocked = clock()
        window.grabWindow()
        return 1000 * (blocked - begin), 1000 * (clock() - begin)
    frame.update(synced=False, shown=None)
    begin = clock()
    action()
    blocked = clock()
    window.update()
    while frame["shown"] is None:
        QCoreApplication.processEvents(QEventLoop.AllEvents, 5)
        if clock() - begin > 3:
            sys.exit("No frame within 3 s: is the window visible?")
    return 1000 * (blocked - begin), 1000 * (frame["shown"] - begin)


def show(label, samples):
    shown = [s[1] for s in samples]
    print(f"{label:34} first {shown[0]:6.1f}   median {median(shown[1:]):6.1f}   max {max(shown[1:]):6.1f}"
          f"   (UI blocked {median(s[0] for s in samples[1:]):5.1f}) ms")


timed(lambda: None)
print(f"start to first frame {1000 * (clock() - start):.0f} ms")
window.showFullScreen()
QTest.qWait(1200)
print(f"{window.width()}x{window.height()} at {window.screen().refreshRate():.0f} Hz, "
      f"{len(hub.tracker.db.get_all_projects())} projects")

show("nothing (floor)", [timed(lambda: None) for _ in range(20)])
cats = hub._keys
results = {c: [] for c in cats}
for _ in range(6):
    for c in cats:
        results[c].append(timed(lambda: hub.select(c, False)))
        QTest.qWait(80)
for c, samples in results.items():
    show(f"switch {c}", samples)

hub.select("OVERVIEW", False)
QTest.qWait(300)
samples = []
for _ in range(8):
    samples.append(timed(hub.overview.refresh))
    QTest.qWait(100)
show("Overview refresh", samples)

hub.select("BUSINESS", False)
manager = hub.business.invoice_manager
for section in manager.sections:
    manager.navigate(section)
    QTest.qWait(60)
for section in manager.sections:
    samples = []
    for _ in range(4):
        manager.navigate("companies" if section != "companies" else "dashboard")
        QTest.qWait(60)
        samples.append(timed(lambda: manager.navigate(section)))
    show(f"Business: {section}", samples)

if "--grab" in sys.argv:
    os._exit(0)         # a locked screen holds back a resized window's frames
window.showNormal()
for c in ("OVERVIEW", "PHYSICAL", "BUSINESS"):
    hub.select(c, False)
    window.setGeometry(40, 40, 1300, 850)
    QTest.qWait(400)
    show(f"resize step, {c}", [timed(lambda: window.setWidth(w)) for w in range(1300, 1600, 10)])
os._exit(0)
