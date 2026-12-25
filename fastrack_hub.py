#!/usr/bin/env python3
"""FastRack. Start it with the icon that make_shortcut.py makes, or:

    python fastrack_hub.py [--copy]

The first time it opens a window that installs what it needs (modules/qt_setup.py). When FastRack is open already, that one
comes to the front (modules/only_one.py). --copy works on a throwaway copy of the profile, next to the one that is open: nothing
is saved and folders are not synced. The hub itself is in modules/qml_hub/. The one from before is fastrack_hub_tk.py, until it
is removed.
"""
import faulthandler
import os
import sys
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT / "modules")]


def create(live=True):
    """(app, engine, window, hub). The window is created but not shown."""
    from PySide6.QtGui import QIcon
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtWidgets import QApplication      # QFileDialog needs it
    from qml_hub import system, tkqt
    from qml_hub.covers import Covers
    from qml_hub.glyphs import Glyphs, Logo
    from qml_hub.hub import Hub
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("floriandheer.fastrack")
    system.call_it("FastRack")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setWindowIcon(QIcon(str(ROOT / "assets" / ("Fastrack_AppIcon.png" if system.MAC else "Favicon_FlorianDheer.ico"))))
    system.setup(app)
    QQuickStyle.setStyle("Basic")
    hub = Hub(live=live)
    engine = QQmlApplicationEngine()
    engine.addImageProvider("glyph", Glyphs())
    engine.addImageProvider("logo", Logo())
    engine.addImageProvider("cover", Covers())
    engine.setInitialProperties({"hub": hub})
    engine.load(str(ROOT / "modules" / "qml_hub" / "qml" / "Main.qml"))
    if not engine.rootObjects():
        raise RuntimeError("Main.qml did not load")
    window = engine.rootObjects()[0]
    tkqt.setup(engine, hub.root, window)
    return app, engine, window, hub


def main():
    import only_one
    copy = "--copy" in sys.argv
    if not copy and not only_one.first():
        print("FastRack is open already: that one is in front now.")
        return 0
    try:
        return run(copy)
    finally:
        only_one.done()


def run(copy):
    import only_one
    import qt_setup
    from shared_tool_command import find_homebrew, use_qml
    find_homebrew()
    if not qt_setup.ready():
        return qt_setup.show(sys.argv)
    if copy:
        from qml_hub.snapshot import use_snapshot
        use_snapshot()
    from shared_logging import LOG_DIR, prune_logs, setup_logging
    logger = setup_logging("pipeline")
    os.makedirs(LOG_DIR, exist_ok=True)
    crash = open(os.path.join(LOG_DIR, "crash.log"), "a", encoding="utf-8")
    faulthandler.enable(crash)      # if Qt itself crashes, nothing else can still say where
    prune_logs()
    said = deque(maxlen=1)

    def heard(_kind, _context, text):       # started from an icon, no one sees what Qt prints
        said.append(text)
        logger.warning("Qt: %s", text)
    from PySide6.QtCore import qInstallMessageHandler
    qInstallMessageHandler(heard)
    use_qml()       # its tools look like it
    try:
        app, _engine, window, hub = create(live=not copy)
    except Exception as why:
        logger.exception("FastRack could not start")
        return qt_setup.show(sys.argv, said[0] if said else f"{type(why).__name__}: {why}")
    # With a title bar, unless it was left in fullscreen (F11). The setting for this is the Tk hub's.
    if hub.config_manager.config.get("qml_fullscreen"):
        window.showFullScreen()
    else:
        window.showMaximized()
    only_one.here(int(window.winId()))
    hub.start()
    code = app.exec()
    only_one.done()     # what follows can take a moment
    hub.business.stop()
    hub.jobs.finish()
    from qml_hub import tkqt
    tkqt.finish()       # before the objects its bindings use
    qInstallMessageHandler(None)
    if hub.then:
        qt_setup.start(hub.then)
    return code


if __name__ == "__main__":
    sys.exit(main())
