"""New project form: GenericFolderStructureCreator's own rules and file work, with the fields shown by NewProject.qml."""
import os
from datetime import datetime

from PySide6.QtCore import Property, QObject, Signal, Slot

import folder_structure_extensions.photo as photo_extension
from invoice_manager import contacts_resolver
from pipeline_categories import category_color, category_emoji
from shared_creator_registry import get_creator_info, get_subtype_display_name, get_subtypes_for_category
from shared_folder_structure_creator import TEMPLATES_DIR, GenericFolderStructureCreator, _load_extension
from shared_photo_import import find_card_dcim, load_delete_from_card, save_delete_from_card
from shared_logging import get_logger

from .runtime import Var

logger = get_logger("pipeline")
KINDS = ["3DPrint", "CNC", "Technical", "Arch"]
SLICERS = ["Bambu Studio", "PrusaSlicer", "Cura", "Simplify3D", "Creality Slicer", "Other"]
PRINTERS = ["Bambu Lab X1 Carbon", "Bambu Lab P1S", "Bambu Lab X1", "Prusa MK3S+", "Creality Ender 3", "Other"]


class _Check:
    """The one widget the Physical rules touch: the _LIBRARY box, locked for orders."""
    locked = False

    def configure(self, state=None):
        self.locked = state == "disabled"


class _Text:
    """tk.Text as create_structure() reads the notes and update_preview() writes the preview."""

    def __init__(self, changed=None):
        self.value, self._changed = "", changed

    def get(self, *_range):
        return self.value

    def configure(self, state=None):
        if state == "disabled" and self._changed:
            self._changed()

    def delete(self, *_range):
        self.value = ""

    def insert(self, _where, text):
        self.value += text


class _Chip:
    """A software chip as get_active_software() reads it: on/off plus a version."""

    def __init__(self, version):
        self.active, self.version = bool(version), version or ""

    def is_active(self):
        return self.active

    def get_version(self):
        return self.version


class HeadlessCreator(GenericFolderStructureCreator):
    """The Tk form's state without its widgets. Naming, routing, preview, validation and creation are inherited."""

    def __init__(self, manifest, db, settings, root, on_created, changed):
        self.manifest, self.project_db, self.settings, self.root = manifest, db, settings, root
        self.embedded, self.on_project_created, self.on_cancel = True, on_created, None
        self.extension = _load_extension(manifest["extension"], self) if manifest.get("extension") else None
        self.client_name_var, self.project_name_var = Var(), Var()
        self.personal_var = Var(value=False) if manifest.get("supports_personal") else None
        self.sandbox_var = Var(value=False) if manifest.get("supports_sandbox") else None
        self.date_var = Var(value=datetime.now().strftime("%Y-%m-%d"))
        self.base_dir_var = Var(value=settings.get_work_path(manifest["work_path_category"]).replace("\\", "/"))
        self.status_var = Var(value="Ready")
        self.tree_file = os.path.join(TEMPLATES_DIR, manifest["tree_template"])
        self.notes_text, self.preview_text = _Text(), _Text(changed)
        args = manifest.get("software_defaults_args") or ()
        defaults = settings.get_software_defaults(*args) if args else {}
        self.software_chips = {name: _Chip(defaults.get(key, fallback))
                               for name, key, fallback in manifest.get("software_chips", [])}
        self.extra_field_vars = {f["name"]: Var(value=defaults.get(f["default_key"], f.get("default_fallback", "")))
                                 for f in manifest.get("extra_fields", [])}
        ext = self.extension
        self.is_photo = isinstance(ext, photo_extension.PhotoExtension)
        self.is_physical = ext is not None and not self.is_photo
        if self.is_photo:
            card = find_card_dcim(photo_extension.DEFAULT_SD_PATH)
            ext.client_var, ext.location_var, ext.activity_var = self.client_name_var, Var(), Var()
            ext.import_var, ext.import_path_var = Var(value=card is not None), Var(value=card or photo_extension.DEFAULT_SD_PATH)
            ext.delete_var = Var(value=load_delete_from_card())
            ext.after_structure_created = lambda _folder: None       # not here: Creation starts the import in the bar
            self.project_name_var = None     # as in the Tk form: the extension validates everything
        elif self.is_physical:
            for name in ("personal", "order", "product", "project", "preproduction", "library"):
                setattr(ext, f"{name}_var", Var(value=False))
            ext.kind_var = Var(value=KINDS[0])
            ext.slicer_var = Var(value=defaults.get("slicer", SLICERS[0]))
            ext.printer_var = Var(value=defaults.get("printer", PRINTERS[0]))
            ext.library_check = _Check()
            self._type_before = ""
            self.personal_var = ext.personal_var

    def card_order(self):
        """Photo: what "Import from card" has to do for the new project, or None. It looks on the card itself: that can take a while."""
        ext = self.extension
        if not ext.import_var.get():
            return None
        save_delete_from_card(ext.delete_var.get())
        return {"source": ext.import_path_var.get().strip(), "files": None, "delete": ext.delete_var.get()}

    def choose_type(self, name, on=True):
        """Physical: who or what it is for. Personal can be unticked, and gives back what was chosen before it."""
        ext = self.extension
        kinds = {n: getattr(ext, f"{n}_var") for n in ("personal", "order", "product", "project")}
        now = next((n for n, var in kinds.items() if var.get()), "")
        if name == "personal" and on == (now == "personal"):
            return
        if now not in ("personal", "product"):          # these two fill in the client: keep the one that was typed
            ext._client_backup = self.client_name_var.get()
            ext._base_dir_backup = ext._base_dir_backup or self.base_dir_var.get()
        if on:
            if name == "personal":
                self._type_before = now
            ext._toggle_type(name)
        elif self._type_before:
            ext._toggle_type(self._type_before)
        else:
            kinds["personal"].set(False)
            self.client_name_var.set(ext._client_backup)
            self.base_dir_var.set(ext._base_dir_backup)
            ext._client_backup = ext._base_dir_backup = ""
            self.update_preview()

    # name -> variable, for reading and writing fields from QML
    def variables(self):
        out = {"client": self.client_name_var, "project": self.project_name_var, "personal": self.personal_var,
               "sandbox": self.sandbox_var, "date": self.date_var, "base": self.base_dir_var}
        ext = self.extension
        if self.is_photo:
            out.update(location=ext.location_var, activity=ext.activity_var, importCard=ext.import_var,
                       importPath=ext.import_path_var, deleteCard=ext.delete_var)
        elif self.is_physical:
            out.update({n: getattr(ext, f"{n}_var") for n in
                        ("order", "product", "projectType", "preproduction", "library", "kind", "slicer", "printer")
                        if n != "projectType"}, projectType=ext.project_var)
        out.update({f"extra:{n}": v for n, v in self.extra_field_vars.items()})
        return {k: v for k, v in out.items() if v is not None}


class Creation(QObject):
    changed = Signal()          # which form is open
    fieldsChanged = Signal()
    created = Signal(object)
    broughtAlong = Signal(str, object)      # the quick project it was made from, and the new project

    def __init__(self, tracker):
        super().__init__()
        self._tracker, self._category, self._subtypes, self._form = tracker, "", [], None
        self._subtype = ""
        self._names = []
        self._bring = ""

    LAST_KIND = "new_project_kinds"          # in the settings: {category: the kind made there last}
    KEPT = ("client", "project", "date", "sandbox")     # what stays when you choose another kind

    @Slot(str)
    def start(self, category):
        """The form, on the kind you made last in this category."""
        self._category = category
        self._subtypes = list(get_subtypes_for_category(category))
        self._form, self._subtype, self._bring = None, "", ""
        contacts_resolver.invalidate_cache()         # Business may have changed them
        self._names = self._known_clients(category)
        last = (self._tracker.settings.get(self.LAST_KIND) or {}).get(category)
        if self._subtypes:
            self.choose(last if last in self._subtypes else self._subtypes[0])
        self.changed.emit()

    @Slot(str)
    def choose(self, subtype):
        manifest = get_creator_info(self._category, subtype)
        if not manifest or not manifest.get("tree_template"):
            from tkinter import messagebox
            messagebox.showerror("Error", f"Creator not found for {self._category}/{subtype}")
            return
        if subtype == self._subtype and self._form is not None:
            return
        before, self._subtype = self._form, subtype
        self._form = HeadlessCreator(manifest, self._tracker.db, self._tracker._rack_settings(), self._tracker.root,
                                     self._created, self.fieldsChanged.emit)
        if before is not None:
            self._carry_over(before)
        self._form.update_preview()
        self.changed.emit()

    def _carry_over(self, before):
        """What was typed for another kind."""
        old, new = before.variables(), self._form.variables()
        for name in self.KEPT:
            if name in old and name in new:
                new[name].set(old[name].get())
        self._form.notes_text.value = before.notes_text.value
        if "personal" in old and "personal" in new and old["personal"].get():
            new["personal"].set(True)
            self._form._on_personal_toggle()

    def _created(self, data):
        if self._tracker.register_created(data):
            card = self._form.card_order() if self._form.is_photo else None
            settings = self._tracker.settings
            settings.set(self.LAST_KIND, {**(settings.get(self.LAST_KIND) or {}), self._category: self._subtype})
            bring = self._bring
            self.cancel()
            self.created.emit(data)
            if bring:
                self.broughtAlong.emit(bring, data)
            if card:
                self._tracker.frames.run(("PHOTO", None, "import_from_card"), self._tracker.selected_project, card)

    def bring(self, path, name):
        """The form that is open is for this quick project of the Sandbox."""
        self._bring = path
        self.set("activity" if self.kind == "photo" else "project", name)
        self.changed.emit()

    @Slot()
    def cancel(self):
        self._category, self._subtypes, self._form, self._subtype, self._bring = "", [], None, "", ""
        self.changed.emit()

    @Slot(str, "QVariant")
    def set(self, name, value):
        form = self._form
        if form is None:
            return
        if name == "notes":
            form.notes_text.value = value
            return
        if name.startswith("chip:"):
            form.software_chips[name[5:]].active = bool(value)
        elif name.startswith("version:"):
            form.software_chips[name[8:]].version = value
        elif form.is_physical and name in ("personal", "order", "product", "projectType"):
            form.choose_type("project" if name == "projectType" else name, bool(value))
        elif form.is_physical and name == "library" and form.extension.library_check.locked:
            return
        else:
            form.variables()[name].set(value)
            if name == "personal":
                form._on_personal_toggle()
        form.update_preview()

    @Slot()
    def browse(self):
        self._form.browse_base_dir()

    @Slot()
    def create(self):
        if self._form is not None:
            self._form.create_structure()

    def _known_clients(self, category):
        """The contacts that show in this category (Business > Contacts). Without any: the clients of its projects."""
        names = contacts_resolver.curated_client_labels(category, exclude_personal=True)
        if names:
            return names
        try:
            return [r["name"] for r in self._tracker.db.get_clients_for_category(category, exclude_personal=True) if r.get("name")]
        except Exception:
            logger.exception("Could not read the clients")
            return []

    @Slot(str, result="QVariantList")
    def clients(self, text):
        """Known clients with this text in their name, first those that start with it. Without a text: all of them."""
        text = text.strip().lower()
        found = [n for n in self._names if text in n.lower() and n.lower() != text]
        return sorted(found, key=lambda n: 0 if n.lower().startswith(text) else 1 if f" {text}" in n.lower() else 2)

    @Property("QVariantMap", notify=fieldsChanged)
    def values(self):
        if self._form is None:
            return {}
        out = {k: v.get() for k, v in self._form.variables().items()}
        out["libraryLocked"] = bool(self._form.is_physical and self._form.extension.library_check.locked)
        return out

    @Property("QVariantList", notify=fieldsChanged)
    def chips(self):
        return [{"name": n, "on": c.active, "version": c.version}
                for n, c in (self._form.software_chips if self._form else {}).items()]

    @Property("QVariantList", notify=changed)
    def subtypes(self):
        return [{"key": s, "name": get_subtype_display_name(s)} for s in self._subtypes]

    @Property("QVariantList", notify=changed)
    def extras(self):
        return [{"name": f["name"], "label": f["label"], "choices": list(f.get("choices", []))}
                for f in (self._form.manifest.get("extra_fields", []) if self._form else [])]

    subtype = Property(str, lambda s: s._subtype, notify=changed)
    notes = Property(str, lambda s: s._form.notes_text.value if s._form else "", notify=changed)
    active = Property(bool, lambda s: bool(s._category), notify=changed)
    ready = Property(bool, lambda s: s._form is not None, notify=changed)
    kind = Property(str, lambda s: "" if s._form is None else "photo" if s._form.is_photo else
                    "physical" if s._form.is_physical else "standard", notify=changed)
    title = Property(str, lambda s: f"New {get_subtype_display_name(s._subtype) if s._subtype else s._category} project",
                     notify=changed)
    color = Property(str, lambda s: category_color(s._category) or "#1c2128", notify=changed)
    icon = Property(str, lambda s: category_emoji(s._category), notify=changed)
    preview = Property(str, lambda s: s._form.preview_text.value if s._form else "", notify=fieldsChanged)
    kinds = Property("QVariantList", lambda s: KINDS, constant=True)
    slicers = Property("QVariantList", lambda s: SLICERS, constant=True)
    printers = Property("QVariantList", lambda s: PRINTERS, constant=True)
