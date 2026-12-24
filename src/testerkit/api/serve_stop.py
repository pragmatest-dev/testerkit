"""``testerkit serve`` waits for its runs before it ends.

The stop is taken before uvicorn sees it: launches are refused, every run is asked to stop, the
website stays up (a cleanup step may be asking a question) and uvicorn gets the first signal
once the last run has ended. Waiting after uvicorn has stopped would not do: it raises
``SIGTERM`` again on its way out, so code after it never runs.
"""

from __future__ import annotations

import asyncio
import contextlib
import signal
import sys
import threading
from typing import Any

from testerkit.api.runner import TestRunner, get_runner
from testerkit.execution import dead_output, lifeline
from testerkit.signals import STOP_SIGNALS

_SIGQUIT: int | None = getattr(signal, "SIGQUIT", None)


def _say(text: str) -> None:
    with contextlib.suppress(OSError, ValueError, RuntimeError):  # the terminal may be gone
        print(f"testerkit: {text}", file=sys.stderr, flush=True)


def _reason(signum: int) -> str:
    """Why a run stops when serve gets *signum*: serve is ending, unless the keyboard or the
    terminal (which reach the run too) say more."""
    if signum in (signal.SIGINT, getattr(signal, "SIGHUP", None)):
        return lifeline.signal_reason(signum) or lifeline.STOPPED_SERVE_ENDED
    return lifeline.STOPPED_SERVE_ENDED


def _waiting_for(runner: TestRunner) -> str:
    runs = ", ".join(
        f"{info.run_id}" + (f" ({info.current_step})" if info.current_step else "")
        for info in runner.running()
    )
    skip = " Ctrl-\\ ends them now and skips the rest of it." if _SIGQUIT is not None else ""
    return f"waiting for cleanup to finish: {runs}. Stopping again does not skip it.{skip}"


def wait_for_runs_on_stop() -> None:
    """Take Ctrl-C, SIGTERM, SIGHUP and Ctrl-\\ from the server, at its startup (inside
    uvicorn's own handlers, on the main thread). A signal that is ignored stays ignored."""
    if threading.current_thread() is not threading.main_thread():
        return
    others = [getattr(signal, name) for name in ("SIGBREAK", "SIGQUIT") if hasattr(signal, name)]
    previous: dict[int, Any] = {
        signum: signal.getsignal(signum)
        for signum in (*STOP_SIGNALS, *others)
        if signal.getsignal(signum) is not signal.SIG_IGN
    }
    loop = asyncio.get_running_loop()
    first: list[int] = []
    waiting: list[asyncio.Task[None]] = []

    async def hand_over() -> None:
        runner = get_runner()
        while runner.running():
            await asyncio.sleep(0.1)
        for signum, handler in previous.items():
            signal.signal(signum, handler if handler is not None else signal.SIG_DFL)
        signum = first[0]
        # uvicorn's handler (what it installed for SIGTERM) ends the server; SIGHUP and
        # SIGQUIT have none of their own.
        server = previous.get(signal.SIGTERM)
        if callable(server):
            server(signal.SIGINT if signum == _SIGQUIT else signum, None)
        else:
            signal.raise_signal(signum)

    def take(signum: int) -> None:
        runner = get_runner()
        runner.stop_all(_reason(signum))
        if signum == _SIGQUIT:
            runner.end_all_now()
        if not first:
            first.append(signum)
            if runner.running():
                _say(_waiting_for(runner))
            waiting.append(loop.create_task(hand_over()))
        elif runner.running():
            _say(_waiting_for(runner))

    def handler(signum: int, frame: Any) -> None:  # noqa: ARG001
        if signum == getattr(signal, "SIGHUP", None):
            dead_output.drop()
        loop.call_soon_threadsafe(take, signum)

    for signum in previous:
        signal.signal(signum, handler)
