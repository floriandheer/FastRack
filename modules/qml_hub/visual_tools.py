"""The pages of the Visual and Realtime tools (frames.py)."""
import os

import PipelineScript_RealTime_ResolumeSync as resolume
import PipelineScript_Visual_AddTxtToMetadata as captions
import shared_mirror
from shared_job import many
from shared_trash import BIN

from .frames import Found, Frame, frame_for, option, row, size


@frame_for("PipelineScript_Visual_AddTxtToMetadata")
class AddText(Frame):
    """The text files beside pictures, into those pictures."""
    OPTIONS = (option("folder", "folder", "Folder"), option("dest", "folder", "Save in", "Empty: in the pictures themselves"),
               option("recursive", "check", "Also in the folders inside it"), option("convert", "check", "Make a JPG of other pictures", "PNG, WebP, TIFF, BMP and GIF"),
               option("delete_txt", "check", f"Then move the text files to the {BIN}"),
               option("delete_originals", "check", f"Then move the pictures that became a JPG to the {BIN}"))
    DEFAULTS = {"folder": "", "dest": "", "recursive": True, "convert": True, "delete_txt": True, "delete_originals": False}
    _last = {}                  # the settings of the last time, until FastRack closes

    def begin(self):
        return {**self.DEFAULTS, **self._last, **({"folder": self.folder} if self.folder else {})}

    def keep(self, name):
        AddText._last = dict(self.values)

    def settled(self):
        folder, dest = self.values["folder"], self.values["dest"]
        return (folder or "No folder yet") + (f"  \u00b7  saved in {dest}" if dest and dest != folder else "  \u00b7  in the pictures themselves")

    def look(self, values):
        missing = captions.needs()
        if missing:
            return Found(empty=missing, warn=True)
        folder, dest = values["folder"], values["dest"] or values["folder"]
        if not folder:
            return Found(empty="Choose the folder with the pictures in the settings above. A picture and its text have the same name: chair.jpg and chair.txt.")
        if not os.path.isdir(folder):
            return Found(empty=f"There is no folder {folder}", warn=True)
        rows, texts = [], 0
        for p in captions.plan(folder, dest, values["recursive"], values["convert"]):
            if not p.text and not p.copied:
                continue                # nothing to do for it
            texts += bool(p.text)
            says = ", ".join(filter(None, ("gets its text" if p.text else "has no text", "becomes a JPG" if p.converts else "copied" if p.copied else "")))
            rows.append(row(p.path, os.path.relpath(p.path, folder), says, size(os.path.getsize(p.path)), p.path))
        if not rows:
            return Found(empty="No picture here has a text file beside it. They need the same name: chair.jpg and chair.txt.")
        return Found(rows, f"{many(texts, 'picture')} with a text" + (f", {len(rows) - texts} without" if len(rows) > texts else ""),
                     facts={"texts": {r["key"] for r in rows if r["about"].startswith("gets")}})

    def verb(self, chosen):
        if not chosen:
            return ""
        texts = len(self.found.facts.get("texts", set()) & set(self.chosen))
        return f"Add text to {many(texts, 'picture')}" if texts else f"Copy {many(chosen, 'picture')}"

    def idle(self):
        return "Add text"

    def order(self, chosen):
        return {"files": chosen, **self.values}


@frame_for("PipelineScript_RealTime_ResolumeSync")
class ResolumeSync(Frame):
    """The folder of Resolume, made the same on the NAS, or back."""
    SIDES = (("push", "To the NAS", "This computer's folder replaces the one on the NAS"), ("pull", "From the NAS", "The folder on the NAS replaces the one on this computer"))
    OPTIONS = (option("local_path", "folder", "Here"), option("nas_path", "folder", "On the NAS"))
    CHOOSE = False
    WATCH = 3000

    def begin(self):
        config = resolume.ResolumeSyncConfig()
        return {"side": "push", "local_path": config.get("local_path"), "nas_path": config.get("nas_path")}

    def keep(self, name):
        if name != "side":
            resolume.ResolumeSyncConfig().set(name, self.values[name])

    def _ways(self, values):
        here, there = values["local_path"], values["nas_path"]
        return (here, there) if values["side"] == "push" else (there, here)

    def settled(self):
        last = resolume.ResolumeSyncConfig().get("last_push_at" if self.values["side"] == "push" else "last_pull_at")
        return "From {} to {}".format(*self._ways(self.values)) + (f"  \u00b7  last time {last[:16]}" if last else "")

    def look(self, values):
        src, dst = self._ways(values)
        if resolume.ResolumeSyncEngine.running_resolume_processes():
            return Found(empty="Resolume is open. Close it and this goes on.", warn=True)
        if not os.path.isdir(src):
            return Found(empty=f"There is no folder {src}", warn=True)
        root = os.path.splitdrive(dst)[0] + os.sep if os.path.splitdrive(dst)[0] else os.path.dirname(dst)
        if not os.path.isdir(dst) and not os.path.isdir(root):
            return Found(empty=f"{root} isn't there. Connect the NAS and it shows here.", warn=True)
        plan = shared_mirror.compare(src, dst, resolume.EXCLUDE_DIRS, resolume.EXCLUDE_FILES)
        rows = [row("-" + name, name, "deleted", "", os.path.join(dst, name)) for name in plan.gone]
        rows += [row(name, name, "another version" if old else "new", size(count), os.path.join(src, name)) for name, count, old in plan.copies]
        if not rows:
            return Found(empty=f"Both are the same: {many(plan.same, 'file')}.", done=True)
        total = sum(count for _name, count, _old in plan.copies)
        says = f"{many(len(plan.copies), 'file')} to copy, {size(total)}. {plan.same} the same" + (f", {len(plan.gone)} to delete" if plan.gone else "")
        return Found(rows, says, facts={"copy": len(plan.copies), "delete": len(plan.gone), "same": plan.same, "replace": sum(old for *_x, old in plan.copies)})

    def ask(self, chosen):
        facts = self.found.facts
        if facts["delete"] > 25 and facts["delete"] > facts["same"]:
            return "Delete this many?", (f"{many(facts['delete'], 'file')} that {'this computer' if self.values['side'] == 'push' else 'the NAS'} doesn't have "
                                         f"go to the {BIN}. A drive on the network has none: there they are gone for good.\n\nGo on?")

    def verb(self, chosen):
        facts = self.found.facts
        if not chosen or "copy" not in facts:
            return ""
        copy, delete = facts["copy"], facts["delete"]
        return f"Copy {many(copy, 'file')}" + (f", delete {delete}" if delete else "") if copy else f"Delete {many(delete, 'file')}"

    def idle(self):
        return "Sync"

    def order(self, chosen):
        return {"side": self.values["side"]}
