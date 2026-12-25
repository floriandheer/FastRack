"""The e-invoice file (invoice_manager/core/ubl.py) and marking an invoice as sent. Made-up companies and numbers only.

The official Peppol rules aren't in here, they need Saxon. After a change of ubl.py, check a file with them:
https://docs.peppol.eu/poacc/billing/3.0/ (rules) or any Peppol validator online, with a made-up invoice.
"""
import base64
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

from invoice_manager.core import ubl  # noqa: E402
from invoice_manager.core.models import Company  # noqa: E402
from invoice_manager.core.registry import InvoiceRegistry  # noqa: E402

NS = {"cbc": ubl.CBC, "cac": ubl.CAC}
SELLER, BUYER = "BE 0123.456.749", "BE0987654394"       # made up; only the check digits are right


def company(**changes):
    return Company(**{"key": "FD", "display_name": "Studio", "legal_name": "Test Person", "vat": SELLER, "address_lines": ["Kaai 1", "9000 Gent"],
                      "output_prefix": "FD", "iban": "BE68 5390 0754 7034", "bic": "GKCCBEBB", **changes})


def line(price, quantity=1.0, vat=21.0, text="Work"):
    return {"description": text, "quantity": quantity, "unit_price_cents": price, "vat_rate": vat}


@pytest.fixture
def registry(tmp_path):
    return InvoiceRegistry(tmp_path / "invoices.sqlite")


def invoice(registry, *lines, **changes):
    draft = {"company_key": "FD", "invoice_date": "2026-12-25", "customer_name": "Klant & Co", "customer_vat": BUYER,
             "customer_address": "Straat 2\n1000 Brussel", "line_items": list(lines) or [line(10000)], "source": "manual", **changes}
    row = registry.reserve_and_return_row(2026, draft)
    registry.finalize_invoice(row["id"], "")
    return registry.get_by_id(row["id"])


def test_the_file_says_what_the_invoice_says(registry, tmp_path):
    inv = invoice(registry, line(3333, 1.5), line(1999, 3, 6.0), line(-1050, text="Discount"), expense_items=[line(1234, 1, 6.0, "Train")])
    pdf = tmp_path / "FD_Factuur001.pdf"
    pdf.write_bytes(b"%PDF made up")
    root = ET.fromstring(ubl.build(inv, company(), pdf))
    get = lambda path: root.findtext(path, namespaces=NS)
    assert get("cbc:ID") == "001" and get("cac:PaymentMeans/cbc:PaymentID") == "001"
    assert (get("cbc:IssueDate"), get("cbc:DueDate")) == ("2026-12-25", "2027-01-24")
    cents = lambda path: round(float(get(path)) * 100)
    assert cents("cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount") == inv["subtotal_cents"]
    assert cents("cac:TaxTotal/cbc:TaxAmount") == inv["vat_cents"]
    assert cents("cac:LegalMonetaryTotal/cbc:PayableAmount") == inv["total_cents"]
    assert [e.text for e in root.iterfind("cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent", NS)] == ["6", "21"]
    assert [e.text for e in root.iterfind("cac:InvoiceLine/cbc:InvoicedQuantity", NS)] == ["1.5", "3", "-1", "1"]
    assert all(float(e.text) >= 0 for e in root.iterfind("cac:InvoiceLine/cac:Price/cbc:PriceAmount", NS))
    buyer = "cac:AccountingCustomerParty/cac:Party/"
    assert get(buyer + "cbc:EndpointID") == "0987654394" and get(buyer + "cac:PostalAddress/cbc:PostalZone") == "1000"
    assert base64.b64decode(get("cac:AdditionalDocumentReference/cac:Attachment/cbc:EmbeddedDocumentBinaryObject")) == b"%PDF made up"


@pytest.mark.parametrize("changes, lines, says", [
    ({"customer_vat": ""}, [], "no VAT number"),
    ({"customer_vat": "BE0123456789"}, [], "isn't a Belgian VAT number"),
    ({"customer_vat": "NL123456789B01"}, [], "isn't a Belgian VAT number"),
    ({"source": "woocommerce", "source_ref": "1"}, [], "webshop"),
    ({}, [line(1000, vat=0.0)], "without VAT"),
    ({}, [line(-1000)], "credit note"),
])
def test_it_says_why_it_cannot_be_made(registry, changes, lines, says):
    with pytest.raises(ubl.EInvoiceError, match=says):
        ubl.build(invoice(registry, *lines, **changes), company())


@pytest.mark.parametrize("changes", [{"vat": "BE 0000.000.000"}, {"iban": ""}, {"iban": "BE00 0000 0000 0001"}])
def test_the_company_must_be_filled_in(registry, changes):
    with pytest.raises(ubl.EInvoiceError, match="companies file"):
        ubl.build(invoice(registry), company(**changes))


@pytest.mark.parametrize("lines, parts", [
    (["Kaai 1", "9000 Gent", "Belgium"], ("Kaai 1", "9000", "Gent")),
    (["Kaai 1, 9000 Gent"], ("Kaai 1", "9000", "Gent")),
    (["t.a.v. An", "Kaai 1", "B-9000 Sint-Amandsberg"], ("t.a.v. An, Kaai 1", "9000", "Sint-Amandsberg")),
    (["Somewhere"], ("Somewhere", "", "")),
])
def test_address(lines, parts):
    assert ubl.split_address(lines) == parts


def test_sent_is_beside_the_invoice_and_keeps_its_number(registry):
    inv = invoice(registry)
    registry.mark_sent(inv["id"])
    assert list(registry.sent_dates()) == [inv["id"]] and registry.get_by_id(inv["id"]) == inv
    with pytest.raises(ValueError, match="sent"):
        registry.delete_invoice(inv["id"])
    registry.mark_not_sent(inv["id"])
    assert registry.sent_dates() == {}
    registry.delete_invoice(inv["id"])
    assert registry.get_next_preview(2026) == 1


def test_a_backup_from_before_the_update_gets_the_new_table(registry, tmp_path):
    inv = invoice(registry)
    copy = registry.backup_db(tmp_path / "old.sqlite")
    old = InvoiceRegistry(copy)._connect()
    old.execute("DROP TABLE deliveries")
    old.execute("PRAGMA user_version = 3")
    old.close()
    registry.restore_db(copy)
    registry.mark_sent(inv["id"])
    assert list(registry.sent_dates()) == [inv["id"]]
