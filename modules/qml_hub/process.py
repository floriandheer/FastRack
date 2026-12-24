"""A program that runs without a window, for jobs.py: what it prints, and an end for it and everything it started.

It never outlives FastRack. On Windows its processes are together in a job object, which ends them when FastRack is gone, also
when that was killed. On a Mac they are one group, ended when FastRack closes.
"""
import ctypes
import os
import signal
import subprocess
import sys
import threading
from collections import deque

from shared_logging import get_logger

logger = get_logger("pipeline")
WINDOWS = sys.platform == "win32"
SUSPENDED = 0x4         # CREATE_SUSPENDED


class _Limits(ctypes.Structure):
    """JOBOBJECT_EXTENDED_LIMIT_INFORMATION"""
    _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", ctypes.c_uint32),
                ("smallest", ctypes.c_size_t), ("largest", ctypes.c_size_t), ("processes", ctypes.c_uint32),
                ("affinity", ctypes.c_size_t), ("priority", ctypes.c_uint32), ("scheduling", ctypes.c_uint32),
                ("counters", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]


class _JobObject:
    KILL_ON_CLOSE = 0x2000

    def __init__(self, process):
        self._lock = threading.Lock()
        self._windows = ctypes.WinDLL("kernel32", use_last_error=True)
        for name in ("CreateJobObjectW", "SetInformationJobObject", "AssignProcessToJobObject", "TerminateJobObject", "CloseHandle"):
            getattr(self._windows, name).restype = ctypes.c_void_p if name.startswith("Create") else ctypes.c_int
        self._handle = ctypes.c_void_p(self._windows.CreateJobObjectW(None, None))
        self._limit(self.KILL_ON_CLOSE)
        self.holds = bool(self._windows.AssignProcessToJobObject(self._handle, ctypes.c_void_p(int(process._handle))))
        if not self.holds:
            logger.warning(f"A job's processes can't be kept together: error {ctypes.get_last_error()}")

    def _limit(self, flags):
        limits = _Limits(flags=flags)
        self._windows.SetInformationJobObject(self._handle, 9, ctypes.byref(limits), ctypes.sizeof(limits))

    def end(self):
        with self._lock:
            if self._handle is not None:
                self._windows.TerminateJobObject(self._handle, 1)

    def let_go(self):
        """It has ended: what it left running on purpose may go on."""
        with self._lock:
            self._limit(0)
            self._windows.CloseHandle(self._handle)
            self._handle = None


class Program:
    """lines: what it printed and nobody took yet. code: its exit code, None until it has ended and all it said is in `lines`."""

    def __init__(self, command, env, came):
        """came() is called on another thread when there is something new. Raises OSError when it can't start."""
        self.lines, self.code, self._came, self._group = deque(maxlen=50_000), None, came, None
        own = {"creationflags": subprocess.CREATE_NO_WINDOW | SUSPENDED} if WINDOWS else {"start_new_session": True}
        self._process = subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         text=True, encoding="utf-8", errors="replace", bufsize=1, **own)
        if WINDOWS:
            # Only now does it start: before that it could have started others that aren't in the job object.
            self._group = _JobObject(self._process)
            ctypes.WinDLL("ntdll").NtResumeProcess(ctypes.c_void_p(int(self._process._handle)))
        reader = threading.Thread(target=self._read, name="job-output", daemon=True)
        reader.start()
        threading.Thread(target=self._wait, args=(reader,), name="job-end", daemon=True).start()

    def _read(self):
        try:
            for line in self._process.stdout:       # a line that is written over itself (\r) counts as one each time
                self.lines.append(line.rstrip("\n"))
                if len(self.lines) == 1:            # the ones before it were taken: it isn't expected
                    self._came()
        except (OSError, ValueError):               # closed
            pass

    def _wait(self, reader):
        code = self._process.wait()
        reader.join(1)          # what it left running can keep the output open
        if self._group is not None:
            self._group.let_go()
        self.code = code
        self._came()

    def ask(self):
        """Tell a tool that listens (shared_job.on_stop) to end."""
        try:
            self._process.stdin.write("stop\n")
            self._process.stdin.close()
        except (OSError, ValueError):
            pass

    def end(self, now=False):
        """With everything it started. A Mac gives them a moment, unless it has to be now."""
        if self._process.poll() is not None:
            return
        if self._group is not None and self._group.holds:
            self._group.end()
        elif WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self._process.pid)], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        elif now:
            self._signal(signal.SIGKILL)
        else:
            self._signal(signal.SIGTERM)
            later = threading.Timer(3, self._signal, (signal.SIGKILL,))
            later.daemon = True
            later.start()

    def _signal(self, which):
        try:
            os.killpg(self._process.pid, which)     # it started as the first of a group of its own
        except (ProcessLookupError, PermissionError):
            pass

    def wait(self, seconds):
        """True once it has ended."""
        try:
            self._process.wait(seconds)
            return True
        except subprocess.TimeoutExpired:
            return False
