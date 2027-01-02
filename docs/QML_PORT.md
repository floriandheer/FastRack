# QML hub: port plan and progress

Working file for the new hub: the `qml-hub` branch, in `main` since version 0.8.0. Reread it before continuing. Tick an item only after its check passed.
How everything has to look and work is in [UI.md](UI.md).

## Decisions
- Entry point `fastrack_hub.py`; code in `modules/qml_hub/` (Python controllers + `qml/`). The taskbar icon, Startup Apps and
  `Fastrack.app` start it. The tkinter hub from before (`fastrack_hub_tk.py`, `fastrack_project_explorer.py`) was removed in 0.12.0,
  once this one ran on Windows and on the Mac. What its windows looked like is in git, before that version.
- Runs from `.venv-qml` (made with `--system-site-packages`), so `sys.executable` can also run the Tk tools. Nothing is
  installed into the system Python.
- Reuse FastRack's own logic (`project_*`, `ui_script_runner`). What it does with them is in files without
  widgets: `project_commands.py`, `hub_commands.py`, `data_map_commands.py` and `sandbox_listing.py`. Never create a Tk root in the hub process, and never call
  the real `messagebox`.
- `runtime.py` replaces the functions of `tkinter.messagebox/simpledialog/filedialog` with QML popups and gives a `Loop` with
  Tk's `after/after_cancel`. So controllers inherit the shared commands (`class Tracker(ProjectCommands, QObject)`) and use
  `GenericFolderStructureCreator` with headless vars, instead of reimplementing them. Prefer this for every area.
- Questions to the user go through `Dialogs.ask()` (QML popup + nested event loop), so confirm callbacks stay synchronous.
- Business, the project record, the project invoice and the print preview are FastRack's own window code, unchanged, run on
  `tkqt.py`: a stand-in for tkinter where every widget is a Qt Quick item.
  A widget option `tkqt` lacks raises or is ignored there, so look at the result after changing one of these windows.
- The tools (`PipelineScript_*.py`) are Tk scripts, unchanged, and look like this hub when it starts them: `tool.py` runs the
  script in its own process with `tkqt.py` in place of tkinter, `toolhost.py` is what the hub's window is for `tkqt` there, and
  `tones.py` turns the colours a tool picked itself (flat blue bars, white fields, black text) into the hub's. The bar with a
  tool's name, group boxes and status bars get the hub's shape in `tkqt.py`; everything only for tools is behind `_tool is not None`.
  `shared_tool_command.tool_command()` makes the command line for all places that start a tool. It only adds `tool.py` when
  `FASTRACK_UI=qml` is set, which `fastrack_hub.py` does and what it starts inherits. Without it they are Tk windows.
- Every pop-out is a real window with Windows' title bar (`TkWindow.qml`, `Deck.qml`); a question asked by one shows over it
  (`QuestionWindow.qml`), the hub's own questions stay inside the hub.
- The hub starts maximized with a title bar. F11 is fullscreen and is remembered (`qml_fullscreen`). An F11 posted by the Startup Apps watcher is ignored.
- In fullscreen a click doesn't bring the hub in front of other windows; Alt+Tab, the taskbar and F11 do (`behind.py`, only on
  Windows, a checkbox in Settings > General). As long as another program's window is over it, Windows shows the taskbar there.
- Business can have a window of its own: "Pop out" beside its title, or Ctrl+D, moves the one Invoice Manager to `BusinessWindow.qml`
  and back, with whatever is being typed in it. Its place is remembered (`business_window`). What is opened from a window with
  `isPage` belongs to that window and opens on its screen (`_host` in `tkqt.py`).
- Light mode: in Settings > General and in Ctrl+K, remembered as `qml_light`. Every colour of the pages is in `Theme.qml`, once per mode; don't
  write one anywhere else. Colours from Python (categories, the windows on `tkqt.py`) are always the dark ones, and QML converts
  them where it draws them: `Theme.surface` (backgrounds), `ink` (text), `tint` (icons), `over` (text on a background from Python).
  The tools read the mode from `config.json` and follow a switch while they are open.
- It keeps its things in `config.json`, `tracker_settings.json` and the project store. `--copy` runs on a throwaway copy.
- The project browser has one layout for every category (not Overview and Sandbox): `cards.py` says what a project shows,
  `ProjectCard.qml` draws it in the grid and `ProjectRow.qml` in the timeline, both under a heading per year or client. A
  category only differs in its icons, names and colour, which are in `pipeline_categories.py` (each Physical kind has its own).
- A quick project (`quick_projects.py`) is a folder right in `_Sandbox` with a date in front of its name; nothing else is stored about it. What the
  list says about one is read on a thread (`Sandbox._look`). A project with the Sandbox box ticked in its form is something else: that is a
  real project, in the `_Sandbox` folder of its category. The page shows both: `hub._sandboxes` lists the general sandbox and those of the
  categories, `hub._pick` chooses which one opens. In a category's sandbox a name without `_` after the date is a quick project, and the
  importer leaves it alone (`quick_projects.has_only_a_name`).
- Every place is on one strip at the left (`Sidebar.qml`): the Overview and the Sandbox first (`ON_TOP` in `hub.py`), then the categories, Business
  and the Data Manager last (`LISTED` in `place_list.py`), wherever Settings > Sidebar has these four. In a low window the strip shows only icons.
- Beside the strip is one list with what belongs to the place you are in: the tools of a category (`Hub.tools`), or the pages and tools of
  Business and the Data Manager (`place_list.py`). Those two are made the same way: the pages, then the tools; their own first page (the dashboard in the code) is titled *Business* or *Data* and has no row. A headed
  group of tools (`tools_header`: Channels, Inventory) is one row that folds open. A place without either says so there: only you
  fold the list, a change of place never does. The list and the panel on the right are islands of the same kind (`FoldStrip.qml`, `Theme.gap`, `Theme.round`). No animation when it folds: that would lay out the project grid again at every step. Q and the narrow strip between the two, with its arrow, fold the list (`sidebar_folded`), never the strip.
- The Data Manager opens with all at a glance (`DataGlance.qml`, fed by `DataMap.glance`), titled *Data*. Its pages are *Collections* and *Software* (both `DataPage.qml`), *Hardware* (`HardwarePage.qml`) and, last in the list, *Set up*: the map
  with all places (`DataSetup.qml`). They have one panel (`DataPanel.qml`). Which one shows is `PlaceList.dataPage`; `Hub.view` is "data" for all.
  When something was last copied is in `data_dates.py`: a copying tool calls `data_dates.note()` when it went well, the rest is read on a thread
  (`gather`), and `state` only compares. What is in a device's folder is read by `shared_hardware.py`.
- A click on Business or the Data Manager opens its first page; a click on the place you are in folds its list, unless a tool, a form or
  another page than that (`PlaceList.away`) is open there.
- A category's folder, notes and settings are buttons beside the title of its page (`Places.qml`), on every page that has them.
- There is one Selected Project panel (`DetailsPanel.qml`), also for the Overview. The tracker has the one selected project:
  `Tracker.show_alone` selects one that needn't be in the list, and `Tracker.listing` is False while the list isn't in front, so
  the Overview doesn't change where you were in a category. Only the next thing to do is green. The project's paths (Active, On
  disk) are in its full record: the panel only has Open folder.
- Names: "Full record" (the record window), "Details document" (the project's own file), "Pop out" (`Deck.qml`), "Add to Web
  notes". The bar in Business still says "Project record".
- After "Show in its category" (or Business' button) there is a way back beside the title, and on Backspace (`Hub.goBack`),
  until you go to another category yourself.
- The bar at the bottom names the keys that do something on the page in front (`keysHere` in `Main.qml`). Logs folder is there
  too. Exit only shows in fullscreen, where the window has no X.
- The Overview has the same filter strip as the projects, with what is on the board behind the button next to it.
- Ongoing websites (`website_family.py`: personal ones, unless changed) have a fixed place below the board (`sites.py`,
  `SiteTile.qml`) and aren't on it. Publish leaves the folders of the sites under one alone: `folders_to_keep()`.
- Overview always opens on All projects; the filter is not saved here. A project there has the icon
  and colour of its card in its own category.
- The filters over the projects (`Segments.qml`) all work the same, by mouse and by key: one choice each, All last, blue only
  when it narrows the list. So no Shift+click and no two statuses at once; two saved by an earlier version open as All.
  Their keys (1 to 7 and `) only work where the filters show.
- The Tools list leaves out the tools that need a project (`"context": "project"`): they are in the Selected
  Project panel. So Photo and Physical have none.
- The timeline makes its lines smaller than the size slider says when there is no room, then shows the kind as an icon only, then
  only the names.
- Photo on its own shows covers: the same card with its picture on top. `covers.py` picks one by itself, exports first, and keeps
  a small copy in the profile's `covers` folder (not in the profile backup). It never opens a photo that is only in the cloud.
- The size of the cards is `card_width`, that of the timeline `list_scale`. Photo has its own size of the cards: `photo_card_width`.
- A tool without a window is a job in the bar at the bottom: `jobs.py` (what is running and how it went), `process.py` (the process:
  what it prints, and an end for it and all it started), `JobBar.qml` and `JobPanel.qml`. A tool is one when it is clicked with
  `direct_run`, or has `job` in `pipeline_categories.py`. It tells the bar more with `modules/shared_job.py`: how far it is, one line
  with the result, what to do about a problem, that it has to open its window first, and how to stop. It needn't: what any program
  prints is kept, and its exit code says how it went. From a terminal `shared_job` does nothing.
- What a job starts ends with it, so a job never opens a browser or another tool itself: it asks the hub (`shared_job.address`,
  `open_tool`). Closing FastRack asks first when a job isn't done; a server just stops.
- Ctrl+K (`finder.py`, `FindBox.qml`) looks through a list that is made when the box opens; only names are compared, no folder is
  read, except for tools that depend on what is in one (at most 12 a search). `recents.py` remembers what was used
  (`recent_tools` in `config.json`), for the box and for "Run again" on the Overview.
- R (`Tracker.next`) presses the green button. Held down it does nothing more.
- The panel for what is selected is `InfoPanel.qml` for every page. A page's controller gives `details` with `green`, `usual` and
  `more`, made by `button()` in `panel.py`, and does what is clicked in `do(command, other)`. `MoreMenu.qml` shows `more`, for the
  button, a right-click and Shift+Enter. So a new action is one line in the controller.
- `panel.green()` decides what a project's green button is, and `project_continue.py` which work file *Continue* opens. The folder
  is read on a thread; until then the button says so. Publish is never green: that goes online.
- A step is ticked at its sign and opened by its name (`Steps.qml`). R doesn't tick: it can't be seen what was confirmed.
- New project remembers the last kind of each category (`new_project_kinds` in `config.json`), and keeps what was typed when
  another kind is chosen.
- One FastRack at a time (`modules/only_one.py`): a second start finds the first by a locked file in the profile's logs folder and
  brings its window to the front, before it loads anything of Qt. `--copy` and the tests have a profile of their own. The icon on
  the taskbar and the window are one button when `Fastrack.lnk` was made by `make_shortcut.py` from version 0.9.0 on.
- A new line of the log shows in the bar at the bottom for ten seconds (an error for a minute), then the keys again.
- The page of a tool is `ToolFrame.qml`, in the hub or in `ToolWindow.qml`. `frames.py` does what is the same for all, a class per tool
  in `photo_tools.py` or `music_tools.py` says what is in the list, what the button says and what the script gets. The page only looks. Its button starts the
  tool's script as a job, with what was chosen in a file (`shared_job.write_order`, `order`), and the script checks again before it
  changes anything. So a script has two ways in: `run_order()`, and its Tk window for when it is started without the hub. That
  window goes with `tkqt.py`.
- A tool that works in two directions has `SIDES`, which is the same switch as out and in in the Tools list. With `CHOOSE = False` its
  list only says what will happen. `keep()` saves a setting at once. `Hub._saved_ref()`: `run_script` and a page name a tool in another
  order.
- Settings is a page like that of a tool: `Frames.cover()` puts it over the tool that is open. `settings.py` saves, undoes and searches;
  a section is a class in `settings_pages.py` that says in `rows()` what there is. So a new setting is one `row()` and a line in
  `put()`. What can take long (a drive that is off, the registry, PowerShell) goes through `known()`, on a thread. What the rest of the hub has
  to read again, it reads when the page closes (`Hub.settingsChanged`); the sidebar changes at once. The old window
  (`Hub.openSettingsWindow`) isn't opened by anything any more and goes in phase 5; the page still uses its `ui_settings_*.py` for what starts in a console,
  installs or edits a list.
- Business keeps only its sections in `tkqt.py`. Their names (`place_list.py`), year, company and the line of text beside the title come
  from `business.py`, which the Invoice Manager tells when something changes (`on_change`). The panel for the invoice selected in
  Outgoing is `invoice_panel.py`: only a view, every button calls what the section does. An e-invoice is a file from
  `invoice_manager/core/ubl.py`, and *sent* a mark by hand: a service that sends takes that file and calls `registry.mark_sent`. `invoice_manager/shell` is for the
  Invoice Manager as a program by itself, and goes in phase 5.
- Files are deleted with `shared_trash.to_trash()`: the Recycle Bin, or the Trash on a Mac. Never `os.remove` what is the user's.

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
- [x] staying behind other windows in fullscreen, also on the real screen: clicks, Alt+Tab, Settings, records, minimizing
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
- [x] every section: saving at once, undo, search, a damaged file, a drive that is off, a website's login (to temporary files)
Business
- [x] all sections by keyboard, Outgoing list, search and PDF opening, void, delete only the last number, line items and totals,
      customer lookup, line-item and client-contacts windows; one made-up invoice generated as PDF and filed
- [x] the panel for a filed, a missing and a webshop invoice; year and company; its settings and test mode, on and off
- [x] in a window of its own and back, also on the real screen beside the fullscreen hub
Tools
- [x] every tool with a window opens in light and dark mode without QML warnings or cut-off buttons; what the others ask
- [x] their own settings windows, ticking rows, keys, worker threads that write or ask, one-click runs without a window
- [x] on the real screen: Traktor Music Sync, Print Notes, Display Profiles with Identify on two monitors
- [x] their work, on made-up files, with stand-ins for rclone, WinSCP, npm and MySQL (`test_qml_work.py`); the older tests of
      their windows, Settings and Business pass on these windows too (`test_qml_twice.py`)
The whole program
- [x] a real start with the folder sync, the profile backup and the WooCommerce monitor on, up to closing it, with a made-up shop:
      orders get their folders and numbers, status and number go back, a quarter is filed, Outgoing by year and company, invoices in
      the shop and by hand, debug mode leaves nothing, a scanned document gets its name (`test_qml_live.py`)
- [x] on a copy of the real profile, reading the real work folders: every project, every page, no warnings
- [x] the first start installs PySide6; a start that fails says why (`test_qt_setup.py`, and by hand on copies of this folder)
- [x] as on a Mac, as far as that goes on Windows (`test_qml_mac.py`)
Fewer steps (phase 1 of [UI.md](UI.md), 0.9.0)
- [x] running jobs in the bar: how far, the result, the output, stopping, running again, several at once, closing FastRack
      (`test_qml_jobs.py`); Dev Server, Build, Publish and the Traktor syncs as jobs, with the real npm and WinSCP on made-up sites
      and music (`test_qml_jobs_tools.py`)
- [x] Ctrl+K, "Run again" and R, by keyboard and mouse (`test_qml_find.py`)
One panel (phase 2 of [UI.md](UI.md), 0.10.0; invoices get it in phase 4)
- [x] which button is green and which file *Continue* opens, for every kind (`test_project_continue.py`, `test_qml_panel.py`)
- [x] the panel, More and Shift+Enter for projects, the Overview, datasets, sandbox files and the pop-out (`test_qml_panel.py`)
- [x] New project on one page; Enter on the Overview; no colours outside `Theme.qml` (`test_ui_rules.py`)
- [x] a second start brings the first to the front, also a minimized one; three at once leave one (`test_only_one.py`, and by hand
      on a temporary profile)
Tools (phase 3 of [UI.md](UI.md), from 0.12.0 on)
- [x] the frame: inside the hub, popped out, its job, Stop, coming back to it (`test_qml_frames.py`)
- [x] Photo: Import from card, RAW Cleanup, Delete rejected photos; Darktable, XnView MP and Affinity as jobs (`test_qml_frames.py`, `test_trash.py`)
- [x] Traktor and PowerAmp, with how many songs it removes and a question when that is a lot (`test_qml_music.py`)
- [x] Print Notes and Receipts, with the paper beside the list (`test_qml_paper.py`)
- [x] Import Recording, MusicBee Cleanup, Resolume Sync, Add Text to Image Metadata (`test_qml_more_tools.py`)
- [x] Sync to Cloud, Global Cleanup, Software Config Sync, Software Launcher (`test_qml_computer.py`)
- [x] Backup Manager, WP Backup, Laragon Workspace Manager (`test_qml_web_tools.py`), Channels (`test_qml_channel_tools.py`)
- [x] Syncthing, Quick Write and Obsidian as jobs; Publish, Format Genres and Format Titles: name, words and button place
- [x] Display Profiles, on made-up monitors (`test_qml_displays.py`)
- [ ] with the real things: the Recycle Bin and the Trash, a phone, a USB drive, the NAS, the receipt printer, rclone, Laragon, Traktor, MusicBee

Finish
- [x] README, full suite with system Python, timings on a locked screen

Not checked yet
- [x] on a Mac: the first start, the fonts and icons, the windows, the ⌘ keys, the Dock. How: [On the Mac](#on-the-mac)
- [ ] with the real thing on the other side: the shop, mail, the portfolio, OneDrive, publishing, a printed receipt
- [x] at merge: raise the version and add the changelog entry together (`tests/test_version.py`)
- [ ] timings and resizing on an unlocked screen: `prototypes/qml_hub/bench_hub.py`
- [ ] Sync to PowerAmp as a job, with a real phone: also its Stop, and unplugging it halfway
- [ ] publishing a site with another one below it, with the real WinSCP: `test_qml_jobs_tools.py` does it on Windows, on a server of
      its own
- [ ] phase 2 by eye on Windows and on a Mac: *Continue* with the real programs, More on two screens, light and dark mode. It was built
      and tested on Linux, on made-up projects
- [ ] the Photo tools with a real card, the real Recycle Bin and Trash, and the real Darktable, XnView MP and Affinity
- [ ] phase 1 on a Mac: a job and its Stop, ⌘K, a second `python3 fastrack_hub.py` while FastRack is open

## On the Mac
For the Claude on the Mac. This is the last open part of phase 0: FastRack was built and tested on Windows, and this version has
never run on a real Mac. Read this file, [UI.md](UI.md) and [tests/README.md](../tests/README.md), then do the steps in order,
together with the user. Fix what is wrong, in the program or in a test, and say what you found.

What is real stays untouched
- Ask before you install something, start FastRack on the real profile, close a FastRack that is open, commit or push.
- The real projects are in `~/_work`, the real profile in `~/Library/Application Support/PipelineManager`. Never create, rename,
  archive or restore anything there to try something. Print, mail and publish nothing.
- Run test code only from `tests/`: its `conftest.py` gives it a temporary profile and home folder.

Steps
1. **Before the first start.** macOS 13 or newer, branch `qml-hub`, nothing of the user's own that isn't committed. Use the Python
   that starts FastRack now, everywhere: it is in the last line of `Fastrack.app/Contents/MacOS/Fastrack` (`python3` below).
2. **The first start:** `python3 fastrack_hub.py --copy`. A window installs PySide6 into `.venv-qml` (about 100 MB, from pypi.org),
   then FastRack opens on a copy of the settings. The project folders it shows are the real ones: look, search and open, no more.
3. **The tests.** They need pytest (`python3 -m pip install pytest`). The first line shows windows for a moment:
   ```bash
   cd tests
   python3 -X utf8 -m pytest -q -p no:cacheprovider --ignore-glob='test_qml_*'
   ls test_qml_*.py | QT_QPA_PLATFORM=offscreen xargs -n1 -P4 ../.venv-qml/bin/python3 -X utf8 -m pytest -q -p no:cacheprovider
   ```
   `test_qml_mac.py` skips itself: it is for Windows. Some tests may still expect Windows; put those right too. If pictures come out
   empty, add `QT_QUICK_BACKEND=software`. Afterwards nothing may have changed in `~/_work`.
4. **By eye**, in light and dark mode, with [SHORTCUTS.md](../SHORTCUTS.md) beside it:
   - The green button and ⌃⌘F go to fullscreen and back. ⌘Q closes it, and the next start opens it as it was left.
   - In fullscreen, these come in front and not on another desktop: Settings (⌘,), a project's record (⌘I), Business in a window
     of its own (⌘D), a question, a tool.
   - The Dock and the menu bar say FastRack, with its icon, and there is one icon in the Dock, not two.
   - The text is in the Mac's own font and nothing is cut off. Icons are flat and in one colour. Hints show ⌘, not Ctrl.
   - The keys do what SHORTCUTS.md says. Lists and the board scroll well with the trackpad.
   - A folder opens in Finder. Every tool opens, in FastRack's look. Nine tools need Windows and aren't in the lists.
   - Known: Publish uploads with WinSCP, which only Windows has. On a Mac it can build a site, not upload it.
5. **Creating, renaming, archiving and restoring**, in an empty FastRack with a home folder of its own. First look in Settings >
   Paths that the work folder is the temporary one:
   ```bash
   T=$(mktemp -d); mkdir -p "$T/profile" "$T/_work/Active" "$T/_work/Archive"
   PYTHONUSERBASE="$(python3 -m site --user-base)" HOME="$T" FASTRACK_APPDATA="$T/profile" FASTRACK_SECRETS=memory python3 fastrack_hub.py
   ```
6. **For real**, after the user's yes: start FastRack from the Dock. `Fastrack.app` starts `fastrack_hub.py`, so it opens the new
   version by itself. `python3 make_shortcut.py` makes the app if there is none.
7. **Done:** tick "on a Mac" above. After the user's yes, commit and push to `qml-hub`; the Claude on Windows then runs all tests
   there again.

## Notes
- The tests must be started from `tests/`: its `conftest.py` puts them on a temporary profile. A test file kept anywhere else would
  run on the real one, so the `env` fixture refuses to start without it.
- Run the tests one file per run, because the program never has two hubs in one process:
  `.venv-qml/Scripts/python -X utf8 -m pytest tests/test_qml_hub.py`, and so on for each `test_qml_*.py` (skipped without PySide6).
  Those of the hub need the keyboard focus, except with `QT_QPA_PLATFORM=offscreen` and `QT_QPA_FONTDIR=C:/Windows/Fonts`: then the
  runs can go at the same time.
- Press a key that may close its window with `tap()` from `test_qml_hub.py`. `QTest.keyClick` sends the release to the window that
  is gone, and Qt crashes on that. A real keyboard sends it to the window in front.
- `test_qml_tools.py` needs no screen and can run next to the others. It starts every `PipelineScript_*.py` by itself, so a new
  tool is covered without a new test, through `qml_tool_driver.py`: a temporary profile and home folder, and no writing elsewhere,
  no programs, no network. Add how its window behaves as a test with `@steps`, and what it is for with `@work` in
  `test_qml_work.py`: there `programs(answer)` stands in for the programs it starts. `FASTRACK_SHOTS=<empty folder>` keeps a
  picture of every tool in both modes.
- `FASTRACK_QT=1` before any other test file runs it on these windows instead of Tk's (see `conftest.py`). `test_qml_twice.py`
  does that for all files that use `tk_window`, except those about how Tk draws.
- A tool with a new Tk widget or option: `tkqt.py` raises on a method it lacks, and the test shows it.
- Don't give a QML component the name of a class of Qt (`component Action`): PySide finds a type by its bare name, takes the wrong one
  when Python touches the item, and crashes now and then.
- A new window in QML needs `Theme.inFront` in its flags: while the hub is fullscreen, a Mac gives it a desktop of its own otherwise.
  And when a window closes, a Mac may give the keys to any other, or to none. The Tk windows, the questions and the file pickers give
  them back themselves (`system.keys_to()`); a window drawn in QML calls `hub.takeKeys()` in `onClosing`.
- Controllers: `runtime.py` (Loop, Dialogs, Var, RowsModel), `forms.py` (Forms.ask(spec) + FormDialog.qml), `tracker.py`,
  `overview.py`, `creation.py`, `sandbox.py`, `datamap.py`, `business.py`, `hub.py`. QML pages expose `move/activate/search/refresh/side`.
- The grid and the timeline are ListViews of lines, each with its own model; `tracker._draw` fills the one that shows and empties
  the other. Keep their `model` fixed: given another one, a view that reuses its items brings old lines back unchanged.
- Pages load by `hub.view` in Main.qml's `extra` Loader (Business, Sandbox, Data).
- Differences from Tk, on purpose: a renamed project stays selected; the card import of a new Photo project is a job in the bar (`Frames.run`), so the form closes at once.
- `tkqt.load(name)` imports a window module with the stand-ins; `WINDOWS` lists which. `test_layout_matches_tk` compares its
  pack/grid with real Tk. Never start the WooCommerce monitor in tests (`live=False`), except in `test_qml_live.py`: that can only
  reach its own shop on this computer, on a temporary profile, with `FASTRACK_SECRETS=memory`.
- A dialog that waits runs a nested event loop: tests act on it from timers (`during()` in `test_qml_windows.py`).
- The hub and every tool end with `tkqt.finish()`. What still waits for its `deleteLater()` then would otherwise be deleted while
  the process ends, and now and then Qt crashes on that: after the work is done, and only the event log of Windows tells. The tests
  look at what is still there (`still_there` in `qml_tool_driver.py`).
