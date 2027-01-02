"""Company memberships, billing defaults and project contacts, scoped to a registry."""
from dataclasses import dataclass
import os
from pathlib import Path


def enabled():
    override = os.environ.get("FASTRACK_CONTACT_ROLES")
    if override is not None:
        return override == "1"
    # The RAM-only Windows preview deliberately has no user profile.
    if os.name != "nt" or not os.environ.get("USERPROFILE"):
        return False
    from shared_appdata import get_appdata_path
    return (get_appdata_path() / "contact-roles-v1.enabled").is_file()


def is_personal(project):
    """Personal work is never invoiced (see project_workflow.client_work)."""
    if (project.get("metadata") or {}).get("is_personal"):
        return True
    return (project.get("client_name") or "").strip().casefold() == "personal"


def needs_client(project):
    """True when the project has no real client yet: a blank name, or the
    category placeholder older photography projects were registered with
    (client "Photo" on a "Photo" project)."""
    name = (project.get("client_name") or "").strip().casefold()
    return not name or name == (project.get("project_type") or "").strip().casefold()


def project_folder(project):
    """The project's folder on disk: the work-drive copy of an active project
    when it exists, else the stored path (as the tracker resolves it)."""
    path = project.get("path") or ""
    if path and project.get("status", "active") == "active":
        try:
            from rack_settings import get_rack_settings
            work = get_rack_settings().convert_to_work_drive_path(path)
            if work and Path(work).is_dir():
                return work
        except Exception:
            pass
    return path


@dataclass(frozen=True)
class Ref:
    kind: str
    key: str

    def __post_init__(self):
        if not isinstance(self.key, str) or not self.key.strip():
            raise ValueError("Missing record ID")


SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS context_v1(
    a TEXT, x TEXT, b TEXT, y TEXT, PRIMARY KEY(a,x,b,y)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS reverse_v1 ON context_v1(b,y,a,x);
CREATE TABLE IF NOT EXISTS contact_roles(
    kind TEXT NOT NULL CHECK(kind IN ('client','project')),
    owner TEXT NOT NULL, company TEXT NOT NULL, contact TEXT NOT NULL,
    PRIMARY KEY(kind,owner)
);
CREATE TABLE IF NOT EXISTS client_billing(
    client_id TEXT PRIMARY KEY, legal_name TEXT NOT NULL, vat TEXT NOT NULL, address TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS clear_roles AFTER DELETE ON context_v1
WHEN OLD.a='client' AND OLD.b='contact' BEGIN
    DELETE FROM contact_roles WHERE company=OLD.x AND contact=OLD.y;
END;
CREATE TRIGGER IF NOT EXISTS remove_membership AFTER DELETE ON contacts BEGIN
    DELETE FROM context_v1 WHERE a='client' AND b='contact' AND y=CAST(OLD.id AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS remove_invoice_links AFTER DELETE ON invoices BEGIN
    DELETE FROM context_v1 WHERE b='invoice' AND y=CAST(OLD.id AS TEXT);
END;
COMMIT;
"""


def link_project(conn, invoice_id, project):
    """Only the project, for an invoice of Compose: it has no billing contact. Inside the transaction of conn, so no executescript."""
    conn.execute("CREATE TABLE IF NOT EXISTS context_v1(a TEXT, x TEXT, b TEXT, y TEXT, PRIMARY KEY(a,x,b,y)) WITHOUT ROWID")
    conn.execute("""CREATE TRIGGER IF NOT EXISTS remove_invoice_links AFTER DELETE ON invoices BEGIN
        DELETE FROM context_v1 WHERE b='invoice' AND y=CAST(OLD.id AS TEXT); END""")
    conn.execute("INSERT INTO context_v1 VALUES ('project',?,'invoice',?)", (project,str(invoice_id)))


def link_invoice(conn, invoice_id, binding):
    client, project, contact = binding
    if not conn.execute("""SELECT 1 FROM context_v1 WHERE a='client' AND x=?
                           AND b='contact' AND y=?""", (client,contact)).fetchone():
        raise ValueError("The billing contact was unlinked. Select the recipient again.")
    for kind, key in (("client",client), ("project",project), ("contact",contact)):
        if key:
            conn.execute("INSERT INTO context_v1 VALUES (?,?,'invoice',?)",
                         (kind,key,str(invoice_id)))


class Roles:
    def company(self, owner):
        if owner.kind == "project":
            return Ref("client", self.get(owner)["client_id"])
        if owner.kind != "client":
            raise ValueError("Select a company or project")
        return owner

    def assigned(self, owner):
        row = self.db.execute("SELECT contact FROM contact_roles WHERE kind=? AND owner=? AND company=?",
                              (owner.kind, owner.key, self.company(owner).key)).fetchone()
        return Ref("contact", row[0]) if row else None

    def assign(self, owner, person):
        company = self.company(owner)
        if person is None:
            self.db.execute("DELETE FROM contact_roles WHERE kind=? AND owner=?", (owner.kind,owner.key))
            return
        if person.kind != "contact":
            raise ValueError("Select a contact")
        changed = self.db.execute("""INSERT OR REPLACE INTO contact_roles
            SELECT ?,?,x,y FROM context_v1 WHERE a='client' AND x=? AND b='contact' AND y=?""",
            (owner.kind,owner.key,company.key,person.key))
        if not changed.rowcount:
            raise ValueError("Link this contact to the company first.")


class Directory(Roles):
    def __init__(self, book, projects):
        self.book, self.projects = book, projects
        self.db = book._connect()
        try:
            self.db.executescript(SCHEMA)
        except Exception:
            self.db.close()
            raise

    def get(self, ref):
        if ref.kind == "contact":
            row = self.book.get_contact(int(ref.key))
        else:
            self.projects.reload()
            row = next((r for r in self.projects.data[ref.kind+"s"] if r["id"] == ref.key), None)
        if not row:
            raise ValueError("Record unavailable. Reopen the contact manager.")
        return row

    def members(self, client):
        return [dict(row) for row in self.db.execute("""
            SELECT c.* FROM contacts c JOIN context_v1 e ON e.y=CAST(c.id AS TEXT)
            WHERE e.a='client' AND e.x=? AND e.b='contact'
            ORDER BY c.display_name COLLATE NOCASE,c.id""", (client.key,))]

    def link(self, client, person):
        self.get(client)
        if client.kind != "client" or person.kind != "contact":
            raise ValueError("Select a client and a contact")
        self.db.execute("""INSERT OR IGNORE INTO context_v1
            SELECT 'client',?,'contact',CAST(id AS TEXT) FROM contacts WHERE id=?""",
            (client.key, person.key))

    def unlink(self, client, person):
        self.db.execute("DELETE FROM context_v1 WHERE a='client' AND x=? AND b='contact' AND y=?",
                        (client.key, person.key))

    def details(self, client):
        company = self.get(client)
        row = self.db.execute("SELECT * FROM client_billing WHERE client_id=?", (client.key,)).fetchone()
        return dict(row) if row else dict(legal_name=company["name"], vat=company.get("vat",""),
                                           address=company.get("address",""))

    def update(self, client, name, vat, address):
        self.get(client)
        if not name.strip():
            raise ValueError("Enter the billing name")
        self.db.execute("INSERT OR REPLACE INTO client_billing VALUES (?,?,?,?)",
                        (client.key,name.strip(),vat.strip(),address.strip()))

    def recipient(self, client, project=None):
        """Who an invoice goes to: the project's contact, else the company's
        billing default, else its only linked person. None means ask."""
        for owner in (project, client):
            if owner is not None:
                person = self.assigned(owner)
                if person:
                    return person
        members = self.members(client)
        if len(members) == 1:
            return Ref("contact",str(members[0]["id"]))
        return None
