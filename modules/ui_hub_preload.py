"""
UI Hub Preload - automatic project sync and building panels ahead of use.
"""

import time
import threading

from ui_pipeline_categories import PIPELINE_CATEGORIES
from ui_hub_right_panel import _invoice_manager_class
from shared_logging import get_logger

logger = get_logger("pipeline")


class HubPreloadMixin:
    """Auto-sync on window activation, and idle-time building of tools pages and panels."""

    AUTO_SYNC_DELAY_MS = 1000
    REOPEN_WATCH_DELAY_MS = 4000

    def _start_reopen_watch(self):
        def work():
            try:
                import startup_apps_manager as sam
                ok, detail = sam.start_reopen_watch()
                logger.info("Reopen watch: %s", detail)
            except Exception:
                logger.exception("Could not start the reopen watch")

        threading.Thread(target=work, daemon=True).start()

    AUTO_SYNC_MIN_GAP_S = 5.0

    def _on_window_activate(self, event=None):
        if event is not None and event.widget is not self.root:
            return  # <Activate> reaches every child through the root's tag
        self._auto_sync_projects()
        # Back from Darktable, Explorer, ...: the selected project may have
        # moved on a step.
        tracker = getattr(self, "project_tracker", None)
        if tracker is not None and hasattr(tracker, "refresh_progress"):
            try:
                tracker.refresh_progress()
            except Exception:
                logger.exception("Could not refresh the project's progress")
        # The board reads folders again when its last read is old.
        try:
            self._refresh_overview_if_showing()
        except Exception:
            logger.exception("Could not refresh the Overview board")

    def _auto_sync_projects(self):
        """Background project sync, at most every AUTO_SYNC_MIN_GAP_S."""
        tracker = getattr(self, "project_tracker", None)
        if tracker is None or not hasattr(tracker, "sync_projects"):
            return
        now = time.monotonic()
        if now - self._last_project_sync < self.AUTO_SYNC_MIN_GAP_S:
            return
        if getattr(tracker, "view_state", "PROJECT_LIST") != "PROJECT_LIST":
            return  # don't redraw under the creation form
        self._last_project_sync = now

        def synced(stats):
            if stats and any(stats.values()):
                self._refresh_overview_if_showing()
        tracker.sync_projects(on_done=synced)

    PRELOAD_START_MS = 300
    PRELOAD_GAP_MS = 5        # between slices, so input gets handled in between

    def _preload_jobs(self):
        """(label, done?, start) for everything worth building ahead, in
        order. start() returns a generator: one slice per step, its return
        value handed to the job's finish()."""
        # The operations first: Data and Business are the costliest first
        # visits, and S + an arrow reaches them within a second of startup.
        jobs = [(("data",), lambda: self.data_apps is not None, self._data_apps_builder)]
        for key in list(self.OPERATIONS_ORDER) + list(self.CATEGORY_ORDER):
            if key in PIPELINE_CATEGORIES:
                jobs.append((("tools", key),
                             lambda k=key: ((k,) in self._tools_pages
                                            or len(self._tools_pages) >= self.TOOLS_PAGE_CACHE_SIZE),
                             lambda k=key: self._tools_page_builder([k])))
        jobs.append((("sandbox",), lambda: self.sandbox_browser is not None,
                     lambda: self._single_step(lambda: self._ensure_sandbox_browser(quiet=True))))
        # Business last: its UI can't be built in slices (~0.3 s), so it
        # waits for a quiet moment (see QUIET_JOBS). Its WooCommerce monitor
        # and invoice scan only start when Business is first shown.
        jobs.append((("business",),
                     lambda: (self.invoice_manager is not None or self._invoice_manager_failed
                              or self._detached_invoice_window is not None),
                     self._invoice_manager_builder))
        return jobs

    # Jobs that run as one long step: only after this long without input.
    QUIET_JOBS = {("business",)}
    QUIET_MS = 500

    def _note_user_input(self, _event=None):
        self._last_input = time.monotonic()

    def _invoice_manager_builder(self):
        _invoice_manager_class()   # the import: one step
        yield
        self._ensure_invoice_manager(start_workers=False)

    @staticmethod
    def _single_step(fn):
        fn()
        return
        yield  # makes this a generator

    @staticmethod
    def _run_to_end(gen):
        """Run a builder generator to the end; return its return value."""
        while True:
            try:
                next(gen)
            except StopIteration as stop:
                return stop.value

    def _preload_step(self):
        """Run one slice of the current preload job, then schedule the next."""
        job = self._preload_job
        if job is None:
            for label, done, start in self._preload_jobs():
                if label in self._preload_failed or done():
                    continue
                job = self._preload_job = {"label": label, "gen": start()}
                break
            else:
                return  # everything is built
        if job["label"] in self.QUIET_JOBS:
            idle_ms = (time.monotonic() - self._last_input) * 1000
            if idle_ms < self.QUIET_MS:
                self.root.after(int(self.QUIET_MS - idle_ms) + 20, self._preload_step)
                return
        try:
            next(job["gen"])
            # Map the slice's widgets now, so the cost stays in this slice
            self.root.update_idletasks()
        except StopIteration as stop:
            self._preload_job = None
            self._finish_preload(job["label"], stop.value)
        except Exception:
            logger.exception("Preloading %s failed", job["label"])
            self._preload_failed.add(job["label"])
            self._preload_job = None
        self.root.after(self.PRELOAD_GAP_MS, self._preload_step)

    def _finish_preload(self, label, result):
        if label[0] == "tools":
            key = (label[1],)
            if key in self._tools_pages or len(self._tools_pages) >= self.TOOLS_PAGE_CACHE_SIZE:
                result["frame"].destroy()  # visited meanwhile, or no room
                return
            self._tools_pages[key] = result
            # Least recently used: real visits stay ahead of it.
            self._tools_pages.move_to_end(key, last=False)

    def _finish_pending_preload(self, label):
        """If the preload is part-way through `label`, finish it right now
        (someone is about to show it)."""
        job = self._preload_job
        if job is not None and job["label"] == label:
            self._preload_job = None
            try:
                self._finish_preload(label, self._run_to_end(job["gen"]))
            except Exception:
                logger.exception("Preloading %s failed", label)
                self._preload_failed.add(label)

    def _cancel_pending_tools_preload(self):
        job = self._preload_job
        if job is not None and job["label"][0] == "tools":
            self._preload_job = None
            job["gen"].close()
