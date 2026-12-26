"""Reports on saved results, through ``testerkit.queries``.

Run it in the folder of a project, such as an example that has run before:

    cd examples/02-verify
    uv run pytest
    uv run python ../scripts/query_results.py                  # every report
    uv run python ../scripts/query_results.py runs             # the latest runs
    uv run python ../scripts/query_results.py yield            # units that passed, by day
    uv run python ../scripts/query_results.py failures         # which measurements fail most
    uv run python ../scripts/query_results.py ppk              # process performance (Ppk)
    uv run python ../scripts/query_results.py values v_rail    # how the readings are spread

The ``testerkit`` command prints the same without a script: ``testerkit runs``,
``testerkit metrics summary``, ``testerkit metrics pareto`` and ``testerkit metrics ppk``.
"""

from __future__ import annotations

import sys

from testerkit.queries import MeasurementsQuery, RunsQuery


def runs() -> None:
    print("\nLatest runs")
    with RunsQuery() as query:
        for run in query.list_recent(limit=10):
            started = f"{run.started_at:%Y-%m-%d %H:%M}" if run.started_at else "-"
            print(f"  {started}  {run.uut_serial_number or '-':<12}  {run.outcome}")


def yields() -> None:
    print("\nYield by day")
    with MeasurementsQuery() as query:
        for row in query.yield_summary():
            passed = f"{row.first_pass_passed} of {row.first_pass_total}"
            print(f"  {row.period}  {row.part or '-':<16}  {passed} passed first time")


def failures() -> None:
    print("\nMeasurements that fail most")
    with MeasurementsQuery() as query:
        for row in query.pareto():
            print(f"  {row.measurement_name}: {row.fail_count} of {row.total_count} failed")


def ppk() -> None:
    print("\nProcess performance, with 10 readings or more")
    with MeasurementsQuery() as query:
        for row in query.ppk():
            ppk_value = "-" if row.ppk is None else f"{row.ppk:.2f}"
            print(f"  {row.measurement_name}: Ppk {ppk_value} from {row.n} readings")


def values(measurement: str) -> None:
    print(f"\nReadings of {measurement}")
    with MeasurementsQuery() as query:
        for row in query.histogram(field=measurement, bins=10):
            print(f"  {row.x:.4g}: {row.y}")


REPORTS = {"runs": runs, "yield": yields, "failures": failures, "ppk": ppk}


def main(args: list[str]) -> None:
    if not args:
        for report in REPORTS.values():
            report()
    elif len(args) == 1 and args[0] in REPORTS:
        REPORTS[args[0]]()
    elif len(args) == 2 and args[0] == "values":
        values(args[1])
    else:
        raise SystemExit(f"Usage: query_results.py [{' | '.join(REPORTS)} | values <measurement>]")


if __name__ == "__main__":
    main(sys.argv[1:])
