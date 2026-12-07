"""Async test runner with progress streaming."""

import asyncio
import logging
import os
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Literal

from testerkit.api.models import ActiveRun, LaunchRequest, RunStatus
from testerkit.api.responses import RunLaunchResponse
from testerkit.config_errors import ConfigError
from testerkit.data.data_dir import global_data_dir, resolve_data_dir
from testerkit.data.models import Outcome
from testerkit.execution.profiles import required_input_key_to_cli_flag
from testerkit.models.names_and_units import find_project_root
from testerkit.store import load_project_config, load_project_data_dir

logger = logging.getLogger(__name__)

#: The status of a run that has been launched and has not ended.
RUNNING: Final = "running"


def served_project_root() -> Path:
    """The project a server started from the current folder serves."""
    return find_project_root(Path.cwd()) or Path.cwd()


def project_data_dir(root: Path) -> Path:
    """The data directory of the project at *root*.

    The project's ``testerkit.yaml`` ``data_dir`` (relative to *root*) when it sets one, else
    the global per-user default (:func:`global_data_dir`). Only ``testerkit.yaml`` is read, so a
    broken profile or station never moves the data folder.

    Raises:
        ConfigError: ``testerkit.yaml`` does not load.
    """
    named = load_project_data_dir(root)
    return resolve_data_dir(named) if named is not None else global_data_dir()


def _check_inputs(request: LaunchRequest, project_root: Path) -> None:
    """Refuse an ``inputs`` name the project does not declare under ``required_inputs``.

    Raises:
        ConfigError: a name is not one of the project's required inputs.
    """
    if not request.inputs:
        return
    declared = load_project_config(project_root).required_inputs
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


#: pytest's exit code for "some tests failed" (a unit that missed its limits, or a step that
#: errored): the run itself finished and records its own end.
_PYTEST_TESTS_FAILED: Final = 1


def _outcome_of_exit(returncode: int | None) -> Outcome | None:
    """What a launched pytest process's exit says of its run, when the run's own record is not
    at hand: nothing for a clean exit (the run records its own outcome), ``failed`` when pytest
    says tests failed, ``aborted`` for any other exit (the process died, or never started a
    run), the outcome the runs daemon's orphan sweep records for a run left unfinished."""
    if returncode == 0:
        return None
    if returncode == _PYTEST_TESTS_FAILED:
        return Outcome.FAILED
    return Outcome.ABORTED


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
    outcome: Outcome | None = None  # what the launcher knows of how the run ended
    progress_pct: int = 0
    current_step: str | None = None
    output_lines: list[str] = field(default_factory=list)
    returncode: int | None = None
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    ended_at: datetime | None = None
    message: str | None = None  # why the run could not be carried out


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
        _check_inputs(request, project_root)
        run_info = RunInfo(
            run_id=run_id,
            request=request,
            project_root=project_root,
            data_dir=data_dir,
        )
        self.runs[run_id] = run_info

        # Start test execution in background. The run keeps the task: a task nothing refers to
        # can be garbage-collected mid-run, and the MCP server's loop has no other holder.
        run_info.task = asyncio.create_task(self._run_tests(run_info))

        return RunLaunchResponse(run_id=run_id, status=RUNNING)

    async def _run_tests(self, run_info: RunInfo) -> None:
        """Run pytest in the project; a run that cannot be carried out ends ``aborted`` with
        its message."""
        try:
            await self._run_pytest(run_info)
        except Exception as exc:
            logger.exception("Test run %s failed to run", run_info.run_id)
            run_info.output_lines.append(f"The run could not be carried out: {exc}")
            run_info.status = "ended"
            run_info.outcome = Outcome.ABORTED
            run_info.message = f"The run could not be carried out: {exc}"
            run_info.ended_at = datetime.now(UTC)
            run_info.progress_pct = 100

    async def _run_pytest(self, run_info: RunInfo) -> None:
        """Execute pytest in a subprocess."""
        req = run_info.request

        # pytest discovers tests in the requested path / node-id list. With no path, a run
        # follows the project's ``default_sequence`` (or ``--sequence``) like the CLI does.
        test_targets = [req.test_path] if req.test_path else []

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
        run_info.outcome = _outcome_of_exit(proc.returncode)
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

        The process's exit gives ``failed`` when pytest says tests failed and ``aborted`` when
        the process died or could not be started; the run's own record in the event log, when
        it has one, says more (:func:`~testerkit.api.run_status.status_of_run`).
        """
        run_info = self.runs.get(run_id)
        return self._status_of(run_info) if run_info else None

    @staticmethod
    def _status_of(info: RunInfo) -> RunStatus:
        return RunStatus(
            run_id=info.run_id,
            status=info.status,
            outcome=info.outcome,
            message=info.message,
            started_at=info.started_at,
            ended_at=info.ended_at,
            progress_pct=info.progress_pct,
            current_step=info.current_step,
        )

    def list_active(self) -> list[ActiveRun]:
        """Return a typed snapshot of every tracked run.

        Currently returns all runs (including ended ones) since the
        endpoint that consumes this displays history alongside live runs.
        """
        return [
            ActiveRun(
                **self._status_of(info).model_dump(),
                uut_serial_number=info.request.uut_serial_number,
                station_definition=info.request.station_definition,
            )
            for info in self.runs.values()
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

        # Send completion event
        yield {
            "type": "complete",
            "run_id": run_id,
            "returncode": run_info.returncode,
            "status": run_info.status,
            "outcome": run_info.outcome.value if run_info.outcome else None,
            "message": run_info.message,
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
