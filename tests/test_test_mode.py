"""Test mode and the webshop: nothing that can change the live shop works, and new orders wait. Made-up shop, no network."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

from invoice_manager import wc_monitor  # noqa: E402
from invoice_manager.core import config, debug_mode, wc_bridge  # noqa: E402
from invoice_manager.core.registry import InvoiceRegistry  # noqa: E402

LOGIN = {"url": "https://shop.example.com", "consumer_key": "made-up", "consumer_secret": "made-up", "api_version": "wc/v3",
         "monitor_secret_key": "made-up"}


class Shop:
    """In place of requests: remembers what is asked, and answers like a shop."""
    def __init__(self):
        self.asked = []

    def _answer(self, how, url, **_more):
        self.asked.append((how, url))
        return SimpleNamespace(status_code=200, headers={"content-type": "application/pdf"}, content=b"%PDF", raise_for_status=lambda: None,
                               json=lambda: {"id": 900, "number": "900"})

    def __getattr__(self, how):
        return lambda url, **more: self._answer(how, url, **more)


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    shop = Shop()
    monkeypatch.setattr(wc_monitor.requests, "get", shop.get)
    registry = InvoiceRegistry(tmp_path / "invoices.sqlite")
    client = wc_monitor.WooCommerceClient.__new__(wc_monitor.WooCommerceClient)
    client.config = SimpleNamespace(config={"woocommerce": LOGIN, "filters": {"order_statuses": ["processing"]}})
    client.base_url, client.api_url, client.session = LOGIN["url"], LOGIN["url"] + "/api", shop
    bridge = wc_bridge.WooCommerceBridge(LOGIN)
    bridge.session = shop
    monitor = wc_monitor.OrderMonitor.__new__(wc_monitor.OrderMonitor)
    handled, said = {}, []
    monitor.__dict__.update(
        config=client.config, wc_client=client, global_registry=registry, db=None, callback=lambda text, _level: said.append(text), order_list_callback=None,
        doc_manager=SimpleNamespace(create_order_folder=lambda _o: tmp_path / "order", create_order_details_file=lambda *_a: None),
        tracker=SimpleNamespace(is_processed=lambda i: i in handled, mark_processed=lambda i, *_a: handled.update({i: True})))
    return SimpleNamespace(shop=shop, registry=registry, client=client, bridge=bridge, monitor=monitor, handled=handled, said=said, folder=tmp_path,
                           session=debug_mode.DebugSession(tmp_path / debug_mode.MARKER_NAME))


ORDER = {"id": 900, "number": "900", "status": "processing", "date_created": "2026-12-25T10:00:00", "billing": {"last_name": "Peeters"}, "line_items": [], "meta_data": []}


def by_hand(world, name="Not real"):
    return world.registry.reserve_and_return_row(2026, {"company_key": "FD", "invoice_date": "2026-12-25", "customer_name": name, "line_items": [], "source": "manual"})


def switch_on(world):
    debug_mode.enter(world.session, world.registry, world.folder / "copy.bak")


CHANGES = {
    "status": lambda w: w.client.update_order_status(900, "completed"),
    "number": lambda w: w.client.update_invoice_number(900, "12"),
    "order": lambda w: w.client.create_manual_order({}, []),
    "pdf": lambda w: w.client.download_invoice_pdf(900, w.folder / "x.pdf"),
    "bridge number": lambda w: w.bridge.update_invoice_number(900, "12"),
    "bridge order": lambda w: w.bridge.create_order({}, []),
    "bridge pdf": lambda w: w.bridge.download_invoice_pdf(900, w.folder / "x.pdf"),
}


@pytest.mark.parametrize("change", CHANGES)
def test_nothing_changes_the_shop(world, change):
    assert CHANGES[change](world) and world.shop.asked, "it works without test mode"
    world.shop.asked.clear()
    switch_on(world)
    assert not CHANGES[change](world) and not world.shop.asked


def test_a_new_order_waits_and_gets_its_own_number(world):
    world.client.get_all_orders = lambda: [ORDER]
    by_hand(world, "Real")
    switch_on(world)
    by_hand(world)
    world.monitor.check_orders()
    assert not world.monitor.process_order(ORDER)
    assert not world.handled and not world.shop.asked and not world.registry.get_by_source_ref("woocommerce", "900")
    assert any("wait" in line for line in world.said)
    debug_mode.perform_rollback(world.session, world.registry)
    world.monitor.check_orders()
    assert world.registry.get_by_source_ref("woocommerce", "900")["sequence"] == 2 and world.handled
    assert [how for how, _url in world.shop.asked] == ["put"]


def test_it_says_what_real_things_would_be_lost(world):
    kept = world.registry.create_contact({"display_name": "Known"})
    switch_on(world)
    by_hand(world)
    assert debug_mode.real_changes(world.session, world.registry) == "", "test invoices are no loss"
    world.registry.create_contact({"display_name": "New Client"})
    world.registry.import_existing_invoice(2026, 53, {"company_key": "3D", "invoice_date": "2026-12-25", "customer_name": "Peeters", "line_items": [],
                                                      "source": "woocommerce", "source_ref": "900"})
    said = debug_mode.real_changes(world.session, world.registry)
    assert "053 Peeters (order 900)" in said and "New Client" in said and "Known" not in said and kept


def test_a_marker_that_cannot_be_read_counts_as_on(world):
    (world.folder / debug_mode.MARKER_NAME).write_text("{", encoding="utf-8")
    assert debug_mode.is_on()


def test_it_does_not_start_halfway_an_order(world, monkeypatch):
    real = debug_mode.ORDER_LOCK
    monkeypatch.setattr(debug_mode, "ORDER_LOCK", SimpleNamespace(acquire=lambda timeout: False, release=real.release))
    with pytest.raises(debug_mode.DebugSessionError, match="being handled"):
        switch_on(world)
    assert not debug_mode.is_on() and not list(world.folder.glob("*.bak"))


def test_what_wasnt_counted_goes_too_and_real_files_stay(world):
    """A test PDF that only the books know, its e-invoice, and one of a real invoice from before."""
    def put(folder, row):
        pdf = world.folder / folder / f"{row['sequence']}.pdf"
        pdf.parent.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(b"%PDF")
        world.registry.finalize_invoice(row["id"], str(pdf))
        return pdf
    real, odd = put("2026", by_hand(world, "Real")), put("_DEBUG/2026", by_hand(world, "Before, in the test folder"))
    switch_on(world)
    test, outside = put("_DEBUG/2026", by_hand(world)), put("2026", by_hand(world))
    test.with_suffix(".xml").write_bytes(b"<x/>")
    debug_mode.DebugSession(world.session.marker_path).record_pdf(world.folder / "elsewhere.pdf")
    assert world.session.created_pdfs == [world.folder / "elsewhere.pdf"], "another window has it at once"
    report = debug_mode.perform_rollback(world.session, world.registry, world.folder)
    assert not test.exists() and not test.with_suffix(".xml").exists()
    assert real.exists() and odd.exists() and outside.exists(), "only what is surely of the test"
    assert "1 other file(s) stayed" in report and not world.session.is_active()


def test_it_does_not_stop_halfway_an_invoice(world, monkeypatch):
    switch_on(world)
    monkeypatch.setattr(debug_mode, "ORDER_LOCK", SimpleNamespace(acquire=lambda timeout: False, release=lambda: None))
    assert "still on" in debug_mode.perform_rollback(world.session, world.registry) and world.session.is_active()
