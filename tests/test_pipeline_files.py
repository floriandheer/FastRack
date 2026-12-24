"""Pipeline files: each folder under the mapped software path (P:\\Software)
becomes a Software setup in the Data Manager, linked to a catalog app when
its name resembles one, else shown as its own package."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules"))

import shared_data_map as dm  # noqa: E402
import shared_pipeline_files as pf  # noqa: E402
from test_data_apps import NOT_HERE  # noqa: E402
from ui_pipeline_categories import resolve_tool_ref  # noqa: E402

CATALOG = ["Ableton Live", "Affinity", "Blender", "Fusion", "Houdini", "KeePassXC", "Resolume",
           "TouchDesigner", "Traktor Pro", "IrfanView", "IrfanView PlugIns", "Kodi", "Kiosk",
           "VLC", "WinSCP", "MusicBee"]


def test_folder_names_resemble_their_catalog_apps():
    expected = {
        "Ableton": "Ableton Live", "Affinity": "Affinity", "Blender": "Blender",
        "Touchdesigner": "TouchDesigner", "Traktor": "Traktor Pro", "KeePassXC": "KeePassXC",
        "IrfanView": "IrfanView",
        "AfterEffects": None, "Bitwig": None, "Krita": None, "MIDI-OX": None, "Quixel": None,
        "Substance Painter": None, "Visual Subst": None, "Wordpress": None, "Connecter": None,
    }
    assert {name: pf.match_app(name, CATALOG) for name in expected} == expected


def test_scan_lists_folders_and_their_contents(tmp_path):
    (tmp_path / "Blender" / "4.2").mkdir(parents=True)
    (tmp_path / "Blender" / "addon.zip").write_bytes(b"x" * 10)
    (tmp_path / "Krita").mkdir()
    (tmp_path / "loose file.txt").write_text("not a software folder")
    (tmp_path / "Blender" / "desktop.ini").write_text("")
    folders = pf.scan(str(tmp_path))
    assert [f.name for f in folders] == ["Blender", "Krita"]
    blender = folders[0]
    assert [(e.name, e.is_dir) for e in blender.entries] == [("4.2", True), ("addon.zip", False)]
    assert blender.entries[1].size == 10
    assert pf.scan(str(tmp_path / "nope")) is None
    assert pf.scan("") is None


def test_merge_links_existing_setups_and_adds_the_rest():
    data = dm.default_map()
    before = len(data["datasets"])
    changes = pf.merge(data, ["Resolume", "Ableton", "Krita", "Blender"], CATALOG,
                       root=str(Path("P:/Software")), synced={"blender"})
    assert len(changes) == 4
    # Resolume was already a software setup: linked, not duplicated
    resolume = dm.find(data["datasets"], "resolume")
    assert resolume["folder"] == "Resolume"
    assert len(data["datasets"]) == before + 3

    ableton = pf.linked_dataset(data, "ableton")
    assert ableton["name"] == "Ableton" and ableton["app"] == "Ableton Live"
    assert ableton["icon"] == pf.LINKED_ICON and ableton["group"] == "software"
    assert dm.place_at(ableton, "nas")["path"] == str(Path("P:/Software/Ableton"))

    krita = pf.linked_dataset(data, "Krita")
    assert krita["app"] == "" and krita["icon"] == pf.PACKAGE_ICON

    blender = pf.linked_dataset(data, "Blender")
    assert blender["tools"] == [pf.SOFTWARE_SYNC_TOOL]
    assert (resolve_tool_ref(blender["tools"][0]) is None) == (blender["tools"][0][2] in NOT_HERE)

    # Saved and loaded, then scanned again: nothing new
    again = dm.normalize(data)
    assert pf.merge(again, ["Resolume", "Ableton", "Krita", "Blender"], CATALOG, synced=set()) == []
    assert pf.linked_dataset(again, "Krita")["folder"] == "Krita"


def test_merge_never_links_a_collection_and_skips_ignored_folders():
    data = dm.default_map()
    pf.ignore_folder(data, "Krita")
    data = dm.normalize(data)
    assert data["ignored_folders"] == ["Krita"]
    pf.merge(data, ["Traktor", "Krita"], CATALOG, synced=set())
    # Traktor the DJ collection stays as it is; its software setup is new
    assert "folder" not in dm.find(data["datasets"], "traktor") or not dm.find(data["datasets"],
                                                                                "traktor")["folder"]
    setup = pf.linked_dataset(data, "Traktor")
    assert setup["key"] != "traktor" and setup["app"] == "Traktor Pro"
    assert pf.linked_dataset(data, "Krita") is None
    pf.unignore_folder(data, "krita")
    assert data["ignored_folders"] == []


def test_merge_adds_a_software_group_when_there_is_none():
    data = dm.normalize({"groups": [{"key": "stuff", "name": "Stuff", "kind": "data"}]})
    pf.merge(data, ["Krita"], CATALOG, synced=set())
    data = dm.normalize(data)
    software = [g for g in data["groups"] if g["kind"] == "software"]
    assert len(software) == 1
    assert pf.linked_dataset(data, "Krita")["group"] == software[0]["key"]


def test_copy_into_never_overwrites(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "preset.json").write_text("new")
    (src / "Plugins").mkdir()
    (src / "Plugins" / "a.dll").write_text("a")
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "preset.json").write_text("old")
    made = pf.copy_into(str(dest), [str(src / "preset.json"), str(src / "Plugins")])
    assert (dest / "preset.json").read_text() == "old"
    assert (dest / "preset (2).json").read_text() == "new"
    assert (dest / "Plugins" / "a.dll").exists()
    assert len(made) == 2


def test_create_folder_cleans_the_name(tmp_path):
    path = pf.create_folder(str(tmp_path), 'Sub:stance "Painter"')
    assert Path(path).name == "Substance Painter"
    assert Path(path).is_dir()


def _wait(widget, done, timeout=5.0):
    end = time.time() + timeout
    while not done() and time.time() < end:
        widget.update()
        time.sleep(0.01)
    assert done()


def test_panel_scans_the_root_and_lists_pipeline_files(tk_window, tmp_path):
    from ui_data_map_panel import DataMapPanel

    root = tmp_path / "Software"
    (root / "Krita").mkdir(parents=True)
    (root / "Krita" / "brushes.bundle").write_bytes(b"x")
    (root / "Resolume").mkdir()
    map_file = tmp_path / "data_map.json"
    panel = DataMapPanel(tk_window, lambda parent, *a: None, resolve_tool_ref, map_file=map_file,
                         app_names=lambda: CATALOG, pipeline_root=lambda: str(root))
    panel.pack(fill="both", expand=True)
    _wait(panel, lambda: panel._pipeline_state == "ok")
    krita = pf.linked_dataset(panel.data, "Krita")
    assert krita is not None and krita["icon"] == pf.PACKAGE_ICON
    assert dm.find(panel.data["datasets"], "resolume")["folder"] == "Resolume"
    # Saved, so it is there next start
    assert pf.linked_dataset(dm.load(map_file), "Krita") is not None

    panel._select(krita["key"])
    panel.update_idletasks()
    texts = [w.cget("text") for w in _labels(panel._shown_page)]
    assert "PIPELINE FILES" in texts
    assert any("brushes.bundle" in t for t in texts)
    panel.destroy()


def test_panel_without_a_reachable_root_changes_nothing(tk_window, tmp_path):
    from ui_data_map_panel import DataMapPanel

    map_file = tmp_path / "data_map.json"
    panel = DataMapPanel(tk_window, lambda parent, *a: None, resolve_tool_ref, map_file=map_file,
                         app_names=lambda: CATALOG, pipeline_root=lambda: str(tmp_path / "offline"))
    _wait(panel, lambda: panel._pipeline_state == "offline")
    assert not map_file.exists()
    panel.destroy()


def _labels(widget):
    out = []
    for child in widget.winfo_children():
        if child.winfo_class() == "Label":
            out.append(child)
        out.extend(_labels(child))
    return out


def test_rows_get_pipeline_and_install_shortcuts(tk_window, tmp_path):
    from ui_data_map_panel import DataMapPanel

    root = tmp_path / "Software"
    (root / "Ableton").mkdir(parents=True)
    (root / "Krita").mkdir()
    install = tmp_path / "Programs" / "Ableton Live 12"
    install.mkdir(parents=True)
    settings = tmp_path / "AppData" / "Ableton"
    settings.mkdir(parents=True)
    panel = DataMapPanel(tk_window, lambda parent, *a: None, resolve_tool_ref,
                         map_file=tmp_path / "data_map.json", app_names=lambda: CATALOG,
                         pipeline_root=lambda: str(root),
                         app_folders=lambda app: ({"program": str(install), "appdata": str(settings)}
                                                  if app == "Ableton Live" else {}))
    panel.pack(fill="both", expand=True)
    _wait(panel, lambda: panel._pipeline_state == "ok")
    panel.update_idletasks()

    def chips(name):
        key = pf.linked_dataset(panel.data, name)["key"]
        return [c.cget("text") for c in panel._rows[key]["link_chips"]]

    assert chips("Ableton") == ["Pipeline", "Program", "AppData"]
    assert chips("Krita") == ["Pipeline"]           # no app: no program/settings folder
    # Every chip kind lines up across rows: Krita's Pipeline is where Ableton's is
    for name in ("Ableton", "Krita"):
        key = pf.linked_dataset(panel.data, name)["key"]
        panel._rows[key]["links"].update_idletasks()
    ableton_chip, krita_chip = (panel._rows[pf.linked_dataset(panel.data, n)["key"]]["link_chips"][0]
                                for n in ("Ableton", "Krita"))
    assert ableton_chip.winfo_rootx() == krita_chip.winfo_rootx()
    ableton = pf.linked_dataset(panel.data, "Ableton")
    assert [t[1] for t in panel._row_link_targets(ableton)] == [
        str(root / "Ableton"), str(install), str(settings)]

    panel._select(ableton["key"])
    panel.update_idletasks()
    texts = [w.cget("text") for w in _labels(panel._shown_page)]
    assert "Program folder" in texts and "AppData folder" in texts
    # Selecting repaints the shortcuts with the row
    chip = panel._rows[ableton["key"]]["link_chips"][0]
    assert chip.cget("bg") == panel._rows[ableton["key"]]["name"].cget("bg")
    panel.destroy()


def test_install_folder_skips_bin_folders_and_store_aliases():
    from workstation_apps import install_dir_from_exe

    here = lambda path: str(Path(path))         # with this computer's own slashes
    assert install_dir_from_exe(here("C:/Program Files/SideFX/Houdini 20/bin/houdini.exe")) == \
        here("C:/Program Files/SideFX/Houdini 20")
    assert install_dir_from_exe(here("C:/ProgramData/Ableton/Live 12 Suite/Program/Ableton.exe")) == \
        here("C:/ProgramData/Ableton/Live 12 Suite")
    assert install_dir_from_exe(here("C:/Program Files/KeePassXC/KeePassXC.exe")) == here("C:/Program Files/KeePassXC")
    assert install_dir_from_exe(here("C:/Users/me/AppData/Local/Microsoft/WindowsApps/Affinity.exe")) is None
    assert install_dir_from_exe(None) is None


def test_settings_folder_is_found_by_name_version_and_vendor(tmp_path):
    from workstation_apps import find_settings_dir

    roaming, local, docs = (tmp_path / n for n in ("Roaming", "Local", "Documents"))
    for folder in ("calibre", "calibre-ebook.com", "Blender Foundation/Blender", "Temp"):
        (roaming / folder).mkdir(parents=True)
    for folder in ("Derivative/TouchDesigner099", "Programs/obsidian"):
        (local / folder).mkdir(parents=True)
    for folder in ("houdini20.5", "houdini22.0", "houdini21.0"):
        (docs / folder).mkdir(parents=True)
    roots = [roaming, local, docs]

    assert find_settings_dir(["Calibre2", "Calibre"], roots=roots) == str(roaming / "calibre")
    assert find_settings_dir(["Blender"], roots=roots) == str(roaming / "Blender Foundation" / "Blender")
    assert find_settings_dir(["Houdini 19.5.805", "Houdini"], roots=roots) == str(docs / "houdini22.0")
    assert find_settings_dir(["TouchDesigner"], vendor="Derivative", roots=roots) == \
        str(local / "Derivative" / "TouchDesigner099")
    # An install folder (Local\Programs) is never taken for settings
    assert find_settings_dir(["Obsidian"], roots=roots) is None
