"""The pages of the Photo tools: what each one shows and starts (frames.py)."""
import os

from shared_job import many
from shared_photo_import import (RAW_EXTENSIONS, find_card_dcim, group_shots, load_delete_from_card, plan_import,
                                 save_delete_from_card)
from shared_raw_cleanup import find_orphans
from shared_rejected import find_rejected
from shared_trash import BIN

from .frames import Found, Frame, frame_for, option, row, size


def _size_of(files):
    total = 0
    for path in files:
        try:
            total += os.path.getsize(path)
        except OSError:
            pass
    return total


@frame_for("PipelineScript_Photo_ImportFromCard")
class ImportFromCard(Frame):
    """The new shots on the camera card, into the project. A shot is a JPG with its RAW file."""
    OPTIONS = (option("source", "folder", "Card", "Empty: the card that is in"),
               option("delete", "check", "Delete from the card after copying", "Each file only once its copy is there. Protected ones stay"))
    WATCH = 3000

    def begin(self):
        return {"source": "", "delete": load_delete_from_card()}

    def settled(self):
        source = self.values["source"] or self.found.facts.get("source", "")
        return f"{source or 'No card yet'}  \u00b7  {'deleted from the card after copying' if self.values['delete'] else 'everything stays on the card'}"

    def look(self, values):
        source = values["source"] or find_card_dcim() or ""
        if not source:
            return Found(empty="No camera card found. Put it in and it shows here, or choose its folder in the settings above.")
        if not os.path.isdir(source):
            return Found(empty=f"There is no folder {source}", warn=True)
        plan = plan_import(source, self.folder)
        shots, rows = group_shots(src for src, _dest in plan.copies), []
        for (folder, stem), files in shots.items():
            kinds = " + ".join("RAW" if os.path.splitext(f)[1].lower() in RAW_EXTENSIONS else os.path.splitext(f)[1][1:].upper() for f in files)
            picture = next((f for f in files if os.path.splitext(f)[1].lower() not in RAW_EXTENSIONS), files[0])
            rows.append(row(os.path.join(folder, stem), os.path.splitext(os.path.basename(files[0]))[0], kinds, size(_size_of(files)), picture))
        old = len(group_shots(src for src, _dest in plan.in_project))
        facts = {"source": source, "shots": {r["key"]: files for r, files in zip(rows, shots.values())}, "old": old}
        already = f"{many(old, 'shot')} {'is' if old == 1 else 'are'} in the project already" if old else ""
        if rows:
            says = f"{many(len(rows), 'new shot')}, {size(_size_of(src for src, _dest in plan.copies))}" + (f". {already}" if already else "")
            return Found(rows, says, facts=facts)
        return Found(empty=f"Nothing new on the card. {already}." if old else f"There are no pictures in {source}", facts=facts)

    def verb(self, chosen):
        old = self.found.facts.get("old", 0)
        if not chosen and old and self.values["delete"]:        # imported before: the card can still be emptied
            return f"Delete {many(old, 'imported shot')} from the card"
        return f"Import {many(chosen, 'shot')}" if chosen else ""

    def order(self, chosen):
        save_delete_from_card(self.values["delete"])
        shots = self.found.facts["shots"]
        return {"source": self.found.facts["source"], "files": [f for key in chosen for f in shots[key]], "delete": self.values["delete"]}


@frame_for("PipelineScript_Photo_RawCleanup")
class RawCleanup(Frame):
    """The RAW files whose JPG you deleted while sorting."""
    OPTIONS = (option("folder", "folder", "Folder"), option("recursive", "check", "Also in the folders inside it"))

    def begin(self):
        return {"folder": self.folder, "recursive": True}

    def settled(self):
        return self.values["folder"] + ("  \u00b7  with the folders inside it" if self.values["recursive"] else "  \u00b7  only this folder")

    def look(self, values):
        folder = values["folder"]
        if not os.path.isdir(folder):
            return Found(empty=f"There is no folder {folder}", warn=True)
        found = find_orphans(folder, values["recursive"])
        rows = []
        for path in found.files:
            inside = os.path.relpath(os.path.dirname(path), folder)
            rows.append(row(path, os.path.basename(path), "" if inside == "." else inside, size(_size_of([path])), path))
        if not rows:
            return Found(empty=f"All {many(found.raws, 'RAW file')} have their JPG." if found.raws > 1 else "The RAW file has its JPG." if found.raws
                         else "There are no RAW files here.")
        total = size(_size_of(found.files))
        if len(rows) == found.raws:         # shot in RAW only, or the JPGs are somewhere else
            return Found(rows, f"None of the {many(found.raws, 'RAW file')} here has a JPG, so nothing is chosen yet. Were they shot without?", warn=True, off=True)
        return Found(rows, f"{len(rows)} of {found.raws} RAW files have no JPG, {total}. They go to the {BIN}")

    def verb(self, chosen):
        return f"Delete {many(chosen, 'RAW file')}" if chosen else ""

    def order(self, chosen):
        return {"files": chosen, **self.values}


@frame_for("PipelineScript_Photo_DeleteRejected")
class DeleteRejected(Frame):
    """The photos with a red cross in Darktable. The red button in a photo project's panel does the same without this page."""
    OPTIONS = (option("folder", "folder", "Folder"),)

    def begin(self):
        return {"folder": self.folder}

    def settled(self):
        return self.values["folder"] + "  \u00b7  with the folders inside it, not _export"

    def look(self, values):
        folder = values["folder"]
        if not folder:
            return Found(empty="Choose a folder in the settings above, or open this from a photo project.")
        if not os.path.isdir(folder):
            return Found(empty=f"There is no folder {folder}", warn=True)
        shots = find_rejected(folder)
        rows = []
        for shot in shots:
            inside = os.path.relpath(os.path.dirname(shot.key), folder)
            kinds = " + ".join(sorted(os.path.splitext(f)[1][1:].upper() for f in shot.pictures))
            about = "  \u00b7  ".join(filter(None, ("" if inside == "." else inside, kinds, shot.keep and f"left alone: {shot.keep}")))
            picture = next((f for f in shot.pictures if os.path.splitext(f)[1].lower() not in RAW_EXTENSIONS), shot.pictures[0])
            rows.append(row(shot.key, os.path.splitext(os.path.basename(picture))[0], about, size(_size_of(shot.pictures)), picture, on=not shot.keep))
        if not rows:
            return Found(empty="No photos here are rejected in Darktable.")
        kept = sum(bool(shot.keep) for shot in shots)
        total = size(_size_of(f for shot in shots if not shot.keep for f in shot.pictures))
        return Found(rows, f"{many(len(rows) - kept, 'rejected photo')}, {total}. They go to the {BIN}"
                     + (f". {kept} more {'is' if kept == 1 else 'are'} not chosen: look at why" if kept else ""), warn=bool(kept))

    def verb(self, chosen):
        return f"Delete {many(chosen, 'rejected photo')}" if chosen else ""

    def order(self, chosen):
        return {"folder": self.values["folder"], "shots": chosen}
