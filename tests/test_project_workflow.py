"""Where a project is in its process, read from its folder (project_workflow),
and the Selected Project panel offering its next step as the one primary button.

Every folder lives in tmp_path; the real config, project database and tracker
settings are never touched.
"""

import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))

import project_commands  # noqa: E402
import project_workflow as pw  # noqa: E402
from project_workflow import BLOCKED, DONE, NEXT, SKIPPED, UNKNOWN  # noqa: E402


def touch(folder: Path, *names):
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_bytes(b"x")


def photo(path, personal=True, status="active", **metadata):
    return {"project_type": "Photo", "path": str(path), "status": status,
            "client_name": "Personal" if personal else "Photo",
            "metadata": {"is_personal": personal, **metadata}}


def physical(path, subtype="", personal=False, status="active", client="Saam", **metadata):
    return {"project_type": "Physical", "path": str(path), "status": status,
            "client_name": "Personal" if personal else client,
            "metadata": {"is_personal": personal, "physical_subtype": subtype, **metadata}}


def states(state):
    return {s.key: s.state for s in state.steps}


def next_key(state):
    return state.next_step.key if state.next_step else None


# --- Photo -----------------------------------------------------------------

def test_a_new_shoot_waits_for_its_import(tmp_path):
    state = pw.assess(photo(tmp_path), str(tmp_path))
    assert [s.key for s in state.steps] == ["import", "develop", "export"]
    assert next_key(state) == "import"
    assert state.steps[0].note == "no pictures yet"


def test_imported_shots_are_counted_once_per_jpg_raw_pair(tmp_path):
    touch(tmp_path, "DSC_1.JPG", "DSC_2.JPG")
    touch(tmp_path / "RAW", "DSC_1.NEF", "DSC_2.NEF", "DSC_3.NEF")
    state = pw.assess(photo(tmp_path), str(tmp_path))
    assert states(state)["import"] == DONE and state.steps[0].note == "3 shots"
    assert next_key(state) == "develop"


def test_darktable_sidecars_mean_it_was_developed(tmp_path):
    touch(tmp_path / "RAW", "DSC_1.NEF", "DSC_1.NEF.xmp")
    state = pw.assess(photo(tmp_path), str(tmp_path))
    assert states(state)["develop"] == DONE
    assert state.steps[1].note == "1 in Darktable"
    assert next_key(state) == "export"


def test_older_sidecars_count_too(tmp_path):
    touch(tmp_path, "P1.RW2", "P1.xmp")
    assert states(pw.assess(photo(tmp_path), str(tmp_path)))["develop"] == DONE


def test_pictures_in_export_can_complete_an_active_project(tmp_path):
    touch(tmp_path, "DSC_1.JPG", "DSC_1.JPG.xmp")
    touch(tmp_path / "_Export", "DSC_1.jpg")      # any case
    state = pw.assess(photo(tmp_path), str(tmp_path))
    assert states(state)["export"] == DONE and state.steps[2].note == "1 in _Export"
    assert state.complete and state.next_step is None


def test_an_empty_export_folder_is_not_an_export(tmp_path):
    touch(tmp_path, "DSC_1.JPG")
    (tmp_path / "_export").mkdir()
    assert not pw.assess(photo(tmp_path), str(tmp_path)).steps[-1].done


def test_archiving_does_not_complete_required_steps(tmp_path):
    touch(tmp_path, "DSC_1.JPG")
    state = pw.assess(photo(tmp_path, status="archived"), str(tmp_path))
    assert states(state) == {"import": DONE, "develop": SKIPPED, "export": BLOCKED}
    assert not state.complete and state.next_step is None and state.done_count == 1


def test_client_shoots_end_with_the_invoice(tmp_path):
    touch(tmp_path, "original.jpg")
    touch(tmp_path / "_export", "a.jpg")
    project = photo(tmp_path, personal=False, status="archived")
    state = pw.assess(project, str(tmp_path))
    assert [s.key for s in state.steps][-1] == "invoice"
    assert next_key(state) == "invoice"

    touch(tmp_path / "_LIBRARY", "PH_261212_Factuur013_Ruben.lnk")
    state = pw.assess(project, str(tmp_path))
    assert states(state)["invoice"] == DONE and state.complete


def test_an_invoice_filed_from_compose_into_outgoing_counts(tmp_path):
    """The Invoice Manager's "WooCommerce project" invoice puts its shortcut
    in the project's 03_Outgoing, not in _LIBRARY."""
    touch(tmp_path / "03_Outgoing", "3D_261218_Factuur014_Saam.lnk")
    state = pw.assess(physical(tmp_path, "Project"), str(tmp_path))
    assert states(state)["invoice"] == DONE


def test_an_early_invoice_does_not_skip_the_work(tmp_path):
    """The invoice can come at any time (WooCommerce makes it with the
    order): it doesn't count as the furthest step reached."""
    touch(tmp_path / "_LIBRARY", "Invoice_1574.pdf")
    state = pw.assess(photo(tmp_path, personal=False), str(tmp_path))
    assert states(state)["import"] == NEXT and states(state)["invoice"] == DONE


# --- Physical ----------------------------------------------------------------

def test_physical_folders_are_found_whatever_their_number(tmp_path):
    touch(tmp_path / "01_Production" / "houdini", "part.hiplc")
    touch(tmp_path / "02_Outgoing", "part.3mf")
    state = pw.assess(physical(tmp_path, "Project"), str(tmp_path))
    assert states(state) == {"model": DONE, "outgoing": DONE, "invoice": NEXT}
    assert state.steps[1].note == "files in 02_Outgoing"


def test_an_order_with_its_woocommerce_invoice_can_complete_without_modelling(tmp_path):
    touch(tmp_path / "03_Outgoing" / "2026-05-07", "lamp.3mf")
    touch(tmp_path / "_LIBRARY", "3D_260507_Factuur012_Morraye.lnk", "Order_Details_2068.txt")
    state = pw.assess(physical(tmp_path, "Order", woo_order_number="2068"), str(tmp_path))
    assert states(state) == {"model": SKIPPED, "outgoing": DONE, "invoice": DONE}
    assert state.complete


def test_products_go_to_the_local_webshop(tmp_path, monkeypatch):
    import shared_channels
    folder = tmp_path / "2025-04-19_3DPrint_Sleutelhoes"
    touch(folder / "02_Production" / "3D", "case.blend")
    touch(folder / "03_Outgoing", "case.stl")
    touch(folder / "02_Production" / "Documentation" / "Product_Photo" / "Publish", "front.jpg")
    site = tmp_path / "alles3d"
    (site / "wp-content").mkdir(parents=True)
    monkeypatch.setattr(shared_channels, "site_root", lambda name: site)
    project = physical(folder, "Product", client="alles3d")

    state = pw.assess(project, str(folder))
    assert [s.key for s in state.steps] == ["model", "outgoing", "photos", "webshop"]
    assert next_key(state) == "webshop"

    shared_channels.publish(shared_channels.item_for("webshop", project, folder=folder))
    state = pw.assess(project, str(folder))
    assert state.complete and state.steps[-1].note == "Linked to local site"
    (folder / "02_Production" / "Documentation" / "Product_Photo" / "Publish" / "front.jpg").unlink()
    state = pw.assess(project, str(folder))
    assert states(state)["webshop"] == BLOCKED and not state.complete


def test_personal_prints_have_no_invoice(tmp_path):
    state = pw.assess(physical(tmp_path, personal=True), str(tmp_path))
    assert [s.key for s in state.steps] == ["model", "outgoing"]


# --- Ticks, and types without a workflow ---------------------------------------

def test_a_ticked_step_counts_as_done_and_can_be_unticked(tmp_path):
    project = photo(tmp_path, personal=False)
    touch(tmp_path, "a.jpg")
    project["metadata"][pw.TICKED_KEY] = pw.with_tick(project, "develop", True)
    state = pw.assess(project, str(tmp_path))
    develop = state.steps[1]
    assert develop.state == DONE and develop.ticked and develop.note == "ticked"
    assert next_key(state) == "export"

    project["metadata"][pw.TICKED_KEY] = pw.with_tick(project, "develop", False)
    assert next_key(pw.assess(project, str(tmp_path))) == "develop"


def test_a_tick_on_a_step_the_folder_shows_done_is_not_a_tick(tmp_path):
    touch(tmp_path, "a.jpg")
    project = photo(tmp_path, **{pw.TICKED_KEY: ["import"]})
    step = pw.assess(project, str(tmp_path)).steps[0]
    assert step.done and not step.ticked and step.note == "1 shot"


def test_types_without_a_workflow_have_none(tmp_path):
    assert pw.assess({"project_type": "Unknown"}, None) is None


def test_a_missing_folder_is_unknown_and_has_no_runnable_action(tmp_path):
    state = pw.assess(photo(tmp_path / "gone"), str(tmp_path / "gone"))
    assert set(states(state).values()) == {UNKNOWN}
    assert state.next_step is None and not state.complete


def test_export_evidence_does_not_backfill_missing_import(tmp_path):
    touch(tmp_path / "_export", "a.jpg")
    state = pw.assess(photo(tmp_path), str(tmp_path))
    assert states(state) == {"import": NEXT, "develop": SKIPPED, "export": DONE}
    assert not state.complete


def test_legacy_ticks_cannot_claim_file_or_publication_evidence(tmp_path, monkeypatch):
    import shared_channels
    monkeypatch.setattr(shared_channels, "site_root", lambda name: None)
    touch(tmp_path / "_publish", "set.mp3")
    project = {"project_type": "Audio-DJ", "metadata": {pw.TICKED_KEY: ["publish", "archive"]}}
    state = pw.assess(project, str(tmp_path))
    assert states(state) == {"record": DONE, "web_audio": DONE, "publish": UNKNOWN}
    assert state.complete and state.next_step is None
    assert project["metadata"][pw.TICKED_KEY] == ["publish", "archive"]


def test_an_unreadable_export_is_unknown(tmp_path, monkeypatch):
    touch(tmp_path, "photo.jpg")
    touch(tmp_path / "_export", "photo.jpg")
    scandir = pw.os.scandir

    def deny_export(path):
        if Path(path).name == "_export":
            raise PermissionError(path)
        return scandir(path)

    monkeypatch.setattr(pw.os, "scandir", deny_export)
    state = pw.assess(photo(tmp_path), str(tmp_path))
    assert states(state)["export"] == UNKNOWN and not state.complete


@pytest.mark.parametrize(("project_type", "first", "last", "folder", "filename"), [
    ("Visual-Graphic Design", "prepare", "delivery", "03_Outgoing", "proof.pdf"),
    ("Visual-Visual Effects", "prepare", "delivery", "04_Outgoing", "shot.exr"),
    ("Visual-Live Video", "prepare", "delivery", "_Renders/Final", "clip.mov"),
    ("Visual-Photogrammetry", "prepare", "delivery", "04_Outgoing", "mesh.obj"),
    ("Godot", "prepare", "delivery", "Production/Exports/Builds", "game.exe"),
    ("TD", "prepare", "delivery", "_Delivery", "patch.toe"),
    ("Audio-Production", "mix", "delivery", "03_Finished", "mix.wav"),
    ("Resolume", "prepare", "verify", None, None),
    ("Web", "prepare", "verify", None, None),
])
def test_category_milestones(tmp_path, project_type, first, last, folder, filename):
    project = {"project_type": project_type, "metadata": {}}
    state = pw.assess(project, str(tmp_path))
    assert next_key(state) == first and states(state)[last] == BLOCKED
    project["metadata"][pw.TICKED_KEY] = [first]
    assert next_key(pw.assess(project, str(tmp_path))) == last
    if folder:
        touch(tmp_path / folder, filename)
    else:
        project["metadata"][pw.TICKED_KEY].append(last)
    assert pw.assess(project, str(tmp_path)).complete


def test_every_step_names_a_known_detector_action_and_predicate():
    from pipeline_categories import CATEGORIES
    from ui_pipeline_categories import PIPELINE_CATEGORIES
    for cat_name, cat in CATEGORIES.items():
        scripts = set(PIPELINE_CATEGORIES.get(cat_name.upper(), {}).get("scripts", {}))
        for sub in PIPELINE_CATEGORIES.get(cat_name.upper(), {}).get("subcategories", {}).values():
            scripts |= set(sub.get("scripts", {}))
        for sub in cat.get("subtypes", {}).values():
            workflow = sub.get("workflow", [])
            if sub.get("tree_template"):
                assert workflow
            keys = [step["key"] for step in workflow]
            assert len(keys) == len(set(keys))
            assert "archive" not in keys
            for index, step in enumerate(workflow):
                assert step["done_when"] in {*pw.DETECTORS, "manual", "output_files"}
                assert step["action"] in pw.BUILTIN_ACTIONS or step["action"] in scripts, step
                assert set(step.get("requires", ())) <= set(keys[:index])
                for condition in ("applies_when", "requires_when", "optional_when"):
                    if condition in step:
                        assert step[condition].lstrip("!") in pw.PREDICATES
                if "superseded_by" in step:
                    assert step["superseded_by"] in keys[index + 1:]


# --- The Selected Project panel --------------------------------------------------

@pytest.fixture
def app(tk_window, tmp_path, monkeypatch):
    import fastrack_project_explorer as fpe
    import project_sqlite
    import shared_project_db

    active, archive = tmp_path / "_work" / "Active", tmp_path / "_work" / "Archive"
    shoot = active / "Photo" / "_Personal" / "2025-10-01_Zele_Shoot"
    touch(shoot, "DSC_1.JPG")
    touch(active / "Audio" / "DJ" / "_Personal", ".keep")
    archive.mkdir(parents=True)
    settings = SimpleNamespace(
        get_active_base=lambda: str(active), get_archive_base=lambda: str(archive),
        get_work_drive=lambda: str(active), convert_to_work_drive_path=lambda p: p,
        get_work_path=lambda category: str(active / category), get_archive_path=lambda c: str(archive / c),
    )
    monkeypatch.setattr(project_commands, "get_rack_settings", lambda: settings)
    monkeypatch.setattr(shared_project_db, "get_rack_settings", lambda: settings)
    monkeypatch.setattr(project_commands, "get_appdata_path", lambda: tmp_path)
    store = tmp_path / "projects-sqlite"
    store.mkdir()
    db_path = store / "project_database.sqlite"
    with closing(sqlite3.connect(db_path)) as db:
        project_sqlite.initialize(db, {"version": "1.0.0", "projects": [], "clients": [],
                                      "archive_history": []})
    monkeypatch.setattr(shared_project_db, "get_appdata_path", lambda: tmp_path)

    tracker = fpe.ProjectTrackerApp(tk_window, embedded=True)
    tracker.refresh_and_import(silent=True)
    deadline = time.time() + 10
    while getattr(tracker, "_sync_running", False) and time.time() < deadline:
        tk_window.update()
        time.sleep(0.01)
    tracker.shoot = shoot
    return tracker


def wait_for_details(app):
    deadline = time.monotonic() + 3
    while app._detail_reader.busy and time.monotonic() < deadline:
        app.root.update()
        time.sleep(0.005)
    app.root.update_idletasks()
    assert not app._detail_reader.busy and app._detail_data is not None


def select_shoot(app):
    project = next(p for p in app.db.get_all_projects() if p["project_type"] == "Photo")
    app.selected_project = project
    app._display_project_details(project)
    wait_for_details(app)
    return project


def test_the_next_step_is_the_one_primary_button(app):
    select_shoot(app)
    assert app.next_step_row.winfo_manager() == "pack"
    assert app.next_step_btn.winfo_children()[1].cget("text") == "Develop in Darktable"
    assert app.open_btn._normal_bg == app._SECONDARY_BG
    assert app.progress_count_label.cget("text") == "1 of 2"


def test_ticking_the_next_step_moves_on_and_is_saved(app):
    project = select_shoot(app)
    app._tick_next_step()
    assert app._workflow.next_step.key == "export"
    from shared_project_db import ProjectDatabase
    assert ProjectDatabase().get_project_by_id(project["id"])["metadata"][pw.TICKED_KEY] == ["develop"]


def test_coming_back_to_the_window_picks_up_new_work(app):
    select_shoot(app)
    touch(app.shoot / "_export", "DSC_1.jpg")
    touch(app.shoot, "DSC_1.JPG.xmp")
    app.refresh_progress()
    wait_for_details(app)
    assert app._workflow.complete and app._workflow.next_step is None
    assert app.next_step_row.winfo_manager() == ""


def test_the_next_step_runs_its_tool_on_the_project(app, monkeypatch):
    project = select_shoot(app)
    ran = []
    monkeypatch.setattr(app, "_run_project_action_for", lambda p, script: ran.append((p, script["name"])))
    app._run_next_step()
    assert ran == [(project, "Open in Darktable")]


def test_stale_primary_action_does_not_launch_a_different_step(app, monkeypatch):
    select_shoot(app)
    touch(app.shoot, "DSC_1.JPG.xmp")
    ran = []
    monkeypatch.setattr(app, "_run_project_action_for", lambda *args: ran.append(args))
    app._run_next_step()
    assert next_key(app._workflow) == "export"
    assert ran == []
    assert app.tick_btn.winfo_manager() == ""


def test_without_a_workflow_open_folder_stays_primary(app):
    app.selected_project = {"id": "x", "project_type": "Unknown", "path": str(app.shoot),
                            "status": "active", "client_name": "Personal", "metadata": {}}
    app._display_project_details(app.selected_project)
    wait_for_details(app)
    assert app.next_step_row.winfo_manager() == ""
    assert app.progress_frame.winfo_manager() == ""
    assert app.open_btn._normal_bg == app._PRIMARY_BG


def pump_until(app, ready):
    deadline = time.monotonic() + 3
    while not ready() and time.monotonic() < deadline:
        app.root.update()
        time.sleep(0.005)
    assert ready()


def test_slow_web_selection_cannot_overwrite_a_newer_project(app, monkeypatch):
    import threading

    first_started, release = threading.Event(), threading.Event()
    reads = []

    def website(row):
        reads.append((row["id"], threading.get_ident()))
        if row["id"] == "slow":
            first_started.set()
            release.wait(5)
        return row["id"] + ".example"

    monkeypatch.setattr(project_commands, "get_website_url", website)
    monkeypatch.setattr(project_commands, "is_wordpress_project", lambda path: path == "slow")
    monkeypatch.setattr(project_commands, "_has_vitepress_dev_script", lambda *a, **k: False)
    monkeypatch.setattr(project_commands, "project_details_exists", lambda row: row["id"] == "slow")
    monkeypatch.setattr(project_commands.project_workflow, "assess", lambda *args: None)

    def choose(key):
        app.selected_project = dict(id=key, project_type="Web", project_name=key,
                                    path=key, status="archived", metadata={})
        app._display_project_details(app.selected_project)

    try:
        choose("slow")
        pump_until(app, first_started.is_set)
        choose("skipped")
        choose("latest")
        pump_until(app, lambda: app.website_label.cget("text") == "latest.example")
        assert app._detail_reader.workers == 1
        assert app.detail_labels["project_type"].cget("text").endswith("Static")
    finally:
        release.set()
    wait_for_details(app)
    assert [key for key, _ in reads] == ["slow", "latest"]
    assert all(tid != threading.get_ident() for _, tid in reads)
    assert app.website_label.cget("text") == "latest.example"
    assert not app._detail_data.has_details


def test_clear_while_reading_does_not_restore_progress(app, monkeypatch):
    import threading

    select_shoot(app)
    started, release = threading.Event(), threading.Event()
    original = project_commands._read_project_details

    def blocked(row, paths):
        started.set()
        release.wait(5)
        return original(row, paths)

    monkeypatch.setattr(app._detail_reader, "read", blocked)
    try:
        app.refresh_progress()
        pump_until(app, started.is_set)
        app.selected_project = None
        app._clear_details()
    finally:
        release.set()
    pump_until(app, lambda: not app._detail_reader.busy)
    assert app._workflow is None and not app._action_buttons
    assert not app.details_sections.winfo_manager()


def test_selection_and_focus_refresh_probe_disk_only_in_workers(app, monkeypatch):
    import threading

    calls = []

    def trace(owner, name):
        original = getattr(owner, name)

        def wrapped(*args, **kwargs):
            calls.append((name, threading.get_ident()))
            return original(*args, **kwargs)

        monkeypatch.setattr(owner, name, wrapped)

    import contact_roles
    for owner, name in [(project_commands, "_existing_folder"), (pw, "assess"),
                        (project_commands, "project_details_exists"), (contact_roles, "enabled")]:
        trace(owner, name)
    select_shoot(app)
    app.refresh_progress()
    wait_for_details(app)
    assert {"_existing_folder", "assess", "project_details_exists", "enabled"} <= {k for k, _ in calls}
    assert all(tid != threading.get_ident() for _, tid in calls)


def test_reused_controls_follow_the_current_selection(app, monkeypatch):
    first = select_shoot(app)
    buttons = list(app._action_buttons)
    progress = app.progress_rows.winfo_children()
    assert buttons and progress
    second = dict(first, id="second", project_name="Second")
    app.selected_project = second
    app._display_project_details(second)
    assert app._workflow is None and not app.actions_frame.winfo_manager()
    wait_for_details(app)
    assert app._action_buttons == buttons
    assert app.progress_rows.winfo_children() == progress
    ran = []
    monkeypatch.setattr(app, "_run_project_action_for", lambda row, script: ran.append(row))
    app.root.deiconify()
    try:
        app.root.update()
        buttons[0].event_generate("<Button-1>")
        assert ran == [second]
        app._run_next_step()
        assert ran == [second, second]
    finally:
        app.root.withdraw()


def test_unreadable_document_does_not_hide_workflow(app, monkeypatch):
    def denied(row):
        raise PermissionError("offline")

    monkeypatch.setattr(project_commands, "project_details_exists", denied)
    select_shoot(app)
    assert next_key(app._workflow) == "develop"
    assert app._action_buttons
