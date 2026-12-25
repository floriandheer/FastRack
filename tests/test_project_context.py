"""Keeping a project's context: its invoices and drafts (project_context),
its progress and the session's current project. Everything lives in tmp_path."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))

import project_context  # noqa: E402
import project_workflow  # noqa: E402
from contact_roles import Directory, Ref  # noqa: E402
from invoice_manager.core.models import LineItem  # noqa: E402
from invoice_manager.core.registry import InvoiceRegistry  # noqa: E402
from shared_project_db import ProjectDatabase  # noqa: E402


@pytest.fixture
def stores(tmp_path, monkeypatch):
    monkeypatch.setenv("FASTRACK_INVOICE_DB", str(tmp_path / "invoices.sqlite"))
    monkeypatch.setenv("FASTRACK_DRAFTS_DIR", str(tmp_path / "drafts"))
    monkeypatch.setenv("FASTRACK_CONTACT_ROLES", "1")
    registry = InvoiceRegistry(tmp_path / "invoices.sqlite")
    projects = ProjectDatabase(str(tmp_path / "projects.json"))
    folder = tmp_path / "2026-12-01_Ghent_Wedding"
    folder.mkdir()
    pid = projects.register_project({
        "client_name": "Studio Ltd", "project_name": "Wedding", "project_type": "Photo",
        "date_created": "2026-12-01", "path": str(folder), "base_directory": str(tmp_path),
        "metadata": {"is_personal": False}})
    return SimpleNamespace(registry=registry, projects=projects, pid=pid, folder=folder, tmp=tmp_path)


def _linked(stores):
    """A directory with one linked contact: (directory, client, person, project)."""
    directory = Directory(stores.registry, stores.projects)
    project = Ref("project", stores.pid)
    client = directory.company(project)
    person = Ref("contact", str(stores.registry.create_contact(
        {"display_name": "Kim", "email": "kim@example.invalid"})))
    directory.link(client, person)
    return directory, client, person, project


def _invoice(stores, *, issue=True):
    directory, client, person, project = _linked(stores)
    try:
        row = stores.registry.reserve_and_return_row(2026, {
            "company_key": "FD", "invoice_date": "2026-12-20", "customer_name": "Studio Ltd",
            "line_items": [LineItem("Wedding", 1, 50000, 21.0)], "source": "manual",
            "contact_binding": (client.key, stores.pid, person.key)})
    finally:
        directory.db.close()
    if issue:
        stores.registry.finalize_invoice(row["id"], str(stores.tmp / "FD_Factuur001.pdf"))
    return row


# ---- invoices of a project --------------------------------------------------

def test_no_registry_means_no_invoices(tmp_path, monkeypatch):
    monkeypatch.setenv("FASTRACK_INVOICE_DB", str(tmp_path / "missing.sqlite"))
    assert project_context.invoices_for("any-project") == []


def test_a_registry_without_links_means_no_invoices(stores):
    assert project_context.invoices_for(stores.pid) == []


def test_linked_invoices_are_listed(stores):
    _invoice(stores)
    (invoice,) = project_context.invoices_for(stores.pid)
    assert invoice["number"] == "001" and invoice["status"] == "issued"
    assert invoice["total_cents"] == 60500
    assert project_context.describe(invoice).startswith("Invoice 001 \u00b7 2026-12-20 \u00b7 605.00")
    assert project_context.invoices_for("another-project") == []


def test_reading_never_changes_the_registry(stores):
    before = (stores.tmp / "invoices.sqlite").read_bytes()
    project_context.invoices_for(stores.pid)
    assert (stores.tmp / "invoices.sqlite").read_bytes() == before


# ---- the Invoice step -------------------------------------------------------

def _invoice_step(stores):
    return project_workflow.invoice_filed(project_workflow.ProjectProbe(
        {"id": stores.pid, "metadata": {}}, str(stores.folder)))


def test_an_issued_invoice_ticks_the_invoice_step(stores):
    assert not _invoice_step(stores).done
    _invoice(stores)
    evidence = _invoice_step(stores)
    assert evidence.done and evidence.note.startswith("invoice 001")


def test_a_reserved_number_alone_does_not(stores):
    _invoice(stores, issue=False)
    assert not _invoice_step(stores).done


def test_a_saved_draft_shows_on_the_step(stores):
    project_context.save_draft(stores.pid, {"notes": "Second shoot"})
    evidence = _invoice_step(stores)
    assert not evidence.done and "draft saved" in evidence.note


# ---- unnumbered drafts ------------------------------------------------------

def test_drafts_are_saved_loaded_and_discarded(stores):
    assert project_context.load_draft(stores.pid) is None
    project_context.save_draft(stores.pid, {"notes": "Second shoot", "line_items": []})
    draft = project_context.load_draft(stores.pid)
    assert draft["notes"] == "Second shoot" and draft["version"] == 1 and draft["saved_at"]
    assert project_context.discard_draft(stores.pid)
    assert project_context.load_draft(stores.pid) is None
    assert not project_context.discard_draft(stores.pid)


@pytest.mark.parametrize("bad", ["", "../escape", "a/b", "C:x"])
def test_draft_names_stay_in_the_drafts_folder(stores, bad):
    with pytest.raises(ValueError):
        project_context.save_draft(bad, {})


def _form_state(registry):
    config = SimpleNamespace(
        companies=[], currency="EUR", year_change_confirm_threshold=1,
        auto_open_pdf_after_generate=False, source_path=None,
        get_wc_credentials_for_alles3d=lambda: None,
        get_company=lambda key: (_ for _ in ()).throw(KeyError(key)))
    return SimpleNamespace(year=2026, registry=registry, config=config,
                           debug_session=SimpleNamespace(is_active=lambda: False),
                           resolve_pdf_open=lambda path: None)


def test_closing_a_project_invoice_keeps_a_draft_that_reopens(stores, tk_window):
    from ui_contact_roles import fill_project_invoice, invoice_window
    directory, client, person, project = _linked(stores)
    state = _form_state(stores.registry)
    closed = []
    try:
        form = invoice_window(tk_window, state, on_close=lambda: closed.append(True))
        fill_project_invoice(form, directory, client, person, project)
        win = form.frame.winfo_toplevel()
        win.tk.call(win.protocol("WM_DELETE_WINDOW"))   # closed unchanged: no draft
        assert closed == [True] and project_context.load_draft(stores.pid) is None

        form = invoice_window(tk_window, state)
        fill_project_invoice(form, directory, client, person, project)
        form._m_notes.set("Second shoot")
        form._line_items.append(LineItem("Wedding", 1, 50000, 21.0))
        win = form.frame.winfo_toplevel()
        win.tk.call(win.protocol("WM_DELETE_WINDOW"))
        draft = project_context.load_draft(stores.pid)
        assert draft["notes"] == "Second shoot" and len(draft["line_items"]) == 1
        assert draft["recipient_id"] == person.key

        form = invoice_window(tk_window, state)
        fill_project_invoice(form, directory, client, person, project)
        assert form._m_notes.get() == "Second shoot"
        assert [li.description for li in form._line_items] == ["Wedding"]
        assert form.frame.winfo_toplevel().title() == "Invoice draft"
        form.on_generated(stores.tmp / "FD_Factuur001.pdf")      # generating removes it
        assert project_context.load_draft(stores.pid) is None
    finally:
        directory.db.close()


# ---- the project record -----------------------------------------------------

def _texts(widget):
    out = []
    for child in widget.winfo_children():
        try:
            out.append(child.cget("text"))
        except Exception:
            pass
        out.extend(_texts(child))
    return out


# ---- the session's current project ------------------------------------------

def test_the_session_follows_the_selected_project():
    from ui_session_state import CHANGE_PROJECT, SessionState
    session = SessionState()
    seen = []
    session.add_listener(seen.append)
    session.set_project({"id": "a", "name": "Wedding"})
    session.set_project({"id": "a", "name": "Wedding"})   # unchanged: no notice
    assert seen == [CHANGE_PROJECT] and session.project["name"] == "Wedding"
    session.project["name"] = "changed"                     # a copy
    assert session.project["name"] == "Wedding"


# ---- Business: the project you came from ------------------------------------

def test_business_shows_the_project_you_came_from(tk_window):
    import tkinter as tk
    from invoice_manager.app import InvoiceManager
    topbar = tk.Frame(tk_window)
    topbar.pack(side="top", fill="x")
    fake = SimpleNamespace(topbar=topbar, project_bar=tk.Frame(tk_window, bg="#161b22"),
                           _project_bar_dismissed=None, sections={"compose": SimpleNamespace(suggest_project=lambda _p: None)})
    calls = []
    project = {"id": "p1", "name": "Wedding", "client": "Studio Ltd", "category": "Photo",
               "client_work": True}
    InvoiceManager.set_project_context(fake, project, on_invoice=lambda: calls.append("invoice"),
                                       on_record=lambda: calls.append("record"),
                                       on_back=lambda: calls.append("back"))
    texts = _texts(fake.project_bar)
    assert fake.project_bar.winfo_manager() == "pack"
    assert any("Wedding" in t and "Studio Ltd" in t for t in texts)
    assert {"New invoice for this project", "Project record", "\u2190 Back to project"} <= set(texts)

    personal = dict(project, id="p2", client_work=False)
    InvoiceManager.set_project_context(fake, personal, on_invoice=lambda: None, on_back=lambda: None)
    texts = _texts(fake.project_bar)
    assert "New invoice for this project" not in texts and "personal \u2014 not invoiced" in texts

    InvoiceManager.set_project_context(fake, None)
    assert not fake.project_bar.winfo_manager()


def test_back_to_project_picks_its_category():
    from hub_commands import HubCommands
    key = HubCommands._project_category_key
    assert key(None, {"project_type": "Photo"}) == "PHOTO"
    assert key(None, {"project_type": "Audio-DJ"}) == "AUDIO"
    assert key(None, {"project_type": "Nonsense"}) is None
