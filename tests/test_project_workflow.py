"""Where a project is in its process, read from its folder (project_workflow),
and the Selected Project panel offering its next step as the one primary button.

Every folder lives in tmp_path; the real config, project database and tracker
settings are never touched.
"""

import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "modules"))

import project_workflow as pw  # noqa: E402
from project_workflow import DONE, NEXT, SKIPPED, TODO  # noqa: E402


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
    assert [s.key for s in state.steps] == ["import", "develop", "export", "archive"]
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


def test_pictures_in_export_mean_exported_and_archive_is_next(tmp_path):
    touch(tmp_path, "DSC_1.JPG", "DSC_1.JPG.xmp")
    touch(tmp_path / "_Export", "DSC_1.jpg")      # any case
    state = pw.assess(photo(tmp_path), str(tmp_path))
    assert states(state)["export"] == DONE and state.steps[2].note == "1 in _Export"
    assert next_key(state) == "archive"


def test_an_empty_export_folder_is_not_an_export(tmp_path):
    touch(tmp_path, "DSC_1.JPG")
    (tmp_path / "_export").mkdir()
    assert states(pw.assess(photo(tmp_path), str(tmp_path)))["export"] == TODO


def test_an_archived_personal_shoot_is_complete_and_skipped_steps_say_so(tmp_path):
    touch(tmp_path, "DSC_1.JPG")
    state = pw.assess(photo(tmp_path, status="archived"), str(tmp_path))
    assert states(state) == {"import": DONE, "develop": SKIPPED, "export": SKIPPED, "archive": DONE}
    assert state.complete and state.done_count == 4


def test_client_shoots_end_with_the_invoice(tmp_path):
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
    assert states(state) == {"model": DONE, "outgoing": DONE, "archive": NEXT, "invoice": TODO}
    assert state.steps[1].note == "files in 02_Outgoing"


def test_an_order_with_its_woocommerce_invoice_waits_for_archiving(tmp_path):
    touch(tmp_path / "03_Outgoing" / "2026-05-07", "lamp.3mf")
    touch(tmp_path / "_LIBRARY", "3D_260507_Factuur012_Morraye.lnk", "Order_Details_2068.txt")
    state = pw.assess(physical(tmp_path, "Order", woo_order_number="2068"), str(tmp_path))
    assert states(state) == {"model": SKIPPED, "outgoing": DONE, "archive": NEXT, "invoice": DONE}


def test_products_go_to_the_webshop_and_are_never_archived(tmp_path, monkeypatch):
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
    assert state.complete and state.steps[-1].note == "1 photo on the site"


def test_personal_prints_have_no_invoice(tmp_path):
    state = pw.assess(physical(tmp_path, personal=True), str(tmp_path))
    assert [s.key for s in state.steps] == ["model", "outgoing", "archive"]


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
    assert pw.assess({"project_type": "Audio-Production", "path": str(tmp_path)}, str(tmp_path)) is None
    assert pw.assess({"project_type": "Unknown"}, None) is None


def test_a_missing_folder_reads_as_nothing_done(tmp_path):
    state = pw.assess(photo(tmp_path / "gone"), str(tmp_path / "gone"))
    assert next_key(state) == "import"


def test_every_step_names_a_known_detector_action_and_predicate():
    from pipeline_categories import CATEGORIES
    from ui_pipeline_categories import PIPELINE_CATEGORIES
    for cat_name, cat in CATEGORIES.items():
        scripts = set(PIPELINE_CATEGORIES.get(cat_name.upper(), {}).get("scripts", {}))
        for sub in PIPELINE_CATEGORIES.get(cat_name.upper(), {}).get("subcategories", {}).values():
            scripts |= set(sub.get("scripts", {}))
        for sub in cat.get("subtypes", {}).values():
            keys = [step["key"] for step in sub.get("workflow", [])]
            assert len(keys) == len(set(keys))
            for step in sub.get("workflow", []):
                assert step["done_when"] in pw.DETECTORS
                assert step["action"] in pw.BUILTIN_ACTIONS or step["action"] in scripts, step
                if step.get("applies_when"):
                    assert step["applies_when"].lstrip("!") in pw.PREDICATES


# --- The Selected Project panel --------------------------------------------------

@pytest.fixture
def app(tk_window, tmp_path, monkeypatch):
    import fastrack_project_explorer as fpe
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
    monkeypatch.setattr(fpe, "get_rack_settings", lambda: settings)
    monkeypatch.setattr(shared_project_db, "get_rack_settings", lambda: settings)
    monkeypatch.setattr(fpe, "get_appdata_path", lambda: tmp_path)
    real_db = shared_project_db.ProjectDatabase
    monkeypatch.setattr(fpe, "ProjectDatabase", lambda *a, **k: real_db(db_path=str(tmp_path / "db.json")))

    tracker = fpe.ProjectTrackerApp(tk_window, embedded=True)
    tracker.refresh_and_import(silent=True)
    deadline = time.time() + 10
    while getattr(tracker, "_sync_running", False) and time.time() < deadline:
        tk_window.update()
        time.sleep(0.01)
    tracker.shoot = shoot
    return tracker


def select_shoot(app):
    project = next(p for p in app.db.get_all_projects() if p["project_type"] == "Photo")
    app.selected_project = project
    app._display_project_details(project)
    app.root.update_idletasks()
    return project


def test_the_next_step_is_the_one_primary_button(app):
    select_shoot(app)
    assert app.next_step_row.winfo_manager() == "pack"
    assert app.next_step_btn.winfo_children()[1].cget("text") == "Develop in Darktable"
    assert app.open_btn._normal_bg == app._SECONDARY_BG
    assert app.progress_count_label.cget("text") == "1 of 4"


def test_ticking_the_next_step_moves_on_and_is_saved(app):
    project = select_shoot(app)
    app._tick_next_step()
    assert app._workflow.next_step.key == "export"
    assert app.db.get_project_by_id(project["id"])["metadata"][pw.TICKED_KEY] == ["develop"]


def test_coming_back_to_the_window_picks_up_new_work(app):
    select_shoot(app)
    touch(app.shoot / "_export", "DSC_1.jpg")
    touch(app.shoot, "DSC_1.JPG.xmp")
    app.refresh_progress()
    assert app._workflow.next_step.key == "archive"
    assert app.next_step_btn.winfo_children()[1].cget("text") == "Archive"


def test_the_next_step_runs_its_tool_on_the_project(app, monkeypatch):
    project = select_shoot(app)
    ran = []
    monkeypatch.setattr(app, "_run_project_action_for", lambda p, script: ran.append((p, script["name"])))
    app._run_next_step()
    assert ran == [(project, "Open in Darktable")]


def test_without_a_workflow_open_folder_stays_primary(app):
    app.selected_project = {"id": "x", "project_type": "Audio-Production", "path": str(app.shoot),
                            "status": "active", "client_name": "Personal", "metadata": {}}
    app._display_project_details(app.selected_project)
    assert app.next_step_row.winfo_manager() == ""
    assert app.progress_frame.winfo_manager() == ""
    assert app.open_btn._normal_bg == app._PRIMARY_BG
