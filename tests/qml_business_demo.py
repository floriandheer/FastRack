"""A made-up invoice registry in the temporary profile, for the QML Business checks. Never the real books."""
import json
import tempfile
from datetime import datetime
from pathlib import Path


def seed(books: Path):
    import rack_settings
    from shared_appdata import get_appdata_path
    profile = get_appdata_path()
    assert Path(tempfile.gettempdir()).resolve() in profile.resolve().parents, f"not a temporary profile: {profile}"
    from invoice_manager.core import config
    settings = rack_settings.get_rack_settings()
    settings.config.setdefault("business", {}).update(
        boekhouding_base=str(books), invoice_db_path=str(books / "invoices.sqlite"), soffice_path="")
    settings.save()
    data = json.loads(config.CONFIG_EXAMPLE_PATH.read_text(encoding="utf-8"))
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    books.mkdir(parents=True, exist_ok=True)
    config.CONFIG_PATH.write_text(json.dumps(data), encoding="utf-8")
    from invoice_manager.core.registry import InvoiceRegistry
    registry = InvoiceRegistry(books / "invoices.sqlite")
    year = datetime.now().year
    month = (datetime.now().month - 1) // 3 * 3 + 1
    for i, (company, name, cents) in enumerate([("FD", "Atelier Noord", 125000), ("FD", "Studio Vink", 48000),
                                                ("HV", "Zaal Twee", 90000), ("3D", "J. Peeters", 6500)]):
        draft = {"company_key": company, "invoice_date": f"{year}-{month:02d}-{3 + i:02d}", "customer_name": name,
                 "line_items": [{"description": "Work", "quantity": 1, "unit_price_cents": cents, "vat_rate": 21.0}],
                 "source": "woocommerce" if company == "3D" else "manual", "source_ref": "1042" if company == "3D" else ""}
        row = registry.reserve_and_return_row(year, draft)
        pdf = books / f"invoice{i}.pdf"
        if i < 2:
            pdf.write_bytes(b"%PDF-1.4\n")
        registry.finalize_invoice(row["id"], str(pdf))
    for name in ("Atelier Noord", "Studio Vink", "Zaal Twee"):
        registry.create_contact({"display_name": name, "vat": "BE0123456789", "email": "office@example.com",
                                 "address": "Kaai 1\n9000 Gent"})
    return registry
