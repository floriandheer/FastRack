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
Shell
- [ ] sidebar (multi-select with Shift+click), scopes, status filters, last category restored
- [ ] header buttons, status log, hints, F1/F5/F11/Ctrl+L/Ctrl+,
- [ ] tools: run, console run (direct run), gear opens window, URL, out/in mode switch, folder/notes/category settings buttons
- [ ] folder sync at start and on window activation; profile backup; always on bottom; reopen watch
- [ ] keyboard: WASD panels, arrows, Enter / Shift+Enter, all of SHORTCUTS.md
Projects
- [ ] grid/list, size sliders, sorting, multi-select, Physical type pills, search, remembered project
- [ ] details: facts, paths, website, notes, documents, workflow steps (run/tick), project actions
- [ ] open folder, rename, archive, restore, promote, star, deck, record, invoice, category note log
- [ ] new project (all categories)
Overview
- [ ] board, automatic rules, filters, star, archive, run/tick next step, folder rescan
Sandbox
- [ ] tree + grid, filter, tags, notes, versions, version up, context menu
Data
- [ ] data map, details, editors, launch apps
Settings
- [ ] all tabs
Business
- [ ] dashboard, outgoing, incoming, orders, contacts, compose, settings
Finish
- [ ] tests/test_qml_hub.py, full suite, screenshots, benchmark, docs

## Notes
