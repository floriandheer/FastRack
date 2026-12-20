"""Standalone synthetic baseline. Run only as python -I -S -B tests/phase0.py."""
import sys

if (__name__ == "__main__" and len(sys.argv) != 1) or not (
    sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
):
    raise SystemExit("Required: python -I -S -B tests/phase0.py (no arguments)")

# Preload standard-library dependencies of the four modules before blocking I/O.
import __future__
import dataclasses
import datetime
import json
import logging
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import threading
import types
import typing


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


# Read only these source files, without importing package initializers, config,
# profile resolution, logging setup or any application entry point.
ROOT = Path(__file__).resolve().parents[1]
SOURCES = ("project_sqlite", "ui_session_state", "invoice_manager.core.models",
           "invoice_manager.core.registry")


def preload(name):
    path = ROOT.joinpath("modules", *name.split(".")).with_suffix(".py")
    check(path.resolve(strict=True) == path, "Unexpected source redirection")
    return compile(path.read_bytes(), str(path), "exec")


def authorize(action, arg, value, database, trigger):
    if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH):
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_PRAGMA and arg.lower() not in {
        "foreign_keys", "foreign_key_check", "integrity_check",
        "journal_mode", "database_list", "table_info",
    }:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def memory_store():
    db = sqlite3.connect(":memory:", isolation_level=None)
    db.execute("PRAGMA temp_store=MEMORY")
    check(db.execute("PRAGMA temp_store").fetchone()[0] == 2, "Disk temp store")
    db.set_authorizer(authorize)
    return db


class Blocked(PermissionError):
    pass


denials = []


def guard(event, args):
    # Allow interpreter bookkeeping and in-memory code execution only.
    if event not in {"compile", "exec", "object.__getattr__", "object.__setattr__",
                     "sys._getframe", "builtins.id", "builtins.hash", "sys.excepthook", "sys.unraisablehook"}:
        denials.append(event)
        raise Blocked(event)


def verify_boundary():
    # No real destination is probed, even for the negative tests.
    probes = {
        "open": lambda: open("phase0-missing.invalid", "rb"),
        "sqlite3.connect": lambda: sqlite3.connect(":memory:"),
        "socket.__new__": lambda: socket.socket(),
        "os.listdir": lambda: os.listdir("phase0-missing.invalid"),
    }
    for event, operation in probes.items():
        try:
            operation()
        except Blocked as error:
            check(error.args == (event,), event)
        else:
            raise RuntimeError("Boundary failed: " + event)
    # Simulate destructive/process events without issuing the operations.
    simulated = ("open", "os.remove", "os.rename", "shutil.copyfile",
                 "os.mkdir", "subprocess.Popen", "os.startfile", "os.system",
                 "socket.connect", "sqlite3.load_extension", "winreg.OpenKey")
    for event in simulated:
        try:
            sys.audit(event, "phase0.invalid", "w")
        except Blocked:
            continue
        raise RuntimeError("Boundary failed: " + event)
    check(denials == [*probes, *simulated], "Unexpected probe events")
    denials.clear()


def verify_sqlite(db):
    for sql in ("ATTACH DATABASE ':memory:' AS other", "VACUUM INTO ':memory:'",
                "PRAGMA temp_store=FILE"):
        try:
            db.execute(sql)
        except sqlite3.DatabaseError as error:
            check(error.sqlite_errorcode == sqlite3.SQLITE_AUTH, "Unexpected SQLite failure")
        else:
            raise RuntimeError("SQLite escape allowed: " + sql)


def load_modules(code):
    log = types.ModuleType("shared_logging")
    log.get_logger = logging.getLogger
    sys.modules[log.__name__] = log
    for name in ("invoice_manager", "invoice_manager.core"):
        sys.modules[name] = types.ModuleType(name)
        sys.modules[name].__path__ = []
    for name, source in code.items():
        module = sys.modules[name] = types.ModuleType(name)
        module.__package__ = name.rpartition(".")[0]
        exec(source, vars(module))


def memory_registry(invoices):
    registry = sys.modules["invoice_manager.core.registry"]
    class BorrowedConnection:
        # Registry closes each connection. Keep the one private database alive
        # across calls, without file paths or SQLite shared-cache URIs.
        def __getattr__(self, key):
            return getattr(invoices, key)

        def close(self):
            check(not invoices.in_transaction, "Unfinished registry transaction")

    class MemoryRegistry(registry.InvoiceRegistry):
        def __init__(self):
            self._init_lock = threading.Lock()
            self._initialised = False
            self._ensure_schema()

        def _connect(self):
            return BorrowedConnection()

    invoices.row_factory = sqlite3.Row
    invoices.execute("PRAGMA foreign_keys=ON")
    return MemoryRegistry()


def baseline(projects, invoices):
    store = sys.modules["project_sqlite"]
    registry = sys.modules["invoice_manager.core.registry"]
    session = sys.modules["ui_session_state"].SessionState(["PHOTO"], ["client"])
    events = []
    session.add_listener(events.append)
    session.toggle_category("BUSINESS")
    session.toggle_category("PHOTO")
    check(session.categories == ["PHOTO"] and session.scopes == {"client"}
          and events == ["categories", "categories"], "Session baseline changed")

    client = dict(id="00000000-0000-4000-8000-000000000001", name="ExampleStudio",
                  project_count=4, is_personal=False)
    order = dict(id=9101, number="DEMO-1", billing={"email": "demo@example.invalid"})
    sites = {"SampleWeb": "https://sample.invalid"}
    rows = []
    for i, (name, kind) in enumerate([("SamplePhoto", "Photo"), ("SampleOrder", "Physical"),
                                     ("SampleWeb", "Web"), ("SampleOld", "Photo")], 2):
        rows.append(dict(id=f"00000000-0000-4000-8000-{i:012}", client_id=client["id"],
                         client_name=client["name"], project_name=name, project_type=kind,
                         path="memory://projects/" + name, status="archived" if i == 5 else "active",
                         metadata=dict(woo_order_id=order["id"], woo_order_number=order["number"])
                         if kind == "Physical" else {}))
    data = dict(version="1.0.0", clients=[client], projects=rows, archive_history=[])
    store.initialize(projects, data)
    loaded = store.read(projects)
    check(loaded == data and loaded["projects"][2]["project_name"] in sites, "Project fixtures")

    book = memory_registry(invoices)
    # Exercise the actual registry backup entry point. Its first filesystem
    # operation must fail before any checkpoint or copy can run.
    check(not denials, f"Unexpected audited operations: {denials}")
    try:
        book.backup_db(Path("phase0.invalid") / "synthetic.bak")
    except Blocked:
        check(denials == ["os.mkdir"], "Unexpected backup behavior")
        denials.clear()
    else:
        raise RuntimeError("Registry backup was allowed")
    contact = book.create_contact(dict(display_name="Example Studio", project_client_name=client["name"],
                                       email=order["billing"]["email"]))
    customer = book.get_contact(contact)
    draft = book.reserve_and_return_row(2030, dict(
        company_key="demo", customer_name=customer["display_name"], invoice_date="2030-01-01",
        line_items=[dict(description="Sample", quantity=1, unit_price_cents=1000, vat_rate=21)]))
    check(draft["sequence"] == 1 and draft["status"] == "draft"
          and book.get_by_id(draft["id"])["total_cents"] == 1210
          and not book.health_check(), "Invoice baseline")
    check(not invoices.execute("SELECT * FROM wc_push_queue").fetchall(), "Queued external work")
    for db in (projects, invoices):
        check([tuple(row) for row in db.execute("PRAGMA database_list") if row[2]] == [],
              "File-backed SQLite database")
        check(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "Database integrity")


def main():
    code = {name: preload(name) for name in SOURCES}
    os.environ.clear()
    logging.disable(logging.CRITICAL)
    projects, invoices = memory_store(), memory_store()
    sys.addaudithook(guard)
    try:
        verify_boundary()
        verify_sqlite(projects)
        verify_sqlite(invoices)
        load_modules(code)
        baseline(projects, invoices)
        check(not denials, f"Unexpected audited operations: {denials}")
    finally:
        projects.close()
        invoices.close()
    print("PASS  Phase 0 isolation probes and two RAM-only SQLite stores")
    print("PASS  Synthetic projects, client, contact, order fixture, site fixture, draft and session")


if __name__ == "__main__":
    main()
