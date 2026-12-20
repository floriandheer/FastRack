# Company billing and project contacts

The application integration is off by default. On Windows the current
PipelineManager profile can opt in with a local `contact-roles-v1.enabled`
marker. Removing or renaming only that marker while FastRack is closed
disables the integration on restart. The explicit environment setting
`FASTRACK_CONTACT_ROLES` overrides the marker (1 enables, 0 disables).
The isolated Hub test sets
`FASTRACK_CONTACT_ROLES=1` inside the disposable child process. The Windows
preview uses synthetic in-memory data. Neither launcher enables live profiles.

## Workflow when enabled

* Use **Clients** in Invoice Manager, **Manage companies and project contacts**
  in Contacts, or **Contacts…** in a project's record (Ctrl+I, or Project record
  in the tracker or a deck).
  Project entry points select the originating project by UUID.
* Choose a company and link the appropriate people. Selecting a person shows
  their other companies. Use **Billing details** to record the company's legal
  name, VAT and address. Review the initial name inherited from the project
  client. Personal VAT and address details are never copied over by association.
* Set a billing default for the company and a contact for any selected project.
  These assignments are independent. Unlinking removes the person's roles at
  the selected company. Deleting a contact removes all their active roles.
* On a client project, **Invoice** (the side button, or the workflow's
  Invoice step) opens a draft invoice for that project in its own window.
  Personal projects are never invoiced. A project with no real client yet
  (older photography projects were registered as client "Photo") first asks
  who it is for and saves that client on the project; its folder is not renamed.
  When nobody can be picked as the recipient, the contacts window opens on the
  project instead. You can also use **Create invoice** there, or **Bill a client**
  from manual Compose.
* The recipient is the project's contact, else the company's billing default,
  else the sole linked person. With several people and none of those set,
  explicitly select a linked person. The recipient dropdown changes this invoice
  only. Review the project line, price and tax rate before generation. Reset
  clears the binding.
* Generating a project's invoice puts a shortcut to the filed PDF in the project
  (a top-level Outgoing folder, else `_LIBRARY`), which ticks its Invoice step,
  then closes the window with the project still selected. Debug-mode invoices
  are not linked.
* New client photography projects record their client in the project database;
  the folder keeps its `Date_Location_Activity` name.
* Unbound manual invoices and WooCommerce orders retain their existing workflows.

## Storage and rollout

Opening the enabled manager creates additive tables in the current invoice
registry for ID links, roles, and company billing details. No contact is inferred
from a display name. Project and client IDs belong to the paired project profile.
Use one project profile per registry. Invoice reservation and its links share
one transaction. Invoice customer fields remain snapshots. No project folder,
specification file or historic invoice needs rewriting.

Disabling the feature hides the integration on restart. It does not erase
data or undo schema creation. Existing associations are never backfilled by name.
The offline tests in [the context lab](../tests/lab/README.md) cover application
startup, creation, restart, removal and rejected invoice reservations. The
[Windows checks](../tests/lab/WINDOWS.md) also exercise the application picker
and composer on RAM-only stores.
