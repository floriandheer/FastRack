# FastRack context lab

For the interactive [Windows preview](WINDOWS.md), double-click **FastRack Preview.cmd** at the repository root.

This is a test-only implementation of the six roadmap stages. The normal Hub
does not import these modules. No production switch or live migration is provided.

## Run the complete rehearsal

From the repository root on Windows with WSL2 Ubuntu 24.04 x86-64, run

```powershell
wsl -d Ubuntu --exec bash tests/lab/run.sh
```

The command takes no profile arguments. It requires unprivileged user namespaces,
Git, Python 3.12 and the Noble package index. Setup downloads distro packages
into a new temporary directory using apt and removes the downloads on exit.
No packages are installed. Package availability depends on the Ubuntu mirrors.
Application execution is offline. The script starts private user, network,
mount, IPC and PID namespaces and builds a temporary RAM filesystem with
Python, runtime libraries, Xvfb, fonts, source and UI resources. It changes
root, drops capabilities and starts a private display. Only /dev/null is bound
from the host. No Windows mounts, profile directories, production settings,
database files, snapshots, Docker socket or desktop session are provided.
The standalone Python baseline in ../phase0.py also runs inside this environment.

The lab runs automatically and exits. Its windows are on the virtual display.
The check driver uses the synthetic branch of the existing Tk rehearsal with
an empty seed. The test creates a fresh project store, registry and portable
identities, then runs the journeys and reopens the same synthetic profile in
a second Python process before the RAM filesystem disappears. Failure stops
the run. There is no fallback to the local application.

## Preview behavior

* **Navigation** uses separate window histories and retained Tk views. Ctrl+B
  temporarily shows Business. Ctrl+I opens the selected project's records.
  Back and Alt+Left return within the originating history. Uncommitted forms
  are scoped to the origin and record IDs for this session. Closing the lab
  discards them. Explicit Save draft uses the synthetic registry.
* **Relationships** use the existing project/client UUIDs, registry row IDs and
  store-qualified external order keys. A single indexed edge supports both
  directions. Project-to-client ownership stays in the project database.
  Review links suggests matches for manual confirmation, including ambiguous
  contacts and Woo references. The lab never merges folders.
* **Business** uses the actual composer, contact registry and Outgoing list.
  A connection-local SQLite trigger attaches the related records in the same
  transaction as the invoice reservation. The injected interruption deliberately
  produces five registry retry warnings. The test checks the sequence and row
  count after rollback. Floating uses Tk window management on the same frame.
* **Tools** exchange versioned JSON through standard input/output. A standalone
  child rechecks folder identity and client ownership. Static publishing uses
  synthetic site settings with an intentionally stale previous site. Channels
  checks the active project and channel. Webshop resolves a product path only.
  No publisher commits, PDF rendering, Woo writes, printing or external workers
  are exercised. Tool results are revalidated on return.
* **Adoption rehearsal** compares an existing synthetic invoice before and after
  schema creation, checks rollback and reapplication on in-memory copies, then
  verifies draft contents and reciprocal links after restart. The only opt-in
  is the lab driver. Omitting it leaves the original rehearsal unchanged.

## Boundaries

The adapters are an isolated preview, not production entry points. Tests run
on Linux Tk with a virtual display. Native Windows window management, concurrent
live writers, real destination catalogs, actual backup restoration and live
data compatibility remain unverified. The lab never reads a real snapshot.
A future deployment would need separate authorization and platform testing.
