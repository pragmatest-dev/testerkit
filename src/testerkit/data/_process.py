"""Per-process identity — a uuid minted once per process.

Pairs with ``pid`` + ``hostname`` to form the producer's identity on the will
(``SessionStarted``) and names its member lock (:mod:`testerkit.data._session_members`).
The uuid disambiguates a *restarted* producer that the OS
handed a recycled pid: same host+pid, different process_uuid ⇒ a new process,
not the original one.
"""

from __future__ import annotations

import os
import signal
import sys
from typing import Literal
from uuid import uuid4

from testerkit.config_errors import ConfigError

_PROCESS_UUID = str(uuid4())
SITE_COUNT_ENV = "_TESTERKIT_SITE_COUNT"


ProcessState = Literal["running", "gone", "denied", "unknown"]


def process_state(pid: int) -> ProcessState:
    """What the system says about process *pid*, without touching it. ``denied`` is a process
    of another user; ``unknown`` is any other refusal to answer.

    Windows has no signal 0: there ``os.kill(pid, 0)`` sends Ctrl-C, and fails for a live
    process that shares no console with the caller, such as a background service.
    """
    if sys.platform == "win32":
        return _windows_process_state(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return "gone"
    except PermissionError:
        return "denied"
    except OSError:
        return "unknown"
    return "running"


def _windows_process_state(pid: int) -> ProcessState:
    """:func:`process_state` on Windows: open the process and ask whether it has exited."""
    import ctypes
    from ctypes import wintypes

    synchronize, query_limited = 0x00100000, 0x1000
    access_denied, no_such_process = 5, 87
    exited, still_running = 0x0, 0x102

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

    handle = kernel32.OpenProcess(synchronize | query_limited, False, pid)
    if not handle:
        error = ctypes.get_last_error()  # type: ignore[attr-defined]
        if error == no_such_process:
            return "gone"
        return "denied" if error == access_denied else "unknown"
    try:
        waited = kernel32.WaitForSingleObject(handle, 0)
    finally:
        kernel32.CloseHandle(handle)
    if waited == still_running:
        return "running"
    return "gone" if waited == exited else "unknown"


def end_process(pid: int, *, force: bool = False) -> None:
    """Ask process *pid* to end; with *force*, kill it. Windows can only kill: there both do.

    Raises:
        OSError: there is no such process, or it may not be ended.
    """
    # ``SIGKILL`` does not exist on Windows, where ``SIGTERM`` ends the process at once.
    os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM) if force else signal.SIGTERM)


def process_uuid() -> str:
    """The current process's stable uuid (minted once at import)."""
    return _PROCESS_UUID


def site_count() -> int:
    """How many sites the launch runs: the orchestrator tells each worker in
    ``_TESTERKIT_SITE_COUNT``; 1 when it is unset (the one reader of that variable).

    Raises:
        ConfigError: the variable is set to something that is not a positive whole number
            (only a launcher writes it, so a bad value is an environment fault, never guessed).
    """
    raw = os.environ.get(SITE_COUNT_ENV)
    if raw is None:
        return 1
    try:
        count = int(raw)
    except ValueError:
        count = 0
    if count < 1:
        raise ConfigError(
            field=SITE_COUNT_ENV,
            problem=f"{raw!r} is not a positive whole number of sites",
            fix=f"unset {SITE_COUNT_ENV} (a launch with several sites sets it itself)",
        )
    return count
