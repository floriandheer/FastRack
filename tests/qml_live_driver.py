"""The Qt hub really started, as its icon starts it: with the folder sync, the profile backup and the WooCommerce monitor on.
test_qml_live.py runs this in a process of its own.

    python qml_live_driver.py <port of the pretend shop> <report.json>

Walled in like the tools (qml_tool_driver.py), on a temporary profile and work folder, and the only other computer it can
reach is the pretend shop on this one. Then it goes through Business with the mouse, and leaves for the old hub.
"""
import json
import logging
import os
import runpy
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "modules")]


def main():
    port, out = int(sys.argv[1]), Path(sys.argv[2])
    import qml_tool_driver as driver
    assert driver.inside(os.environ["FASTRACK_APPDATA"]) and driver.inside(Path.home()), "this needs a temporary profile"
    sys.dont_write_bytecode = True
    import qt_setup
    qt_setup.add_path()
    qt_setup.start = lambda args: report.update(then=[Path(a).name for a in args])
    from PySide6.QtCore import QPointF, Qt, QTimer
    from PySide6.QtTest import QTest
    report = {"errors": [], "said": [], "opened": [], "asked": [], "log": [], "blocked": driver.blocked}
    os.startfile = lambda path, *_a: report["opened"].append(str(path))

    def wall(event, args):
        if event == "socket.getaddrinfo" and args[0] == "127.0.0.1" or event == "socket.connect" and args[1] == ("127.0.0.1", port):
            return
        driver.wall(event, args)

    class Said(logging.Handler):
        def emit(self, record):
            if record.levelno >= logging.WARNING:
                report["said"].append(self.format(record))
    logging.getLogger().addHandler(Said())

    # What a real start only does after a minute, and what needs LibreOffice.
    import profile_backup
    profile_backup.AutoBackup.FIRST_CHECK_MS = 1500
    from invoice_manager.core import pdf_export

    def to_pdf(odt, folder, **_options):
        pdf = Path(folder) / f"{Path(odt).stem}.pdf"
        pdf.write_bytes(b"%PDF-1.4\n")
        return pdf
    pdf_export.odt_to_pdf = to_pdf
    sys.addaudithook(wall)

    from qml_hub import tkqt
    from qml_hub.hub import Hub
    answers, business = [], None

    def answer(kind, title, message, _initial):
        report["asked"].append(f"{title}: {message}")
        if kind == "text":
            return answers.pop(0)
        return 0        # yes, or OK

    def until(check, what, seconds=8):
        end = time.monotonic() + seconds
        while not check():
            if time.monotonic() > end:
                raise AssertionError(f"waited {seconds} s for: {what}")
            QTest.qWait(15)
            time.sleep(0.005)       # the threads want Python too

    def every(widget):
        yield widget
        for kid in widget.winfo_children():
            yield from every(kid)

    def find(text, kind=None):
        """The first widget with this text, in a window or else in Business."""
        for top in reversed([business.window, *tkqt._shown]):
            for w in every(top):
                if (kind is None or isinstance(w, kind)) and w.winfo_ismapped() and text in str(w._text() if hasattr(w, "_text") else ""):
                    return w
        raise LookupError(text)

    def click(widget):
        item, (w, h) = widget._item, widget._rect[2:]
        QTest.mouseClick(item.window(), Qt.LeftButton, Qt.NoModifier, item.mapToScene(QPointF(w / 2, h / 2)).toPoint())
        QTest.qWait(80)

    def shot(name):
        QTest.qWait(200)
        tkqt.front().grabWindow().save(str(out.with_name(f"{name}.png")))

    def drive(hub):
        nonlocal business
        business, hub.dialogs.auto = hub.business, answer
        tree = lambda: hub.business.section._tree
        rows = lambda: [tree().item(i, "values") for i in tree().get_children()]
        books = Path(os.environ["BOOKS"])
        year = time.localtime().tm_year

        # ----- behind the first page
        until(lambda: len(hub.tracker.db.get_all_projects()) >= 2, "the folders on disk to be projects")
        report["projects"] = sorted(Path(p["path"]).name for p in hub.tracker.db.get_all_projects())
        until(lambda: any("Profile backed up" in r["line"] for r in hub._log.rows), "the profile backup")

        # ----- the shop
        hub.select("BUSINESS", False)
        QTest.qWait(200)
        manager = hub.business.invoice_manager
        manager.navigate("orders")
        until(lambda: len(rows()) == 3, "the orders")
        until(lambda: len(manager.state.wc_monitor().tracker.processed_orders) == 3, "their folders")
        click(find("Refresh now"))
        until(lambda: all(r[7] for r in rows()), "a tick for every folder")
        report["orders"] = [list(r) for r in rows()]
        report["badge"] = [w._text().strip() for w in every(manager.sidebar) if isinstance(w, tkqt.Label) and w._text().strip().isdigit()]
        first = next(i for i in tree().get_children() if tree().item(i, "values")[0] == "1042")
        tree().selection_set(first)
        QTest.qWait(100)
        shot("orders")
        click(find("Open folder"))
        click(find("View invoice"))
        until(lambda: any(p.endswith("Invoice_1042.pdf") for p in report["opened"]), "the invoice from the shop")
        answers.append("77")
        click(find("Change invoice #"))
        until(lambda: "Updated #1042" in manager.sections["orders"]._log.get("1.0", "end"), "the shop to take the number")
        click(find("Apply"))
        until(lambda: any(r[0] == "1042" and r[5] == "completed" for r in rows()), "the shop to take the status")
        click(find("File quarter invoices"))
        QTest.qWait(150)
        shot("quarter")
        click(find("Run", tkqt.Button))
        until(lambda: "Quarter done" in manager.sections["orders"]._log.get("1.0", "end"), "the quarter to be filed")
        report["activity"] = manager.sections["orders"]._log.get("1.0", "end")

        # ----- Outgoing: from the shop, by year and by company
        manager.navigate("outgoing")
        QTest.qWait(150)
        click(find("Sync WC"))
        until(lambda: any(a.startswith("Sync from WooCommerce — done") for a in report["asked"]), "the sync")
        outgoing = lambda: [" ".join(str(v) for v in tree().item(kid, "values")) for top in tree().get_children() for kid in (top, *tree().get_children(top))]
        report["outgoing"] = outgoing()
        shot("outgoing")
        company, years = manager.topbar.company_cb, manager.topbar.year_cb
        company._chosen("HV")
        QTest.qWait(100)
        report["only_hv"] = outgoing()
        company._chosen("All")
        until(lambda: str(year - 1) in years.cget("values"), "last year in the list")
        years._chosen(str(year - 1))
        QTest.qWait(100)
        report["last_year"] = outgoing()
        years._chosen(str(year))
        QTest.qWait(100)

        # ----- Compose: in the shop, by hand, and in debug mode
        manager.navigate("compose")
        QTest.qWait(150)
        compose = manager.sections["compose"]
        click(find("WooCommerce project"))
        for key, value in dict(first_name="An", last_name="Voorbeeld", email="an@example.com", city="Gent").items():
            compose._wc_fields[key].set(value)
        compose._wc_desc.set("Lamp on request")
        compose._wc_amount.set("120,50")
        compose._wc_folder.set(os.environ["PROJECT"])
        shot("compose_shop")
        click(find("Create invoice"))
        until(lambda: compose._wc_status.get().startswith("✓ Filed"), "the order and its invoice")
        report["shop_invoice"] = compose._wc_status.get()

        def by_hand(name):
            click(find("Manual invoice"))
            compose._m_customer.set(name)
            from invoice_manager.core.models import LineItem
            compose._line_items.append(LineItem(description="Work", quantity=1, unit_price_cents=10000, vat_rate=21.0))
            compose._refresh_items()
            before = len(report["opened"])
            click(find("Generate PDF"))
            until(lambda: len(report["opened"]) > before, "the invoice")
            return report["opened"][-1]
        report["by_hand"] = by_hand("Atelier Voorbeeld")
        count = lambda: len(manager.state.registry.list_invoices(limit=999))
        manager.navigate("settings")
        QTest.qWait(150)
        report["before_debug"] = count()
        find("Enter debug mode").invoke()
        QTest.qWait(100)
        shot("debug")
        report["banner"] = manager.debug_banner.winfo_ismapped()
        manager.navigate("compose")
        QTest.qWait(150)
        report["in_debug"] = by_hand("Not real")
        report["during_debug"], report["test_pdf"] = count(), Path(report["in_debug"]).exists()
        manager.navigate("settings")
        QTest.qWait(150)
        find("Exit debug mode", tkqt.Button).invoke()
        QTest.qWait(100)
        report["after_debug"], report["test_pdf_after"] = count(), Path(report["in_debug"]).exists()

        # ----- Incoming: a document gets its name from what is in it
        manager.navigate("incoming")
        incoming = manager.sections["incoming"]
        incoming._view_var.set("Naming")
        QTest.qWait(150)
        report["naming"] = [list(r) for r in rows()]
        click(find("unnamed file(s)"))
        until(lambda: incoming._rename_mode, "a name for the document", 25)
        report["preview"] = [list(r) for r in rows()]
        shot("incoming")
        click(find("Confirm rename"))
        report["incoming"] = sorted(p.name for p in books.glob("*/Q*/Binnenkomend/*"))
        report["log"] = [r["line"] for r in hub._log.rows]

        # ----- the way back, in Settings
        hub.openSettings("")
        QTest.qWait(300)
        shot("settings")
        button = find("Open the old FastRack")
        report.update(done=True, closing=time.time())
        click(button)

    started = Hub.start

    def start(self):
        started(self)

        def run():
            try:
                drive(self)
            except BaseException:
                report["errors"].append(traceback.format_exc())
                try:
                    shot("failed")
                    report["log"] = [r["line"] for r in self._log.rows]
                except Exception:
                    pass
                tkqt.main_window().close()
        QTimer.singleShot(0, run)
    Hub.start = start

    script = str(ROOT / "fastrack_hub.py")
    sys.argv = [script]
    try:
        runpy.run_path(script, run_name="__main__")
    except SystemExit as end:
        report["code"] = end.code
    except BaseException:
        report["errors"].append(traceback.format_exc())
    report["closed"], report["still_there"] = time.time(), driver.still_there()
    out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
