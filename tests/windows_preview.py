"""Native FastRack rehearsal. No profile, filesystem, network or tool arguments."""
import sys

if (__name__ != "__main__" or sys.platform != "win32" or sys.argv[1:] not in ([], ["--check"])
        or not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
        or not __debug__):
    raise SystemExit("Run FastRack Preview.cmd on Windows")

import logging
import os
from pathlib import Path
import subprocess
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk
import types

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import phase0 as lab
sys.path.pop(0)


class PreviewRoot(tk.Tk):
    def readprofile(self, *args):
        # Tk normally looks for user-specific startup scripts.
        pass


def unavailable(*args, **kwargs):
    raise lab.Blocked("External operation unavailable in preview")


def dependencies():
    # Only the interactive composer and its widgets are loaded. Its normal
    # startup/configuration, export and network dependencies are never imported.
    def stub(name, **bindings):
        module = sys.modules[name] = types.ModuleType(name)
        vars(module).update(bindings)

    stub("invoice_manager.sections", __path__=[])
    stub("invoice_manager.widgets", __path__=[])
    stub("invoice_manager.state", AppState=object)
    stub("invoice_manager.core.config", DATA_DIR=None)
    stub("invoice_manager.core.debug_mode", debug_boekhouding_base=unavailable)
    stub("invoice_manager.core.filer", file_pdf=unavailable)
    stub("invoice_manager.core.pdf_export", PdfExportError=RuntimeError, odt_to_pdf=unavailable)
    stub("invoice_manager.core.template_engine", TemplateError=RuntimeError, render_odt=unavailable)
    stub("invoice_manager.core.wc_bridge", WCBridgeError=RuntimeError, WooCommerceBridge=unavailable)


def main():
    names = lab.SOURCES + ("contact_roles", "ui_contact_roles", "shared_colors", "shared_color_button", "shared_form_keyboard",
        "shared_scrollbar_style", "shared_wheel_scroll", "invoice_manager.theme",
        "invoice_manager.sections.base", "invoice_manager.widgets.buttons",
        "invoice_manager.widgets.card", "invoice_manager.widgets.chip",
        "invoice_manager.widgets.inputs", "invoice_manager.widgets.line_item_dialog",
        "invoice_manager.widgets.tree", "invoice_manager.sections.compose")
    sources = {name:lab.preload(name) for name in names}
    for name in ("context_store", "workspaces", "native_ui"):
        path = HERE / "lab" / (name + ".py")
        lab.check(path.resolve(strict=True) == path, "Unexpected source redirection")
        sources[name] = compile(path.read_bytes(), str(path), "exec")

    system = os.environ["SystemRoot"]
    os.environ.clear()
    os.environ["SystemRoot"] = system
    logging.disable(logging.CRITICAL)
    root = PreviewRoot(className="FastRackPreview")
    root.withdraw()
    root.title("FastRack Preview  |  Synthetic data only")
    for command in ("exec", "send", "socket", "load", "tk_getOpenFile", "tk_getSaveFile",
                    "tk_chooseDirectory"):
        if root.tk.call("info", "commands", command):
            root.tk.call("rename", command, "")
    projects, invoices = lab.memory_store(), lab.memory_store()
    sys.addaudithook(lab.guard)
    try:
        lab.verify_boundary()
        for db in (projects, invoices):
            lab.verify_sqlite(db)
        dependencies()
        lab.load_modules(sources)
        book = lab.memory_registry(invoices)
        lab.check(not invoices.execute("SELECT name FROM sqlite_master WHERE name IN ('context_v1','contact_roles','client_billing')").fetchone(),
                  "Disabled registry unexpectedly migrated")
        preview = sys.modules["native_ui"].Preview(root, projects, invoices, book)
        errors = []
        def callback_error(exc, value, tb):
            errors.append(str(value))
            if "--check" not in sys.argv:
                messagebox.showerror("Preview", str(value), parent=root)
        root.report_callback_exception = callback_error
        lab.check(not lab.denials, str(lab.denials))
        if "--check" in sys.argv:
            roles = sys.modules["contact_roles"]
            lab.check(not roles.enabled(), "Unexpected feature activation")
            preview.check()
            enabled = roles.enabled
            try:
                roles.enabled = lambda: True
                preview.check_application_roles()
            finally:
                roles.enabled = enabled
            root.update()
            lab.check(not errors, str(errors))
            root.destroy()
        else:
            root.deiconify()
            root.mainloop()
        for db in (projects, invoices):
            lab.check(not any(row[2] for row in db.execute("PRAGMA database_list")), "Disk store")
            lab.check(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "Integrity")
        lab.check(not lab.denials, str(lab.denials))
        print("PASS native Windows preview and RAM-only database checks")
    finally:
        projects.close()
        invoices.close()


main()
