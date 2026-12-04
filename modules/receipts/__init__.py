"""
Receipts - a drawer of fun things to print on the receipt printer.

Every module in this package is one receipt. To add a new one, drop a
``my_receipt.py`` in here that defines:

    NAME         short title shown in the launcher
    ICON         one emoji for the list
    DESCRIPTION  one line on what comes out
    REROLL       True if every build is different (shows the dice button)
    build(columns: int) -> shared_receipt_printer.Receipt

The launcher (PipelineScript_Sandbox_Receipts) picks it up on its own.
"""

import importlib
import pkgutil
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import List, Tuple

DATA_DIR = Path(__file__).resolve().parent / "data"


@dataclass
class ReceiptScript:
    key: str
    name: str
    icon: str
    description: str
    reroll: bool
    module: ModuleType

    def build(self, columns: int):
        return self.module.build(columns)


def discover(reload: bool = False) -> Tuple[List[ReceiptScript], List[str]]:
    """Every receipt module in this package, sorted by name, plus an error
    line for each module that failed to load (a broken file never takes the
    launcher down). ``reload`` re-reads modules already imported, so edits
    made while the launcher is open show up."""
    if reload:
        importlib.invalidate_caches()
    found, errors = [], []
    for info in pkgutil.iter_modules(__path__):
        if info.name.startswith("_"):
            continue
        full = f"{__name__}.{info.name}"
        try:
            if reload and full in sys.modules:
                mod = importlib.reload(sys.modules[full])
            else:
                mod = importlib.import_module(full)
        except Exception as e:
            errors.append(f"{info.name}.py: {type(e).__name__}: {e}")
            continue
        if not callable(getattr(mod, "build", None)):
            continue
        found.append(ReceiptScript(
            key=info.name,
            name=getattr(mod, "NAME", info.name),
            icon=getattr(mod, "ICON", "🧾"),
            description=getattr(mod, "DESCRIPTION", ""),
            reroll=bool(getattr(mod, "REROLL", False)),
            module=mod,
        ))
    return sorted(found, key=lambda s: s.name.lower()), errors
