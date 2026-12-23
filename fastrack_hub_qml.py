"""FastRack hub in Qt Quick. Start it with FastRack QML.bat, or:

    .venv-qml/Scripts/python fastrack_hub_qml.py [--copy]

--copy works on a throwaway copy of the profile: nothing is saved and folders are not synced.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT / "modules")]


def create(live=True):
    """(app, engine, window, hub). The window is created but not shown."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QIcon, QPalette
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtWidgets import QApplication      # QFileDialog needs it
    from qml_hub import tkqt
    from qml_hub.covers import Covers
    from qml_hub.glyphs import Glyphs
    from qml_hub.hub import Hub
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("floriandheer.fastrack.qml")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)       # also Windows' title bars
    palette = app.palette()     # the scroll bars' colours, too dark in that scheme
    palette.setColor(QPalette.Mid, QColor("#6e7681"))
    palette.setColor(QPalette.Dark, QColor("#a5b1c2"))
    app.setPalette(palette)
    app.setWindowIcon(QIcon(str(ROOT / "assets" / "Favicon_FlorianDheer.ico")))
    QQuickStyle.setStyle("Basic")
    hub = Hub(live=live)
    engine = QQmlApplicationEngine()
    engine.addImageProvider("glyph", Glyphs())
    engine.addImageProvider("cover", Covers())
    engine.setInitialProperties({"hub": hub})
    engine.load(str(ROOT / "modules" / "qml_hub" / "qml" / "Main.qml"))
    if not engine.rootObjects():
        raise RuntimeError("Main.qml did not load")
    window = engine.rootObjects()[0]
    tkqt.setup(engine, hub.root, window)
    return app, engine, window, hub


def main():
    copy = "--copy" in sys.argv
    if copy:
        from qml_hub.snapshot import use_snapshot
        use_snapshot()
    from shared_logging import setup_logging
    setup_logging("pipeline")
    app, engine, window, hub = create(live=not copy)
    # With a title bar, unless it was left in fullscreen (F11). The setting for this is the Tk hub's.
    if hub.config_manager.config.get("qml_fullscreen"):
        window.showFullScreen()
    else:
        window.showMaximized()
    hub.start()
    code = app.exec()
    hub.business.stop()
    del engine      # before the objects its bindings use
    return code


if __name__ == "__main__":
    sys.exit(main())
