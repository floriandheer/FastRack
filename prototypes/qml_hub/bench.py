"""Time the prototype: from an action until its frame is on screen, waiting for the display's refresh included.

Uses Qt's single-threaded render loop: with the threaded one (what the app itself uses), Python callbacks on the
render thread deadlock against a UI thread that holds the GIL.
"""
import os
import sys
import time
from statistics import median

os.environ["QSG_RENDER_LOOP"] = "basic"
start = time.perf_counter()
import main  # noqa: E402

app, engine, window, backend = main.create()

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
      f"{len(backend.db.data['projects'])} projects, {len(backend._rows.rows)} rows on the board")

show("nothing (floor)", [timed(lambda: None) for _ in range(20)])
for grid in (True, False):
    window.setProperty("gridView", grid)
    cats = ("OVERVIEW", "VISUAL", "REALTIME", "AUDIO", "PHYSICAL", "PHOTO", "WEB")
    results = {c: [] for c in cats}
    for _ in range(6):
        for c in cats:
            results[c].append(timed(lambda: backend.setCategory(c)))
            QTest.qWait(120)
    for c, samples in results.items():
        show(f"switch {c} ({'grid' if grid else 'list'})", samples)

backend.setCategory("OVERVIEW")
QTest.qWait(300)
samples = []
for _ in range(10):
    samples.append(timed(lambda: backend.refreshBoard(force=True)))
    QTest.qWait(100)
show("Overview rebuilt in full", samples)

window.showNormal()
window.setProperty("gridView", True)
for c in ("OVERVIEW", "WEB", "PHYSICAL"):
    backend.setCategory(c)
    window.setGeometry(40, 40, 1300, 850)
    QTest.qWait(500)
    show(f"resize step, {c}", [timed(lambda: window.setWidth(w)) for w in range(1300, 1600, 10)])
window.close()
del engine
