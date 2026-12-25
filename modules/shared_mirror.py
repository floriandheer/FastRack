"""One folder made the same as another: what that changes, and doing it. What the other one has too much goes to the Recycle Bin.

    plan = compare(here, there, skip_folders=("Cache",), skip_files=("*.log",))
    copied, deleted, failed = mirror(plan)      # progress and Stop go through shared_job
"""
import fnmatch
import os
import shutil
from dataclasses import dataclass, field
from typing import List, Sequence, Tuple

import shared_job
from shared_trash import TrashError, to_trash


@dataclass
class Plan:
    src: str
    dst: str
    copies: List[Tuple[str, int, bool]] = field(default_factory=list)   # (path inside src, size, it replaces another version)
    gone: List[str] = field(default_factory=list)                       # paths inside dst that src doesn't have
    same: int = 0


def _files(folder, skip_folders, skip_files):
    """{path inside it: its stat}. The names to skip are looked at without capitals, as Windows does. Raises when a folder can't be read:
    what isn't seen would be deleted on the other side."""
    skip_folders, skip_files, out = {n.lower() for n in skip_folders}, [n.lower() for n in skip_files], {}

    def stop(why):
        raise why
    for at, folders, files in os.walk(folder, onerror=stop):
        folders[:] = [f for f in folders if f.lower() not in skip_folders]
        for name in files:
            if not any(fnmatch.fnmatchcase(name.lower(), pattern) for pattern in skip_files):
                path = os.path.join(at, name)
                out[os.path.relpath(path, folder)] = os.stat(path)
    return out


def compare(src: str, dst: str, skip_folders: Sequence[str] = (), skip_files: Sequence[str] = ()) -> Plan:
    here, there = _files(src, skip_folders, skip_files), _files(dst, skip_folders, skip_files) if os.path.isdir(dst) else {}
    plan, known = Plan(src, dst), {os.path.normcase(name): stat for name, stat in there.items()}
    for name, stat in sorted(here.items()):
        old = known.pop(os.path.normcase(name), None)
        if old is not None and old.st_size == stat.st_size and abs(old.st_mtime - stat.st_mtime) <= 2:     # some disks round to 2 seconds
            plan.same += 1
        else:
            plan.copies.append((name, stat.st_size, old is not None))
    plan.gone = sorted(name for name in there if os.path.normcase(name) in known)
    return plan


def mirror(plan: Plan) -> Tuple[int, int, List[Tuple[str, str]]]:
    """Copies first, so that a stop in between leaves too much and not too little. Returns (copied, deleted, [(path, why it failed)])."""
    copied, failed, total = 0, [], len(plan.copies) + len(plan.gone)
    for i, (name, _size, _old) in enumerate(plan.copies):
        shared_job.progress(i, total, f"{name}  ({i + 1} of {total})")
        to = os.path.join(plan.dst, name)
        try:
            os.makedirs(os.path.dirname(to), exist_ok=True)
            shutil.copy2(os.path.join(plan.src, name), to)
            copied += 1
        except OSError as why:
            failed.append((name, str(why)))
    if not plan.gone:
        return copied, 0, failed
    try:
        left = to_trash([os.path.join(plan.dst, name) for name in plan.gone], lambda done, _all: shared_job.progress(len(plan.copies) + done, total))
    except TrashError as why:
        left = [(os.path.join(plan.dst, name), str(why)) for name in plan.gone if os.path.lexists(os.path.join(plan.dst, name))]
    for folder in sorted({os.path.dirname(os.path.join(plan.dst, name)) for name in plan.gone}, key=len, reverse=True):
        while os.path.normcase(folder) != os.path.normcase(os.path.normpath(plan.dst)) and len(folder) > len(plan.dst):
            if os.path.isdir(os.path.join(plan.src, os.path.relpath(folder, plan.dst))):
                break
            try:
                os.rmdir(folder)            # only when it is empty
            except OSError:
                break
            folder = os.path.dirname(folder)
    return copied, len(plan.gone) - len(left), failed + left
