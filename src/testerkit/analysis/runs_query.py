"""Read-only query client over the runs DuckDB daemon's ``runs`` table.

Runs are populated by aggregating the unified per-run parquet on
ingest (the same source ``StepsQuery`` reads). Queries hit the
precomputed table for constant-cost lookups regardless of file count.

Pairs with :class:`StepsQuery` (per-step view) and
:class:`MeasurementsQuery` (raw measurement view) — same daemon,
same Flight client, different storage shape.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field, field_validator

from testerkit.analysis.measurement_facets import ColumnSchema, FixedColumnDescriptor
from testerkit.analysis.measurements_query import (
    FILTER_RENAMES,
    other_phase_runs_in_view,
    window_clauses,
)
from testerkit.data import runs_duckdb_manager
from testerkit.data._flight_query import FlightQueryClient
from testerkit.data._run_refusals import (
    LIST_REFUSED_COMMAND,
    TRY_AGAIN_COMMAND,
    RefusalReason,
    only_its_end_is_missing,
)
from testerkit.data._sql_helpers import (
    multi_filter_clauses,
    older_than,
    phase_clauses,
    sequence_expr,
    sql_escape,
    whole_or_star_clauses,
)
from testerkit.data.backends._event_accumulator import fold_instrument_events
from testerkit.data.data_dir import resolve_data_dir, runs_folder
from testerkit.data.event_store import EventStore
from testerkit.data.events import InstrumentConnected
from testerkit.data.index_wait import IndexNotReadyError
from testerkit.data.models import ensure_utc, station_label
from testerkit.data.page_cursor import CursorKey
from testerkit.data.read_models import station_day_expr
from testerkit.data.run_ids import in_run
from testerkit.execution._git import in_repository
from testerkit.utils.renamed_keywords import renamed_keywords

if TYPE_CHECKING:
    from testerkit.api.schemas import InstrumentView

logger = logging.getLogger(__name__)

# Operator-facing group-by dimensions only — internal IDs like
# ``station_definition`` / ``part_definition`` are not exposed.
# See feedback_operator_facing_identifiers.md.
_VALID_PARETO_GROUP_BY = frozenset(
    {
        "uut_part_number",
        "station_hostname",
        "operator_id",
        "test_phase",
        "fixture_definition",
    }
)

# Group-by dimensions for usage_stats — broader than the pareto set:
# asset/utilization reporting also allows the internal ``station_definition`` and
# ``project_name``.
_VALID_USAGE_STATS_COLUMNS = frozenset(
    {
        "uut_part_number",
        "station_hostname",
        "station_definition",
        "fixture_definition",
        "test_phase",
        "operator_id",
        "project_name",
    }
)


def usage_stats_sql(by: str) -> str:
    """Pure, no-I/O SQL builder for :meth:`RunsQuery.usage_stats` — factored
    out of the method so a divergent-query parity test (e.g. a cloud service
    that re-implements this aggregation on its own SQL dialect) can import
    the real formula instead of hand-copying it into the test file.

    ``by`` must be a column present in the ``runs`` table; an invalid name
    raises ``ValueError`` before any SQL is built, exactly as ``usage_stats``
    itself validates.
    """
    if by not in _VALID_USAGE_STATS_COLUMNS:
        raise ValueError(
            f"usage_stats: invalid group-by column {by!r}. "
            f"Must be one of {sorted(_VALID_USAGE_STATS_COLUMNS)}."
        )
    return f"""
        SELECT
            {by} AS value,
            COUNT(*) AS runs,
            COUNT(*) FILTER (WHERE outcome = 'passed') AS pass_count,
            COUNT(*) FILTER (WHERE outcome = 'failed') AS fail_count,
            COUNT(*) FILTER (WHERE outcome = 'errored') AS errored_count,
            MAX(started_at) AS last_run
        FROM runs
        WHERE {by} IS NOT NULL
        GROUP BY {by}
        ORDER BY runs DESC
    """


# What a list of runs can be sorted by: a name, and the value the list shows for it. The page
# gives a name from here, never SQL. An empty value comes last in both directions.
RUN_SORTS: dict[str, str] = {
    # as ``display_status`` words it
    "outcome": (
        "CASE WHEN started_at IS NOT NULL AND ended_at IS NULL"
        " AND outcome IS DISTINCT FROM 'aborted' THEN 'running'"
        " ELSE COALESCE(NULLIF(outcome, ''), 'waiting') END"
    ),
    "uut_serial_number": "lower(NULLIF(uut_serial_number, ''))",
    "uut_part_number": "lower(NULLIF(uut_part_number, ''))",
    # as ``station_label`` words it
    "station_label": (
        "lower(NULLIF(concat_ws(' · ', COALESCE(NULLIF(station_name, ''),"
        " NULLIF(station_definition, ''), NULLIF(station_hostname, '')),"
        " NULLIF(station_serial_number, '')), ''))"
    ),
    "station_hostname": "lower(NULLIF(station_hostname, ''))",
    "project_name": "lower(NULLIF(project_name, ''))",
    # as ``phase_label`` words it
    "test_phase": (
        "lower(CASE WHEN run_rehearsal AND test_phase <> ''"
        " THEN 'Rehearsal of ' || test_phase ELSE NULLIF(test_phase, '') END)"
    ),
    "started_at": "started_at",
    "ended_at": "ended_at",
    "num_measurements": "COALESCE(num_measurements, 0)",
}
_NEWEST_FIRST = "started_at DESC NULLS LAST, run_id DESC"


def _run_order(sort: tuple[str, bool] | None) -> str:
    """``ORDER BY`` for *sort*, a :data:`RUN_SORTS` name and whether descending; ties, and no
    sort, are newest first."""
    if sort is None:
        return _NEWEST_FIRST
    name, descending = sort
    if name not in RUN_SORTS:
        raise ValueError(f"cannot sort runs by {name!r}; use one of {sorted(RUN_SORTS)}")
    direction = "DESC" if descending else "ASC"
    return f"{RUN_SORTS[name]} {direction} NULLS LAST, {_NEWEST_FIRST}"


class RunRow(BaseModel):
    """One row from the ``runs`` table — denormalized run-level summary.

    Mirrors the service's ``runs`` table columns (see ``_rebuild_schema``).
    Field names match column names so ``RunRow(**dict_row)`` works
    directly off ``_query_dicts`` output.
    """

    file_path: str | None = Field(default=None, description="Path of the run's file.")
    run_id: str | None = Field(default=None, description="Id of the run.")
    session_id: str | None = Field(
        default=None, description="Id of the session that the run belongs to."
    )
    site_index: int | None = Field(default=None, description="Number of the site, counted from 0.")
    site_name: str | None = Field(
        default=None, description="Name of the site, if the fixture gives one."
    )
    uut_serial_number: str | None = Field(default=None, description="Serial number of the unit.")
    uut_part_number: str | None = Field(default=None, description="Part number of the unit.")
    uut_revision: str | None = Field(default=None, description="Revision of the unit.")
    uut_lot_number: str | None = Field(default=None, description="Lot number of the unit.")
    uut_identity_source: str | None = Field(
        default=None,
        description=(
            "Where the serial number and part number came from: `reported` by the unit, "
            "`operator` (a person), `agent_relayed` or `agent` (an AI agent), or `config` "
            "(the part file or a CI job). Runs saved by 0.7 say `entered` for a given number."
        ),
    )
    station_definition: str | None = Field(
        default=None,
        description=(
            "Station definition that the run used: its file name in `stations/` without `.yaml`."
        ),
    )
    station_name: str | None = Field(default=None, description="Name of the station.")
    station_hostname: str | None = Field(
        default=None, description="Network name of the station's computer."
    )
    station_serial_number: str | None = Field(
        default=None, description="Serial number of the station."
    )
    station_manufacturer: str | None = Field(
        default=None, description="Manufacturer of the station."
    )
    station_model: str | None = Field(default=None, description="Model of the station.")
    station_utc_offset_minutes: int | None = Field(
        default=None,
        description=(
            "Local time of the station at the start of the run, in minutes ahead of UTC; "
            "negative west of it."
        ),
    )
    station_timezone: str | None = Field(
        default=None, description="Name of the station's time zone, such as `America/Los_Angeles`."
    )
    machine_id: str | None = Field(
        default=None, description="Random id of the computer, the same for all its projects."
    )
    config_hash: str | None = Field(
        default=None,
        description=(
            "Checksum of the configuration that the run used; two runs with the same one "
            "had the same configuration."
        ),
    )
    run_config_uri: str | None = Field(
        default=None, description="Address of the `run_config.yaml` that the run saved."
    )
    fixture_definition: str | None = Field(
        default=None,
        description=(
            "Fixture definition that the run used: its file name in `fixtures/` without `.yaml`."
        ),
    )
    fixture_serial_number: str | None = Field(
        default=None, description="Serial number of the fixture."
    )
    fixture_manufacturer: str | None = Field(
        default=None, description="Manufacturer of the fixture."
    )
    fixture_model: str | None = Field(default=None, description="Model of the fixture.")
    outcome: str | None = Field(
        default=None,
        description=(
            "Result of the run: `passed`, `failed`, `errored`, `skipped`, `done`, "
            "`terminated` or `aborted`; empty while it is running."
        ),
    )
    message: str | None = Field(
        default=None, description="Why the run ended early; empty for a normal end."
    )
    started_at: datetime | None = Field(default=None, description="When the run started, in UTC.")
    ended_at: datetime | None = Field(
        default=None, description="When the run ended, in UTC; empty until then."
    )
    num_measurements: int | None = Field(
        default=None, description="Number of measurements in the run."
    )
    num_steps: int | None = Field(
        default=None, description="Number of recorded steps in the run; each retry counts."
    )
    test_phase: str | None = Field(
        default=None, description="Phase of the run, such as `development` or `production`."
    )
    run_rehearsal: bool | None = Field(
        default=None, description="True for a rehearsal; empty for every other run."
    )
    sequence_id: str | None = Field(
        default=None, description="Sequence that the run used; empty without one."
    )
    profile_id: str | None = Field(
        default=None, description="Profile that the run used; empty without one."
    )
    part_definition: str | None = Field(
        default=None,
        description=(
            "Part definition that the run used: its file name in `parts/` without `.yaml`."
        ),
    )
    part_name: str | None = Field(default=None, description="Name of the part.")
    part_revision: str | None = Field(default=None, description="Revision in the part's file.")
    operator_id: str | None = Field(
        default=None, description="Who ran the test, such as a login name or badge number."
    )
    operator_name: str | None = Field(default=None, description="Name of the operator.")
    project_name: str | None = Field(default=None, description="Name of the project.")
    station_location: str | None = Field(default=None, description="Where the station is.")
    git_commit: str | None = Field(
        default=None,
        description=(
            "Git commit of the project; `-dirty` at the end means that files had changes "
            "that were not committed."
        ),
    )
    git_branch: str | None = Field(default=None, description="Git branch of the project.")
    git_remote: str | None = Field(
        default=None, description="Address of the project's git repository."
    )
    python_version: str | None = Field(default=None, description="Version of Python.")
    testerkit_version: str | None = Field(default=None, description="Version of TesterKit.")
    env_fingerprint: str | None = Field(
        default=None, description="Checksum of the installed packages' lock file."
    )


# The run columns that name a definition a run used, by the kind of definition.
_DEFINITION_COLUMNS = {
    "station": "station_definition",
    "fixture": "fixture_definition",
    "part": "part_definition",
    "sequence": "sequence_id",
    "profile": "profile_id",
}


class ConfigurationRuns(BaseModel):
    """The runs of one unit that ended the same way with the same configuration and commit.

    The ``session_id``, ``site_index`` and serial numbers are those of the newest of them.
    """

    config_hash: str | None = None
    run_config_uri: str | None = None
    git_commit: str | None = None
    uut_part_number: str | None = None
    uut_serial_number: str | None = None
    outcome: str | None = None
    runs: int
    first: datetime
    last: datetime
    run_id: str
    session_id: str | None = None
    site_index: int | None = None
    station_serial_number: str | None = None
    fixture_serial_number: str | None = None
    fixture_definition: str | None = None
    station_definition: str | None = None
    part_definition: str | None = None
    sequence_id: str | None = None
    profile_id: str | None = None
    git_remote: str | None = None

    @field_validator("first", "last")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return ensure_utc(value)


class RefusedRunFiles(BaseModel):
    """Run files the index refused, counted by reason.

    One plain sentence and one next step per reason: ``older_format`` and
    ``newer_format`` (the file's data-format stamp), ``damaged_file`` (damaged contents),
    ``other`` (TesterKit could not add the run) and ``not_saved`` (the run's file
    could not be written, so there is no file).
    """

    older_format: int = 0
    older_versions: list[str] = []
    newer_format: int = 0
    newer_versions: list[str] = []
    damaged_file: int = 0
    other: int = 0
    not_saved: int = 0
    # Listed, as aborted; only the real end could not be saved. Not in ``total``.
    end_not_saved: int = 0

    @property
    def total(self) -> int:
        return (
            self.older_format + self.newer_format + self.damaged_file + self.other + self.not_saved
        )

    def notice_lines(self, where: str) -> list[str]:
        """The notice for the runs listings: one line per reason, none when nothing was refused.

        ``where`` is the data folder as the user knows it (a project-relative path).
        """
        lines: list[str] = []
        if self.older_format:
            lines.append(
                _format_notice(
                    self.older_format,
                    where,
                    "written by an older TesterKit",
                    self.older_versions,
                    "See the upgrade notes.",
                )
            )
        if self.newer_format:
            lines.append(
                _format_notice(
                    self.newer_format,
                    where,
                    "written by a newer TesterKit",
                    self.newer_versions,
                    "Upgrade TesterKit on this computer to see "
                    + ("it." if self.newer_format == 1 else "them."),
                )
            )
        if self.damaged_file:
            n = self.damaged_file
            files = "1 run file" if n == 1 else f"{n} run files"
            still, them = ("It is", "it") if n == 1 else ("They are", "them")
            lines.append(
                f"{files} in {where} {'is' if n == 1 else 'are'} damaged and cannot be opened. "
                f"{still} still on disk. `{LIST_REFUSED_COMMAND}` lists {them}."
            )
        if self.other:
            n = self.other
            runs = "1 run" if n == 1 else f"{n} runs"
            still, them = ("It is", "it") if n == 1 else ("They are", "them")
            lines.append(
                f"{runs} in {where} could not be listed. "
                f"{still} still on disk. `{LIST_REFUSED_COMMAND}` shows why; "
                f"`{TRY_AGAIN_COMMAND}` tries {them} again."
            )
        if self.not_saved:
            n = self.not_saved
            runs = "1 run" if n == 1 else f"{n} runs"
            them = "it" if n == 1 else "them"
            lines.append(
                f"{runs} in {where} could not be saved. `{LIST_REFUSED_COMMAND}` shows why; "
                f"`{TRY_AGAIN_COMMAND}` tries {them} again."
            )
        if self.end_not_saved:
            n = self.end_not_saved
            subject = "1 run is" if n == 1 else f"{n} runs are"
            whose = "its" if n == 1 else "their"
            lines.append(
                f"{subject} listed as aborted because {whose} real end could not be saved."
            )
        return lines


def _format_notice(n: int, where: str, cause: str, versions: list[str], next_step: str) -> str:
    """One data-format notice line (older or newer), singular or plural."""
    subject = f"{n} run in {where} was" if n == 1 else f"{n} runs in {where} were"
    fmt = f" (data format {', '.join(versions)})" if versions else ""
    return (
        f"{subject} {cause}{fmt} and {'is' if n == 1 else 'are'} not shown. "
        f"{'It is' if n == 1 else 'They are'} still on disk. {next_step}"
    )


_REASON_LABELS: dict[RefusalReason, str] = {
    RefusalReason.OLDER_FORMAT: "Older format",
    RefusalReason.NEWER_FORMAT: "Newer format",
    RefusalReason.DAMAGED_FILE: "Damaged file",
    RefusalReason.OTHER: "Not listed",
    RefusalReason.NOT_SAVED: "Not saved",
}


class RefusedRun(BaseModel):
    """One run the index refused, as recorded at refusal.

    The identity fields come from the run's own file, or from its file name when the file
    will not open. ``file`` is ``<date folder>/<file name>``, never a data-directory path,
    and empty for a run whose file could not be written.
    """

    run_id: str | None = None
    started_at: datetime | None = None
    uut_serial_number: str | None = None
    project_name: str | None = None
    station_name: str | None = None
    station_definition: str | None = None
    station_serial_number: str | None = None
    station_hostname: str | None = None
    reason: RefusalReason
    # Why, in the system's words (the real cause); shown to engineers, not in the banner.
    error: str | None = None
    refused_version: str | None = None
    last_attempted_at: datetime | None = None
    file: str
    # The run file's full path (``unsaved:<run id>`` when there is none); used to try the run
    # again, never serialized.
    file_path: str = Field(default="", exclude=True, json_schema_extra={"reference": "hidden"})

    @property
    def reason_label(self) -> str:
        if only_its_end_is_missing(self.error):
            return "End not saved"
        return _REASON_LABELS[self.reason]

    @property
    def station_label(self) -> str:
        """What lists call the station (:func:`testerkit.data.models.station_label`)."""
        return station_label(
            name=self.station_name,
            definition=self.station_definition,
            serial_number=self.station_serial_number,
        )


def _run_window(since: str | None, until: str | None) -> list[str]:
    """``since`` / ``until`` on the runs table, as every metric reads them: a date is the
    station's day, itself included, and a date with a time is that moment."""
    station_day = station_day_expr("started_at", "station_utc_offset_minutes")
    return window_clauses(since, until, day_expr=station_day, started_expr="started_at")


def _project_clauses(
    project_name: str | list[str] | None,
    git_remote: str | list[str] | None,
    *,
    saved_remotes: Callable[[], list[str | None]],
) -> list[str]:
    """The filters by project. A name matches without regard to capitals. With a repository
    address, the runs are those of the rule of the versions page (:func:`in_repository`):
    ``saved_remotes`` gives the addresses the runs saved, as they saved them."""
    names = [project_name] if isinstance(project_name, str) else list(project_name or [])
    names = [n for n in names if n]
    remotes = [git_remote] if isinstance(git_remote, str) else list(git_remote or [])
    remotes = [r for r in remotes if r]
    clauses: list[str] = []
    if names:
        given = ", ".join(f"lower('{sql_escape(n)}')" for n in names)
        clauses.append(f"lower(NULLIF(project_name, '')) IN ({given})")
    if remotes:
        if not names:  # only a project without a name is found by its address alone
            clauses.append("COALESCE(project_name, '') = ''")
        matching = [
            saved or ""
            for saved in saved_remotes()
            if any(in_repository(saved, remote, named=bool(names)) for remote in remotes)
        ]
        if matching:
            quoted = ", ".join(f"'{sql_escape(saved)}'" for saved in matching)
            clauses.append(f"COALESCE(git_remote, '') IN ({quoted})")
        else:
            clauses.append("FALSE")
    return clauses


def _run_clauses(
    *,
    include_incomplete: bool,
    without_part: bool,
    columns: dict[str, str | list[str] | None],
    since: str | None,
    until: str | None,
    uut_serial_number: str | list[str] | None,
    instrument_role: str | list[str] | None,
    instrument_serial_number: str | list[str] | None,
    project_name: str | list[str] | None,
    git_remote: str | list[str] | None,
    saved_remotes: Callable[[], list[str | None]],
) -> list[str]:
    """The filters of a list of runs, the same for its pages and its count."""
    clauses: list[str] = []
    if not include_incomplete:
        clauses.append("ended_at IS NOT NULL")
    if without_part:
        clauses.append("COALESCE(uut_part_number, '') = ''")
    clauses.extend(multi_filter_clauses(columns))
    clauses.extend(whole_or_star_clauses({"uut_serial_number": uut_serial_number}))
    # One instrument of the run has to match both. A mock stands in for an instrument and is
    # not it, so it never matches.
    instrument = whole_or_star_clauses(
        {"role": instrument_role, "serial_number": instrument_serial_number}
    )
    if instrument:
        clauses.append(
            "run_id IN (SELECT run_id FROM instruments WHERE mocked IS NOT TRUE "
            f"AND {' AND '.join(instrument)})"
        )
    clauses.extend(_run_window(since, until))
    clauses.extend(_project_clauses(project_name, git_remote, saved_remotes=saved_remotes))
    return clauses


NO_MATCH = "No runs match these filters."


def no_match_hint(filters: Mapping[str, object]) -> str | None:
    """What an empty list of runs says about its filters, or ``None`` without one.

    *filters* are those given, by the names of :meth:`RunsQuery.list_recent`; an empty one
    counts as not given. How to ask for a part of a serial number is said only when that
    number, given whole, is the only filter: otherwise another one may have emptied the list.
    """
    given = {name: value for name, value in filters.items() if value}
    if not given:
        return None
    if len(given) == 1:
        ((name, value),) = given.items()
        numbers = [value] if isinstance(value, str) else value
        if name in ("uut_serial_number", "instrument_serial_number"):
            if isinstance(numbers, list) and len(numbers) == 1 and "*" not in numbers[0]:
                return (
                    f"No runs for {numbers[0]}. For numbers that start with it, type {numbers[0]}*."
                )
    return NO_MATCH


class RunsQuery:
    """Read-only client over the runs service's ``runs`` table.

    Construct once and reuse — no explicit close needed::

        q = RunsQuery()
        recent = q.list_recent(limit=20)
        run = q.get("run-001-abc")

    Or use as a context manager for deterministic cleanup::

        with RunsQuery() as q:
            recent = q.list_recent(limit=20)
    """

    def __init__(self, *, _data_dir: Path | str | None = None) -> None:
        data_dir = resolve_data_dir(_data_dir)
        self._data_dir = data_dir
        self._runs_dir = runs_folder(data_dir)
        self._runs_dir.mkdir(parents=True, exist_ok=True)

        location = runs_duckdb_manager.acquire(self._runs_dir)
        self._flight = FlightQueryClient(
            location,
            "runs",
            reacquire=lambda: runs_duckdb_manager.acquire(self._runs_dir),
            label="RunsQuery",
        )

    def _query_dicts(self, sql: str) -> list[dict[str, Any]]:
        return self._flight.query(sql)

    def _saved_remotes(self) -> list[str | None]:
        """The repository addresses the runs saved, as they saved them."""
        return [r["v"] for r in self._query_dicts("SELECT DISTINCT git_remote AS v FROM runs")]

    def close(self) -> None:
        """Release service ref and close Flight client."""
        self._flight.close()
        runs_duckdb_manager.release(self._runs_dir)

    def __enter__(self) -> RunsQuery:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def index_built(self) -> bool:
        """Whether the runs index is built, without waiting for it. It stays true while a running
        service only reads new files. A service that starts again is not built until it has read
        the files written while none ran.

        Until then a query waits for it.
        """
        return self._flight.index_built()

    @renamed_keywords({**FILTER_RENAMES, "serial": "uut_serial_number"})
    def list_recent(
        self,
        limit: int = 50,
        *,
        offset: int = 0,
        include_incomplete: bool = False,
        test_phase: str | list[str] | None = None,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
        outcome: str | list[str] | None = None,
        uut_serial_number: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        instrument_role: str | list[str] | None = None,
        instrument_serial_number: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        without_part: bool = False,
        project_name: str | list[str] | None = None,
        git_remote: str | list[str] | None = None,
        _after: CursorKey | None = None,
        _sort: tuple[str, bool] | None = None,
    ) -> list[RunRow]:
        """Return one page of recent runs, most recent first.

        Args:
            limit: Max rows in the page.
            offset: Skip this many rows before returning ``limit``.
                ``offset = (page - 1) * rows_per_page`` for the
                Quasar server-side-pagination pattern.
            include_incomplete: Default ``False`` — only finalized
                runs (``ended_at IS NOT NULL``). UI list pages that
                surface in-flight runs pass ``True``.
            test_phase / uut_part_number / station_hostname / uut_lot_number / profile_id /
                sequence_id / outcome: Multi-value filters, named like the columns of a run.
                ``str`` collapses to ``=``, ``list`` to ``IN (…)``. ``None`` / empty
                contributes nothing.
            uut_serial_number / instrument_role / instrument_serial_number: The whole number
                or role; ``*`` stands for any characters (``A-1*``). A list matches any of
                its values. Upper and lower case differ. The two instrument filters are matched
                on one instrument of the run, as recorded in :meth:`instruments`; mocks are
                left out.
            station_definition: The station file's id, filtered the same way.
            since / until: ISO 8601 strings, both ends included. A date is the
                station's day; a date with a time is that moment (UTC without an
                offset). ``None`` / empty contributes nothing.
            without_part: Only runs that have no part number.
            project_name: The project's name, without regard to capitals.
            git_remote: The repository's address, in any form: the SSH and HTTPS forms of one
                repository match. Without ``project_name``, only runs that saved no project
                name are given: runs of named projects are left out. With it, a run that saved
                no address counts by its name.
        """
        clauses = _run_clauses(
            include_incomplete=include_incomplete,
            without_part=without_part,
            columns={
                "test_phase": test_phase,
                "uut_part_number": uut_part_number,
                "station_hostname": station_hostname,
                "uut_lot_number": uut_lot_number,
                "profile_id": profile_id,
                sequence_expr(): sequence_id,
                "outcome": outcome,
                "station_definition": station_definition,
            },
            since=since,
            until=until,
            uut_serial_number=uut_serial_number,
            instrument_role=instrument_role,
            instrument_serial_number=instrument_serial_number,
            project_name=project_name,
            git_remote=git_remote,
            saved_remotes=self._saved_remotes,
        )
        if _after is not None and _sort is not None:
            raise ValueError("a cursor follows the newest-first order; it takes no sort")
        if _after is not None:  # a page of an answer: the runs after this start and id
            clauses.append(older_than("started_at", "run_id", _after[0], str(_after[1])))
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self._query_dicts(f"""
            SELECT *
            FROM runs
            {where}
            ORDER BY {_run_order(_sort)}
            LIMIT {int(limit)} OFFSET {int(offset)}
        """)
        return [RunRow(**r) for r in rows]

    def get(self, run_id: str) -> RunRow | None:
        """Return the run ``run_id`` names; ``None`` if there is none.

        A whole id finds that run only. A shorter start of an id, of any length, finds the one
        run that starts with it, and is an error when several do.

        Returns whatever's in the table — including in-flight rows.
        Single-id lookup; the caller asked for this specific run.

        """
        return self._row_of(run_id)

    def _row_of(self, run_id: str) -> RunRow | None:
        rows = self._query_dicts(f"""
            SELECT *
            FROM runs
            WHERE {in_run(run_id, self._query_dicts)}
            LIMIT 1
        """)
        return RunRow(**rows[0]) if rows else None

    def instruments(self, run_id: str) -> list[InstrumentView]:
        """The instruments run ``run_id`` recorded, one for each role. A run that is not saved,
        because it is going on, just ended or was killed, is read from its events."""
        from testerkit.api.schemas import instruments_from_records

        rows = self._query_dicts(f"""
            SELECT *
            FROM instruments
            WHERE {in_run(run_id, self._query_dicts)}
            ORDER BY role
        """)
        return instruments_from_records(rows or self._instruments_from_events(run_id))

    def _instruments_from_events(self, run_id: str) -> list[dict[str, Any]]:
        """What the run has connected so far; none when its events cannot be read."""
        try:
            events = EventStore.get_shared(self._data_dir).events(
                run_id_prefix=run_id, event_type="instrument.connected"
            )
        except IndexNotReadyError:
            raise
        except Exception:  # noqa: BLE001 — the run is shown without them
            logger.warning("The instruments of run %s could not be read", run_id, exc_info=True)
            return []
        folded = fold_instrument_events(InstrumentConnected.model_validate(e) for e in events)
        return sorted(folded, key=lambda entry: entry["role"])

    def list_for_session(
        self,
        session_id: str,
        *,
        include_incomplete: bool = False,
    ) -> list[RunRow]:
        """Return all runs sharing a ``session_id`` (multi-UUT siblings).

        Default excludes in-flight rows; pass ``include_incomplete=True``
        to surface running peers (e.g. live multi-site view).
        """
        ended_clause = "" if include_incomplete else "AND ended_at IS NOT NULL"
        rows = self._query_dicts(f"""
            SELECT *
            FROM runs
            WHERE session_id = '{sql_escape(session_id)}'
            {ended_clause}
            ORDER BY started_at
        """)
        return [RunRow(**r) for r in rows]

    @renamed_keywords(FILTER_RENAMES)
    def pareto(
        self,
        *,
        group_by: str = "uut_part_number",
        top_n: int = 10,
        test_phase: str | list[str] | None = None,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Pareto of failing runs grouped by ``group_by`` column.

        Answers "where are the failures concentrated?" at the run
        level — most-failing parts, most-failing stations, etc.
        Default groups by ``uut_part_number`` (a.k.a. part) since
        that's the most useful pareto for an operator: which part
        SKU is hurting yield.

        ``failed_count`` includes both ``failed`` and ``errored``
        outcomes — both mean the run did not pass. ``terminated`` /
        ``aborted`` are excluded (operator stops, not part
        failures). Sorted by ``failed_count`` descending; ties broken
        by ``total`` descending so a low-volume group with 100% fail
        rate doesn't outrank a high-volume group with the same fail
        count.

        Args:
            group_by: Column to group by — ``uut_part_number``
                (part), ``station_hostname``, ``operator_id``,
                ``test_phase``, ``fixture_definition``. Validated against an
                allowlist; bad values raise ``ValueError``. Only values are
                ranked: a run without one has no row. Rows are by this column
                alone: with ``station_hostname``, the runs of all station
                definitions on one computer are one row.
            top_n: Max rows.
            test_phase / uut_part_number / station_hostname / uut_lot_number / profile_id /
                sequence_id / since / until: Filter the run set before grouping. Same semantics
                as the ``MeasurementsQuery`` filters, including the development rule: with no
                ``test_phase``, ``development`` runs are hidden only when the other filters leave
                measurements from another phase (``"all"`` = no phase filter). A date in
                ``since`` / ``until`` is a station day, itself included; a time is compared with
                when the run started.
        """
        if group_by not in _VALID_PARETO_GROUP_BY:
            raise ValueError(
                f"Invalid group_by={group_by!r}; must be one of {sorted(_VALID_PARETO_GROUP_BY)}"
            )
        clauses = self._pareto_clauses(
            test_phase=test_phase,
            uut_part_number=uut_part_number,
            station_hostname=station_hostname,
            station_definition=station_definition,
            since=since,
            until=until,
            uut_lot_number=uut_lot_number,
            profile_id=profile_id,
            sequence_id=sequence_id,
        )
        where = " AND ".join([*clauses, f"COALESCE({group_by}, '') != ''"])
        return self._query_dicts(f"""
            SELECT
                {group_by} AS bucket,
                COUNT(*) FILTER (WHERE outcome IN ('failed', 'errored')) AS failed_count,
                COUNT(*) AS total,
                CAST(
                    100.0 * COUNT(*) FILTER (WHERE outcome IN ('failed', 'errored'))
                    / COUNT(*)
                    AS DOUBLE
                ) AS fail_rate_pct
            FROM runs
            WHERE {where}
            GROUP BY {group_by}
            HAVING failed_count > 0
            ORDER BY failed_count DESC, total DESC
            LIMIT {int(top_n)}
        """)

    def _failures_lack_value(
        self,
        group_by: str,
        *,
        test_phase: str | list[str] | None = None,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
    ) -> bool:
        """Whether a failed run under these filters has no value for ``group_by``, so
        :meth:`pareto` could not rank it."""
        clauses = self._pareto_clauses(
            test_phase=test_phase,
            uut_part_number=uut_part_number,
            station_hostname=station_hostname,
            station_definition=station_definition,
            since=since,
            until=until,
            uut_lot_number=uut_lot_number,
            profile_id=profile_id,
            sequence_id=sequence_id,
        )
        where = " AND ".join(
            [*clauses, f"COALESCE({group_by}, '') = ''", "outcome IN ('failed', 'errored')"]
        )
        return bool(self._query_dicts(f"SELECT 1 FROM runs WHERE {where} LIMIT 1"))

    def _pareto_clauses(
        self,
        *,
        test_phase: str | list[str] | None,
        uut_part_number: str | list[str] | None,
        station_hostname: str | list[str] | None,
        station_definition: str | list[str] | None,
        since: str | None,
        until: str | None,
        uut_lot_number: str | list[str] | None,
        profile_id: str | list[str] | None,
        sequence_id: str | list[str] | None,
    ) -> list[str]:
        """The ``WHERE`` clauses that pick the runs of a Pareto."""
        clauses = ["ended_at IS NOT NULL"]
        # The station's computer and its station file, each by its own column.
        clauses.extend(
            multi_filter_clauses(
                {
                    "uut_part_number": uut_part_number,
                    "station_hostname": station_hostname,
                    "station_definition": station_definition,
                    "uut_lot_number": uut_lot_number,
                    "profile_id": profile_id,
                    sequence_expr(): sequence_id,
                }
            )
        )
        # ``since`` / ``until`` select the same runs as on the measurement tabs.
        clauses.extend(_run_window(since, until))

        def other_phase_exists() -> bool:
            return other_phase_runs_in_view(
                self._query_dicts,
                uut_part_number=uut_part_number,
                station_hostname=station_hostname,
                station_definition=station_definition,
                since=since,
                until=until,
                uut_lot_number=uut_lot_number,
                profile_id=profile_id,
                sequence_id=sequence_id,
            )

        clauses.extend(
            phase_clauses("test_phase", test_phase, other_phase_exists=other_phase_exists)
        )
        return clauses

    def configuration_runs(
        self,
        *,
        project: str | None,
        kind: str | None = None,
        definitions: tuple[str, ...] = (),
    ) -> list[ConfigurationRuns]:
        """The ended runs of one project, grouped by what they used and by unit.

        Args:
            project: The project's name; ``None`` for the runs that have none.
            kind: With *definitions*, only runs that name one of them as their station,
                fixture, part, sequence or profile.
            definitions: The definitions' ids.
        """
        clauses = [
            "ended_at IS NOT NULL",
            f"coalesce(project_name, '') = '{sql_escape(project or '')}'",
        ]
        column = _DEFINITION_COLUMNS.get(kind or "")
        if column and definitions:
            named = ", ".join(f"'{sql_escape(d)}'" for d in definitions)
            clauses.append(f"{column} IN ({named})")
        newest = (
            "run_id",
            "session_id",
            "site_index",
            "station_serial_number",
            "fixture_serial_number",
            "fixture_definition",
            "station_definition",
            "part_definition",
            "sequence_id",
            "profile_id",
            "run_config_uri",
        )
        columns = ", ".join(f"arg_max({c}, started_at) AS {c}" for c in newest)
        key = "config_hash, git_commit, git_remote, uut_part_number, uut_serial_number, outcome"
        rows = self._query_dicts(f"""
            SELECT {key}, COUNT(*) AS runs, MIN(started_at) AS first,
                   MAX(started_at) AS last, {columns}
            FROM runs
            WHERE {" AND ".join(clauses)}
            GROUP BY {key}
        """)
        return [ConfigurationRuns(**r) for r in rows]

    @renamed_keywords(FILTER_RENAMES)
    def count(
        self,
        *,
        include_incomplete: bool = False,
        test_phase: str | list[str] | None = None,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
        outcome: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        uut_serial_number: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        instrument_role: str | list[str] | None = None,
        instrument_serial_number: str | list[str] | None = None,
        project_name: str | list[str] | None = None,
        git_remote: str | list[str] | None = None,
    ) -> int:
        """Total number of runs matching the same filters as :meth:`list_recent`.

        ``include_incomplete=False`` (default) counts only finalized
        runs (``ended_at IS NOT NULL``). Filter args mirror
        :meth:`list_recent` so the count and the page agree on what's
        being shown.
        """
        clauses = _run_clauses(
            include_incomplete=include_incomplete,
            without_part=False,
            columns={
                "test_phase": test_phase,
                "uut_part_number": uut_part_number,
                "station_hostname": station_hostname,
                "uut_lot_number": uut_lot_number,
                "profile_id": profile_id,
                sequence_expr(): sequence_id,
                "outcome": outcome,
                "station_definition": station_definition,
            },
            since=since,
            until=until,
            uut_serial_number=uut_serial_number,
            instrument_role=instrument_role,
            instrument_serial_number=instrument_serial_number,
            project_name=project_name,
            git_remote=git_remote,
            saved_remotes=self._saved_remotes,
        )
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self._query_dicts(f"SELECT COUNT(*) AS n FROM runs{where}")
        return int(rows[0]["n"]) if rows else 0

    def distinct_filter_values(self) -> dict[str, list[str]]:
        """Return distinct values for each filterable run column.

        Used by the /results filter strip to populate the
        multi-select dropdowns. Only non-null, non-empty values
        appear; sort is alphabetical for consistent UI.

        Per-column failure isolation: any column the service's
        schema doesn't know about raises ``FlightPermanentError``
        (fast-fail, classified at the Flight layer); we catch
        per-column and yield an empty list for it. The other
        columns are unaffected. New columns can be added without
        coordinating a schema bump first — the dropdown stays
        empty until the column actually exists.
        """
        from testerkit.data._flight_errors import FlightPermanentError

        out: dict[str, list[str]] = {}
        columns = {
            column: (column, f"WHERE {column} IS NOT NULL AND {column} != ''")
            for column in (
                "test_phase",
                "uut_part_number",
                "station_hostname",
                "station_definition",
                "profile_id",
            )
        }
        # The runs with no sequence are a choice of their own.
        columns["sequence_id"] = (sequence_expr(), "")
        for column, (value, where) in columns.items():
            try:
                rows = self._query_dicts(
                    f"SELECT DISTINCT {value} AS v FROM runs {where} ORDER BY v"
                )
                out[column] = [r["v"] for r in rows]
            except FlightPermanentError:
                out[column] = []
        # One name for those that differ only in capitals, which the filter matches alike.
        try:
            rows = self._query_dicts(
                "SELECT min(project_name) AS v FROM runs WHERE project_name != '' "
                "GROUP BY lower(project_name) ORDER BY lower(project_name)"
            )
            out["project_name"] = [r["v"] for r in rows]
        except FlightPermanentError:
            out["project_name"] = []
        # The roles of the instruments the runs recorded.
        try:
            rows = self._query_dicts(
                "SELECT DISTINCT role AS v FROM instruments "
                "WHERE role != '' AND mocked IS NOT TRUE ORDER BY v"
            )
            out["instrument_role"] = [r["v"] for r in rows]
        except FlightPermanentError:
            out["instrument_role"] = []
        return out

    def refused_files(self) -> RefusedRunFiles:
        """Count the runs that are not in the lists, by reason.

        A data-format stamp older (or absent) or newer than this TesterKit reads, damaged
        contents (``damaged_file``), a run TesterKit could not add (``other``), and a run
        whose file could not be written (``not_saved``). A reason this version does not know
        counts as ``damaged_file``.
        """
        rows = self._query_dicts(
            "SELECT reason, error, refused_version FROM _ingested WHERE status = 'quarantined'"
        )
        older: set[str] = set()
        newer: set[str] = set()
        counts = {reason: 0 for reason in RefusalReason}
        end_not_saved = 0
        for row in rows:
            try:
                reason = RefusalReason(row["reason"])
            except ValueError:
                reason = RefusalReason.DAMAGED_FILE
            if reason is RefusalReason.NOT_SAVED and only_its_end_is_missing(row["error"]):
                end_not_saved += 1
                continue
            counts[reason] += 1
            if row["refused_version"]:
                if reason is RefusalReason.OLDER_FORMAT:
                    older.add(row["refused_version"])
                elif reason is RefusalReason.NEWER_FORMAT:
                    newer.add(row["refused_version"])
        return RefusedRunFiles(
            older_format=counts[RefusalReason.OLDER_FORMAT],
            older_versions=sorted(older),
            newer_format=counts[RefusalReason.NEWER_FORMAT],
            newer_versions=sorted(newer),
            damaged_file=counts[RefusalReason.DAMAGED_FILE],
            other=counts[RefusalReason.OTHER],
            not_saved=counts[RefusalReason.NOT_SAVED],
            end_not_saved=end_not_saved,
        )

    def refused_runs(self) -> list[RefusedRun]:
        """The runs the index refused, newest first, each with who it is and the real cause.

        Reads only what the index recorded at refusal; no run file is opened.
        """
        rows = self._query_dicts(
            "SELECT path, reason, error, refused_version, last_attempted_at, run_id, started_at, "
            "uut_serial_number, project_name, station_name, station_definition, "
            "station_serial_number, station_hostname FROM _ingested "
            "WHERE status = 'quarantined' "
            "ORDER BY started_at DESC NULLS LAST, last_attempted_at DESC"
        )
        out: list[RefusedRun] = []
        for row in rows:
            try:
                reason = RefusalReason(row["reason"])
            except ValueError:
                reason = RefusalReason.DAMAGED_FILE
            path = Path(str(row["path"]))
            out.append(
                RefusedRun(
                    run_id=row["run_id"],
                    started_at=row["started_at"],
                    uut_serial_number=row["uut_serial_number"],
                    project_name=row["project_name"],
                    station_name=row["station_name"],
                    station_definition=row["station_definition"],
                    station_serial_number=row["station_serial_number"],
                    station_hostname=row["station_hostname"],
                    reason=reason,
                    error=row["error"],
                    refused_version=row["refused_version"],
                    last_attempted_at=row["last_attempted_at"],
                    file=""
                    if reason is RefusalReason.NOT_SAVED
                    else f"{path.parent.name}/{path.name}",
                    file_path=str(row["path"]),
                )
            )
        return out

    def count_by_outcome(self) -> dict[str, int]:
        """Return ``{outcome: count}`` over all runs."""
        rows = self._query_dicts("""
            SELECT outcome, COUNT(*) AS n
            FROM runs
            GROUP BY outcome
        """)
        return {(r["outcome"] or "unknown"): r["n"] for r in rows}

    def usage_stats(self, by: str) -> list[dict[str, Any]]:
        """Aggregate run stats grouped by a column, entirely in SQL.

        Returns ``[{value, runs, pass_count, fail_count, errored_count,
        last_run}, ...]`` sorted by ``runs`` descending. ``by`` must be
        a column present in the ``runs`` table; an invalid name raises
        ``ValueError`` before any SQL is sent.

        Using SQL aggregation instead of Python-side grouping means the
        service returns one row per distinct value rather than up to
        ``limit`` full run rows — safe regardless of total run count.
        """
        sql = usage_stats_sql(by)
        return self._query_dicts(sql)

    def describe_columns(self) -> ColumnSchema:
        """Return the ``runs`` table's column schema."""
        rows = self._query_dicts("DESCRIBE runs")
        fixed = [
            FixedColumnDescriptor(name=str(r["column_name"]), column_type=str(r["column_type"]))
            for r in rows
        ]
        return ColumnSchema(fixed=fixed, fields=[])
