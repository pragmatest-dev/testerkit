# Step Results & the Step Manifest

A run that stops at a failed sweep vector still records every step it planned:

```python
@pytest.mark.testerkit_limits(v={"low": 0, "high": 4.8, "unit": "V"})
@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.0, 5.5]}])
def test_sweep(vin, verify):
    verify("v", vin)


@pytest.mark.testerkit_limits(w={"low": 0, "high": 2})
def test_later(verify):
    verify("w", 1.0)
```

```cli
$ pytest -x
FAILED tests/test_a.py::test_sweep[5.0]
1 failed, 1 passed
```

```text
record_type  step_path   vector_index  step_outcome  vector_outcome  message
step         test_sweep  NULL          failed        NULL            NULL
step         test_later  NULL          NULL          NULL            not started: the run ended before it started
vector       test_sweep  0             NULL          passed          NULL
vector       test_sweep  1             NULL          failed          NULL
vector       test_sweep  2             NULL          NULL            not started: the run ended before it started
```

`test_later` is a step that never started. `test_sweep[5.5]` is a vector that never started. Both have a row with no outcome and no start time. Every `step_target` here is the test's address without the `[variant]` id (`tests/test_a.py::test_sweep`); each variant stays identified by its vector row.

The step manifest is that full list: the steps that ran with their real outcome, plus a row for each planned step or vector that did not. The "message" column above is `step_message` on step rows and `vector_message` on vector rows. A failure judged by limits carries no message.

## Why record planned steps

Without a record of the plan, you only know about steps that actually executed. If a run aborts after step 3 of 10, the Parquet file would only have 3 rows of evidence. Recording the plan keeps yield honest (a 3/3 pass is not a 3/10 partial result), shows which steps are consistently never reached, and gives an auditor the full test plan, not just what ran.

## The plan: one entry per step

The [`StepsDiscovered` event](../../reference/data/event-types.md#teststeps_discovered--stepsdiscovered) (`test.steps_discovered`) fires at run start, after the declared instrument entries and before any step executes. Its `items` list holds the plan: **one entry per step**. A step swept over 1000 vectors is one entry, so the plan does not grow with the vector count.

An entry holds:

| Field | Description |
|-------|-------------|
| `step_target` | The step's address without the `[variant]` id, e.g. `tests/test_power.py::test_voltage`. For a call step, the id of the called sequence |
| `step_path` | Hierarchical step identifier, matching the executed step events |
| `step_index` | Position within the parent sequence, as collected ([Parquet schema](../../reference/data/parquet-schema.md) says how step rows carry it) |
| `step_type` | `test`, `action` for an `action:` step, `prompt` for a prompt step, or `sequence` for a call step |
| `step_section` | `setup`, `steps` or `cleanup`: the list of its sequence the step sits in; `NULL` outside a sequence file |
| `markers` | Names of the step's markers, sorted, de-duplicated and comma-joined (no arguments); `NULL` when the step has none |
| `sweeps` | The step's own sweep layers as written, outermost first, as `{name: [values]}`. The plan stores the layers, never their product: a 3 x 4 sweep is two short lists, not 12 entries |
| `outer_sweeps` | The sweep layers of the groups the step runs inside (a sequence's own loop, a call's sweeps, a class-level sweep), outermost first. Each row of their product is one pass |
| `vector_count_planned` | Number of vectors the step plans per pass |
| `skip_reason` | Why the step is skipped without running; `NULL` for a step that runs |

The sweep layers use the shape of `@pytest.mark.testerkit_sweeps` and a step's `sweeps:` ([Test vectors](../../how-to/execution/vector-expansion.md)).

## What is derived from the plan

TesterKit writes no per-vector or per-step event for work that did not happen. When the run's rows are read, they are derived from the plan:

| Unrun work | Row | Outcome | Message |
|------------|-----|---------|---------|
| A step (or one pass of it) that never started | `step` row, `vector_index` NULL | NULL | `not started: <why>` |
| A sweep vector that never started | `vector` row; the vector's sweep values (with its pass's outer values) are its `inputs` | NULL | `not started: <why>` |
| A call step that never started | `step` row with `step_type` `sequence` | NULL | `not started: <why>` |
| A step narrowed away at collection in a sequence run (`--sequence`) | `step` row | `skipped` | `not selected (narrowed by ...)` |

`<why>` is the run's own end message, for example the operator Stop or the failure that stopped the run. A run that ended with no message reads `not started: the run ended before it started`. A run still open has no message yet.

A step counts as started when a step or vector event arrived for its `(step_path, vector_outer_index)`. A vector counts as run when its `vector_index` started or ended.

In a sequence run (`pytest --sequence <id>`), narrowing by `-k`, `-m`, or a test path is decided at collection. A narrowed-away step is deselected: it does not run through pytest, and its `skipped` row comes from the plan entry's `skip_reason`. A step that a kept step `requires:` still runs, with outcome `done` for a prompt step. Outside a sequence run, a step deselected by `-k` or `-m` has no `skip_reason`; it reads as not started, like any other planned step that did not run.

A `pytest.skip()` inside a test body is different: the step ran, and its row carries `step_outcome = 'skipped'` with the skip text as its message.

Rows for planned work are written only for runs recorded through the event stream (a pytest run). Results written through the catch-all results client contain only the steps present in the results.

A swept step's `step_outcome` is the worst outcome across its variants. See [Outcomes](outcomes.md).

## Storage

There is **one parquet file per run**. Run, step, and vector records share the same file; the [`record_type`](../../reference/data/parquet-schema.md) column says which kind each row is. Measurements are nested inside the row that recorded them: a vector row for swept steps, a step row for steps that measure directly:

```text
<data_dir>/runs/runs/{date}/
└── {timestamp}_{run_id8}[_{serial}].parquet  # All rows for one run, e.g. 20261127T021142Z_7743cd3d_UUT001.parquet
   ├── record_type='run'                  # exactly one row, run-level metadata
   ├── record_type='step'                 # one row per (step_path, step_retry, vector_outer_index); nests the measurements list; vector_index is NULL
   └── record_type='vector'               # one row per execution; nests the measurements list
```

`{timestamp}` is UTC, formatted `%Y%m%dT%H%M%SZ`. Layout and naming are specified in [Parquet schema](../../reference/data/parquet-schema.md).

Key step-row columns (full list in [Parquet schema](../../reference/data/parquet-schema.md)):

- `step_name`, `step_path`, `step_index`, `step_type`, `step_section`, `step_target`
- `step_started_at`, `step_ended_at`
- `step_outcome` (rollup), `vector_outcome` (per vector), `run_outcome` (run-wide)
- `step_message`, `vector_message`, `run_message`
- Run context repeated on every step row (so a step row is self-contained): `run_id`, `uut_serial_number`, `station_definition`, `session_id`

## Querying step results

With DuckDB, from the project folder (`data/` is the project's `data_dir`, so use that path if `testerkit.yaml` sets another; the `**` covers the [file layout](../../reference/data/parquet-schema.md#file-layout)). A run has a parquet file only after it ends; for a run in progress use the Python query below with `include_incomplete=True`.

```sql
-- Step summary for one run
SELECT step_name, step_outcome, step_message, step_started_at, step_ended_at
FROM read_parquet('data/runs/**/*.parquet')
WHERE record_type = 'step'
  AND run_id LIKE 'abc123%'
ORDER BY step_index;

-- Find steps that never ran (a pytest.skip() inside a test body records step_outcome = 'skipped' instead)
SELECT step_path,
       COUNT(*) AS total,
       SUM(CASE WHEN step_outcome IS NULL AND step_started_at IS NULL THEN 1 ELSE 0 END) AS never_ran
FROM read_parquet('data/runs/**/*.parquet')
WHERE record_type = 'step'
GROUP BY step_path
HAVING never_ran > 0;

-- Sweep vectors that never ran
SELECT step_path, vector_index, vector_message
FROM read_parquet('data/runs/**/*.parquet')
WHERE record_type = 'vector'
  AND vector_outcome IS NULL AND vector_started_at IS NULL;
```

From Python, through the [Query API](../../reference/data/query-api.md#stepsquery):

```python
from testerkit.queries import StepsQuery

with StepsQuery() as steps:
    for step in steps.list_for_run("abc123"):  # run_id prefix is enough
        print(f"{step.step_name}: {step.outcome}")
```

The plan itself is the `test.steps_discovered` event in the [event log](../data/event-log.md).

## See also

- [Outcomes](outcomes.md) — how step and vector outcomes roll up
- [Test vectors](../../how-to/execution/vector-expansion.md) — sweep shapes and expansion
- [Event log](../data/event-log.md) — how events get to Parquet
- [Parquet schema](../../reference/data/parquet-schema.md) — full column list
- [Data stores](../data/data-stores.md) — EventStore, ChannelStore, FileStore, RunStore
