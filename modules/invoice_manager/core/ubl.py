"""An invoice as an e-invoice file: UBL 2.1 as Peppol wants it (BIS Billing 3.0).

This makes the file and sends nothing, so any Peppol service can deliver it.
Number, amounts and due date are the ones on the PDF, which goes along inside.
Only for Belgian businesses, and only when every line has VAT: without VAT the
file has to say why, and an invoice doesn't know that.

tests/test_einvoice.py checks a file against the rules that are easy to break.
The official ones: https://docs.peppol.eu/poacc/billing/3.0/
"""

from __future__ import annotations

import base64
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .models import Company, LineItem

DUE_DAYS = 30               # as on the PDF (sections/compose.py)
CUSTOMIZATION = "urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0"
PROFILE = "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0"
BELGIAN_COMPANY = "0208"    # Peppol's name for the number of the Belgian company register
INVOICE = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
CAC = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
for _prefix, _uri in (("", INVOICE), ("cbc", CBC), ("cac", CAC)):
    ET.register_namespace(_prefix, _uri)


class EInvoiceError(ValueError):
    """It can't be made. The text says what is missing, for the user."""


def company_number(vat: str) -> Optional[str]:
    """The ten digits of a Belgian VAT number, or None when it isn't one."""
    text = re.sub(r"[\s.\-/]", "", vat or "").upper()
    match = re.fullmatch(r"(?:BE)?([01]?\d{9})", text)
    if not match:
        return None
    digits = match.group(1).zfill(10)
    return digits if 97 - int(digits[:8]) % 97 == int(digits[8:]) else None


def why_not(inv: Dict[str, Any], company: Company) -> str:
    """What stands in the way of an e-invoice, or "" when it can be made."""
    if inv.get("status") != "issued":
        return "Only an invoice that is made and not voided can be sent."
    if inv.get("source") != "manual":
        return "Only invoices made here can be sent like this, not those of the webshop or an older PDF."
    if not company_number(company.vat):
        return f"The VAT number of {company.display_name} in the companies file isn't right: {company.vat or 'it is empty'}."
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{8,30}", _iban(company)) or not _iban_fits(_iban(company)):
        return f"The account number of {company.display_name} in the companies file isn't right: {company.iban or 'it is empty'}."
    if not (inv.get("customer_vat") or "").strip():
        return "This invoice has no VAT number of the customer. Private customers don't get an e-invoice."
    if not company_number(inv["customer_vat"]):
        return f"{inv['customer_vat']} isn't a Belgian VAT number."
    items = _items(inv)
    if not items:
        return "This invoice has no lines."
    if any(item.vat_rate <= 0 for item in items):
        return "A line without VAT needs a reason in an e-invoice, and FastRack doesn't know it."
    if inv["total_cents"] <= 0:
        return "An invoice of nothing or less is a credit note, and FastRack can't make those yet."
    return ""


def build(inv: Dict[str, Any], company: Company, pdf: Optional[Path] = None) -> bytes:
    """The file. inv: a row of the registry. pdf: goes along inside, for a person to read."""
    problem = why_not(inv, company)
    if problem:
        raise EInvoiceError(problem)
    currency, number = inv.get("currency") or "EUR", f"{inv['sequence']:03d}"
    issued = date.fromisoformat(inv["invoice_date"][:10])
    items = _items(inv)

    root = ET.Element(f"{{{INVOICE}}}Invoice")
    _add(root, "cbc:CustomizationID", CUSTOMIZATION)
    _add(root, "cbc:ProfileID", PROFILE)
    _add(root, "cbc:ID", number)
    _add(root, "cbc:IssueDate", issued.isoformat())
    _add(root, "cbc:DueDate", (issued + timedelta(days=DUE_DAYS)).isoformat())
    _add(root, "cbc:InvoiceTypeCode", "380")
    if (inv.get("notes") or "").strip():
        _add(root, "cbc:Note", " ".join(inv["notes"].split()))
    _add(root, "cbc:DocumentCurrencyCode", currency)
    _add(root, "cbc:BuyerReference", inv["customer_name"])      # Peppol wants one, and no other is known
    if pdf is not None:
        document = _add(root, "cac:AdditionalDocumentReference")
        _add(document, "cbc:ID", number)
        _add(document, "cbc:DocumentDescription", "PDF")
        _add(_add(document, "cac:Attachment"), "cbc:EmbeddedDocumentBinaryObject", base64.b64encode(Path(pdf).read_bytes()).decode("ascii"),
             mimeCode="application/pdf", filename=Path(pdf).name)
    _party(_add(root, "cac:AccountingSupplierParty"), company.display_name, company.legal_name, company.vat, company.address_lines, company.email)
    _party(_add(root, "cac:AccountingCustomerParty"), inv["customer_name"], inv["customer_name"], inv["customer_vat"],
           (inv.get("customer_address") or "").splitlines(), inv.get("customer_email") or "")

    pay = _add(root, "cac:PaymentMeans")
    _add(pay, "cbc:PaymentMeansCode", "30", name="Credit transfer")
    _add(pay, "cbc:PaymentID", number)
    account = _add(pay, "cac:PayeeFinancialAccount")
    _add(account, "cbc:ID", _iban(company))
    _add(account, "cbc:Name", company.legal_name)
    if company.bic.strip():
        _add(_add(account, "cac:FinancialInstitutionBranch"), "cbc:ID", company.bic.replace(" ", ""))

    # VAT per line, as the registry and the PDF count it: a cent of difference with VAT over the sum is allowed.
    rates: Dict[float, List[int]] = {}
    for item in items:
        sums = rates.setdefault(item.vat_rate, [0, 0])
        sums[0] += item.line_subtotal_cents
        sums[1] += item.line_vat_cents
    net, vat = sum(s[0] for s in rates.values()), sum(s[1] for s in rates.values())
    if (net, vat, net + vat) != (inv["subtotal_cents"], inv["vat_cents"], inv["total_cents"]):
        raise EInvoiceError("The lines of this invoice don't add up to its total.")
    tax = _add(root, "cac:TaxTotal")
    _money(tax, "cbc:TaxAmount", vat, currency)
    for rate, (base, amount) in sorted(rates.items()):
        part = _add(tax, "cac:TaxSubtotal")
        _money(part, "cbc:TaxableAmount", base, currency)
        _money(part, "cbc:TaxAmount", amount, currency)
        _tax(part, "cac:TaxCategory", rate)
    total = _add(root, "cac:LegalMonetaryTotal")
    for name, cents in (("LineExtensionAmount", net), ("TaxExclusiveAmount", net), ("TaxInclusiveAmount", net + vat), ("PayableAmount", net + vat)):
        _money(total, f"cbc:{name}", cents, currency)
    for i, item in enumerate(items, 1):
        _line(root, i, item, currency)
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _items(inv: Dict[str, Any]) -> List[LineItem]:
    return [LineItem.from_dict(d) for d in [*(inv.get("line_items") or []), *(inv.get("expense_items") or [])]]


def _iban(company: Company) -> str:
    return re.sub(r"\s", "", company.iban).upper()


def _iban_fits(iban: str) -> bool:
    return int("".join(str(int(c, 36)) for c in iban[4:] + iban[:4])) % 97 == 1


def _add(parent: ET.Element, tag: str, text: Optional[str] = None, **attributes: str) -> ET.Element:
    prefix, _, local = tag.partition(":")
    child = ET.SubElement(parent, "{%s}%s" % ({"cbc": CBC, "cac": CAC}[prefix], local), attributes)
    child.text = text
    return child


def _money(parent: ET.Element, name: str, cents: int, currency: str) -> None:
    _add(parent, name, f"{'-' if cents < 0 else ''}{abs(cents) // 100}.{abs(cents) % 100:02d}", currencyID=currency)


def _tax(parent: ET.Element, name: str, rate: float) -> None:
    category = _add(parent, name)
    _add(category, "cbc:ID", "S")
    _add(category, "cbc:Percent", f"{rate:g}")
    _add(_add(category, "cac:TaxScheme"), "cbc:ID", "VAT")


def split_address(lines: List[str]) -> Tuple[str, str, str]:
    """(street, postcode, town) of an address as people write it: "Kaai 1", "9000 Gent", "Belgium"."""
    lines = [line.strip().rstrip(",") for line in lines if line.strip()]
    for i, line in enumerate(lines):
        # "Kaai 1, 9000 Gent" is one line too.
        match = re.fullmatch(r"(?:(.+?),\s*)?(?:B-?|BE-)?(\d{4})\s+(\D.*)", line)
        if match:
            street = ", ".join([*lines[:i], *filter(None, [match.group(1)])])
            return street, match.group(2), match.group(3)
    return ", ".join(lines), "", ""


def _party(parent: ET.Element, name: str, legal_name: str, vat: str, address: List[str], email: str) -> None:
    number = company_number(vat)
    party = _add(parent, "cac:Party")
    _add(party, "cbc:EndpointID", number, schemeID=BELGIAN_COMPANY)
    _add(_add(party, "cac:PartyName"), "cbc:Name", name)
    place, (street, postcode, town) = _add(party, "cac:PostalAddress"), split_address(address)
    for field, value in (("StreetName", street), ("CityName", town), ("PostalZone", postcode)):
        if value:
            _add(place, f"cbc:{field}", value)
    _add(_add(place, "cac:Country"), "cbc:IdentificationCode", "BE")
    tax = _add(party, "cac:PartyTaxScheme")
    _add(tax, "cbc:CompanyID", f"BE{number}")
    _add(_add(tax, "cac:TaxScheme"), "cbc:ID", "VAT")
    legal = _add(party, "cac:PartyLegalEntity")
    _add(legal, "cbc:RegistrationName", legal_name)
    _add(legal, "cbc:CompanyID", number, schemeID=BELGIAN_COMPANY)
    if email.strip():
        _add(_add(party, "cac:Contact"), "cbc:ElectronicMail", email.strip())


def _line(root: ET.Element, index: int, item: LineItem, currency: str) -> None:
    """A price can't be below zero there: something taken off is a negative number of them."""
    sign = -1 if item.unit_price_cents < 0 else 1
    line = _add(root, "cac:InvoiceLine")
    _add(line, "cbc:ID", str(index))
    _add(line, "cbc:InvoicedQuantity", f"{sign * item.quantity:.10f}".rstrip("0").rstrip("."), unitCode="C62")      # C62: one, a piece
    _money(line, "cbc:LineExtensionAmount", item.line_subtotal_cents, currency)
    what = _add(line, "cac:Item")
    words = " ".join(item.description.split()) or "-"
    if len(words) > 100:
        _add(what, "cbc:Description", words)
    _add(what, "cbc:Name", words[:100])
    _tax(what, "cac:ClassifiedTaxCategory", item.vat_rate)
    _money(_add(line, "cac:Price"), "cbc:PriceAmount", abs(item.unit_price_cents), currency)
