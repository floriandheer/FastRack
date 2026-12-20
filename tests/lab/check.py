"""Run exclusively inside the offline lab."""
import ctypes
import os
from pathlib import Path
import socket
import sys

def isolation():
    assert sys.dont_write_bytecode and (len(sys.argv) > 1 or (sys.flags.isolated and sys.flags.no_site))
    assert Path.cwd() == Path("/app") and (Path.home() == Path("/home/demo") or Path.home().parent == Path("/tmp"))
    assert not any(Path(p).exists() for p in ("/mnt", "/proc", "/sys", "/run", "/root"))
    assert socket.if_nameindex() == [(1, "lo")]
    libc = ctypes.CDLL(None)
    assert libc.prctl(39, 0, 0, 0, 0) == 1
    assert all(libc.prctl(23, i, 0, 0, 0) == 0 for i in range(41))
    print("PASS offline jail, no host mounts, no capabilities", flush=True)

if not __debug__:
    raise RuntimeError("Assertions required")
isolation()
sys.path[:0] = ["/app", "/app/modules", "/app/tests", "/app/tests/lab"]
import rehearse_project_ui as ui
if len(sys.argv) == 1:
    ui.rehearse(driver=__file__)
else:
    assert sys.argv[1] == "--child"
    os.environ["FASTRACK_CONTACT_ROLES"] = "1"
    def preview(*args):
        from journeys import run
        run(*args)
    ui.exercise(sys.argv[2], Path(sys.argv[3]), after_sync=preview)
