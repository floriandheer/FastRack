# FastRack interface guidelines

Use this guide when changing the [Qt Quick hub](../modules/qml_hub). For the keys available on each page, see the [keyboard shortcut reference](../SHORTCUTS.md).

## Pages and actions

1. **Keep one primary action.** The green button names the next action and includes a count when useful, such as *Sync 3 playlists*. For projects, prefer a next step that opens a tool or invoice, then *Archive* for completed work, then the usual action for that project type. Fall back to *Open folder*. Leave publishing and manually checking off steps to the user.
2. **Make actions searchable.** Include projects, tools, folders and settings in the search box. Show recent jobs first. A search like `dev shop` should find a tool for a specific project.
3. **Keep navigation predictable.** The sidebar shows places and an adjacent list of tools or sections. Moving through the list previews an item. Only an explicit action should run a tool. Preserve the user's panel layout when changing pages.
4. **Show details on the right.** Use the same panel for projects, datasets, sandbox files and invoices. Keep common actions, progress and notes visible. Put secondary actions in **More** and the right-click menu.
5. **Use a shared tool layout.** In `ToolFrame.qml`, put settings above the list or result and the main action at the bottom right. Offer a preview where useful. Show **Stop** while a job runs. In `NewProject.qml`, use one labelled row per field and keep widths stable as the user types.
6. **Report jobs in the bottom bar.** Show progress and let users inspect output. Dismiss successes automatically, unless they offer a next step such as *Sync to drive*, and keep failures visible until dismissed.
7. **Save settings automatically.** Use the searchable `SettingsPage.qml`. Offer undo and explain unavailable paths beside the affected setting.
8. **Make destructive actions explicit.** Use red and name what will be lost, including the count. Prefer the Recycle Bin for files. Ask for confirmation before an irreversible action.

## Keyboard and mouse

- A click selects. Double-click or Enter opens the selection. Right-click opens additional actions.
- Keep focus visible. Single-letter commands must leave text entry alone.
- Show the relevant keys in the bottom bar. Document new bindings and their focus requirements in [SHORTCUTS.md](../SHORTCUTS.md), which also opens from **F1**.
- Test keyboard navigation both inside the hub and in separate windows.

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
  corners of 5, cards and forms have corners of 8. Only logs have a monospace font.
- Icons are flat and in one colour (`Glyph.qml`). No coloured emoji, and none in the text of a button.
- A window is made of the parts that exist: `FlatButton`, `Field`, `Pick`, `Check`, `Segments`, `FormDialog`, `Question`, `NavPanel`,
  `InfoPanel` (the panel for what is selected), `MoreMenu`, `NoteBox` (notes, with bold, italic and lists).
  A part that is missing is made once, next to these.


## Before shipping

- [ ] Check whether an existing tool page or button can handle the task.
- [ ] Verify the main action, cancellation and progress reporting.
- [ ] Complete the task with the keyboard alone and check the bottom bar hints.
- [ ] Check dark and light themes, small windows, fullscreen and Mac key labels.
- [ ] Exercise the workflow with sample files, following [the QML workflow tests](../tests/test_qml_work.py).

Some Business screens and standalone tools still use the Tk compatibility layer in [tkqt.py](../modules/qml_hub/tkqt.py). Check [the porting notes](QML_PORT.md) before changing those windows.
