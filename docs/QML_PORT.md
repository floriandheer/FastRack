# QML hub: port plan and progress

Working file for the `qml-hub` branch. Reread it before continuing. Tick an item only after its check passed.

## Decisions
- Entry point `fastrack_hub_qml.py`; code in `modules/qml_hub/` (Python controllers + `qml/`). `fastrack_hub.py` stays the default.
- Runs from `.venv-qml` (made with `--system-site-packages`), so `sys.executable` can also run the Tk tools. Nothing is
  installed into the system Python.
- Reuse FastRack's own logic (`project_*`, `ui_script_runner`, static helpers of `ProjectTrackerApp`). Importing a Tk module is
  fine; creating a Tk root in the hub process is not, and neither is calling `messagebox`.
- `runtime.py` replaces the functions of `tkinter.messagebox/simpledialog/filedialog` with QML popups and gives a `Loop` with
  Tk's `after/after_cancel`. So controllers borrow methods straight from the Tk classes (`ProjectTrackerApp.__dict__[...]`,
  `GenericFolderStructureCreator` with headless vars) instead of reimplementing them. Prefer this for every area.
- Questions to the user go through `Dialogs.ask()` (QML popup + nested event loop), so confirm callbacks stay synchronous.
- Complete at every stage: a screen that isn't rebuilt yet opens its Tk window in its own process (marked BRIDGE below).
- Same files as the Tk hub (`config.json`, `tracker_settings.json`, project store). `--copy` runs on a throwaway copy.
- Unclear behaviour: match the Tk hub and note it under "Notes".

## Safety while building
Tests and checks run only on a temporary profile (`FASTRACK_APPDATA`) and temporary folders. No real invoices, WooCommerce,
mail, publishing, git push. Never move, rename or archive a real project folder.

## Checklist
Ticked = built and covered by `tests/test_qml_hub.py` or a driven run on a copy of the profile.

Shell
- [x] sidebar, scopes, status filters, last category restored
- [ ] Shift+click multi-select, driven by mouse
- [ ] header buttons, status log, hints, F1/F5/F11/Ctrl+L/Ctrl+,
- [x] tools: run and console run, gear (Shift+Enter)
- [ ] out/in mode switch, category settings button
- [x] folder sync
- [ ] profile backup, always on bottom, reopen watch, start fullscreen (written, not checked)
- [x] keyboard: WASD panels, arrows, Enter, scopes, search, Ctrl+N, Esc
Projects
- [x] search, filters, creation (Visual, Photo; Physical rules), rename, archive, restore, promote, star, step ticking
- [ ] multi-select, sorting, deck, record / print / invoice windows (BRIDGE: `bridge.py`), category note log
Overview
- [x] board, category filter, show in category
- [ ] archive and next step from the board
Sandbox
- [x] tree + grid, filter, tags, notes, versions
Data
- [x] map, places, datasets, list editors, forms by keyboard
Settings
- [ ] BRIDGE: the Tk Settings window in its own process (`bridge.py settings`); the hub rereads everything when it closes
Business
- [ ] BRIDGE for now: `PipelineScript_Business_InvoiceManager.py` in its own window. Next: native sections (see Notes)
Finish
- [ ] launcher `FastRack QML.bat`, bench on the real hub, full suite with system Python, README/CHANGELOG/SHORTCUTS mention

## Notes
- Run the tests: `.venv-qml/Scripts/python -X utf8 -m pytest tests/test_qml_hub.py -q --no-header` (18 pass, ~9 s; skipped without PySide6).
- Controllers: `runtime.py` (Loop, Dialogs, Var, RowsModel), `forms.py` (Forms.ask(spec) + FormDialog.qml), `tracker.py`,
  `overview.py`, `creation.py`, `sandbox.py`, `datamap.py`, `hub.py`. QML pages expose `move/activate/search/refresh/side`.
- Pages load by `hub.view` in Main.qml's `extra` Loader (Business, Sandbox, Data).
- Differences from Tk, on purpose: a renamed project stays selected; the photo card import shows its progress on the status line.
- Business port: `AppState()` (invoice_manager/state.py) is nearly Tk-free (only needs `root.after`, which `Loop` has). Sections are
  in `invoice_manager/sections/*.py`; borrow their methods as in tracker.py. Never start the WooCommerce monitor in tests
  (`live=False`); outgoing/compose must keep the Tk rules for numbering, debug mode, finalising and filing.
