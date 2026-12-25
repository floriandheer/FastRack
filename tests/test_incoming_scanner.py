"""The Incoming section of Business opens without waiting for the package that reads PDFs."""

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_opening_the_incoming_scanner_does_not_import_invoice2data():
    code = ("import sys; sys.path[:0] = [r'%s', r'%s']\n"
            "import invoice_manager.incoming_scanner as s\n"
            "print('invoice2data' in sys.modules, 'dateparser' in sys.modules)"
            % (REPO_ROOT, REPO_ROOT / "modules"))
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert out.stdout.split() == ["False", "False"], out.stderr
