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
- Business, Settings, the project record and the project invoice are FastRack's own window code, unchanged, run on
  `tkqt.py`: a stand-in for tkinter where every widget is a Qt Quick item. A change to those windows shows up in both hubs.
  A widget option `tkqt` lacks raises or is ignored there, so look at both hubs after changing one of these windows.
- Every pop-out is a real window with Windows' title bar (`TkWindow.qml`, `Deck.qml`); a question asked by one shows over it
  (`QuestionWindow.qml`), the hub's own questions stay inside the hub.
- The hub starts maximized with a title bar. F11 is fullscreen and is remembered (`qml_fullscreen`); "Start in fullscreen" and
  "stick to background" in Settings only apply to the Tk hub. An F11 posted by the Startup Apps watcher is ignored.
- Only the print preview is still a Tk window, in its own process (`bridge.py`).
- Same files as the Tk hub (`config.json`, `tracker_settings.json`, project store). `--copy` runs on a throwaway copy.
- The project browser has one layout for every category (not Overview and Sandbox): `cards.py` says what a project shows,
  `ProjectCard.qml` draws it in the grid and `ProjectRow.qml` in the timeline, both under a heading per year or client. A
  category only differs in its icons, names and colour, which are in `pipeline_categories.py` (each Physical kind has its own).
- Photo on its own shows covers: the same card with its picture on top. `covers.py` picks one by itself, exports first, and keeps
  a small copy in the profile's `covers` folder (not in the profile backup). It never opens a photo that is only in the cloud.
- The size of the cards is `card_width`; the Tk hub's squares keep `grid_scale`.
- Unclear behaviour: match the Tk hub and note it under "Notes".

## Safety while building
Tests and checks run only on a temporary profile (`FASTRACK_APPDATA`) and temporary folders. No real invoices, WooCommerce,
mail, publishing, git push. Never move, rename or archive a real project folder.

## Checklist
Ticked = built and covered by `tests/test_qml_*.py` or a driven run on a copy of the profile.

Shell
- [x] sidebar, scopes, status filters, last category restored, Shift+click multi-select by mouse
- [x] F1, Ctrl+L, Ctrl+, · tools (run, console run, gear) · out/in mode switch · Photo settings
- [x] folder sync, also when it starts with background work on; backup and reopen watch are started (stubbed in the test)
- [x] title bars, minimize/maximize/close, F11, closing with other windows open
- [x] keyboard: WASD panels, arrows, Enter, scopes, search, Ctrl+N, Esc
Projects
- [x] cards, timeline and photo covers in one layout, arrow keys over lines of different length
- [x] search, filters, sorting, multi-select, creation (Visual, Photo; Physical rules), rename, archive, restore, promote,
      star, step ticking, category note log, deck window, record, print preview
Overview
- [x] board, category filter, show in category, archive and next step from the board
Sandbox
- [x] tree + grid, filter, tags, notes, versions
Data
- [x] map, places, datasets, list editors, forms by keyboard
Settings
- [x] all seven tabs, Save (to temporary files)
Business
- [x] all sections by keyboard, Outgoing list, search and PDF opening, void, delete only the last number, line items and totals,
      customer lookup, line-item and client-contacts windows; one made-up invoice generated as PDF and filed
Finish
- [x] launcher (started with `--copy`), README, full suite with system Python, timings on a locked screen

Not checked yet
- [ ] a real start on the real profile with background work on (sync, backup, WooCommerce monitor)
- [ ] anything that talks to WooCommerce, mail or the portfolio; debug mode; filing incoming documents; year/company filter
- [ ] real printing (the preview opens; nothing was printed)
- [ ] first-time setup in `FastRack QML.bat` (it makes `.venv-qml`)
- [ ] at merge: raise the version and add the changelog entry together (`tests/test_version.py`)
- [ ] timings and resizing on an unlocked screen: `prototypes/qml_hub/bench_hub.py`

## Notes
- Run the tests, one file at a time (they need the keyboard focus): `.venv-qml/Scripts/python -X utf8 -m pytest tests/test_qml_hub.py`,
  then `test_qml_hub_more.py`, `test_qml_windows.py` and `test_qml_projects.py` (61 tests, ~35 s; skipped without PySide6).
- Controllers: `runtime.py` (Loop, Dialogs, Var, RowsModel), `forms.py` (Forms.ask(spec) + FormDialog.qml), `tracker.py`,
  `overview.py`, `creation.py`, `sandbox.py`, `datamap.py`, `hub.py`. QML pages expose `move/activate/search/refresh/side`.
- The grid and the timeline are ListViews of lines, each with its own model; `tracker._draw` fills the one that shows and empties
  the other. Keep their `model` fixed: given another one, a view that reuses its items brings old lines back unchanged.
- Pages load by `hub.view` in Main.qml's `extra` Loader (Business, Sandbox, Data).
- Differences from Tk, on purpose: a renamed project stays selected; the photo card import shows its progress on the status line.
- `tkqt.load(name)` imports a window module with the stand-ins; `WINDOWS` lists which. `test_layout_matches_tk` compares its
  pack/grid with real Tk. Never start the WooCommerce monitor in tests (`live=False`).
- A dialog that waits runs a nested event loop: tests act on it from timers (`during()` in `test_qml_windows.py`).
