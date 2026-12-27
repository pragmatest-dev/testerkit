"""``kill`` and the atexit cleanup callback registry.

``kill`` (SIGTERM) interrupts the code where it is, as Ctrl-C does: its ``finally`` blocks run
while the instruments are still connected, and ``with`` blocks and the atexit callbacks close them
on the way out. A handler that was there before (pytest's, a server's, the script's own) stays in
charge instead.

Callbacks are keyed by a string (typically ``session_id``) so they can
be deregistered when a session ends cleanly.
"""

from __future__ import annotations

import atexit
import signal
from collections.abc import Callable
from typing import Any

#: What stops a run: Ctrl-C, SIGTERM and a closed terminal (Windows has no SIGHUP).
STOP_SIGNALS: tuple[int, ...] = tuple(
    getattr(signal, name) for name in ("SIGINT", "SIGTERM", "SIGHUP") if hasattr(signal, name)
)

_callbacks: dict[str, Callable[[], None]] = {}
_installed = False


def _run_all() -> None:
    """Execute all registered callbacks (best-effort)."""
    for key in list(_callbacks):
        try:
            _callbacks.pop(key)()
        except Exception:
            pass


def _install_handlers() -> None:
    """Install SIGTERM handler and atexit hook (once)."""
    global _installed
    if _installed:
        return

    atexit.register(_run_all)

    previous = signal.getsignal(signal.SIGTERM)

    def _sigterm(signum: int, frame: Any) -> None:
        if callable(previous):
            previous(signum, frame)
        else:
            raise KeyboardInterrupt

    if previous != signal.SIG_IGN:  # a process told to ignore ``kill`` goes on ignoring it
        try:
            signal.signal(signal.SIGTERM, _sigterm)
        except (OSError, ValueError):
            pass  # Can't set signal handler (e.g. not main thread)

    _installed = True


def register_cleanup(key: str, callback: Callable[[], None]) -> None:
    """Register a cleanup callback (called at exit)."""
    _install_handlers()
    _callbacks[key] = callback


def deregister_cleanup(key: str) -> None:
    """Remove a cleanup callback (session ended cleanly)."""
    _callbacks.pop(key, None)
