"""Lab-only Tk adapter. Each launch owns its own history of live views."""
from datetime import date
import json
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, ttk

from context_store import Ref
from invoice_manager.sections.compose import ComposeSection
from invoice_manager.core.models import LineItem
from invoice_manager.core.registry import _draft_to_row


class History:
    def __init__(self, origin):
        self.origin = origin
        self.pages = []
        self.focus = []

    def push(self, title):
        previous = self.pages[-1] if self.pages else self.origin
        self.focus.append(previous.focus_lastfor())
        if self.pages:
            previous.withdraw()
        page = tk.Toplevel(self.origin)
        page.history = self
        page.title("FastRack Preview | " + title)
        page.minsize(360, 110)
        page.protocol("WM_DELETE_WINDOW", self.back)
        page.bind("<Alt-Left>", lambda e: self.back())
        ttk.Button(page, text="Back", command=self.back).pack(anchor="w")
        self.pages.append(page)
        return page

    def back(self):
        leaving = self.pages.pop()
        if hasattr(leaving, "suspend"):
            leaving.suspend()
        leaving.destroy()
        parent = self.pages[-1] if self.pages else self.origin
        top = parent.winfo_toplevel()
        top.tk.call("wm", "deiconify", top)
        top.lift()
        focus = self.focus.pop()
        if self.pages and hasattr(parent, "refresh"):
            parent.refresh()
        if focus and focus.winfo_exists():
            focus.focus_set()
        else:
            parent.focus_set()


def action(parent, label, command):
    def invoke():
        try:
            return command()
        except (ValueError, LookupError, OSError, RuntimeError) as error:
            messagebox.showwarning("FastRack preview", str(error), parent=parent)
    widget = ttk.Button(parent, text=label, command=invoke)
    widget.pack(fill="x")
    return widget


class Draft(ComposeSection):
    """Reuse the actual composer, with only local draft saving enabled."""
    def _build_wc_pane(self, parent):
        self._wc_pane = tk.Frame(parent)
        self._build_wc_form(self._wc_pane)

    def _generate_invoice(self):
        self.save()

    def _maybe_fill_from_contact(self):
        pass  # contextual billing is ID-based

    def _on_contact_pick(self, _event=None):
        self._m_customer.set(self.customer)

    def prepare(self, project, contact, existing):
        self.mount()
        self._mode_chips.pack_forget()
        ttk.Label(self.parent, text=project["path"]).pack(before=self.frame)
        self._customer_cb.configure(values=[])
        self.customer = existing["customer_name"] if existing else contact["display_name"]
        self._m_customer.set(self.customer)
        self._m_email.set(existing["customer_email"] if existing else contact["email"])
        self._m_vat.set(existing["customer_vat"] if existing else contact["vat"])
        self._m_address.insert("1.0", existing["customer_address"] if existing else contact["address"])
        self._wc_folder.set(project["path"])
        self._wc_desc.set(project["project_name"])
        self._wc_fields["email"].set(contact["email"])
        if existing:
            self._m_company.set(existing["company_key"])
            self._m_date.set(existing["invoice_date"])
            self._m_notes.set(existing["notes"])
            self._m_year.set(str(existing["year"]))
            self._line_items[:] = [LineItem.from_dict(i) for i in existing["line_items"]]
            self._expense_items[:] = [LineItem.from_dict(i) for i in existing["expense_items"]]
        else:
            self._line_items.append(LineItem(project["project_name"], 1, 0, 21))
        self._refresh_items()
        # Disable the original PDF and reset controls in this sandbox.
        def visit(w):
            if "text" in w.keys() and ("Generate PDF" in w.cget("text") or w.cget("text") == "Reset"):
                w.pack_forget()
            for child in w.winfo_children():
                visit(child)
        visit(self._manual_pane)

    def snapshot(self):
        names = ("_m_company","_m_year","_m_date","_m_customer","_m_vat","_m_email","_m_notes")
        return ({key:getattr(self,key).get() for key in names},
                self._m_address.get("1.0", "end-1c"), self._line_items[:], self._expense_items[:])

    def restore(self, snapshot):
        fields, address, items, expenses = snapshot
        for key, value in fields.items():
            getattr(self, key).set(value)
        self._m_address.delete("1.0","end")
        self._m_address.insert("1.0", address)
        self._line_items[:] = items
        self._expense_items[:] = expenses
        self._refresh_items()

    def fields(self):
        when = date.fromisoformat(self._m_date.get())
        if when.year != int(self._m_year.get()) or not self._m_customer.get().strip():
            raise ValueError("Check customer and invoice year")
        return dict(invoice_date=when.isoformat(), customer_name=self._m_customer.get(),
                    customer_email=self._m_email.get(), customer_vat=self._m_vat.get(),
                    customer_address=self._m_address.get("1.0", "end-1c"), notes=self._m_notes.get(),
                    line_items=self._line_items, expense_items=self._expense_items)


class Workspace:
    def __init__(self, app, store):
        self.app, self.store = app, store
        self.manager = app.invoice_manager
        self.tracker = app.project_tracker
        self.suspended = {}
        self.detached = False
        self.previous = 'tracker'

    def install(self):
        self.app.root.bind("<Control-b>", lambda e: self.general())
        self.app.root.bind("<Control-i>", lambda e: self.selected())
        self.tracker.project_tree.bind("<Control-Return>", lambda e: self.selected())
        action(self.tracker.invoice_btn.master, "Related records", self.selected)
        original_open = self.tracker.open_deck_for_selected
        def open_deck():
            original_open()
            selected = self.tracker.selected_project
            if selected:
                deck = self.tracker._project_decks[selected["id"]]
                self.deck(deck, Ref("project", selected["id"]))
        self.tracker.open_deck_for_selected = open_deck
        bar = self.manager.topbar
        action(bar, "Related records", self.outgoing)
        action(bar, "Review links", self.review)
        action(bar, "Float / dock", self.detach)
        def replace_detach(w):
            if "text" in w.keys() and w.cget("text") == chr(0x29c9):
                w.configure(command=self.detach)
            for child in w.winfo_children():
                replace_detach(child)
        replace_detach(bar)

    def review(self):
        history = History(self.manager.container)
        page = history.push("Suggested links")
        suggestions = list(self.store.reconcile())
        if not suggestions:
            ttk.Label(page, text="All suggested links have been reviewed.", padding=20).pack()
        for source, choices in suggestions:
            row = self.store.get(source)
            label = row.get("name") or row.get("project_name") or source.key
            ttk.Label(page, text=f"{source.kind.title()} {label} · {len(choices)} candidates").pack()
            for candidate in choices:
                row = self.store.get(candidate)
                label = row.get("email") or row.get("number") or candidate.key
                def accept(a=source, b=candidate):
                    self.store.link((a,b))
                    history.back()
                action(page, f"Confirm {label} · {candidate.key}", accept)
        return page

    def general(self):
        # The Hub's category selection is untouched. Keep the tracker mounted.
        if self.detached:
            self.manager.container.tk.call("raise", self.manager.container)
        elif self.app.right_panel_showing("invoice"):
            self.app._raise_right_panel(self.previous)
        else:
            self.previous = self.app._right_panel
            self.app._raise_right_panel("invoice")

    def detach(self):
        frame = self.manager.container
        if not self.detached:
            frame.pack_forget()
            frame.tk.call("wm", "manage", frame)
            frame.tk.call("wm", "protocol", frame, "WM_DELETE_WINDOW", frame.register(self.detach))
            frame.tk.call("wm", "title", frame, "Business")
            if self.app.right_panel_showing("invoice"):
                self.app._raise_right_panel(getattr(self, "previous", "tracker"))
        else:
            frame.tk.call("wm", "forget", frame)
            frame.pack(fill="both", expand=True)
        self.detached = not self.detached

    def outgoing(self):
        section = self.manager.sections["outgoing"]
        ids = section._selected_registry_ids() if self.manager._active == "outgoing" else []
        if len(ids) != 1:
            raise ValueError("Select one outgoing invoice")
        return self.record(History(self.manager.container), Ref("invoice", str(ids[0])))

    def selected(self):
        row = self.tracker.selected_project
        if not row:
            raise ValueError("Select a project")
        return self.record(History(self.app.root), Ref("project", row["id"]))

    def deck(self, deck, ref):
        if hasattr(deck, "business"):
            return deck.business
        def refresh():
            deck._project = self.store.get(ref)
            return self.record(History(deck), ref)
        deck.business = action(deck, "Business and publishing", refresh)
        deck._run_action = lambda script: refresh()
        deck.update_idletasks()
        deck.geometry(f"{deck.winfo_reqwidth()}x{deck.winfo_reqheight()}")
        return deck.business

    def show_deck(self, ref):
        from ui_project_deck import ProjectDeckWindow
        deck = self.tracker._project_decks.get(ref.key)
        if not deck or not deck.winfo_exists():
            deck = ProjectDeckWindow(self.app.root, self.store.get(ref), tracker_app=self.tracker,
                offset_index=len(self.tracker._project_decks),
                on_close=lambda key=ref.key: self.tracker._project_decks.pop(key, None))
            self.tracker._project_decks[ref.key] = deck
        self.deck(deck, ref)
        deck.focus_deck()

    def record(self, history, ref):
        row = self.store.get(ref)
        related = self.store.related(ref)
        page = history.push(ref.kind)
        title = next((row[k] for k in ("project_name", "name", "display_name", "customer_name",
                                       "number", "label") if k in row), ref.key)
        ttk.Label(page, text=f"{ref.kind.title()}   {title}   {ref.key}", padding=12).pack()
        if ref.kind == "contact":
            inputs = {}
            for key in ("display_name", "email", "vat", "address"):
                ttk.Label(page, text=key).pack(anchor="w")
                inputs[key] = tk.StringVar(page, value=row[key])
                ttk.Entry(page, textvariable=inputs[key], width=50).pack()
            def update():
                self.store.book.update_contact(int(ref.key), {k:v.get() for k,v in inputs.items()})
                history.back()
            page.inputs = inputs
            page.save = action(page, "Save contact", update)
        if ref.kind == "project":
            action(page,"Show deck",lambda: self.show_deck(ref))
            ttk.Label(page, text=row["path"]).pack()
            action(page, "Create invoice", lambda: self.compose(history, ref))
            for dest in (r for r in related if r.kind == "destination"):
                site = self.store.get(dest)
                action(page, "Preview " + site["label"],
                       lambda d=dest: self.publish(history, ref, d))
        if ref.kind == "order":
            for p in (r for r in related if r.kind == "project"):
                action(page, "Invoice order for " + self.store.get(p)["project_name"],
                       lambda p=p: self.compose(history, p, order=ref))
        if ref.kind == "invoice":
            ttk.Label(page, text=f"#{row['sequence']}   {row['status']}   {row['total_cents']/100:.2f} {row['currency']}").pack()
            if row["status"] == "draft":
                for p in (r for r in related if r.kind == "project"):
                    action(page, "Continue draft · " + p.key, lambda p=p: self.compose(history,p,ref))
        links = ttk.Frame(page)
        links.pack(fill="x")
        def refresh():
            for child in links.winfo_children():
                child.destroy()
            for item in self.store.related(ref):
                self.related_button(links, history, item)
        page.refresh = refresh
        refresh()
        return page

    def related_button(self, page, history, item):
        try:
            target = self.store.get(item)
        except LookupError:
            ttk.Label(page, text=f"Unavailable {item.kind} · {item.key}").pack()
            return
        label = next((str(target[k]) for k in ("project_name","name","display_name",
                      "sequence","number","label") if k in target), item.key)
        if item.kind == "contact" and target.get("email"):
            label += " (" + target["email"] + ")"
        action(page, f"Open {item.kind} · {label}", lambda r=item: self.record(history,r))

    def billing_details(self, project, contact):
        return contact

    def compose(self, history, project, invoice=None, contact=None, order=None):
        p = self.store.get(project)
        existing = self.store.get(invoice) if invoice else None
        if existing and (existing["status"] != "draft" or project not in self.store.related(invoice)):
            raise ValueError("Draft unavailable")
        owner = invoice or Ref("client", p["client_id"])
        choices = [r for r in self.store.related(owner) if r.kind == "contact"]
        if not choices:
            raise ValueError("Confirm a billing contact first")
        if contact is None and len(choices) > 1:
            page = history.push("Choose billing contact")
            for c in choices:
                action(page, self.store.get(c)["display_name"] + " · " + self.store.get(c)["email"] + " (#" + c.key + ")",
                       lambda c=c: self.compose(history, project, invoice, c, order))
            return page
        contact = contact or choices[0]
        if contact not in choices or (order and order not in self.store.related(project)):
            raise ValueError("Unconfirmed relationship")
        bill = self.billing_details(p, self.store.get(contact))
        key = (history.origin, project, contact, order, invoice)
        page = history.push("Invoice · " + p["project_name"])
        action(page, "Billing contact", lambda: self.record(history, contact))
        draft = Draft(page, self.manager.state)
        def save():
            fields = draft.fields()
            if existing:
                if self.store.get(invoice) != existing:
                    raise ValueError("Draft changed in another window. Reopen to review.")
                if int(fields["invoice_date"][:4]) != existing["year"]:
                    raise ValueError("A reserved draft must keep its year")
                if [x.to_dict() for x in draft._expense_items] != existing["expense_items"]:
                    raise ValueError("Expense changes require a new draft")
                data = _draft_to_row(dict(fields, company_key=existing["company_key"]),
                                     year=existing["year"], sequence=existing["sequence"])
                keys = ("customer_name","customer_email","customer_vat","customer_address",
                        "invoice_date","line_items_json","subtotal_cents","vat_cents","total_cents","notes")
                self.store.book.update_draft(existing["id"], {k:data[k] for k in keys})
                result = invoice
            else:
                company = draft._current_company()
                if not company:
                    raise ValueError("Select a company")
                if self.store.get(project)["client_id"] != owner.key or contact not in self.store.related(owner):
                    raise ValueError("Billing relationship changed. Review before saving.")
                refs = [project,contact] + ([order] if order else [])
                row = self.store.reserve(dict(fields, company_key=company.key), refs)
                result = Ref("invoice", str(row["id"]))
            del page.suspend
            history.back()
            self.record(history, result)
            return result
        draft.save = save
        action(page, "Save draft", save)
        draft.prepare(p, bill, existing)
        if key in self.suspended:
            contact, snapshot = self.suspended.pop(key)
            draft.restore(snapshot)
        if not existing and len(choices) > 1:
            bar = ttk.Frame(page)
            bar.pack(before=draft.frame, fill="x", padx=12, pady=4)
            ttk.Label(bar, text="Recipient for this invoice  ").pack(side="left")
            labels = []
            for person in choices:
                row = self.store.get(person)
                labels.append(f"{row['display_name']}  /  {row['email']}  (#{person.key})")
            recipient = ttk.Combobox(bar, values=labels, state="readonly")
            recipient.pack(side="left", fill="x", expand=True)
            if contact in choices:
                recipient.current(choices.index(contact))
            def choose_recipient(_event):
                nonlocal contact
                contact = choices[recipient.current()]
                draft._m_email.set(self.store.get(contact)["email"])
            recipient.bind("<<ComboboxSelected>>", choose_recipient)
            draft.recipient = recipient
        page.suspend = lambda: self.suspended.update({key: (contact, draft.snapshot())})
        return draft

    def publish(self, history, project, destination):
        tool = self.store.get(destination)["tool"]
        request = self.store.launch(project, tool, destination)
        result = subprocess.run([sys.executable, "-ISB", "/app/tests/lab/standalone.py"],
                                input=json.dumps(request), text=True, capture_output=True,
                                timeout=10)
        if result.returncode:
            raise RuntimeError(result.stderr or "Tool failed")
        preview = json.loads(result.stdout.strip().splitlines()[-1])
        if preview != self.store.launch(project, tool, destination):
            raise ValueError("Project changed during preview")
        page = history.push("Publishing preview")
        ttk.Label(page, text=preview["folder"] + " → " + preview["target"]).pack()
        return preview
