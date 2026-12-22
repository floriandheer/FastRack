"""FastRack hub in Qt Quick: a prototype to compare with the Tk hub. See README.md."""
import sys
from pathlib import Path

from snapshot import ROOT, use_snapshot


def create():
    """(app, engine, window, backend), with the window on screen."""
    use_snapshot()
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuickControls2 import QQuickStyle
    from backend import Backend

    app = QGuiApplication(sys.argv[:1])
    app.setWindowIcon(QIcon(str(ROOT / "assets" / "Favicon_FlorianDheer.ico")))
    QQuickStyle.setStyle("Basic")
    backend = Backend()
    engine = QQmlApplicationEngine()
    engine.setInitialProperties({"hub": backend, "logo": (ROOT / "assets" / "Logo_FlorianDheer_LogoWhite.png").as_uri()})
    engine.load(str(Path(__file__).with_name("Main.qml")))
    if not engine.rootObjects():
        sys.exit("Main.qml did not load")
    return app, engine, engine.rootObjects()[0], backend


if __name__ == "__main__":
    app, engine, window, backend = create()
    window.showMaximized()
    code = app.exec()
    del engine      # before the backend its bindings use
    sys.exit(code)
