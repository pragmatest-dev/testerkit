"""A run that could block another run on the same machine waits for it before it starts.

Every running run whose places keep one instrument while taking another (the order the nesting
check reads, :mod:`testerkit.pytest_plugin.nesting`) leaves a record in the machine's lock
directory, beside the instrument lock files: the instruments in that order and when it started.
A run about to start reads the records of the runs that are running; when its order and
another's together would make a loop (``A`` then ``B`` in one, ``B`` then ``A`` in the other), it
waits for that run to end before it takes anything. Runs whose orders agree run side by side.

Whether a run is running comes from a lock the running process holds on its own file, which the
operating system frees when the process ends, however it ends. A record whose lock is free is
left over from a run that died: it is ignored and cleaned up, so a crashed run never makes
another wait. The wait has no time limit; Ctrl-C ends it.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from filelock import BaseFileLock, FileLock, Timeout
from pydantic import BaseModel, ConfigDict

from testerkit._swap import replace_file
from testerkit.instruments.locks import _lock_dir
from testerkit.pytest_plugin.nesting import Edge, Nesting

RECORDS_DIR_NAME = "running"
_POLL_SECONDS = 0.5


class RunRecord(BaseModel):
    """What a running run tells the others: who it is, and the order it keeps and takes in."""

    model_config = ConfigDict(frozen=True)

    run_id: UUID
    pid: int
    started_at: datetime
    station_definition: str = ""
    edges: tuple[Edge, ...] = ()

    @property
    def instruments(self) -> list[str]:
        """The resources the run keeps or takes in an order, sorted."""
        return sorted({name for edge in self.edges for name in (edge.source, edge.target)})


def _records_dir() -> Path:
    path = _lock_dir() / RECORDS_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def _lock_path(run_id: UUID) -> Path:
    return _records_dir() / f"{run_id}.lock"


def _record_path(run_id: UUID) -> Path:
    return _records_dir() / f"{run_id}.json"


class RunningRun:
    """This process's own record: held until :meth:`end`."""

    def __init__(self, record: RunRecord, lock: BaseFileLock) -> None:
        self.record = record
        self._lock = lock

    def end(self) -> None:
        """Remove the record and let the lock go."""
        _record_path(self.record.run_id).unlink(missing_ok=True)
        self._lock.release()
        _lock_path(self.record.run_id).unlink(missing_ok=True)


def _live_records(own: UUID | None = None) -> list[RunRecord]:
    """The records of runs that are running; a record whose lock is free is removed."""
    live: list[RunRecord] = []
    for path in sorted(_records_dir().glob("*.json")):
        try:
            record = RunRecord.model_validate_json(path.read_text())
        except (OSError, ValueError):
            continue  # being written, or not ours: never a reason to wait
        if record.run_id == own:
            continue
        probe = FileLock(_lock_path(record.run_id), is_singleton=False)
        try:
            probe.acquire(timeout=0)
        except Timeout:
            live.append(record)
            continue
        # Nobody holds it: the run is gone. Clean up while holding the lock.
        path.unlink(missing_ok=True)
        probe.release()
        _lock_path(record.run_id).unlink(missing_ok=True)
    return live


def _conflict(own: Nesting, other: RunRecord) -> list[Edge] | None:
    """The loop *other*'s order makes with *own*, or ``None`` when they agree."""
    merged = Nesting(edges={**own.edges, **{(e.source, e.target): e for e in other.edges}})
    return merged.cycle()


def waiting_message(other: RunRecord, loop: list[Edge]) -> str:
    """What the waiting run says: which run, when it started, its instruments, why."""
    order = " -> ".join([loop[0].source, *(edge.target for edge in loop)])
    started = other.started_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    return (
        f"Waiting for the run {other.run_id} (pid {other.pid}, started {started}) to end: "
        f"it uses {', '.join(other.instruments)}, in an order opposite to this run's "
        f"({order}), so the two could wait for each other for ever. Press Ctrl-C to stop "
        "waiting."
    )


def start_run(
    own: Nesting,
    *,
    station_definition: str = "",
    say: Callable[[str], None] = print,
    sleep: Callable[[float], None] = time.sleep,
) -> RunningRun | None:
    """Wait for every running run whose order conflicts with *own*, then record this run.

    Returns the record to :meth:`RunningRun.end` when the run ends, or ``None`` when the run
    has no order to keep (it keeps nothing while taking something else), so no other run
    could wait for it and it waits for none. The check and the record are made together
    under one lock, so two runs starting at once cannot both miss each other.
    """
    if not own.edges:
        return None
    run_id = uuid4()
    told: set[UUID] = set()
    gate = FileLock(_records_dir() / "gate.lock", is_singleton=False)
    while True:
        with gate:
            blocking = [
                (record, loop)
                for record in _live_records(run_id)
                if (loop := _conflict(own, record)) is not None
            ]
            if not blocking:
                lock = FileLock(_lock_path(run_id), is_singleton=False)
                lock.acquire(timeout=0)
                record = RunRecord(
                    run_id=run_id,
                    pid=os.getpid(),
                    started_at=datetime.now(UTC),
                    station_definition=station_definition,
                    edges=tuple(own.edges.values()),
                )
                path = _record_path(run_id)
                partial = path.with_suffix(".tmp")
                partial.write_text(record.model_dump_json())
                replace_file(partial, path)
                return RunningRun(record, lock)
        for record, loop in blocking:
            if record.run_id not in told:
                told.add(record.run_id)
                say(waiting_message(record, loop))
        sleep(_POLL_SECONDS)


__all__ = ["RunRecord", "RunningRun", "start_run", "waiting_message"]
