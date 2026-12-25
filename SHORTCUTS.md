# FastRack Keyboard Navigation System

This document describes the keyboard shortcuts and navigation philosophy for FastRack.

**On a Mac**, read `Ctrl` as ⌘, `Alt` as ⌥ and Backspace as ⌫: Ctrl+N is ⌘N. Two keys
differ: ⌘R refreshes (F5 does too), and ⌃⌘F is fullscreen, since a Mac keeps F11 for itself. The bar at the bottom of the
window always names the keys as your keyboard has them.

Where it says *Tk hub*, that is the hub from before (`fastrack_hub_tk.py`); *Qt Quick hub* is FastRack as it starts now.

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
- Moving through categories only changes what you see (arrows select straight away)
- Running something — a tool, a folder, a project, the green button — always takes Enter, R or a click
- You can explore freely without triggering actions

---

## Shortcut Layers

```
Layer 0: Anything (Qt Quick hub)
└── Ctrl+K = Find a project, tool, folder or setting by a few letters, and open or run it

Layer 1: Global Filters (always work; in the Qt Quick hub 1-7 and ` only on the project pages, where the filters show)
├── 1/2/3 = Scope (Personal/Work/All)
├── 4/5/6/7 = Status (Active/Sandbox/Archive/All)
└── Shift+Letter = Category quick select

Layer 2: Panel Navigation (WASD)
├── W/S = Move up/down through panels (in the side panel: through its items)
└── A/D = Switch left panel ↔ project tracker ↔ side panel on the right

Layer 3: Item Navigation (Arrows + Enter)
├── Arrows = Navigate within current panel
├── Enter = Activate current item (on a tool: same as clicking its name)
└── Shift+Enter = Open a tool's window (same as the icon beside it); on a project, dataset or file: More (Qt Quick hub)

Layer 4: Quick Actions (context-sensitive)
├── R = The green button of what is selected (Qt Quick hub)
├── J = The jobs in the bar at the bottom (Qt Quick hub)
├── In a tool: Space = choose, Ctrl+A = all or none, Enter = open the file, R = its button, Ctrl+D = pop out, Esc = back (Qt Quick hub)
├── Ctrl+N = New project (requires selected category)
├── G or 0 = Open folder (requires selected category)
├── N or . = Open notes (requires selected category)
├── / or Ctrl+F = Focus search
├── Ctrl+D = Pop out: the project's tools in a small window (requires selected project)
│            In Business: Business in its own window, and back (Qt Quick hub)
├── Backspace = Back to the Overview or Business you came from (Qt Quick hub)
├── F = Star / unstar the selected project(s): keeps them on the Overview board
├── Q / E = Collapse/expand left sidebar / Selected Project panel
├── ` = Cycle scope
└── Esc = Close creation panel / leave the side panel
```

---

## Complete Shortcut Reference

### Global Shortcuts

| Keys | Action |
|------|--------|
| **F1** | Open this help documentation |
| **Ctrl+K** | Qt Quick hub: find and start anything. See [Ctrl+K](#ctrlk-qt-quick-hub) |
| **R** | Qt Quick hub: the green button of the selected project, dataset or sandbox file. For a project that is the next step when it opens a tool or an invoice, archiving when every step is done (after asking), or what that kind usually needs: *Continue* opens the work file you saved last, *Dev Server* or *Open site* for a website, else its folder. R never ticks a step: click the sign in front of it. The bar at the bottom says what R will do |
| **Shift+Enter** | Qt Quick hub, in a list of projects, datasets or sandbox files: **More**, everything you can do with what is selected, as a right-click does. There: **Up/Down**, **Enter**, **Esc**; **Shift+Enter** does the other thing of a tool: it opens its window |
| **J** | Qt Quick hub: what the jobs in the bar at the bottom are doing. There: **J** the next job, **Left/Right + Enter** its buttons (Stop, Run again…), **Up/Down** scroll, **Esc** close |
| **F5** | Refresh what's on screen: projects are synced with the folders on disk (nothing is deleted), Sandbox re-reads its folder, Business reloads the open section, Data re-reads the data map, the Overview reads every project folder again |
| **F11** | Toggle fullscreen |
| **Ctrl+N** | New project (requires selected category) |
| **Ctrl+,** | Open settings |
| **Ctrl+L** | Open logs folder |
| **Ctrl+F** | Focus search field |
| **Ctrl+D** | Open the selected project's folder and tools in a small window that stays on top ("Pop out", "Deck" in the Tk hub). In Business (Qt Quick hub): Business in its own window, and back |
| **Ctrl+I** | Open the full record of the selected project |
| **Backspace** | Qt Quick hub: after "Show in its category", back to the Overview (or Business) as it was |
| **F** | Star / unstar the selected project (several when several are selected; all starred ones unstar). On the Overview board: the selected card |
| **T** | Toggle project tracker between list and grid view |
| **Q** | Collapse / expand the left sidebar (categories, operations, tools) |
| **E** | Collapse / expand the Selected Project panel on the right |
| **Ctrl+1** … **Ctrl+9** | Qt Quick hub, in New project: the kind of project. What you typed stays |
| **Esc** | Close project creation panel |

### Ctrl+K (Qt Quick hub)

Type a few letters and press Enter. Every word you type has to be somewhere in the name or what belongs to it, in any order, and
accents don't matter. **Ctrl+K, Enter** without typing does the last job again.

| Type | You get |
|------|---------|
| `bakery` | the project: Enter shows it in its category, **Shift+Enter** opens its folder |
| `dev bakery`, `publish bakery` | that tool for that project; `dev` alone: for the selected project and the last ones |
| `drive sync` | that tool: Enter runs it with its last choices, **Shift+Enter** opens its window |
| `new dj` | a new project of that kind |
| `web folder`, `web notes`, `photo settings` | what the buttons of a category open |
| `drives`, `outgoing`, `overview` | a tab of Settings, a section of Business, a page |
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

In the Qt Quick hub a key picks one, as a click does. There 1 to 7 and ` do nothing on the Overview, Sandbox, Business and
Data Manager, which have no such filters. In the Tk hub 4, 5 and 6 each toggle one button on or off, several
can be on at once, and there is no 7.

| Keys | Action |
|------|--------|
| **4** | Active projects only |
| **5** | Sandbox projects only |
| **6** | Archived projects only |
| **7** | All of them (Qt Quick hub) |

### Panel Navigation (WASD)

| Keys | Action |
|------|--------|
| **W** | Move focus up (Tools → Categories & Operations) / From tracker: go to Categories & Operations |
| **S** | Move focus down (Categories & Operations → Tools) / From tracker: go to Tools |
| **A** | Move focus one panel left: side panel → tracker → last selected left panel |
| **D** | Move focus one panel right: left panel → tracker → side panel (Selected Project / Selected Dataset) |

**Note:** Categories and Operations are one panel: the arrows move through all of their squares, so you never need W/S to get from a category to Business or Data Manager. When in the Project Tracker: W goes to Categories & Operations (top), S goes to Tools (bottom), and A returns to the last selected left panel.

**Side panel:** D from the tracker (or the Data Manager's map) moves into the side panel on the right, unfolding it if it was folded. It needs a selected project (or dataset); without one, D stays on the list. There W/S and Up/Down move through its buttons and links, Left/Right move between the ones sharing a row (Open folder | More), Enter clicks, Shift+Enter right-clicks (copy a path, open a tool's window), and A or Esc go back to the list. In the Qt Quick hub the panel of the Sandbox works the same; in the Tk hub its Selected Item panel isn't reachable this way.

### In-Panel Navigation (Arrows)

| Panel | Up/Down | Left/Right | Enter |
|-------|---------|------------|-------|
| **Categories & Operations** | Move by row: Down from Photo/Web reaches Business/Data Manager | Move by 1, across rows | — (arrows select) |
| **Tools** | Move through list | - | Run tool (as clicking its name); **Shift+Enter** opens its window |
| **Tracker (grid)** | Move by row | Move by 1 | Open project folder |
| **Tracker (list)** | Move 1 row | — | Open project folder |
| **Overview** | Move through the list; in the Qt Quick hub Down from its end goes to your websites | Previous / next category (All first; last in the Qt Quick hub), or website | Qt Quick hub: open its folder (**Shift+Enter**: More, with *Show in its category*). Tk hub: show the project in its category, selected (**G**: its folder). Both: (**F**: star, **Ctrl+I**: its full record, **Backspace**: back here, **D**: into its Selected Project panel) |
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
| **Shift+B** | Business |
| **Shift+D** | Data Manager |
| **Shift+O** | Overview (what you are working on, across every category) |

### Quick Actions (when category is selected)

| Keys | Action |
|------|--------|
| **Ctrl+N** | Create new project |
| **G** or **0** | Open category folder in Explorer |
| **N** or **.** | Open category notes file |
| **/** | Focus search in project tracker |

---

## Panel Navigation Order

```
Left Panel (W/S cycle):        Right Panel:
┌─────────────────────┐       ┌─────────────────────┐
│ [1] CATEGORIES      │  ←A─  │                     │  ←A─  ┌──────────────┐
│     Sandbox + 2x3   │  ─D→  │  [3] PROJECT        │  ─D→  │ [4] SELECTED │
│     OPERATIONS      │       │      TRACKER        │       │     PROJECT  │
│     (2x1, same      │       │                     │       │  (W/S, arrows│
│      arrow grid)    │       │                     │       │   + Enter)   │
├─────────────────────┤       │                     │       │              │
│ [2] TOOLS           │       │                     │       │              │
│     (vertical list) │       │                     │       │              │
└─────────────────────┘       └─────────────────────┘       └──────────────┘
```

Note: Scope (1/2/3) and Status (4/5/6/7) filters are **not** in WASD navigation - they're direct access via number keys.

The project list also syncs itself with the folders on disk shortly after startup and whenever the FastRack window comes back to the front, so a folder made, renamed or moved in Explorer shows up without pressing F5.

---

## Visual Focus Indicators

- **Blue accent bar**: Appears on the left edge of the focused panel (categories & operations, tools, the tracker, or the side panel)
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

There's no keyboard shortcut for this — it's a settings tab. Open `Ctrl+,` → **Startup Apps**.

- Picker pulls from the same `workstation_apps` registry the **Workstation Apps** tab uses; **Browse for file...** adds anything else (.exe, .lnk, .bat, .url).
- Per app you set: enable toggle, monitor, virtual desktop, position mode (maximize / fullscreen / minimized / free), and launch order.
- **Install scheduled task** registers `FastRack_StartupLauncher` (logon-triggered, current-user privilege). **Test now** runs the launcher manually in a visible console.
- **Import legacy Startup folder** pulls in shortcuts from `C:\Users\<you>\Startup\DesktopN\` — useful if you're migrating from the old `1_StartupScript_AppsToDesktop.ps1` workflow. The old script and its scheduled task are not touched; uninstall them yourself once you're happy.
- Config sidecar: `%LOCALAPPDATA%\PipelineManager\startup_apps.json`. Logs: `%LOCALAPPDATA%\PipelineManager\logs\startup_launcher.log`.
