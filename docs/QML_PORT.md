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
- The tools (`PipelineScript_*.py`) are Tk scripts, unchanged, and look like this hub when it starts them: `tool.py` runs the
  script in its own process with `tkqt.py` in place of tkinter, `toolhost.py` is what the hub's window is for `tkqt` there, and
  `tones.py` turns the colours a tool picked itself (flat blue bars, white fields, black text) into the hub's. The bar with a
  tool's name, group boxes and status bars get the hub's shape in `tkqt.py`; everything only for tools is behind `_tool is not None`.
  `shared_tool_command.tool_command()` makes the command line for all places that start a tool. It only adds `tool.py` when
  `FASTRACK_UI=qml` is set, which `fastrack_hub_qml.py` does and what it starts inherits. From the Tk hub they stay Tk windows.
- Every pop-out is a real window with Windows' title bar (`TkWindow.qml`, `Deck.qml`); a question asked by one shows over it
  (`QuestionWindow.qml`), the hub's own questions stay inside the hub.
- The hub starts maximized with a title bar. F11 is fullscreen and is remembered (`qml_fullscreen`); "Start in fullscreen" and
  "stick to background" in Settings only apply to the Tk hub. An F11 posted by the Startup Apps watcher is ignored.
- Only the print preview is still a Tk window, in its own process (`bridge.py`).
- Light mode: the button in the header, remembered as `qml_light`. Every colour of the pages is in `Theme.qml`, once per mode; don't
  write one anywhere else. Colours from Python (categories, the windows on `tkqt.py`) are always the dark ones, and QML converts
  them where it draws them: `Theme.surface` (backgrounds), `ink` (text), `tint` (icons), `over` (text on a background from Python).
  The tools read the mode from `config.json` and follow a switch while they are open. The Tk hub and the print preview stay dark.
- Same files as the Tk hub (`config.json`, `tracker_settings.json`, project store). `--copy` runs on a throwaway copy.
- The project browser has one layout for every category (not Overview and Sandbox): `cards.py` says what a project shows,
  `ProjectCard.qml` draws it in the grid and `ProjectRow.qml` in the timeline, both under a heading per year or client. A
  category only differs in its icons, names and colour, which are in `pipeline_categories.py` (each Physical kind has its own).
- Overview and Sandbox are side by side at the top of the sidebar, above the sections, because they are about every category
  (`ON_TOP` in `hub.py`). Settings > Pipeline can rename, recolour or remove them; their place and button style there only
  show in the Tk hub. The logo is only a logo. All tiles are equally low, so the tools are in view without scrolling; a banner
  still takes a whole row.
- A category's folder, notes and settings are buttons beside the title of its page (`Places.qml`), on every page that has them.
- There is one Selected Project panel (`DetailsPanel.qml`), also for the Overview. The tracker has the one selected project:
  `Tracker.show_alone` selects one that needn't be in the list, and `Tracker.listing` is False while the list isn't in front, so
  the Overview doesn't change where you were in a category. Only the next thing to do is green. The project's paths (Active, On
  disk) are in its full record: the panel only has Open folder.
- Names: "Full record" (the record window), "Details document" (the project's own file), "Pop out" (`Deck.qml`), "Add to Web
  notes". The bar in Business still says "Project record": it is shared with the Tk hub.
- After "Show in its category" (or Business' button) there is a way back beside the title, and on Backspace (`Hub.goBack`),
  until you go to another category yourself.
- The bar at the bottom names the keys that do something on the page in front (`keysHere` in `Main.qml`). Logs folder is there
  too. Exit only shows in fullscreen, where the window has no X.
- The Overview has the same filter strip as the projects, with what is on the board behind the button next to it.
- Overview always opens on All projects; the filter is not saved here (the Tk hub saves its own). A project there has the icon
  and colour of its card in its own category.
- The filters over the projects (`Segments.qml`) all work the same, by mouse and by key: one choice each, All last, blue only
  when it narrows the list. So no Shift+click and no two statuses at once, unlike the Tk hub; two saved there open as All.
  Their keys (1 to 7 and `) only work where the filters show.
- The Tools list leaves out the tools that need a project (`"context": "project"`), like the Tk hub: they are in the Selected
  Project panel. So Photo and Physical have none.
- The timeline makes its lines smaller than the size slider says when there is no room, then shows the kind as an icon only, then
  only the names.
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
- [x] Overview and Sandbox on top, by mouse and keyboard; starting on the Overview
- [x] sidebar, scopes, status filters, last category restored, Shift+click multi-select by mouse
- [x] F1, Ctrl+L, Ctrl+, · tools (run, console run, gear) · out/in mode switch · Photo settings
- [x] folder sync, also when it starts with background work on; backup and reopen watch are started (stubbed in the test)
- [x] title bars, minimize/maximize/close, F11, closing with other windows open
- [x] light and dark mode, switched while windows are open
- [x] keyboard: WASD panels, arrows, Enter, scopes, search, Ctrl+N, Esc
Projects
- [x] cards, timeline and photo covers in one layout, arrow keys over lines of different length
- [x] search, filters, sorting, multi-select, creation (Visual, Photo; Physical rules), rename, archive, restore, promote,
      star, step ticking, category note log, deck window, record, print preview
Overview
- [x] board, category filter, show in category and back, archive and next step from the board, the shared project panel
Sandbox
- [x] tree + grid, filter, tags, notes, versions
Data
- [x] map, places, datasets, list editors, forms by keyboard
Settings
- [x] all seven tabs, Save (to temporary files)
Business
- [x] all sections by keyboard, Outgoing list, search and PDF opening, void, delete only the last number, line items and totals,
      customer lookup, line-item and client-contacts windows; one made-up invoice generated as PDF and filed
Tools
- [x] every tool with a window opens in light and dark mode without QML warnings or cut-off buttons; what the others ask
- [x] their own settings windows, ticking rows, keys, worker threads that write or ask, one-click runs without a window
- [x] on the real screen: Traktor Music Sync, Print Notes, Display Profiles with Identify on two monitors
Finish
- [x] launcher (started with `--copy`), README, full suite with system Python, timings on a locked screen

Not checked yet
- [ ] a real start on the real profile with background work on (sync, backup, WooCommerce monitor)
- [ ] anything that talks to WooCommerce, mail or the portfolio; debug mode; filing incoming documents; year/company filter
- [ ] real printing (the preview opens; nothing was printed)
- [ ] the tools' real work from here (syncing, backups, publishing, installing): only Traktor Music Sync ran, on made-up music
- [ ] first-time setup in `FastRack QML.bat` (it makes `.venv-qml`)
- [ ] at merge: raise the version and add the changelog entry together (`tests/test_version.py`)
- [ ] timings and resizing on an unlocked screen: `prototypes/qml_hub/bench_hub.py`

## Notes
- The tests must be started from `tests/`: its `conftest.py` puts them on a temporary profile. A test file kept anywhere else would
  run on the real one, so the `env` fixture refuses to start without it.
- Run the tests, one file at a time (they need the keyboard focus): `.venv-qml/Scripts/python -X utf8 -m pytest tests/test_qml_hub.py`,
  then `test_qml_hub_more.py`, `test_qml_windows.py` and `test_qml_projects.py` (80 tests, ~45 s; skipped without PySide6). With
  `QT_QPA_PLATFORM=offscreen` and `QT_QPA_FONTDIR=C:/Windows/Fonts` they need no focus and can run at the same time (~15 s); then
  `test_closing_the_hub_closes_what_is_open` fails, because offscreen windows can't be raised, and so do `test_list_in_a_small_window`,
  `test_log_fills_and_unfolds` and `test_plus_button_starts_a_project`, on font warnings: run those four on the screen.
- `test_qml_tools.py` needs no screen and can run next to the others (73 tests, ~15 s). It starts every `PipelineScript_*.py` by
  itself, so a new tool is covered without a new test, through `qml_tool_driver.py`: a temporary profile and home folder, and no
  writing elsewhere, no programs, no network. Add what a tool does as a test with `@steps`. `FASTRACK_SHOTS=<empty folder>` keeps
  a picture of every tool in both modes.
- A tool with a new Tk widget or option: `tkqt.py` raises on a method it lacks, and the test shows it.
- Controllers: `runtime.py` (Loop, Dialogs, Var, RowsModel), `forms.py` (Forms.ask(spec) + FormDialog.qml), `tracker.py`,
  `overview.py`, `creation.py`, `sandbox.py`, `datamap.py`, `hub.py`. QML pages expose `move/activate/search/refresh/side`.
- The grid and the timeline are ListViews of lines, each with its own model; `tracker._draw` fills the one that shows and empties
  the other. Keep their `model` fixed: given another one, a view that reuses its items brings old lines back unchanged.
- Pages load by `hub.view` in Main.qml's `extra` Loader (Business, Sandbox, Data).
- Differences from Tk, on purpose: a renamed project stays selected; the photo card import shows its progress on the status line.
- `tkqt.load(name)` imports a window module with the stand-ins; `WINDOWS` lists which. `test_layout_matches_tk` compares its
  pack/grid with real Tk. Never start the WooCommerce monitor in tests (`live=False`).
- A dialog that waits runs a nested event loop: tests act on it from timers (`during()` in `test_qml_windows.py`).
