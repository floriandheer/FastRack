"""What belongs to a project, for every screen that shows a project.

The project is the common reference. Its invoices are found through the
links the invoice registry keeps (context_v1, written in the same
transaction that reserves an invoice number, see contact_roles). Reading
never creates tables or changes the registry: a registry without links,
or none at all, simply means no invoices.

An invoice that is still being written is kept as an unnumbered draft per
project, outside the registry, so setting work aside never uses up an
invoice number (numbers stay gapless). Generating the invoice removes it.
"""

import json
import os
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from shared_logging import get_logger

logger = get_logger(__name__)

ISSUED, DRAFT, VOIDED = "issued", "draft", "voided"

_registry_path_cache: Optional[Path] = None


def registry_path() -> Optional[Path]:
    """The invoice registry database. FASTRACK_INVOICE_DB overrides it
    (tests point it at a temporary file)."""
    global _registry_path_cache
    override = os.environ.get("FASTRACK_INVOICE_DB")
    if override:
        return Path(override)
    if _registry_path_cache is None:
        try:
            from invoice_manager.core.config import load_config
            _registry_path_cache = Path(load_config().resolve_db_path())
        except Exception as exc:
            logger.debug(f"No invoice registry configured: {exc}")
            return None
    return _registry_path_cache


def _read_only(path: Path) -> Optional[sqlite3.Connection]:
    if path is None or not path.is_file():
        return None
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def invoices_for(project_id: Optional[str], path: Optional[Path] = None) -> List[Dict]:
    """The project's invoices, newest first: id, year, sequence, number,
    status, invoice_date, customer_name, total_cents, currency, pdf_path."""
    if not project_id:
        return []
    try:
        conn = _read_only(path or registry_path())
    except sqlite3.Error as exc:
        logger.debug(f"Invoice registry unreadable: {exc}")
        return []
    if conn is None:
        return []
    try:
        rows = conn.execute(
            """SELECT i.id, i.year, i.sequence, i.status, i.invoice_date, i.customer_name,
                      i.total_cents, i.currency, i.pdf_path
               FROM context_v1 e JOIN invoices i ON e.y = CAST(i.id AS TEXT)
               WHERE e.a = 'project' AND e.x = ? AND e.b = 'invoice'
               ORDER BY i.invoice_date DESC, i.sequence DESC""",
            (project_id,)).fetchall()
    except sqlite3.Error:
        return []  # no links table yet: nothing was ever linked
    finally:
        conn.close()
    result = []
    for row in rows:
        item = dict(row)
        item["number"] = f"{item['sequence']:03d}"
        result.append(item)
    return result


def issued(invoices: List[Dict]) -> List[Dict]:
    return [i for i in invoices if i["status"] == ISSUED]


def describe(invoice: Dict) -> str:
    """'Invoice 012 · 2026-12-20 · 650.00 EUR'."""
    total = (invoice.get("total_cents") or 0) / 100
    return (f"Invoice {invoice['number']} \u00b7 {invoice.get('invoice_date', '')} \u00b7 "
            f"{total:,.2f} {invoice.get('currency') or ''}").strip()


# ---------------------------------------------------------------------------
# Unnumbered drafts
# ---------------------------------------------------------------------------

def drafts_dir() -> Path:
    override = os.environ.get("FASTRACK_DRAFTS_DIR")
    if override:
        return Path(override)
    from shared_appdata import get_appdata_path
    return get_appdata_path() / "invoice_drafts"


def _draft_path(project_id: str) -> Path:
    if not project_id or any(c in project_id for c in "\\/:."):
        raise ValueError("Invalid project id")
    return drafts_dir() / f"{project_id}.json"


def load_draft(project_id: Optional[str]) -> Optional[Dict]:
    """The saved draft for a project, or None."""
    if not project_id:
        return None
    try:
        path = _draft_path(project_id)
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        logger.warning(f"Unreadable invoice draft for {project_id}: {exc}")
        return None
    return data if isinstance(data, dict) and data.get("version") == 1 else None


def save_draft(project_id: str, fields: Dict) -> Path:
    """Keep the form for later (replaces an earlier draft of the project)."""
    path = _draft_path(project_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = dict(fields, version=1, project_id=project_id,
                saved_at=datetime.now().isoformat(timespec="seconds"))
    fd, tmp = tempfile.mkstemp(prefix=".draft-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def discard_draft(project_id: Optional[str]) -> bool:
    if not project_id:
        return False
    try:
        _draft_path(project_id).unlink()
        return True
    except FileNotFoundError:
        return False
