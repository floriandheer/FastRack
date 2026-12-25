"""The pages that print on the receipt printer (frames.py): what is on the paper shows beside the list."""
import os
from dataclasses import asdict
from pathlib import Path

import receipts
import shared_receipt_printer as rp
from shared_job import many
from shared_logging import get_logger
from shared_open_path import open_path

from .frames import Found, Frame, frame_for, option, row, seen

logger = get_logger("pipeline")
LONG = 2.0                      # metres of paper: ask first
SHOW = 20                       # notes on the sheet: reading all of a big vault would take too long


def _sheet(lines):
    return [{**asdict(line), "faint": line.text.startswith(("\u2702", "- - "))} for line in lines]


class Paper(Frame):
    """What both have: the settings of the printer, which are also those of the other printing tools."""
    TOO_SOON = 2                # a second press would print it again

    def begin(self):
        self._settings = rp.load_settings()
        return {"printer": rp.resolve_printer(self._settings), "upside_down": bool(self._settings["upside_down"])}

    def options_(self):
        return (option("printer", "pick", "Printer", choices=self.found.facts.get("printers", ())),
                option("upside_down", "check", "Print it upside down", "It reads the right way up from the front of the printer"))

    def keep(self, name):
        if name in self._settings:
            self._settings[name] = self.values[name]
            rp.save_settings(self._settings)

    def printer(self):
        return self.values["printer"] or "no printer yet"

    def ask(self, chosen):
        metres = self.metres(chosen)
        if metres > LONG:
            return "Print this much?", f"This takes about {rp.length_words(metres)} of paper. Is the roll full enough?"


@frame_for("PipelineScript_Data_PrintNotes")
class PrintNotes(Paper):
    """Notes of the Obsidian vault, the last changed first."""
    FIND = True
    OWN = (option("vault", "folder", "Vault", "The folder of your Obsidian notes"), option("todo_only", "check", "Only notes with to-dos"),
           option("hide_done", "check", "Skip finished tasks"), option("cut_between", "check", "Cut the paper between notes"))

    def begin(self):
        printer = super().begin()
        return {**printer, "vault": str(rp.default_vault(self._settings) or ""), "todo_only": False,
                "hide_done": bool(self._settings["hide_done"]), "cut_between": bool(self._settings["cut_between"])}

    def options_(self):
        return self.OWN + super().options_()

    def keep(self, name):
        super().keep(name)
        if name == "vault":
            self.forget()

    def settled(self):
        return f"{self.values['vault'] or 'No vault yet'}  \u00b7  {self.printer()}" + ("  \u00b7  without finished tasks" if self.values["hide_done"] else "")

    def look(self, values):
        facts, vault = {"printers": rp.list_printers()}, values["vault"]
        if not vault or not os.path.isdir(vault):
            return Found(empty=f"There is no folder {vault}" if vault else "No Obsidian vault found. Choose its folder in the settings above.", warn=bool(vault), facts=facts)
        rows = []
        for note in rp.vault_notes(Path(vault)):
            try:
                changed = note.stat().st_mtime
                tasks = seen(str(note), lambda path: rp.count_tasks(Path(path).read_text(encoding="utf-8", errors="replace")))
            except OSError:
                continue
            if values["todo_only"] and not sum(tasks.values()):
                continue
            folder = os.path.relpath(note.parent, vault).replace(os.sep, "/")
            state = many(tasks["open"], "open to-do") if tasks["open"] else "all done" if tasks["done"] else ""
            rows.append((changed, row(str(note), note.stem, "" if folder == "." else folder, state, str(note))))
        rows = [r for _changed, r in sorted(rows, key=lambda pair: -pair[0])]
        if not rows:
            return Found(empty="No note here has a to-do." if values["todo_only"] else "There are no notes in this vault.", facts=facts)
        return Found(rows, f"{many(len(rows), 'note')}, the last changed first", off=True, facts=facts)

    def _receipts(self, chosen):
        out = []
        for path in chosen:
            try:
                out.append(rp.note_receipt(Path(path), Path(self.values["vault"]), self._settings["columns"], self.values["hide_done"]))
            except OSError as why:
                logger.warning(f"Could not read {path}: {why}")
        return out

    def metres(self, chosen):
        return rp.paper_length_m(self._receipts(chosen))

    def sheet_(self, chosen):
        lines = rp.preview(self._receipts(chosen[:SHOW]), self._settings["columns"], self.values["cut_between"])
        if len(chosen) > SHOW:
            lines += [rp.Line(""), rp.Line(f"- - and {many(len(chosen) - SHOW, 'more note')}")]
        return _sheet(lines or [rp.Line("- - Choose a note to see it here")])

    def verb(self, chosen):
        return f"Print {many(chosen, 'note')}" if chosen else ""

    def order(self, chosen):
        return {"notes": chosen, "vault": self.values["vault"], "printer": self.values["printer"]}


@frame_for("PipelineScript_Sandbox_Receipts")
class Receipts(Paper):
    """The drawer of receipts in modules/receipts/. Some are different each time."""
    ONE = True

    def begin(self):
        self._made = {}         # {key: the receipt you see, which is also the one that is printed}
        return super().begin()

    def settled(self):
        return self.printer() + ("  \u00b7  upside down" if self.values["upside_down"] else "")

    def look(self, values):
        there, wrong = receipts.discover()
        facts = {"printers": rp.list_printers(), "scripts": {s.key: s for s in there}, "folder": str(Path(receipts.__file__).parent)}
        if not there:
            return Found(empty=f"There are no receipts in {facts['folder']}", facts=facts)
        rows = [row(s.key, s.name, s.description, "different each time" if s.reroll else "", on=i == 0) for i, s in enumerate(there)]
        return Found(rows, f"This one doesn't work: {wrong[0]}" if wrong else "", warn=bool(wrong), facts=facts)

    def _receipt(self, chosen):
        script = self.found.facts.get("scripts", {}).get(chosen[0]) if chosen else None
        if script is None:
            return None
        if script.key not in self._made:
            try:
                self._made[script.key] = script.build(self._settings["columns"])
            except Exception as why:
                logger.exception(f"The receipt {script.key} could not be made")
                self._made[script.key] = f"This receipt can't be made: {why}"
        return self._made[script.key]

    def metres(self, chosen):
        return rp.paper_length_m([self._receipt(chosen)])

    def tell(self, chosen):
        made = self._receipt(chosen)
        return self.found.says or (f"About {rp.length_words(rp.paper_length_m([made]))} of paper" if isinstance(made, rp.Receipt) else "")

    def sheet_(self, chosen):
        made = self._receipt(chosen)
        return _sheet(made.lines if isinstance(made, rp.Receipt) else [rp.Line(f"- - {made or ''}")])

    def also_(self):
        chosen = self.chosen
        script = self.found.facts.get("scripts", {}).get(chosen[0]) if chosen else None
        return (("folder", "Open folder", "Each receipt is a small file in it: a new one shows here"),
                *([("again", "Another one", "This receipt is different each time")] if script and script.reroll else []))

    def press(self, key):
        if key == "folder":
            open_path(self.found.facts["folder"])
        else:
            self._made.pop(self.chosen[0], None)
            self._draw()

    def reread(self):
        receipts.discover(reload=True)          # a file of a receipt may have changed
        self._made = {}
        super().reread()

    def verb(self, chosen):
        return f"Print {many(chosen, 'receipt')}" if chosen and isinstance(self._receipt(self.chosen), rp.Receipt) else ""

    def order(self, chosen):
        made = self._receipt(chosen)
        return {"title": made.title, "lines": [asdict(line) for line in made.lines], "printer": self.values["printer"]}
