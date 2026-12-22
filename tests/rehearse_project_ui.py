"""Read a profile snapshot, substituting disposable folders before enabling identities.

python -B tests/rehearse_project_ui.py [path-to-PipelineManager]
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "modules"))
sys.path.insert(0, str(ROOT / "tools/migrations"))


def rehearse(source=None, *, driver=__file__):
    import migrate_projects as migration
    with tempfile.TemporaryDirectory(prefix="fr-") as home:
        base = Path(home)
        profile = base / "profile"
        profile.mkdir()
        if source:
            original = source / "projects-sqlite/project_database.sqlite"
            if not original.exists():
                original = source / "project_database.json"
            raw = original.read_bytes()
            data = (migration.store.snapshot(original) if original.suffix == ".sqlite"
                    else migration.parse(raw))
            drives = json.loads((source / "rack_config.json").read_bytes())["drives"]
            for row in data["projects"]:
                key = "archive_base" if row["status"] == "archived" else "active_base"
                relative = Path(row["path"]).relative_to(drives[key])
                assert ".." not in relative.parts and relative.parts
                folder = base / key / relative
                assert base in folder.resolve().parents
                folder.mkdir(parents=True, exist_ok=True)
                row.update(path=str(folder), base_directory=str(folder.parent))
        else:
            data = dict(version="1.0.0", clients=[], projects=[], archive_history=[])
        for name in ("active_base", "archive_base", "active_base/_Sandbox"):
            (base / name).mkdir(exist_ok=True)
        config = dict(drives=dict(work=str(base/"active_base"), active_base=str(base/"active_base"),
                                  archive_base=str(base/"archive_base")),
                      software_sync=dict(mapped_software_path=str(base/"Software"),
                                         launchers_base_path=str(base/"Launchers")))
        (profile/"rack_config.json").write_text(json.dumps(config))
        (profile/"global_invoice").mkdir()
        (profile/"global_invoice/config.json").write_text(
            json.dumps(dict(companies=[dict(key="test", display_name="Test Studio")])))
        seed = profile / "project_database.json"
        payload = json.dumps(data).encode()
        seed.write_bytes(payload)
        migration.activate(profile, hashlib.sha256(payload).hexdigest())
        from activate_project_identities import rollout
        report = rollout(profile)
        assert rollout(profile, report["sha256"])["created"] == len(data["projects"])
        assert rollout(profile, report["sha256"])["created"] == 0
        env = dict(os.environ, USERPROFILE=home, HOME=home, APPDATA=home, LOCALAPPDATA=home,
                   FASTRACK_PIPELINE_LAYOUT=str(profile/"pipeline_layout.json"))
        for mode in ("create", "reopen"):
            subprocess.run([sys.executable, "-B", driver, "--child", mode, home],
                           env=env, check=True, timeout=100)
            assert seed.read_bytes() == payload
        if source:
            assert raw == original.read_bytes()
        print("Verified original rows:", len(data["projects"]), "clients:", len(data["clients"]))


def exercise(mode, home, *, after_sync=None):
    import shared_appdata
    profile = home / "profile"
    assert Path.home() == home and (profile / "projects-sqlite").is_dir()
    shared_appdata.get_appdata_path = lambda: profile
    import fastrack_hub as hub
    import fastrack_project_explorer as explorer
    import shared_creator_registry as creators
    import shared_channels
    import shared_photo_import
    from shared_project_db import ProjectDatabase
    import project_identity
    from tkinter import Tk, messagebox
    from invoice_manager.app import InvoiceManager
    from invoice_manager.core import config
    config._LEGACY_DATA_DIR = home / "unused"
    shared_photo_import.find_card_dcim = lambda *a: None
    shared_channels.laragon_www = lambda: home / "www"
    InvoiceManager.start_workers = lambda self: None
    H = hub.ProfessionalPipelineGUI
    H._start_reopen_watch = H._auto_sync_projects = lambda self: None
    H._check_configured_paths = lambda self: None
    hub.SettingsDialog._run_async = lambda *a, **k: None
    errors = []
    root = Tk()
    root.attributes("-alpha", 0)
    root.report_callback_exception = lambda typ, val, tb: errors.append(str(val))
    messagebox.showerror = messagebox.showwarning = lambda *a, **k: errors.append(str(a))
    messagebox.showinfo = lambda *a, **k: None
    messagebox.askyesno = lambda title, *a, **k: title in ("Confirm Archive", "Confirm Un-Archive")
    app = H(root)
    t = app.project_tracker
    assert t.db.db_path == profile / "projects-sqlite/project_database.sqlite"
    seed = json.loads((profile/"project_database.json").read_bytes())
    original = {p["id"]: p for p in seed["projects"]}

    def settle(delay=.075):
        until = time.monotonic()+delay
        while time.monotonic() < until:
            root.update()
            time.sleep(.005)
        assert not errors, errors

    def go(cat):
        app._select_category(cat.upper())
        app._flush_category_apply()
        settle()

    def verify():
        fresh = ProjectDatabase()
        assert fresh.uses_identities
        for item in fresh.get_all_projects("all"):
            directory = Path(item["path"])
            assert home in directory.resolve().parents
            assert project_identity.read(directory) == item["id"]
            assert project_identity.hidden(directory / project_identity.NAME)
        assert all(fresh.get_project_by_id(k) == v for k, v in original.items())
        rows = [p for p in fresh.get_all_projects("all") if p["id"] not in original]
        assert len(rows) == len(cases), (len(rows), len(cases))
        for p in rows:
            assert Path(p["path"]).is_dir() and p["notes"] == "Trial notes"
            assert p["status"] == "active"
        return rows

    cases = [(cat, sub) for cat in creators.CREATIVE_CATEGORIES
             for sub in creators.get_subtypes_for_category(cat)]
    cases += [("Photo", "Photo"), ("Photo", "Photo")]
    settle(.5)
    for cat in creators.CREATIVE_CATEGORIES:
        go(cat)
        assert t.selected_categories == {cat}
        t._toggle_view_mode()
        settle()
        t._toggle_view_mode()
        t.search_query.set("Trial")
        settle()
        t.search_query.set("")
    for key in ("SANDBOX", "DATA", "BUSINESS"):
        go(key)
    assert app.sandbox_browser and app.data_apps and app.invoice_manager
    for name in app.invoice_manager.sections:
        app.invoice_manager.navigate(name)
        settle()
    settings = hub.SettingsDialog(root, app.settings)
    for tab in settings.notebook.tabs():
        settings.notebook.select(tab)
        settle()
    print(mode, "workspaces, invoice sections, settings tabs:", len(app.NAV_ORDER),
          len(app.invoice_manager.sections), len(settings.notebook.tabs()), flush=True)
    settings.dialog.destroy()
    if mode == "create":
        for i, (cat, sub) in enumerate(cases):
            go(cat)
            if cat == "Physical":
                t.filter_physical_subtype.set("Product")
                t.search_query.set("Unrelated")
            if i == len(cases)-1:
                app._set_scope("client")
                t._toggle_view_mode()
                settle()
            app._new_project()
            if t.view_state == "SUBTYPE_SELECTION":
                for _ in range(creators.get_subtypes_for_category(cat).index(sub)):
                    t._on_subtype_right(None)
                t._on_subtype_enter(None)
            f = t.active_creator
            assert f and f.project_db is t.db
            if cat == "Photo":
                if i != len(cases)-1:
                    f.extension.client_var.set("TrialStudio")
                f.extension.location_var.set("Trial")
                f.extension.activity_var.set("Shoot" + str(i))
                f.extension.import_var.set(False)
                if i == len(cases)-2:
                    f.sandbox_var.set(True)
                elif i == len(cases)-1:
                    f.personal_var.set(True)
            else:
                if cat == "Physical":
                    f.extension.project_check.invoke()
                f.client_name_var.set("TrialStudio")
                f.project_name_var.set("Trial" + str(i))
            f.notes_text.insert("1.0", "Trial notes")
            folder = Path(f.get_target_directory()) / f.build_folder_name()
            assert home in folder.resolve().parents and not folder.exists()
            f.create_btn.invoke()
            settle()
            p = ProjectDatabase().get_project_by_path(str(folder))
            assert p and p["project_type"] == f.manifest["project_type"], (cat, sub)
            assert t.selected_project and t.selected_project["id"] == p["id"], (cat, sub, "selection")
            print("Created and selected", p["project_type"], flush=True)
        t._toggle_view_mode()
        app.session.set_scopes({"personal", "client"})
        settle()
        rows = verify()
        from PipelineScript_Audio_ImportRecording import ImportRecordingApp
        from PipelineScript_Business_Channels import ChannelsApp
        dj = next(p for p in rows if p["project_type"] == "Audio-DJ")
        for panel in (ImportRecordingApp, ChannelsApp):
            window = hub.tk.Toplevel(root)
            window.attributes("-alpha", 0)
            if panel is ImportRecordingApp:
                view = panel(window, audio=home / "active_base" / "Audio")
                assert Path(dj["path"]).name in view.projects
            else:
                view = panel(window, channel="hyphenv", project_folder=dj["path"])
                assert view._selected_item().project["id"] == dj["id"]
            settle()
            window.destroy()
        go("Photo")
        photo = next(p for p in rows if p["project_type"] == "Photo" and not p["metadata"]["is_sandbox"])
        t._select_project_by_path(photo["path"])
        t.open_deck_for_selected()
        t._project_decks[photo["id"]]._handle_close()
        explorer.simpledialog.askstring = lambda *a, **k: "RenamedTrial"
        t._rename_project()
        settle()
        photo = ProjectDatabase().get_project_by_id(photo["id"])
        assert photo["project_name"] == "RenamedTrial" and Path(photo["path"]).is_dir()
        t._select_project_by_path(photo["path"])
        (Path(photo["path"]) / "synthetic.jpg").write_bytes(b"synthetic photo")
        t.refresh_progress()
        deadline = time.monotonic() + 5
        while t._detail_reader.busy and time.monotonic() < deadline:
            settle()
        assert t._detail_data is not None
        t._tick_next_step()
        assert ProjectDatabase().get_project_by_id(photo["id"])["metadata"]["workflow_done"]
        t._archive_project()
        settle()
        archived = ProjectDatabase().get_project_by_id(photo["id"])
        assert archived["status"] == "archived" and Path(archived["path"]).is_dir()
        t.filter_toggles["archived"].set(True)
        t._on_filter_changed()
        t._select_project_by_path(archived["path"])
        t._unarchive_project()
        settle()
        verify()
    else:
        for p in verify():
            go(t._get_category_for_type(p["project_type"]))
            t.filter_toggles["sandbox"].set(True)
            t._on_filter_changed()
            t._select_project_by_path(p["path"])
            settle()
            assert t.selected_project and t.selected_project["id"] == p["id"]
        assert any(p["metadata"].get("workflow_done") for p in verify())
        print("Reopened every new project and its saved workflow", flush=True)
    def sync(moved=0):
        results = []
        assert t.sync_projects(on_done=results.append, force_refresh=True)
        deadline = time.monotonic()+15
        while not results and time.monotonic()<deadline:
            settle()
        assert results == [{"added":0,"removed":0,"moved":moved}], results

    sync()
    if mode == "create":
        saved = next(p for p in verify() if p["id"] == photo["id"])
        initial = Path(saved["path"])
        archived_dir = home / "archive_base" / initial.parent.relative_to(home / "active_base")
        archived_dir.mkdir(parents=True, exist_ok=True)
        current = initial
        for destination, status in [(initial.with_name("Manual rename"), "active"),
                                    (archived_dir / "Moved and renamed", "archived"),
                                    (initial, "active")]:
            current.rename(destination)
            sync(1)
            updated = ProjectDatabase().get_project_by_id(saved["id"])
            assert Path(updated["path"]) == destination and updated["status"] == status
            for key in ("metadata", "notes", "client_id", "project_name"):
                assert updated[key] == saved[key]
            current = destination
        print("Manual rename, move to archive and restore retained identity", flush=True)
        sync()
    verify()
    print(mode, "full project sync clean", flush=True)
    if after_sync:
        after_sync(app, mode, verify(), settle, go)
        assert not errors, errors
    root.destroy()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run the rehearsal with Python assertions enabled")
    if sys.argv[1:2] == ["--child"]:
        exercise(sys.argv[2], Path(sys.argv[3]))
    else:
        rehearse(Path(sys.argv[1]) if len(sys.argv)>1 else None)
