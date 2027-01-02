"""Tests for invoice_manager.core.registry — focused on the atomic numbering
contract and the gapless / void-preserving invariants."""

import os
import sqlite3
import sys
import tempfile
import threading
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

from invoice_manager.core.models import LineItem  # noqa: E402
import shared_sqlite  # noqa: E402
from invoice_manager.core.debug_mode import DebugSession, perform_rollback  # noqa: E402
from invoice_manager.core import registry as registry_module  # noqa: E402
from invoice_manager.core.registry import SCHEMA_VERSION, InvoiceRegistry  # noqa: E402


@pytest.fixture
def tmp_db(tmp_path):
    return tmp_path / "invoices.sqlite"


@pytest.fixture
def registry(tmp_db):
    return InvoiceRegistry(tmp_db)


def _draft(company="FD", date_str="2026-05-18", customer="Test Customer"):
    return {
        "company_key": company,
        "invoice_date": date_str,
        "customer_name": customer,
        "line_items": [LineItem("Test item", 1, 10000, 21.0)],
        "source": "manual",
        "source_ref": None,
    }


def test_first_invoice_is_one(registry):
    seq = registry.reserve_next_number(2026, _draft())
    assert seq == 1


def test_reserve_increments(registry):
    assert registry.reserve_next_number(2026, _draft()) == 1
    assert registry.reserve_next_number(2026, _draft()) == 2
    assert registry.reserve_next_number(2026, _draft()) == 3


def test_sequence_does_not_reset_across_years(registry):
    """Sequence is globally continuous — year boundaries don't reset it."""
    assert registry.reserve_next_number(2026, _draft(date_str="2026-12-31")) == 1
    assert registry.reserve_next_number(2026, _draft(date_str="2026-12-31")) == 2
    assert registry.reserve_next_number(2027, _draft(date_str="2027-01-02")) == 3
    assert registry.reserve_next_number(2027, _draft(date_str="2027-01-02")) == 4
    assert registry.reserve_next_number(2026, _draft(date_str="2026-12-31")) == 5


def test_void_preserves_number(registry):
    seq1 = registry.reserve_next_number(2026, _draft())
    seq2 = registry.reserve_next_number(2026, _draft())
    inv = registry.get_invoice(2026, seq1)
    registry.void_invoice(inv["id"], "test cancellation")
    voided = registry.get_invoice(2026, seq1)
    assert voided["status"] == "voided"
    assert voided["void_reason"] == "test cancellation"
    # Next reservation continues from max, ignoring void
    seq3 = registry.reserve_next_number(2026, _draft())
    assert seq3 == 3
    assert seq2 == 2


def test_void_requires_reason(registry):
    seq = registry.reserve_next_number(2026, _draft())
    inv = registry.get_invoice(2026, seq)
    with pytest.raises(ValueError):
        registry.void_invoice(inv["id"], "")


def test_unique_year_sequence_enforced_at_schema_level(registry, tmp_db):
    registry.reserve_next_number(2026, _draft())
    conn = sqlite3.connect(str(tmp_db))
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO invoices "
                "(year, sequence, company_key, invoice_date, customer_name,"
                " line_items_json, subtotal_cents, vat_cents, total_cents,"
                " source, created_at, updated_at) "
                "VALUES (2026, 1, 'FD', '2026-05-18', 'X', '[]', 0, 0, 0, "
                "'manual', '2026-05-18T00:00:00', '2026-05-18T00:00:00')"
            )
    finally:
        conn.close()


def test_concurrent_reservation_is_atomic(tmp_db):
    """20 threads each reserve a number; result must be exactly {1..20}."""
    registry = InvoiceRegistry(tmp_db)
    n = 20
    results: list[int] = []
    results_lock = threading.Lock()
    errors: list[Exception] = []

    def worker():
        try:
            seq = registry.reserve_next_number(2026, _draft())
            with results_lock:
                results.append(seq)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert errors == [], f"Errors during concurrent reservation: {errors}"
    assert sorted(results) == list(range(1, n + 1)), (
        f"Expected exactly {{1..{n}}}, got {sorted(results)}"
    )


def test_get_by_source_ref(registry):
    draft = _draft()
    draft["source"] = "woocommerce"
    draft["source_ref"] = "1234"
    seq = registry.reserve_next_number(2026, draft)
    found = registry.get_by_source_ref("woocommerce", "1234")
    assert found is not None
    assert found["sequence"] == seq
    assert registry.get_by_source_ref("woocommerce", "9999") is None


def test_finalize_invoice(registry):
    seq = registry.reserve_next_number(2026, _draft())
    inv = registry.get_invoice(2026, seq)
    registry.finalize_invoice(inv["id"], "/tmp/some.pdf")
    issued = registry.get_invoice(2026, seq)
    assert issued["status"] == "issued"
    assert issued["pdf_path"] == "/tmp/some.pdf"


def test_health_check_passes_when_gapless(registry):
    for _ in range(5):
        registry.reserve_next_number(2026, _draft())
    assert registry.health_check() == []


def test_health_check_passes_across_year_boundary(registry):
    """A continuous run that crosses Jan 1 must not be flagged as a gap."""
    registry.reserve_next_number(2026, _draft(date_str="2026-12-30"))
    registry.reserve_next_number(2026, _draft(date_str="2026-12-31"))
    registry.reserve_next_number(2027, _draft(date_str="2027-01-02"))
    registry.reserve_next_number(2027, _draft(date_str="2027-01-03"))
    assert registry.health_check() == []


def test_health_check_flags_real_gap(registry):
    """A missing number anywhere in the global sequence should warn."""
    registry.import_existing_invoice(2026, 1, _draft())
    registry.import_existing_invoice(2026, 2, _draft())
    # Skip 3 — leave a real gap.
    registry.import_existing_invoice(2027, 4, _draft(date_str="2027-01-05"))
    warnings = registry.health_check()
    assert any("missing=[3]" in w for w in warnings), warnings


def test_list_invoices_filters(registry):
    registry.reserve_next_number(2026, _draft(company="FD"))
    registry.reserve_next_number(2026, _draft(company="HV"))
    registry.reserve_next_number(2026, _draft(company="3D"))
    fd_only = registry.list_invoices(company_key="FD")
    assert len(fd_only) == 1
    assert fd_only[0]["company_key"] == "FD"


def test_contacts_crud_roundtrip(registry):
    new_id = registry.create_contact({
        "display_name": "ACME Corp",
        "abbreviation": "ACME",
        "vat": "BE0123456789",
        "email": "hello@acme.example",
        "address": "Acme Street 1\n1000 Brussels",
    })
    assert new_id > 0

    fetched = registry.get_contact(new_id)
    assert fetched["display_name"] == "ACME Corp"
    assert fetched["abbreviation"] == "ACME"
    assert fetched["vat"] == "BE0123456789"

    by_abbr = registry.get_contact_by_abbreviation("ACME")
    assert by_abbr is not None and by_abbr["id"] == new_id

    registry.update_contact(new_id, {"email": "billing@acme.example"})
    assert registry.get_contact(new_id)["email"] == "billing@acme.example"
    # Other fields untouched
    assert registry.get_contact(new_id)["vat"] == "BE0123456789"

    listed = registry.list_contacts()
    assert any(c["id"] == new_id for c in listed)

    registry.delete_contact(new_id)
    assert registry.get_contact(new_id) is None


def test_contacts_allow_blank_name(registry):
    """Bulk-imported contacts start with no display_name; the user fills
    it in from the form later. The registry accepts the blank state.
    """
    cid = registry.create_contact({
        "display_name": "",
        "abbreviation": "MikeMorraye",
        "project_client_name": "MikeMorraye",
    })
    row = registry.get_contact(cid)
    assert row["display_name"] == ""
    assert row["abbreviation"] == "MikeMorraye"


def test_contacts_abbreviation_unique(registry):
    registry.create_contact({"display_name": "First", "abbreviation": "DUP"})
    with pytest.raises(sqlite3.IntegrityError):
        registry.create_contact({"display_name": "Second", "abbreviation": "DUP"})


def test_contacts_abbreviation_blank_becomes_null(registry):
    """Two contacts with no abbreviation must not collide on the unique index."""
    registry.create_contact({"display_name": "A", "abbreviation": ""})
    registry.create_contact({"display_name": "B", "abbreviation": "   "})
    # Both succeed; both normalise to NULL.
    rows = registry.list_contacts()
    assert all(r["abbreviation"] is None for r in rows)

    # Updating an existing abbreviation to blank also nulls it (and frees
    # the index slot for someone else to take that string later).
    cid = registry.create_contact({"display_name": "C", "abbreviation": "TEMP"})
    registry.update_contact(cid, {"abbreviation": "  "})
    assert registry.get_contact(cid)["abbreviation"] is None
    registry.create_contact({"display_name": "D", "abbreviation": "TEMP"})  # OK


def test_contacts_project_link_roundtrip(registry):
    cid = registry.create_contact({
        "display_name": "Mike Morraye",
        "project_client_name": "MikeMorraye",
    })
    by_proj = registry.get_contact_by_project_client("MikeMorraye")
    assert by_proj is not None and by_proj["id"] == cid
    # Re-link to a different project client
    registry.update_contact(cid, {"project_client_name": "MorrayeMike"})
    assert registry.get_contact_by_project_client("MikeMorraye") is None
    assert registry.get_contact_by_project_client("MorrayeMike")["id"] == cid


def test_contacts_project_link_unique(registry):
    registry.create_contact({
        "display_name": "A", "project_client_name": "ProjectFoo",
    })
    with pytest.raises(sqlite3.IntegrityError):
        registry.create_contact({
            "display_name": "B", "project_client_name": "ProjectFoo",
        })


# ---------- upgrades ----------

def _old_db(path):
    """A database from before any upgrade, holding one contact."""
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE contacts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, display_name TEXT NOT NULL,
            vat TEXT NOT NULL DEFAULT '', address TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
            wc_customer_id INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE UNIQUE INDEX idx_contacts_wc_customer ON contacts(wc_customer_id);
        INSERT INTO contacts (display_name, created_at, updated_at) VALUES ('Kim', 'x', 'x');
    """)
    conn.close()


def _inspect(path, sql):
    conn = sqlite3.connect(path)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def _contact_columns(path):
    return {row[1] for row in _inspect(path, "PRAGMA table_info(contacts)")}


def test_an_old_database_is_upgraded_and_keeps_its_rows(tmp_db):
    _old_db(tmp_db)
    registry = InvoiceRegistry(tmp_db)
    assert [c["display_name"] for c in registry.list_contacts()] == ["Kim"]
    assert {"abbreviation", "project_client_name", "project_categories"} <= _contact_columns(tmp_db)
    assert "wc_customer_id" not in _contact_columns(tmp_db)
    assert _inspect(tmp_db, "PRAGMA user_version") == [(SCHEMA_VERSION,)]
    assert registry.reserve_next_number(2026, _draft()) == 1


def test_a_database_upgraded_before_versions_were_recorded_is_accepted(tmp_db):
    InvoiceRegistry(tmp_db).reserve_next_number(2026, _draft())
    _inspect(tmp_db, "PRAGMA user_version = 0")
    assert InvoiceRegistry(tmp_db).reserve_next_number(2026, _draft()) == 2
    assert _inspect(tmp_db, "PRAGMA user_version") == [(SCHEMA_VERSION,)]


def test_an_upgrade_runs_only_once(tmp_db, monkeypatch):
    InvoiceRegistry(tmp_db)
    ran = []
    monkeypatch.setattr(registry_module, "MIGRATIONS", (ran.append,) * SCHEMA_VERSION)
    InvoiceRegistry(tmp_db)
    assert ran == []


def test_a_failed_upgrade_is_raised_and_changes_nothing(tmp_db, monkeypatch):
    _old_db(tmp_db)
    before = _contact_columns(tmp_db)

    def fail(conn):
        raise sqlite3.OperationalError("disk I/O error")

    with monkeypatch.context() as patch:
        patch.setattr(registry_module, "MIGRATIONS", registry_module.MIGRATIONS[:2] + (fail,))
        with pytest.raises(sqlite3.OperationalError, match="disk I/O"):
            InvoiceRegistry(tmp_db)
    assert _contact_columns(tmp_db) == before
    assert _inspect(tmp_db, "PRAGMA user_version") == [(0,)]
    InvoiceRegistry(tmp_db)                      # the next start tries again
    assert _inspect(tmp_db, "PRAGMA user_version") == [(SCHEMA_VERSION,)]


def test_a_locked_database_is_reported(tmp_db, monkeypatch):
    _old_db(tmp_db)
    _inspect(tmp_db, "PRAGMA journal_mode = WAL")
    real_connect = sqlite3.connect
    lock = real_connect(tmp_db, isolation_level=None)
    lock.execute("BEGIN IMMEDIATE")
    monkeypatch.setattr(registry_module.sqlite3, "connect",
                        lambda *a, **k: real_connect(*a, **{**k, "timeout": 0.05}))
    try:
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            InvoiceRegistry(tmp_db)
    finally:
        lock.close()


def test_two_starts_at_once_upgrade_one_database(tmp_db):
    _old_db(tmp_db)
    _inspect(tmp_db, "PRAGMA journal_mode = WAL")
    errors = []

    def start():
        try:
            InvoiceRegistry(tmp_db)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=start) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert _inspect(tmp_db, "PRAGMA user_version") == [(SCHEMA_VERSION,)]


# ---------- backup ----------

def test_a_backup_is_whole_while_another_connection_writes(registry, tmp_db, tmp_path):
    registry.reserve_next_number(2026, _draft())
    writer = sqlite3.connect(tmp_db, isolation_level=None)
    try:
        writer.execute("PRAGMA wal_autocheckpoint = 0")
        writer.execute("UPDATE invoices SET notes = 'in the log'")
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE invoices SET notes = 'unfinished'")
        dest = registry.backup_db(tmp_path / "debug.bak")
        writer.execute("COMMIT")
    finally:
        writer.close()
    assert _inspect(dest, "SELECT notes FROM invoices") == [("in the log",)]
    assert [p.name for p in tmp_path.glob("debug.bak*")] == ["debug.bak"]
    registry.reserve_next_number(2026, _draft())
    registry.restore_db(dest)
    assert [r["notes"] for r in registry.list_invoices()] == ["in the log"]


def test_a_failed_backup_leaves_no_file(registry, tmp_db, tmp_path):
    tmp_db.write_bytes(b"SQLite format 3\x00" + b"\x00" * 200)
    with pytest.raises(sqlite3.Error):
        registry.backup_db(tmp_path / "debug.bak")
    assert not (tmp_path / "debug.bak").exists()


# ---------- restore ----------

def test_a_restore_works_while_another_connection_is_open(registry, tmp_db, tmp_path):
    registry.reserve_next_number(2026, _draft())
    dest = registry.backup_db(tmp_path / "debug.bak")
    registry.reserve_next_number(2026, _draft())
    monitor = sqlite3.connect(tmp_db, isolation_level=None)
    try:
        count = "SELECT COUNT(*) FROM invoices"
        assert monitor.execute(count).fetchone() == (2,)
        registry.restore_db(dest)
        assert monitor.execute(count).fetchone() == (1,)
        monitor.execute("UPDATE invoices SET notes = 'after'")
    finally:
        monitor.close()
    assert registry.list_invoices()[0]["notes"] == "after"
    assert registry.reserve_next_number(2026, _draft()) == 2
    assert _inspect(tmp_db, "PRAGMA integrity_check") == [("ok",)]


def _debug_session(registry, tmp_path):
    registry.reserve_next_number(2026, _draft())
    session = DebugSession(tmp_path / "debug_session.json")
    session.start(registry.backup_db(tmp_path / "debug.bak"))
    registry.reserve_next_number(2026, _draft())
    pdf = tmp_path / "test.pdf"
    pdf.write_bytes(b"pdf")
    session.record_pdf(pdf)
    return session, pdf


def test_a_locked_restore_keeps_everything_for_another_try(registry, tmp_db, tmp_path, monkeypatch):
    session, pdf = _debug_session(registry, tmp_path)
    monkeypatch.setattr(shared_sqlite, "LOCK_TIMEOUT", 0)
    lock = sqlite3.connect(tmp_db, isolation_level=None)
    lock.execute("BEGIN IMMEDIATE")
    try:
        report = perform_rollback(session, registry)
    finally:
        lock.close()
    assert "FAILED" in report and "locked" in report
    assert session.is_active() and session.db_backup_path.exists() and pdf.exists()
    assert len(registry.list_invoices()) == 2

    backup = session.db_backup_path
    assert "DB restored" in perform_rollback(session, registry)
    assert not session.is_active() and not backup.exists() and not pdf.exists()
    assert len(registry.list_invoices()) == 1


def test_a_damaged_snapshot_never_replaces_the_database(registry, tmp_path):
    session, pdf = _debug_session(registry, tmp_path)
    session.db_backup_path.write_bytes(b"SQLite format 3\x00" + b"\x00" * 200)
    assert "FAILED" in perform_rollback(session, registry)
    assert session.is_active() and pdf.exists()
    assert len(registry.list_invoices()) == 2


# ---- a number that isn't used, and older numbers ------------------------------

def test_a_failed_invoice_gives_its_number_back(registry):
    registry.reserve_next_number(2027, _draft(date_str="2027-01-02"))
    failed = registry.reserve_and_return_row(2027, {**_draft(date_str="2027-01-02"), "project_id": "p1"})
    assert registry.release_draft(failed["id"]) and registry.get_next_preview(2027) == 2
    conn = registry._connect()
    assert conn.execute("SELECT COUNT(*) FROM context_v1").fetchone()[0] == 0, "nor is the project linked to it"
    conn.close()


def test_only_the_last_draft_gives_its_number_back(registry):
    first, second = (registry.reserve_and_return_row(2027, _draft(date_str="2027-01-02")) for _ in range(2))
    assert not registry.release_draft(first["id"]), "that would leave a gap"
    registry.finalize_invoice(second["id"], "x.pdf")
    assert not registry.release_draft(second["id"]), "it is made"
    assert registry.get_next_preview(2027) == 3


def test_older_numbering_does_not_move_the_next_number(registry):
    registry.reserve_next_number(2027, _draft(date_str="2027-01-02"))
    old = registry.import_existing_invoice(2022, 48, {**_draft(date_str="2022-05-01"), "source": "legacy_scan", "source_ref": "x", "old_series": True})
    assert registry.get_next_preview(2027) == 2 == registry.reserve_next_number(2027, _draft(date_str="2027-01-03"))
    assert registry.health_check() == []
    with pytest.raises(ValueError):
        registry.delete_invoice(old["id"])
    registry.import_existing_invoice(2027, 9, _draft(date_str="2027-01-04"))
    assert registry.get_next_preview(2027) == 10, "one of this numbering does count"


def test_an_update_leaves_the_next_number_as_it_is(registry, tmp_db):
    registry.import_existing_invoice(2022, 48, {**_draft(date_str="2022-05-01"), "source": "legacy_scan", "source_ref": "x"})
    conn = sqlite3.connect(tmp_db)
    conn.execute("ALTER TABLE invoices DROP COLUMN old_series")
    conn.execute("PRAGMA user_version = 4")
    conn.commit()
    conn.close()
    assert InvoiceRegistry(tmp_db).get_next_preview(2027) == 49


def test_an_invoice_counts_in_the_year_of_its_date(registry):
    registry.reserve_next_number(2026, _draft(date_str="2027-01-02"))      # as an earlier version could
    assert registry.list_invoices(year=2026) == [] and len(registry.list_invoices(year=2027)) == 1
    assert registry.list_years() == [2027]


@pytest.mark.parametrize("typed, cents", [
    ("1.250", 125000), ("1.250,50", 125050), ("1,250.50", 125050), ("12.34", 1234), ("12,34", 1234), ("1.250.000", 125000000),
    ("0.125", 12), ("1250", 125000), (3.125, 312), (1.25, 125), (7, 700)])
def test_amounts_as_they_are_typed(typed, cents):
    from invoice_manager.core.models import to_cents
    assert to_cents(typed) == cents


def test_invoices_of_another_computer_are_found(tmp_path):
    from invoice_manager.core.legacy_scanner import numbered_from
    folder = tmp_path / "2027/Q1/Uitgaand"
    folder.mkdir(parents=True)
    for name in ("FD_270102_Factuur013_A.pdf", "FD_270103_Factuur014_B.pdf", "SW_270103_Factuur099_C.pdf", "notes.pdf"):
        (folder / name).write_bytes(b"")
    assert [one.sequence for one in numbered_from(tmp_path, {"FD", "HV", "3D"}, 14, (2026, 2027))] == [14]
