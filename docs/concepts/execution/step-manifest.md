# Step Results & the Step Manifest

The step manifest is the full list of planned steps for a run — including the ones that never ran. Step results give a complete view of every planned test step (early abort, `--maxfail`, skip markers).

## Why record planned steps

Without explicit step records, you only know about steps that actually executed. If a run aborts after step 3 of 10, the Parquet file would only have 3 rows of evidence. There's no record that 7 other steps were planned but never ran.

That matters for:

- **Yield analysis** — A 3/3 pass result is not the same as a 3/10 partial result.
- **Coverage tracking** — Which steps are consistently skipped or never reached?
- **Compliance** — Auditors need to know the full test plan, not just what ran.

## StepsDiscovered event

The `StepsDiscovered` event fires at run start — after the declared instrument entries, before the instruments actually connect and before any steps execute. It carries the complete list of pytest-collected items:

```python
class StepsDiscovered(EventBase):
    event_type: Literal["test.steps_discovered"] = "test.steps_discovered"
    items: list[dict[str, str | int | None]] = Field(default_factory=list)
```

Each item in `items` contains the step's pytest address and collection-time manifest data:

| Field | Description |
|-------|-------------|
| `step_target` | The step's pytest address — file plus test name, e.g. `tests/test_power.py::test_voltage` |
| `markers` | Names of the item's markers, sorted and comma-joined (no arguments), or empty |
| `step_path` | Hierarchical step identifier, matching executed step events |
| `step_index` | Position within the parent sequence |
| `vector_index` | 0-based position within the sweep expansion |
| `vector_count_planned` | Total vectors collected for this logical step |

## How it flows

When the run ends, TesterKit writes the executed steps with their real outcome and timing, plus a placeholder row for each collected item that never ran. An item counts as never ran when no step or vector event arrived for its `(step_path, vector_index)`. Placeholder rows are written only for runs recorded through the event stream (a pytest run); results written through the catch-all results client contain only the steps present in the results.

A swept step's `step_outcome` is the worst outcome across its variants.

## Storage

There is **one parquet file per run**. Run, step, and vector records share the same file; the [`record_type`](../../reference/data/parquet-schema.md) column says which kind each row is. Measurements are nested inside the row that recorded them: a vector row for swept steps, a step row for steps that measure directly:

```
<data_dir>/runs/runs/{date}/
└── {timestamp}_{run_id8}[_{serial}].parquet  # All rows for one run, e.g. 20261127T021142Z_7743cd3d_UUT001.parquet
   ├── record_type='run'                  # exactly one row, run-level metadata
   ├── record_type='step'                 # one row per (step_path, step_retry, vector_outer_index); nests the measurements list; vector_index is NULL
   └── record_type='vector'               # one row per execution; nests the measurements list
```

`{timestamp}` is UTC, formatted `%Y%m%dT%H%M%SZ`. Layout and naming are specified in [Parquet schema](../../reference/data/parquet-schema.md).

Key step-row columns (full list in [Parquet schema](../../reference/data/parquet-schema.md)):

- `step_name`, `step_path`, `step_index`, `step_type`, `step_target`
- `step_started_at`, `step_ended_at`
- `step_outcome` (rollup), `vector_outcome` (per vector), `run_outcome` (run-wide)
- Run context repeated on every step row (so a step row is self-contained): `run_id`, `uut_serial_number`, `station_definition`, `session_id`

## Steps that never ran {#never-ran}

A run can finish before every planned step executes — an early abort, `--maxfail`, or a skip. TesterKit still records those steps so the run shows the full plan, not just what ran. Each unrun item gets a placeholder row with a blank outcome and no start/end time (query hint: `step_outcome IS NULL AND step_started_at IS NULL AND step_ended_at IS NULL`). A placeholder is always a step row with `vector_index` NULL, even when the item was one vector of a sweep.

- `step_outcome`: NULL
- Timing fields: NULL
- `step_path`, `step_target`: taken from the collected item; `step_type` is `test`
- `step_name`: the tail of the pytest address, so a parametrized item keeps its `[param]` suffix
- `step_index`: the next free position in the manifest, not the item's collected position

Every run's parquet file thus has a complete picture — executed steps with real data, plus placeholder rows for the rest. One gap today: when a sweep runs partway, the placeholder for an unrun variant shares the executed step's key, so the Query API's `steps` view (and `RunStore().get_steps`) folds it into the executed row and it does not appear there; read the parquet file to see it. Whole items that never ran do appear in both.

## Querying step results

With DuckDB:

```sql
-- Step summary for one run
SELECT step_name, step_outcome, step_started_at, step_ended_at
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
```

From Python (via `RunStore`):

```python
from testerkit.data.run_store import RunStore

steps = RunStore().get_steps("abc123")  # run_id prefix is enough
for step in steps:
    print(f"{step['step_name']}: {step['outcome']}")
```

From the event store:

```python
from uuid import UUID
from testerkit.data.event_store import EventStore

sid = UUID("...")  # the run's session_id
EventStore().events(event_type="test.steps_discovered", session_id=sid)
```

## See also

- [Event log](../data/event-log.md) — how events get to Parquet
- [Parquet schema](../../reference/data/parquet-schema.md) — full column list
- [Data stores](../data/data-stores.md) — EventStore, ChannelStore, FileStore, RunStore
