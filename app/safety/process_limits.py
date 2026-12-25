"""Limits Windows itself keeps on a child process: its memory, and how many processes it may start.

A time limit alone lets a runaway child fill the computer's memory first (the brain needs most of it). A job object is
held by Windows, not by the child, so nothing the child runs can lift it, and closing it ends every process in it.
"""
from __future__ import annotations

import os
import subprocess

_ACTIVE_PROCESS = 0x0008
_PROCESS_MEMORY = 0x0100
_KILL_ON_CLOSE = 0x2000


class MemoryJob:
    """Bounds a child's memory, optionally its process count, and ends it with its descendants on ``close``.

    Does nothing on other systems. Raises OSError when Windows refuses the limit: the caller then stops the child
    rather than run it without one.
    """

    def __init__(self, process: subprocess.Popen, memory: int, *, processes: int | None = None) -> None:
        self.handle = None
        if os.name != "nt":
            return
        import ctypes
        from ctypes import wintypes

        size_t = ctypes.c_size_t

        class Basic(ctypes.Structure):
            _fields_ = [("ProcessTime", ctypes.c_longlong), ("JobTime", ctypes.c_longlong),
                        ("Flags", wintypes.DWORD), ("MinimumWorkingSet", size_t), ("MaximumWorkingSet", size_t),
                        ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", size_t),
                        ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

        class Counters(ctypes.Structure):
            _fields_ = [(key, ctypes.c_ulonglong) for key in (
                "ReadOps", "WriteOps", "OtherOps", "ReadBytes", "WriteBytes", "OtherBytes")]

        class Extended(ctypes.Structure):
            _fields_ = [("Basic", Basic), ("Io", Counters), ("ProcessMemoryLimit", size_t),
                        ("JobMemoryLimit", size_t), ("PeakProcessMemoryUsed", size_t), ("PeakJobMemoryUsed", size_t)]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel.SetInformationJobObject.restype = wintypes.BOOL
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL
        handle = kernel.CreateJobObjectW(None, None)
        if not handle:
            raise OSError("Could not create the child's job.")
        limits = Extended()
        limits.Basic.Flags = _KILL_ON_CLOSE | _PROCESS_MEMORY | (_ACTIVE_PROCESS if processes else 0)
        limits.Basic.ActiveProcessLimit = int(processes or 0)
        limits.ProcessMemoryLimit = int(memory)
        if (not kernel.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits))
                or not kernel.AssignProcessToJobObject(handle, wintypes.HANDLE(int(process._handle)))):
            kernel.CloseHandle(handle)
            raise OSError("Could not apply the child's limits.")
        self.handle, self.kernel = handle, kernel

    def close(self) -> None:
        """Ends every process still in the job. The handle is taken first: two callers must not close it twice, Windows may have given its number away."""
        handle, self.handle = self.handle, None
        if handle is not None:
            self.kernel.CloseHandle(handle)
