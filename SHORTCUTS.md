# FastRack keyboard shortcuts

**Start with Ctrl+K.** Type a project name or a task, check the highlighted result and press **Enter**. Press **Esc** to leave without running it.

| I want to… | Jump to |
| --- | --- |
| Get around | [Search](#search) · [Go to a page](#go-to-a-page) · [Move between panels](#move-between-panels) |
| Work on a project | [Select and open projects](#select-and-open-projects) · [Filter projects](#filter-projects) · [Create a project](#create-a-project) · [Write notes](#write-notes) |
| Switch workspaces | [Overview](#overview) · [Sandbox](#sandbox) · [Business and Data Manager](#business-and-data-manager) |
| Run a task | [Tools](#tools) · [Jobs](#jobs) · [Menus and dialogs](#menus-and-dialogs) |
| Configure FastRack | [Settings](#settings) · [Windows and help](#windows-and-help) |

**Where the keys work.** The panel with keyboard focus gets the arrows and **Enter**. While typing, letters and numbers go into the field. Check the bottom bar for actions available in the current view.

**On a Mac**, use **⌘** for **Ctrl**, **⌥** for **Alt** and **⌫** for **Backspace**. Use **⌘R** or **F5** to refresh and **⌃⌘F** for fullscreen.

## Search

| Keys | Where | Action |
| --- | --- | --- |
| **Ctrl+K** | Hub and pop-out windows | Open or close the search box. Finish or cancel a new project or modal form first. |
| **↑ / ↓** | Search results | Move one result. **Page Up / Page Down** moves eight. |
| **Enter** | Search results | Use the highlighted result. A project opens in its category. A tool may run immediately. |
| **Shift+Enter** | Search results | Use the alternate action shown below the results, such as opening a project's folder. If none is shown, this works like **Enter**. |
| **Esc** | Search results | Close search. |
| **/** or **Ctrl+F** | Projects, Sandbox, Settings and searchable Business sections | Focus the local search field. |
| **/** | Tool list with a visible search box | Search that tool's rows. |
| **Enter** or **↓** | Project or Sandbox search field | Return to the results with the filter applied. **Esc** clears the filter and returns. |

Try `bakery` for a project, `dev bakery` for a tool on that project, `new dj` for a project form, or `stop` for running jobs. An empty search lists recent jobs first. **Ctrl+K** followed by **Enter** can repeat the last job immediately.

## Go to a page

| Keys | Page | Keys | Page |
| --- | --- | --- | --- |
| **Shift+O** | Overview | **Shift+S** | Sandbox |
| **Shift+V** | Visual | **Shift+R** | Realtime |
| **Shift+A** | Audio | **Shift+P** | Physical |
| **Shift+H** | Photo | **Shift+W** | Web |
| **Shift+B** | Business | **Shift+D** | Data Manager |

A page shortcut puts focus on the sidebar. Press **D** to move into the page. For example, press **Shift+W**, then **D**, then use **↑ / ↓** to select a Web project.

Moving past categories with **↑ / ↓** keeps your original project selected for Sandbox and Business. The bottom bar says *Still with …*. Entering another category with **D**, **→**, a page shortcut or a click changes that selection.

## Move between panels

| Keys | Action |
| --- | --- |
| **W** | Go to the sidebar with the category icons. From the adjacent list, leave its preview first. |
| **S** | Go to the list of tools or sections beside the sidebar. Unfold it if needed. |
| **↑ / ↓** | Browse categories or preview rows in the adjacent list. |
| **→** | From the category icons, enter the adjacent list. |
| **←**, **W** or **Esc** | From that list, return to the category icons. |
| **D** | Move into the main page. Press again to enter the details panel if it has actions. |
| **A** | From details, return to the page. From the page, return to the last active sidebar panel. |
| **Q** | Hide or show the list beside the category icons. |
| **E** | Hide or show the details panel on the right. |
| **↑ / ↓** or **W / S** | In details, move through actions. **← / →** moves between actions on the same row. |
| **Enter** or **Shift+Enter** | In details, use the focused action or its right-click action. |
| **Esc** | Leave the details panel. |
| **Backspace** | Follow the return destination in the bottom bar. From an open tool, go back to the page. |

## Select and open projects

| Keys | Action |
| --- | --- |
| **↑ / ↓** | Move one row. In grid view, **← / →** moves one project. |
| **Home / End** | Select the first or last project in the filtered list or grid. |
| **Shift+↑ / ↓** | Extend the selection by row. In grid view, **Shift+← / →** extends it one project at a time. |
| **Ctrl+click** or **Shift+click** | Toggle one project in a selection or select a range. |
| **T** | Switch between list and grid. |
| **Enter** | Open the selected project's folder. |
| **G** or **0** | Open the category folder. The Archive filter uses its archive folder. |
| **Shift+Enter** or **Menu** | Open **More** for the selected project. |
| **R** | Run the green action shown for the selection. This can open a file, start a tool or ask to archive a completed project. |
| **F** | Star the selected projects for Overview. If all are starred, remove their stars. |
| **Ctrl+I** | Open the selected project's full record. |
| **Ctrl+D** | Open a small, always-on-top window with the project's tools. **Esc** closes it. |
| **Shift+C** | Open Compose. A selected client project supplies the client and project name. [Set up Business first](docs/CONFIGURATION.md#business-and-invoices). |

## Filter projects

These keys work on category project pages. Scope and status are separate. Press **3**, then **7** to include every scope and status. Clear any search text separately.

| Filter | Keys | Choices in key order |
| --- | --- | --- |
| Scope | **1**, **2**, **3** | Personal, Work, All |
| Scope | <kbd>&#96;</kbd> (backtick) | Cycle through Personal, Work and All |
| Status | **4**, **5**, **6**, **7** | Active, Sandbox, Archive, All |

**5** filters the current category to sandbox projects. **Shift+S** opens the Sandbox file browser.

## Create a project

| Keys | Action |
| --- | --- |
| **Ctrl+N** | With one project category selected, open **New project**. In Sandbox, focus the quick project name instead. |
| **Ctrl+1** through **Ctrl+9** | Choose a project type by position. The client, project name, date and notes carry over where applicable. Check type-specific fields again. |
| **↓**, then **↑ / ↓** | In **Client**, show suggestions and move through them. |
| **Enter** or **Tab** | Accept a highlighted client. **Esc** dismisses suggestions and keeps what you typed. |
| **Tab / Shift+Tab** | Move to the next or previous field. |
| **Ctrl+Enter** | Create the project. **Enter** in the **Project** field also submits the form. |
| **Esc** | Close the form without creating a project. |

## Write notes

| Keys | Action |
| --- | --- |
| **N** | Edit the selected item's note when its panel has one. Otherwise, open the category notes file. |
| **.** (period) | Open the category notes file directly. |
| **Ctrl+B** | Bold in the note editor. |
| **Ctrl+I** | Italic in the note editor. Outside the editor, this opens the project record. |
| **Ctrl+Shift+X** | Strikethrough. |
| **Enter** | Continue a list. Press again on an empty item to end the list. |
| **Ctrl+Z** | Undo an edit. |
| **Click** on a link | Open a web address, mail address or folder. |
| **Ctrl+S** | Save the note immediately. |
| **Esc** | Leave the editor and save changes. |

## Overview

| Keys | Action |
| --- | --- |
| **↑ / ↓** | Select a project. Press **↓** after the last project to reach websites, then **↑** to return. |
| **← / →** | Switch categories on the board or move between websites in the website row. |
| **Enter**, **G** or **0** | Open the selected project's folder. |
| **F**, **R**, **Ctrl+I**, **Ctrl+D** | Star, run the green action, open the record or pop out the project's tools. |
| **Shift+Enter** | Open **More**. Choose **Show in its category**, then use **Backspace** to return to Overview. |

## Sandbox

| Keys | Action |
| --- | --- |
| **Shift+S** | Open the selected project's category sandbox. Press again to reach the general sandbox. |
| **Ctrl+N**, name, **Enter** | Create a quick project. **Esc** clears the name and cancels pending additions. |
| **T** | Switch between list and grid. |
| **Arrows** | Move in the grid. In the list, use **↑ / ↓** to select, **→** to expand and **←** to collapse or select the parent. |
| **Enter** | Open a file or project folder. For ordinary folders, enter in grid view or expand and collapse in list view. |
| **Alt+↑** | Go up a folder in an unfiltered grid or select the parent in list view. |
| **Ctrl+E** | Reveal the selection in the system file manager. |
| **G** or **0** | Open the sandbox root folder. |
| **R** or **Shift+Enter** | Run the selected item's green action or open **More**. |

## Business and Data Manager

| Keys | Where | Action |
| --- | --- | --- |
| **Shift+B** or **Shift+D** | Anywhere | Open its first page, also from another of its pages. **←** from the list does the same. |
| **← / →** | Business page | Switch sections before entering the section's controls. |
| **↓** or **Enter** | Business page | Focus the section's list. **Esc** returns to page navigation. |
| **Ctrl+D** | Business | Move Business into its own window or put it back in the hub. |
| **R** | Outgoing invoices | Run the selected invoice's green action. |
| **Ctrl+A** | Contacts, when importing project clients | Select all candidates. **Enter** adds the selected clients as contacts. |
| **Enter** or **Esc** | Invoice line item dialog | Accept the item or cancel the edit. |
| **Arrows** | Data Manager | Move through the rows of the page: what needs a look, Collections, Software or Hardware. |
| **Enter** | Data Manager | Edit the selected row. |
| **N** | Data Manager | Write in its note. It saves by itself; **Esc** goes back to the rows. |
| **Shift+Enter** | Dataset list | Open **More** for the selection. |
| **G** or **0** | Hardware | Open the hardware folder. |

## Tools

In the sidebar, **↑ / ↓** previews a tool. **Enter** can run it immediately. Use **Shift+Enter** to open its controls first. **D** moves into an embedded preview.

| Keys | In an open tool |
| --- | --- |
| **↑ / ↓**, **Page Up / Page Down**, **Home / End** | Move by row, by page or to the first or last row. |
| **Space** | Toggle a row in a selectable list. |
| **Ctrl+A** | Select all or none in a multi-select list. |
| **← / →** | Switch modes when offered, such as export and import. |
| **Enter** | Open the highlighted row where supported. From search, **Enter** or **↓** returns to the list. |
| **← / →** | In Display Profiles, go to the other monitor. |
| **Shift+Enter** | Open **More** in a tool that has it, such as Display Profiles. |
| **R** or **Ctrl+Enter** | Run the tool's main action. Check the button label before pressing it. After an export in Traktor Music Sync or Traktor Playlist Sync it is *Sync to drive*. |
| **Ctrl+D** | Pop the tool out into a separate window or put it back. |
| **Esc** | Return to the list from a field. From the list, close the tool. |

## Jobs

| Keys | Action |
| --- | --- |
| **J** | Open the jobs panel when a job is available. Press again for the next job. |
| **Tab / Shift+Tab** | Next or previous job. |
| **← / →**, then **Enter** | Choose and use a job action, such as **Stop** or **Run again**. |
| **↑ / ↓**, **Page Up / Page Down**, **Home / End** | Scroll output in small steps, by page or to either end. |
| **Esc** | Close the panel. The job continues. |

## Menus and dialogs

| Keys | Where | Action |
| --- | --- | --- |
| **↑ / ↓**, then **Enter** | More | Choose and run an action. **Shift+Enter** uses its alternate action when available. |
| **← / →** or **Tab**, then **Enter** | Confirmation dialog | Choose a button and confirm it. |
| **Ctrl+Enter** | Edit form | Save the form. |
| **Esc** | Menu or dialog | Close or cancel. |

## Settings

| Keys | Action |
| --- | --- |
| **Ctrl+,** | Open Settings. |
| **↑ / ↓** | Move between sections in the navigation list. |
| **→**, **Enter** or **Tab** | Move into the selected section. Use **Tab / Shift+Tab** between controls. |
| **Space** or **Enter** | Toggle a checkbox or press a focused button. |
| **← / →** | Change a choice in a row of options. |
| **Ctrl+Z** | Undo the last settings change from section navigation. |
| **Esc** | Discard an unfinished field edit, return to section navigation, clear a search or close Settings. |

## Windows and help

| Keys | Action |
| --- | --- |
| **F1** | Open this guide from the hub, Business window or tool window. |
| **F5** | Refresh the current page or tool. Projects and Overview rescan folders on disk. |
| **Ctrl+L** | Open the logs folder. |
| **F11** | Toggle fullscreen on Windows and Linux. |

[First project](docs/QUICK_START.md) · [Configuration](docs/CONFIGURATION.md) · [Back to the README](README.md)
