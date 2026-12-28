"""``kill``, a closed terminal and the atexit cleanup callback registry.

``kill`` (SIGTERM) and a closed terminal (SIGHUP) interrupt the code where it is, as Ctrl-C does:
its ``finally`` blocks run while the instruments are still connected, and ``with`` blocks and the
atexit callbacks close them on the way out. A handler that was there before (pytest's, a server's,
the script's own) stays in charge instead, and an ignored signal (``nohup``) stays ignored. SIGHUP
interrupts only a script, once, and not its running cleanup (:func:`_hangup_action`).

Callbacks are keyed by a string (typically ``session_id``) so they can
be deregistered when a session ends cleanly.
"""

from __future__ import annotations

import atexit
import signal
import sys
from collections.abc import Callable
from typing import Any, Literal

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
    """Install the SIGTERM and SIGHUP handlers and the atexit hook (once)."""
    global _installed
    if _installed:
        return

    atexit.register(_run_all)

    for signum in STOP_SIGNALS:
        if signum != signal.SIGINT:  # Python itself raises on Ctrl-C
            _interrupt_on(signum)

    _installed = True


def _hangup_action(interrupted: bool) -> Literal["default", "ignore", "interrupt"]:
    """What a SIGHUP does, decided when it arrives.

    An interactive Python catches ``KeyboardInterrupt`` and would go on reading a terminal that is
    gone, so the signal keeps its default there. A cleanup that is already running is not cut
    short: one closed terminal can send SIGHUP twice (bash does), and ``input()`` raises
    ``EOFError`` before the signal arrives.
    """
    if sys.flags.interactive or hasattr(sys, "ps1"):
        return "default"
    if interrupted or isinstance(sys.exception(), KeyboardInterrupt | EOFError):
        return "ignore"
    return "interrupt"


def _interrupt_on(signum: int) -> None:
    previous = signal.getsignal(signum)
    if previous == signal.SIG_IGN:  # a process told to ignore it goes on ignoring it
        return

    interrupted = False

    def _interrupt(signum: int, frame: Any) -> None:
        nonlocal interrupted
        if callable(previous):
            previous(signum, frame)
            return
        if signum == getattr(signal, "SIGHUP", None):
            action = _hangup_action(interrupted)
            if action == "ignore":
                return
            if action == "default":  # ends the process
                signal.signal(signum, signal.SIG_DFL)
                signal.raise_signal(signum)
                return
        interrupted = True
        raise KeyboardInterrupt

    try:
        signal.signal(signum, _interrupt)
    except (OSError, ValueError):
        pass  # Can't set signal handler (e.g. not main thread)


def register_cleanup(key: str, callback: Callable[[], None]) -> None:
    """Register a cleanup callback (called at exit)."""
    _install_handlers()
    _callbacks[key] = callback


def deregister_cleanup(key: str) -> None:
    """Remove a cleanup callback (session ended cleanly)."""
    _callbacks.pop(key, None)
