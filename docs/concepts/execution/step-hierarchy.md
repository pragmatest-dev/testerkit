# Step Hierarchy — runs, steps, vectors, measurements

This page is the single reference for TesterKit's run-data hierarchy: what each level represents, how the levels nest, and how they're identified in the event log and the materialized tables. Pair it with [Outcomes](outcomes.md) for what each level's verdict means and where it gets set, and [Step Manifest](step-manifest.md) for the planned-vs-executed reconciliation.

## The hierarchy

```
Run                                  ← one per pytest session
└── Step (step_type = sequence)      ← one per test class iteration (container)
    └── Step (step_type = test)      ← one per pytest item (test method)
        └── Vector                   ← one per condition point, when the step loops
            └── Measurement          ← one per `measure` / `verify` call
```

Each level emits its own events in the run log. Each level rolls its outcome up to the next via the severity-max ladder (see [Outcomes](outcomes.md)). `verify` and `measure` are pytest [fixtures](../../reference/pytest/fixtures.md); `vectors` is the [self-loop fixture](../../how-to/execution/vector-expansion.md).

A vector is a condition point: one set of commanded inputs and the outputs observed under them. A step only has vector rows when it loops. A step that measures directly, with no sweep of its own, has none — its row carries its own `inputs`, `outputs` and `measurements`.

## What each level is

### Run

One run = one pytest session. It wraps a session_id, run_id, uut_serial_number, station, fixture and operator — the run-level context.

Events: `RunStarted` at session start, `RunEnded` at session end. The session also emits `SessionStarted` / `SessionEnded`, but those are session-scoped (they can span multiple runs in a multi-site harness).

### Step — the unit of "one thing the test did"

Container steps and method steps share one event type and one shape. `step_type` tells them apart:

- **Container step** (`step_type = sequence`). Opened when execution enters a test class. Methods inside the class nest beneath it. When the class carries a class-level `@pytest.mark.testerkit_sweeps`, one container step is emitted **per class iteration**, and each iteration opens its own vector holding the class sweep values.
- **Method step** (`step_type = test`). One per pytest-collected item. The test function's body is the step's work.

Events: `StepStarted` when the step opens, `StepEnded` when it closes. `step_path` encodes the hierarchy (`TestPower/test_load`).

A step never has a `vector_index` of its own: `vector_index` is `None` on every `StepStarted` and `StepEnded`. When the step runs inside a swept class, the class iteration it ran under is on `vector_outer_index`.

Identity: a step row is keyed `(step_path, step_retry, vector_outer_index)`. A method inside a class swept over three values produces three step rows with the same `step_path` and `vector_outer_index` 0, 1, 2. A rerun of the same step gets a new `step_retry`, so it is a separate row.

### Vector — one condition point

A vector is emitted when a step loops. `VectorStarted` / `VectorEnded` bracket it, and the vector carries the full effective `inputs` for that point. Two cases:

- **Swept test (one pytest item per variant).** A test with its own sweep, such as `@pytest.mark.testerkit_sweeps([{"current": [4, 5, 6]}])` on a method or `@pytest.mark.parametrize`, emits `VectorStarted` / `VectorEnded` for each variant. `vector_index` is the variant's position in the sweep. All variants of one method share a single step row; each variant is its own vector row.
- **`vectors` fixture.** One pytest item; the test body iterates the matrix and each iteration is a vector (see [below](#vectors-fixture-one-step-many-in-body-vectors)).

A swept class gets one vector per class iteration, opened on its container step. An unswept class has no vector: its container is a structural step only.

### Measurement — one recorded value

A `measure("vin_voltage", 3.30)` or a `verify(...)` call. Carries the value, units, limit, `characteristic`, and `uut_pin` / `instrument_role` / `fixture_connection` traceability fields.

Events: `MeasurementRecorded`. Its `inputs` carry the full effective condition — class sweep values merged with the current vector's own — so queries can filter on either dimension without joining back to the step.

## Identity fields

| Field | Where it's set | Used for |
|---|---|---|
| `step_path` | Built from the chain of enclosing steps (e.g. `TestPower/test_load`) | Hierarchical identity; the parent is everything before the last `/` |
| `step_index` | Method steps: assigned at collection, position within the class (or among root-level tests). Container steps: counted as the run proceeds, the first is 0 | Ordering within a parent |
| `step_retry` | 0-based rerun count of the step | Keeps reruns as separate rows |
| `vector_index` | Vector rows only: position in the loop. `None` on steps | Distinguishes sweep variants and in-body iterations |
| `vector_outer_index` | The enclosing class iteration a step or vector ran under. `None` when not inside a swept class | Tells which class iteration a row belongs to |
| `vector_retry` | Vector rows only: 0-based occurrence of that vector in the run | Keeps repeated vectors as separate rows |
| `step_name` | The function or class name | Display |
| `step_type` | `test` for a test function, `sequence` for a test class's container | Telling a class's container row from a test's row |
| `step_target` | The pytest node id of the test function or class | What the step runs |
| `inputs` (on `StepStarted`) | The class iteration's sweep values, when the step runs in a swept class | The step's inherited conditions |
| `inputs` (on `VectorStarted` / `MeasurementRecorded`) | Class sweep values plus the vector's own params | Full per-row sweep context |

Keys in the materialized rows:

- step row: `(step_path, step_retry, vector_outer_index)`
- vector row: `(step_path, vector_outer_index, vector_index, vector_retry)`

Full column list: [results storage reference](../../reference/data/parquet-schema.md).

## Worked example — swept class with a method-level sweep

```python
@pytest.mark.testerkit_sweeps([{"voltage": [1, 2, 3]}])      # class-level
class TestPower:
    def test_warmup(self, voltage, measure):
        measure("vin_warmup", voltage)

    @pytest.mark.testerkit_sweeps([{"current": [4, 5, 6]}])  # method-level
    def test_load(self, voltage, current, measure):
        measure("vout_load", voltage * 1.1)

    def test_cooldown(self, voltage, measure):
        measure("vin_cooldown", 0)
```

Event stream for the first class iteration (`vi` = `vector_index`, `voi` = `vector_outer_index`):

```
StepStarted   ("TestPower",     step_type=sequence, vi=None, voi=None)
VectorStarted ("TestPower",     vi=0, voi=None, inputs={voltage:1})
  StepStarted   ("test_warmup", vi=None, voi=0, inputs={voltage:1})
  MeasurementRecorded("vin_warmup",                inputs={voltage:1})
  StepEnded     ("test_warmup", vi=None, voi=0)
  StepStarted   ("test_load",   vi=None, voi=0, inputs={voltage:1})
  VectorStarted ("test_load",   vi=0, voi=0, inputs={voltage:1, current:4})
  MeasurementRecorded("vout_load",               inputs={voltage:1, current:4})
  VectorEnded   ("test_load",   vi=0, voi=0)
  StepEnded     ("test_load",   vi=None, voi=0)
  StepStarted   ("test_load",   vi=None, voi=0, inputs={voltage:1})
  VectorStarted ("test_load",   vi=1, voi=0, inputs={voltage:1, current:5})
  ...
  StepStarted   ("test_cooldown", vi=None, voi=0, inputs={voltage:1})
  ...
VectorEnded   ("TestPower",     vi=0, voi=None, outcome=<rolled-up>)
StepEnded     ("TestPower",     vi=None, voi=None, outcome=<rolled-up>)
StepStarted   ("TestPower",     vi=None, voi=None)
VectorStarted ("TestPower",     vi=1, voi=None, inputs={voltage:2})
...
```

What lands in the run's rows:

- 3 container step rows for `TestPower` and 3 container vector rows (`vector_index` 0, 1, 2).
- `test_warmup` and `test_cooldown`: one step row per class iteration (`vector_outer_index` 0, 1, 2), no vector rows of their own.
- `test_load`: one step row per class iteration, and 3 vector rows under each (`vector_index` 0, 1, 2), 9 in total. Their `vector_outer_index` is the class iteration.

Each container's `step_index` counts up as the run proceeds (the first is 0). Each method's `step_index` is its position within `TestPower` (0, 1, 2), the same for every class iteration.

## `vectors` fixture — one step, many in-body vectors

When the method takes the `vectors` fixture, pytest sees ONE item per class iteration. The test body iterates the matrix, and each iteration is bracketed by `VectorStarted` / `VectorEnded`:

```python
@pytest.mark.testerkit_sweeps([{"voltage": [1, 2, 3]}])
class TestPower:
    @pytest.mark.testerkit_sweeps([{"current": [4, 5, 6]}])
    def test_load(self, voltage, vectors, measure):
        for v in vectors:
            measure("vout", voltage * v["current"])
```

Event stream for the first class iteration:

```
StepStarted   ("test_load", vi=None, voi=0, inputs={voltage:1})
VectorStarted ("test_load", vi=0, voi=0, inputs={voltage:1, current:4})
MeasurementRecorded("vout", inputs={voltage:1, current:4})
VectorEnded   ("test_load", vi=0, voi=0, outcome=done)
VectorStarted ("test_load", vi=1, voi=0, inputs={voltage:1, current:5})
MeasurementRecorded("vout", inputs={voltage:1, current:5})
VectorEnded   ("test_load", vi=1, voi=0, outcome=done)
VectorStarted ("test_load", vi=2, voi=0, inputs={voltage:1, current:6})
MeasurementRecorded("vout", inputs={voltage:1, current:6})
VectorEnded   ("test_load", vi=2, voi=0, outcome=done)
StepEnded     ("test_load", vi=None, voi=0, outcome=<rolled-up>)
```

The vectors end `done` because `measure` records a value with no verdict. A `verify` call inside the loop ends the vector `passed` or `failed`. See [Outcomes](outcomes.md).

The step and its vectors agree on `vector_outer_index`; each vector row has its own `vector_index`.

## Outcome rollup chain

```
measurement.outcome
   ↓ escalate (severity-max ladder)
vector.outcome       (per condition point)
   ↓ escalate
StepEnded.outcome    (a method's aggregate verdict)
   ↓ retry-aware rollup
container.outcome    (the class iteration's verdict, on its StepEnded)
   ↓ retry-aware rollup
Run.outcome          (the run's overall verdict, on RunEnded)
```

Severity ladder: `ABORTED > TERMINATED > ERRORED > FAILED > PASSED > DONE > SKIPPED`. Worst wins at every escalation.

The container and the run use a retry-aware rollup: for each test (`step_target`), only the last attempt counts, then the worst of those last attempts wins. A test that failed and then passed on rerun contributes `PASSED`; the earlier attempt stays in the step rows as retest history. A container only rolls up its own iteration's direct children. Full mapping and producer sites in [Outcomes](outcomes.md).

## Materialized record identity

The at-rest per-run parquet contains three `record_type` values: `run`, `step` and `vector`. Querying also exposes a `measurement` record type, expanded from the measurements nested in each vector.

- `step` rows cover both container and method steps. Filter on `step_type` (`sequence` or `test`) to separate them.
- `vector` rows exist only for steps that loop: a swept class's container, a method with its own sweep, or a `vectors`-fixture test. A step that measures directly has no vector rows.
- The parent of any step is `step_path` without its last `/` segment: no `/` means root level, one `/` means a method directly under a class container, deeper means a nested step.

To ask "did this class ever fail in this run" across its iterations, count `step` rows for that `step_path` whose `step_outcome` is `failed`, or rank outcomes with a `CASE` over `step_outcome` following the ladder above and take the worst. See the [results storage reference](../../reference/data/parquet-schema.md) for the column schema.


## See also

**Related quadrants:**

- [How-to → Execution](../../how-to/execution/index.md) — how-to entry point for this category
- [Reference](../../reference/index.md) — reference entry point for this category
- [Integration](../../integration/index.md) — integration entry point for this category
- [Tutorial](../../tutorial/index.md) — tutorial entry point for this category
