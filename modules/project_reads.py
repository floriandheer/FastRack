"""Background project reads shared by Explorer and Overview."""
from copy import deepcopy
import logging
import queue
import threading


def _read(results, read, token, snapshot, paths):
    try:
        result = read(snapshot, paths)
    except Exception:
        logging.getLogger(__name__).exception("Could not read project details")
        result = None
    results.put((token, snapshot, result))


class SelectionReader:
    """Coalesce rapid navigation and deliver only the latest result on Tk.

    One slow drive may hold a worker while a second reads the new selection.
    Further requests replace a single pending snapshot. Workers receive a
    module-level reader and plain data, never the Tk owner or its callback.
    """

    def __init__(self, owner, read, apply):
        self.owner = owner
        self.read = read
        self.apply = apply
        self.results = queue.SimpleQueue()
        self.token = 0
        self.workers = 0
        self.pending = None
        self.poll_job = None

    @property
    def busy(self):
        return self.poll_job is not None or self.pending is not None or self.workers > 0

    def cancel(self):
        self.token += 1
        self.pending = None

    def request(self, project, paths):
        self.token += 1
        self.pending = (self.token, deepcopy(project), paths)
        if self.poll_job is None:
            self.poll_job = self.owner.after(0, self._poll)

    def _poll(self):
        self.poll_job = None
        while True:
            try:
                token, snapshot, result = self.results.get_nowait()
            except queue.Empty:
                break
            self.workers -= 1
            if token == self.token and result is not None:
                self.apply(snapshot, result)
        if self.pending is not None and self.workers < 2:
            args = (self.results, self.read, *self.pending)
            self.pending = None
            self.workers += 1
            threading.Thread(target=_read, args=args, daemon=True).start()
        if self.workers and self.poll_job is None:
            self.poll_job = self.owner.after(8, self._poll)
