"""Acceptance journeys executed only by check.py in the throwaway OS sandbox."""
from pathlib import Path
import sqlite3

from context_store import ContextStore, Ref
from workspaces import History, Workspace


def rejected(error, operation):
    try:
        operation()
    except error:
        return
    raise AssertionError("Unexpected success")


def run(app, mode, rows, settle, go):
    tracker = app.project_tracker
    manager = app.invoice_manager
    book = manager.state.registry
    manager.state.config.companies[0].template_path = "synthetic.ott"
    project = Ref("project", next(r["id"] for r in rows if r["project_type"] == "Web"))
    other = Ref("project", next(r["id"] for r in rows if r["project_type"] == "Physical"))
    audio = Ref("project", next(r["id"] for r in rows if r["project_type"] == "Audio-DJ"))
    channel = Ref("destination","hyphenv")
    product = Ref("destination","SampleProduct")
    order = Ref("order","demo/101")
    stage = Ref("destination","demo/stage")
    live = Ref("destination","demo/live")
    catalog = {order: dict(number="DEMO-101"), stage: dict(label="Staging",tool="static"),
               live: dict(label="Production",tool="static")}
    catalog[channel] = dict(label="Demo channel",tool="channels")
    catalog[product] = dict(label="Demo product",tool="webshop")
    if mode == "create":
        legacy = book.reserve_and_return_row(2020, dict(company_key="test", source="woocommerce",
            source_ref="101", customer_name="Legacy sample", invoice_date="2020-03-01", line_items=[]))
        book.finalize_invoice(legacy["id"], "/tmp/legacy.pdf")
    rollback = sqlite3.connect(":memory:")
    original = sqlite3.connect(book.db_path)
    original.backup(rollback)
    original.close()
    from ui_contact_roles import open_roles
    from invoice_manager.core.registry import InvoiceRegistry
    from copy import copy
    operational = book
    state = copy(manager.state)
    state.registry = book = InvoiceRegistry(Path.home() / "roles.sqlite")
    panel = open_roles(app.root, state=state, project_id=project.key)
    assert panel and panel.project.key == project.key
    directory = panel.store
    company = panel.client
    if mode == "create":
        people = [Ref("contact", str(book.create_contact(dict(display_name="Kim",email=email))))
                  for email in ("billing@example.invalid","project@example.invalid")]
        panel.refresh()
        for person in people:
            panel.table.selection_set(person.key)
            panel.link()
        panel.table.selection_set(people[0].key)
        panel.assign(False)
        panel.table.selection_set(people[1].key)
        panel.assign(True)
        directory.update(company,"Studio Ltd","DEMO","Sample Road")
        from invoice_manager.contacts_app import ContactsApp
        from tkinter import Toplevel
        contacts = ContactsApp(Toplevel(app.root))
        contacts.root.update_idletasks()
        contacts.root.destroy()
        assert directory.recipient(company) == people[0]
        assert directory.assigned(panel.project) == people[1]
        assert directory.recipient(company, panel.project) == people[1]
        form = panel.invoice()
        # The project's contact comes before the company's billing default.
        assert form._m_customer.get() == "Studio Ltd" and form._m_email.get() == "project@example.invalid"
        assert form._m_vat.get() == "DEMO" and form._binding[1] == project.key
        form._recipients.current(0)
        form._select_recipient()
        assert form._m_email.get() == "billing@example.invalid"
        form.parent.destroy()
        print("PASS application billing default, project contact and invoice override",flush=True)
    else:
        billing = directory.assigned(company)
        person = directory.assigned(panel.project)
        assert billing != person and directory.get(billing)["email"] == "billing@example.invalid"
        assert directory.get(person)["email"] == "project@example.invalid"
        draft = dict(company_key="test",customer_name="Studio Ltd",invoice_date="2030-01-01",
                     line_items=[],contact_binding=(company.key,project.key,billing.key))
        saved = book.reserve_and_return_row(2030,draft)
        assert directory.db.execute("SELECT COUNT(*) FROM context_v1 WHERE b='invoice' AND y=?",
                                    (str(saved["id"]),)).fetchone()[0] == 3
        directory.unlink(company,billing)
        assert directory.assigned(company) is None and directory.assigned(panel.project) == person
        number = book.get_next_preview(2030)
        rejected(ValueError, lambda:book.reserve_and_return_row(2030,draft))
        assert book.get_next_preview(2030) == number
        assert book.get_by_id(saved["id"]) == saved
        book.delete_contact(int(person.key))
        assert directory.assigned(panel.project) is None
        panel.window.destroy()
        print("PASS persistent roles, unlink, contact removal and atomic invoice links",flush=True)
    book = operational
    store = ContextStore(tracker.db, book, catalog)
    client = Ref("client",store.get(project)["client_id"])
    if mode == "reopen":
        invoice = next(r for r in store.related(project) if r.kind == "invoice")
        assert store.get(invoice)["notes"] == "Resumed"
        assert project in store.related(invoice) and order in store.related(invoice)
        assert store.launch(project,"static")["target"] == stage.key
        assert store.db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        print("PASS reopened persistent links and draft", flush=True)
        store.db.close()
        rollback.close()
        return

    assert dict(store.reconcile())[Ref("invoice",str(legacy["id"]))] == [order]
    assert book.get_by_id(legacy["id"])["customer_name"] == "Legacy sample"
    name = store.get(client)["name"]
    candidates = [Ref("contact", str(book.create_contact(dict(display_name=name,
                  email=f"demo{i}@example.invalid", address="Example Street")))) for i in range(2)]
    before = store.db.total_changes
    assert set(dict(store.reconcile())[client]) == set(candidates)
    assert store.db.total_changes == before
    contact = candidates[0]
    rejected(LookupError, lambda: store.link((client,contact),(project,Ref("order","missing"))))
    assert contact not in store.related(client)
    store.link((client,contact),(order,project),(project,stage),(project,live))
    assert project in store.related(client) and client in store.related(contact)
    rejected(ValueError, lambda: store.launch(project,"static"))
    rejected(ValueError, lambda: store.launch(other,"static",stage))
    assert store.launch(None,"static")["target"] is None
    store.unlink(project,live)
    store.link((audio,channel),(other,product))
    shell = Workspace(app,store)
    shell.install()
    go("Web")
    tracker.search_query.set("Trial")
    settle()
    tracker._select_project_by_path(store.get(project)["path"])
    assert tracker.selected_project["id"] == project.key
    tracker.open_deck_for_selected()
    deck = tracker._project_decks[project.key]
    assert deck.business.winfo_exists()
    go("Physical")
    tracker._select_project_by_path(store.get(other)["path"])
    settle()
    def snapshot():
        return (tracker.selected_project["id"], tracker.search_query.get(),
                tracker.view_mode.get(), app.session.categories, app.session.scopes,
                tracker.project_tree.yview(), {k:v.get() for k,v in tracker.filter_toggles.items()})
    initial = snapshot()
    assert initial[0] == other.key
    shell.general()
    manager.navigate("compose")
    general = manager.sections["compose"]
    general._m_notes.set("Independent")
    state = manager.state
    shell.detach()
    settle()
    shell.detach()
    settle()
    assert manager.state is state and general._m_notes.get() == "Independent"
    assert initial == snapshot()
    h = History(deck)
    shell.record(h, project)
    draft = shell.compose(h,project,order=order)
    assert draft._m_email.get() == "demo0@example.invalid"
    assert draft._wc_folder.get() == store.get(project)["path"]
    draft._line_items[0].unit_price_cents = 10000
    draft._m_notes.set("Work in progress")
    h.back()
    draft = shell.compose(h,project,order=order)
    assert draft._m_notes.get() == "Work in progress" and draft._line_items[0].unit_price_cents == 10000
    edit = shell.record(h,contact)
    edit.inputs["email"].set("new@example.invalid")
    edit.save.invoke()
    settle()
    assert draft._m_notes.get() == "Work in progress"
    assert store.get(contact)["email"] == "new@example.invalid"
    assert general._m_notes.get() == "Independent"

    store.db.execute("""CREATE TRIGGER simulate_failure BEFORE INSERT ON context_v1
                        WHEN NEW.b='invoice' BEGIN SELECT RAISE(ABORT,'interrupted'); END""")
    rejected(RuntimeError,draft.save)
    assert len(book.list_invoices()) == 1 and book.get_next_preview(2030) == 2
    store.db.execute("DROP TRIGGER simulate_failure")
    invoice = draft.save()
    assert set(store.related(invoice)) == {project,contact,order}
    h.back()
    resumed = shell.compose(h,project,invoice)
    resumed._m_notes.set("Resumed")
    fields = resumed.fields()
    assert resumed.save() == invoice
    assert store.get(invoice)["notes"] == "Resumed"
    h.back()
    for origin,target in ((project,stage),(audio,channel),(other,product)):
        assert shell.publish(h,origin,target)["project"] == origin.key
        h.back()
    h.back()
    assert initial == snapshot()
    deck._handle_close()
    store.link((other,invoice))
    assert invoice in store.related(other)
    store.unlink(other,invoice)
    second = store.reserve(dict(fields, company_key="test"), [project,contact])
    book.finalize_invoice(second["id"], "/tmp/synthetic.pdf")
    shell.general()
    manager.navigate("outgoing")
    outgoing = manager.sections["outgoing"]
    outgoing._tree.selection_set(str(second["id"]))
    review = shell.outgoing()
    assert review.winfo_exists()
    link = next(w for w in review.winfo_children()[-1].winfo_children()
                if w.cget("text").startswith("Open project"))
    link.invoke()
    settle()
    assert review.state() == "withdrawn"
    review.history.back()
    review.history.back()
    assert outgoing._selected_registry_ids() == [second["id"]]
    shell.general()
    book.update_contact(int(contact.key),dict(display_name="Changed"))
    assert book.get_by_id(second["id"])["customer_name"] == name
    rejected(ValueError, lambda: shell.compose(h,project,Ref("invoice",str(second["id"]))))
    print("PASS navigation, decks, detached state, draft, contact, order, publishing, interrupted save",flush=True)
    # Rehearse rollback and reapply on disposable copies only.
    rehearsal = sqlite3.connect(":memory:")
    store.db.backup(rehearsal)
    def digest(db):
        return list(db.iterdump())
    expected = digest(rehearsal)
    assert list(rollback.execute("SELECT id,customer_name FROM invoices")) == [(legacy["id"], "Legacy sample")]
    assert list(rollback.execute("SELECT * FROM invoices")) == list(
        rehearsal.execute("SELECT * FROM invoices WHERE id=?", (legacy["id"],)))
    rollback.backup(rehearsal)
    assert digest(rehearsal) == digest(rollback)
    store.db.backup(rehearsal)
    assert digest(rehearsal) == expected
    rehearsal.close()
    rollback.close()
    store.db.close()
    print("PASS rollback and reapply on isolated copies", flush=True)
