"""Async test runner with progress streaming."""

import asyncio
import logging
import os
import shlex
import socket
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Literal

import pytest
from _pytest.config.findpaths import determine_setup

from testerkit.api.models import ActiveRun, LaunchRequest, RunStatus
from testerkit.api.responses import RunLaunchResponse
from testerkit.api.run_status import status_of_run
from testerkit.config_errors import ConfigError
from testerkit.data._flight_errors import FlightQueryError
from testerkit.data.data_dir import project_data_dir
from testerkit.execution.inline import (
    INLINE_NAME,
    check_inline_sequence,
    remove_inline_files,
    write_inline_files,
)
from testerkit.execution.profiles import (
    mock_instruments_default,
    required_input_key_to_cli_flag,
    resolve_default_profile,
)
from testerkit.models.data_options import resolve_orphan_timeout
from testerkit.models.names_and_units import find_project_root
from testerkit.models.project import ProjectConfig
from testerkit.prompts.core import TESTERKIT_AUTO_CONFIRM, auto_confirm_active
from testerkit.serve_state import live_url
from testerkit.store import get_station, load_project_config, load_station, same_hostname

logger = logging.getLogger(__name__)

#: The status of a run that has been launched and has not ended.
RUNNING: Final = "running"


def served_project_root() -> Path:
    """The project a server started from the current folder serves."""
    return find_project_root(Path.cwd()) or Path.cwd()


def _check_inputs(request: LaunchRequest, project: ProjectConfig) -> None:
    """Refuse an ``inputs`` name the project does not declare under ``required_inputs``.

    Raises:
        ConfigError: a name is not one of the project's required inputs.
    """
    if not request.inputs:
        return
    declared = project.required_inputs
    for name in request.inputs:
        if name not in declared:
            raise ConfigError(
                field=f"inputs.{name}",
                problem=f"{name!r} is not a required input of this project",
                fix=(
                    f"use one of {sorted(declared)}"
                    if declared
                    else "declare it under `required_inputs:` in testerkit.yaml"
                ),
            )


def _test_targets(request: LaunchRequest) -> list[str]:
    """The pytest targets of the request: its ``test_path`` as a list (none = empty)."""
    if not request.test_path:
        return []
    if isinstance(request.test_path, str):
        return [request.test_path]
    return request.test_path


def _check_test_path(request: LaunchRequest) -> None:
    """Refuse a ``test_path`` item that pytest would read as an option.

    Raises:
        ConfigError: a target starts with ``-``.
    """
    for target in _test_targets(request):
        if target.startswith("-"):
            raise ConfigError(
                field="test_path",
                problem=f"{target!r} starts with '-' and would be read as a pytest option",
                fix="give a test folder, file or node id; options are set by the launch's "
                "own fields",
            )


def _check_station_host(request: LaunchRequest, project_root: Path) -> None:
    """Refuse a launch on a station whose configured ``hostname:`` is not this machine (E3).

    A station that names no host, or no station named, is not checked.

    Raises:
        ConfigError: the station's ``hostname:`` differs from this machine's host name.
    """
    # TODO(E3): the run-in-flight refusal waits for an owner ruling; it is not built.
    ref = request.station_definition
    if not ref:
        return
    path = Path(ref)
    if not path.is_absolute():
        path = project_root / path
    station = load_station(path) if path.is_file() else get_station(ref, project_root=project_root)
    host = socket.gethostname()
    if station and station.hostname and not same_hostname(station.hostname, host):
        raise ConfigError(
            field="station_definition",
            problem=(
                f"station {ref!r} is configured for host {station.hostname!r}, "
                f"this machine is {host!r}"
            ),
            fix="launch on that machine, or remove or correct `hostname:` in the station file",
        )


def _pytest_addopts(project_root: Path) -> list[str]:
    """The options pytest adds before the command line: its ini ``addopts`` (found by pytest's
    own ini resolution from *project_root*), then an inherited ``PYTEST_ADDOPTS``."""
    _, _, inicfg, _ = determine_setup(
        inifile=None,
        override_ini=None,
        args=[],
        rootdir_cmd_arg=None,
        invocation_dir=project_root,
    )
    ini = inicfg.get("addopts", "")
    ini = getattr(ini, "value", ini)  # pytest 9 wraps each ini value; 8 gives it bare
    tokens = list(ini) if isinstance(ini, list | tuple) else shlex.split(str(ini))
    return [*tokens, *shlex.split(os.environ.get("PYTEST_ADDOPTS", ""))]


def _addopt_value(options: list[str], flag: str) -> str | None:
    """The last value *flag* is given in *options* (``--flag value`` or ``--flag=value``)."""
    value = None
    for i, token in enumerate(options):
        if token.startswith(f"{flag}="):
            value = token.split("=", 1)[1]
        elif token == flag and i + 1 < len(options):
            value = options[i + 1]
    return value


def _check_agent_launch(request: LaunchRequest, project: ProjectConfig, project_root: Path) -> None:
    """Refuse auto-confirm on an agent-started launch with real instruments (E5).

    People keep auto-confirm on real hardware; an agent does not get it from any source the run
    reads: the request's ``auto_confirm``, an inherited ``TESTERKIT_AUTO_CONFIRM``, the pytest
    ``addopts`` (ini or ``PYTEST_ADDOPTS``) and the profile's ``auto_confirm``. The profile is the
    one the run will use: the request's, else ``addopts``', else the inherited
    ``TESTERKIT_TEST_PROFILE``, else ``default_profile``. Mock instruments lift the refusal.

    Raises:
        ConfigError: an agent-started launch with real instruments turns auto-confirm on.
    """
    if request.started_by != "agent":
        return
    addopts = _pytest_addopts(project_root)
    if request.inline_profile is not None:
        # The request's own profile body replaces every named source (E1).
        profile_name, profile = INLINE_NAME, request.inline_profile
    else:
        profile_name = resolve_default_profile(
            request.test_profile
            or _addopt_value(addopts, "--test-profile")
            or os.environ.get("TESTERKIT_TEST_PROFILE"),
            request.no_test_profile or "--no-test-profile" in addopts,
            project,
        )
        profile = project.profiles.get(profile_name) if profile_name else None
    if request.mock_instruments is not None:
        mocked = request.mock_instruments
    else:
        flags = [t for t in addopts if t in ("--mock-instruments", "--no-mock-instruments")]
        mocked = (
            flags[-1] == "--mock-instruments"
            if flags
            else mock_instruments_default(profile, project)
        )
    if mocked:
        return
    unmock = "pass mock_instruments=true"
    ask = "ask a person to start the run"
    if request.auto_confirm:
        source = "the request's `auto_confirm`"
        fix = f"leave `auto_confirm` out, {unmock}, or {ask}"
    elif auto_confirm_active():
        source = f"the `{TESTERKIT_AUTO_CONFIRM}` environment variable"
        fix = f"unset `{TESTERKIT_AUTO_CONFIRM}` where the server runs, {unmock}, or {ask}"
    elif "--auto-confirm" in addopts:
        source = "`--auto-confirm` in pytest's `addopts` or `PYTEST_ADDOPTS`"
        fix = f"remove it from `addopts` / `PYTEST_ADDOPTS`, {unmock}, or {ask}"
    elif profile is not None and profile.auto_confirm:
        source = f"the profile's `auto_confirm` (profile {profile_name!r})"
        fix = f"choose a profile without `auto_confirm` (or `no_test_profile`), {unmock}, or {ask}"
    else:
        return
    raise ConfigError(
        field="auto_confirm",
        problem=f"an agent-started run with real instruments cannot auto-confirm ({source})",
        fix=fix,
    )


def _launch_ended_message(returncode: int | None) -> str:
    """Why a launch that ended says nothing of a run (Y218 (123)): the process's exit, named
    the way pytest names it. A run is never read from an exit code; this is only the reason
    given when no run was recorded."""
    if returncode is not None and returncode < 0:
        return f"launch ended before a run started: killed by signal {-returncode}"
    try:
        name = pytest.ExitCode(returncode).name.lower().replace("_", " ")
    except ValueError:
        return f"launch ended before a run started: pytest exit {returncode}"
    return f"launch ended before a run started: pytest exit {returncode} ({name})"


_KEEP_ENDED = 50  # ended launches the runner keeps track of
_STREAM_POLL_SECONDS = 1.0  # between reads of a run whose launch ended but whose record has not
#: How long past the runs daemon's orphan timeout the stream waits for the run's record to end.
_STREAM_RECORD_WAIT_MARGIN_SECONDS = 60.0


def _record_wait_seconds() -> float:
    """How long the stream waits, after the launch's process ended, for the run's record to
    end: the runs daemon's configured orphan timeout (it ends a run that went quiet) plus a
    margin for its sweep, then the stream completes saying so."""
    return resolve_orphan_timeout() + _STREAM_RECORD_WAIT_MARGIN_SECONDS


@dataclass
class RunInfo:
    """Information about a running or completed test run."""

    run_id: str
    request: LaunchRequest
    project_root: Path
    data_dir: Path
    process: asyncio.subprocess.Process | None = None
    task: asyncio.Task[None] | None = None
    status: Literal["pending", "running", "ended"] = RUNNING
    progress_pct: int = 0
    current_step: str | None = None
    output_lines: list[str] = field(default_factory=list)
    returncode: int | None = None
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    ended_at: datetime | None = None
    message: str | None = None  # why the launch ended without a run
    inline_env: dict[str, str] = field(default_factory=dict)  # E1: paths of the inline files
    record: RunStatus | None = None  # the ended record, kept: an ended run never changes


class TestRunner:
    """Manages test run execution via subprocess."""

    __test__ = False  # Prevent pytest collection

    def __init__(self, data_dir: Path | str | None = None):
        """*data_dir* overrides where runs are written; none = the launched project's data dir."""
        self.data_dir = Path(data_dir) if data_dir else None
        self.runs: dict[str, RunInfo] = {}

    async def start(self, request: LaunchRequest, project_root: Path) -> RunLaunchResponse:
        """Start a test run in the project at *project_root*; answer at once with its run ID.

        The project folder and its data dir are checked before this returns, so a folder that
        is not there or a ``testerkit.yaml`` that does not load is raised here, not lost in
        the background run.

        Raises:
            NotADirectoryError: *project_root* is not a folder.
            ConfigError: the project's ``testerkit.yaml`` does not load.
        """
        if not project_root.is_dir():
            raise NotADirectoryError(f"Project folder '{project_root}' does not exist")
        data_dir = self.data_dir or project_data_dir(project_root)
        run_id = str(uuid.uuid4())
        project = load_project_config(project_root)
        _check_test_path(request)
        _check_station_host(request, project_root)
        _check_inputs(request, project)
        _check_agent_launch(request, project, project_root)
        if request.inline_sequence is not None:
            check_inline_sequence(request.inline_sequence)
        run_info = RunInfo(
            run_id=run_id,
            request=request,
            project_root=project_root,
            data_dir=data_dir,
            inline_env=write_inline_files(
                run_id,
                data_dir,
                sequence=request.inline_sequence,
                profile=request.inline_profile,
            ),
        )
        self._prune()
        self.runs[run_id] = run_info

        # Start test execution in background. The run keeps the task: a task nothing refers to
        # can be garbage-collected mid-run, and the MCP server's loop has no other holder.
        run_info.task = asyncio.create_task(self._run_tests(run_info))

        return RunLaunchResponse(run_id=run_id, status=RUNNING, live_url=live_url(run_id))

    async def _run_tests(self, run_info: RunInfo) -> None:
        """Run pytest in the project; a launch that cannot be carried out ends with its
        message (no run was recorded, so no outcome)."""
        try:
            await self._run_pytest(run_info)
        except Exception as exc:
            logger.exception("Test run %s failed to run", run_info.run_id)
            run_info.output_lines.append(f"The run could not be carried out: {exc}")
            run_info.status = "ended"
            run_info.message = f"The run could not be carried out: {exc}"
            run_info.ended_at = datetime.now(UTC)
            run_info.progress_pct = 100
        finally:
            # A launcher that stops mid-run leaves the files: the test process may still read
            # them (`testerkit data prune` removes them later).
            process = run_info.process
            if run_info.inline_env and (process is None or process.returncode is not None):
                remove_inline_files(run_info.run_id, run_info.data_dir)

    async def _run_pytest(self, run_info: RunInfo) -> None:
        """Execute pytest in a subprocess."""
        req = run_info.request

        # pytest discovers tests in the requested path / node-id list. With no path, a run
        # follows the project's ``default_sequence`` (or ``--sequence``) like the CLI does.
        test_targets = _test_targets(req)

        # Use uv run to ensure pytest (dev dependency) is available
        cmd = [
            "uv",
            "run",
            "python",
            "-m",
            "pytest",
            *test_targets,
            f"--data-dir={run_info.data_dir}",
            "-v",
            "--tb=short",
        ]

        # Each field the request sets becomes the flag it is named after (Y216).
        values = {
            "--uut-serial": req.uut_serial_number,
            "--uut-serials": (
                ",".join(f"{site}={serial}" for site, serial in req.uut_serial_numbers.items())
                if req.uut_serial_numbers
                else None
            ),
            "--site": req.site,
            "--uut-part-number": req.uut_part_number,
            "--uut-revision": req.uut_revision,
            "--uut-lot-number": req.uut_lot_number,
            "--station": req.station_definition,
            "--station-serial": req.station_serial_number,
            "--fixture": req.fixture_definition,
            "--fixture-serial": req.fixture_serial_number,
            "--sequence": req.sequence,
            "--test-profile": req.test_profile,
            "--test-phase": req.test_phase,
            "--operator": req.operator_id,
        }
        cmd.extend(f"{flag}={value}" for flag, value in values.items() if value)
        if req.keyword:
            cmd.append(f"-k{req.keyword}")  # one token: an expression never reads as an option
        # A required input given here is not asked: it is the value of its own flag.
        cmd.extend(
            f"{required_input_key_to_cli_flag(key)}={value}"
            for key, value in (req.inputs or {}).items()
        )
        switches = {
            "--no-sequence": req.no_sequence,
            "--no-test-profile": req.no_test_profile,
            "--auto-confirm": req.auto_confirm,
        }
        cmd.extend(flag for flag, on in switches.items() if on)
        # true/false send that flag; none sends neither and the run decides by the Y73 order.
        if req.mock_instruments is not None:
            cmd.append("--mock-instruments" if req.mock_instruments else "--no-mock-instruments")

        # Set up environment for subprocess
        env = os.environ.copy()
        # Pass run ID so the run's questions (and its live page) are linked to it
        env["_TESTERKIT_RUN_ID"] = run_info.run_id
        # Pass session ID for multi-site coordination: every site shares the launch's session
        env["_TESTERKIT_SESSION_ID"] = run_info.run_id
        # E1: the inline bodies ride as run-scoped files, found through these variables.
        env.update(run_info.inline_env)

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            # A run never reads its launcher's stdin (under the MCP server that is the protocol).
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=env,
            cwd=str(run_info.project_root),
        )
        run_info.process = proc

        # Read output lines
        if proc.stdout:
            async for line in proc.stdout:
                decoded = line.decode(errors="replace").rstrip()
                run_info.output_lines.append(decoded)
                # Parse pytest output for progress hints
                self._parse_output_line(run_info, decoded)

        await proc.wait()
        run_info.returncode = proc.returncode
        run_info.status = "ended"
        run_info.message = _launch_ended_message(proc.returncode)
        run_info.ended_at = datetime.now(UTC)
        run_info.progress_pct = 100

    def _parse_output_line(self, run_info: RunInfo, line: str) -> None:
        """Parse pytest output for progress information."""
        # Simple heuristics for progress
        if "PASSED" in line or "FAILED" in line or "ERROR" in line:
            # Extract test name
            parts = line.split("::")
            if len(parts) >= 2:
                run_info.current_step = parts[-1].split()[0]
            # Increment progress (rough estimate)
            run_info.progress_pct = min(run_info.progress_pct + 10, 95)
        elif "collecting" in line.lower():
            run_info.current_step = "Collecting tests..."
        elif "=" in line and ("passed" in line or "failed" in line):
            # Final summary line
            run_info.progress_pct = 100

    def get_status(self, run_id: str) -> RunStatus | None:
        """What this launcher knows of a run it started, from its process alone.

        A launch's process says only whether it is running and, once it ended, why it ended
        without a run; never an outcome (Y218 (123)). The run's own record in the event log
        says the rest (:func:`~testerkit.api.run_status.status_of_run`).
        """
        run_info = self.runs.get(run_id)
        return self._status_of(run_info) if run_info else None

    @staticmethod
    def _status_of(info: RunInfo) -> RunStatus:
        return RunStatus(
            run_id=info.run_id,
            status=info.status,
            message=info.message,
            started_at=info.started_at,
            ended_at=info.ended_at,
            progress_pct=info.progress_pct,
            current_step=info.current_step,
        )

    def _record_of(self, info: RunInfo) -> RunStatus:
        """The run's own record (event log), else what the launcher knows.

        An ended record is kept on the run, so a poll never asks the event log again about a
        run that is over; a store that cannot answer (daemon down, ``testerkit.yaml`` not
        loading) leaves that run with what the launcher knows, without failing the caller.
        """
        if info.record is not None:
            return info.record
        launched = self._status_of(info)
        try:
            record = (
                status_of_run(info.run_id, launched=launched, data_dir=info.data_dir) or launched
            )
        except (OSError, RuntimeError, ConfigError, FlightQueryError) as exc:
            logger.warning("Run %s: its record could not be read (%s)", info.run_id, exc)
            if launched.status == "ended":
                # The launch's own reason ("ended before a run started") is not known to be
                # true when the log cannot say whether runs exist.
                return launched.model_copy(
                    update={"message": f"the run's record could not be read ({exc})"}
                )
            return launched
        if record.status == "ended" and record is not launched:
            info.record = record
        return record

    def _prune(self) -> None:
        """Forget the earliest-ended launches beyond :data:`_KEEP_ENDED`: a run's status after
        that is read from the event log by its id, as for any run nothing here launched."""
        ended = sorted(
            (r for r in self.runs.values() if r.status == "ended"),
            key=lambda r: r.ended_at or r.started_at,
        )
        for old in ended[: max(0, len(ended) - _KEEP_ENDED)]:
            del self.runs[old.run_id]

    def list_active(self) -> list[ActiveRun]:
        """Return a typed snapshot of every tracked run, each as its own record says.

        Includes the most recent ended runs (the endpoint that consumes this displays history
        alongside live runs); the event log is asked only about runs not yet ended.
        """
        return [
            ActiveRun(
                **self._record_of(info).model_dump(),
                uut_serial_number=info.request.uut_serial_number,
                station_definition=info.request.station_definition,
            )
            for info in list(self.runs.values())
        ]

    async def stream(self, run_id: str) -> AsyncIterator[dict]:
        """Stream progress events for a run."""
        run_info = self.runs.get(run_id)
        if not run_info:
            yield {"type": "error", "message": f"Run '{run_id}' not found"}
            return

        # Track what we've already sent
        sent_lines = 0

        while run_info.status in ("pending", "running"):
            # Send new output lines
            new_lines = run_info.output_lines[sent_lines:]
            for line in new_lines:
                yield {"type": "output", "data": line}
            sent_lines = len(run_info.output_lines)

            # Send status update
            yield {
                "type": "progress",
                "status": run_info.status,
                "progress_pct": run_info.progress_pct,
                "current_step": run_info.current_step,
            }

            await asyncio.sleep(0.2)

        # Send any remaining output
        new_lines = run_info.output_lines[sent_lines:]
        for line in new_lines:
            yield {"type": "output", "data": line}

        # The launch's process is over; the run it started is over when its own record says so.
        # A process that died before the run recorded its end leaves the record running until
        # the runs daemon's orphan sweep ends it, so keep reporting progress until then
        # rather than complete on a record that has not ended (Y218 (123)).
        wait_seconds = _record_wait_seconds()
        waiting_since = time.monotonic()  # the time a slow query takes counts too
        record = await asyncio.to_thread(self._record_of, run_info)
        while record.status != "ended" and time.monotonic() - waiting_since < wait_seconds:
            yield {
                "type": "progress",
                "status": record.status,
                "progress_pct": record.progress_pct,
                "current_step": record.current_step,
            }
            await asyncio.sleep(_STREAM_POLL_SECONDS)
            record = await asyncio.to_thread(self._record_of, run_info)
        if record.status != "ended":
            record = record.model_copy(
                update={
                    "message": f"the launch ended but the run's record had not ended after "
                    f"{wait_seconds:.0f} s; the runs daemon's orphan sweep will end it. "
                    "This page follows the run until then; the testerkit runs command lists it"
                }
            )
        yield {
            "type": "complete",
            "run_id": run_id,
            "returncode": run_info.returncode,
            "status": record.status,
            "outcome": record.outcome.value if record.outcome else None,
            "message": record.message,
        }


# Global runner instance
_runner: TestRunner | None = None


def get_runner() -> TestRunner:
    """Get or create the global test runner.

    Each launch writes to the data dir of the project it runs in (``testerkit.yaml``
    ``data_dir``, else the global default), the parquet tree the read side looks at.
    """
    global _runner
    if _runner is None:
        _runner = TestRunner()
    return _runner
