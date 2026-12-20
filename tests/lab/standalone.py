"""Preview transport only. No publish API, credentials, or remembered target."""
import json
from pathlib import Path
import sys

if Path.cwd() != Path("/app") or Path("/proc").exists():
    raise RuntimeError("Lab only")
request = json.load(sys.stdin)
if request["version"] != 1 or request["tool"] not in ("static", "webshop", "channels"):
    raise ValueError("Unsupported request")
if request["project"] is not None:
    if request["intent"] != "preview" or not request["target"]:
        raise ValueError("Missing destination")
    folder = Path(request["folder"]).resolve(strict=True)
    if Path("/tmp") not in folder.parents or Path.cwd() != Path("/app"):
        raise ValueError("Outside lab")
    sys.path.insert(0, "/app/modules")
    from project_identity import read
    if read(folder) != request["project"]:
        raise ValueError("Identity mismatch")
elif request["target"] is not None:
    raise ValueError("Unexpected target")
if request["project"] is not None:
    import shared_appdata
    shared_appdata.get_appdata_path = lambda: Path.home() / "profile"
    from shared_project_db import ProjectDatabase
    row = ProjectDatabase().get_project_by_id(request["project"])
    if not row or row["client_id"] != request["client"] or Path(row["path"]) != folder:
        raise ValueError("Stale launch context")
    if request["tool"] == "channels":
        import tkinter as tk
        import shared_channels
        from PipelineScript_Business_Channels import ChannelsApp
        shared_channels.laragon_www = lambda: Path.home() / "www"
        root = tk.Tk()
        root.withdraw()
        view = ChannelsApp(root, channel=request["target"], project_folder=str(folder))
        if view.channel != request["target"] or view._selected_item().project["id"] != request["project"]:
            raise ValueError("Channel selection mismatch")
        root.destroy()
    if request["tool"] == "webshop":
        from PipelineScript_Physical_PublishToWebshop import _resolve_destination
        product = request["target"]
        if not product.isalnum() or not _resolve_destination(product).is_relative_to(Path.home()):
            raise ValueError("Invalid product destination")

if request["tool"] == "static":
    import tkinter as tk
    sys.path.insert(0, "/app/modules")
    import PipelineScript_Web_PublishStatic as publisher

    class Sites(publisher.WebPublishConfig):
        def __init__(self):
            self.config = {"last_selected_site":"demo/live", "sites":{
                "demo/live":{"label":"Production"}, "demo/stage":{"label":"Staging"}}}

        def _save(self, config=None):
            pass

        def get_site_backup_dir(self, site_key):
            return "Disabled"

    class Preview(publisher.PublishStaticUI):
        def _start_publish(self):
            raise RuntimeError("Publishing disabled")

        def _on_site_changed(self):
            # Never inherit the last destination when a request is unresolved.
            self.site_var.set("")
            if request["target"]:
                matches = [label for label, key in self.site_labels_map.items()
                           if key == request["target"]]
                if len(matches) != 1:
                    raise ValueError("Unknown destination")
                self.site_var.set(matches[0])
                super()._on_site_changed()

    publisher.WebPublishConfig = Sites
    root = tk.Tk()
    root.withdraw()
    ui = Preview(root)
    root.update_idletasks()
    if ui.publish_running or (ui._get_current_site_key() or None) != request["target"]:
        raise RuntimeError("Unexpected publish state")
    root.destroy()
print(json.dumps(request))
