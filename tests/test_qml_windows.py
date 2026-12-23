"""Tk's windows inside the Qt Quick hub: Business, Settings and the project record, on made-up data.

Needs PySide6, like test_qml_hub.py.
"""
import tkinter
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Q_ARG, Qt
from PySide6.QtTest import QTest

from qml_business_demo import seed
from test_qml_hub import activate, env  # noqa: F401 (the fixture)


@pytest.fixture(scope="module")
def business(env, tmp_path_factory):
    env.registry = seed(tmp_path_factory.mktemp("books"))
    env.hub.select("BUSINESS", False)
    QTest.qWait(50)
    env.manager = env.hub.business.invoice_manager
    assert env.manager is not None
    return env


def front():
    from qml_hub import tkqt
    return tkqt.front()


def during(env, open_dialog, *steps):
    """Call open_dialog, which waits for its window; the steps run while it does, 120 ms apart."""
    failed = []

    def run(step):
        try:
            step()
        except BaseException as exc:
            failed.append(exc)
    for i, step in enumerate(steps):
        env.hub.root.after(150 + 120 * i, run, step)
    open_dialog()
    if failed:
        raise failed[0]


def typed(env, text):
    for ch in text:
        QTest.keyClick(front(), ch)


def key(env, k, modifiers=Qt.NoModifier):
    activate(front())
    QTest.keyClick(front(), k, modifiers)
    QTest.qWait(40)


# ----- layout: the same places as real Tk

def _layouts(tk, root):
    """Frames only, so fonts don't matter: pack with every side, expand and fill, and a weighted grid with a span."""
    box = lambda parent, w, h, **o: tk.Frame(parent, width=w, height=h, **o)
    out = []
    a = tk.Frame(root, padx=5, pady=3)
    a.pack(side="top", fill="both", expand=True)
    for side, w, h, o in (("top", 100, 20, dict(fill="x")), ("bottom", 60, 15, dict(anchor="w", padx=4)),
                          ("left", 40, 30, dict(fill="y")), ("right", 50, 10, dict(pady=(2, 9))),
                          ("left", 30, 30, dict(expand=True)), ("left", 30, 30, dict(expand=True, fill="both"))):
        f = box(a, w, h)
        f.pack(side=side, **o)
        out.append(f)
    b = tk.Frame(root)
    b.pack(side="top", fill="x")
    b.columnconfigure(1, weight=1)
    b.columnconfigure(2, weight=2, minsize=40)
    for r, c, w, h, o in ((0, 0, 50, 20, {}), (0, 1, 30, 10, dict(sticky="ew")), (0, 2, 20, 30, dict(sticky="ns")),
                          (1, 0, 200, 12, dict(columnspan=2, sticky="w", padx=(3, 6))), (1, 2, 10, 12, dict(sticky="se"))):
        f = box(b, w, h)
        f.grid(row=r, column=c, **o)
        out.append(f)
    return [a, b, *out]


def test_layout_matches_tk(env):
    from qml_hub import tkqt
    real = tkinter.Tk()
    try:
        real.geometry("420x300")
        theirs = _layouts(tkinter, real)
        real.update()
        want = [(w.winfo_x(), w.winfo_y(), w.winfo_width(), w.winfo_height()) for w in theirs]
    finally:
        real.destroy()
    root = tkqt.Tk()
    ours = _layouts(tkqt.tk, root)
    root.resize(420, 300)
    got = [(w.winfo_x(), w.winfo_y(), w.winfo_width(), w.winfo_height()) for w in ours]
    assert all(abs(a - b) <= 1 for g, w in zip(got, want) for a, b in zip(g, w)), list(zip(got, want))
    root.destroy()


# ----- Business

def test_sections_by_keyboard(business):
    env = business
    key(env, Qt.Key_D)
    seen = [env.manager._active]
    for _ in range(6):
        key(env, Qt.Key_Right)
        seen.append(env.manager._active)
    assert seen == ["dashboard", "compose", "outgoing", "incoming", "orders", "companies", "settings"]
    env.manager.navigate("outgoing")


def test_outgoing_list_and_search(business):
    env, section = business, business.manager.sections["outgoing"]
    env.manager.navigate("outgoing")
    QTest.qWait(50)
    tree = section._tree
    names = [tree.item(i, "values")[2] for g in tree.get_children() for i in tree.get_children(g)]
    assert sorted(names) == ["Atelier Noord", "J. Peeters", "Studio Vink", "Zaal Twee"]
    env.hub.business.focusList()
    key(env, Qt.Key_Down)
    row = tree.selection()[0]
    assert tree.item(row, "values")[2] in names
    env.opened.clear()
    first = next(i for g in tree.get_children() for i in tree.get_children(g) if tree.item(i, "values")[2] == "Atelier Noord")
    tree.selection_set(first)
    QTest.qWait(60)
    labels = [b.cget("text") for b in section._action_btns_frame.winfo_children()]
    assert {"Open PDF", "Open folder", "Void…"} <= set(labels) and "Delete…" not in labels
    key(env, Qt.Key_Return)
    assert env.opened and env.opened[-1].endswith("invoice0.pdf")
    env.hub.business.focusSearch()
    typed(env, "zaal")
    assert section._search.get() == "zaal"
    section._search.set("")


def test_void_and_delete_keep_the_rules(business):
    env, section = business, business.manager.sections["outgoing"]
    year = datetime.now().year
    rows = {r["customer_name"]: r for r in env.registry.list_invoices(year=year)}
    env.answers.next = ["Wrong amount"]
    section._void(rows["Zaal Twee"])
    assert env.registry.get_by_id(rows["Zaal Twee"]["id"])["status"] == "voided"
    env.answers.next = [0]                          # not the last number: refused
    section._delete_invoice(rows["Atelier Noord"])
    assert env.registry.get_by_id(rows["Atelier Noord"]["id"])
    assert env.registry.get_next_preview(year) == 5
    env.answers.next = [0]
    section._delete_invoice(rows["J. Peeters"])
    assert env.registry.get_next_preview(year) == 4


def test_compose_line_item_and_customer(business):
    env, section = business, business.manager.sections["compose"]
    env.manager.navigate("compose")
    press = lambda k, m=Qt.NoModifier: lambda: QTest.keyClick(front(), k, m)
    during(env, section._add_line_item, lambda: typed(env, "Poster"), press(Qt.Key_Tab), press(Qt.Key_Tab),
           press(Qt.Key_A, Qt.ControlModifier), lambda: typed(env, "100,00"), press(Qt.Key_Return))
    item = section._line_items[0]
    assert (item.description, item.unit_price_cents) == ("Poster", 10000)
    assert "121,00" in section._t_total.get()
    section._customer_cb._chosen("Studio Vink")
    assert section._m_vat.get() == "BE0123456789" and "Gent" in section._m_address.get("1.0", "end")
    during(env, section._add_line_item, press(Qt.Key_Escape))
    assert len(section._line_items) == 1


def test_no_qml_warnings_in_business(business):
    for name in business.manager.sections:
        business.manager.navigate(name)
        QTest.qWait(30)
    assert not business.warnings, business.warnings[:5]


# ----- Settings and the record

def test_settings_save(env, tmp_path, monkeypatch):
    import startup_apps_manager
    from qml_hub import tkqt
    monkeypatch.setattr(startup_apps_manager, "start_reopen_watch", lambda *a, **k: None)
    env.hub.openSettings("")
    window = env.hub._settings_window
    book = next(w for w in window.winfo_children() if isinstance(w, tkqt.Notebook))
    for i in range(7):
        book.select(i)
        QTest.qWait(40)
    dialog = window._protocols["WM_DELETE_WINDOW"].__self__
    dialog._drives_config_path = str(tmp_path / "setup_config.json")      # never the repo's own
    dialog._pipeline_set_title(dialog._layout["sections"][0]["key"], "Making")
    dialog._save()
    assert dialog.result and Path(dialog._drives_config_path).is_file()
    window._close_asked()
    QTest.qWait(60)
    assert not window.winfo_exists()
    assert "Making" in str(env.hub.sidebar)
    assert not env.warnings, env.warnings[:5]


def test_photo_settings_escape(env):
    env.hub.openSettings("PHOTO")
    window = env.hub._settings_window
    QTest.qWait(80)
    key(env, Qt.Key_Escape)
    assert not window.winfo_exists()


def test_project_record(env, monkeypatch, tmp_path):
    (env.work / "Visual" / "2026-01-05_CG_Studio_Lamp").mkdir(parents=True, exist_ok=True)
    pid = env.tracker.db.register_project({"client_name": "Studio", "project_name": "Lamp", "project_type": "CG",
                                           "date_created": "2026-01-05", "status": "active",
                                           "path": str(env.work / "Visual" / "2026-01-05_CG_Studio_Lamp")})
    pid = pid if isinstance(pid, str) else next(p["id"] for p in env.tracker.db.get_all_projects() if p["project_name"] == "Lamp")
    window = env.tracker.open_project_record(pid)
    QTest.qWait(100)
    assert "Lamp" in window.title() and window.winfo_exists()
    assert env.tracker.open_project_record(pid) is window

    # its folder, which the panel of the selected project doesn't show
    def every(widget):
        return [widget] + [w for child in widget.winfo_children() for w in every(child)]

    def named(text):
        return [w for w in every(window.body) if "text" in w.keys() and w.cget("text") == text]
    path, disk, copied = str(env.work / "Visual" / "2026-01-05_CG_Studio_Lamp"), str(tmp_path), []
    monkeypatch.setattr(window, "clipboard_clear", lambda: None)        # not the one of whoever uses the computer
    monkeypatch.setattr(window, "clipboard_append", copied.append)
    assert named("FOLDER") and named("On disk") and not named("Active")
    env.opened.clear()
    named(path)[0].event_generate("<Button-1>")
    named("Copy")[0].invoke()
    assert env.opened == [path] and copied == [path]
    monkeypatch.setattr(env.tracker, "_rack_settings", lambda: SimpleNamespace(     # a work drive that is a folder elsewhere
        convert_to_work_drive_path=lambda p: p, get_work_drive=lambda: str(env.work), get_active_base=lambda: disk))
    window.refresh()
    assert named("Active") and named(path) and named("On disk") and named(disk + path[len(str(env.work)):])
    key(env, Qt.Key_Escape)
    assert not window.winfo_exists()


def test_escape_leaves_business(business):
    env = business
    env.hub.select("BUSINESS", False)
    env.manager.navigate("outgoing")
    QTest.qWait(50)
    env.hub.business.focusList()
    key(env, Qt.Key_Escape)
    key(env, Qt.Key_P, Qt.ShiftModifier)
    assert env.hub.view == "projects"
    env.hub.select("BUSINESS", False)
    QTest.qWait(30)
    assert env.hub.business.invoice_manager is env.manager and env.manager._active == "outgoing"


def framed(window):
    flags = window.flags()
    return bool(flags & Qt.WindowTitleHint and flags & Qt.WindowCloseButtonHint and not flags & Qt.FramelessWindowHint)


def test_windows_have_title_bars(env):
    from PySide6.QtGui import QGuiApplication
    from qml_hub import tkqt
    assert framed(env.window) and env.window.flags() & Qt.WindowMinMaxButtonsHint
    pid = env.tracker.db.get_all_projects()[0]["id"]
    before = set(QGuiApplication.topLevelWindows())
    env.window.metaObject().invokeMethod(env.window, "openDeck", Q_ARG("QVariant", pid))
    QTest.qWait(60)
    deck = next(w for w in QGuiApplication.topLevelWindows() if w not in before and w.isVisible())
    assert framed(deck) and deck.title() == env.tracker.db.get_project_by_id(pid)["project_name"]
    deck.close()
    record = env.tracker.open_project_record(pid)
    QTest.qWait(100)
    window = record._popup
    assert window is not env.window and framed(window) and window.flags() & Qt.WindowMinMaxButtonsHint
    assert window.title() == record.title() != ""
    window.resize(700, 640)
    QTest.qWait(60)
    assert record.winfo_width() == 700 and record.geometry().startswith("700x640+")
    window.close()                  # the X of the title bar
    QTest.qWait(40)
    assert not record.winfo_exists() and tkqt.front() is env.window


def test_an_open_window_follows_light_mode(env):
    env.hub.openSettings("PHOTO")
    QTest.qWait(80)
    window = env.hub._settings_window
    dark = window._popup.color().name()
    try:
        env.hub.setLight(True)
        QTest.qWait(20)
        assert window._popup.color().lightnessF() > 0.9
        assert window.cget("bg") == dark        # its own code still sees the colours it set
    finally:
        env.hub.setLight(False)
        QTest.qWait(20)
    assert window._popup.color().name() == dark
    window._close_asked()
    QTest.qWait(40)


def test_a_question_shows_over_the_window_that_asks(env, monkeypatch):
    from PySide6.QtGui import QGuiApplication
    env.hub.openSettings("PHOTO")
    QTest.qWait(80)
    settings = env.hub._settings_window
    monkeypatch.setattr(env.hub.dialogs, "auto", None)
    monkeypatch.setattr(env.hub.dialogs, "window", lambda: settings._popup)
    seen = []

    def look():
        window = next(w for w in QGuiApplication.topLevelWindows() if w.objectName() == "questionWindow")
        seen.append((window.isVisible(), window.transientParent() is settings._popup, window.title(), framed(window)))
        QTest.keyClick(window, Qt.Key_Return)
    env.hub.root.after(150, look)
    assert env.hub.dialogs.ask("message", "Really?", "Sure?", buttons=("Yes", "No")) == 0
    assert seen == [(True, True, "Really?", True)]
    settings._close_asked()
    QTest.qWait(40)


def test_closing_the_hub_closes_what_is_open(env, monkeypatch):
    """A window or question somebody waits for must not keep the program alive."""
    from PySide6.QtCore import QCoreApplication
    from qml_hub import tkqt
    monkeypatch.setattr(QCoreApplication, "quit", lambda *_a: None)
    monkeypatch.setattr(env.hub.dialogs, "auto", None)
    top = tkqt.Toplevel()
    env.hub.root.after(100, env.hub.closing)
    top.wait_window()
    assert not top.winfo_exists()
    env.hub.root.after(100, env.hub.closing)
    assert env.hub.dialogs.ask("message", "Left open", "") == -1
    assert not env.warnings, env.warnings[:5]
