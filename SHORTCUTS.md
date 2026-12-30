# FastRack Keyboard Navigation System

This document describes the keyboard shortcuts and navigation philosophy for FastRack.

**On a Mac**, read `Ctrl` as ⌘, `Alt` as ⌥ and Backspace as ⌫: Ctrl+N is ⌘N. Two keys
differ: ⌘R refreshes (F5 does too), and ⌃⌘F is fullscreen, since a Mac keeps F11 for itself. The bar at the bottom of the
window always names the keys as your keyboard has them.

---

## Shortcut Philosophy

### Design Principles

The FastRack keyboard navigation system is designed around these core principles:

#### 1. **Two-Hand Efficiency**
- **Left hand (WASD)**: Controls WHERE you are (panel/section navigation)
- **Right hand (Arrows)**: Controls WHAT you're selecting (item navigation within panels)
- This mirrors gaming conventions where movement and actions are split between hands

#### 2. **Direct Access Over Navigation**
- **Ctrl+K** finds and starts anything by a few of its letters, from any page
- **Number keys (1-7)** provide instant filter changes without navigating to filter controls
- **Shift+Letter** provides instant category selection without grid navigation
- Philosophy: If you know what you want, you shouldn't have to navigate to get there

#### 3. **Context-Sensitive Behavior**
- Same keys behave appropriately based on current context
- Arrows in a grid (Categories & Operations) = 2D navigation
- Arrows in a list (Tools) = 1D navigation
- Arrows in Tracker = Delegated to tracker's own navigation

#### 4. **Mnemonic Shortcuts**
- `G` = **G**o to folder (open directory)
- `N` = **N**otes
- `R` = **R**un the green button, `J` = **J**obs
- `V` = **V**isual, `R` = **R**ealTime, `A` = **A**udio, etc.
- `H` = P**h**oto (since P is taken by Physical)

#### 5. **Escape to Close**
- Escape closes the project creation panel if open
- Consistent mental model: "Escape closes dialogs"

#### 6. **Non-Destructive by Default**
- Moving through categories, and through the list beside them, only changes what you see (arrows select straight away)
- Running something — a tool, a folder, a project, the green button — always takes Enter, R or a click
- You can explore freely without triggering actions

#### 7. **Your Project Comes Along**
- The project you selected goes with you to the Sandbox (it opens on that category), to Business and to a new invoice, by mouse or keyboard
- The arrows on the strip only pass the categories on the way: your project changes when you go into another category (**D**, **Right**, its letter, a click) or do something with a project there. Until then the bar at the bottom says *Still with …*
- **Backspace** goes back to it

---

## Shortcut Layers

```
Layer 0: Anything
└── Ctrl+K = Find a project, tool, folder or setting by a few letters, and open or run it

Layer 1: Global Filters (1-7 and ` only on the project pages, where the filters show)
├── 1/2/3 = Scope (Personal/Work/All)
├── 4/5/6/7 = Status (Active/Sandbox/Archive/All)
└── Shift+Letter = Category quick select

Layer 2: Panel Navigation (WASD)
├── W/S = Move up/down through panels (in the side panel: through its items)
└── A/D = Switch left panel ↔ project tracker ↔ side panel on the right

Layer 3: Item Navigation (Arrows + Enter)
├── Arrows = Navigate within current panel
├── Enter = Activate current item (on a tool: same as clicking its name)
└── Shift+Enter = Open a tool's window (same as the icon beside it); on a project, dataset or file: More

Layer 4: Quick Actions (context-sensitive)
├── R = The green button of what is selected
├── J = The jobs in the bar at the bottom
├── In a tool: Space = choose, Ctrl+A = all or none, / = search the list, F5 = look again, Enter = open the file, Left/Right = export or import, R = its button, Ctrl+D = pop out, Esc = back
├── Ctrl+N = New project (requires selected category); in the Sandbox a quick project
├── G or 0 = Open folder (requires selected category)
├── N = Write in the project's note
├── . = Open the category's notes (requires selected category)
├── / or Ctrl+F = Focus search
├── Ctrl+D = Pop out: the project's tools in a small window (requires selected project)
│            In Business: Business in its own window, and back
├── Backspace = Back to your project, or to the Overview or Business you came from
├── Shift+C = Compose: a new invoice for your project
├── F = Star / unstar the selected project(s): keeps them on the Overview board
├── Q / E = Fold / unfold the list beside the strip / Selected Project panel
├── ` = Cycle scope
└── Esc = Close creation panel / leave the side panel
```

---

## Complete Shortcut Reference

### Global Shortcuts

| Keys | Action |
|------|--------|
| **F1** | Open this help documentation |
| **Ctrl+K** | Find and start anything. See [Ctrl+K](#ctrlk) |
| **R** | The green button of the selected project, dataset, sandbox file or invoice. For a project that is the next step when it opens a tool or an invoice, archiving when every step is done (after asking), or what that kind usually needs: *Continue* opens the work file you saved last, *Dev Server* or *Open site* for a website, else its folder. R never ticks a step: click the sign in front of it. The bar at the bottom says what R will do |
| **Shift+Enter** | In a list of projects, datasets or sandbox files: **More**, everything you can do with what is selected, as a right-click does. There: **Up/Down**, **Enter**, **Esc**; **Shift+Enter** does the other thing of a tool: it opens its window |
| **J** | What the jobs in the bar at the bottom are doing. There: **J** the next job, **Left/Right + Enter** its buttons (Stop, Run again…), **Up/Down** scroll, **Esc** close |
| **F5** | Refresh what's on screen: projects are synced with the folders on disk (nothing is deleted), Sandbox re-reads its folder, Business reloads the open section, the Data Manager re-reads its datasets, the Overview reads every project folder again |
| **F11** | Toggle fullscreen |
| **Ctrl+N** | New project (requires selected category). In the Sandbox: the field for the name of a quick project, Enter makes it |
| **Ctrl+,** | Settings. There: **Up/Down** the section, **Tab** into it, **/** search in all of them, **Ctrl+Z** undo the last change, **Esc** back |
| **Ctrl+L** | Open logs folder |
| **Ctrl+F** | Focus search field |
| **Ctrl+D** | Open the selected project's folder and tools in a small window that stays on top ("Pop out"). In Business: Business in its own window, and back |
| **Ctrl+I** | Open the full record of the selected project |
| **Backspace** | From the Sandbox, Business and the Data Manager: back to your project. After "Show in its category": back to the Overview, Business or the Sandbox as it was |
| **Shift+C** | Compose: a new invoice with the client and name of your project |
| **F** | Star / unstar the selected project (several when several are selected; all starred ones unstar). On the Overview board: the selected card |
| **T** | Toggle project tracker between list and grid view |
| **Q** | Fold / unfold the list beside the strip: the tools of a category, or the pages of Business and the Data Manager. The strip stays. It works the same on every place, and stays as you left it |
| **E** | Fold / unfold the panel on the right. With the mouse: a click on the narrow strip at its right edge, which stays in the same place |
| **Ctrl+1** … **Ctrl+9** | In New project: the kind of project. What you typed stays |
| **Esc** | Close project creation panel |

### Ctrl+K

Type a few letters and press Enter. Every word you type has to be somewhere in the name or what belongs to it, in any order, and
accents don't matter. **Ctrl+K, Enter** without typing does the last job again.

| Type | You get |
|------|---------|
| `bakery` | the project: Enter shows it in its category, **Shift+Enter** opens its folder |
| `dev bakery`, `publish bakery` | that tool for that project; `dev` alone: for the selected project and the last ones |
| `drive sync` | that tool: Enter runs it with its last choices, **Shift+Enter** opens its window |
| `new dj` | a new project of that kind |
| `web folder`, `web notes`, `photo settings` | what the buttons of a category open |
| `drives`, `outgoing`, `overview` | a section of Settings, a section of Business, a page |
| `stop` | the jobs that are running |

| Keys | Action |
|------|--------|
| **Up/Down**, **Page Up/Down** | Choose a row |
| **Enter** | Do it |
| **Shift+Enter** | The other thing it can do, as a right-click: the bottom line of the box says what |
| **Esc** or **Ctrl+K** | Close it |

### Scope Filters (affects both categories and projects)

| Keys | Action |
|------|--------|
| **1** | Personal projects only |
| **2** | Work projects only |
| **3** | All projects |
| **`** | Cycle through scopes |

### Status Filters (affects project list)

A key picks one, as a click does. There 1 to 7 and ` do nothing on the Overview, Sandbox, Business and
Data Manager, which have no such filters.

| Keys | Action |
|------|--------|
| **4** | Active projects only |
| **5** | Sandbox projects only |
| **6** | Archived projects only |
| **7** | All of them |

### Panel Navigation (WASD)

| Keys | Action |
|------|--------|
| **W** | Go to the strip with every place |
| **S** | Go into the list beside the strip, unfolding it if it was folded |
| **A** | Move focus one panel left: side panel → tracker → last selected left panel |
| **D** | Move focus one panel right: left panel → tracker → side panel (Selected Project / Selected Dataset) |

**Note:** The list beside the strip has what belongs to the place you are in: its tools, or the pages of Business or the Data Manager. The row you are at shows in the large view at once; nothing runs by that. Enter goes into it, runs a tool that runs with one click, opens what has a window of its own, or folds a group of tools (Channels, Inventory) open and closed. Left, W and Esc go back to the strip, and to the place's own page: the Dashboard, in Business and the Data Manager. Q folds the list and keeps the page that shows. From the tracker A goes to the one of the two you were in last.

**Side panel:** D from the tracker (or the Data Manager's datasets) moves into the side panel on the right, unfolding it if it was folded. It needs a selected project (or dataset); without one, D stays on the list. There W/S and Up/Down move through its buttons and links, Left/Right move between the ones sharing a row (Open folder | More), Enter clicks, Shift+Enter right-clicks (copy a path, open a tool's window), and A or Esc go back to the list. The panel of the Sandbox works the same.

### In-Panel Navigation (Arrows)

| Panel | Up/Down | Left/Right | Enter |
|-------|---------|------------|-------|
| **The strip** | Move by 1 | Right: into the list beside it | — (arrows select) |
| **The list beside it** | Move through it: each page or tool shows at once | Left: back to the strip | Go into it (**D** too), or run the tool if it runs with one click; **R**: the green button of the tool that shows; **Shift+Enter** goes into a tool without running it |
| **Tracker (grid)** | Move by row | Move by 1 | Open project folder |
| **Tracker (list)** | Move 1 row | — | Open project folder |
| **Overview** | Move through the list; Down from its end goes to your websites | Previous / next category (All last), or website | Open its folder (**Shift+Enter**: More, with *Show in its category*). **F**: star, **Ctrl+I**: its full record, **Backspace**: back here, **D**: into its Selected Project panel |
| **Side panel** | Move through its items (W/S too) | Between items on one row | Click (**Shift+Enter**: right-click) |

### Category Quick Select (Shift+Letter)

| Keys | Category |
|------|----------|
| **Shift+V** | Visual |
| **Shift+R** | Realtime |
| **Shift+A** | Audio |
| **Shift+P** | Physical |
| **Shift+H** | Photo |
| **Shift+W** | Web |
| **Shift+S** | Sandbox, on the category of your project. Once more: the general one |
| **Shift+B** | Business |
| **Shift+D** | Data Manager |
| **Shift+O** | Overview (what you are working on, across every category) |

### Quick Actions (when category is selected)

| Keys | Action |
|------|--------|
| **Ctrl+N** | Create new project |
| **G** or **0** | Open category folder in Explorer |
| **N** | Write in the note of the selected project or sandbox file. In it: Ctrl+B fat, Ctrl+I cursive, Ctrl+Shift+X struck out, Ctrl+S save now, Esc back |
| **.** | Open category notes file |
| **/** | Focus search in project tracker |

---

## Panel Navigation Order

```
Left Panel (W/S cycle):        Right Panel:
┌─────────────────────┐       ┌─────────────────────┐
│ [1] CATEGORIES      │  ←A─  │                     │  ←A─  ┌──────────────┐
│     Sandbox + 2x3   │  ─D→  │  [3] PROJECT        │  ─D→  │ [4] SELECTED │
│                     │       │      TRACKER        │       │     PROJECT  │
│                     │       │                     │       │  (W/S, arrows│
│                     │       │                     │       │   + Enter)   │
├─────────────────────┤       │                     │       │              │
│ [2] TOOLS           │       │                     │       │              │
│     BUSINESS or     │       │                     │       │              │
│     DATA MANAGER    │       │                     │       │              │
└─────────────────────┘       └─────────────────────┘       └──────────────┘
```

Note: Scope (1/2/3) and Status (4/5/6/7) filters are **not** in WASD navigation - they're direct access via number keys.

The project list also syncs itself with the folders on disk shortly after startup and whenever the FastRack window comes back to the front, so a folder made, renamed or moved in Explorer shows up without pressing F5.

---

## Visual Focus Indicators

- **Blue accent bar**: Appears on the left edge of the focused panel (categories, the tools, the list at the bottom, the tracker, or the side panel)
- **Underline**: The focused item in the side panel gets its hover look plus a blue underline
- **Darkened background**: Focused tool buttons have a slightly darker background
- **Status bar hints**: Shows available shortcuts when hovering over buttons

---

## Tips

0. **When in doubt**: Ctrl+K and a few letters
1. **Fast category switching**: Use Shift+Letter to jump directly to any category
2. **Quick folder access**: Select a category, then press G to open its folder
3. **Search shortcut**: Press / or Ctrl+F from anywhere to search projects
4. **Cycle scope quickly**: Use backtick (`) to cycle Personal → Work → All
5. **Keyboard-only workflow**: WASD + Arrows + Enter = full navigation without mouse

---

## Startup Apps

There's no keyboard shortcut for this — it's a section of Settings. Open `Ctrl+,` → **Startup apps**.

- Picker pulls from the same `workstation_apps` registry the **Workstation apps** section uses; **Another program…** adds anything else (.exe, .lnk, .bat, .url).
- Per app you set: enable toggle, monitor, virtual desktop, position mode (maximize / fullscreen / minimized / free), and launch order.
- **Add it to Windows** registers `FastRack_StartupLauncher` (logon-triggered, current-user privilege). **Try it now** runs the launcher manually in a visible console.
- **From the old Startup folder…** pulls in shortcuts from `C:\Users\<you>\Startup\DesktopN\` — useful if you're migrating from the old `1_StartupScript_AppsToDesktop.ps1` workflow. The old script and its scheduled task are not touched; uninstall them yourself once you're happy.
- Config sidecar: `%LOCALAPPDATA%\PipelineManager\startup_apps.json`. Logs: `%LOCALAPPDATA%\PipelineManager\logs\startup_launcher.log`.
