"""Native preview shell. Loaded by windows_preview.py after I/O lockdown."""
from datetime import date
import json
from types import SimpleNamespace
import tkinter as tk
from tkinter import ttk, messagebox

import project_sqlite
from context_store import ContextStore, Ref
from invoice_manager.core.models import Company
from invoice_manager.theme import install_styles
from workspaces import Workspace, History, action


class Projects:
    def __init__(self, db):
        self.db = db
        names = ["North Studio", "Echo Records", "Field Works", "Twin Studio"]
        clients = [dict(id=f"00000000-0000-4000-8000-{i:012}", name=name,
                        vat=f"DEMO-00{i}", address=f"{9+i} Sample Street")
                   for i, name in enumerate(names, 1)]
        rows = []
        for i, (name, kind, owner) in enumerate([
            ("Spring campaign", "Photo", 0), ("Studio website", "Web", 0),
            ("Night sessions", "Audio", 1), ("Lamp prototype", "Physical", 2),
            ("Summer lookbook", "Photo", 3), ("Winter campaign", "Photo", 0)]):
            client = clients[owner]
            rows.append(dict(id=f"00000000-0000-4000-8000-{100+i:012}",
                project_name=name, project_type=kind, client_id=client["id"],
                client_name=client["name"], status="archived" if i == 5 else "active",
                path="memory://projects/" + name, metadata={}))
        project_sqlite.initialize(db, dict(version="1.0.0", clients=clients, projects=rows,
                                           archive_history=[]))
        self.reload()

    def reload(self):
        self.data = project_sqlite.read(self.db)

    def get_client_projects(self, key):
        return [r for r in self.data["projects"] if r["client_id"] == key]


from contact_roles import Roles, SCHEMA


class DemoStore(Roles, ContextStore):
    def __init__(self, projects, invoices, book):
        self.projects, self.db, self.book = Projects(projects), invoices, book
        self.catalog = {}
        self.db.executescript(SCHEMA)
        self.db.executescript("""
            CREATE TEMP TABLE pending(kind TEXT, key TEXT);
            CREATE TEMP TRIGGER link_invoice AFTER INSERT ON main.invoices BEGIN
              INSERT INTO context_v1 SELECT kind,key,'invoice',NEW.id FROM pending;
            END;
        """)
        for i, client in enumerate(self.projects.data["clients"]):
            for role in (["studio", "accounts"] if i == 3 else ["accounts"]):
                contact = book.create_contact(dict(display_name=client["name"],
                    email=role + "@" + client["name"].lower().replace(" ", "") + ".invalid",
                    vat=f"DEMO-00{i+1}", address=f"{10+i} Sample Street"))
                if i != 3:
                    self.link((Ref("client", client["id"]), Ref("contact", str(contact))))
        for name, email in [("Mira Chen","mira@northstudio.invalid"),
                            ("Sam Rivera","sam@accounts.invalid")]:
            book.create_contact(dict(display_name=name, email=email))
        self.items = [Ref("project", p["id"]) for p in self.projects.data["projects"]]
        for index, tool, slug, name in [
            (1,"static","north/stage","Staging site"), (1,"static","north/live","Public site"),
            (2,"channels","echo/music","Music channel"), (3,"webshop","field/lamp","Product photos")]:
            dest = Ref("destination",slug)
            self.catalog[dest] = dict(tool=tool, label=name)
            self.link((self.items[index],dest))
        self.order = Ref("order","demo-shop/101")
        self.catalog[self.order] = dict(number="DEMO-101", label="Lamp prototype")
        self.link((self.items[3], self.order))
        for index in (0,3,5):
            item = self.items[index]
            contact = self.billing(item)
            bill = self.get(contact)
            refs = [item,contact] + ([self.order] if index == 3 else [])
            draft = self.reserve(dict(company_key="demo", invoice_date=date.today().isoformat(),
                customer_name=bill["display_name"], customer_email=bill["email"],
                customer_address=bill["address"], customer_vat=bill["vat"],
                line_items=[dict(description=self.get(item)["project_name"], quantity=1,
                                 unit_price_cents=45000+index*1000, vat_rate=21)]), refs)
            if index:
                book.finalize_invoice(draft["id"], f"memory://invoice/{index}")

    def billing(self, project):
        client = Ref("client",self.get(project)["client_id"])
        return self.assigned(client) or next((r for r in self.related(client) if r.kind == "contact"), None)

    def _reserve_linked(self, draft, refs):
        self.db.executemany("INSERT INTO pending VALUES (?,?)", [(r.kind,r.key) for r in refs])
        try:
            return self.book.reserve_and_return_row(int(draft["invoice_date"][:4]), draft)
        finally:
            self.db.execute("DELETE FROM pending")

    def resolve_folder(self, p, project):
        if p["status"] != "active" or not p["path"].startswith("memory://projects/"):
            raise ValueError("Unavailable project")
        return p["path"]


class Browser:
    def __init__(self, parent, title, columns, source, open_record):
        self.frame = ttk.Frame(parent, padding=18)
        self.source = source
        self.query = tk.StringVar()
        bar = ttk.Frame(self.frame)
        bar.pack(fill="x", pady=(0,12))
        ttk.Label(bar, text=title, font=("Segoe UI", 15, "bold")).pack(side="left")
        ttk.Entry(bar, textvariable=self.query, width=28).pack(side="right")
        ttk.Label(bar, text="Filter  ").pack(side="right")
        self.bar = ttk.Frame(self.frame)
        self.bar.pack(side="bottom",fill="x",pady=(14,0))
        self.tree = ttk.Treeview(self.frame, columns=columns, show="headings", selectmode="browse")
        scroll = ttk.Scrollbar(self.frame, command=self.tree.yview)
        scroll.pack(side="right",fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(fill="both", expand=True)
        for i, col in enumerate(columns):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=195 if not i else 122, minwidth=60, anchor="center")
        self.query.trace_add("write", lambda *_: self.refresh())
        def selected(*_):
            if self.current():
                open_record(self.current())
        self.tree.bind("<Double-1>",selected)
        self.tree.bind("<Return>",selected)
        self.button("Open record", selected)
        self.refresh()

    def button(self, label, fn):
        ttk.Button(self.bar,text=label,command=fn).pack(side="left",padx=(0,8))

    def current(self):
        return self.refs.get(next(iter(self.tree.selection()), None))

    def refresh(self):
        old = self.current() if hasattr(self,"refs") else None
        pos = self.tree.yview()[0]
        self.tree.delete(*self.tree.get_children())
        self.refs = {}
        selected = None
        for ref, values in self.source():
            if self.query.get().casefold() not in " ".join(values).casefold():
                continue
            key = self.tree.insert("", "end", values=values)
            self.refs[key] = ref
            if ref == old:
                selected = key
        if self.refs:
            self.tree.selection_set(selected or next(iter(self.refs)))
            self.tree.yview_moveto(pos)


class Preview(Workspace):
    def __init__(self, root, projects, invoices, book):
        self.root = root
        root.title("FastRack Preview | Billing and project contacts | Synthetic data only")
        store = DemoStore(projects,invoices,book)
        company = Company("demo","Example Studio","Example Studio","DEMO",[],"Demo",
                          template_path="memory://demo")
        config = SimpleNamespace(companies=[company], get_company=lambda key:company)
        state = SimpleNamespace(config=config, registry=book, year=date.today().year)
        super().__init__(SimpleNamespace(root=root, invoice_manager=SimpleNamespace(state=state),
                                         project_tracker=SimpleNamespace()),store)
        self.app = self
        self.decks = {}
        self._right_panel = "tracker"
        install_styles(root)
        style = ttk.Style(root)
        style.configure("Treeview",rowheight=35,font=("Segoe UI",10))
        style.configure("Treeview.Heading",font=("Segoe UI",10,"bold"),padding=7)
        style.configure("TButton",padding=(10,7))
        root.geometry("1000x640")
        root.minsize(800,490)
        header = tk.Frame(root,bg="#112638",padx=22,pady=17)
        header.pack(fill="x")
        tk.Label(header,text="FastRack   /   Preview",font=("Segoe UI",17,"bold"),
                 bg="#112638",fg="white").pack(side="left")
        tk.Label(header,text="SYNTHETIC DATA    •    OFFLINE    •    RESETS ON EXIT",
                 bg="#112638",fg="#72e0ce",font=("Segoe UI",10,"bold")).pack(side="right")
        nav = ttk.Frame(root,padding=(16,12))
        nav.pack(fill="x")
        for label, fn in [("Projects",lambda:self._raise_right_panel("tracker")),
                          ("Business   Ctrl+B",self.general),("Float / dock Business",self.detach),
                          ("Review links",self.review),("Try these workflows",self.guide)]:
            ttk.Button(nav,text=label,command=fn).pack(side="left",padx=4)
        self.hint = tk.StringVar(value="Start with Spring campaign. Open a deck, then select another project in the tracker.")
        ttk.Label(root,textvariable=self.hint,padding=(22,14),wraplength=760).pack(side="bottom",anchor="w")
        self.host = ttk.Frame(root)
        self.host.pack(fill="both",expand=True)
        self.tracker = Browser(self.host,"Projects",("Project","Client","Category","Status","Project contact"),
                               self.rows,lambda ref:self.record(History(root),ref))
        self.tracker.button("Open deck",lambda:self.on_project(self.show_deck))
        self.tracker.button("Create invoice",lambda:self.on_project(lambda ref:self.compose(History(root),ref)))
        self.tracker.button("Project contact",lambda:self.on_project(
            lambda ref:self.project_contact(History(root),ref)))
        self.tracker.button("Rename / archive",lambda:self.on_project(self.change))
        self.tracker.button("Preview publishing",lambda:self.on_project(self.choose))
        self.manager.container = tk.Frame(self.host)
        self.tabs = ttk.Notebook(self.manager.container)
        self.tabs.pack(fill="both",expand=True)
        self.browsers = []
        for kind, columns in [
            ("Invoices",("Invoice","Customer","Status","Total")),
            ("Orders",("Order","Product","Store")),("Clients",("Client / company","Projects","Contacts","Billing default")),
            ("Contacts",("Contact","Email","Clients"))]:
            browser = Browser(self.tabs,kind,columns,lambda k=kind:self.business(k),
                              lambda ref:self.record(History(self.manager.container),ref))
            self.tabs.add(browser.frame,text="  "+kind+"  ")
            self.browsers.append(browser)
            if kind in ("Clients","Contacts"):
                def manage(b=browser):
                    if b.current():
                        self.manage_links(History(self.manager.container), b.current())
                browser.button("Manage contacts" if kind=="Clients" else "Manage clients", manage)
        self.browsers[0].button("Refresh",self.refresh)
        self._raise_right_panel("tracker")
        root.bind("<Control-b>",lambda e:self.general())
        root.bind("<Control-i>",lambda e:self.on_project(lambda r:self.record(History(root),r)))
        root.protocol("WM_DELETE_WINDOW",self.close)

    def contact_label(self, owner):
        person = self.store.assigned(owner)
        return self.store.get(person)["display_name"] if person else "Not set"

    def rows(self):
        for ref in self.store.items:
            row = self.store.get(ref)
            yield ref, (row["project_name"],row["client_name"],row["project_type"],row["status"],self.contact_label(ref))

    def business(self, kind):
        if kind == "Invoices":
            for row in self.store.book.list_invoices():
                yield Ref("invoice",str(row["id"])), (f"#{row['sequence']:03}",row["customer_name"],
                    row["status"],f"{row['total_cents']/100:.2f} EUR")
        elif kind == "Contacts":
            for c in self.store.book.list_contacts():
                ref = Ref("contact",str(c["id"]))
                names = [self.store.get(r)["name"] for r in self.store.related(ref) if r.kind=="client"]
                yield ref,(c["display_name"],c["email"],", ".join(names) or "Unlinked")
        elif kind == "Clients":
            for c in self.store.projects.data["clients"]:
                ref = Ref("client",c["id"])
                related = self.store.related(ref)
                yield ref,(c["name"],str(sum(r.kind=="project" for r in related)),
                           str(sum(r.kind=="contact" for r in related)),self.contact_label(ref))
        else:
            yield self.store.order,("DEMO-101","Lamp prototype","Demo shop")

    def refresh(self):
        self.tracker.refresh()
        for browser in self.browsers:
            browser.refresh()

    def right_panel_showing(self,name):
        return self._right_panel == name

    def _raise_right_panel(self,name):
        self.refresh()
        self.tracker.frame.pack_forget()
        if not self.detached:
            self.manager.container.pack_forget()
        self._right_panel = name
        frame = self.tracker.frame if name == "tracker" else self.manager.container
        frame.pack(fill="both",expand=True)

    def detach(self):
        if self.detached:
            super().detach()
            self._raise_right_panel("invoice")
        else:
            super().detach()
            self.manager.container.tk.call("wm","title",self.manager.container,"FastRack Preview | Business • Synthetic")
            self.manager.container.tk.call("wm","geometry",self.manager.container,"840x480")
            self._raise_right_panel("tracker")

    def on_project(self,fn):
        ref = self.tracker.current()
        if ref:
            fn(ref)
        else:
            self.hint.set("Select a project first.")

    def show_deck(self,ref):
        deck = self.decks.get(ref)
        if not deck or not deck.winfo_exists():
            deck = self.decks[ref] = tk.Toplevel(self.root)
            deck.title("FastRack Preview | Project deck")
            deck.label = ttk.Label(deck,padding=18,font=("Segoe UI",13,"bold"))
            deck.label.pack()
            action(deck,"Project contact",lambda:self.project_contact(History(deck),ref))
            action(deck,"Related records",lambda:self.record(History(deck),ref))
            action(deck,"Create invoice",lambda:self.compose(History(deck),ref))
            action(deck,"Preview publishing",lambda:self.choose(ref,deck))
        deck.label.configure(text=self.store.get(ref)["project_name"])
        deck.lift()
        return deck

    def change(self,ref):
        row = self.store.get(ref)
        page = History(self.root).push("Project details")
        name = tk.StringVar(page,value=row["project_name"])
        archived = tk.BooleanVar(page,value=row["status"]=="archived")
        ttk.Entry(page,textvariable=name,width=45).pack(padx=16,pady=12)
        ttk.Checkbutton(page,text="Archived",variable=archived).pack()
        def apply():
            if not name.get().strip():
                raise ValueError("Enter a project name")
            row.update(project_name=name.get().strip(),status="archived" if archived.get() else "active",
                       path="memory://projects/"+ref.key)
            self.store.projects.db.execute("UPDATE projects SET payload=? WHERE id=?",(json.dumps(row),ref.key))
            self.tracker.refresh()
            if ref in self.decks and self.decks[ref].winfo_exists():
                self.show_deck(ref)
            page.history.back()
        action(page,"Apply to demo",apply)
        return page

    def project_contact(self, history, project):
        client = self.store.company(project)
        page = history.push("Project contact")
        ttk.Label(page, text="Choose who handles this project. Billing stays with the company.",
                  padding=12).pack()
        def people():
            current = self.store.assigned(project)
            for ref in self.store.related(client):
                if ref.kind == "contact":
                    row = self.store.get(ref)
                    yield ref, (row["display_name"], row["email"], "Assigned" if current == ref else "")
        def select(person):
            self.store.assign(project,person)
            self.refresh()
            history.back()
        browser = Browser(page,self.store.get(project)["project_name"],("Contact","Email","Role"),
                          people,lambda ref:self.record(history,ref))
        browser.frame.pack(fill="both", expand=True)
        browser.button("Assign selected",lambda:browser.current() and select(browser.current()))
        browser.button("Clear assignment",lambda:select(None))
        browser.button("Manage company contacts",lambda:self.manage_links(history,client))
        page.browser = browser
        page.refresh = browser.refresh
        return page

    def manage_links(self, history, owner):
        company = owner.kind == "client"
        item = self.store.get(owner)
        title = item["name"] if company else item["display_name"]
        page = history.push("Manage contacts" if company else "Manage clients")
        ttk.Label(page, text="Unlinking clears billing and project roles at this company. Invoice history stays intact.",
                  padding=12).pack(side="bottom")
        def candidates():
            linked = set(self.store.related(owner))
            for ref, values in self.business("Contacts" if company else "Clients"):
                info = values[1] if company else values[2] + " contacts"
                client, person = (owner,ref) if company else (ref,owner)
                status = "Linked" if ref in linked else "Available"
                if self.store.assigned(client) == person:
                    status = "Billing default"
                yield ref, (values[0],info,status)
        def change(link):
            ref = browser.current()
            if not ref:
                return
            if link:
                self.store.link((owner,ref))
            else:
                self.store.unlink(owner,ref)
            browser.refresh()
            self.refresh()
        def open_item(ref):
            self.record(history,ref)
        browser = Browser(page,title,("Contact" if company else "Company",
                         "Email" if company else "People","Relationship"),candidates,open_item)
        browser.frame.pack(fill="both",expand=True)
        browser.button("Link selected",lambda:change(True))
        browser.button("Unlink selected",lambda:change(False))
        if company:
            def default(person):
                self.store.assign(owner,person)
                browser.refresh()
                self.refresh()
            action(page, "Set selected as billing default",
                   lambda: browser.current() and default(browser.current()))
            action(page, "Clear billing default", lambda:default(None))
        page.refresh = browser.refresh
        page.browser = browser
        return page

    def compose(self,history,project,invoice=None,contact=None,order=None):
        if not invoice and not self.store.billing(project):
            client = Ref("client",self.store.get(project)["client_id"])
            page = self.manage_links(history,client)
            def resume():
                if not self.store.billing(project):
                    raise ValueError("Link a contact first")
                history.back()
                self.compose(history,project,order=order)
            action(page,"Continue to invoice",resume)
            return page
        if not invoice and contact is None:
            contact = self.store.assigned(self.store.company(project))
        return super().compose(history,project,invoice,contact,order)

    def billing_details(self, project, contact):
        company = self.store.get(Ref("client",project["client_id"]))
        return dict(contact, display_name=company["name"], vat=company["vat"],
                    address=company["address"])

    def record(self,history,ref):
        self.refresh()
        page = super().record(history,ref)
        if ref.kind == "project":
            button = action(page,"Project contact",lambda:self.project_contact(history,ref))
            refresh_links = page.refresh
            def refresh_project():
                refresh_links()
                button.configure(text="Project contact  /  " + self.contact_label(ref))
            page.refresh = refresh_project
            refresh_project()
        if ref.kind in ("client","contact"):
            action(page,"Manage contacts" if ref.kind=="client" else "Manage clients",
                   lambda:self.manage_links(history,ref))
        if ref.kind=="invoice":
            row = self.store.get(ref)
            ttk.Label(page,text=row["customer_email"]+"   "+row["invoice_date"],padding=10).pack()
            for item in row["line_items"]:
                ttk.Label(page,text=item["description"]).pack()
            if row["status"]=="draft":
                def issue():
                    self.store.book.finalize_invoice(int(ref.key),"memory://issued/"+ref.key)
                    history.back()
                    self.record(history,ref)
                action(page,"Mark issued in demo",issue)
        return page

    def choose(self,ref,origin=None):
        h = History(origin or self.root)
        options = [r for r in self.store.related(ref) if r.kind=="destination"]
        page = h.push("Select a destination")
        ttk.Label(page,text=self.store.get(ref)["project_name"],padding=15).pack()
        if not options:
            ttk.Label(page,text="No linked destination. Nothing will be published.",padding=12).pack()
        for target in options:
            action(page,self.store.get(target)["label"],lambda r=target:self.publish(h,ref,r))

    def publish(self,history,project,destination):
        request = self.store.launch(project,self.store.get(destination)["tool"],destination)
        page = history.push("Publishing preview")
        ttk.Label(page,text="Dry run only",font=("Segoe UI",14,"bold"),padding=16).pack()
        for key in ("tool","folder","target"):
            ttk.Label(page,text=f"{key.title()}   {request[key]}",padding=8).pack(anchor="w")
        ttk.Label(page,text="No files or external services are used.",padding=14).pack()
        return request

    def guide(self):
        page = History(self.root).push("Try these workflows")
        for title, text in [
            ("Project to invoice","Open Spring campaign, then Create invoice. Double-click the line to edit the amount. Open Billing contact and go Back before saving."),
            ("Independent decks","Keep Studio website open in a deck. Select Night sessions in Projects. Preview publishing from each window."),
            ("Order and invoice","Open Business → Orders → DEMO-101. Start an invoice or follow the existing issued invoice back to its project."),
            ("Company contacts","In Business, select North Studio under Clients. Use Manage contacts to link Mira Chen. Start an invoice to choose the recipient."),
            ("Separate roles","Set a billing default in Manage contacts. In Projects, use Project contact to assign a different person."),
            ("Ambiguous contact","Open Review links. Choose one Twin Studio address, then create an invoice for Summer lookbook."),
            ("Preserve progress","Filter Business, float the window, then dock it. Rename or archive a synthetic project and follow its invoice back."),
            ("Reset","Close the main window and relaunch. No edits survive exit. Use made-up data only.")]:
            ttk.Label(page,text=title,font=("Segoe UI",11,"bold")).pack(anchor="w",padx=20,pady=(10,2))
            ttk.Label(page,text=text,wraplength=470).pack(anchor="w",padx=20,pady=(0,8))

    def close(self):
        if messagebox.askokcancel("Close FastRack Preview","Discard all synthetic changes and close the preview?"):
            self.root.destroy()

    def check_application_roles(self):
        from ui_contact_roles import RolesWindow
        from contact_roles import Directory
        state = self.manager.state
        state.config.get_wc_credentials_for_alles3d = lambda: None
        store = Directory(state.registry, self.store.projects)
        panel = RolesWindow(self.root,store,state,self.store.items[1].key,None,None)
        assert panel.project == self.store.items[1]
        people = state.registry.list_contacts()
        mira = next(str(c["id"]) for c in people if c["display_name"] == "Mira Chen")
        panel.table.selection_set(mira)
        panel.link()
        panel.assign(True)
        assert store.assigned(panel.project) == Ref("contact",mira)
        account = next(str(c["id"]) for c in people if c["display_name"]=="North Studio")
        panel.table.selection_set(account)
        panel.assign(False)
        store.update(panel.client,"Studio Company","TEST","Synthetic address")
        form = panel.invoice()
        assert form._binding == (panel.client.key, self.store.items[1].key, account)
        assert form._m_customer.get() == "Studio Company"
        assert form._m_email.get() == "changed@example.invalid"
        form._recipients.current(next(i for i,c in enumerate(form._people) if str(c["id"]) == mira))
        form._select_recipient()
        assert form._m_email.get() == "mira@northstudio.invalid"
        form._reset_manual()
        assert form._binding is None and not form._m_customer.get()
        form.parent.destroy()

    def check(self):
        self.root.update()
        project = self.store.items[0]
        self.tracker.query.set("Spring")
        deck = self.show_deck(project)
        h = History(deck)
        draft = self.compose(h,project)
        draft._m_notes.set("Preview")
        self.record(h,self.store.billing(project))
        h.back()
        assert draft._m_notes.get() == "Preview"
        invoice = draft.save()
        assert project in self.store.related(invoice)
        h.back()
        self.general()
        self.detach()
        self.root.update()
        self.detach()
        self.general()
        assert self.tracker.query.get() == "Spring"
        assert len(list(self.store.reconcile())) == 1
        review = self.review()
        review.winfo_children()[-1].invoke()
        assert self.store.billing(self.store.items[4])
        assert not list(self.store.reconcile())
        self.review().history.back()
        draft = self.compose(h,project,invoice)
        draft._m_notes.set("Resumed")
        assert draft.save() == invoice
        assert self.store.get(invoice)["notes"] == "Resumed"
        issued = next(w for w in h.pages[-1].winfo_children() if "text" in w.keys() and w.cget("text") == "Mark issued in demo")
        issued.invoke()
        assert self.store.get(invoice)["status"] == "issued"
        h.back()
        edit = self.record(h,self.store.billing(project))
        edit.inputs["email"].set("changed@example.invalid")
        edit.save.invoke()
        assert self.store.get(invoice)["customer_email"] != "changed@example.invalid"
        change = self.change(project)
        entry = change.winfo_children()[1]
        entry.insert("end"," test")
        change.winfo_children()[2].invoke()
        change.winfo_children()[3].invoke()
        assert self.store.get(project)["status"] == "archived"
        assert project in self.store.related(invoice)
        physical = self.store.items[3]
        order_draft = self.compose(h,physical,order=self.store.order)
        result = order_draft.save()
        assert self.store.order in self.store.related(result)
        h.back()
        for index, key in [(2,"echo/music"), (3,"field/lamp")]:
            self.publish(h,self.store.items[index],Ref("destination",key))
            h.back()
        try:
            self.store.launch(self.store.items[1],"static")
        except ValueError:
            pass
        else:
            raise AssertionError("Ambiguous publishing destination selected")
        self.publish(h,self.store.items[1],Ref("destination","north/stage"))
        h.back()
        client = Ref("client", self.store.get(project)["client_id"])
        page = self.manage_links(h,client)
        page.browser.query.set("Mira")
        person = page.browser.current()
        assert person and client not in self.store.related(person)
        page.browser.bar.winfo_children()[1].invoke()
        assert person in self.store.related(client) and client in self.store.related(person)
        h.back()
        picker = self.compose(h,self.store.items[1])
        next(w for w in picker.winfo_children() if "Mira" in w.cget("text")).invoke()
        form = h.pages[-1]
        next(w for w in form.winfo_children() if "text" in w.keys() and w.cget("text")=="Save draft").invoke()
        linked = self.store.book.list_invoices()[0]
        assert linked["customer_name"] == "North Studio"
        assert linked["customer_email"] == "mira@northstudio.invalid"
        assert linked["customer_vat"] == "DEMO-001"
        linked_ref = Ref("invoice",str(linked["id"]))
        assert person in self.store.related(linked_ref)
        h.back()
        h.back()
        website = self.store.items[1]
        account = self.store.billing(website)
        self.store.assign(client,account)
        roles = self.project_contact(h,website)
        roles.browser.query.set("Mira")
        roles.browser.bar.winfo_children()[1].invoke()
        assert self.store.assigned(website) == person and not self.store.assigned(project)
        assert self.store.assigned(client) == account
        draft = self.compose(h,website)
        assert draft._m_email.get() == self.store.get(account)["email"]
        draft.recipient.current(1)
        draft.recipient.event_generate("<<ComboboxSelected>>")
        self.root.update()
        assert draft._m_email.get() == "mira@northstudio.invalid"
        override = draft.save()
        assert person in self.store.related(override) and self.store.assigned(client) == account
        h.back()
        self.store.assign(client,person)
        assert self.store.billing(project) == person and self.store.assigned(website) == person
        assert self.store.get(linked_ref) == linked
        page = self.manage_links(h,person)
        page.browser.query.set("Echo")
        second = page.browser.current()
        page.browser.bar.winfo_children()[1].invoke()
        assert second in self.store.related(person) and client in self.store.related(person)
        page.browser.query.set("North")
        page.browser.bar.winfo_children()[2].invoke()
        assert client not in self.store.related(person) and second in self.store.related(person)
        assert self.store.assigned(client) is None and self.store.assigned(website) is None
        assert self.store.billing(website) == account
        try:
            self.store.assign(website,person)
        except ValueError:
            pass
        else:
            raise AssertionError("Unlinked person accepted")
        assert self.store.get(linked_ref) == linked and person in self.store.related(linked_ref)
        h.back()
        self.guide()
