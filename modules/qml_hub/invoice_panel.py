"""What the panel on the right says about the invoice that is selected in Business > Outgoing, and what its buttons do.

Only a view of the list (invoice_manager/sections/outgoing.py): what a button does is done there, so there is one set of rules for
numbers, voiding and filing.
"""
from datetime import date

from invoice_manager.core.legacy_scanner import PATTERN_UNRECOGNISED
from invoice_manager.core.models import format_money

from .panel import button

FILES = {"filed": "PDF filed", "needs_dl": "PDF still in the webshop", "missing": "No PDF found", "voided": "Voided", "unfinished": "Not made"}
SOURCES = {"manual": "Made here", "woocommerce": "Webshop", "legacy_scan": "Imported PDF"}

HALFWAY = ("It has a number, but making its PDF failed. Delete it when that is possible: the next invoice gets its number. "
           "Otherwise void it, and make the invoice again in Compose.")


def day(text):
    try:
        return f"{date.fromisoformat((text or '')[:10]):%d-%m-%Y}"
    except ValueError:
        return text or ""


def facts(*pairs):
    return [{"label": label, "value": str(value)} for label, value in pairs if value]


def details(section):
    """name, about, green, usual, more, facts, lines, notes and warns of what is selected. {} when nothing is."""
    ids, old = section._selected_registry_ids(), section._selected_legacy_paths()
    if not ids and not old:
        return {}
    if len(ids) + len(old) > 1:
        return _several(section, ids, old)
    return _one(section, section._get_invoice(ids[0])) if ids else _old(section._legacy_path_to_obj.get(old[0]))


def _several(section, ids, old):
    rows = [r for r in map(section._get_invoice, ids) if r]
    total = sum(r["total_cents"] for r in rows if r.get("status") != "voided")
    first = _import(len(old)) if old and not ids else None
    return {"name": f"{len(ids) + len(old)} invoices", "about": "", "green": first, "usual": [], "more": [_import(len(old))] if old else [],
            "facts": facts(("Total", format_money(total) if rows else ""), ("Older PDFs", len(old) or "")), "lines": [], "notes": "", "warns": False}


def _import(count):
    return button("import", f"Import {count} into the list\u2026" if count > 1 else "Import into the list\u2026", "\U0001f4e5", "Give this older PDF its place among the invoices")


def _one(section, inv):
    if inv is None:
        return {}
    filing, voided = section._filing_tag(inv), inv.get("status") == "voided"
    pdf = button("pdf", "Open PDF", "\U0001f4c4", inv.get("pdf_path") or "")
    folder = button("folder", "Open folder", "\U0001f4c2", "The quarter it is filed in")
    get = button("get", "Get the PDF", "\u2b07", f"From the webshop: order {inv.get('source_ref') or '?'}")
    has_pdf, sent = bool(section._resolve_pdf(inv)), section._sent.get(inv["id"])
    file = section.einvoice(inv)
    # Private customers have no VAT number and get no e-invoice; the webshop's invoices aren't made here.
    can = has_pdf and not voided and inv.get("source") == "manual" and bool((inv.get("customer_vat") or "").strip())
    make = button("einvoice", "Make e-invoice again" if file else "Make e-invoice", "\U0001f9fe", "The file for Peppol, beside the PDF. It isn't sent")
    mark = button("sent", "Mark as sent", "\u2713", "Only a note for yourself: nothing is sent")
    to_send = bool(file and not sent and not voided)
    first = get if filing == "needs_dl" else mark if to_send else pdf if has_pdf else folder
    more = [b for b in (first, pdf if has_pdf else None, folder, make if can else None, mark if not sent and not voided else None) if b]
    more = [b for i, b in enumerate(more) if b not in more[:i]]
    halfway = filing == "unfinished"
    more.append(button("copy", "Copy its number", "\U0001f4cb", "", apart=True))
    if sent and not voided:
        more.append(button("unsent", "Not sent after all", "\u21a9", "Takes the mark away"))
    if not voided:
        more.append(button("void", "Void\u2026", "\u2715", "It keeps its number, and no longer counts", apart=True))
    if section._is_deletable(inv):
        more.append(button("delete", "Delete\u2026", "\U0001f5d1", "Only the last number can go: the next invoice gets it again", apart=voided))
    away = next((b for b in more if b["command"] == "delete"), None) or next((b for b in more if b["command"] == "void"), None) if halfway else None
    try:
        company = section.state.config.get_company(inv["company_key"]).display_name
    except KeyError:
        company = inv["company_key"]
    source = SOURCES.get(inv.get("source"), inv.get("source") or "")
    if inv.get("source") == "woocommerce" and inv.get("source_ref"):
        source += f", order {inv['source_ref']}"
    money = lambda cents: format_money(cents, inv.get("currency") or "EUR")
    return {"name": f"Invoice {inv['sequence']:03d}", "about": f"{inv['customer_name']} \u00b7 {money(inv['total_cents'])}", "green": first,
            "usual": [{**b, "icon": ""} for b in (away, make if can and not file else None, folder) if b and b is not first], "more": more,
            "facts": facts(("Company", company), ("Date", day(inv["invoice_date"])), ("Without VAT", money(inv["subtotal_cents"])), ("VAT", money(inv["vat_cents"])),
                           ("From", source), ("VAT number", inv.get("customer_vat")), ("File", FILES[filing]),
                           ("E-invoice", "Made, not sent yet" if to_send else "Made" if file else ""), ("Sent", day(sent)), ("Voided", inv.get("void_reason"))),
            "lines": [{"text": item.get("description") or "", "amount": money(round(item["unit_price_cents"] * float(item["quantity"])))}
                      for item in inv.get("line_items") or []],
            "notes": HALFWAY if halfway else inv.get("notes") or "", "warns": filing in ("needs_dl", "missing", "unfinished")}


def _old(found):
    if found is None:
        return {}
    pdf, folder = button("pdf", "Open PDF", "\U0001f4c4", str(found.path)), button("folder", "Open folder", "\U0001f4c2", str(found.path.parent))
    fits = found.can_import and found.pattern != PATTERN_UNRECOGNISED
    first = _import(1) if fits else pdf
    return {"name": found.path.stem, "about": "An older PDF that isn't in the list yet", "green": first,
            "usual": [{**b, "icon": ""} for b in (pdf, folder) if b is not first], "more": [first, *(b for b in (pdf, folder) if b is not first)],
            "facts": facts(("Company", found.company_key), ("Date", day(found.invoice_date)), ("Number", found.sequence)), "lines": [],
            "notes": found.notes or ("" if fits else "Its name doesn't say the company, date and number, so it can't be imported by itself."), "warns": not fits}


def do(section, command, copy):
    """What this button does, for what is selected."""
    ids, old = section._selected_registry_ids(), section._selected_legacy_paths()
    if command == "import":
        section._import_selected_legacy()
    elif ids:
        inv = section._get_invoice(ids[0])
        if inv is None:
            return
        if command == "copy":
            copy(f"{inv['sequence']:03d}")
        else:
            {"pdf": section._open_pdf, "folder": section._open_folder, "get": section.file_one, "void": section._void,
             "delete": section._delete_invoice, "einvoice": section.make_einvoice, "sent": lambda i: section.set_sent(i, True),
             "unsent": lambda i: section.set_sent(i, False)}[command](inv)
    elif old:
        found = section._legacy_path_to_obj[old[0]]
        section.state.resolve_pdf_open(found.path.parent if command == "folder" else found.path)
