"""Preview-only relationships. One profile, one local registry, typed endpoints."""
from contact_roles import Ref
from pathlib import Path
import sqlite3

from invoice_manager.core.registry import InvoiceRegistry


PAIRS = {("client", "contact"), ("project", "invoice"), ("project", "order"),
         ("order", "invoice"), ("project", "destination"), ("contact", "invoice")}


def edge(a, b):
    if (b.kind, a.kind) in PAIRS:
        a, b = b, a
    if (a.kind, b.kind) not in PAIRS:
        raise ValueError("Unsupported relationship")
    return a.kind, a.key, b.kind, b.key


class ContextStore:
    def __init__(self, projects, registry, catalog):
        self.book, self.catalog = registry, catalog
        path = Path(registry.db_path).resolve(strict=True)
        base = Path.home().resolve()
        source = Path(projects.db_path).resolve(strict=True)
        if (base.parent != Path("/tmp") or not base.name.startswith("fr-")
                or not source.is_relative_to(base) or not path.is_relative_to(base)
                or Path.cwd() != Path("/app") or Path("/proc").exists()):
            raise RuntimeError("Only disposable registry copies are supported")
        # A separate reader must never reload over unsaved tracker changes.
        from shared_project_db import ProjectDatabase
        self.projects = ProjectDatabase(db_path=source)
        self.db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)
        self.initialize_links()

    def initialize_links(self):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.db.execute("""CREATE TABLE IF NOT EXISTS context_v1(
                a TEXT, x TEXT, b TEXT, y TEXT, PRIMARY KEY(a,x,b,y)) WITHOUT ROWID""")
            self.db.execute("CREATE INDEX IF NOT EXISTS reverse_v1 ON context_v1(b,y,a,x)")

    def get(self, ref):
        kind, key = ref.kind, ref.key
        if kind in ("project", "client"):
            self.projects.reload()
            row = next((r for r in self.projects.data[kind+"s"] if r["id"] == key), None)
        elif kind == "contact":
            row = self.book.get_contact(int(key))
        elif kind == "invoice":
            row = self.book.get_by_id(int(key))
        else:
            row = self.catalog.get(ref)
        if not row:
            raise LookupError(f"Unavailable {kind} {key}")
        return row

    def related(self, ref):
        row = self.get(ref)
        found = {Ref(*r) for r in self.db.execute(
            "SELECT b,y FROM context_v1 WHERE a=? AND x=? UNION ALL "
            "SELECT a,x FROM context_v1 WHERE b=? AND y=?", (ref.kind, ref.key)*2)}
        if ref.kind == "project" and row.get("client_id"):
            found.add(Ref("client", row["client_id"]))
        if ref.kind == "client":
            found.update(Ref("project", p["id"]) for p in self.projects.get_client_projects(ref.key))
        return sorted(found, key=lambda x: (x.kind, x.key))

    def link(self, *pairs):
        with self.db:
            for a, b in pairs:
                self.get(a)
                self.get(b)
                self.db.execute("INSERT OR IGNORE INTO context_v1 VALUES (?,?,?,?)", edge(a,b))

    def unlink(self, a, b):
        with self.db:
            self.db.execute("DELETE FROM context_v1 WHERE a=? AND x=? AND b=? AND y=?", edge(a,b))

    def reconcile(self):
        """Read-only suggestions. Even a unique label never confirms an identity."""
        contacts = self.book.list_contacts()
        self.projects.reload()
        connected = {tuple(row) for row in self.db.execute("SELECT a,x,b FROM context_v1")}
        for client in self.projects.data["clients"]:
            ref = Ref("client", client["id"])
            if ("client", ref.key, "contact") not in connected:
                name = client["name"].casefold()
                yield ref, [Ref("contact", str(c["id"])) for c in contacts
                            if name in [(c.get(k) or "").casefold() for k in
                                        ("display_name", "project_client_name", "abbreviation")]]
        for p in self.projects.data["projects"]:
            ref = Ref("project", p["id"])
            order = p.get("metadata", {}).get("woo_order_id")
            if order and ("project", ref.key, "order") not in connected:
                yield ref, [r for r in self.catalog if r.kind == "order"
                            and r.key.split("/", 1)[-1] == str(order)]

        # Woo order references may be ambiguous across stores.
        for key, source_ref in self.db.execute("""
                SELECT id,source_ref FROM invoices i
                WHERE source='woocommerce' AND source_ref IS NOT NULL AND NOT EXISTS
                (SELECT 1 FROM context_v1 WHERE a='order' AND b='invoice'
                 AND y=CAST(i.id AS TEXT))"""):
            yield Ref("invoice", str(key)), [r for r in self.catalog if r.kind == "order"
                                             and r.key.split("/",1)[-1] == source_ref]

    def reserve(self, draft, refs):
        # A connection-local trigger participates in the registry's own BEGIN
        # IMMEDIATE. Even a crash between reservation and return leaves no half-link.
        refs = tuple(dict.fromkeys(refs))
        if not any(r.kind == "project" for r in refs):
            raise ValueError("Missing project")
        for ref in refs:
            self.get(ref)
            edge(ref, Ref("invoice", "pending"))

        return self._reserve_linked(draft, refs)

    def _reserve_linked(self, draft, refs):
        class LinkedRegistry(InvoiceRegistry):
            def _connect(inner):
                conn = super()._connect()
                conn.execute("CREATE TEMP TABLE pending(kind TEXT, key TEXT)")
                conn.executemany("INSERT INTO pending VALUES (?,?)",
                                 [(r.kind, r.key) for r in refs])
                conn.execute("""CREATE TEMP TRIGGER link_invoice AFTER INSERT ON main.invoices
                    BEGIN INSERT INTO context_v1 SELECT kind,key,'invoice',NEW.id FROM pending; END""")
                return conn

        return LinkedRegistry(self.book.db_path).reserve_and_return_row(
            int(draft["invoice_date"][:4]), draft)

    def launch(self, project, tool, destination=None):
        if tool not in ("static", "channels", "webshop"):
            raise ValueError("Unsupported tool")
        if project is None:
            if destination is not None:
                raise ValueError("Unbound destination")
            return dict(version=1, tool=tool, project=None, target=None)
        if project.kind != "project":
            raise ValueError("Project required")
        p = self.get(project)
        path = self.resolve_folder(p, project)
        targets = [r for r in self.related(project) if r.kind == "destination"
                   and self.get(r)["tool"] == tool]
        if destination is None and len(targets) == 1:
            destination = targets[0]
        if destination not in targets:
            raise ValueError("Choose a confirmed destination")
        return dict(version=1, tool=tool, project=project.key, client=p["client_id"],
                    folder=str(path), target=destination.key, intent="preview")

    def resolve_folder(self, p, project):
        path = Path(p["path"]).resolve(strict=True)
        if not path.is_dir() or p["status"] != "active":
            raise ValueError("Inactive project")
        from project_identity import read
        if read(path) != project.key:
            raise ValueError("Stale path")
        return path
