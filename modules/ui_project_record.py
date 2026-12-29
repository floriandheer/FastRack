"""
Project record: everything about one project in one window.

Opened with Ctrl+I or the Project record button, from the tracker, the deck
and Business. It reads everything fresh each time it is shown, so it stays
right while you work elsewhere: progress (the workflow), invoicing (who it
bills, the saved draft, the invoices linked to the project), the WooCommerce
order, where it is published, its folder, and the notes.
"""

import os
import tkinter as tk
from pathlib import Path
from typing import Dict, Optional

from shared_logging import get_logger
from shared_open_path import open_path
from pipeline_categories import category_emoji, project_type_info
from ui_theme import make_flat_button

logger = get_logger(__name__)

BG = "#0d1117"
PANEL = "#161b22"
FG = "#e6edf3"
MUTED = "#8b949e"
ACCENT = "#58a6ff"
GOOD = "#3fb950"
WARN = "#d29922"
SEPARATOR = "#30363d"
BUTTON = "#21262d"
BUTTON_HOVER = "#30363d"
PRIMARY = "#238636"
PRIMARY_HOVER = "#2ea043"

STEP_MARKS = {"done": ("\u2713", GOOD), "skipped": ("\u2013", MUTED), "next": ("\u25cf", ACCENT),
              "blocked": ("\u25cb", MUTED), "todo": ("\u25cb", MUTED), "unknown": ("?", WARN)}


class ProjectRecordWindow(tk.Toplevel):
    """One project's record. `tracker` is the ProjectTrackerApp, used for
    its actions (open folder, workflow steps, invoices, order details)."""

    def __init__(self, parent, project_id: str, *, tracker, on_close=None):
        super().__init__(parent)
        self.project_id = project_id
        self.tracker = tracker
        self._on_close = on_close
        self._refresh_job = None
        self.configure(bg=BG)
        self.geometry("520x720")
        self.minsize(420, 360)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _e: self.close())
        self.bind("<F5>", lambda _e: self.refresh())
        # Coming back to the window shows what changed meanwhile.
        self.bind("<FocusIn>", self._on_focus_in)

        outer = tk.Frame(self, bg=BG)
        outer.pack(fill=tk.BOTH, expand=True)
        self.canvas = tk.Canvas(outer, bg=BG, highlightthickness=0, bd=0)
        scroll = tk.Scrollbar(outer, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.body = tk.Frame(self.canvas, bg=BG, padx=18, pady=16)
        self._body_window = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda _e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(
            self._body_window, width=e.width))
        self.refresh()

    # ---- lifecycle -------------------------------------------------------

    def close(self):
        if self._refresh_job is not None:
            try:
                self.after_cancel(self._refresh_job)
            except tk.TclError:
                pass
        if self._on_close:
            self._on_close()
        self.destroy()

    def _on_focus_in(self, event):
        if event.widget is self and self._refresh_job is None:
            self._refresh_job = self.after(150, self._refresh_from_focus)

    def _refresh_from_focus(self):
        self._refresh_job = None
        self.refresh()

    def show(self):
        self.deiconify()
        self.lift()
        self.focus_set()
        self.refresh()

    def project(self) -> Optional[Dict]:
        db = self.tracker.db
        return db.get_project_by_id(self.project_id)

    # ---- drawing ---------------------------------------------------------

    def refresh(self):
        for child in self.body.winfo_children():
            child.destroy()
        project = self.project()
        if project is None:
            self.title("Project record")
            self._label(self.body, "This project is no longer in the database.", MUTED).pack(anchor="w")
            return
        self.title(f"{project.get('project_name', 'Project')} \u2014 Record")
        for section in (self._header, self._progress, self._invoicing,
                        self._order, self._publishing, self._folder, self._notes):
            try:
                section(project)
            except Exception as exc:  # one broken section never hides the rest
                logger.exception(f"Project record section {section.__name__} failed")
                self._label(self.body, f"{section.__name__.strip('_').title()}: {exc}", WARN).pack(anchor="w")

    def _label(self, parent, text, fg=FG, font=("Arial", 9), **kw):
        return tk.Label(parent, text=text, bg=kw.pop("bg", BG), fg=fg, font=font,
                        anchor="w", justify="left", **kw)

    def _section(self, title):
        tk.Frame(self.body, bg=SEPARATOR, height=1).pack(fill=tk.X, pady=(14, 8))
        self._label(self.body, title.upper(), MUTED, ("Arial", 8, "bold")).pack(anchor="w", pady=(0, 6))
        frame = tk.Frame(self.body, bg=BG)
        frame.pack(fill=tk.X)
        return frame

    def _button(self, parent, text, command, primary=False):
        btn = make_flat_button(
            parent, text, lambda: self._run(command),
            bg=PRIMARY if primary else BUTTON, fg="white",
            hover_bg=PRIMARY_HOVER if primary else BUTTON_HOVER,
            font=("Arial", 9), padx=10, pady=4)
        return btn

    def _run(self, command):
        try:
            command()
        except Exception as exc:
            logger.exception("Project record action failed")
            from tkinter import messagebox
            messagebox.showerror("Project record", str(exc), parent=self)

    def _row(self, parent):
        row = tk.Frame(parent, bg=BG)
        row.pack(fill=tk.X, pady=2)
        return row

    # ---- sections --------------------------------------------------------

    def _header(self, project):
        info = project_type_info(project.get("project_type", ""))
        icon = category_emoji(info.get("category")) or info.get("icon", "\U0001F4C1")
        top = tk.Frame(self.body, bg=BG)
        top.pack(fill=tk.X)
        self._label(top, icon, FG, ("Segoe UI Emoji", 26)).pack(side=tk.LEFT, padx=(0, 10))
        text = tk.Frame(top, bg=BG)
        text.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._label(text, project.get("project_name", "-"), FG, ("Arial", 13, "bold"),
                    wraplength=380).pack(anchor="w")
        status = project.get("status", "active")
        meta = project.get("metadata") or {}
        flags = [s for s, on in (("archived", status == "archived"),
                                 ("sandbox", meta.get("is_sandbox"))) if on]
        sub = " \u00b7 ".join(p for p in (project.get("client_name"), info.get("name"),
                                          project.get("date_created"), *flags) if p)
        self._label(text, sub, MUTED).pack(anchor="w")
        actions = self._row(self.body)
        actions.pack_configure(pady=(10, 0))
        self._button(actions, "\U0001F4C2 Open folder",
                     self._open_project_folder).pack(side=tk.LEFT, padx=(0, 6))
        self._button(actions, "Show in list", self._show_in_list).pack(side=tk.LEFT, padx=(0, 6))
        self._button(actions, "Refresh", self.refresh).pack(side=tk.LEFT)

    def _open_project_folder(self):
        self.tracker._open_project_folder(self.project())
        if self.project() is None:      # its folder was gone and it was removed
            self.refresh()

    def _show_in_list(self):
        self.tracker.focus_project(self.project_id)
        if callable(getattr(self.tracker, "on_show_project", None)):
            self.tracker.on_show_project(self.project())

    def _progress(self, project):
        state = self.tracker._assess_workflow(project)
        frame = self._section("Progress")
        if state is None or not state.steps:
            self._label(frame, "No workflow for this kind of project.", MUTED).pack(anchor="w")
            return
        self._label(frame, f"{state.done_count} of {state.required_count} done",
                    MUTED).pack(anchor="w", pady=(0, 4))
        for step in state.steps:
            mark, colour = STEP_MARKS.get(step.state, ("\u25cb", MUTED))
            row = self._row(frame)
            self._label(row, mark, colour, ("Arial", 10, "bold"), width=2).pack(side=tk.LEFT)
            name = step.name + (" (optional)" if step.optional else "")
            self._label(row, name, FG if step.state in ("next", "done") else MUTED).pack(side=tk.LEFT)
            note = step.reason or step.note
            if note:
                self._label(row, note, MUTED, ("Arial", 8)).pack(side=tk.RIGHT)
        nxt = state.next_step
        if nxt is not None:
            row = self._row(frame)
            row.pack_configure(pady=(8, 0))
            self._button(row, f"{nxt.icon} {nxt.name}",
                         lambda s=nxt: self._run_step(s), primary=True).pack(side=tk.LEFT)

    def _run_step(self, step):
        project = self.project()
        if project is not None:
            self.tracker._run_workflow_step(project, step)
            self.after(500, self.refresh)

    def _invoicing(self, project):
        import contact_roles
        import project_context
        frame = self._section("Invoicing")
        if contact_roles.is_personal(project):
            self._label(frame, "Personal project \u2014 not invoiced.", MUTED).pack(anchor="w")
            return
        if not self.tracker._can_invoice_project(project):
            if project.get("metadata", {}).get("woo_order_number"):
                self._label(frame, "Invoiced through its WooCommerce order (below).", MUTED).pack(anchor="w")
            elif not contact_roles.enabled():
                self._label(frame, "Invoices are made in Business.", MUTED).pack(anchor="w")
                if callable(getattr(self.tracker, "open_invoice_manager", None)):
                    self._button(frame, "Open Business", self.tracker.open_invoice_manager).pack(anchor="w", pady=4)
            else:
                self._label(frame, "This kind of project isn't invoiced.", MUTED).pack(anchor="w")
            return

        billing = self._billing_summary(project)
        if billing:
            self._label(frame, billing, FG, wraplength=460).pack(anchor="w", pady=(0, 4))

        draft = project_context.load_draft(project.get("id"))
        if draft:
            lines = len(draft.get("line_items") or [])
            saved = (draft.get("saved_at") or "").replace("T", " ")[:16]
            row = self._row(frame)
            self._label(row, f"\u270E Draft saved {saved} \u00b7 {lines} line(s), not numbered yet",
                        WARN).pack(side=tk.LEFT)
            self._button(row, "Discard", lambda: self._discard_draft(project)).pack(side=tk.RIGHT)

        invoices = project_context.invoices_for(project.get("id"))
        for invoice in invoices:
            row = self._row(frame)
            colour = {"issued": GOOD, "voided": MUTED}.get(invoice["status"], WARN)
            label = self._label(row, project_context.describe(invoice), colour, cursor="hand2")
            label.pack(side=tk.LEFT)
            self._label(row, invoice["status"], MUTED, ("Arial", 8)).pack(side=tk.RIGHT)
            pdf = invoice.get("pdf_path")
            if pdf:
                label.bind("<Button-1>", lambda _e, p=pdf: self._open_file(p))
        if not invoices and not draft:
            self._label(frame, "No invoice yet.", MUTED).pack(anchor="w")

        row = self._row(frame)
        row.pack_configure(pady=(6, 0))
        self._button(row, "Resume draft" if draft else "New invoice",
                     lambda: self.tracker._open_project_invoice(self.project()),
                     primary=True).pack(side=tk.LEFT, padx=(0, 6))
        # (the tracker refreshes this window when the invoice window closes)
        self._button(row, "Contacts\u2026", self._open_contacts).pack(side=tk.LEFT)

    def _billing_summary(self, project) -> str:
        """'Bills Studio Ltd · to Kim (kim@…), the project contact'."""
        import contact_roles
        if not contact_roles.enabled():
            return ""
        try:
            from invoice_manager.core.config import load_config
            from invoice_manager.core.registry import InvoiceRegistry
            from shared_project_db import ProjectDatabase
            registry = InvoiceRegistry(load_config().resolve_db_path())
            directory = contact_roles.Directory(registry, ProjectDatabase())
        except Exception as exc:
            return f"Contacts unavailable: {exc}"
        try:
            owner = contact_roles.Ref("project", project["id"])
            client = directory.company(owner)
            company = directory.details(client)
            person = directory.recipient(client, owner)
            if person is None:
                return f"Bills {company['legal_name']} \u00b7 nobody chosen to send it to yet (Contacts\u2026)"
            row = directory.get(person)
            role = ("the project contact" if directory.assigned(owner) == person else
                    "the billing default" if directory.assigned(client) == person else
                    "the only contact")
            who = row.get("display_name") or row.get("email") or f"#{person.key}"
            email = f" ({row['email']})" if row.get("email") and row.get("display_name") else ""
            return f"Bills {company['legal_name']} \u00b7 to {who}{email}, {role}"
        except Exception as exc:
            return f"Contacts unavailable: {exc}"
        finally:
            directory.db.close()

    def _discard_draft(self, project):
        from tkinter import messagebox
        import project_context
        if messagebox.askyesno("Discard draft", "Delete this project's saved invoice draft?\n"
                               "It has no invoice number, so nothing else changes.", parent=self):
            project_context.discard_draft(project.get("id"))
            self.refresh()
            self.tracker.refresh_progress()

    def _open_contacts(self):
        from ui_contact_roles import open_roles
        open_roles(self, project_id=self.project_id)

    def _open_file(self, path):
        if not open_path(path):
            raise FileNotFoundError(f"Not found: {path}")

    def _order(self, project):
        meta = project.get("metadata") or {}
        number = meta.get("woo_order_number")
        if not number:
            return
        frame = self._section("Order")
        row = self._row(frame)
        self._label(row, f"WooCommerce order #{number}", FG).pack(side=tk.LEFT)
        self._button(row, "Invoice", lambda: self._with_selected(self.tracker._open_invoice)).pack(side=tk.RIGHT)
        self._button(row, "Order details",
                     lambda: self._with_selected(self.tracker._open_order_details)).pack(side=tk.RIGHT, padx=(0, 6))

    def _with_selected(self, action):
        """Order actions work on the tracker's selected project."""
        self.tracker.focus_project(self.project_id)
        project = self.project()
        if project is not None:
            self.tracker.selected_project = project
            action()

    def _publishing(self, project):
        import shared_channels
        lines = []
        for key, spec in shared_channels.CHANNELS.items():
            try:
                if not shared_channels.feeds(key, project):
                    continue
                item = shared_channels.item_for(key, project)
            except Exception as exc:
                lines.append((spec, f"unavailable: {exc}", WARN))
                continue
            label = shared_channels.STATE_LABELS.get(item.state, item.state)
            colour = GOOD if item.state == shared_channels.LINKED else (
                WARN if item.state in (shared_channels.READY, shared_channels.BROKEN) else MUTED)
            lines.append((spec, f"{label} \u00b7 {item.summary()}", colour))
        if not lines:
            return
        frame = self._section("Publishing")
        for spec, text, colour in lines:
            row = self._row(frame)
            self._label(row, f"{spec.get('icon', '')} {spec['name']}", FG).pack(side=tk.LEFT)
            self._label(row, text, colour, ("Arial", 8)).pack(side=tk.RIGHT)

    def _folder(self, project):
        active, raw = self.tracker._project_paths(project)
        rows = [("Archive" if project.get("status") == "archived" else "On disk", raw)]
        if active and active != raw:
            rows.insert(0, ("Active", active))
        frame = self._section("Folder")
        for name, path in rows:
            row = self._row(frame)
            self._label(row, name, MUTED, width=8).pack(side=tk.LEFT, anchor="n")
            self._button(row, "Copy", lambda p=path: self._copy(p)).pack(side=tk.RIGHT, anchor="n", padx=(6, 0))
            label = self._label(row, path, ACCENT, wraplength=330, cursor="hand2")
            label.pack(side=tk.LEFT, anchor="n")
            label.bind("<Button-1>", lambda _e, p=path: self._run(lambda: self._open_folder(p)))

    def _open_folder(self, path):
        if not os.path.isdir(path):
            raise FileNotFoundError(f"Not found: {path}")
        self.tracker._open_in_file_manager(Path(path))

    def _copy(self, path):
        self.clipboard_clear()
        self.clipboard_append(path)
        self.tracker._update_status(f"Copied: {path}")

    def _notes(self, project):
        notes = self.tracker.project_note(project).strip()
        if not notes:
            return
        frame = self._section("Notes")
        shown = notes if len(notes) <= 1200 else notes[:1200] + "\u2026"
        self._label(frame, shown, FG, wraplength=460).pack(anchor="w")
