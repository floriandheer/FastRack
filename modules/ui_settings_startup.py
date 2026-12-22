"""
UI Settings Startup - the Startup Apps tab.
"""

import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, font

from ui_theme import COLORS
from shared_color_button import make_button
from shared_logging import get_logger

logger = get_logger("pipeline")


class StartupSettingsMixin:
    """Edits startup_apps.json, the launcher dependencies and the scheduled task."""

    # ============================================================
    # Startup Apps tab
    # ============================================================
    #
    # Editor for the data-driven launcher in tools/startup/StartupLauncher.ps1.
    # The sidecar JSON at %LOCALAPPDATA%\PipelineManager\startup_apps.json is
    # owned by modules/startup_apps_manager.py — this tab is the user-facing
    # surface. Saves go through sam.save_config() in _save(); the scheduled-
    # task install/uninstall buttons mutate Windows state immediately (not
    # tied to the Save button) because they're irreversible-ish operations
    # the user should opt into explicitly.

    _STARTUP_POSITIONS = ("maximize", "fullscreen", "minimized", "free")
    _STARTUP_DESKTOP_CHOICES = (1, 2, 3, 4, 5, 6)

    @staticmethod
    def _startup_make_toggle(parent, var, on_text="ON", off_text="OFF"):
        """Replacement for tk.Checkbutton — the default indicator reads
        poorly against the dark theme. This button flips between a vivid
        green (on) and muted grey (off) so state is obvious at a glance.
        Tracks the BooleanVar two-way so programmatic changes update the
        visual."""
        btn = make_button(
            parent,
            font=font.Font(family="Segoe UI", size=8, weight="bold"),
            relief=tk.FLAT, cursor="hand2", width=3, padx=4, pady=2,
            borderwidth=0, highlightthickness=0,
        )

        def render():
            if var.get():
                btn.config(text=on_text, bg="#22c55e", fg="white",
                           activebackground="#16a34a", activeforeground="white")
            else:
                btn.config(text=off_text, bg="#374151", fg="#d1d5db",
                           activebackground="#4b5563", activeforeground="white")

        def toggle():
            var.set(not var.get())

        btn.config(command=toggle)
        render()
        var.trace_add("write", lambda *_a: render())
        return btn

    @staticmethod
    def _startup_dim(color, strength=0.55):
        """Blend ``color`` toward the card background (strength = share of
        the original colour kept) for muted-but-still-coloured buttons."""
        def rgb(h):
            h = h.lstrip("#")
            return [int(h[i:i + 2], 16) for i in (0, 2, 4)]
        fg, bg = rgb(color), rgb(COLORS["bg_card"])
        return "#%02x%02x%02x" % tuple(
            round(f * strength + b * (1 - strength)) for f, b in zip(fg, bg)
        )

    def _startup_btn(self, parent, text, command, color=None, size=9):
        """Shared button look for this tab: dimmed colour that keeps its
        meaning (green/red task toggle, blue test, amber import), neutral
        grey for plain utilities."""
        base = color or COLORS["bg_hover"]
        return make_button(
            parent, text=text, command=command,
            bg=self._startup_dim(base), fg=COLORS["text_primary"],
            activebackground=self._startup_dim(base, 0.8),
            activeforeground=COLORS["text_primary"],
            font=font.Font(family="Segoe UI", size=size),
            relief=tk.FLAT, cursor="hand2", padx=12, pady=4,
        )

    # Pixel widths for the app-list columns (On, Label, Monitor, Desktop,
    # Position, Timeout, Order); column 7 stretches and holds the row buttons.
    _STARTUP_COLS = (46, 130, 68, 68, 108, 88, 48)

    def _startup_grid_columns(self, frame):
        for col, width in enumerate(self._STARTUP_COLS):
            frame.columnconfigure(col, minsize=width)
        frame.columnconfigure(len(self._STARTUP_COLS), weight=1)

    def _startup_build_timing_controls(self, parent):
        """Launcher-wide controls (StartupLauncher.ps1):
          - ``timing.min_window_wait_ms`` — how long the launcher keeps
            watching for an app's window before giving up on it. Windows
            are placed the moment they exist, so this is a bound, not a
            delay.
          - ``final_desktop`` — the desktop the launcher switches to once,
            before launching; apps are moved from there to their own
            desktop.
        The fixed "between desktops" / "before returning" sleeps this
        section used to edit no longer exist in the launcher.
        Both bind the same way per-row app vars do (trace_add -> write
        straight into self._startup_cfg) so the global Save button picks
        them up with no extra sync step."""
        timing = self._startup_cfg.setdefault("timing", {})
        parent.columnconfigure(1, weight=1)

        def _bind(var, store, key, minimum):
            def _cb(*_a):
                try:
                    store[key] = max(minimum, int(var.get()))
                except (ValueError, tk.TclError):
                    pass
            var.trace_add("write", _cb)

        def _row(r, title, hint, widget_factory, unit=None):
            tk.Label(
                parent, text=title, anchor="w",
                font=font.Font(family="Segoe UI", size=9),
                fg=COLORS["text_primary"], bg=COLORS["bg_card"],
            ).grid(row=r, column=0, sticky="w", padx=(0, 12), pady=3)
            ctl = tk.Frame(parent, bg=COLORS["bg_card"])
            ctl.grid(row=r, column=1, sticky="w", pady=3)
            widget_factory(ctl).pack(side=tk.LEFT)
            if unit:
                tk.Label(
                    ctl, text=unit,
                    font=font.Font(family="Segoe UI", size=9),
                    fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
                ).pack(side=tk.LEFT, padx=(4, 0))
            tk.Label(
                ctl, text=hint,
                font=font.Font(family="Segoe UI", size=8),
                fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
            ).pack(side=tk.LEFT, padx=(16, 0))

        self._startup_min_wait_var = tk.IntVar(
            value=int(timing.get("min_window_wait_ms", 30000))
        )
        _bind(self._startup_min_wait_var, self._startup_cfg["timing"],
              "min_window_wait_ms", 1000)
        _row(0, "Give up on a window after",
             "Apps are placed as soon as their window exists; this only "
             "bounds the wait",
             lambda p: ttk.Spinbox(
                 p, from_=1000, to=120000, increment=1000, width=8,
                 textvariable=self._startup_min_wait_var),
             unit="ms")

        self._startup_final_desktop_var = tk.IntVar(
            value=int(self._startup_cfg.get("final_desktop", 1))
        )
        _bind(self._startup_final_desktop_var, self._startup_cfg,
              "final_desktop", 1)
        _row(1, "Landing desktop",
             "Desktop you stay on while apps are sent to theirs",
             lambda p: ttk.Combobox(
                 p, textvariable=self._startup_final_desktop_var,
                 values=list(self._STARTUP_DESKTOP_CHOICES),
                 state="readonly", width=6))

        self._startup_display_watch_var = tk.IntVar(
            value=int(self._startup_cfg.get("display_watch_minutes", 45))
        )
        _bind(self._startup_display_watch_var, self._startup_cfg,
              "display_watch_minutes", 0)
        _row(2, "Wait for a display that is off",
             "Apps for it are moved over once it turns on (0 = off)",
             lambda p: ttk.Spinbox(
                 p, from_=0, to=55, increment=5, width=8,
                 textvariable=self._startup_display_watch_var),
             unit="min")

        self._startup_reopen_var = tk.BooleanVar(
            value=bool(self._startup_cfg.get("reopen_watch", True))
        )
        self._startup_reopen_var.trace_add(
            "write", lambda *_a: self._startup_cfg.__setitem__(
                "reopen_watch", bool(self._startup_reopen_var.get())))
        _row(3, "Put reopened apps back",
             "Close a startup app and open it again: its first window goes "
             "to its monitor + desktop",
             lambda p: self._startup_make_toggle(p, self._startup_reopen_var))

    def _build_startup_apps_tab(self, parent):
        try:
            import startup_apps_manager as sam  # noqa: WPS433
        except ImportError as e:
            tk.Label(
                parent,
                text=f"startup_apps_manager module not available:\n{e}",
                font=font.Font(family="Segoe UI", size=10),
                fg=COLORS["text_secondary"],
                bg=COLORS["bg_primary"],
                justify="left",
            ).pack(padx=20, pady=20, anchor="nw")
            return

        self._sam = sam
        self._startup_cfg = sam.load_config()
        self._startup_monitors = sam.detect_monitors()
        self._startup_row_vars = []  # parallel to cfg["apps"]
        # Filled in by the background workstation probe (see end of tab build).
        self._startup_workstation_choices = []

        # ----- Top: master toggle -----
        top = tk.Frame(parent, bg=COLORS["bg_primary"])
        top.pack(fill=tk.X, padx=20, pady=(10, 4))

        self._startup_enabled_var = tk.BooleanVar(
            value=bool(self._startup_cfg.get("enabled", False))
        )
        # Toggle button + plain label gives a clearer on/off signal than
        # a default Checkbutton's tiny indicator on a dark background.
        self._startup_make_toggle(top, self._startup_enabled_var).pack(side=tk.LEFT)
        tk.Label(
            top,
            text="  Enable startup app launcher  (read by the scheduled task on logon)",
            font=font.Font(family="Segoe UI", size=10, weight="bold"),
            fg=COLORS["text_primary"], bg=COLORS["bg_primary"],
        ).pack(side=tk.LEFT)

        _btn = self._startup_btn

        # Launcher-level actions sit on the master toggle row: they act
        # on the scheduled task / whole launcher, not on one app.
        self._startup_task_btn = _btn(top, "...", self._startup_toggle_task)
        _btn(top, "Test now", self._startup_test_now,
             COLORS["accent_dark"]).pack(side=tk.RIGHT)
        _btn(top, "Move to displays", self._startup_arrange_now).pack(
            side=tk.RIGHT, padx=(0, 6))
        self._startup_task_btn.pack(side=tk.RIGHT, padx=(0, 6))

        # ----- Window placement (wait bound + landing desktop) -----
        timing_frame = tk.LabelFrame(
            parent, text=" Window Placement ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"], bg=COLORS["bg_card"],
            padx=15, pady=8,
        )
        timing_frame.pack(fill=tk.X, padx=20, pady=(6, 4))
        self._startup_build_timing_controls(timing_frame)

        # ----- Dependencies panel -----
        # Compact view of what the launcher needs to work — kept in this
        # tab (not a separate Dependencies tab) because every dep here
        # exists solely to enable this feature. Packed with side=tk.BOTTOM
        # BEFORE the apps box so the apps list (which expands) eats the
        # slack above it instead of pushing this off-screen.
        self._startup_deps_frame = tk.LabelFrame(
            parent, text=" Dependencies ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"], bg=COLORS["bg_card"],
            padx=15, pady=8,
        )
        self._startup_deps_frame.pack(side=tk.BOTTOM, fill=tk.X, padx=20, pady=(4, 10))
        self._startup_render_deps()

        # ----- Apps box -----
        # One card for everything that concerns the app list: monitor info
        # and list-level actions on top, the scrollable list in the middle,
        # the add controls underneath.
        list_frame = tk.LabelFrame(
            parent, text=" Apps ",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"], bg=COLORS["bg_card"],
            padx=15, pady=8,
        )
        list_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=(6, 4))

        # Header: monitors (left) + list actions (right)
        apps_hdr = tk.Frame(list_frame, bg=COLORS["bg_card"])
        apps_hdr.pack(fill=tk.X, pady=(0, 6))

        if not self._startup_monitors:
            mon_text = "Monitors: detection unavailable"
        else:
            mon_text = "Monitors:  " + "   ".join(
                f"[{m['index']}] {m['width']}x{m['height']}"
                + (" primary" if m["primary"] else "")
                for m in self._startup_monitors
            )
        tk.Label(
            apps_hdr, text=mon_text,
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
            anchor="w",
        ).pack(side=tk.LEFT)
        self._startup_import_btn = _btn(
            apps_hdr, "Import legacy Startup folder",
            self._startup_import_legacy, COLORS["warning"])
        self._startup_import_btn.pack(side=tk.RIGHT)
        self._startup_attach_tooltip(
            self._startup_import_btn,
            "Import from your old Startup folder",
            "Scans the Desktop1, Desktop2, … subfolders of your legacy "
            "Startup folder and turns each shortcut into an app entry, "
            "using the folder number as its virtual desktop.\n\n"
            "You'll see a preview and choose to add or replace before "
            "anything changes.",
        )
        _btn(apps_hdr, "Refresh paths",
             self._startup_refresh_paths).pack(side=tk.RIGHT, padx=(0, 6))

        # Footer (packed before the list so the list expands above it)
        add_frame = tk.Frame(list_frame, bg=COLORS["bg_card"])
        add_frame.pack(side=tk.BOTTOM, fill=tk.X)
        tk.Frame(list_frame, height=1, bg=COLORS["border"]).pack(
            side=tk.BOTTOM, fill=tk.X, pady=(6, 8))

        list_body = tk.Frame(list_frame, bg=COLORS["bg_card"])
        list_body.pack(fill=tk.BOTH, expand=True)

        canvas = tk.Canvas(list_body, bg=COLORS["bg_card"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_body, orient="vertical", command=canvas.yview)
        self._startup_list_inner = tk.Frame(canvas, bg=COLORS["bg_card"])

        self._startup_list_inner.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        win_id = canvas.create_window((0, 0), window=self._startup_list_inner, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind("<Configure>", lambda e, wid=win_id: canvas.itemconfig(wid, width=e.width))


        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self._startup_choice_map = {}  # label -> workstation name

        tk.Label(
            add_frame, text="Add app:",
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
        ).pack(side=tk.LEFT)

        self._startup_add_combo = ttk.Combobox(
            add_frame, values=[], state="readonly", width=32,
        )
        self._startup_add_combo.set("Checking installed apps...")
        self._startup_add_combo.pack(side=tk.LEFT, padx=(8, 6))

        _btn(add_frame, "Add", self._startup_add_workstation).pack(side=tk.LEFT)

        tk.Label(
            add_frame, text="or",
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
        ).pack(side=tk.LEFT, padx=10)

        _btn(add_frame, "Browse for file...",
             self._startup_browse_custom).pack(side=tk.LEFT)

        # Initial render. The slow probes (workstation apps, scheduled task,
        # dependency check) finish in the background and fill their widgets in.
        self._startup_update_task_button()
        self._startup_render_list()
        self._request_ws_probe(self._startup_apply_ws_probe)

    def _startup_apply_ws_probe(self, rows):
        """Populate the 'Add app' picker once the workstation probe is done."""
        if rows is None:
            self._startup_add_combo.set("")
            return
        # Plain-text indicator (no icons): show the name as-is when the
        # app resolves to a launchable exe, append "(not installed)"
        # otherwise. One entry per catalog name.
        labels, seen = [], set()
        self._startup_choice_map = {}
        self._startup_workstation_choices = []
        for app, path, installed in rows:
            if app.name in seen:
                continue
            seen.add(app.name)
            self._startup_workstation_choices.append(
                {"name": app.name, "resolved_path": path, "installed": installed})
            label = app.name if path else f"{app.name}  (not installed)"
            labels.append(label)
            self._startup_choice_map[label] = app.name
        self._startup_add_combo.config(values=labels)
        self._startup_add_combo.set("")

    # ---------- Dependencies panel ----------

    def _startup_render_deps(self):
        """Re-run the dep check (in the background) and rebuild the panel.
        Called on tab build and from the Recheck button."""
        for child in self._startup_deps_frame.winfo_children():
            child.destroy()
        tk.Label(
            self._startup_deps_frame, text="Checking dependencies...",
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
        ).pack(anchor="w")
        self._startup_deps_gen = getattr(self, "_startup_deps_gen", 0) + 1
        gen = self._startup_deps_gen
        self._run_async(
            self._sam.check_dependencies,
            lambda deps, exc: self._startup_show_deps(gen, deps, exc))

    def _startup_show_deps(self, gen, deps, exc):
        if gen != self._startup_deps_gen:
            return  # a newer Recheck superseded this result
        for child in self._startup_deps_frame.winfo_children():
            child.destroy()
        if exc is not None:
            tk.Label(
                self._startup_deps_frame, text=f"Dependency check failed: {exc}",
                font=font.Font(family="Segoe UI", size=9),
                fg=COLORS["warning"], bg=COLORS["bg_card"],
            ).pack(anchor="w")
            return

        # Header with Recheck button on the right
        hdr = tk.Frame(self._startup_deps_frame, bg=COLORS["bg_card"])
        hdr.pack(fill=tk.X, pady=(0, 4))
        n_ok = sum(1 for d in deps if d["ok"])
        n_req_missing = sum(1 for d in deps if d["required"] and not d["ok"])
        summary = f"{n_ok}/{len(deps)} present"
        if n_req_missing:
            summary += f" — {n_req_missing} required missing"
        tk.Label(
            hdr, text=summary,
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["warning"] if n_req_missing else COLORS["text_secondary"],
            bg=COLORS["bg_card"],
        ).pack(side=tk.LEFT)
        self._startup_btn(
            hdr, "Recheck", self._startup_render_deps,
        ).pack(side=tk.RIGHT)

        for dep in deps:
            self._startup_build_dep_row(dep)

    def _startup_build_dep_row(self, dep):
        row = tk.Frame(self._startup_deps_frame, bg=COLORS["bg_card"])
        row.pack(fill=tk.X, pady=1)

        ok = dep["ok"]
        icon = "✓" if ok else ("!" if not dep["required"] else "✗")
        icon_color = (
            "#22c55e" if ok
            else ("#f59e0b" if not dep["required"] else "#ef4444")
        )

        # Install button on the right first so the detail label can fill
        # the remaining space and wrap cleanly.
        if dep.get("install_label") and dep.get("install_action") and not ok:
            self._startup_btn(
                row, dep["install_label"],
                lambda a=dep["install_action"]: self._startup_run_install(a),
            ).pack(side=tk.RIGHT, padx=(4, 0))
        elif dep.get("install_label") and dep.get("install_action") and ok:
            # Already installed but offer a Reinstall path (useful for the
            # VirtualDesktop module after a Windows update breaks it).
            make_button(
                row, text=dep["install_label"],
                command=lambda a=dep["install_action"]: self._startup_run_install(a),
                bg=COLORS["bg_card"], fg=COLORS["text_secondary"],
                font=font.Font(family="Segoe UI", size=9),
                relief=tk.FLAT, cursor="hand2", padx=10, pady=2,
            ).pack(side=tk.RIGHT, padx=(4, 0))

        tk.Label(
            row, text=icon, width=2,
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=icon_color, bg=COLORS["bg_card"],
        ).pack(side=tk.LEFT)

        name_text = dep["name"]
        if dep["required"] and not ok:
            name_text += "  (required)"
        tk.Label(
            row, text=name_text, width=28, anchor="w",
            font=font.Font(family="Segoe UI", size=10, weight="bold"),
            fg=COLORS["text_primary"], bg=COLORS["bg_card"],
        ).pack(side=tk.LEFT)

        tk.Label(
            row, text=dep.get("detail", ""),
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
            anchor="w", justify="left",
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))

    def _startup_run_install(self, action):
        ok, detail = self._sam.run_install_action(action)
        if ok:
            messagebox.showinfo(
                "Installer launched",
                detail + "\n\nClick Recheck once it's done to refresh the status.",
                parent=self.dialog,
            )
        else:
            messagebox.showerror("Could not launch installer", detail, parent=self.dialog)

    # ---------- Apps list rendering ----------

    def _startup_render_list(self):
        """Rebuild every row from the in-memory cfg. Called whenever the
        list changes (add/remove/reorder/import)."""
        for child in self._startup_list_inner.winfo_children():
            child.destroy()
        self._startup_row_vars = []

        apps = self._startup_cfg.get("apps", [])
        if not apps:
            tk.Label(
                self._startup_list_inner,
                text="No startup apps configured. Add one from the picker below, "
                     "or click Import to pull in existing shortcuts.",
                font=font.Font(family="Segoe UI", size=9, slant="italic"),
                fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
                wraplength=600, justify="left",
            ).pack(anchor="nw", padx=4, pady=8)
            return

        # Header row — shares _STARTUP_COLS with the rows so columns line up
        hdr = tk.Frame(self._startup_list_inner, bg=COLORS["bg_card"])
        hdr.pack(fill=tk.X, padx=2, pady=(0, 4))
        self._startup_grid_columns(hdr)
        for col, text in enumerate(
            ["On", "Label", "Monitor", "Desktop", "Position", "Timeout", "Order"]
        ):
            tk.Label(
                hdr, text=text, anchor="w",
                font=font.Font(family="Segoe UI", size=9, weight="bold"),
                fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
            ).grid(row=0, column=col, sticky="w")

        monitor_count = max(1, len(self._startup_monitors) or 1)
        monitor_choices = list(range(1, max(monitor_count, 1) + 1))

        for idx, app in enumerate(apps):
            self._startup_build_row(idx, app, monitor_choices)

    def _startup_build_row(self, idx, app, monitor_choices):
        row = tk.Frame(self._startup_list_inner, bg=COLORS["bg_card"])
        row.pack(fill=tk.X, padx=2, pady=1)

        enabled_var = tk.BooleanVar(value=bool(app.get("enabled", True)))
        monitor_var = tk.IntVar(value=int(app.get("monitor") or 1))
        desktop_var = tk.IntVar(value=int(app.get("virtual_desktop") or 1))
        position_var = tk.StringVar(value=str(app.get("position") or "maximize"))
        timeout_var = tk.IntVar(value=int(app.get("window_timeout_ms") or 5000))

        # Wire each var so changes flow into the cfg immediately. Saves
        # pick up the latest cfg in _save() with no extra wiring.
        def _bind(var, key, cast):
            def _cb(*_a, key=key, cast=cast, var=var, idx=idx):
                try:
                    self._startup_cfg["apps"][idx][key] = cast(var.get())
                except (ValueError, IndexError):
                    pass
            var.trace_add("write", _cb)
        _bind(enabled_var, "enabled", bool)
        _bind(monitor_var, "monitor", int)
        _bind(desktop_var, "virtual_desktop", int)
        _bind(position_var, "position", str)
        _bind(timeout_var, "window_timeout_ms", int)

        self._startup_row_vars.append({
            "enabled": enabled_var, "monitor": monitor_var,
            "desktop": desktop_var, "position": position_var,
            "timeout": timeout_var,
        })

        self._startup_grid_columns(row)
        self._startup_make_toggle(row, enabled_var).grid(row=0, column=0, sticky="w")

        label = app.get("label") or "(unnamed)"
        path = app.get("resolved_path") or app.get("custom_path") or ""
        path_ok = bool(path) and os.path.isfile(path)
        label_color = COLORS["text_primary"] if path_ok else "#f59e0b"  # amber when missing
        tooltip = path or "(unresolved path)"
        lbl = tk.Label(
            row, text=label, anchor="w",
            font=font.Font(family="Segoe UI", size=10),
            fg=label_color, bg=COLORS["bg_card"],
        )
        lbl.grid(row=0, column=1, sticky="w")
        # Lightweight "tooltip": click the label to print path to status — keep simple
        lbl.bind("<Button-1>", lambda e, p=tooltip: messagebox.showinfo("Path", p, parent=self.dialog))

        ttk.Combobox(
            row, textvariable=monitor_var, values=monitor_choices,
            state="readonly", width=4,
        ).grid(row=0, column=2, sticky="w")

        ttk.Combobox(
            row, textvariable=desktop_var, values=list(self._STARTUP_DESKTOP_CHOICES),
            state="readonly", width=4,
        ).grid(row=0, column=3, sticky="w")

        ttk.Combobox(
            row, textvariable=position_var, values=list(self._STARTUP_POSITIONS),
            state="readonly", width=10,
        ).grid(row=0, column=4, sticky="w")

        # How long the launcher waits for this app's window before giving
        # up on placing it — was a hardcoded 2500ms (browsers) / 5000ms
        # (everything else) guess by path pattern; now per-app, 5000ms
        # default for every app regardless of type.
        ttk.Spinbox(
            row, from_=500, to=30000, increment=500, width=7,
            textvariable=timeout_var,
        ).grid(row=0, column=5, sticky="w")

        # Order is implicit (list index within its desktop); show order
        # number for clarity but the buttons drive it.
        tk.Label(
            row, text=str(app.get("launch_order", 0)), anchor="w",
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
        ).grid(row=0, column=6, sticky="w")

        # Right-side action buttons
        actions = tk.Frame(row, bg=COLORS["bg_card"])
        actions.grid(row=0, column=7, sticky="e")
        for text, fg, cmd, size in (
            ("↑", COLORS["text_secondary"], lambda i=idx: self._startup_move(i, -1), 10),
            ("↓", COLORS["text_secondary"], lambda i=idx: self._startup_move(i, +1), 10),
            ("×", "#ef4444", lambda i=idx: self._startup_remove(i), 11),
        ):
            make_button(
                actions, text=text, command=cmd,
                bg=COLORS["bg_card"], fg=fg,
                activebackground=COLORS["bg_card"], activeforeground=fg,
                font=font.Font(family="Segoe UI", size=size,
                               weight="bold" if text == "×" else "normal"),
                relief=tk.FLAT, cursor="hand2", width=2, padx=0, pady=0,
            ).pack(side=tk.LEFT)

    # ---------- List mutations ----------

    def _startup_remove(self, idx):
        try:
            removed = self._startup_cfg["apps"].pop(idx)
        except IndexError:
            return
        self._startup_renumber_orders()
        self._startup_render_list()
        logger.info("Removed startup app: %s", removed.get("label"))

    def _startup_move(self, idx, delta):
        apps = self._startup_cfg.get("apps", [])
        new_idx = idx + delta
        if new_idx < 0 or new_idx >= len(apps):
            return
        apps[idx], apps[new_idx] = apps[new_idx], apps[idx]
        self._startup_renumber_orders()
        self._startup_render_list()

    def _startup_renumber_orders(self):
        """Renumber launch_order within each virtual_desktop based on
        list position. Keeps the JSON tidy + the launcher deterministic."""
        per_desktop_counter: dict = {}
        for app in self._startup_cfg.get("apps", []):
            vd = int(app.get("virtual_desktop") or 1)
            per_desktop_counter.setdefault(vd, 0)
            app["launch_order"] = per_desktop_counter[vd]
            per_desktop_counter[vd] += 1

    def _startup_add_workstation(self):
        label = self._startup_add_combo.get()
        if not label:
            return
        name = self._startup_choice_map.get(label)
        if not name:
            return
        sam = self._sam
        resolved = sam.resolve_workstation_app(name) or ""
        entry = sam.new_app_entry(
            label=name,
            source="workstation_app",
            workstation_name=name,
            resolved_path=resolved,
            monitor=1,
            virtual_desktop=1,
            position="maximize",
            launch_order=len(self._startup_cfg.get("apps", [])),
            enabled=True,
        )
        self._startup_cfg.setdefault("apps", []).append(entry)
        self._startup_renumber_orders()
        self._startup_render_list()
        self._startup_add_combo.set("")

    def _startup_browse_custom(self):
        path = filedialog.askopenfilename(
            parent=self.dialog,
            title="Pick an .exe, .lnk, .bat, or .url to launch at startup",
            filetypes=[
                ("Launchable", "*.exe *.lnk *.bat *.url *.cmd *.vbs"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return
        sam = self._sam
        label = os.path.splitext(os.path.basename(path))[0]
        if path.lower().endswith(".lnk"):
            target, args = sam.resolve_shortcut(path)
        else:
            target, args = path, ""
        entry = sam.new_app_entry(
            label=label,
            source="custom_path",
            custom_path=path,
            resolved_path=target,
            args=args,
            monitor=1,
            virtual_desktop=1,
            position="maximize",
            launch_order=len(self._startup_cfg.get("apps", [])),
            enabled=True,
        )
        self._startup_cfg.setdefault("apps", []).append(entry)
        self._startup_renumber_orders()
        self._startup_render_list()

    def _startup_attach_tooltip(self, widget, title, body, delay_ms=400):
        """Small dark info card that appears under ``widget`` after a short
        hover and disappears on leave/click."""
        state = {"job": None, "tip": None}

        def hide(_e=None):
            if state["job"]:
                widget.after_cancel(state["job"])
                state["job"] = None
            if state["tip"]:
                state["tip"].destroy()
                state["tip"] = None

        def show():
            state["job"] = None
            tip = tk.Toplevel(widget)
            tip.wm_overrideredirect(True)
            tip.attributes("-topmost", True)
            card = tk.Frame(
                tip, bg=COLORS["bg_primary"],
                highlightbackground=COLORS["border"], highlightthickness=1,
                padx=12, pady=10 if body else 5,
            )
            card.pack()
            tk.Label(
                card, text=title, anchor="w", justify="left",
                font=font.Font(family="Segoe UI", size=9, weight="bold"),
                fg=COLORS["text_primary"], bg=COLORS["bg_primary"],
            ).pack(anchor="w")
            if body:
                tk.Label(
                    card, text=body, anchor="w", justify="left", wraplength=340,
                    font=font.Font(family="Segoe UI", size=9),
                    fg=COLORS["text_secondary"], bg=COLORS["bg_primary"],
                ).pack(anchor="w", pady=(4, 0))
            tip.update_idletasks()
            # Right-align under the widget so it stays inside the dialog.
            x = widget.winfo_rootx() + widget.winfo_width() - tip.winfo_reqwidth()
            y = widget.winfo_rooty() + widget.winfo_height() + 6
            tip.wm_geometry(f"+{max(0, x)}+{y}")
            state["tip"] = tip

        def schedule(_e=None):
            hide()
            state["job"] = widget.after(delay_ms, show)

        widget.bind("<Enter>", schedule, add="+")
        widget.bind("<Leave>", hide, add="+")
        widget.bind("<ButtonPress>", hide, add="+")

    def _startup_import_legacy(self):
        sam = self._sam
        root = str(sam._legacy_startup_root())
        discovered = sam.find_importable_shortcuts()
        if not discovered:
            messagebox.showinfo(
                "Nothing to import",
                f"No shortcuts found to import.\n\n"
                f"Expected a folder layout like:\n"
                f"  {root}\\Desktop1\\MyApp.lnk\n"
                f"  {root}\\Desktop2\\Other.lnk\n\n"
                "Each DesktopN subfolder maps to virtual desktop N.",
                parent=self.dialog,
            )
            return
        choice = self._startup_import_dialog(root, discovered)
        if choice is None:
            return
        sam.import_existing_shortcuts(self._startup_cfg, replace=(choice == "replace"))
        self._startup_renumber_orders()
        self._startup_render_list()

    def _startup_import_dialog(self, root, discovered):
        """Explains what the import does, previews what was found per
        desktop, and offers Add / Replace / Cancel as labelled buttons
        (instead of a Yes/No/Cancel that needs reading the fine print).
        Returns "append", "replace" or None."""
        existing = len(self._startup_cfg.get("apps", []))
        result = {"value": None}

        dlg = tk.Toplevel(self.dialog)
        dlg.title("Import legacy Startup folder")
        dlg.configure(bg=COLORS["bg_primary"])
        dlg.transient(self.dialog)
        dlg.resizable(False, False)

        body = tk.Frame(dlg, bg=COLORS["bg_primary"], padx=20, pady=16)
        body.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            body, text="Import from your old Startup folder",
            font=font.Font(family="Segoe UI", size=11, weight="bold"),
            fg=COLORS["text_primary"], bg=COLORS["bg_primary"],
        ).pack(anchor="w")
        tk.Label(
            body, justify="left", anchor="w", wraplength=420,
            text=f"Found {len(discovered)} shortcut(s) in {root}. "
                 "Each DesktopN subfolder becomes virtual desktop N; "
                 "you can fine-tune monitor, position and timeout afterwards.",
            font=font.Font(family="Segoe UI", size=9),
            fg=COLORS["text_secondary"], bg=COLORS["bg_primary"],
        ).pack(anchor="w", pady=(4, 10))

        preview = tk.Frame(body, bg=COLORS["bg_card"], padx=12, pady=8)
        preview.pack(fill=tk.X)
        by_desktop: dict = {}
        for entry in discovered:
            by_desktop.setdefault(int(entry.get("virtual_desktop") or 1), []).append(
                entry.get("label") or "(unnamed)")
        for vd in sorted(by_desktop):
            row = tk.Frame(preview, bg=COLORS["bg_card"])
            row.pack(fill=tk.X, pady=1)
            tk.Label(
                row, text=f"Desktop {vd}", width=10, anchor="w",
                font=font.Font(family="Segoe UI", size=9, weight="bold"),
                fg=COLORS["text_primary"], bg=COLORS["bg_card"],
            ).pack(side=tk.LEFT, anchor="n")
            tk.Label(
                row, text=", ".join(by_desktop[vd]), anchor="w",
                justify="left", wraplength=320,
                font=font.Font(family="Segoe UI", size=9),
                fg=COLORS["text_secondary"], bg=COLORS["bg_card"],
            ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        def finish(value):
            result["value"] = value
            dlg.destroy()

        btns = tk.Frame(body, bg=COLORS["bg_primary"])
        btns.pack(fill=tk.X, pady=(14, 0))
        self._startup_btn(
            btns, "Cancel", lambda: finish(None),
        ).pack(side=tk.RIGHT)
        self._startup_btn(
            btns, f"Replace current list ({existing})" if existing else "Replace current list",
            lambda: finish("replace"), COLORS["error"],
        ).pack(side=tk.RIGHT, padx=(0, 6))
        self._startup_btn(
            btns, "Add to current list", lambda: finish("append"),
            COLORS["accent_dark"],
        ).pack(side=tk.RIGHT, padx=(0, 6))

        dlg.protocol("WM_DELETE_WINDOW", lambda: finish(None))
        dlg.update_idletasks()
        x = self.dialog.winfo_rootx() + (self.dialog.winfo_width() - dlg.winfo_reqwidth()) // 2
        y = self.dialog.winfo_rooty() + (self.dialog.winfo_height() - dlg.winfo_reqheight()) // 3
        dlg.geometry(f"+{max(0, x)}+{max(0, y)}")
        dlg.grab_set()
        dlg.focus_set()
        self.dialog.wait_window(dlg)
        return result["value"]

    def _startup_refresh_paths(self):
        """Re-resolve every entry's resolved_path. Useful after installing
        an app or moving a custom file."""
        self._sam.refresh_resolved_paths(self._startup_cfg)
        self._startup_render_list()

    # ---------- Scheduled task ----------

    def _startup_update_task_button(self):
        """Show 'Checking...' now; the Task Scheduler query (a PowerShell
        launch) runs in the background and sets the real label."""
        self._startup_task_btn.config(text="Checking scheduled task...")
        self._run_async(self._sam.is_task_installed, self._startup_apply_task_state)

    def _startup_apply_task_state(self, installed, exc):
        if exc is not None:
            self._startup_task_btn.config(text="Scheduled task: check failed")
            return
        # Green = safe/constructive (nothing installed yet); red = this
        # click removes the logon automation. Both dimmed to sit quietly.
        if installed:
            text, color = "Uninstall scheduled task", COLORS["error"]
        else:
            text, color = "Install scheduled task", COLORS["success"]
        self._startup_task_btn.config(
            text=text, bg=self._startup_dim(color),
            activebackground=self._startup_dim(color, 0.75),
        )

    def _startup_toggle_task(self):
        sam = self._sam
        if sam.is_task_installed():
            if not messagebox.askyesno(
                "Uninstall scheduled task?",
                "This removes the FastRack_StartupLauncher entry from Task Scheduler.\n"
                "The launcher will no longer run automatically on logon.\n\n"
                "Continue?",
                parent=self.dialog,
            ):
                return
            ok, detail = sam.uninstall_scheduled_task()
        else:
            # Make sure the launcher is deployed before we register a task
            # that points at it.
            deploy_ok, deploy_detail = sam.deploy_launcher_script()
            if not deploy_ok:
                messagebox.showerror(
                    "Could not deploy launcher",
                    f"Cannot install scheduled task because the launcher "
                    f"could not be copied to your AppData folder:\n\n{deploy_detail}",
                    parent=self.dialog,
                )
                return
            ok, detail = sam.install_scheduled_task()
        if ok:
            messagebox.showinfo("Done", detail, parent=self.dialog)
        else:
            messagebox.showerror("Scheduled task error", detail, parent=self.dialog)
        self._startup_update_task_button()

    def _startup_test_now(self):
        """Save current settings first, then invoke the launcher in a
        visible console so the user can watch."""
        sam = self._sam
        self._startup_cfg["enabled"] = bool(self._startup_enabled_var.get())
        try:
            sam.save_config(self._startup_cfg)
        except OSError as e:
            messagebox.showerror("Save failed", str(e), parent=self.dialog)
            return
        ok, detail = sam.run_launcher_now()
        if not ok:
            messagebox.showerror("Could not run launcher", detail, parent=self.dialog)

    def _startup_arrange_now(self):
        """Save, then move the already-open startup apps to their
        configured monitor/desktop (for a display that was off at logon).
        Nothing is launched."""
        sam = self._sam
        self._startup_cfg["enabled"] = bool(self._startup_enabled_var.get())
        try:
            sam.save_config(self._startup_cfg)
        except OSError as e:
            messagebox.showerror("Save failed", str(e), parent=self.dialog)
            return
        ok, detail = sam.arrange_windows_now()
        if not ok:
            messagebox.showerror("Could not move apps", detail, parent=self.dialog)
