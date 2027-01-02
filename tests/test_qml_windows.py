"""Tk's windows inside the Qt Quick hub: Business, Settings and the project record, on made-up data.

Needs PySide6, like test_qml_hub.py.
"""
import sys
import tkinter
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Q_ARG, Qt
from PySide6.QtTest import QTest

from qml_business_demo import seed
from test_qml_hub import activate, env, make, tap, until  # noqa: F401 (the fixture)
from test_qml_hub_more import items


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
    tap(front(), k, modifiers)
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


@pytest.mark.skipif(sys.platform == "darwin", reason="there Tk and Qt can't be in one process")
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
    assert seen == ["dashboard", "compose", "outgoing", "incoming", "orders", "companies", "companies"]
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
    panel = env.hub.business.details
    assert panel["name"] == "Invoice 001" and "Atelier Noord" in panel["about"] and panel["green"]["text"] == "Open PDF"
    labels = [b["text"] for b in panel["more"]]
    assert {"Open PDF", "Open folder", "Void…"} <= set(labels) and "Delete…" not in labels
    assert "Open PDF" not in [b.cget("text") for b in section._action_btns_frame.winfo_children()], "the panel has it"
    key(env, Qt.Key_Return)
    assert env.opened and env.opened[-1].endswith("invoice0.pdf")
    env.hub.business.focusSearch()
    typed(env, "zaal")
    assert section._search.get() == "zaal"
    section._search.set("")


def test_the_panel_says_what_an_invoice_needs(business, monkeypatch):
    env, section = business, business.manager.sections["outgoing"]
    env.manager.navigate("outgoing")
    tree, about = section._tree, env.hub.business
    rows = {tree.item(i, "values")[2]: i for g in tree.get_children() for i in tree.get_children(g)}

    def pick(*names):
        tree.selection_set(*(rows[n] for n in names))
        QTest.qWait(60)
        return about.details
    shop = pick("J. Peeters")
    assert shop["green"]["command"] == "get" and shop["warns"] and {"label": "From", "value": "Webshop, order 1042"} in shop["facts"]
    assert "Delete…" in [b["text"] for b in shop["more"]], "it has the last number"
    assert pick("Zaal Twee")["green"]["command"] == "folder"
    assert pick("Atelier Noord", "Studio Vink")["name"] == "2 invoices" and not about.details["green"]
    assert pick("Atelier Noord")["lines"] == [{"text": "Work", "amount": "€ 1.250,00"}]
    opened = []
    monkeypatch.setattr(section.state, "resolve_pdf_open", lambda path: opened.append(str(path)))
    env.hub.business.focusList()
    key(env, Qt.Key_R)
    assert opened == [str(section._get_invoice(int(rows["Atelier Noord"]))["pdf_path"])]
    env.manager.navigate("orders")
    assert about.details == {} and env.window.property("side") is None
    assert not env.warnings, env.warnings[:3]


def test_e_invoice_and_sent(business, monkeypatch):
    """Make the file, mark it as sent, take that back. The made-up invoice and its file are gone afterwards."""
    env, section = business, business.manager.sections["outgoing"]
    env.manager.navigate("outgoing")
    about, year = env.hub.business, datetime.now().year
    company = section.state.config.get_company("FD")
    monkeypatch.setattr(company, "vat", "BE0123456749")
    monkeypatch.setattr(company, "iban", "BE68539007547034")
    row = env.registry.reserve_and_return_row(year, {
        "company_key": "FD", "invoice_date": f"{datetime.now():%Y-%m-%d}", "customer_name": "Made Up NV", "customer_vat": "BE0987654394",
        "line_items": [{"description": "Work", "quantity": 2, "unit_price_cents": 5000, "vat_rate": 21.0}], "source": "manual"})
    pdf = env.registry.db_path.parent / "made up.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    env.registry.finalize_invoice(row["id"], str(pdf))
    section.reload()
    section._tree.selection_set(str(row["id"]))
    QTest.qWait(60)
    commands = lambda name: [b["command"] for b in about.details[name]]
    label = lambda name: next((f["value"] for f in about.details["facts"] if f["label"] == name), None)
    assert about.details["green"]["command"] == "pdf" and commands("usual") == ["einvoice", "folder"]
    about.do("einvoice")
    assert pdf.with_suffix(".xml").read_bytes().startswith(b"<?xml")
    assert about.details["name"] == f"Invoice {row['sequence']:03d}", "it stays selected"
    assert about.details["green"]["command"] == "sent" and label("E-invoice") == "Made, not sent yet"
    about.do("sent")
    assert about.details["green"]["command"] == "pdf" and label("Sent") == f"{datetime.now():%d-%m-%Y}"
    assert "Sent" in section._tree.item(str(row["id"]), "values")[5]
    assert "delete" not in commands("more"), "the customer has this number"
    about.do("unsent")
    assert about.details["green"]["command"] == "sent" and "delete" in commands("more")
    env.answers.next = [0]
    about.do("delete")
    assert not pdf.exists() and not pdf.with_suffix(".xml").exists()
    assert env.registry.get_next_preview(year) == row["sequence"]
    assert not env.warnings, env.warnings[:3]


def test_sections_year_and_company_are_around_it(business):
    env, about = business, business.hub.business
    env.manager.navigate("outgoing")
    assert [p["key"] for p in about.places] == ["dashboard", "compose", "outgoing", "incoming", "orders", "companies"]
    about.open("incoming")
    assert about.active == "incoming" and about.title == "Incoming"
    env.manager._on_orders_for_badge([{"status": "processing"}, {"status": "completed"}])
    assert [p["count"] for p in about.places if p["key"] == "orders"] == [1]
    env.manager._on_orders_for_badge([])
    about.open("outgoing")
    about.setCompany(about.companies[-1])
    tree = env.manager.sections["outgoing"]._tree
    assert len(tree.get_children()) == 1 and about.company == about.companies[-1]
    about.setCompany("All")
    assert len(tree.get_children()) == 3
    env.manager.navigate("settings")
    assert env.hub.frames.settings.section == "business" and about.active == "outgoing"
    env.hub.frames.settings.close()


def test_business_settings(business):
    import json
    from invoice_manager import wc_monitor
    env = business
    env.manager.navigate("outgoing")
    env.hub.openSettings("", "Business")
    page = env.hub.frames.settings
    page.put("business/url", "url", "https://shop.example.com")
    page.put("business/secret", "consumer_secret", "made-up")
    page.put("business/statuses", "order_statuses", "processing, on-hold")
    kept = json.loads(wc_monitor.CONFIG_PATH.read_text(encoding="utf-8"))
    assert kept["woocommerce"]["url"] == "https://shop.example.com" and kept["filters"]["order_statuses"] == ["processing", "on-hold"]
    assert "made-up" not in wc_monitor.CONFIG_PATH.read_text(encoding="utf-8")
    assert wc_monitor.read_monitor_config()["woocommerce"]["consumer_secret"] == "made-up"
    page.put("business/every", "poll_interval", "often")
    assert page.tone == "error"
    for _ in range(3):
        page.undo()
    assert not wc_monitor.read_monitor_config().get("woocommerce", {}).get("consumer_secret")
    quarter = f"business/quarter-{datetime.now().year}-Q1"
    until(lambda: next(r for r in page.rows_.rows if r["id"] == quarter)["note"] == "Not there yet")
    page.press(quarter, "make")
    until(lambda: next(r for r in page.rows_.rows if r["id"] == quarter)["note"] == "There")
    page.close()


def test_test_mode_undoes_everything(business):
    env = business
    env.manager.navigate("outgoing")
    env.hub.openSettings("", "Business")
    page, year = env.hub.frames.settings, datetime.now().year
    before = env.registry.get_next_preview(year)
    page.press("business/test-mode", "on")
    page.close()
    QTest.qWait(30)
    assert env.manager.debug_banner.winfo_ismapped()
    env.registry.reserve_and_return_row(year, {"company_key": "FD", "invoice_date": f"{year}-01-05", "customer_name": "Not real", "line_items": [], "source": "manual"})
    assert env.registry.get_next_preview(year) == before + 1
    env.hub.openSettings("", "Business")
    page = env.hub.frames.settings
    env.answers.next = [1]
    page.press("business/test-mode", "off")
    assert env.manager.state.debug_session.is_active(), "Cancel leaves it on"
    env.answers.next = [0]
    page.press("business/test-mode", "off")
    assert env.registry.get_next_preview(year) == before and page.tone == "good"
    page.close()
    QTest.qWait(30)
    assert not env.manager.debug_banner.winfo_ismapped()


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
    press = lambda k, m=Qt.NoModifier: lambda: tap(front(), k, m)
    during(env, section._add_line_item, lambda: typed(env, "Poster"), press(Qt.Key_Tab), press(Qt.Key_Tab),
           press(Qt.Key_A, Qt.ControlModifier), lambda: typed(env, "100,00"), press(Qt.Key_Return))
    item = section._line_items[0]
    assert (item.description, item.unit_price_cents) == ("Poster", 10000)
    assert "121,00" in section._t_total.get()
    section._customer_cb._chosen("Studio Vink")
    assert section._m_vat.get() == "BE0123456789" and "Gent" in section._m_address.get("1.0", "end")
    during(env, section._add_line_item, press(Qt.Key_Escape))
    assert len(section._line_items) == 1


@pytest.fixture
def compose(business):
    """Compose, empty, with a client in Contacts that projects know by its short name."""
    env, section = business, business.manager.sections["compose"]
    if not any(c["display_name"] == "Walking Example" for c in env.registry.list_contacts()):
        env.registry.create_contact({"display_name": "Walking Example", "abbreviation": "WEX", "vat": "BE0987654394", "address": "Straat 2\n1000 Brussel"})
    env.manager.navigate("compose")
    env.manager.set_project_context(None)
    section._reset_manual()
    yield env, section
    section._reset_manual()
    env.manager.set_project_context(None)
    env.hub.session.set_project(None)


def project(pid, name, client, **more):
    return {"id": pid, "name": name, "client": client, "category": "Visual", "project_type": "GD", "client_work": True, **more}


A, B = project("p1", "Poster 2026", "WEX"), project("p2", "Logo", "Studio Vink")


def filled(section):
    return section._m_customer.get(), section._m_vat.get(), [(li.description, li.unit_price_cents) for li in section._line_items]


FOR_A, FOR_B = ("Walking Example", "BE0987654394", [("Poster 2026", 0)]), ("Studio Vink", "BE0123456789", [("Logo", 0)])


def test_every_project_you_come_from_is_filled_in(compose):
    """By the way you go: a project in the hub, and back to Business with Compose still open."""
    env, section = compose

    def come_from(chosen):
        env.hub.select("VISUAL", False)
        env.hub.session.set_project(chosen)
        QTest.qWait(40)
        env.hub.select("BUSINESS", False)
        QTest.qWait(40)
        return filled(section)
    assert come_from(A) == FOR_A and come_from(B) == FOR_B and come_from(A) == FOR_A
    section._m_customer.set("")                         # only the name taken out: the rest FastRack filled in goes too
    assert section._m_vat.get() == "" and section._m_address.get("1.0", "end").strip() == ""
    assert come_from(B) == FOR_B
    section._m_customer.set("")
    assert come_from(B) == FOR_B, "the same project again"
    assert come_from(project("p3", "Mine", "Personal", client_work=False)) == ("", "", [])
    assert come_from(project("p4", "Order_12", "Peeters", order=True)) == ("", "", [])
    assert come_from(project("p5", "Site", "Somebody New")) == ("Somebody New", "", [("Site", 0)])
    assert not env.warnings, env.warnings[:3]


def test_what_you_typed_stays_and_you_can_switch(compose):
    env, section = compose
    context = env.manager.set_project_context
    context(A)
    assert not section._offer.winfo_ismapped()
    section._line_items[0].unit_price_cents = 50000
    context(B)
    assert filled(section) == (FOR_A[0], FOR_A[1], [("Poster 2026", 50000)]) and section._offer.winfo_ismapped()
    assert "Logo" in section._offer_text.get()
    env.answers.next = [1]
    section.start_with_project()
    assert section._line_items[0].unit_price_cents == 50000, "Cancel keeps it"
    env.answers.next = [0]
    section.start_with_project()
    assert filled(section) == FOR_B and not section._offer.winfo_ismapped()
    section._m_notes.set("typed by hand")
    context(A)
    assert filled(section) == FOR_B and section._m_notes.get() == "typed by hand"


def test_start_over_empties_it_and_asks_first(compose):
    env, section = compose
    env.manager.set_project_context(A)
    env.answers.next = []
    section._start_over()                               # nothing of your own in it: no question
    assert filled(section) == ("", "", []) and section._offer.winfo_ismapped()
    section.start_with_project()
    assert filled(section) == FOR_A
    section._m_email.set("typed@example.com")
    env.answers.next = [1]
    section._start_over()
    assert section._m_email.get() == "typed@example.com"
    env.answers.next = [0]
    section._start_over()
    assert filled(section) == ("", "", []) and section._m_email.get() == ""


def test_another_customer_does_not_keep_the_vat_number_of_the_one_before(compose):
    env, section = compose
    env.manager.set_project_context(A)
    section._customer_cb._chosen("Studio Vink")
    assert filled(section)[:2] == FOR_B[:2] and "Gent" in section._m_address.get("1.0", "end")
    section._m_customer.set("S")                        # typed over it: somebody who isn't in Contacts
    section._m_customer.set("Someone Else")
    assert section._m_vat.get() == ""
    section._m_vat.set("BE0111111111")
    section._customer_cb._chosen("Walking Example")
    assert section._m_vat.get() == "BE0111111111", "typed by hand stays"


def test_a_line_without_a_price_is_asked_about(compose):
    env, section = compose
    env.manager.set_project_context(A)
    before = env.registry.get_next_preview(datetime.now().year)
    env.answers.next = [1]
    section._generate_invoice()
    assert env.registry.get_next_preview(datetime.now().year) == before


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
    env.hub.openSettingsWindow("")
    window = env.hub._settings_window
    book = next(w for w in window.winfo_children() if isinstance(w, tkqt.Notebook))
    for i in range(len(book.tabs())):           # a Mac has none for the Startup Apps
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


def test_no_text_is_cut_off(env):
    """A label is as wide as its text: also in italics, and for the long paths of a Mac."""
    from qml_hub import tkqt

    def cut(label):
        return [i.property("text") for i in items(label._item, lambda i: i.property("truncated") is True)]
    window = tkqt.Toplevel(env.hub.root)
    said = "Mapped drive path for software config sync (e.g. P:\\Software)"
    labels = [tkqt.Label(window, text=said, font=("Segoe UI", size, style)) for size in (8, 9, 10, 12) for style in ("", "italic", "bold italic")]
    for label in labels:
        label.pack()
    QTest.qWait(60)
    assert [t for label in labels for t in cut(label)] == []
    window.destroy()
    env.hub.openSettingsWindow("")
    window = env.hub._settings_window
    next(w for w in window.winfo_children() if isinstance(w, tkqt.Notebook)).select(1)
    QTest.qWait(60)
    paths = [label for row in window._protocols["WM_DELETE_WINDOW"].__self__.category_labels.values() for label in row.values()]
    assert len(paths) > 10 and [t for label in paths for t in cut(label)] == []
    window._close_asked()
    QTest.qWait(40)


def test_photo_settings_escape(env):
    env.hub.openSettingsWindow("PHOTO")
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


def test_a_long_folder_shows_whole_in_the_record(env):
    """A path is one long word: Tk breaks it where it has to, and the label asks for that many lines."""
    folder = env.work / "Visual" / "2026-01-06_GD_AtelierVoorbeeldEnZonen_EtiketVoorDeNieuweWijnVanHetSeizoenEnNogEenVersie"
    env.tracker.db.register_project({"client_name": "Atelier", "project_name": "Etiket", "project_type": "GD",
                                     "date_created": "2026-01-06", "status": "active", "path": str(folder)})
    pid = next(p["id"] for p in env.tracker.db.get_all_projects() if p["project_name"] == "Etiket")
    record = env.tracker.open_project_record(pid)
    QTest.qWait(100)
    try:
        texts = items(record._popup.contentItem(), lambda i: i.property("contentHeight") is not None and i.property("text"))
        path = [t for t in texts if t.property("text").replace("\u200b", "").replace("\u2060", "") == str(folder)]
        assert len(path) == 1 and path[0].property("lineCount") > 2
        assert [t.property("text") for t in texts if t.property("contentHeight") > t.height() + 1] == []
        assert path[0].width() <= 334
    finally:
        record.destroy()


def test_print_preview(env, monkeypatch):
    """Nothing goes to a real printer."""
    import shared_receipt_printer as printing
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtGui import QKeyEvent
    from invoice_manager.order_project_linker import ensure_project_details
    sent = []
    monkeypatch.setattr(printing, "send_raw", lambda printer, data, *_a: sent.append((printer, data)))
    monkeypatch.setattr(printing, "list_printers", lambda: ["Office", "Test RECEIPT printer"])
    project = make(env, name="Printed")
    details = Path(ensure_project_details(project))
    details.write_text(details.read_text(encoding="utf-8") + "\nHang it at 1.80 m\n", encoding="utf-8")
    env.tracker.do("print")
    QTest.qWait(80)
    dialog, window = env.tracker._receipt, front()
    assert framed(window) and window.title() == "Print - Printed"
    text = dialog.preview.text.get("1.0", "end")
    said = {line.split(":")[0]: line.split(":", 1)[1].strip() for line in text.splitlines() if ":" in line}
    assert "Printed" in text and "Acme" in text and "Hang it at 1.80 m" in text
    assert said["Status"] == "Active" and said["Date"] == project["date_created"] and said["Path"].startswith(str(env.work)[:12])
    assert "Order" not in said and "Location" not in said
    assert dialog.printer.var.get() == "Test RECEIPT printer"

    held = QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier, "\r", True)      # the Enter on the Print button
    activate(window)
    QCoreApplication.sendEvent(window, held)
    QTest.qWait(80)
    assert not sent
    key(env, Qt.Key_Return)
    key(env, Qt.Key_Return)
    until(lambda: dialog.status.cget("text") == "Sent to Test RECEIPT printer")
    assert [printer for printer, _data in sent] == ["Test RECEIPT printer"], "once, however often Enter is pressed"
    env.tracker.do("print")                         # again: a fresh one, not a second one
    QTest.qWait(80)
    assert not dialog.winfo_exists() and env.tracker._receipt.winfo_exists()
    key(env, Qt.Key_Escape)
    assert not env.tracker._receipt.winfo_exists() and len(sent) == 1
    assert not env.warnings, env.warnings[:5]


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


def own_window(visible=True):
    from PySide6.QtGui import QGuiApplication
    return next((w for w in QGuiApplication.topLevelWindows() if w.objectName() == "businessWindow" and w.isVisible() == visible), None)


def says_elsewhere(env):
    return bool(items(env.window.contentItem(), lambda i: i.objectName() == "businessElsewhere"))


def moved_out(env):
    """Its own window, once Business fills it."""
    page = env.hub.business.window
    until(lambda: own_window() is not None and page._size == (own_window().width() - 300, own_window().height() - 60))
    return own_window()


def moved_back(env):
    until(lambda: own_window() is None and env.hub.business.window._item.window() is env.window)


@pytest.fixture
def movable(business):
    """Business in the hub, and back there afterwards, whatever a test did with it. Its place is forgotten."""
    yield business
    if own_window() is not None:
        own_window().close()
    until(lambda: own_window() is None)
    business.hub.config_manager.config.pop("business_window", None)


@pytest.fixture
def popped_out(movable):
    """Business in its own window, by its button."""
    env = movable
    env.hub.select("BUSINESS", False)
    QTest.qWait(40)
    env.hub.business.popOut()
    env.own = moved_out(env)
    return env


def test_business_moves_to_its_own_window_and_back(movable):
    env, page = movable, movable.hub.business.window
    env.hub.select("BUSINESS", False)
    env.manager.navigate("compose")
    QTest.qWait(40)
    section = env.manager.sections["compose"]
    section._customer_cb._chosen("Studio Vink")
    button = lambda: next(i for w in (own_window(), env.window) if w for i in items(w.contentItem(), lambda i: i.objectName() == "businessPop"))
    assert button().property("text") == "Pop out" and page._item.window() is env.window
    button().clicked.emit()
    own = moved_out(env)
    assert framed(own) and own.title() == "Business" and own.transientParent() is None
    assert page._item.window() is own
    assert env.hub.business.invoice_manager is env.manager and section._m_vat.get() == "BE0123456789"
    assert says_elsewhere(env) and button().property("text") == "Put back"
    own.setGeometry(60, 70, 1000, 640)
    until(lambda: page._size == (700, 580))
    own.close()                     # the X of the title bar
    moved_back(env)
    assert not says_elsewhere(env) and button().property("text") == "Pop out"
    assert env.manager._active == "compose" and section._m_vat.get() == "BE0123456789"
    key(env, Qt.Key_D, Qt.ControlModifier)
    own = moved_out(env)            # where it was
    assert own.geometry().getRect() == (60, 70, 1000, 640)
    env.hub.select("OVERVIEW", False)
    activate(own)
    tap(own, Qt.Key_D, Qt.ControlModifier)
    moved_back(env)
    until(lambda: env.hub.view == "business")       # put back is: show it in the hub
    assert not env.warnings, env.warnings[:5]


def test_a_place_that_is_gone(movable):
    """The screen it was on isn't there any more, or it was maximized."""
    env, config = movable, movable.hub.config_manager.config
    room = env.window.screen().availableGeometry()
    for saved in ({"box": [90000, 90000, 1000, 640], "maximized": False},
                  {"box": [room.x() + 100, room.y() + 100, 700, 600], "maximized": True}):
        config["business_window"] = saved
        env.hub.business.popOut()
        own = moved_out(env)
        assert room.contains(own.geometry().center())
        assert bool(own.windowStates() & Qt.WindowMaximized) == saved["maximized"]
        own.close()
        moved_back(env)
        assert config["business_window"]["maximized"] == saved["maximized"]
    assert room.contains(config["business_window"]["box"][0], room.center().y())


def test_keys_in_its_own_window(popped_out):
    env = popped_out
    env.manager.navigate("dashboard")
    activate(env.own)
    for k, section in ((Qt.Key_Right, "compose"), (Qt.Key_Right, "outgoing"), (Qt.Key_Left, "compose"), (Qt.Key_Right, "outgoing")):
        tap(env.own, k)
        assert env.manager._active == section
    tap(env.own, Qt.Key_Down)
    assert env.manager.sections["outgoing"]._tree.selection()
    tap(env.own, Qt.Key_Escape)
    assert env.own.isVisible(), "Esc leaves the list, not the window"
    tap(env.own, Qt.Key_Right)
    assert env.manager._active == "incoming"


def test_what_its_own_window_opens_belongs_to_it(popped_out, monkeypatch):
    from qml_hub import tkqt
    env, over = popped_out, []
    env.manager.navigate("compose")
    during(env, env.manager.sections["compose"]._add_line_item, lambda: over.append(front().transientParent()),
           lambda: tap(front(), Qt.Key_Escape))
    assert over == [env.own]
    activate(env.own)
    assert env.hub.dialogs.window() is env.own
    record = env.tracker.open_project_record(env.tracker.db.get_all_projects()[0]["id"])
    QTest.qWait(60)
    middle = record._popup.geometry().center() - env.own.geometry().center()
    assert abs(middle.x()) < 3, "over the window it was asked in"
    env.own.close()
    moved_back(env)
    assert record.winfo_exists() and record._popup.isVisible()
    record.destroy()
    assert tkqt.front() is env.window


def test_the_hub_and_its_own_window(popped_out, monkeypatch):
    """Asked for by a click or a key it comes to the front; the arrow keys only pass by. A project stays on screen."""
    from qml_hub import tkqt
    env, raised = popped_out, []
    monkeypatch.setattr(tkqt, "to_front", raised.append)
    env.hub.select("DATA", False)
    env.hub.select("BUSINESS", False)
    assert raised == [env.own] and env.hub.view == "business"
    raised.clear()
    for dx in (1, -1, -1, 1):
        env.hub.moveCategory(dx)
    assert env.hub.view == "business" and not raised
    project = make(env, name="Poster")
    raised.clear()
    env.tracker.open_invoice_manager()
    assert env.hub.view == "projects" and raised == [env.own]
    raised.clear()
    env.hub.select("OVERVIEW", False)
    env.hub.business._back_to_project(project["id"])
    assert env.hub.view == "projects" and raised == [env.window]
    assert not env.warnings, env.warnings[:5]


def test_business_on_the_strip_opens_where_business_is(popped_out):
    """In its own window when it has one, and else in the hub, with the selected project."""
    env, places = popped_out, popped_out.hub.placeList
    project = make(env, name="Leaflet")
    env.manager.navigate("incoming")
    places.press("BUSINESS")
    assert env.manager._active == "dashboard" and env.hub.view == "projects" and places.active == ""
    env.own.close()
    until(lambda: own_window() is None)
    places.press("BUSINESS")
    places.open([r["key"] for r in places.rows].index("outgoing"), False)
    QTest.qWait(40)
    assert env.hub.view == "business" and env.manager._active == places.active == "outgoing"
    assert env.hub.session.project["id"] == project["id"], "Compose starts with it"
    assert not env.warnings, env.warnings[:5]


def test_closing_the_hub_closes_its_own_window(popped_out, monkeypatch):
    from PySide6.QtCore import QCoreApplication
    env = popped_out
    monkeypatch.setattr(QCoreApplication, "quit", lambda *_a: None)
    env.own.setGeometry(50, 40, 900, 600)
    env.hub.closing()
    until(lambda: own_window() is None)
    assert env.hub.config_manager.config["business_window"]["box"] == [50, 40, 900, 600], "the next time it is there again"


def test_business_refreshes_in_its_own_window(popped_out, monkeypatch):
    env, seen = popped_out, []
    monkeypatch.setattr(env.manager, "_reload_active", lambda: seen.append("again"))
    window = own_window()
    window.requestActivate()
    QTest.qWait(40)
    QTest.keyClick(window, Qt.Key_F5)
    assert seen == ["again"]
    if sys.platform == "darwin":
        QTest.keyClick(window, Qt.Key_R, Qt.ControlModifier)        # the key that a Mac's hints name
        assert seen == ["again"] * 2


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


@pytest.mark.skipif(sys.platform != "darwin", reason="a Mac's desktops")
def test_windows_come_over_a_fullscreen_hub(popped_out):
    """Without this flag a Mac gives each of them a desktop of its own while the hub is fullscreen, also the small one."""
    from PySide6.QtGui import QGuiApplication
    env = popped_out
    pid = make(env, name="Over")["id"]
    env.window.metaObject().invokeMethod(env.window, "openDeck", Q_ARG("QVariant", pid))
    record = env.tracker.open_project_record(pid)
    env.hub.openSettingsWindow("PHOTO")
    QTest.qWait(100)
    windows = {w.title(): bool(w.flags() & Qt.CustomizeWindowHint) for w in QGuiApplication.topLevelWindows() if w.isVisible()}
    env.hub._settings_window._close_asked()
    record.destroy()
    next(w for w in QGuiApplication.topLevelWindows() if w.title() == "Over").close()
    env.tracker.db.remove_synced_projects([pid])
    QTest.qWait(40)
    assert windows == {"Hub under test": False, "Business": True, "Over": True, record.title(): True, "Photo Settings": True}


@pytest.mark.skipif(sys.platform != "darwin", reason="Windows does this by itself")
def test_the_window_in_use_gets_the_keys_back(env, monkeypatch):
    """A Mac chooses the next window itself when one closes: often the hub, and after a folder picker none."""
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication, QFileDialog
    from qml_hub import tkqt
    dialogs = env.hub.dialogs
    monkeypatch.setattr(dialogs, "auto", None)

    def has_keys(window):
        QTest.qWait(30)
        return QGuiApplication.focusWindow() is window._popup

    def cancel():
        for picker in QApplication.topLevelWidgets():
            if isinstance(picker, QFileDialog):
                picker.reject()
    env.hub.openSettingsWindow("")
    QTest.qWait(80)
    settings, record = env.hub._settings_window, env.tracker.open_project_record(make(env, name="Keys")["id"])
    QTest.qWait(80)
    for window in (record, settings):
        window.lift()
        assert has_keys(window)
        QTimer.singleShot(60, lambda: dialogs.answer(0, ""))
        dialogs.ask("message", "Really?", "Sure?")
        assert has_keys(window), "after a question"
        child = tkqt.Toplevel(window)
        assert has_keys(child)
        child.destroy()
        assert has_keys(window), "after a window that was opened from it"
        QTimer.singleShot(60, cancel)
        assert dialogs._pick("folder")(initialdir=str(env.work)) == ""
        assert has_keys(window), "after a folder picker"
    record.destroy()
    assert has_keys(settings), "the record didn't have them"
    settings._close_asked()
    QTest.qWait(40)
    assert QGuiApplication.focusWindow() is env.window


def test_the_hub_gets_the_keys_of_the_small_window_and_business(popped_out, monkeypatch):
    """The screen of the tests gives them to the hub by itself, so look who is asked to."""
    from PySide6.QtGui import QGuiApplication
    from qml_hub import system
    env, asked = popped_out, []
    monkeypatch.setattr(system, "keys_to", lambda *windows: asked.extend(windows))
    pid = env.tracker.db.get_all_projects()[0]["id"]

    def close(window, in_use):
        in_use.requestActivate()
        QTest.qWait(40)
        assert in_use.isActive()
        window.close()
        QTest.qWait(40)

    def small():
        before = set(QGuiApplication.topLevelWindows())
        env.window.metaObject().invokeMethod(env.window, "openDeck", Q_ARG("QVariant", pid))
        QTest.qWait(40)
        return next(w for w in QGuiApplication.topLevelWindows() if w not in before and w.isVisible())
    close(small(), own_window())
    assert asked == [], "another window had them, and keeps them"
    window = small()
    close(window, window)
    assert asked == [env.window]
    close(own_window(), own_window())
    assert asked == [env.window] * 2 and not env.hub.business.apart


def test_an_open_window_follows_light_mode(env):
    env.hub.openSettingsWindow("PHOTO")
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


def test_light_colours_stay_right_after_a_window_closes(env):
    """The colours that are remembered are copies: the first label that asked for one is gone by the next window."""
    from qml_hub import tkqt
    inks = ["#58a6ff", "#8b949e", "#1f2328", "#000000"]        # the last two can be read as they are

    def shown():
        window = tkqt.Toplevel(env.hub.root)
        for ink in inks:
            tkqt.Label(window, text=ink, fg=ink, bg="#0d1117").pack()
        QTest.qWait(80)
        texts = items(front().contentItem(), lambda i: i.metaObject().className() == "QQuickText" and i.property("text") in inks)
        colours = {t.property("text"): t.property("color").name() for t in texts}
        window.destroy()
        QTest.qWait(80)
        return colours
    env.warnings.clear()
    env.hub.setLight(True)
    try:
        first, second = shown(), shown()
    finally:
        env.hub.setLight(False)
    assert first == second and first["#1f2328"] == "#1f2328" and first["#000000"] == "#000000"
    assert not env.warnings, env.warnings[:5]


def test_a_question_shows_over_the_window_that_asks(env, monkeypatch):
    from PySide6.QtGui import QGuiApplication
    env.hub.openSettingsWindow("PHOTO")
    QTest.qWait(80)
    settings = env.hub._settings_window
    monkeypatch.setattr(env.hub.dialogs, "auto", None)
    monkeypatch.setattr(env.hub.dialogs, "window", lambda: settings._popup)
    seen = []

    def look():
        window = next(w for w in QGuiApplication.topLevelWindows() if w.objectName() == "questionWindow")
        seen.append((window.isVisible(), window.transientParent() is settings._popup, window.title(), framed(window)))
        tap(window, Qt.Key_Return)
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


@pytest.fixture
def makes(business, monkeypatch, tmp_path):
    """makes(form, name): that invoice, by its button, without LibreOffice. Gives its PDF."""
    from invoice_manager.core.models import LineItem
    module = sys.modules[type(business.manager.sections["compose"]).__module__]
    template = tmp_path / "template.odt"
    template.write_bytes(b"made up")

    def pdf(_odt, folder, **_more):
        business.meanwhile()
        out = Path(folder) / "out.pdf"
        out.write_bytes(b"%PDF made up")
        return out
    business.meanwhile = lambda: None
    opened = []
    monkeypatch.setattr(module, "render_odt", lambda *_a, **_k: None)
    monkeypatch.setattr(module, "odt_to_pdf", pdf)
    monkeypatch.setattr(type(business.manager.state.config), "resolve_template_path", lambda *_a: template)
    monkeypatch.setattr(type(business.manager.state), "resolve_pdf_open", lambda _s, path: opened.append(Path(path)))

    def fill(form, name):
        form._m_customer.set(name)
        form._line_items[:] = [LineItem("Work", 1, 10000, 21.0)]
        form._refresh_items()

    def make(form):
        before = len(opened)
        form._generate_invoice()
        until(lambda: len(opened) > before)
        QTest.qWait(30)
        return opened[-1]
    make.fill, make.opened = fill, opened
    return make


def switch(env, on, *answers):
    """Test mode, by its button in Settings. What the page says of it."""
    env.hub.openSettings("", "Business")
    page = env.hub.frames.settings
    env.answers.next = list(answers) if on else [0, *answers]
    page.press("business/test-mode", "on" if on else "off")
    said = page._said
    page.close()
    QTest.qWait(30)
    return said


def debug_folder(env):
    return Path(env.manager.state.config.resolve_boekhouding_base()) / "_DEBUG"


def test_an_invoice_under_way_when_test_mode_goes_on(business, makes):
    """Florian, 2026-12-25: it was in the folder _DEBUG, the banner went on saying 0, and the folder stayed afterwards."""
    env, year = business, datetime.now().year
    env.hub.business.go("compose")
    form, before = env.manager.sections["compose"], env.registry.get_next_preview(year)
    makes.fill(form, "Half a test")
    switch(env, True)
    pdf = makes(form)
    assert debug_folder(env) in pdf.parents and env.registry.get_next_preview(year) == before + 1
    assert "1 test PDF" in env.manager.debug_banner.text.get()
    (pdf.parent / ".DS_Store").write_bytes(b"Finder looked in here")
    switch(env, False)
    assert not pdf.exists() and not debug_folder(env).exists()
    assert env.registry.get_next_preview(year) == before


@pytest.mark.parametrize("opened_first", [True, False])
def test_the_invoice_window_of_a_project_knows_of_test_mode(business, makes, opened_first):
    """It has its own connection to the books, and Business another."""
    from qml_hub import tkqt
    invoice_window = tkqt.load("ui_contact_roles").invoice_window
    env, year = business, datetime.now().year
    before = env.registry.get_next_preview(year)
    if not opened_first:
        switch(env, True)
    form = invoice_window(tkqt.desk(), type(env.manager.state)())
    makes.fill(form, "From a project")
    if opened_first:
        switch(env, True)
    pdf = makes(form)
    assert debug_folder(env) in pdf.parents, "not with the real invoices"
    assert "1 test PDF" in env.manager.debug_banner.text.get()
    switch(env, False)
    assert not pdf.exists() and not debug_folder(env).exists() and env.registry.get_next_preview(year) == before


def test_what_is_open_follows_test_mode(business, makes):
    """The next number and the button in Compose; and what was filled in for a test isn't made real unnoticed."""
    env, year = business, datetime.now().year
    env.hub.business.go("compose")
    form, before = env.manager.sections["compose"], env.registry.get_next_preview(year)
    shows = lambda: (form._m_next_var.get().split()[0], form._make.cget("text").split("Generate ")[1])
    switch(env, True)
    makes.fill(form, "Test one")
    makes(form)
    assert shows() == (f"#{before + 1:03d}", "test PDF")
    makes.fill(form, "Test two")
    switch(env, False)
    assert shows() == (f"#{before:03d}", "PDF"), "at once, also when Compose was open"
    made = len(makes.opened)
    env.answers.next = [1]
    form._generate_invoice()
    QTest.qWait(50)
    assert len(makes.opened) == made and env.registry.get_next_preview(year) == before, "Cancel"
    form._m_next_var.set("#999")                    # what it shows is never what it uses
    env.answers.next = [0]
    pdf = makes(form)
    row = env.registry.get_invoice(year, before)
    assert row["customer_name"] == "Test two" and row["pdf_path"] == str(pdf) and "_DEBUG" not in pdf.parts
    makes.fill(form, "Nothing to ask")
    env.answers.next = []
    form._reset_manual()
    env.registry.delete_invoice(row["id"])
    pdf.unlink()


def test_a_new_invoice_is_of_the_year_of_its_date_and_of_its_project(business, makes):
    """Also while another year is looked at. And a click says that it is not for that project."""
    import project_context
    env, year = business, datetime.now().year
    form = env.manager.sections["compose"]
    env.hub.business.go("compose")
    env.manager.state.set_year(year - 1)
    env.manager.set_project_context(A)
    assert form._linked.winfo_ismapped() and "Poster 2026" in form._linked_text.get()
    made = []
    for name in ("Linked", "Not linked"):
        makes.fill(form, name)
        if made:
            env.manager.set_project_context(B)
            form._unlink()
            env.manager.set_project_context(B)
            assert not form._linked.winfo_ismapped() and form._customer()["name"] == name
        pdf = makes(form)
        row = max(env.registry.list_invoices(year=year), key=lambda r: r["sequence"])
        assert (row["customer_name"], row["year"]) == (name, year)
        made.append((row["id"], pdf))
        env.manager.set_project_context(None)
    linked = [project_context.invoices_for(p["id"], env.registry.db_path) for p in (A, B)]
    assert [[i["id"] for i in found] for found in linked] == [[made[0][0]], []]
    for invoice, pdf in reversed(made):
        env.registry.delete_invoice(invoice)
        pdf.unlink()
    env.manager.state.set_year(year)
    form._reset_manual()


def test_a_failed_pdf_uses_no_number(business, makes, monkeypatch):
    from invoice_manager.core.pdf_export import PdfExportError
    env, year, said = business, datetime.now().year, []
    env.hub.business.go("compose")
    form, before = env.manager.sections["compose"], env.registry.get_next_preview(year)
    module = sys.modules[type(form).__module__]

    def fails(*_a, **_k):
        raise PdfExportError("LibreOffice isn't there")
    monkeypatch.setattr(module, "odt_to_pdf", fails)
    monkeypatch.setattr(module.messagebox, "showerror", lambda _title, text, **_k: said.append(text))
    makes.fill(form, "Fails")
    form._generate_invoice()
    until(lambda: said)
    QTest.qWait(30)
    assert "free again" in said[0] and env.registry.get_next_preview(year) == before
    assert form._customer()["name"] == "Fails" and form._line_items, "to try again"
    form._reset_manual()


def test_a_number_of_another_computer_is_asked_about(business, makes):
    env, year = business, datetime.now().year
    env.hub.business.go("compose")
    form, number = env.manager.sections["compose"], env.registry.get_next_preview(year)
    folder = Path(env.manager.state.config.resolve_boekhouding_base()) / str(year) / "Q1" / "Uitgaand"
    folder.mkdir(parents=True, exist_ok=True)
    other = folder / f"FD_{year % 100}0102_Factuur{number:03d}_Elsewhere.pdf"
    other.write_bytes(b"%PDF")
    makes.fill(form, "Twice")
    env.answers.next = [1]
    form._generate_invoice()
    QTest.qWait(60)
    assert env.registry.get_next_preview(year) == number
    other.unlink()
    form._reset_manual()


def test_voided_and_unfinished_do_not_count_and_search_works(business):
    env, year = business, datetime.now().year
    env.manager.navigate("dashboard")
    board, section = env.manager.sections["dashboard"], env.manager.sections["outgoing"]
    before = board._ytd_var.get()
    today = {"company_key": "FD", "invoice_date": f"{datetime.now():%Y-%m-%d}", "source": "manual",
             "line_items": [{"description": "Work", "quantity": 1, "unit_price_cents": 99900, "vat_rate": 21.0}]}
    halfway = env.registry.reserve_and_return_row(year, {**today, "customer_name": "Halfway"})
    board.reload()
    assert board._ytd_var.get() == before
    env.manager.navigate("outgoing")
    section._tree.selection_set(str(halfway["id"]))
    QTest.qWait(60)
    about = env.hub.business.details
    assert about["warns"] and "delete" in [b["command"] for b in about["usual"]]
    section._search.set("halfw")
    shown = [section._tree.item(k, "values")[2] for c in section._tree.get_children() for k in section._tree.get_children(c)]
    section._search.set("")
    assert shown == ["Halfway"]
    env.registry.void_invoice(halfway["id"], "Test")
    board.reload()
    assert board._ytd_var.get() == before
    env.registry.delete_invoice(halfway["id"])
    section.reload()
    assert not env.warnings, env.warnings[:3]


def test_incoming_reads_again_for_another_year_and_names_a_scan(business, monkeypatch, tmp_path):
    env, year = business, datetime.now().year
    section = env.manager.sections["incoming"]
    scanner = sys.modules["invoice_manager.incoming_scanner"]
    for module in {scanner, sys.modules[type(section).__module__]}:
        monkeypatch.setattr(module, "BOEKHOUDING_ROOT", tmp_path)
    folder = tmp_path / str(year - 1) / "Q3" / "Binnenkomend"
    folder.mkdir(parents=True)
    (folder / f"FAC_{(year - 1) % 100}-07-03_Google.pdf").write_bytes(b"x")
    (folder / "scan0042.pdf").write_bytes(b"x")
    found = lambda: [v for v in (section._tree.item(k, "values") for c in section._tree.get_children() for k in section._tree.get_children(c)) if v[4]]
    env.manager.navigate("incoming")
    env.manager.state.set_year(year - 1)
    section._set_quarter("q3")
    assert len(found()) == 1
    env.manager.state.set_year(year)
    section._set_quarter("q3")
    assert found() == []
    env.manager.state.set_year(year - 1)
    section._view_var.set("Naming")
    row = next(k for k in section._tree.get_children() if section._tree.item(k, "values")[1] == "scan0042.pdf")
    section._tree.selection_set(row)
    QTest.qWait(40)
    env.answers.next = ["Bakkerij Jan", "31-02-2026", 0]
    section._name_by_hand()
    assert (folder / "scan0042.pdf").exists(), "no such day"
    section._tree.selection_set(next(k for k in section._tree.get_children() if section._tree.item(k, "values")[1] == "scan0042.pdf"))
    env.answers.next = ["Bakkerij Jan", f"18/09/{year - 1}", 0]
    section._name_by_hand()
    assert (folder / f"FAC_{(year - 1) % 100}-09-18_BakkerijJan.pdf").exists() and not (folder / "scan0042.pdf").exists()
    section._view_var.set("Vendors")
    env.manager.state.set_year(year)


def test_test_mode_waits_for_an_invoice_that_is_being_made(business, makes, monkeypatch):
    from invoice_manager.core import debug_mode
    env, said = business, []
    monkeypatch.setattr(debug_mode, "BUSY", "Busy.")
    env.hub.business.go("compose")
    form = env.manager.sections["compose"]
    makes.fill(form, "Slow")
    env.meanwhile = lambda: said.append(debug_mode.ORDER_LOCK.locked())
    pdf = makes(form)
    assert said == [True] and "_DEBUG" not in pdf.parts
    row = max(env.registry.list_invoices(year=datetime.now().year), key=lambda r: r["sequence"])
    env.registry.delete_invoice(row["id"])
    pdf.unlink()


def test_files_of_an_earlier_test_can_go(business, monkeypatch):
    from qml_hub import settings_pages
    env, gone = business, []
    old = debug_folder(env) / "2026" / "Q4" / "Uitgaand" / "FAC_old.pdf"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"%PDF")
    monkeypatch.setattr(settings_pages, "to_trash", lambda paths: gone.extend(paths) or [Path(p).unlink() for p in paths] and [])
    env.hub.openSettings("", "Business")
    page = env.hub.frames.settings
    page.ui.forget("tests") if hasattr(page, "ui") else page.forget("tests")
    page.draw()
    until(lambda: any(r["id"] == "business/test-files" for r in page.rows_.rows))
    page.press("business/test-files", "remove")
    assert gone == [str(old)] and not debug_folder(env).exists()
    page.close()


def test_a_removed_project_leaves_its_own_windows(env):
    """Its folder was deleted: its pop-out closes, and its record says that it is gone."""
    import shutil
    from PySide6.QtGui import QGuiApplication
    project = make(env, name="Removed here")
    pid = project["id"]
    env.window.metaObject().invokeMethod(env.window, "openDeck", Q_ARG("QVariant", pid))
    record = env.tracker.open_project_record(pid)
    QTest.qWait(100)
    shutil.rmtree(project["path"])
    env.answers.next = [1]
    record._open_project_folder()
    QTest.qWait(100)
    assert env.tracker.db.get_project_by_id(pid) is None and record.title() == "Project record"
    assert not [w for w in QGuiApplication.topLevelWindows() if w.title() == "Removed here" and w.isVisible()]
    record.destroy()
