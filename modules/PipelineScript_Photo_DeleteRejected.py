"""Delete the photos you rejected in Darktable: the RAW file, the JPG and everything else with the same name (shared_rejected.py).

FastRack starts it with what to delete (shared_job.order): the shots chosen on its page, or shots=None for all of them, which is the
red button in a photo project's panel. Started in another way it only says what there is.
"""
import os
import sys

import shared_job
from shared_job import many
from shared_logging import setup_logging
from shared_message import show_message
from shared_rejected import find_rejected
from shared_trash import BIN, TrashError, to_trash

TITLE = "Delete rejected photos"
AT_ONCE = 40            # shots. Stop only comes between two groups, so that no shot is left half deleted


def delete(shots, logger):
    """Returns the shots of which something is still there, with why. Raises shared_job.Stopped and TrashError.

    The rejected picture goes after the others and its sidecar last. When one can't be moved, the reject is still there next time."""
    left = {}

    def move(shots, files_of):
        shots = [s for s in shots if s.key not in left]
        owner = {os.path.abspath(f): s for s in shots for f in files_of(s)}
        failed = dict(to_trash(list(owner))) if owner else {}
        for path, shot in owner.items():
            if path in failed:
                left[shot.key] = failed[path]
                logger.warning(f"{path}: {failed[path]}")
            else:
                logger.info(f"To the {BIN}: {path}")

    for start in range(0, len(shots), AT_ONCE):
        shared_job.progress(start, len(shots))
        group = shots[start:start + AT_ONCE]
        move(group, lambda s: s.others)
        move(group, lambda s: s.marked)
        move(group, lambda s: s.sidecars)
    shared_job.progress(len(shots), len(shots))
    return left


def run_order(wanted):
    logger = setup_logging("photo_delete_rejected")
    shared_job.on_stop(seconds=60)
    try:
        there = find_rejected(wanted["folder"])         # again: you may have changed your mind in Darktable since
    except OSError as e:
        shared_job.problem(f"The folder can't be read: {e.strerror or e}")
        return 1
    if wanted["shots"] is None:
        shots = [s for s in there if not s.keep]
        skipped, why = len(there) - len(shots), "left alone: open the tool to see why"
    else:
        shots = [s for s in there if s.key in set(wanted["shots"])]
        skipped, why = len(wanted["shots"]) - len(shots), "left alone: changed since you chose"
    try:
        left = delete(shots, logger)
    except TrashError as e:
        shared_job.problem(str(e))
        return 1
    except shared_job.Stopped:
        shared_job.result(f"Stopped. What was deleted is in the {BIN}")
        return 1
    shared_job.result(f"{many(len(shots) - len(left), 'rejected photo')} moved to the {BIN}"
                      + (f", {len(left)} could not be moved. Close Darktable and try again" if left else "")
                      + (f", {skipped} {why}" if skipped else ""), attention=bool(left or skipped))
    return 0


if __name__ == "__main__":
    order = shared_job.order()
    if order is not None:
        sys.exit(run_order(order))
    folder = sys.argv[1] if len(sys.argv) > 1 else ""
    count = len(find_rejected(folder)) if os.path.isdir(folder) else 0
    show_message(TITLE, f"{many(count, 'photo')} in this folder {'is' if count == 1 else 'are'} rejected in Darktable.\n\n"
                        "To delete them, open the photo project in FastRack.")
