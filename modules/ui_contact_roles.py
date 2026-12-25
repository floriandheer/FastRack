"""Shared company and project contact picker for the Hub and standalone windows."""
import sqlite3
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from contact_roles import Directory, Ref, enabled, is_personal, needs_client


def _app_state(state):
    if state is None:
        from invoice_manager.state import AppState
        state = AppState()
    return state


def open_roles(parent, *, state=None, project_id=None, contact_id=None, composer=None, on_done=None):
    if not enabled():
        return
    try:
        from shared_project_db import ProjectDatabase
        state = _app_state(state)
        directory = Directory(state.registry, ProjectDatabase())
        try:
            return RolesWindow(parent, directory, state, project_id, contact_id, composer, on_done)
        except Exception:
            directory.db.close()
            raise
    except Exception as exc:
        messagebox.showerror("Client contacts", str(exc), parent=parent)


def invoice_window(parent, state, on_done=None, on_close=None):
    """A new invoice in its own window over the caller, which stays as it
    was. Generating the invoice closes it and calls on_done(pdf_path).

    For an invoice tied to a project (set_billing), closing the window with
    changes keeps them as the project's unnumbered draft, restored the next
    time; generating removes it. on_close() runs when it is closed unsent.
    """
    import project_context
    from invoice_manager.core import debug_mode
    from invoice_manager.sections.compose import ComposeSection
    win = tk.Toplevel(parent)
    win.title("New invoice")
    win.geometry("1100x780")
    form = ComposeSection(win, state)
    form.mount()
    form.draft_baseline = None   # set once the form is filled for a project

    def project_id():
        return form._binding[1] if form._binding else None

    def generated(pdf):
        if not debug_mode.is_on():          # a test leaves the draft for the real one
            project_context.discard_draft(project_id())
        try:
            win.destroy()
        finally:
            if on_done:
                on_done(pdf)

    def close():
        pid = project_id()
        if pid and form.draft_baseline is not None and form.draft_fields() != form.draft_baseline:
            try:
                project_context.save_draft(pid, form.draft_fields())
            except (OSError, ValueError) as exc:
                if not messagebox.askyesno(
                        "Invoice draft", f"The draft could not be saved:\n{exc}\n\nClose anyway?",
                        parent=win):
                    return
        win.destroy()
        if on_close:
            on_close()

    form.on_generated = generated
    win.protocol("WM_DELETE_WINDOW", close)
    win.bind("<Escape>", lambda _e: close())
    return form


def _resolve_client_name(typed):
    """The typed name as the project database keys it (a contact's
    abbreviation when one matches), like the project creation forms."""
    try:
        from invoice_manager.contacts_resolver import resolve_client_folder_name
        return resolve_client_folder_name(typed).strip()
    except Exception:
        return typed.strip()


def open_project_invoice(parent, project_id, *, state=None, on_done=None, on_client_changed=None,
                         on_close=None):
    """Open a draft invoice for the project, filled in from its client, or
    the draft saved for it earlier.

    Personal projects are refused. A project without a real client (older
    photography projects say "Photo") asks for one and saves it on the
    project, then calls on_client_changed(). When nobody can be picked as
    the recipient, the contacts window opens on the project instead.
    on_done(pdf_path) runs once the invoice is generated, on_close() when
    its window is closed without generating.
    Returns the invoice form, the contacts window, or None.
    """
    if not enabled():
        return None
    try:
        from shared_project_db import ProjectDatabase
        projects = ProjectDatabase()
        project = projects.get_project_by_id(project_id)
        if not project:
            raise ValueError("Project unavailable. Refresh the project list.")
        if is_personal(project):
            raise ValueError("Personal projects aren't invoiced.")
        if needs_client(project):
            typed = simpledialog.askstring(
                "Invoice",
                f"Who is \u201c{project.get('project_name', '')}\u201d for?\n"
                "The client is saved on the project.",
                parent=parent)
            if not typed or not typed.strip():
                return None
            name = _resolve_client_name(typed)
            if name.casefold() == "personal" or needs_client(dict(project, client_name=name)):
                raise ValueError(f"\u201c{typed.strip()}\u201d can't be the client of this project.")
            projects.set_project_client(project_id, name)
            if on_client_changed:
                on_client_changed()
        state = _app_state(state)
        directory = Directory(state.registry, projects)
        try:
            owner = Ref("project", project_id)
            client = directory.company(owner)
            recipient = directory.recipient(client, owner)
            if recipient is None:
                return RolesWindow(parent, directory, state, project_id, None, None, on_done, on_close)
            form = invoice_window(parent, state, on_done, on_close)
            fill_project_invoice(form, directory, client, recipient, owner)
            directory.db.close()
            return form
        except Exception:
            directory.db.close()
            raise
    except Exception as exc:
        messagebox.showerror("Invoice", str(exc), parent=parent)
        return None


def fill_project_invoice(form, directory, client, recipient, project=None):
    """Bind the form to the client (and project) and fill it in: from the
    project's saved draft when there is one, else from the client."""
    import project_context
    form.set_billing(client.key, directory.details(client), directory.members(client),
                     recipient.key, directory.get(project) if project else None)
    draft = project_context.load_draft(project.key) if project else None
    if draft:
        form.restore_draft(draft)
        form.frame.winfo_toplevel().title("Invoice draft")
    if hasattr(form, "draft_baseline"):
        form.draft_baseline = form.draft_fields()


class RolesWindow:
    def __init__(self, parent, directory, state, project_id, contact_id, composer, on_done=None,
                 on_close=None):
        self.store, self.state, self.composer = directory, state, composer
        self.on_done = on_done
        self.on_close = on_close
        self.focus_contact = Ref("contact", str(contact_id)) if contact_id else None
        if project_id and is_personal(directory.get(Ref("project", project_id))):
            raise ValueError("Personal projects have no client contacts.")
        # "Personal" is not a company anyone is billed at.
        self.clients = sorted((c for c in directory.projects.data["clients"]
                               if not c.get("is_personal") and c["name"].casefold() != "personal"),
                              key=lambda c:c["name"].casefold())
        if not self.clients:
            raise ValueError("Create a client project first.")
        self.client_projects = []
        initial = None
        if project_id:
            initial = directory.company(Ref("project",project_id)).key
        elif contact_id:
            row = directory.db.execute("SELECT x FROM context_v1 WHERE a='client' AND b='contact' AND y=? ORDER BY x",
                                       (str(contact_id),)).fetchone()
            initial = row[0] if row else None
        index = next((i for i,c in enumerate(self.clients) if c["id"] == initial), None)
        if index is None and project_id:
            raise ValueError("This project has no available client.")
        win = self.window = tk.Toplevel(parent)
        win.title("Client contacts")
        win.bind("<Destroy>",lambda e: directory.db.close() if e.widget is win else None)
        win.minsize(760,480)
        box = ttk.Frame(win,padding=14)
        box.pack(fill="both", expand=True)
        for label, attr in (("Client / company","companies"), ("Project","projects")):
            row = ttk.Frame(box)
            row.pack(fill="x",pady=3)
            ttk.Label(row,text=label,width=19).pack(side="left")
            combo = ttk.Combobox(row,state="readonly")
            combo.pack(side="left",fill="x",expand=True)
            setattr(self,attr,combo)
        self.companies.configure(values=[f"{c['name']}   [{c['id'][:8]}]" for c in self.clients])
        self.companies.current(index or 0)
        self.companies.bind("<<ComboboxSelected>>",lambda e:self.load_company())
        self.projects.bind("<<ComboboxSelected>>",lambda e:self.refresh())
        self.info = ttk.Label(box,wraplength=730,padding=6)
        self.info.pack(fill="x")
        row = ttk.Frame(box)
        row.pack(fill="x")
        ttk.Label(row,text="Find contact",width=19).pack(side="left")
        self.search = tk.StringVar(win)
        ttk.Entry(row,textvariable=self.search).pack(side="left",expand=True,fill="x")
        self.search.trace_add("write",lambda *_:self.refresh())
        grid = ttk.Frame(box)
        grid.pack(fill="both",expand=True,pady=8)
        self.table = ttk.Treeview(grid,columns=("Name","Email","Company","Project"),
                                  show="headings",selectmode="browse",height=10)
        for col,width in zip(self.table["columns"],(180,240,125,110)):
            self.table.heading(col,text=col)
            self.table.column(col,width=width)
        scroll = ttk.Scrollbar(grid,command=self.table.yview)
        scroll.pack(side="right",fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill="both",expand=True)
        self.memberships = ttk.Label(box,wraplength=730,padding=5)
        self.memberships.pack(fill="x")
        self.table.bind("<<TreeviewSelect>>",self.show_memberships)
        def buttons(items):
            bar = ttk.Frame(box)
            bar.pack(fill="x",pady=3)
            for label, command in items:
                ttk.Button(bar,text=label,command=lambda fn=command:self.run(fn)).pack(side="left",padx=2)
        buttons([("Link",self.link),("Unlink",self.unlink),("Set billing default",lambda:self.assign(False)),
                 ("Clear default",lambda:self.assign(False,True)),("Billing details",self.edit_company)])
        buttons([("Set project contact",lambda:self.assign(True)),
                 ("Clear project contact",lambda:self.assign(True,True)),
                 ("Refresh",self.refresh),("Use for invoice" if composer else "Create invoice",self.invoice)])
        self.load_company(project_id)

    def run(self, fn):
        try:
            fn()
        except (ValueError, sqlite3.Error) as exc:
            messagebox.showwarning("Client contacts",str(exc),parent=self.window)

    def load_company(self, project_id=None):
        self.client = Ref("client",self.clients[self.companies.current()]["id"])
        self.store.projects.reload()
        rows = self.client_projects = self.store.projects.get_client_projects(self.client.key)
        self.projects.configure(values=["Company only"] + [
            f"{p['project_name']}   /   {p['project_type']}   [{p['id'][:8]}]" for p in rows])
        self.projects.current(next((i+1 for i,p in enumerate(rows) if p["id"] == project_id),0))
        self.refresh()

    @property
    def project(self):
        index = self.projects.current()
        return Ref("project",self.client_projects[index-1]["id"]) if index > 0 else None

    def selected(self):
        keys = self.table.selection()
        if not keys:
            raise ValueError("Select a contact first.")
        return Ref("contact",keys[0])

    def refresh(self):
        selected = self.table.selection()
        self.table.delete(*self.table.get_children())
        default = self.store.assigned(self.client)
        project = self.store.assigned(self.project) if self.project else None
        linked = {str(c["id"]) for c in self.store.members(self.client)}
        names = {}
        for c in self.store.book.list_contacts():
            key = str(c["id"])
            ref = Ref("contact",key)
            names[ref] = c["display_name"] or c["email"] or "#"+key
            if self.search.get().casefold() not in (names[ref]+" "+c["email"]).casefold():
                continue
            self.table.insert("","end",iid=key,values=(names[ref],c["email"],
                "Billing default" if ref==default else "Linked" if key in linked else "",
                "Assigned" if ref==project else ""))
        self.info.configure(text=f"Billing default: {names.get(default, 'Not set')}     "
                                 f"Project contact: {names.get(project, 'Not set')}")
        key = self.focus_contact.key if self.focus_contact else next(iter(selected),None)
        if key and self.table.exists(key):
            self.table.selection_set(key)
            self.table.see(key)
        self.focus_contact = None
        self.show_memberships()

    def show_memberships(self, _event=None):
        keys = self.table.selection()
        if not keys:
            self.memberships.configure(text="")
            return
        ids = {row[0] for row in self.store.db.execute(
            "SELECT x FROM context_v1 WHERE a='client' AND b='contact' AND y=?", (keys[0],))}
        names = [c["name"] for c in self.clients if c["id"] in ids]
        self.memberships.configure(text="Linked companies: " + (", ".join(names) or "None"))

    def link(self):
        self.store.link(self.client,self.selected())
        self.refresh()

    def unlink(self):
        person = self.selected()
        if messagebox.askyesno("Unlink contact",
                "Remove this company link and its billing and project assignments? Existing invoices stay unchanged.",
                parent=self.window):
            self.store.unlink(self.client,person)
            self.refresh()

    def assign(self, project, clear=False):
        owner = self.project if project else self.client
        if not owner:
            raise ValueError("Choose a project first.")
        if project and self.store.company(owner) != self.client:
            raise ValueError("Project client changed. Reopen this window.")
        self.store.assign(owner,None if clear else self.selected())
        self.refresh()

    def edit_company(self):
        client = self.client
        row = self.store.details(client)
        editor = tk.Toplevel(self.window)
        editor.title("Company billing details")
        editor.transient(self.window)
        fields = {}
        for key,label in (("legal_name","Legal name"),("vat","VAT"),("address","Address")):
            ttk.Label(editor,text=label).pack(anchor="w",padx=10)
            field = tk.Text(editor,width=48,height=4 if key=="address" else 1)
            field.insert("1.0",row[key])
            field.pack(padx=10,pady=5)
            fields[key] = field
        def save():
            self.store.update(client,*(field.get("1.0","end-1c") for field in fields.values()))
            editor.destroy()
        ttk.Button(editor,text="Save",command=lambda:self.run(save)).pack(pady=8)

    def invoice(self):
        project = self.project
        if project and self.store.company(project) != self.client:
            raise ValueError("Project client changed. Reopen this window.")
        recipient = self.store.recipient(self.client, project)
        members = self.store.members(self.client)
        if not members:
            raise ValueError("Link a contact to the company first.")
        if not recipient:
            recipient = self.selected()
            if recipient.key not in {str(c["id"]) for c in members}:
                raise ValueError("Choose a linked recipient or set the billing default.")
        form = self.composer
        if form is None:
            form = invoice_window(self.window.master, self.state, self.on_done, self.on_close)
            fill_project_invoice(form, self.store, self.client, recipient, project)
        else:
            if form._m_customer.get() and not messagebox.askyesno("Change billing details",
                    "Replace the billing fields? Line items and notes will stay in place.",parent=self.window):
                return
            form.set_billing(self.client.key,self.store.details(self.client),members,recipient.key,
                             self.store.get(project) if project else None)
        self.window.destroy()
        return form
