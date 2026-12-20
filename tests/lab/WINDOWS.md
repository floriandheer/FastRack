# FastRack Preview on Windows

Double-click **FastRack Preview.cmd** at the repository root. This launcher
uses the installed C:\Python313 runtime. It does not install dependencies or
start the operational Hub. The window says **Synthetic data** across the top.
Closing the main window resets the session. Use only made-up details.

| Try | Where |
| --- | --- |
| Open an invoice from a project | Double-click Spring campaign and follow the invoice link. Continue the draft and edit a line item. |
| Keep work in progress | While composing, edit Billing contact, save and go back. The open form retains its own billing snapshot. |
| Compare projects | Open a Studio website deck, then select Night sessions. Choose Preview publishing in each window. |
| Manage an order | Business → Orders → DEMO-101. Start an invoice or open the linked project. |
| Link a company and a person | Business → Clients → North Studio → Manage contacts. Filter for Mira Chen and click Link selected. Under Contacts, use Manage clients for the reverse direction. |
| Set the company default | In Manage contacts, select a linked contact and click Set selected as billing default. Clear it to choose each time when multiple contacts are linked. |
| Assign the project contact | Select Studio website in Projects, then Project contact. Assign Mira Chen. This affects only this project. Manage company contacts lets you link another person first. |
| Override billing once | In a new invoice, change Recipient for this invoice. The company default stays unchanged. Unlinking a contact clears their roles only at that company. |
| Choose an invoice recipient | Create a new invoice for Studio website. Select Mira Chen. The company supplies the billing name, address and VAT number. Mira supplies the email address. Unlinking her leaves previous invoices intact. |
| Test a name collision | Review links offers two synthetic email addresses for Twin Studio. Confirm one, then invoice Summer lookbook. |
| Verify identity | Rename or archive a project. Find its invoice in Business and return through the project link. |
| Float Business | Filter invoices and float Business. Return to the tracker, then dock Business with the same button. |
| Start fresh | Close the main window and relaunch. Separate launches also have independent data. |

Ctrl+B switches between Business and Projects. Alt+Left goes back on a record
page. **Try these workflows** is available inside the preview.

The Windows harness shares the lab's context, navigation and composer code.
It loads selected local Python sources and Tk, uses only in-memory SQLite
stores and blocks audited file, network, process and additional database
operations during the exercise. Project folders and publication targets are
labels. Issuing an invoice changes a synthetic status only. No PDFs, backups,
external programs, credentials or profile files are used. This is a restricted
test harness, not a Windows VM or an isolation boundary for untrusted code.

To run the native smoke checks without keeping a session open, use
`C:\Python313\python.exe -I -S -B tests\windows_preview.py --check` from the repository root.
