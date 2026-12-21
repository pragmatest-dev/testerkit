"""List the runs the index refused, and try adding them again (Y218 163, 164).

One service behind every surface: ``testerkit runs --refused`` and
``testerkit runs add-again`` (CLI), ``GET /runs/refused`` and
``POST /runs/refused/try-adding-again`` (HTTP), the ``testerkit_runs`` MCP tool, and the
Results page. Trying again only re-reads the refused files; it never deletes one.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel

from testerkit.analysis.runs_query import RefusedRun, RefusedRunFiles, RunsQuery
from testerkit.data._run_refusals import RefusalReason
from testerkit.data.run_store import RunStore


class RefusedRunsReport(BaseModel):
    """``GET /runs/refused``: how many runs were refused, by reason, and which runs."""

    summary: RefusedRunFiles
    runs: list[RefusedRun]


class TryAddingAgainOutcome(StrEnum):
    """What happened to one refused run when it was tried again."""

    ADDED = "added"
    STILL_NOT_ADDED = "still_not_added"
    NO_LONGER_ON_DISK = "no_longer_on_disk"


class TryAddingAgainRun(BaseModel):
    """One refused run's result: who it is, what happened, and (if refused) why."""

    run_id: str | None = None
    started_at: datetime | None = None
    uut_serial_number: str | None = None
    file: str
    outcome: TryAddingAgainOutcome
    # Set when the run is still not added: its reason now, and the system's words.
    reason: RefusalReason | None = None
    error: str | None = None


class TryAddingAgainResult(BaseModel):
    """``POST /runs/refused/try-adding-again``: one entry per refused run that was tried."""

    added: int = 0
    still_not_added: int = 0
    no_longer_on_disk: int = 0
    runs: list[TryAddingAgainRun] = []


def refused_runs_report(*, data_dir: Path | str | None = None) -> RefusedRunsReport:
    """The refused runs and their counts by reason, from what the index recorded."""
    with RunsQuery(_data_dir=data_dir) as q:
        return RefusedRunsReport(summary=q.refused_files(), runs=q.refused_runs())


def try_adding_refused_runs_again(*, data_dir: Path | str | None = None) -> TryAddingAgainResult:
    """Re-read every refused run file once and report what happened to each run.

    Each file gets one attempt, answered at once (no waiting for a briefly unreadable file).
    A run that is added leaves the list; one that still fails stays, with its new reason; one
    whose file is gone is removed from the list. Never deletes a run file.
    """
    with RunsQuery(_data_dir=data_dir) as q:
        before = q.refused_runs()
    if not before:
        return TryAddingAgainResult()
    with RunStore(_data_dir=data_dir) as store:
        for run in before:
            store.notify_new_run(Path(run.file_path), single_attempt=True)
    with RunsQuery(_data_dir=data_dir) as q:
        after = {r.file_path: r for r in q.refused_runs()}
    result = TryAddingAgainResult()
    for run in before:
        still = after.get(run.file_path)
        if still is not None:
            outcome = TryAddingAgainOutcome.STILL_NOT_ADDED
            result.still_not_added += 1
        elif Path(run.file_path).exists():
            outcome = TryAddingAgainOutcome.ADDED
            result.added += 1
        else:
            outcome = TryAddingAgainOutcome.NO_LONGER_ON_DISK
            result.no_longer_on_disk += 1
        result.runs.append(
            TryAddingAgainRun(
                run_id=run.run_id,
                started_at=run.started_at,
                uut_serial_number=run.uut_serial_number,
                file=run.file,
                outcome=outcome,
                reason=still.reason if still is not None else None,
                error=still.error if still is not None else None,
            )
        )
    return result
