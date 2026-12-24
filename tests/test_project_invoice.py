"""Invoicing a project: real clients for photography, the recipient a
project's invoice goes to, and the invoice landing back in the project."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

import contact_roles  # noqa: E402
import project_workflow  # noqa: E402
from contact_roles import Directory, Ref  # noqa: E402
from invoice_manager.core.models import LineItem  # noqa: E402
from invoice_manager.core.registry import InvoiceRegistry  # noqa: E402
from shared_project_db import ProjectDatabase  # noqa: E402


@pytest.fixture
def projects(tmp_path):
    return ProjectDatabase(str(tmp_path / "projects.json"))


@pytest.fixture
def registry(tmp_path):
    return InvoiceRegistry(tmp_path / "invoices.sqlite")


def _register(db, tmp_path, client, name="Wedding", project_type="Photo", **metadata):
    folder = tmp_path / name
    folder.mkdir(exist_ok=True)
    return db.register_project({
        "client_name": client, "project_name": name, "project_type": project_type,
        "date_created": "2026-12-01", "path": str(folder),
        "base_directory": str(tmp_path), "metadata": metadata,
    })


# ---- which projects are invoiced --------------------------------------------

@pytest.mark.parametrize("project, personal", [
    ({"client_name": "Personal", "metadata": {}}, True),
    ({"client_name": "Studio", "metadata": {"is_personal": True}}, True),
    ({"client_name": "Studio", "metadata": {}}, False),
])
def test_personal_projects_are_never_invoiced(project, personal):
    assert contact_roles.is_personal(project) is personal


@pytest.mark.parametrize("client, missing", [
    ("Photo", True), ("", True), ("Studio Ltd", False), ("Photographers Inc", False),
])
def test_photo_placeholder_client_needs_a_real_one(client, missing):
    assert contact_roles.needs_client({"client_name": client, "project_type": "Photo"}) is missing


# ---- photography creation form ----------------------------------------------

class _Var:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value


def _photo_form(client, personal):
    from folder_structure_extensions.photo import PhotoExtension
    creator = SimpleNamespace(
        date_var=_Var("2026-12-01"), personal_var=_Var(personal),
        _resolved_client_value=lambda: client)
    ext = PhotoExtension(creator)
    ext.client_var = _Var(client)
    ext.location_var = _Var("Ghent")
    ext.activity_var = _Var("Wedding Kim")
    return ext


def test_client_photo_project_records_its_client():
    ext = _photo_form("Studio Ltd", personal=False)
    assert ext.validate_inputs() is None
    assert ext.build_project_data_overrides()["client_name"] == "Studio Ltd"
    # The folder keeps its Date_Location_Activity name.
    assert ext.build_folder_name() == "2026-12-01_Ghent_Wedding Kim"


def test_personal_photo_project_stays_personal():
    ext = _photo_form("", personal=True)
    assert ext.validate_inputs() is None
    assert ext.build_project_data_overrides()["client_name"] == "Personal"


@pytest.mark.parametrize("client", ["", "  ", "Personal"])
def test_client_photo_project_requires_a_client(client):
    assert _photo_form(client, personal=False).validate_inputs()


# ---- reassigning an older project's client ----------------------------------

def test_set_project_client_moves_the_project(projects, tmp_path):
    project_id = _register(projects, tmp_path, "Photo")
    old_client = projects.get_project_by_id(project_id)["client_id"]
    client_id = projects.set_project_client(project_id, "Studio Ltd")

    reopened = ProjectDatabase(str(projects.db_path))
    project = reopened.get_project_by_id(project_id)
    assert project["client_id"] == client_id != old_client
    assert project["client_name"] == "Studio Ltd"
    assert reopened.get_client_projects(client_id) == [project]
    counts = {c["id"]: c["project_count"] for c in reopened.data["clients"]}
    assert counts == {old_client: 0, client_id: 1}


def test_set_project_client_matches_an_existing_client(projects, tmp_path):
    existing = projects.get_project_by_id(_register(projects, tmp_path, "Studio Ltd", "Shoot"))
    project_id = _register(projects, tmp_path, "Photo")
    assert projects.set_project_client(project_id, "studio ltd") == existing["client_id"]
    assert projects.get_project_by_id(project_id)["client_name"] == "Studio Ltd"


# ---- who the invoice goes to ------------------------------------------------

def _people(registry, *emails):
    return [Ref("contact", str(registry.create_contact({"display_name": "Kim", "email": e})))
            for e in emails]


def test_recipient_prefers_project_contact_then_company_default(projects, registry, tmp_path):
    project_id = _register(projects, tmp_path, "Studio Ltd")
    directory = Directory(registry, projects)
    try:
        project = Ref("project", project_id)
        client = directory.company(project)
        billing, contact = _people(registry, "billing@example.invalid", "kim@example.invalid")
        assert directory.recipient(client, project) is None  # nobody linked: ask

        directory.link(client, billing)
        assert directory.recipient(client, project) == billing  # the only one

        directory.link(client, contact)
        assert directory.recipient(client, project) is None  # two, no default: ask

        directory.assign(client, billing)
        assert directory.recipient(client, project) == billing  # company default

        directory.assign(project, contact)
        assert directory.recipient(client, project) == contact  # project contact first
        assert directory.recipient(client) == billing
    finally:
        directory.db.close()


def test_project_invoice_is_linked_to_the_project(projects, registry, tmp_path):
    project_id = _register(projects, tmp_path, "Studio Ltd")
    directory = Directory(registry, projects)
    try:
        client = directory.company(Ref("project", project_id))
        (person,) = _people(registry, "kim@example.invalid")
        directory.link(client, person)
        row = registry.reserve_and_return_row(2026, {
            "company_key": "FD", "invoice_date": "2026-12-20", "customer_name": "Studio Ltd",
            "line_items": [LineItem("Wedding", 1, 50000, 21.0)], "source": "manual",
            "contact_binding": (client.key, project_id, person.key),
            "project_folder": str(tmp_path / "Wedding"),
        })
        linked = directory.db.execute(
            "SELECT a, x FROM context_v1 WHERE b='invoice' AND y=?", (str(row["id"]),)).fetchall()
        assert ("project", project_id) in {tuple(r) for r in linked}
    finally:
        directory.db.close()


# ---- the invoice lands in the project and ticks its step --------------------

def test_invoice_shortcut_goes_to_library_and_ticks_the_step(tmp_path, monkeypatch):
    from invoice_manager.core import filer
    from invoice_manager.sections.compose import link_invoice_into_project
    made = []

    def fake_shortcut(path, target):
        Path(path).write_bytes(b"")
        made.append(Path(path))
        return Path(path)
    monkeypatch.setattr(filer, "create_shortcut", fake_shortcut)

    folder = tmp_path / "2026-12-01_Ghent_Wedding"
    (folder / "_export").mkdir(parents=True)
    probe = lambda: project_workflow.ProjectProbe({"metadata": {}}, str(folder))
    assert not project_workflow.invoice_filed(probe()).done

    pdf = tmp_path / "FD_261220_Factuur012_StudioLtd.pdf"
    link_invoice_into_project(pdf, folder)
    assert made == [folder / "_LIBRARY" / "FD_261220_Factuur012_StudioLtd.lnk"]
    assert project_workflow.invoice_filed(probe()).done


def test_invoice_shortcut_prefers_an_outgoing_folder(tmp_path, monkeypatch):
    from invoice_manager.core import filer
    from invoice_manager.sections.compose import link_invoice_into_project
    made = []
    monkeypatch.setattr(filer, "create_shortcut", lambda path, target: made.append(Path(path)))
    folder = tmp_path / "Project"
    (folder / "03_Outgoing").mkdir(parents=True)
    link_invoice_into_project(tmp_path / "FD_Factuur001.pdf", folder)
    assert made == [folder / "03_Outgoing" / "FD_Factuur001.lnk"]
    assert not (folder / "_LIBRARY").exists()


@pytest.mark.skipif(sys.platform != "darwin", reason="Windows has its .lnk")
def test_a_mac_gets_a_link_that_finder_opens(tmp_path):
    from invoice_manager.core.filer import create_shortcut
    from invoice_manager.order_project_linker import _find_library_invoice_link, _resolve_shortcut_target
    pdf, library = tmp_path / "3D_261220_Factuur012_StudioLtd.pdf", tmp_path / "Project/_LIBRARY"
    library.mkdir(parents=True)
    pdf.write_bytes(b"%PDF")
    (library / "3D_261220_Factuur012_StudioLtd.lnk").write_bytes(b"")       # from Windows, in a synced folder
    assert _resolve_shortcut_target(_find_library_invoice_link(library)) is None
    for _again in range(2):
        link = create_shortcut(library / f"{pdf.stem}.lnk", pdf)
        assert link == library / pdf.name == _find_library_invoice_link(library)
        assert link.read_bytes() == b"%PDF" and _resolve_shortcut_target(link).samefile(pdf)
    assert project_workflow.invoice_filed(project_workflow.ProjectProbe({"metadata": {}}, str(library.parent))).done
    pdf.unlink()
    assert _resolve_shortcut_target(link) is None


def test_missing_project_folder_never_fails_the_invoice(tmp_path):
    from invoice_manager.sections.compose import link_invoice_into_project
    assert link_invoice_into_project(tmp_path / "x.pdf", tmp_path / "gone") is None


# ---- opening an invoice from a project --------------------------------------

@pytest.fixture
def roles_ui(projects, registry, monkeypatch):
    """ui_contact_roles on the test databases, never the user's profile."""
    import shared_project_db
    import ui_contact_roles
    monkeypatch.setenv("FASTRACK_CONTACT_ROLES", "1")
    monkeypatch.setattr(shared_project_db, "ProjectDatabase",
                        lambda *a, **k: ProjectDatabase(str(projects.db_path)))
    errors = []
    monkeypatch.setattr(ui_contact_roles.messagebox, "showerror",
                        lambda title, message, **k: errors.append(message))
    ui_contact_roles.errors = errors
    return ui_contact_roles


def test_personal_project_is_refused(roles_ui, projects, registry, tmp_path, tk_window):
    project_id = _register(projects, tmp_path, "Personal", is_personal=True)
    state = SimpleNamespace(registry=registry)
    assert roles_ui.open_project_invoice(tk_window, project_id, state=state) is None
    assert roles_ui.errors == ["Personal projects aren't invoiced."]


def test_photo_placeholder_asks_for_the_client_then_opens_contacts(
        roles_ui, projects, registry, tmp_path, tk_window, monkeypatch):
    _register(projects, tmp_path, "Personal", "Holiday", is_personal=True)
    project_id = _register(projects, tmp_path, "Photo")
    monkeypatch.setattr(roles_ui.simpledialog, "askstring", lambda *a, **k: "Studio Ltd")
    monkeypatch.setattr(roles_ui, "_resolve_client_name", lambda typed: typed.strip())
    changed = []
    window = roles_ui.open_project_invoice(
        tk_window, project_id, state=SimpleNamespace(registry=registry),
        on_client_changed=lambda: changed.append(True))
    try:
        assert roles_ui.errors == [] and changed == [True]
        assert ProjectDatabase(str(projects.db_path)).get_project_by_id(
            project_id)["client_name"] == "Studio Ltd"
        # Nobody to bill yet: the contacts window opens on the project, and
        # "Personal" is not offered as a company.
        assert isinstance(window, roles_ui.RolesWindow)
        assert window.project == Ref("project", project_id)
        assert [c["name"] for c in window.clients] == ["Photo", "Studio Ltd"]
        assert window.clients[window.companies.current()]["name"] == "Studio Ltd"
    finally:
        window.window.destroy()


def test_cancelled_client_prompt_changes_nothing(
        roles_ui, projects, registry, tmp_path, tk_window, monkeypatch):
    project_id = _register(projects, tmp_path, "Photo")
    monkeypatch.setattr(roles_ui.simpledialog, "askstring", lambda *a, **k: None)
    assert roles_ui.open_project_invoice(
        tk_window, project_id, state=SimpleNamespace(registry=registry)) is None
    assert ProjectDatabase(str(projects.db_path)).get_project_by_id(
        project_id)["client_name"] == "Photo"
