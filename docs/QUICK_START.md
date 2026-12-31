# Create your first FastRack project

[Install and open FastRack](INSTALLATION.md) first. In this walkthrough you'll create a Web project for a fictional bakery, inspect its folders and open an invoice draft. You can do all three without a web server or hosting account.

## 1. Choose where projects go

Open **Settings → Paths** (**Ctrl+,** opens Settings). On a Mac, use **⌘** in place of **Ctrl**.

For a first try, create two empty folders called `Active` and `Archive` somewhere you can write, such as a `FastRack Demo` folder in Documents.

| Setting | What to choose |
| --- | --- |
| **Active drive** | The full path to `Active`, or the Windows drive letter already mapped to it. |
| **Active folder** | The full path to the same `Active` folder. |
| **Archive folder** | The full path to `Archive` for finished work. |

Settings save automatically. Scroll to **Folder of each category** and check that **Web** points inside your chosen folder. If it still shows an unfamiliar drive letter, check **Active drive** as well as **Active folder**.

## 2. Create Bakery website

1. Click **Web** in the left sidebar, then **New project** (**Ctrl+N**).
2. Leave **Personal** unchecked so you can try invoicing. Enter `Example Bakery` under **Client** and `Bakery website` under **Project**.
3. Check **Folder** and the preview. Use **Browse…** if you need to change the destination.
4. Click **Create project**. This creates real folders and adds the project to FastRack.

FastRack selects the new project. Open its folder and look for these directories from the [Web template](../templates/web_structure.txt).

```text
00_Incoming/
01_Design/
02_Development/
    public/
    src/
03_Publish/
_LIBRARY/
```

This is part of the folder tree. The software you select can add more folders.

## 3. Use the selected project

- **Find it again.** Press **Ctrl+K**, type `Bakery website` and select the project result. Press **Enter**.
- **See available actions.** Right-click the project or press **Shift+Enter**. Press **Esc** to close the menu.
- **Try the Sandbox.** Press **Shift+S**. FastRack opens the Web sandbox because your selected project is in **Web**. Press **Backspace** to return to **Bakery website**.

## 4. Try an invoice draft (optional)

[Set up Business](CONFIGURATION.md#business-and-invoices) if this is your first invoice. In **Web**,
select **Bakery website** and press **Shift+C**. FastRack fills in the client and project name for you.

<img src="project-comes-along.png" width="640" alt="Bakery website selected in Web, followed by the invoice draft with the same client and project name">

Check that your draft shows **Example Bakery** and **Bakery website**. You can stop here without issuing an invoice.

## If something looks different

- **No New project button?** Select **Web** in the sidebar. **Overview** shows work across categories, and **Sandbox** creates quick projects.
- **Project missing from the list?** Clear the search and check the scope and status filters. **3** shows all scopes and **7** shows all statuses when you're outside a text field.
- **A job failed?** Press **J** and click the job in the bottom bar to read its output.

[Keyboard shortcuts](../SHORTCUTS.md) · [Configure FastRack](CONFIGURATION.md) · [Set up profile backups](PROFILE_BACKUP.md) · [Back to the README](../README.md)
