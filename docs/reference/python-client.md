# Results client

`TesterKitClient` saves results that another program measured, and reads them back. [Results client](../integrations/results-client.md) explains when to use it.

```python
# scripts/client_example.py
from testerkit import TesterKitClient

client = TesterKitClient()
run = client.start_run(uut_serial_number="SN001", station_definition="bench_01")

with run.step("rail") as step:
    step.verify("v_rail", 3.31, unit="V", low=3.2, high=3.4)
    step.measure("input_current", 0.042, unit="A")

with run.step("line_regulation") as step:
    for vin, reading in [(4.5, 3.29), (5.5, 3.45)]:
        with step.vector(vin=vin) as vector:
            vector.verify("v_rail", reading, unit="V", low=3.2, high=3.4)

saved = run.finish()
print(saved.outcome)
for step_record in saved.steps:
    print(step_record.name, step_record.outcome)
```

The readings are numbers in the program; it reaches no instrument. It prints:

```text
failed
rail passed
line_regulation failed
```

## Client

### `TesterKitClient`

`TesterKitClient(data_dir: str | Path | None = None)`

`data_dir` is the folder to save in. Left out, it is the project's [data directory](../data/data-directory.md).

### `client.start_run`

`client.start_run(uut_serial_number: str, station_definition: str, *, uut_part_number: str | None = None, uut_revision: str | None = None, uut_lot_number: str | None = None, operator_id: str | None = None, test_phase: str | None = None) → RunBuilder`

Starts a [run](../runs/runs.md) and returns a run builder. Nothing is saved until `finish` or `abort`.

| Parameter | Meaning |
|---|---|
| `uut_serial_number` | the unit's serial number |
| `station_definition` | the station's name; no station file is needed |
| `uut_part_number`, `uut_revision`, `uut_lot_number` | more about the unit |
| `operator_id` | who ran it |
| `test_phase` | the [phase](../profiles/phases.md); `development` if left out |

A phase that `testerkit.yaml` doesn't list is saved as given, with a warning:

```text
UserWarning: phase 'production' is not in testerkit.yaml: default policies apply
```

### `client.list_runs`

`client.list_runs(limit: int = 50) → list[RunSummary]`

The newest runs. Each has `run_id`, `uut_serial_number`, `station_definition`, `outcome`, `started_at` and `total_measurements`, among others. `total_steps` is always 0 today.

### `client.get_run`

`client.get_run(run_id: str) → RunSummary | None`

One run, by its id or an unambiguous start of it. `None` if there is none.

### `client.get_measurements`

`client.get_measurements(run_id: str) → list[dict]`

The measurements of a run, each a dictionary. The keys include `step_name`, `measurement_name`, `measurement_value`, `measurement_unit`, `measurement_outcome`, `limit_low`, `limit_high` and `inputs`, the conditions of its vector.

A value in `inputs` or `outputs` has the type it was saved with: the text `"0012"` stays text, `5` is an `int` and `5.0` is a `float`. The same holds for the steps and vectors of `StepsQuery`. A date and time, a `Decimal` or `None` that a test gives as an input is saved as text, and a tuple as a list.

A run can be read a moment after `finish`. Until then `get_run` returns `None` and `get_measurements` an empty list.

For filters and more data, use the [Query API](python-queries.md).

## Run builder

### `run.id`

`run.id → UUID`

The run's id.

### `run.step`

`run.step(name: str, description: str | None = None) → ContextManager[StepBuilder]`

For a `with` block that is one [step](../data/step-records.md). It gives a step builder.

**An exception that leaves the block is saved on the step,** with its text as the step's message: a failed `assert` makes the step `failed`, any other exception `errored`, and `KeyboardInterrupt` or `SystemExit` `terminated`. The same holds for a vector's block. The exception is then raised on to your program.

### `run.finish`

`run.finish() → TestRun`

Saves the run and returns it. Its outcome is the most severe of its steps. A step or run in which nothing was judged is `done`.

### `run.abort`

`run.abort(message: str | None = None) → TestRun`

Saves what was recorded, with the outcome `aborted` and your message. Steps and vectors still open are `aborted` too.

## Step builder

### `step.verify`

`step.verify(name: str, value: float | int | None, *, unit: str | None = None, low: float | int | None = None, high: float | int | None = None, nominal: float | int | None = None, comparator: str = 'GELE', spec_ref: str | None = None) → Measurement`

Judges a value, saves the [measurement](../tests/measurements.md) and returns it. With `low` or `high` the value is judged, and with `nominal` if `comparator` is `EQ` or `NE`. Without a limit the outcome is `done`, or none if the value is `None`. **A value outside the limit is saved as `failed` and raises nothing:** your program goes on, unlike a test, which ends there. `None` with a limit is `errored`.

| Parameter | Meaning |
|---|---|
| `low`, `high`, `nominal` | the limit |
| `comparator` | the rule for comparing; by default both ends are included. See [Comparators](../limits/comparators.md) |
| `spec_ref` | the place in the specification, as text |

**A limit that can't judge a value raises `ConfigError`,** and the reading is recorded as `errored`, without the limit. These are `nominal` alone, `EQ` or `NE` without `nominal` or with `low` or `high`, a one-sided comparator without its own end or with the other one, and any other comparator without `low`, `high` or `nominal`, the default `GELE` excepted.

An unknown comparator raises `ValueError`: `'ZZ' is not a valid Comparator`.

### `step.measure`

`step.measure(name: str, value: float | int | None, *, unit: str | None = None, spec_ref: str | None = None) → Measurement`

Saves a measurement without judging it, and returns it. The outcome is `done`, or none if the value is `None`.

**A limit here is an error that names `verify`,** and nothing is saved:

```text
TypeError: measure('v_rail', ...) records without judging and takes no low, high; use step.verify('v_rail', ...) to judge the value.
```

### `step.vector`

`step.vector(**params: Any) → ContextManager[VectorBuilder]`

For a `with` block that is one vector, such as `step.vector(vin=4.5)`. It gives a vector builder.

### `step.fail`

`step.fail(message: str | None = None) → None`

Makes the step `failed`, with a message.

### `step.skip`

`step.skip(message: str | None = None) → None`

Makes the step `skipped`, with a message.

## Vector builder

### `vector.verify`

`vector.verify(name: str, value: float | int | None, *, unit: str | None = None, low: float | int | None = None, high: float | int | None = None, nominal: float | int | None = None, comparator: str = 'GELE', spec_ref: str | None = None) → Measurement`

As `step.verify`, for this vector.

### `vector.measure`

`vector.measure(name: str, value: float | int | None, *, unit: str | None = None, spec_ref: str | None = None) → Measurement`

As `step.measure`, for this vector.

### `vector.fail`

`vector.fail(message: str | None = None) → None`

Makes the vector `failed`, with a message.

### `vector.skip`

`vector.skip(message: str | None = None) → None`

Makes the vector `skipped`, with a message.

## Related pages

- [Record runs from another tool](../integrations/record-external-runs.md): the whole task.
- [Outcomes](../runs/outcomes.md): what each outcome means.
