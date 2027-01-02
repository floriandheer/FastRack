"""The page of Display Profiles: each monitor, and the calibrations it has had (frames.py, shared_display_profiles.py)."""
import os
import subprocess

from PySide6.QtCore import QTimer

import shared_display_profiles as dp
from shared_job import many
from shared_open_path import open_path, reveal_path

from . import tkqt
from .frames import Found, Frame, frame_for, option, row

ICC = [("ICC profiles", "*.icm *.icc"), ("All files", "*.*")]
SIGN_SECONDS = 5


def _day(created):
    return created.strftime("%Y-%m-%d") if created else ""


def _state(store, display, name, info):
    """(what it is, in words, colour) of the profile this monitor uses."""
    owner = store.owner_of(name) if name else None
    if not name:
        return "none", "No profile", ""
    if owner is not None and owner != display.stable_id:
        return "wrong", "Made for another monitor", "error"
    days = dp.age_in_days(info.created if info else None)
    age = "" if days is None else "Calibrated today" if days < 1 else f"Calibrated {dp.format_age(days)} ago" if days != 1 else "Calibrated yesterday"
    if owner is None:
        return "unsaved", "Not saved yet" + (f"  \u00b7  {age[:1].lower()}{age[1:]}" if age else ""), "warning"
    return "saved", age or "Saved", "good"


@frame_for("PipelineScript_Global_DisplayProfiles")
class DisplayProfiles(Frame):
    """Which calibration each monitor uses. Save the new one that Spyder made, or go back to an older one."""
    ONE = True

    def begin(self):
        return {"display": "", "label": "", "source": ""}

    def options_(self):
        return (option("label", "text", "Name", "Of this monitor and its new files"),
                option("source", "file", "New profile", "Empty: the one that Spyder just made", types=ICC)) if self.found.facts else ()

    def keep(self, name):
        if name == "display":
            self.values["source"] = ""
            self.forget()
        elif name == "label":
            label = self.values["label"].strip()
            display = self.found.facts.get("displays", {}).get(self.values["display"])
            if label and display:
                store = dp.ProfileStore.load()
                store.settings_for(display).label = label
                store.save()

    def settled(self):
        facts = self.found.facts
        return f"New calibrations are saved as {facts['example']}" if facts else ""

    def tiles_(self):
        return self.found.facts.get("tiles", ())

    def look(self, values):
        displays = dp.list_displays()
        if not displays:
            return Found(empty="No monitors found. Press F5 to look again.", warn=True)
        store, folder, tiles = dp.ProfileStore.load(), dp.color_directory(), []
        here = next((d for d in displays if d.stable_id == values["display"]), displays[0])
        for d in displays:
            name = dp.get_default_profile(d)
            info = dp.read_icc_info(os.path.join(folder, name)) if name else None
            kind, says, tone = _state(store, d, name, info)
            about = "  \u00b7  ".join(p for p in ("main" if d.primary else "", d.model, f"\u2026{d.serial[-6:]}" if d.serial else "") if p)
            tiles.append({"key": d.stable_id, "name": store.settings_for(d).label, "about": about, "file": name, "says": says, "tone": tone, "on": d is here})
            if d is here:
                active, active_info, state = name, info, kind
        label = store.settings_for(here).label
        installed = {i.filename.lower() for i in dp.installed_display_profiles()}
        taken = [*installed, *(h.profile for h in store.history)]
        facts = {"displays": {d.stable_id: d for d in displays}, "here": here.stable_id, "label": label, "tiles": tiles, "state": state, "active": active,
                 "signs": [(store.settings_for(d).label, t["about"], t["file"] or "No profile", d.x + d.width / 2, d.y + d.height / 2) for d, t in zip(displays, tiles)],
                 "old": dp.cleanup_candidates(store, displays), "example": dp.managed_profile_name(label, None)}

        rows, seen = [], set()
        if state == "unsaved":
            rows.append(row(active, active, "In use, not saved yet", _day(active_info and active_info.created), os.path.join(folder, active)))
            seen.add(active.lower())
        for h in store.history_for(here.stable_id):
            if h.profile.lower() in seen:
                continue
            seen.add(h.profile.lower())
            there = h.profile.lower() in installed
            about = "In use" if h.profile.lower() == active.lower() else "" if there else "In FastRack's archive"
            rows.append(row(h.profile, h.profile, about, h.created, os.path.join(folder, h.profile) if there else h.archived, on=False))
        if rows:
            next((r for r in rows if r["key"].lower() == active.lower()), rows[0])["on"] = True

        source, warn = values["source"], False
        new = dp.read_icc_info(source) if source else active_info if state == "unsaved" else None
        if new:
            facts["new"] = dp.managed_profile_name(label, new.created, new.luminance, taken)
        if source:
            warn = new is None
            says = f"{os.path.basename(source)} is not a profile" if warn else f"{os.path.basename(source)} is kept as {facts['new']}, and {label} uses it"
        elif state == "unsaved":
            says = f"Save keeps a copy as {facts['new']}. Spyder can then write over its own file" if new else f"{active} can't be read"
        elif state == "wrong":
            warn, says = True, f"{active} was made for another monitor. Are the cables swapped? " + ("Use one of these" if rows else "Calibrate this one")
        elif state == "none":
            says = f"{label} has no profile. Use one of these"
        else:
            says = f"{label} uses {active}"
        empty = says if source or state == "wrong" else f"{label} has no profile yet. Calibrate it with Spyder, then come back here to save the result."
        return Found(rows, says, empty, warn, facts=facts)

    def _accept(self, turn, found):
        if turn == self._turn and found.facts:          # another monitor when the chosen one is no longer there
            if self.values["display"] not in ("", found.facts["here"]):
                self.forget()
                self.values["source"] = ""
            self.values.update(display=found.facts["here"], label=found.facts["label"])
        super()._accept(turn, found)

    def _saves(self):
        """Is the button for a new calibration, and not for going back to an older one?"""
        facts = self.found.facts
        return "new" in facts and (bool(self.values["source"]) or self.chosen == [facts["active"]])

    def verb(self, chosen):
        facts = self.found.facts
        if self._saves():
            return "Save this calibration"
        if self.values["source"] or not self.chosen or self.chosen[0].lower() == facts["active"].lower():
            return ""
        return "Use this profile"

    def idle(self):
        return "Use this profile"

    def order(self, chosen):
        facts = self.found.facts
        if self._saves():
            path = self.values["source"] or os.path.join(dp.color_directory(), facts["active"])
            self.values["source"] = ""
            return {"do": "save", "display": facts["here"], "file": path}
        return {"do": "use", "display": facts["here"], "profile": chosen[0]}

    def ended(self, job):
        self.forget()                   # what is in use now is the one that is chosen
        super().ended(job)

    def openRow(self, index):
        # Opening a profile would make Windows install it.
        path = self.rows_.get(index).get("path")
        if path and not reveal_path(path):
            self._frames.status(f"{os.path.basename(path)} is no longer there", "error")

    def browse(self, name):
        from tkinter import filedialog
        now = self.values["source"]
        picked = filedialog.askopenfilename(title=f"Profile for {self.values['label']}", initialdir=os.path.dirname(now) or dp.color_directory(), filetypes=ICC)
        if picked:
            self.put("source", os.path.normpath(picked))

    # ----- its smaller buttons, and More

    def also_(self):
        return (("identify", "Identify", "Shows its name and profile on each monitor for a few seconds"),
                ("spyder", "Open Spyder", "To calibrate. The result shows here when you come back")) if self.found.facts else ()

    def menu_(self):
        return (("curves", "Load the curves again", "Sends each monitor's calibration to the video card again, when a game or program changed it"),
                ("old", "Remove old profiles\u2026", "From Windows. Each monitor keeps its newest two, and all stay in FastRack's archive"),
                ("folder", "Open folder", "Where Windows keeps its profiles"),
                ("windows", "Windows color settings", "Color Management, of Windows itself")) if self.found.facts else ()

    def press(self, key):
        if key == "identify":
            self._identify()
        elif key == "spyder":
            self._spyder()
        elif key == "curves":
            self.launch({"do": "curves"})
        elif key == "old":
            self._remove_old()
        elif key == "folder":
            open_path(dp.color_directory())
        elif key == "windows":
            try:
                subprocess.Popen(["colorcpl.exe"])
            except OSError as why:
                self._frames.status(f"Color Management doesn't open: {why}", "error")

    def _identify(self):
        self._signs = [{"name": name, "about": about, "file": file, **dict(zip(("x", "y"), tkqt._on_screen(x, y, 0, 0)))}
                       for name, about, file, x, y in self.found.facts["signs"]]
        self._signing = getattr(self, "_signing", None) or QTimer(self, interval=SIGN_SECONDS * 1000, singleShot=True, timeout=self.unsign)
        self._signing.start()
        self.signed.emit()

    def _spyder(self):
        exe = dp.find_spyder_exe()
        if not exe:
            self._frames.status("Spyder is not in Program Files\\Datacolor", "error")
        elif not open_path(exe):
            self._frames.status("Spyder doesn't open", "error")

    def _remove_old(self):
        from tkinter import messagebox
        old = self.found.facts["old"]
        if not old:
            self._frames.status("No old profiles to remove: each monitor keeps its newest two", "info")
            return
        names = "\n".join(old[:12]) + (f"\nand {len(old) - 12} more" if len(old) > 12 else "")
        if messagebox.askyesno("Remove old profiles", f"Remove {many(len(old), 'old profile')} from Windows?\n\n{names}\n\n"
                               "They stay in FastRack's archive, so you can still go back to them.", default="no") and not self.running_:
            self.launch({"do": "remove", "profiles": old})
