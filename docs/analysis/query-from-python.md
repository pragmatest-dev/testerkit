# Query from Python

At the end you have a script that reads saved [runs](../runs/runs.md), steps and measurements, and prints the yield. You need a project with runs, and the [data model](../data/data-model.md): a run has steps, and steps have measurements.

## Query classes

`testerkit.queries` reads the same data as the operator UI, TesterKit's screens in the browser, and gives you Python objects, so your script and the screens show the same runs:

| Class | Reads |
|---|---|
| `RunsQuery` | the runs, one for each unit tested |
| `StepsQuery` | the steps of a run and their conditions |
| `MeasurementsQuery` | the readings, the yield and the other [metrics](metrics.md) |
| `EventStore` | the [events](../data/read-events.md), the record of what happened |

Start your script in the project folder. That is how the classes find the project's data. The samples of a signal come from [`testerkit.channels`](../data/read-channel-data.md).

## Runs

The runs on this page are of a 3.3 V power board, tested without real instruments. This script lists the latest ones, then the steps of a failed one:

```python
# scripts/failed_steps.py
from testerkit.queries import RunsQuery, StepsQuery

runs = RunsQuery().list_recent(uut_part_number="DEMO-BUCK-3V3", limit=3)
for run in runs:
    print(run.uut_serial_number, run.outcome, run.test_phase)

failed = RunsQuery().list_recent(uut_serial_number="SN002", outcome="failed")[0]
for step in StepsQuery().list_for_run(failed.run_id):
    print(step.step_name, step.outcome)
```

```text
SN003 passed development
SN002 failed development
SN001 passed development
power_on done
rail_across_input failed
ripple passed
idle_current passed
power_off done
```

`list_recent` returns the newest runs first, 50 unless you set `limit`. Runs that haven't ended are left out unless you pass `include_incomplete=True`. You can filter by serial number, part number, lot, phase, profile, outcome and time. For the time, `since` and `until` take a date, such as `2026-12-26`, which is the station's day, itself included, or a date with a time, which is UTC unless it has an offset. `1d`, which the command line accepts, gives an error here. When nothing matches, the list is empty. While an [index is built](../data/manage-data.md#index-rebuild), a query waits, so that it never answers from a part of the runs. `RunsQuery().get(run_id)` returns one run, or `None`.

## Measurements

`parametric` returns one point for each reading, with the reading as `y` and what you compare it with as `x`:

```python
# scripts/rail_by_input.py
from testerkit.queries import FieldRef, MeasurementsQuery

points = MeasurementsQuery().parametric(
    y="v_rail", x=FieldRef.input("vin"), group_by="uut_serial_number"
)
for point in sorted(points, key=lambda p: (p.group, p.x)):
    print(point.group, point.x, point.y)
```

```text
SN001 4.5 3.31
SN001 5.0 3.31
SN001 5.5 3.31
SN002 4.5 3.17
SN002 5.0 3.31
SN002 5.5 3.31
SN003 4.5 3.31
SN003 5.0 3.31
SN003 5.5 3.31
```

`FieldRef.input("vin")` is the [input](../tests/inputs-and-outputs.md) `vin`, a condition the reading was taken under. `FieldRef.output` names an output in the same way. The points have no fixed order, so sort them. **You get at most 5000 points** and no message when there are more; `limit` changes that.

## Yield script

```python
# scripts/daily_yield.py
from testerkit.queries import MeasurementsQuery

rows = MeasurementsQuery().yield_summary(
    uut_part_number="DEMO-BUCK-3V3", test_phase="development"
)
for row in rows:
    print(f"{row.period}: {row.first_pass_passed} of {row.first_pass_total} passed first time")
```

```text
2026-12-26: 2 of 3 passed first time
```

There is one row for each day, part, hostname, station definition, phase and sequence. `station_hostname` is the computer's name, and `station_definition` is the ID of the station file, empty without one. `period="week"` gives one row for each week. Without `test_phase`, runs in `development` are left out as soon as there are runs in another phase. [Yield](yield.md) explains what counts as a first pass.

The [`11-querying-data` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/11-querying-data) makes its own runs and reads them with these classes.

## Related pages

- [Query API](../reference/python-queries.md): every method and its arguments.
- [Read events](../data/read-events.md): what happened during a run, in order.
- [Exports](exports.md): a run as a file, without a script.
