"""Platform-level parallel site execution for multi-UUT testing.

SiteRunner manages per-site **subprocesses** with environment-based isolation.
Each site gets its own OS process with site-specific env vars. The parent
process coordinates sync points via EventStore.

Usage:
    runner = SiteRunner(
        sites=resolved_sites,
        uuts={0: uut0, 1: uut1},
        session_id=session_id,
    )
    results = runner.run(["pytest", "tests/", "-v"])
    # results = {0: SiteResult(outcome="passed"), 1: SiteResult(...)}
"""

from __future__ import annotations

import codecs
import contextlib
import functools
import io
import logging
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from io import BufferedReader, TextIOWrapper
from typing import IO, TYPE_CHECKING, Any, cast
from unittest.mock import Mock
from uuid import UUID, uuid4

from testerkit.config_errors import ConfigError
from testerkit.data._process import SITE_COUNT_ENV
from testerkit.data.models import UUT, Outcome, summarize_site_outcomes
from testerkit.execution import dead_output, lifeline
from testerkit.execution._state import get_current_run_scope
from testerkit.execution.phase_policy import enforce_calibration
from testerkit.execution.site_console import SiteConsole
from testerkit.execution.sites import ResolvedSite, site_label
from testerkit.execution.value_sources import VALUE_SOURCES_ENV, encode_value_sources
from testerkit.instruments.lifecycle import (
    IdentityMismatch,
    check_identity,
    disconnect,
    load_and_connect,
)
from testerkit.instruments.loader import apply_asset_calibration
from testerkit.instruments.locks import ResourceMeta
from testerkit.instruments.pool import (
    SERVER_ENV,
    SHARED_IDENTITY_ENV,
    SHARED_ROLES_ENV,
    declared_identity,
    role_driver_class,
)
from testerkit.instruments.route_manager import recover_switch_orphans
from testerkit.instruments.server import InstrumentServer
from testerkit.instruments.switch import RouteConflictError
from testerkit.instruments.visa_library import connect_error_text
from testerkit.models.instrument import (
    SERVED_IDENTITIES,
    InstrumentRecord,
    ServedIdentity,
)
from testerkit.models.test_config import FixtureDefinition, is_switch
from testerkit.prompts.core import terminal_scope
from testerkit.signals import STOP_SIGNALS
from testerkit.utils.waiting import readable

if TYPE_CHECKING:
    import pytest

    from testerkit.data.event_store import EventStore

logger = logging.getLogger(__name__)


def _build_site_env(
    site_index: int,
    uut: UUT,
    site: ResolvedSite,
    base_env: dict[str, str],
) -> dict[str, str]:
    """Build environment variables for a site subprocess.

    Environment variables set:
    - ``_TESTERKIT_SITE_INDEX`` — which site index this process handles
    - ``_TESTERKIT_RUN_ID`` — removed: each site records its own run id
    - ``TESTERKIT_UUT_SERIAL_NUMBER`` — UUT serial for this site
    - ``TESTERKIT_UUT_PART_NUMBER`` — optional UUT part number
    - ``TESTERKIT_UUT_REVISION`` — optional UUT revision
    - ``TESTERKIT_UUT_LOT_NUMBER`` — optional UUT lot/batch number

    The worker re-derives its own site's connections from the loaded
    fixture YAML by its resolved ``_TESTERKIT_SITE_INDEX`` (see the
    ``fixture_config`` fixture) — no serialized site config needs to
    ride the environment.
    """
    env = base_env.copy()
    # A launcher's run id names the launched run; every site records its own run.
    env.pop("_TESTERKIT_RUN_ID", None)
    env["_TESTERKIT_SITE_INDEX"] = str(site_index)
    env["TESTERKIT_UUT_SERIAL_NUMBER"] = uut.uut_serial_number
    if uut.uut_part_number:
        env["TESTERKIT_UUT_PART_NUMBER"] = uut.uut_part_number
    if uut.uut_revision:
        env["TESTERKIT_UUT_REVISION"] = uut.uut_revision
    if uut.uut_lot_number:
        env["TESTERKIT_UUT_LOT_NUMBER"] = uut.uut_lot_number
    return env


def _leases_held(server: InstrumentServer) -> dict[str, int]:
    """The process that holds each shared instrument now (role -> pid)."""
    return {
        role: found.holder.pid
        for role, found in server.holders().items()
        if found.holder is not None
    }


def _pieces(pipe: IO[str], proc: subprocess.Popen | None = None) -> Iterator[str]:
    """The text a worker writes, in whatever pieces arrive (a line is not waited for), with
    newlines read as a text stream reads them.

    It ends when the pipe closes, or, on POSIX, when *proc* has exited and nothing more is
    waiting in the pipe: a process the worker left running that still holds the pipe open does
    not keep the run waiting, and what the worker wrote before it exited is still read.
    """
    stream = cast(TextIOWrapper, pipe)  # a Popen text pipe
    decoder = io.IncrementalNewlineDecoder(
        codecs.getincrementaldecoder(stream.encoding or "utf-8")(errors="replace"),
        translate=True,
    )
    raw = cast(BufferedReader, stream.buffer)
    exited = False
    while True:
        if proc is not None and os.name == "posix":
            if not readable(raw, 0 if exited else 0.1):
                if exited:
                    break
                exited = proc.poll() is not None  # one more look at the pipe once it has
                continue
        data = raw.read1(65536)
        if not data:
            break
        if text := decoder.decode(data):
            yield text
    if text := decoder.decode(b"", final=True):
        yield text


@dataclass
class SiteResult:
    """Outcome of a single site's subprocess execution."""

    site_index: int
    outcome: str  # "passed", "failed", "errored"
    returncode: int | None = None
    output_lines: list[str] = field(default_factory=list, repr=False)
    #: The line the site is writing now (pytest prints a test's name before its result).
    partial_line: str = field(default="", repr=False)


# Windows has no SIGQUIT: there a stop ends the sites without cleanup and there is no Ctrl-\\.
_SIGQUIT: int | None = getattr(signal, "SIGQUIT", None)
_SIGHUP: int | None = getattr(signal, "SIGHUP", None)

# A stop sent down a pipe reaches a site on Windows only once a blocked call returns, so there
# the orchestrator ends the site.
_ENDS_SITES_AT_ONCE = os.name == "nt"


class SiteRunner:
    """Runs a command for each UUT site in parallel subprocesses.

    Each subprocess gets:
    - ``_TESTERKIT_SESSION_ID`` — shared across all sites
    - ``_TESTERKIT_SITE_INDEX`` — which site index this process handles
    - ``_TESTERKIT_SITE_COUNT`` — total site count
    - ``TESTERKIT_UUT_SERIAL_NUMBER`` — UUT serial for this site
    - ``TESTERKIT_UUT_PART_NUMBER`` — optional UUT metadata
    - ``_TESTERKIT_INSTRUMENT_SERVER`` — instrument server address (if shared instruments)
    - ``_TESTERKIT_SHARED_ROLES`` — comma-separated roles served remotely
    - ``_TESTERKIT_SHARED_IDENTITY`` — JSON: each served role's identity check (expected,
      reported, mismatches)

    Sync points use EventStore events.
    """

    def __init__(
        self,
        sites: list[ResolvedSite],
        uuts: dict[int, UUT],
        *,
        session_id: UUID | None = None,
        instrument_server_address: str | None = None,
        shared_roles: set[str] | None = None,
        shared_identity: dict[str, ServedIdentity] | None = None,
        child_grace_seconds: float = 5.0,
        held_instruments: Callable[[], dict[str, int]] | None = None,
        after_wait: Callable[[], None] | None = None,
    ) -> None:
        if not sites:
            raise ValueError("At least one site is required")

        site_indices = {s.site_index for s in sites}
        missing = site_indices - set(uuts)
        if missing:
            missing_str = ", ".join(str(i) for i in sorted(missing))
            raise ValueError(f"Missing UUT identity for site indices: {missing_str}")

        self._sites = sites
        self._uuts = uuts
        self._session_id = session_id or uuid4()
        self._instrument_server_address = instrument_server_address
        self._shared_roles = shared_roles or set()
        self._shared_identity = shared_identity or {}
        self._child_grace_seconds = child_grace_seconds
        # Which process holds each shared instrument now (resource -> pid), for the status
        # printed while waiting for cleanup.
        self._held_instruments = held_instruments
        # Called when the wait is over, before the orchestrator's own stop handlers come back:
        # a press after that must not interrupt what the orchestrator still has to clean up.
        self._after_wait = after_wait
        # Stops the orchestrator has received during :meth:`run` (the signal handler only counts).
        self._stops = 0
        self._quits = 0
        # Live child processes, keyed by site_index. Populated as each child
        # is spawned in :meth:`run`; consulted by
        # :meth:`_propagate_termination` (called from
        # ``pytest_keyboard_interrupt``) to forward SIGTERM and by the
        # ``finally`` cleanup path to kill survivors past the grace
        # budget. Empty outside of a ``run()`` call.
        self._processes: dict[int, subprocess.Popen] = {}
        self._lifelines: dict[int, lifeline.Lifeline] = {}  # each child's pipe
        self._reason: str | None = None  # why the sites are stopped: the first stop's
        self._status_dir = ""

    def _propagate_termination(self, reason: str | None = None) -> None:
        """Ask every live child to stop, down its pipe (Windows: end it, see :meth:`_stop_site`).

        Called from the orchestrator's ``pytest_keyboard_interrupt``
        path so each child gets a chance to run its own cleanup chain
        (``pytest_keyboard_interrupt`` → fixture teardown →
        ``Terminated``) *before* the orchestrator's existing
        ``finally`` block falls through to ``proc.kill()``.

        Already-exited children are skipped. Every press is forwarded; a site takes a repeat as
        a further press, which only reports. *reason* is what stopped this process, when the
        stop did not come to :meth:`run` itself.
        """
        why = self._reason or reason or ""
        for site_index, proc in self._processes.items():
            if proc.poll() is None:
                logger.info("Forwarding the stop to site %d", site_index)
                self._stop_site(site_index, proc, why)

    def _stop_site(self, site_index: int, proc: subprocess.Popen, why: str) -> None:
        if _ENDS_SITES_AT_ONCE:
            with contextlib.suppress(OSError):
                proc.terminate()
        else:
            self._lifelines[site_index].stop(why)

    @property
    def quit_requested(self) -> bool:
        """True when Ctrl-\\ (SIGQUIT) ended the sites without their cleanup."""
        return self._quits > 0

    @contextmanager
    def _counting_stops(self) -> Iterator[None]:
        """Note Ctrl-C, SIGTERM, SIGHUP and Ctrl-\\ (SIGQUIT) instead of raising: the main thread
        keeps waiting for the sites, and the run reads the counts. An ignored SIGHUP
        (``nohup``) stays ignored. A no-op outside the main thread."""
        if threading.current_thread() is not threading.main_thread():
            yield
            return

        @lifeline.takes_stops
        def note(signum: int, frame: Any) -> None:  # noqa: ARG001
            lifeline.handled()
            if signum == _SIGQUIT:
                self._quits += 1
                return
            if signum == _SIGHUP:  # before anything more is written
                dead_output.drop(terminals_only=lifeline.starter() is not None)
            if self._reason is None:
                self._reason = lifeline.requested_reason() or lifeline.signal_reason(signum)
            self._stops += 1

        signums = [*STOP_SIGNALS, *([_SIGQUIT] if _SIGQUIT is not None else [])]
        if _SIGHUP is not None and signal.getsignal(_SIGHUP) == signal.SIG_IGN:
            signums.remove(_SIGHUP)
        saved = {sig: signal.signal(sig, note) for sig in signums}
        try:
            yield
        finally:
            for sig, handler in saved.items():
                signal.signal(sig, handler if handler is not None else signal.SIG_DFL)

    def _wait_for_sites(
        self,
        threads: list[threading.Thread],
        results: dict[int, SiteResult],
        on_status: Callable[[str], None] | None,
    ) -> None:
        """Wait until every site has ended and its output is read, with no time limit.

        The main thread polls, so a stop is noticed within a tenth of a second whichever thread
        the signal arrived on. Every Ctrl-C or SIGTERM is forwarded to the sites, which stop (the
        first) or only report (a repeat); the run waits for their cleanup and each press prints
        what the sites are doing, so pressing again never skips cleanup. SIGQUIT asks every site
        to end now, allows the
        grace period for disconnecting, then kills.
        """
        write = on_status or (lambda text: print(text, flush=True))

        def say(text: str) -> None:  # from a thread: a blocked terminal must not stop the wait
            threading.Thread(target=write, args=(text,), daemon=True).start()

        pressed = 0
        quit_done = False
        shown = ""
        while any(t.is_alive() for t in threads):
            time.sleep(0.1)
            if self._quits and not quit_done and _SIGQUIT is not None:
                quit_done = True
                self._forward(_SIGQUIT)  # before anything is printed
                say("Ending the sites now: the rest of their cleanup is skipped.")
                self._end_sites()
                continue
            if quit_done and not any(p.poll() is None for p in self._processes.values()):
                break  # every site is gone; output threads blocked on a paused terminal stay so
            if self._stops > pressed:
                pressed = self._stops  # read before forwarding: a press that comes during it counts
                self._propagate_termination()  # every press is forwarded; a repeat is harmless
                shown = ""  # a press prints the status again, changed or not
                continue  # the sites take the signal; the next look sees what they run
            if pressed:
                status = self._status(results)
                if status != shown:
                    shown = status
                    say(status)

    def _forward(self, signum: int) -> None:
        for site_index, proc in self._processes.items():
            if proc.poll() is None:
                try:
                    proc.send_signal(signum)
                except (ProcessLookupError, OSError):
                    pass

    def _end_sites(self) -> None:
        """After SIGQUIT: kill the sites still running once the grace period for disconnecting
        has passed."""
        deadline = time.monotonic() + self._child_grace_seconds
        while time.monotonic() < deadline and any(
            p.poll() is None for p in self._processes.values()
        ):
            time.sleep(0.05)
        for site_index, proc in self._processes.items():
            if proc.poll() is None:
                logger.warning("Killing site %d after the grace period", site_index)
                try:
                    proc.kill()
                except (ProcessLookupError, OSError):
                    pass

    def _site_running(self, site_index: int) -> str:
        """What the site says it is running (its test or step by name), or nothing yet."""
        try:
            with open(os.path.join(self._status_dir, f"site_{site_index}.txt")) as handle:
                return handle.read().strip()[:120]
        except OSError:
            return ""

    def _status(self, results: dict[int, SiteResult]) -> str:
        """What each site is doing, who holds each shared instrument, and how to end the run."""
        lines = ["Waiting for cleanup to finish on every site:"]
        names = {s.site_index: site_label(s.site_name, s.site_index) for s in self._sites}
        for site_index, result in results.items():
            proc = self._processes.get(site_index)
            if proc is None or proc.poll() is not None:
                doing = "finished"
            else:
                doing = (
                    self._site_running(site_index)
                    or (
                        result.partial_line
                        or next(
                            (line for line in reversed(result.output_lines) if line.strip()), ""
                        )
                    ).strip()[:120]
                    or "starting"
                )
            lines.append(f"  site {names[site_index]}: {doing}")
        if self._held_instruments is not None:
            pids = {proc.pid: site_index for site_index, proc in self._processes.items()}
            for resource, pid in sorted(self._held_instruments().items()):
                if pid in pids:
                    lines.append(f"  instrument {resource} is held by site {names[pids[pid]]}")
        if any(p.poll() is None for p in self._processes.values()):
            lines.append(
                "Stopping again does not skip cleanup."
                + (
                    " Ctrl-\\ ends the sites now and skips the rest of it;"
                    " instruments may be left on."
                    if _SIGQUIT is not None
                    else ""
                )
            )
        return "\n".join(lines)

    @property
    def session_id(self) -> UUID:
        return self._session_id

    def run(
        self,
        cmd: list[str],
        *,
        env: dict[str, str] | None = None,
        on_output: Callable[[int, str], None] | None = None,
        on_chars: Callable[[int, str], None] | None = None,
        event_store: EventStore | None = None,
        on_status: Callable[[str], None] | None = None,
    ) -> dict[int, SiteResult]:
        """Spawn one subprocess per site, its standard input a pipe from this process
        (:class:`~testerkit.execution.lifeline.Lifeline`): sites have no keyboard, and a site
        whose orchestrator is gone stops itself.

        A stop (Ctrl-C, SIGTERM or SIGHUP) reaches every site at once and the run then waits,
        without a time limit, for each to finish its cleanup; a second stop asks again and, after
        the grace period, kills what is left. The run then raises ``KeyboardInterrupt``.

        Args:
            cmd: Command to run in each site (e.g., ["pytest", "tests/", "-v"]).
            env: Extra environment variables to pass to all children.
            on_output: Callback ``(site_index, line)`` for each stdout line.
                If None, output is collected silently in SiteResult.
            on_chars: Callback ``(site_index, text)`` for each piece of output as it arrives,
                before a line is complete.
            event_store: EventStore that receives the site lifecycle events.
                If None, no site lifecycle events are emitted.
            on_status: Receives the text that says what each site is doing while the run waits
                for cleanup. If None, it is printed.

        Returns:
            Dict mapping site_index -> SiteResult.
        """
        self._stops = 0
        self._quits = 0
        self._reason = None
        with self._counting_stops():
            try:
                results = self._run_sites(cmd, env, on_output, on_chars, event_store, on_status)
            finally:
                if self._after_wait is not None:
                    self._after_wait()
        if self._stops or self._quits:
            raise KeyboardInterrupt  # the sites are done; pytest ends the run as it does for Ctrl-C
        return results

    def _run_sites(  # noqa: PLR0912, PLR0913
        self,
        cmd: list[str],
        env: dict[str, str] | None,
        on_output: Callable[[int, str], None] | None,
        on_chars: Callable[[int, str], None] | None,
        event_store: EventStore | None,
        on_status: Callable[[str], None] | None,
    ) -> dict[int, SiteResult]:
        results: dict[int, SiteResult] = {}
        self._processes = {}
        threads: list[threading.Thread] = []

        base_env = os.environ.copy()
        if env:
            base_env.update(env)

        # Set shared env vars
        base_env["_TESTERKIT_SESSION_ID"] = str(self._session_id)
        base_env[SITE_COUNT_ENV] = str(len(self._sites))

        # Instrument server env vars for shared instruments
        if self._instrument_server_address and self._shared_roles:
            base_env[SERVER_ENV] = self._instrument_server_address
            base_env[SHARED_ROLES_ENV] = ",".join(
                sorted(self._shared_roles),
            )
            base_env[SHARED_IDENTITY_ENV] = SERVED_IDENTITIES.dump_json(
                {r: i for r, i in self._shared_identity.items() if r in self._shared_roles}
            ).decode()

        # Lazy: importing the plugin package imports this module (a cycle at module level).
        from testerkit.pytest_plugin.stop_signals import STATUS_FILE_ENV

        # Each site writes what it is doing here (its test or step by name), for the status lines.
        self._status_dir = tempfile.mkdtemp(prefix="testerkit-sites-")

        # Get event log for emitting site lifecycle events
        event_log = None
        if event_store is not None:
            event_log = event_store.get_event_log(self._session_id)

        try:
            # Spawn one subprocess per site
            for site in self._sites:
                if self._stops or self._quits:
                    break  # stopped while starting: the sites not yet started stay so
                uut = self._uuts[site.site_index]
                site_env = _build_site_env(site.site_index, uut, site, base_env)
                site_env[STATUS_FILE_ENV] = os.path.join(
                    self._status_dir, f"site_{site.site_index}.txt"
                )

                result = SiteResult(site_index=site.site_index, outcome="errored")
                results[site.site_index] = result

                logger.info(
                    "Spawning site %d (UUT %s): %s",
                    site.site_index,
                    uut.uut_serial_number,
                    " ".join(cmd),
                )

                pipe = lifeline.Lifeline()
                site_env[lifeline.LIFELINE_ENV] = lifeline.ORCHESTRATOR
                self._lifelines[site.site_index] = pipe
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    stdin=pipe.child_stdin,
                    env=site_env,
                    text=True,
                )
                pipe.spawned()
                self._processes[site.site_index] = proc

                # Emit SiteStarted event
                if event_log is not None:
                    from testerkit.data.events import SiteStarted

                    event_log.emit(
                        SiteStarted(
                            session_id=self._session_id,
                            site_index=site.site_index,
                            site_name=site.site_name,
                            uut_serial_number=uut.uut_serial_number,
                        )
                    )

                # Monitor thread: reads stdout and waits for exit.
                t = threading.Thread(
                    target=self._monitor_site,
                    args=(proc, result, on_output, on_chars),
                    name=f"testerkit-site-{site.site_index}",
                    daemon=True,
                )
                t.start()
                threads.append(t)

            self._wait_for_sites(threads, results, on_status)
            if self._stops or self._quits:
                return results  # stopped: no site lifecycle events, as before

            # Emit SiteEnded events after all workers finish
            if event_log is not None:
                from testerkit.data.events import SiteEnded

                for site_index, result in results.items():
                    event_log.emit(
                        SiteEnded(
                            session_id=self._session_id,
                            site_index=site_index,
                            site_name=next(
                                (s.site_name for s in self._sites if s.site_index == site_index),
                                None,
                            ),
                            outcome=result.outcome,
                            message=(
                                f"exit code {result.returncode}"
                                if result.outcome != "passed"
                                else None
                            ),
                        )
                    )

        finally:
            # Terminate any still-running worker processes. If
            # ``_propagate_termination`` already fired (KeyboardInterrupt
            # path), most children are already exiting and ``terminate``
            # below is a no-op; the wait/kill cascade then enforces the
            # grace budget for any laggard.
            for site_index, proc in self._processes.items():
                if proc.poll() is None:
                    logger.warning("Stopping orphaned site %d", site_index)
                    self._stop_site(site_index, proc, self._reason or "")
                    try:
                        proc.wait(timeout=self._child_grace_seconds)
                    except subprocess.TimeoutExpired:
                        proc.kill()
            self._processes = {}
            for pipe in self._lifelines.values():
                pipe.close()
            self._lifelines = {}
            shutil.rmtree(self._status_dir, ignore_errors=True)

        return results

    @staticmethod
    def _monitor_site(
        proc: subprocess.Popen,
        result: SiteResult,
        on_output: Callable[[int, str], None] | None = None,
        on_chars: Callable[[int, str], None] | None = None,
    ) -> None:
        """Read stdout as it arrives and wait for the child to exit.

        A callback that fails (this process's own output is dead) is dropped, and the reading
        goes on: a reader that ended would read as the site having ended, and it would be
        killed in its cleanup.
        """

        def hand(callback: Callable[[int, str], None] | None, text: str) -> bool:
            if callback is None:
                return False
            try:
                callback(result.site_index, text)
            except Exception:  # noqa: BLE001 - the site's output is read whatever it does
                logger.warning("Site %d: its output is no longer shown", result.site_index)
                return False
            return True

        show_chars, show_line = on_chars, on_output
        # Read stdout as it arrives, hand out each line when it is complete
        if proc.stdout is not None:
            try:
                buffer = ""
                for piece in _pieces(proc.stdout, proc):
                    if not hand(show_chars, piece):
                        show_chars = None
                    *lines, buffer = (buffer + piece).split("\n")
                    result.partial_line = buffer
                    for line in lines:
                        result.output_lines.append(line)
                        if not hand(show_line, line + "\n"):
                            show_line = None
                if buffer:
                    result.output_lines.append(buffer)
                    hand(show_line, buffer)
            finally:
                # Close the pipe this thread owns, so its file handle doesn't
                # leak (ResourceWarning) when the Popen is later GC'd. Race-free:
                # the monitor thread is the sole reader of proc.stdout.
                proc.stdout.close()

        # Process has exited (stdout EOF implies exit)
        proc.wait()
        returncode = proc.returncode
        result.returncode = returncode
        result.outcome = "passed" if returncode == 0 else "failed"


# ---------------------------------------------------------------------------
# Pytest-plugin orchestrator layer
#
# ``pytest_runtestloop`` in plugin.py detects orchestrator mode and delegates
# to :func:`run_multi_site_session`, which spawns per-site subprocesses via
# :class:`SiteRunner`, optionally stands up an :class:`InstrumentServer` for
# shared instruments, coordinates session-level events, and aggregates results.
# ---------------------------------------------------------------------------


def is_orchestrator_mode(config) -> bool:
    """Detect if this process should orchestrate multi-site execution.

    Orchestrator mode activates when:

    1. ``_TESTERKIT_SITE_INDEX`` is NOT set (we're not a worker child)
    2. ``--site=N`` is NOT set (operator is targeting one specific
       site in single-process mode — bypass orchestrator dispatch)
    3. A multi-site fixture config is detected

    The ``--site`` opt-out is what makes operator targeting work
    against a multi-site fixture: the operator passes ``--site=1``
    (and a single ``--uut-serial-number``) and gets a single-process run that
    records as ``site_index=1`` instead of N parallel children.
    """
    if os.environ.get("_TESTERKIT_SITE_INDEX") is not None:
        return False  # Already a worker

    if config.getoption("--site"):
        return False  # Operator targeting a single site in single-process mode

    from testerkit.pytest_plugin.helpers import find_fixture_file

    fixture_path = find_fixture_file(config)
    if fixture_path is None:
        return False

    try:
        from testerkit.store import load_fixture

        fc = load_fixture(fixture_path)
        return fc.is_multi_site
    except Exception:  # noqa: BLE001 — fall back to single-site on any load error
        # Missing or invalid fixture file — fall back to single-site mode
        # and let the normal config-loading path surface the real error.
        return False


def is_worker_mode() -> bool:
    """Detect if this process is a multi-site worker child."""
    return os.environ.get("_TESTERKIT_SITE_INDEX") is not None


def _build_child_cmd(config) -> list[str]:
    """Build the pytest command for child processes.

    Reconstructs the original pytest invocation, stripping ``--uut-serial-number(s)``
    (each child gets its own ``--uut-serial-number`` via env var).
    """
    import sys

    args = list(config.invocation_params.args)

    filtered: list[str] = []
    skip_next = False
    for arg in args:
        if skip_next:
            skip_next = False
            continue
        if arg.startswith("--uut-serial-numbers="):
            continue
        if arg == "--uut-serial-numbers":
            skip_next = True
            continue
        if arg.startswith("--uut-serial-number="):
            continue
        if arg == "--uut-serial-number":
            skip_next = True
            continue
        filtered.append(arg)

    # A fixture the parent chose (only fit, or picked at a prompt) travels as a flag so
    # each child does not choose, or ask, again.
    from testerkit.pytest_plugin.helpers import select_fixture

    choice = select_fixture(config)
    if choice is not None and not config.getoption("--fixture-definition"):
        filtered.append(f"--fixture-definition={choice[0]}")

    filtered.extend(_resolved_flags(config, filtered))
    return [sys.executable, "-m", "pytest"] + filtered


def _value_sources_env(config) -> dict[str, str]:
    """Who gave each value the sites get as a flag: a site saves the same source as a run with
    one site would."""
    from testerkit.execution._state import get_resolved_session_inputs
    from testerkit.pytest_plugin.helpers import VALUE_SOURCES_KEY

    sources = {
        **config.stash.get(VALUE_SOURCES_KEY, {}),
        **{key: found.source for key, found in get_resolved_session_inputs().items()},
    }
    return {VALUE_SOURCES_ENV: encode_value_sources(sources)} if sources else {}


def _resolved_flags(config, args: list[str]) -> list[str]:
    """Flags for what the parent resolved by asking (a worker never asks): the fixture
    serial, the part number and revision, the operator (so every worker records the value
    the orchestrator settled, never its own lookup) and every required input. A flag
    already in *args* is not repeated."""
    from testerkit.execution._state import get_session_inputs
    from testerkit.execution.profiles import required_input_key_to_cli_flag

    passed = {
        "--fixture-serial-number": config.getoption("--fixture-serial-number"),
        "--uut-part-number": config.getoption("--uut-part-number"),
        "--uut-revision": config.getoption("--uut-revision"),
        "--operator": config.getoption("--operator"),
        **{required_input_key_to_cli_flag(k): v for k, v in get_session_inputs().items()},
    }
    return [
        f"{flag}={value}"
        for flag, value in passed.items()
        if value and not any(arg == flag or arg.startswith(f"{flag}=") for arg in args)
    ]


def _extract_pytest_summary(output_lines: list[str]) -> str:
    """Extract the pytest summary line from worker output.

    Scans from the end looking for lines matching pytest's summary format
    (e.g., ``1 passed``, ``2 failed, 1 passed``).
    """
    import re

    pattern = re.compile(r"\d+ (passed|failed|error|warning|skipped|deselected)")
    for line in reversed(output_lines):
        if pattern.search(line):
            clean = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
            clean = clean.strip("= ").strip()
            return clean
    return "(no summary)"


def _count_sites_in_terminal_summary(session, results: dict[int, SiteResult]) -> None:
    """Make the parent's final pytest line count the sites by outcome (Y218 (147)), in the
    words of a launch's message (``2 sites: 2 passed``), not a "no tests ran" it never ran."""
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    if reporter is None:
        return
    outcomes = [Outcome(results[idx].outcome) for idx in sorted(results)]
    text = summarize_site_outcomes(outcomes)
    color = "green" if all(o is Outcome.PASSED for o in outcomes) else "red"
    reporter.build_summary_stats_line = lambda: ([(text, {color: True})], color)


def _report_site_results(session, results: dict[int, SiteResult]) -> None:
    """Report per-site results from subprocess mode."""
    import sys

    with contextlib.suppress(OSError):  # what reads the output may have gone
        sys.stdout.write("\n" + "=" * 60 + "\n")
        sys.stdout.write("Multi-UUT Results\n")
        sys.stdout.write("=" * 60 + "\n")
        for site_index in sorted(results):
            r = results[site_index]
            status = "PASS" if r.outcome == "passed" else "FAIL"
            summary = _extract_pytest_summary(r.output_lines)
            sys.stdout.write(f"  site[{site_index}]: {status}  {summary}\n")
        sys.stdout.write("=" * 60 + "\n\n")
        sys.stdout.flush()

    failed_sites = [idx for idx, r in results.items() if r.outcome != "passed"]
    session.testsfailed = len(failed_sites)
    _count_sites_in_terminal_summary(session, results)


def _check_shared_identity(record: InstrumentRecord, inst_cfg: Any, driver: Any) -> ServedIdentity:
    """Check a shared role's identity where it connects (Y197) and fill *record* as a local
    connect does, so the orchestrator can judge it as a worker judges a role of its own.

    Never raises ``IdentityMismatch``: the mismatch is handed to every site, which records it
    and stops before step 1 (Y218 (44)(3)).
    """
    record.definition = inst_cfg.definition
    record.serial_number = inst_cfg.serial_number
    expected = declared_identity(record)
    try:
        compared = check_identity(driver, record.role, record, expected)
    except IdentityMismatch as exc:
        return ServedIdentity(
            expected=expected,
            actual=record.info,
            reported=record.identity_reported,
            mismatches=exc.mismatches,
        )
    apply_asset_calibration(record)
    return ServedIdentity(
        expected=compared,
        actual=record.info,
        reported=record.identity_reported,
    )


def _open_shared_driver(role: str, inst_cfg: Any) -> tuple[InstrumentRecord, Any]:
    """Connect a shared role's real driver (mocked roles are never shared)."""
    record = InstrumentRecord(
        role=role,
        driver=inst_cfg.driver,
        definition=inst_cfg.definition,
        resource_name=inst_cfg.resource_name or "",
        protocol="visa",
        mocked=False,
    )
    driver = load_and_connect(
        record,
        mock=False,
        mock_config=inst_cfg.mock_config,
        driver_class=role_driver_class(record),
    )
    return record, driver


def _connector_for(
    role: str,
    inst_cfg: Any,
    session_id: UUID,
    station_definition: str,
    fixture: FixtureDefinition | None = None,
) -> Callable[[], tuple[Any, ServedIdentity]]:
    """What the server runs the first time a site asks for *role*: connect and check identity.

    A switch also has the orphans earlier local sessions recorded opened, as for a switch
    connected up front, before the server registers it and serves any request (Y218 (73)).
    """

    def connect() -> tuple[Any, ServedIdentity]:
        record, driver = _open_shared_driver(role, inst_cfg)
        try:
            identity = _check_shared_identity(record, inst_cfg, driver)
        except BaseException:
            disconnect(driver, role, record.resource_name)
            raise
        if not identity.mismatches:
            try:
                _recover_switch_orphans(
                    role, inst_cfg, driver, session_id, station_definition, fixture
                )
            except BaseException:
                disconnect(driver, role, record.resource_name)
                raise
        return driver, identity

    return connect


def _recover_switch_orphans(
    role: str,
    inst_cfg: Any,
    driver: Any,
    session_id: UUID,
    station_definition: str,
    fixture: FixtureDefinition | None = None,
) -> None:
    """Open a dead process's orphaned channels on one shared switch before it is served.

    Does nothing for a role that is not a switch with a resource name. A failure raises (a
    ``ConfigError`` as it is); the driver stays connected for the caller to close.
    """
    if inst_cfg is None or not inst_cfg.resource_name or not is_switch(role, inst_cfg, fixture):
        return
    try:
        recover_switch_orphans(
            role,
            inst_cfg.resource_name,
            driver,
            ResourceMeta(
                pid=os.getpid(),
                session_id=session_id,
                station_definition=station_definition,
                role=role,
                acquired_at=datetime.now(tz=UTC),
                site="",
            ),
            lock_timeout=30.0,
            emit_opened=None,  # the orchestrator has no session log or run to say it to
        )
    except ConfigError:
        raise
    except RouteConflictError as exc:  # a message for the person, not a traceback
        import pytest

        raise pytest.UsageError(f"instruments.{role}: {exc}") from exc
    except Exception as exc:
        raise RuntimeError(
            f"Failed to open orphaned channels on shared switch {role!r}: {exc}"
        ) from exc


def _recover_served_switch_orphans(
    drivers: dict[str, Any],
    station_instruments: dict[str, Any],
    session_id: UUID,
    station_definition: str,
    fixture: FixtureDefinition | None = None,
) -> None:
    """Open orphaned channels on each shared switch connected up front; a failure closes all."""
    for role in sorted(drivers):
        try:
            _recover_switch_orphans(
                role,
                station_instruments.get(role),
                drivers[role],
                session_id,
                station_definition,
                fixture,
            )
        except Exception:
            for cleanup_role, cleanup_driver in drivers.items():
                disconnect(cleanup_driver, cleanup_role)
            raise


def _gate_shared_calibration(
    config, records: dict[str, InstrumentRecord], drivers: dict[str, Any]
) -> None:
    """Before any worker starts, a phase that requires ``require_calibration`` stops
    the run when a shared (served) instrument is not in calibration. The workers judge the
    roles they connect themselves; these they only reach through the server. The rules are
    the launch's (the orchestrator opens no run of its own)."""
    from testerkit.pytest_plugin.helpers import phase_rules

    requirement = phase_rules(config).requirement("require_calibration")
    if requirement is None:
        return
    try:
        enforce_calibration(records, requirement, phase_rules(config).phase)
    except ConfigError:
        for role, driver in drivers.items():
            disconnect(driver, role, records[role].resource_name if role in records else "")
        raise


def _run_subprocess_mode(
    session,
    sites: list[ResolvedSite],
    uuts: dict[int, UUT],
    session_id: UUID,
    shared_roles: set[str] | None = None,
    station_instruments: dict[str, Any] | None = None,
    mock_all: bool = False,
    child_grace_seconds: float = 5.0,
    up_front_roles: set[str] | None = None,
    station_definition: str = "",
    fixture: FixtureDefinition | None = None,
) -> None:
    """Run multi-site tests using subprocess-per-site.

    If shared instruments are detected, starts an :class:`InstrumentServer` in
    the orchestrator process and passes the address to workers via env vars.
    Workers get ``RemoteInstrumentProxy`` objects for those roles.

    Every shared role is served. Those in *up_front_roles* (the roles the selected tests take
    or their steps name) are connected, identity-checked, calibration-judged and orphan-
    recovered before the sites start; any other is connected by the server the first time a
    site asks for it and checked then.
    """
    import sys

    from testerkit.data.events import SessionStarted
    from testerkit.execution.session_scope import open_session

    # Lazy: importing the plugin package imports this module (a cycle at module level).
    from testerkit.pytest_plugin import saved_warnings

    server = None
    shared_drivers: dict[str, Any] = {}
    shared_lock = threading.Lock()

    def _disconnect_shared(role: str) -> None:
        """Disconnect a shared instrument once, whoever (the end of the run, Ctrl-\\) gets there."""
        with shared_lock:
            driver = shared_drivers.pop(role, None)
        if driver is not None:
            disconnect(driver, role)

    shared_records: dict[str, InstrumentRecord] = {}
    shared_roles = shared_roles or set()
    station_instruments = station_instruments or {}

    # A mocked shared role is served too, but only for its turns: the server holds its own
    # reservation (`mock:<role>`), the sites take turns on it as on a real instrument, and each
    # site keeps its own stand-in, so a faked method never leaves its site.
    served_roles: set[str] = set()
    turn_stand_ins: dict[str, Any] = {}
    identities: dict[str, ServedIdentity] = {}
    up_front_roles = shared_roles if up_front_roles is None else up_front_roles
    if shared_roles:
        concurrent_roles: set[str] = set()
        resources: dict[str, str] = {}
        connectors: dict[str, Callable[[], tuple[Any, ServedIdentity]]] = {}

        for role in sorted(shared_roles):
            inst_cfg = station_instruments.get(role)
            if inst_cfg is None:
                continue
            if inst_cfg.is_mocked(mock_all):
                turn_stand_ins[role] = Mock()  # never called: a site uses its own stand-in
                served_roles.add(role)
                if is_switch(role, inst_cfg, fixture):
                    concurrent_roles.add(role)
                continue

            try:
                if role in up_front_roles:
                    record, driver = _open_shared_driver(role, inst_cfg)
                    shared_drivers[role] = driver
                    identities[role] = _check_shared_identity(record, inst_cfg, driver)
                    shared_records[role] = record
                else:
                    connectors[role] = _connector_for(
                        role, inst_cfg, session_id, station_definition, fixture
                    )
                served_roles.add(role)
                if inst_cfg.resource_name:
                    resources[role] = inst_cfg.resource_name
                if is_switch(role, inst_cfg, fixture):
                    concurrent_roles.add(role)
            except Exception as exc:
                for cleanup_role, cleanup_driver in shared_drivers.items():
                    disconnect(cleanup_driver, cleanup_role)
                if isinstance(exc, ConfigError):
                    raise  # an asset or definition problem keeps its own message
                raise RuntimeError(
                    f"Failed to connect shared instrument {role!r}: {connect_error_text(exc)}"
                ) from exc

        # A role whose identity did not match is still served: every site records the
        # mismatch and stops before step 1. The calibration gate and orphan recovery wait
        # for a run that will go on (a local run stops at the mismatch before either).
        if not any(identity.mismatches for identity in identities.values()):
            _gate_shared_calibration(session.config, shared_records, shared_drivers)
            _recover_served_switch_orphans(
                shared_drivers, station_instruments, session_id, station_definition, fixture
            )

        if shared_drivers or connectors or turn_stand_ins:
            server = InstrumentServer(
                {**shared_drivers, **turn_stand_ins},
                resources=resources,
                concurrent_roles=concurrent_roles,
                connectors=connectors,
                mocked_roles=set(turn_stand_ins),
            )
            server.start()

    current_run_scope = get_current_run_scope()

    run_station_definition = ""
    station_name = None
    station_location = None
    operator_id = None
    operator_name = None
    fixture_definition = None
    if current_run_scope:
        tr = current_run_scope.test_run
        run_station_definition = tr.station_definition
        station_name = tr.station_name
        station_location = tr.station_location
        operator_id = tr.operator_id
        operator_name = tr.operator_name
        fixture_definition = tr.fixture_definition

    # Open the session via the shared primitive — the orchestrator owns it
    # (reuse the store if the logger fixture set one, else create + own). Emits
    # SessionStarted(site_count); workers attach to this injected session id.
    scope = open_session(
        SessionStarted.from_station(
            session_id=session_id,
            mock_instruments=mock_all,
            station_definition=run_station_definition,
            station_name=station_name,
            station_location=station_location,
            operator_id=operator_id,
            operator_name=operator_name,
            fixture_definition=fixture_definition,
            site_count=len(sites),
        ),
        session_id=session_id,
        reuse_existing=True,
        emit_lifecycle=True,
    )

    try:

        def _stream_output(site_index: int, line: str) -> None:
            sys.stdout.write(f"[site:{site_index}] {line}")
            sys.stdout.flush()

        from testerkit.execution._state import set_active_site_runner

        # Lazy: importing the plugin package imports this module (a cycle at module level).
        from testerkit.pytest_plugin.stop_signals import STOP_SIGNALS_KEY

        signals = session.stash.get(STOP_SIGNALS_KEY, None)
        if signals is not None:
            # Ctrl-\\ while it connects or disconnects shared instruments ends them too.
            def _shared_to_disconnect() -> dict[str, Callable[[], None]]:
                if server is not None:
                    with shared_lock:
                        shared_drivers.update(server.take_lazy_drivers(wait=0.0))
                with shared_lock:
                    roles = list(shared_drivers)
                return {
                    f"shared instrument {role}": functools.partial(_disconnect_shared, role)
                    for role in roles
                }

            signals.add_disconnects(_shared_to_disconnect)
        runner = SiteRunner(
            sites,
            uuts,
            session_id=session_id,
            instrument_server_address=server.address_str if server else None,
            shared_roles=served_roles if server else None,
            shared_identity=identities if server else None,
            child_grace_seconds=child_grace_seconds,
            held_instruments=(lambda: _leases_held(server)) if server else None,
            after_wait=(
                functools.partial(signals.enter, "cleanup", "disconnecting the shared instruments")
                if signals
                else None
            ),
        )
        child_cmd = _build_child_cmd(session.config)
        # Expose the runner via ContextVar so
        # ``pytest_keyboard_interrupt`` can forward SIGTERM to live
        # children before the orchestrator's own teardown unwinds.
        set_active_site_runner(runner)
        try:
            # The parent owns the terminal (Y218 (148), (149)): output capture hands it back.
            with terminal_scope():
                console = SiteConsole(
                    sites,
                    len(session.items),
                    screen=sys.stdout.isatty(),
                    keyboard=sys.stdin.isatty(),
                    store=scope.event_store,
                    session_id=session_id,
                )
                with console:
                    results = runner.run(
                        child_cmd,
                        env={
                            **_value_sources_env(session.config),
                            **saved_warnings.hand_to_sites(
                                session.config, scope.event_log, session_id
                            ),
                        },
                        on_output=None if console.board else _stream_output,
                        on_chars=console.on_chars,
                        event_store=scope.event_store,
                        on_status=console.say,
                    )
                    console.finish(
                        {i: r.outcome for i, r in results.items()},
                        {i: r.output_lines for i, r in results.items()},
                    )
        finally:
            set_active_site_runner(None)

        _report_site_results(session, results)
    finally:
        try:
            if server is not None:
                server.stop(force=True)
                # The roles the server connected on demand are its own; they go once its
                # clients have.
                with shared_lock:
                    shared_drivers.update(server.take_lazy_drivers())

            for role in list(shared_drivers):
                _disconnect_shared(role)
        finally:
            # The session ends last: a warning from a disconnect is still saved in it, and
            # nothing can be written to a session that has ended.
            saved_warnings.run_warnings_of(session.config).close()
            scope.emit_ended()  # also for a stopped run: its own SessionEnded, before log close
            scope.close_stores()  # closes log + (owned) EventStore client; daemon untouched


def orchestrator_session_id(session: pytest.Session) -> UUID:
    """The session id the workers share: the launch session when a launcher set one, else the
    session this process opened at start, else the open run's, else a new one. Workers inherit
    it, so every site of a launch carries the launch session (Y218 (84), (97))."""
    # Imported here: the plugin helpers import this module (a cycle at module level).
    from testerkit.pytest_plugin.helpers import SESSION_ID_KEY

    try:
        launched = UUID(os.environ.get("_TESTERKIT_SESSION_ID", ""))
    except ValueError:
        launched = None  # unset or malformed: the other readers of the variable skip it too
    if launched is not None:
        return launched
    stashed = session.stash.get(SESSION_ID_KEY, None)
    if stashed is not None:
        return stashed
    current_run_scope = get_current_run_scope()
    return current_run_scope.test_run.session_id if current_run_scope else uuid4()


def run_multi_site_session(
    session,
    station_config=None,
) -> bool:
    """Orchestrate a multi-site pytest session.

    Called from ``pytest_runtestloop`` when :func:`is_orchestrator_mode` is
    true. Loads the fixture config, resolves per-site UUT identities, stands
    up an :class:`InstrumentServer` for any shared roles, then drives
    :class:`SiteRunner` and reports per-site summaries.

    Returns ``True`` to signal the caller should suppress pytest's default
    test-execution loop.
    """
    # Lazy: the pytest plugin modules import this module (``is_orchestrator_mode``).
    from testerkit.execution.sites import (
        detect_shared_instruments,
        resolve_fixture_sites,
        roles_sharing_resources,
        roles_to_serve,
    )
    from testerkit.execution.uut_provider import CLIUUTProvider
    from testerkit.pytest_plugin import _mocks_active
    from testerkit.pytest_plugin.helpers import find_fixture_file
    from testerkit.pytest_plugin.hooks import warn_unreserved_support_roles
    from testerkit.pytest_plugin.reservation import refuse_unnamed_access
    from testerkit.pytest_plugin.run_instruments import run_roles
    from testerkit.store import load_fixture, load_project_config

    fixture_path = find_fixture_file(session.config)
    if fixture_path is None:
        return False
    fixture_config = load_fixture(fixture_path)

    sites = resolve_fixture_sites(
        fixture_config, set(station_config.instruments) if station_config else None
    )

    station_instruments = station_config.instruments if station_config else {}
    # Every shared role is served; only those the selected tests take or their steps name are
    # connected and checked before the sites start (Y218 (43)(d), (64)).
    shared_roles = roles_to_serve(detect_shared_instruments(sites), station_instruments)
    # Before anything starts: refuse what cannot be reserved for the other sites' sake: a test that
    # reaches instruments by name at run time, and a module, package or session fixture that
    # keeps a shared instrument between tests.
    # (sites share an instrument when their roles name the same resource, whatever the role
    # names are; only the roles named alike are served.)
    refuse_unnamed_access(
        session,
        shared_roles | roles_sharing_resources(sites, station_instruments),
        roles=station_instruments.keys(),
        site_roles=set().union(*(site.instrument_roles for site in sites)),
    )
    warn_unreserved_support_roles(
        session, shared_roles | roles_sharing_resources(sites, station_instruments)
    )
    up_front_roles = shared_roles & run_roles(session, station_instruments.keys(), fixture_config)

    uut_serial = session.config.getoption("--uut-serial-number")
    uut_serials_raw = session.config.getoption("--uut-serial-numbers")
    provider = CLIUUTProvider.from_cli_args(
        uut_serial=uut_serial,
        uut_serials=uut_serials_raw,
        sites=sites,
    )
    uuts = {site.site_index: provider.get_uut(site.site_index) for site in sites}

    session_id = orchestrator_session_id(session)

    project_config = load_project_config()

    _run_subprocess_mode(
        session,
        sites,
        uuts,
        session_id,
        shared_roles=shared_roles,
        station_instruments=station_instruments,
        mock_all=_mocks_active(session.config),
        child_grace_seconds=project_config.multi_site.child_grace_seconds,
        up_front_roles=up_front_roles,
        station_definition=(station_config.id or "") if station_config else "",
        fixture=fixture_config,
    )

    return True
