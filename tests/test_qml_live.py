"""The Qt hub really started (qml_live_driver.py), with everything it does in the background: the folder sync, the profile
backup and the WooCommerce monitor. The shop is a made-up one, in this process. Then Business is used with the mouse.

What it can't show: the real shop, LibreOffice (the PDF is made up) and the Startup Apps watcher, which has nothing to watch.
"""
import base64
import json
import os
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

pytest.importorskip("PySide6")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(ROOT), str(ROOT / "modules")) if p not in sys.path]
import qt_setup
from test_qml_tools import SCREENS

YEAR, MONTH = time.localtime().tm_year, time.localtime().tm_mon
QUARTER = (MONTH - 1) // 3 + 1
DAY = f"{YEAR}-{QUARTER * 3 - 2:02d}-01"        # the first day of this quarter


def pdf(*lines):
    """One page with this text."""
    page = "BT /F1 12 Tf 50 780 Td 16 TL " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"
    parts = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
             "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
             f"<< /Length {len(page)} >>\nstream\n{page}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, places = "%PDF-1.4\n", []
    for i, part in enumerate(parts, 1):
        places.append(len(out))
        out += f"{i} 0 obj\n{part}\nendobj\n"
    table = "".join(f"{place:010d} 00000 n \n" for place in places)
    return (f"{out}xref\n0 6\n0000000000 65535 f \n{table}trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{len(out)}\n%%EOF\n").encode("latin-1")


class Shop(BaseHTTPRequestHandler):
    """As much of WooCommerce as FastRack uses."""
    orders, changes = {}, []

    @classmethod
    def add(cls, number, first, last, city, total, status="processing", invoice=None, billing=None):
        meta = [{"key": "_wcpdf_invoice_number", "value": invoice}, {"key": "_wcpdf_invoice_date_formatted", "value": DAY}] if invoice else []
        cls.orders[9000 + number] = {
            "id": 9000 + number, "number": str(number), "status": status, "currency": "EUR", "currency_symbol": "€", "total": total,
            "date_created": f"{DAY}T10:00:00", "billing": {"first_name": first, "last_name": last, "city": city, "email": "x@example.com",
                                                           "address_1": "Kaai 1", "postcode": "9000", "country": "BE", **(billing or {})},
            "shipping": {}, "shipping_lines": [], "line_items": [{"name": "Lamp foot", "quantity": 1, "total": total}], "meta_data": meta}
        return cls.orders[9000 + number]

    def answer(self, body, kind="application/json"):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def known(self):
        if self.headers.get("Authorization") == "Basic " + base64.b64encode(b"ck_made_up:cs_made_up").decode():
            return True
        self.send_error(401)
        return False

    def do_GET(self):
        url, ask = urlparse(self.path), {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        if url.path == "/wp-admin/admin-ajax.php":
            if self.headers.get("X-Pipeline-Secret") != "made up":
                self.send_error(403)
            else:
                self.answer(pdf(f"Invoice for order {ask['order_id']}"), "application/pdf")
        elif self.known():
            wanted = ask.get("status", "").split(",")
            self.answer([o for o in self.orders.values() if wanted in ([""], ["any"]) or o["status"] in wanted] if ask.get("page", "1") == "1" else [])

    def do_PUT(self):
        if self.known():
            order, new = self.orders[int(self.path.rsplit("/", 1)[1])], json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.changes.append((order["number"], dict(new)))
            for meta in new.pop("meta_data", []):
                order["meta_data"] = [m for m in order["meta_data"] if m["key"] != meta["key"]] + [meta]
            order.update(new)
            self.answer(order)

    def do_POST(self):
        if self.known():
            new = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            order = self.add(1099, "", "", "", new["line_items"][0]["total"], new["status"], "88", new["billing"])
            self.changes.append(("new", new))
            self.answer(order)

    def log_message(self, *_a):
        pass


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    folder = tmp_path_factory.mktemp("live")
    profile, home, work, books = (folder / n for n in ("profile", "home", "work", "books"))
    project = work / "Visual/2026-03-01_Voorbeeld_Lamp"
    incoming = books / f"{YEAR}/Q{QUARTER}/Binnenkomend"
    for path in (profile / "global_invoice", profile / "wc_monitor", home, project, work / "Photo/2026-04-02_Ghent_Evening/RAW",
                 work / "Realtime", work / "_Sandbox", folder / "archive", folder / "software", incoming):
        path.mkdir(parents=True)
    from invoice_manager import incoming_scanner
    from invoice_manager.core.registry import InvoiceRegistry
    vendor, words = sorted((v, w) for v, w in incoming_scanner._load_keyword_map().items() if all(k.isascii() and "(" not in k for k in w))[0]
    (incoming / "scan 001.pdf").write_bytes(pdf(*words, f"Invoice date: 05/{QUARTER * 3 - 2:02d}/{YEAR}", "Total 12,00 EUR"))
    registry = InvoiceRegistry(books / "invoices.sqlite")
    for company, name, year in (("FD", "Atelier Vorig", YEAR - 1), ("HV", "Zaal Twee", YEAR)):
        row = registry.reserve_and_return_row(year, {
            "company_key": company, "invoice_date": f"{year}{DAY[4:]}", "customer_name": name, "source": "manual", "source_ref": "",
            "line_items": [{"description": "Work", "quantity": 1, "unit_price_cents": 90000, "vat_rate": 21.0}]})
        (books / f"{name}.pdf").write_bytes(pdf(name))
        registry.finalize_invoice(row["id"], str(books / f"{name}.pdf"))

    Shop.orders, Shop.changes = {}, []
    Shop.add(1041, "Jan", "Peeters", "Gent", "20.00", "completed", "12")
    Shop.add(1042, "Mia", "Test", "Aalst", "35.00")
    Shop.add(1043, "Bo", "Proef", "Brugge", "15.00")
    shop = ThreadingHTTPServer(("127.0.0.1", 0), Shop)
    threading.Thread(target=shop.serve_forever, daemon=True).start()
    port = shop.server_address[1]

    (profile / "config.json").write_text('{"scripts": {}}')
    (profile / "rack_config.json").write_text(json.dumps({
        "drives": {"work": str(work), "active_base": str(work), "archive_base": str(folder / "archive")},
        "business": {"boekhouding_base": str(books), "invoice_db_path": str(books / "invoices.sqlite"), "soffice_path": ""},
        "software_sync": {"mapped_software_path": str(folder / "software"), "launchers_base_path": str(folder / "software")},
        "profile_backup": {"enabled": True, "folder": str(folder / "backups"), "keep": 5}}))
    (profile / "global_invoice/config.json").write_text((ROOT / "modules/invoice_manager/core/config.json.example").read_text(encoding="utf-8"),
                                                        encoding="utf-8")
    (profile / "wc_monitor/config.json").write_text(json.dumps({"woocommerce": {
        "url": f"http://127.0.0.1:{port}", "consumer_key": "ck_made_up", "consumer_secret": "cs_made_up", "api_version": "wc/v3",
        "monitor_secret_key": "made up"}}))
    (folder / "screens.json").write_text(json.dumps({"screens": [SCREENS[0]]}))
    report = folder / "report.json"
    env = dict(os.environ, FASTRACK_APPDATA=str(profile), FASTRACK_SECRETS="memory", FASTRACK_PIPELINE_LAYOUT=str(profile / "pipeline_layout.json"),
               FASTRACK_DRAFTS_DIR=str(profile / "drafts"), USERPROFILE=str(home), HOME=str(home), LOCALAPPDATA=str(home),
               APPDATA=str(home), BOOKS=str(books), PROJECT=str(project), QT_QPA_PLATFORM="offscreen:configfile=screens.json",
               QT_QPA_FONTDIR="C:/Windows/Fonts",
               PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    env.pop("FASTRACK_INVOICE_DB", None)
    try:
        done = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "tests/qml_live_driver.py"), str(port), str(report)], cwd=folder,
                              env=env, timeout=75, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        shop.shutdown()
    assert report.exists(), done.stdout + done.stderr
    out = json.loads(report.read_text(encoding="utf-8"))
    out["changes"] = [tuple(c) for c in Shop.changes]
    out.update(ended=time.time(), folder=folder, books=books, project=project, vendor=vendor, output=done.stdout + done.stderr,
               exit=done.returncode)
    return out


def test_it_runs(run):
    assert run["errors"] == [], f"{run['errors'][0]}\n{run['output'][-3000:]}"
    assert run["done"]


def test_behind_the_first_page(run):
    """The folders on disk became projects, and the profile was backed up."""
    assert {"2026-03-01_Voorbeeld_Lamp", "2026-04-02_Ghent_Evening"} <= set(run["projects"])
    assert any(p.is_file() for p in (run["folder"] / "backups").rglob("*")), "no backup"


def test_orders(run):
    assert [r[0] for r in run["orders"]] == ["1041", "1042", "1043"] and run["badge"] == ["2"]
    folders = {p.name.rsplit("_", 1)[1]: p for p in (run["folder"] / "work/Physical/Order").iterdir()}
    assert sorted(folders) == ["1041", "1042", "1043"]
    assert (folders["1042"] / "_LIBRARY/Invoice_1042.pdf").read_bytes().startswith(b"%PDF")
    assert run["opened"][0] == str(folders["1042"])
    numbers = [(n, meta["value"]) for n, new in run["changes"] for meta in new.get("meta_data", ()) if meta["key"] == "_wcpdf_invoice_number"]
    assert {n for n, _value in numbers} == {"1042", "1043"} and ("1042", "77") in numbers      # 1041 already had one
    assert ("1042", {"status": "completed"}) in run["changes"]


def test_outgoing_by_year_and_company(run):
    assert any("Zaal Twee" in r for r in run["outgoing"]) and any("Peeters" in r for r in run["outgoing"])
    assert any("Zaal Twee" in r for r in run["only_hv"]) and not any("Peeters" in r for r in run["only_hv"])
    assert any("Atelier Vorig" in r for r in run["last_year"]) and not any("Zaal Twee" in r for r in run["last_year"])


def test_invoices_in_the_shop_and_by_hand(run):
    assert ("new", "120.50") in [(n, new["line_items"][0]["total"]) for n, new in run["changes"] if n == "new"]
    assert "Voorbeeld" in run["shop_invoice"] and Path(run["by_hand"]).exists()
    assert list((run["project"] / "03_Outgoing").iterdir()), "nothing in the project's own folder"


def test_debug_mode_leaves_nothing(run):
    assert run["banner"] and "_DEBUG" in run["in_debug"] and run["test_pdf"]
    assert run["during_debug"] == run["before_debug"] + 1
    assert run["after_debug"] == run["before_debug"] and not run["test_pdf_after"]


def test_incoming_gets_its_name(run):
    assert len(run["incoming"]) == 1 and run["incoming"][0] != "scan 001.pdf"
    assert run["incoming"][0].startswith(f"FAC_{YEAR % 100:02d}-"), run["preview"]


def test_it_closes(run):
    assert run["exit"] == 0 and run["ended"] - run["closing"] < 4
    assert run["still_there"] == [], "this should go before the process ends"
    assert run["then"] == [qt_setup.OLD_HUB.name], "which the button in Settings asked for"
    looks = "subst|Get-Module|-Action query"        # Settings, at the drives and at Startup Apps
    assert [b for b in run["blocked"] if not re.search(looks, b)] == []
    assert [t for t in run["said"] if not re.search("Monitoring stopped|subst", t)] == []
