# Step Hierarchy — runs, steps, vectors, measurements

This page is the single reference for TesterKit's run-data hierarchy: what each level represents, how the levels nest, and how they're identified in the event log and the stored tables. Pair it with [Outcomes](outcomes.md) for what each level's verdict means and where it gets set, and [Step Manifest](step-manifest.md) for the planned-vs-executed reconciliation.

## The hierarchy

```text
Run                                  ← one per pytest session
└── Step (step_type = sequence)      ← one per test class (all iterations share one row), or per call of another sequence (group)
    └── Step (step_type = test)      ← one per pytest item (test method)
        └── Vector                   ← one per condition point, when the step loops
            └── Measurement          ← one per `measure` / `verify` call
```

Each level emits its own events in the run log. Each level rolls its outcome up to the next: the worst outcome wins at each level (see [Outcomes](outcomes.md)). `verify` and `measure` are pytest [fixtures](../../reference/pytest/fixtures.md); `vectors` is the [`vectors` fixture](../../how-to/execution/vector-expansion.md).

A vector is a condition point: one set of commanded inputs and the outputs observed under them. A step only has vector rows when it loops. A step that measures directly, with no sweep of its own, has none — its row carries its own `inputs`, `outputs` and `measurements`.

## What each level is

### Run

One run = one pytest session. It wraps a session_id, run_id, uut_serial_number, station, fixture and operator — the run-level context.

The run row also carries its own `inputs` and `outputs`, the same shape as on step and vector rows. A value lands there when it is recorded with `context.configure(..., level="run")` or `context.observe(..., level="run")`, and when it is a param of the selected sequence that holds for the whole run. A param the sequence itself loops over is recorded per pass on the vector rows, not on the run row. See [Run-level inputs and outputs](../../reference/data/parquet-schema.md#run-level-inputs-and-outputs).

The run row's `message` (`run_message`) is set only when the run ends abnormally: operator Stop, Ctrl-C (`KeyboardInterrupt`), a crash outside any step, or an `on_fail: stop`. `RunEnded` carries `message`, `inputs` and `outputs`.

Events: `RunStarted` at session start, `RunEnded` at session end. The session also emits `SessionStarted` / `SessionEnded`, but those are session-scoped (they can span multiple runs in a multi-site harness).

### Step — the unit of "one thing the test did"

Container steps and method steps share one event type and one shape. `step_type` tells them apart:

- **Container step** (`step_type = sequence`). Opened when execution enters a test class. Methods inside the class nest beneath it. When the class carries a class-level `@pytest.mark.testerkit_sweeps`, the container emits one `StepStarted` / `StepEnded` pair **per class iteration**, and each iteration opens its own vector holding the class sweep values. All of those pairs land in ONE container `step` row; the per-iteration verdicts are on the container's vector rows.
- **Call group** (`step_type = sequence`). A `sequence:` step in a [sequence file](sequences.md) runs another sequence as one group. The group is its own `step` row, its `step_target` is the called sequence's id, and the call's `params:` are recorded as that row's `inputs`. Its steps nest beneath it (`rail_a/rail`).
- **Method step** (`step_type = test`). One per pytest-collected item. The test function's body is the step's work.

Events: `StepStarted` when the step opens, `StepEnded` when it closes. `step_path` encodes the hierarchy (`TestPower/test_load`).

Every step row has a `message` (`step_message`): any reason the step stated for how it ended. A skip reason, the text of a failed `assert` (your message plus pytest's rewritten expression, e.g. `nope` then `assert 1 == 2`), or `ExcType: message` for an error (no traceback). A step that fails only because a limit was missed has no message. `StepEnded` carries it as `message`.

The step row's `instruments` lists the instruments that step used, not every instrument the run connected; the run row lists all of them.

A step never has a `vector_index` of its own: `vector_index` is `None` on every `StepStarted` and `StepEnded`. When the step runs inside a swept class, the class iteration it ran under is on `vector_outer_index`.

Identity: a step row is keyed `(step_path, step_retry, vector_outer_index)`. A method inside a class swept over three values produces three step rows with the same `step_path` and `vector_outer_index` 0, 1, 2. The class's own container has `vector_outer_index` `None`, so all its iterations share one step row. A rerun of the same step gets a new `step_retry`, so it is a separate row. Events name this field `retry`; the column is `step_retry`.

### Vector — one condition point

A vector is emitted when a step loops. `VectorStarted` / `VectorEnded` bracket it, and the vector carries the full effective `inputs` for that point. Two cases:

- **Swept test (one pytest item per variant).** A test with its own sweep, such as `@pytest.mark.testerkit_sweeps([{"current": [4, 5, 6]}])` on a method or `@pytest.mark.parametrize`, emits `VectorStarted` / `VectorEnded` for each variant. `vector_index` is the variant's position in the item's full collected expansion, which includes the class dimension when the class is swept (see the worked example). Each variant emits its own `StepStarted` / `StepEnded` with that variant's verdict. All variants of one method share a single step row, whose outcome is the worst across them; each variant is its own vector row.
- **`vectors` fixture.** One pytest item; the test body iterates the matrix and each iteration is a vector (see [below](#vectors-fixture--one-step-many-in-body-vectors)).

A vector row also has a `message` (`vector_message`), on the same terms as a step's. `VectorEnded` carries it as `message`.

A swept class gets one vector per class iteration, opened on its container step. An unswept class has no vector: its container is a structural step only.

### Measurement — one recorded value

A `measure("vin_voltage", 3.30)` or a `verify(...)` call. Carries the value, units, limit, `characteristic`, and `uut_pin` / `instrument_role` / `fixture_connection` traceability fields.

Events: `MeasurementRecorded`. Its `inputs` carry the full effective condition — class sweep values merged with the current vector's own — so queries can filter on either dimension without joining back to the step.

## Identity fields

| Field | Where it's set | Used for |
|---|---|---|
| `step_path` | Built from the chain of enclosing steps (e.g. `TestPower/test_load`) | Hierarchical identity; the parent is everything before the last `/` |
| `step_index` | Method steps: assigned at collection, position within the class (or among root-level tests). Container steps: no pre-assigned index; the value is not a stable identifier, use `step_path` | Ordering of method steps within a parent |
| `step_retry` | 0-based rerun count of the step | Keeps reruns as separate rows |
| `vector_index` | Vector rows only: position in the item's full collected expansion (includes the class dimension); restarts per class iteration only for the `vectors` fixture. `None` on steps | Distinguishes sweep variants and in-body iterations |
| `vector_outer_index` | The enclosing class iteration a step or vector ran under. `None` when not inside a swept class | Tells which class iteration a row belongs to |
| `vector_retry` | Vector rows only: 0-based occurrence of that vector in the run | Keeps repeated vectors as separate rows |
| `step_name` | The function or class name | Display |
| `step_type` | `test` for a test function, `action` for an `action:` step of a sequence, `prompt` for a prompt step, `sequence` for a test class's container or a call group | Telling a group row from a test's row |
| `step_section` | `setup`, `steps` or `cleanup`: the list of its [sequence file](sequences.md#setup-steps-and-cleanup) the step sat in. A step of a called sequence has its own list in that sequence; the call group has the list the call sits in. Empty for a plain pytest run | Telling cleanup and setup steps from the sequence's own steps |
| `step_target` | The pytest node id of the test function or class, without the `[variant]` id (`...::test_load`, not `...::test_load[4]`); a step in a sequence file carries its `test:` value; a call group carries the called sequence's id | What the step runs. Step rows and their vector rows share it |
| `inputs` (on `StepStarted`) | The class iteration's sweep values, when the step runs in a swept class; for a call group, the call's `params:` | The step's inherited conditions |
| `message` (on `StepEnded` / `VectorEnded` / `RunEnded`) | A stated reason for how the record ended; column `step_message` / `vector_message` / `run_message` | Why a record was skipped, errored or stopped |
| `inputs` (on `VectorStarted` / `MeasurementRecorded`) | Class sweep values plus the vector's own params | Full per-row sweep context |

Row keys in the stored data:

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

```text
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

- 1 container step row for `TestPower` (key `(TestPower, 0, None)`), fed by 3 `StepStarted` / `StepEnded` pairs, and 3 container vector rows (`vector_index` 0, 1, 2).
- `test_warmup` and `test_cooldown`: one step row per class iteration (`vector_outer_index` 0, 1, 2), no vector rows of their own.
- `test_load`: one step row per class iteration, and 3 vector rows under each, 9 in total. Their `vector_outer_index` is the class iteration. `vector_index` runs across the whole collected expansion: class iteration 0 holds 0, 1, 2; iteration 1 holds 3, 4, 5; iteration 2 holds 6, 7, 8.

Container `step_index` values are not monotonic and are not an identifier; use `step_path`. Each method's `step_index` is its position within `TestPower` (0, 1, 2), the same for every class iteration.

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

```text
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

```text
measurement.outcome
   ↓ worst outcome wins
vector.outcome       (per condition point)
   ↓ worst outcome wins
StepEnded.outcome    (a method call's verdict; the step row takes the worst across its calls)
   ↓ retry-aware rollup
container.outcome    (the class iteration's verdict, on its StepEnded)
   ↓ retry-aware rollup
Run.outcome          (the run's overall verdict, on RunEnded)
```

Severity ladder: `ABORTED > TERMINATED > ERRORED > FAILED > PASSED > DONE > SKIPPED`. Worst wins at every escalation.

The container and the run use a retry-aware rollup: test steps that share a `step_path`, `step_target` and vector collapse to their last attempt, then the worst of the remaining rows wins. A test that failed and then passed on rerun contributes `PASSED`; the earlier attempt stays in the step rows as retest history. A container only rolls up its own iteration's direct children. Full mapping and producer sites in [Outcomes](outcomes.md).

## Stored row keys

The at-rest per-run parquet contains three `record_type` values: `run`, `step` and `vector`. Querying also exposes a `measurement` record type, expanded from the measurements nested in vector rows and in step rows (a step that measures directly).

- `step` rows cover container, call group and method steps. Filter on `step_type` (`sequence`, `test`, `action` or `prompt`) to separate them, and on `step_section` (`setup`, `steps` or `cleanup`) to select the steps of one list of a sequence.
- `vector` rows exist only for steps that loop: a swept class's container, a method with its own sweep, or a `vectors`-fixture test. A step that measures directly has no vector rows.
- The parent of any step is `step_path` without its last `/` segment: no `/` means root level, one `/` means a method directly under a class container, deeper means a nested step.

To ask "did this class ever fail in this run", read `step_outcome` on the class's single container `step` row: it is the worst verdict over every class iteration, and likewise for a swept method's step row over its variants. For the verdict of one iteration or variant, read the `vector` rows' outcome. See the [results storage reference](../../reference/data/parquet-schema.md) for the column schema.

## Work that did not run

```yaml
# sequences/rail.yaml - the called sequence declares vin and its own limits
limits:
  v_rail: {low: 0.0, high: 5.0, unit: V}
params:
  vin: 5.0
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    params: {vin: {param: vin}}
    sweeps:
      - {load: [0.1, 0.2]}
```

```yaml
# sequences/top.yaml - test_bad fails with `assert False`, so it needs no limit
steps:
  - name: rail_a
    sequence: rail
    params: {vin: 3.3}
  - name: bad
    test: tests/test_rail.py::test_bad
    on_fail: stop
  - name: rail_b
    sequence: rail
    params: {vin: 5.0}
  - name: later
    test: tests/test_rail.py::test_later
```

A run that stops early (`on_fail: stop`, operator Stop, Ctrl-C) still has a record for everything it planned. Here `rail_a` runs, `bad` fails and stops the run, and `rail_b` and `later` never start. The rows, abbreviated:

```text
step    rail_a          sequence  passed   inputs: vin=3.3
step    rail_a/rail     test      passed
step    bad             test      failed
step    rail_b          sequence  (none)   message: not started: run stopped after `bad` failed (on_fail: stop)
step    rail_b/rail     test      (none)   message: not started: run stopped after `bad` failed (on_fail: stop)
step    later           test      (none)   message: not started: run stopped after `bad` failed (on_fail: stop)
vector  rail_b/rail  0  (none)   inputs: load=0.1   message: not started: ...
vector  rail_b/rail  1  (none)   inputs: load=0.2   message: not started: ...
```

- A step that never started has no outcome and the message `not started: <the run's message>`.
- An unrun call gets a group row, but its `inputs` are empty: the call's `params:` are not recorded on it.
- A step that loops gets a vector row for each unrun vector: no outcome, the vector's sweep values as `inputs`.
- A step narrowed out of the run at collection is `skipped` with the reason `not selected (narrowed by ...)`.

These records come from the run's step plan, one entry per step. See [Step Manifest](step-manifest.md) for how the plan is built and [results storage reference](../../reference/data/parquet-schema.md#records-for-work-that-did-not-run) for the columns.

## See also

**Related quadrants:**

- [How-to → Execution](../../how-to/execution/index.md) — how-to entry point for this category
- [Reference](../../reference/index.md) — reference entry point for this category
- [Integration](../../integration/index.md) — integration entry point for this category
- [Tutorial](../../tutorial/index.md) — tutorial entry point for this category
