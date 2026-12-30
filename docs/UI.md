# One way of working

The rules for everything FastRack shows: the hub, Business, Settings and the small tools. Read this page before you make or change
a window. It describes the hub drawn by Qt Quick (`modules/qml_hub/`). A number like **[2]** is the phase that builds something.
The end of the page says what doesn't follow the rules yet: mostly the screens inside Business and the tools' own
windows, which are still the old ones in the new colours.

## The rules

1. **One green button: the next thing to do.** At most one on a screen, always in the same place. Every other button is grey. Its
   text says what will happen, with the number: "Sync 3 playlists". `R` presses the one of what is selected. It is
   the first of these that fits: the next step, if that opens a tool or an invoice; *Archive*, when every step is done; what that
   kind usually needs, such as *Continue*, which opens the newest work file; *Open folder*. It never only ticks a step, and never
   publishes a website.
2. **One box to start anything.** Ctrl+K, a few letters, Enter: projects, tools, folders and settings, the last jobs first. "dev
   shop" is one tool for one project. Shift+Enter does the other thing: a tool's window, a project's folder. The same jobs are
   at the bottom of the Overview, above your websites.
3. **One strip with every place, at the left,** and beside it only what belongs to the place you are in. Only you fold it away, never a change of place.
   In both, what the keyboard is at shows at once; it runs nothing. The title of a page and the buttons beside it have one fixed place (`PageTitle.qml`, `Places.qml`).
   **One panel for what is selected,** on the right: the green button, two or three usual actions in fixed places, progress, facts.
   A red one can come under them when there is something to delete, with the number in it (rejected photos).
   A website that is never finished says what is online in place of progress.
   Projects, datasets, sandbox files and invoices have the same one. Everything else is under *More*, which is
   also the right-click menu. Its note stays in view at the bottom.
4. **One frame for every tool** (`ToolFrame.qml`, every tool with something to choose has it). At the top the name it has in the Tools list, then its settings folded into one line, then the
   list or the result, and the green button at the bottom right: red when it
   deletes, Stop while it runs. Smaller grey buttons beside it are for what goes before it (*Look what changes*). A long list has a
   search box, a print shows its paper beside the list, and *More…* opens the tool's own window for what is rarely needed.
   It opens inside the hub and can pop out to the other screen.
   New project (`NewProject.qml`) looks the same, for every kind of project: one line per thing you fill in, its name on the left.
   Fields have a fixed width: a field in a layout that is as wide as its text moves everything while you type.
5. **Jobs run in the bar at the bottom.** It shows progress and the result, and can stop them. No console, no "Done" box. What went
   well leaves by itself, what went wrong stays until you click it away, and a click shows what the job printed.
6. **One Settings page, with search, that saves by itself** (`SettingsPage.qml`). A change is saved the moment it is made, so there is no
   Save and no green button; *Undo* takes it back. Something that isn't there, like a drive that is off, is said beside it and never asked.
7. **The same gesture, word and colour means the same everywhere.** See below.
8. **Ask only when there is no way back.** A question says what will be lost, and its button says what it does ("Delete 3 files",
   not "OK"). Files go to the Recycle Bin. A result is no question: it's a line in the bar.

## Gestures and keys

A click selects, a double-click or Enter opens, a right-click shows the rest, Esc goes back or closes.

| Key | Does | Key | Does |
|---|---|---|---|
| Ctrl+K | find and start anything | R | the green button of what is selected |
| Arrows, W A S D | move through a list, from panel to panel | Ctrl+N | new project |
| Enter | open or run what is selected | Ctrl+I | full record |
| Shift+Enter | the other thing, as a right-click does: *More* in a list | Ctrl+D | pop out, and back |
| Ctrl+Enter | the green button of a form, also while typing | Ctrl+, | Settings; Ctrl+Z there: undo |
| Esc, Backspace | close; back to where you came from | F, G, N | star, folder, write a note |
| Space, Ctrl+A | choose one in a tool's list, all or none | | |
| / | search in this page | J | the jobs in the bar |
| F5 | refresh | F1 | help |

- A key means one thing in all of FastRack. A new one goes into [SHORTCUTS.md](../SHORTCUTS.md) and into the bar at the bottom,
  which names the keys that work on the page in front.
- Single letters only work while nothing is being typed.
- Everything works without a mouse, and you can always see where the keyboard is.

## Words

| Say | For | Not |
|---|---|---|
| Open folder | a folder in Explorer or Finder | Show in Folder, Open destination, Local Folder |
| Refresh | read it again | Reload, Rescan |
| Browse… | pick a file or folder | Browse, ... |
| Settings | what you choose once | Config, Configure, Options |
| Save, Cancel | a form | Save Settings, OK, Apply |
| Close | a window with nothing to save | Exit, Done |
| Stop | end a job that is running | Cancel, Abort |
| Delete | the files go to the Recycle Bin | Clean, Clear, Remove |
| Remove | off a list, the files stay | Delete |
| Sync, Publish, Back up, Import, Export, Print | what the tool does | Run, Start, Process, Execute |

- A button starts with a verb and has one capital: "New project". "…" at the end means that it asks something first.
- A tool has the same name in the list, in its window and in the log: the one in `pipeline_categories.py`.
- A result is one line with the numbers: "3 playlists synced, 1 skipped". An error says what to do about it.

## Look

| Colour | Means | In `Theme.qml` |
|---|---|---|
| Green | do it | `green` |
| Blue | chosen, switched on, or where the keyboard is | `primary`, `picked`, `accent` |
| Red | takes something away, or went wrong | `error` |
| Amber | needs attention | `warning` |
| Grey | everything else | `button`, `card`, `raised`, `line`, `muted` |
| A category's own colour | its tile and its icons, nothing else | from `pipeline_categories.py` |

- Every colour is in `Theme.qml`, once for dark and once for light mode. Don't write one anywhere else (`tests/test_ui_rules.py`
  looks for them). A word or sign always says
  the same as the colour.
- Text is 13 px, what belongs to it 12, hints 11, the title of a panel or form 18, of a page 22. Buttons and fields are 30 high with
  corners of 5, cards and forms have corners of 8. Only logs have letters of equal width.
- Icons are flat and in one colour (`Glyph.qml`). No coloured emoji, and none in the text of a button.
- A window is made of the parts that exist: `FlatButton`, `Field`, `Pick`, `Check`, `Segments`, `FormDialog`, `Question`, `NavPanel`,
  `InfoPanel` (the panel for what is selected), `MoreMenu`, `NoteBox` (notes, with fat, cursive and lists).
  A part that is missing is made once, next to these.

## Before a window is done

- [ ] It has to be a window. A job that can run with the last choices is only a button.
- [ ] One green button that says what it will do. Esc loses nothing without asking.
- [ ] It works without a mouse, and the bar at the bottom names the keys.
- [ ] A job runs on its own and can be stopped; the window never freezes.
- [ ] Words, colours and sizes are the ones above.
- [ ] Looked at in dark and light mode, small and fullscreen, and on a Mac (`Theme.keys()`, `Theme.mono`). Nothing is cut off.
- [ ] A test does its work once, on made-up files (`tests/test_qml_work.py`).

## Not like this yet

| Phase | What changes |
|---|---|
| 5. Clean up | the tools' own windows, now under *More…*: what is still needed from them goes into the page. The Settings window goes too. Then `tkqt.py`, which imitates tkinter for them, goes. Display Profiles, Publish, Format Genres and Format Titles still have only a window |

A change counts by the steps it saves. The keys stay, and buttons don't move for their own sake.
