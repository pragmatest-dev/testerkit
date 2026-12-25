# Test Harness Integration

> **For new pytest projects, use the plugin: [TesterKit fixtures](../../reference/pytest/fixtures.md) (`context`, `verify`, `measure`, `pins`, …) and [TesterKit markers](../../reference/pytest/markers.md) (`testerkit_limits`, `testerkit_sweeps`, …) handle setup automatically.** `TestHarness` is the imperative entry point for non-pytest runners (Robot Framework, unittest, custom harnesses) or for situations where you need explicit lifecycle control.

> If you only need to **record results** (run → steps → measurements → finish) from an external system, use **[`TesterKitClient`](../data/results-api.md)** — it wires the session/run events and persistence for you in ~4 lines:
> ```python
> client = TesterKitClient()
> run = client.start_run(uut_serial="SN12345", station_definition="bench_1")
> with run.step("voltage_check") as step:
>     step.measure("vcc", 3.31, unit="V", low=3.0, high=3.6)
> run.finish()
> ```
> Reach for `TestHarness` when you need its **test-execution machinery**: vector expansion, retry loops, spec-driven limit resolution, operator prompts, and channel writes. `TestHarness` is the lower-level engine; `TesterKitClient` is the thin results path.

`TestHarness` (in `testerkit.execution.harness`) wraps the same machinery the pytest plugin uses: vector expansion, retry, limit resolution, measurement logging with full traceability.

## What you wire up yourself

If you don't need the harness's execution machinery, prefer `TesterKitClient`, which does all of the wiring below for you. The rest of this section is for when you want a `TestHarness` and explicit control of the run boundaries.

`TestHarness` writes through a `RunScope`. The logger only persists events to disk when it has an `EventLog` attached. The pytest plugin wires this up automatically; outside pytest you do it yourself:

```python
from testerkit.data.data_dir import resolve_data_dir
from testerkit.queries import EventStore
from testerkit.data.events import RunStarted, SessionEnded, SessionStarted
from testerkit.execution.harness import TestHarness
from testerkit.execution.run_scope import RunScope

logger = RunScope(
    uut_serial="SN12345",
    station_definition="bench_1",
    test_phase="characterization",
    data_dir=resolve_data_dir(),
)

# Attach an EventLog so emitted events actually hit disk.
store = EventStore.get_shared()
logger.event_log = store.get_event_log(logger.test_run.session_id)

# Emit run-open before any measurement, or the run never appears.
logger.event_log.emit(
    SessionStarted.from_station(
        session_id=logger.test_run.session_id,
        station_definition=logger.test_run.station_definition,
        station_hostname=logger.test_run.station_hostname,
    )
)
logger.event_log.emit(
    RunStarted(
        session_id=logger.test_run.session_id,
        run_id=logger.test_run.id,
        station_definition=logger.test_run.station_definition,
        station_hostname=logger.test_run.station_hostname,
        uut_serial_number=logger.test_run.uut.serial,
        test_phase=logger.test_run.test_phase,
    )
)

harness = TestHarness(
    logger=logger,
    step_name="test_output_voltage",
    session_id=logger.test_run.session_id,
)

# … iterate vectors, measure, etc.

# Close the run: finalize() emits RunEnded only — caller is responsible for
# closing the session and the event log.
logger.finalize()                                                     # emits RunEnded and closes the open step
logger.event_log.emit(SessionEnded(session_id=logger.test_run.session_id))
logger.event_log.close()
```

`finalize()` emits `RunEnded` and closes the open step but does NOT emit `SessionEnded`, does NOT close the event log, and does NOT close the channel store. Leaving any of these open from a long-running process leaks file handles and the run stays open. Close the event log and emit `SessionEnded` before exiting (and `channel_store.close()` if you wired one).

Confirm the run landed:

```cli
testerkit runs            # the run appears with its run_id, serial, station, outcome
testerkit show <run_id>   # full run detail
```

Runs write under the `data_dir` you passed to `RunScope`; `resolve_data_dir()` returns the project's data folder.

`RunScope` takes the run-level metadata directly (`uut_serial`, `station_definition` (required; pass `None` when no station applies), `station_name`, `operator_id`, `test_phase`, `part_definition`, `data_dir`, etc.). It constructs the `TestRun` for you; you don't construct one.

A harness whose logger has no `event_log` still runs, but **nothing is persisted** — every event the harness would emit silently no-ops. Useful for unit-testing the harness loop without writing to disk; not what you want for a real run. If your data dir stays empty, this is the first thing to check.

## Constructor signature

<!-- skip: next "pseudo-code: arguments elided or a bare signature" -->
```python
TestHarness(
    config: Mapping[str, Any] | None = None,
    logger: RunScope | None = None,
    step_name: str = "test",
    retry: RetryConfig | None = None,
    limits: dict[str, MeasurementLimitConfig | Limit] | None = None,
    part_context: PartContext | None = None,
    instruments: dict[str, Any] | None = None,
    mock_instruments: bool = False,
    channel_store: Any | None = None,
    session_id: UUID | None = None,
)
```

| Argument | Purpose |
|---|---|
| `config` | Optional dict with `vectors:` / `limits:` / `mocks:` / `retry:` keys — the same entry shapes as the [pytest markers](../../reference/pytest/markers.md) and a [sequence](../../how-to/execution/sequences.md) step's `limits:` / `mocks:` / `retry:`. This is the integrator's only way to get vector expansion outside pytest. Example: `config={"vectors": [{"vin": 4.75}, {"vin": 5.0}, {"vin": 5.25}], "retry": {"max_retries": 2}}` |
| `logger` | `RunScope` that owns the event log writes |
| `step_name` | Name attached to the step records this harness emits; defaults to `"test"` if not passed |
| `retry` | Explicit `RetryConfig` (overrides `config["retry"]`) |
| `limits` | Map of measurement name → `MeasurementLimitConfig` (the limit entry, as in a sequence's `limits:`) or `Limit`; overrides `config["limits"]` |
| `part_context` | Active part spec — enables `verify(name, value)` style limit + traceability resolution |
| `instruments` | Dict of instrument instances; used by mock-configuration to patch return values |
| `mock_instruments` | Whether mocks are enabled |
| `channel_store` | Optional `ChannelStore` for direct time-series writes |
| `session_id` | Session this harness's events belong to; needed for blob outputs |

## Running vectors

`harness.vectors` is the expanded list of `Vector` instances; iterate them inside `run_vector` to scope context per vector:

```python
for vector in harness.vectors:
    with harness.run_vector(vector) as test_vector:
        # `harness.context` is now the vector-level context
        if vector.changed("temperature"):
            harness.prompt(f"Set chamber to {vector['temperature']}°C")
        psu.set_voltage(vector["vin"])
        harness.measure("output_voltage", float(dmm.measure_dc_voltage()))
```

`run_vector` is a context manager that opens / closes the vector boundary and stamps every measurement inside with vector params and indices. Used without `harness.step()`, it puts the vectors in one step named by `step_name`, which closes with the run. Retries come from `run_with_retry` / `run_all`, below.

### Why a vector failed

The `TestVector` that `run_vector` yields keeps the reason when the block inside raises:

```python
for vector in harness.vectors:
    try:
        with harness.run_vector(vector):
            assert float(dmm.measure_dc_voltage()) > 0.1, "rail is dead"
    except AssertionError:
        pass
```

| What the block raises | Vector outcome | Vector `message` |
|---|---|---|
| `AssertionError("rail is dead")` | `failed` | `rail is dead` |
| `AssertionError()` with no text | `failed` | none |
| Any other exception, e.g. `RuntimeError("supply tripped")` | `errored` | `RuntimeError: supply tripped` (no traceback) |

A measurement that misses its limit fails the vector with no message; the measurement row explains it. `harness.step()` writes no step message. In a pytest run the message lands in the `vector_message` column ([parquet schema](../../reference/data/parquet-schema.md)).

### Convenience entry points

For the common case — one test function executed across every vector with retries handled for you — the harness exposes two higher-level entry points:

```python
def measure_rail(vector):
    psu.set_voltage(vector["vin"])
    return float(dmm.measure_dc_voltage())   # value goes to inferred measurement name

step = harness.run_all(measure_rail, step_name="output_voltage")
# step is a completed TestStep with one TestVector per harness.vectors entry,
# each carrying a Measurement with name inferred from limits.
```

| Method | Signature | What it does |
|---|---|---|
| `harness.run_all(test_fn, step_name=None)` | `Callable[[Vector], Any] → TestStep` | Opens a step, iterates `harness.vectors`, runs each through `run_with_retry`. Returns the completed step. |
| `harness.run_with_retry(vector, test_fn)` | `(Vector, Callable[[Vector], Any]) → TestVector` | Runs `test_fn(vector)` inside `run_vector`, retrying up to `retry_config.max_retries` times. Returns the final `TestVector`. |
| `harness.current_vector` (property) | → `Vector \| None` | The vector currently inside `run_vector`, or `None` when called outside a vector boundary. |
| `harness.retry_config` (property) | → `RetryConfig` | The active `RetryConfig` (constructor arg, `config["retry"]`, or the default `max_retries=0, delay=0`). |

`test_fn` can return a single value (logged under the inferred measurement name) or yield `(name, value)` tuples for multiple measurements per vector. See `harness.measure(...)` below for the per-call form.

## Recording measurements

```python
harness.measure(
    name="output_voltage",
    value=3.31,
    unit="V",                   # optional — defaults to limit.unit
    limit=Limit(low=3.135, high=3.465, unit="V"),   # optional — explicit override
    uut_pin="VOUT",             # optional — auto-resolved from part_context
    instrument_channel="CH1",   # optional
    fixture_connection="vout_dmm",  # optional
)
```

Limit resolution order (when `limit=` is not passed):

1. Per-vector limit, if the current vector was built with one
2. Test-level limits — the harness's `limits=` constructor kwarg if you passed one; **otherwise** the entries parsed from `config["limits"]`. They aren't merged: if you pass `limits=`, the harness ignores `config["limits"]` entirely. Pick one source per test.
3. The active part context's `get_limit(name, **vector_params)` — vector params are passed as condition kwargs so the right `SpecBand` is selected
4. `None` — measurement recorded as unchecked

Pass a `Limit` object (`from testerkit import Limit`) for explicit limits. The limit dict shape (`{"low": 3.0, "high": 3.6, "unit": "V"}`) goes in `config["limits"]`, not as the `limit=` kwarg.

## Steps

A harness writes step records via the `step` context manager:

```python
with harness.step(name="warmup", description="Drive PSU to nominal"):
    psu.set_voltage(5.0)
    psu.enable_output()
    time.sleep(2.0)

with harness.step(name="measure"):
    for vector in harness.vectors:
        with harness.run_vector(vector):
            harness.measure("output_voltage", float(dmm.measure_dc_voltage()))
```

Group measurements under named steps with the `step()` context manager. When you call `harness.measure(...)` outside any `step()` block, the logger silently auto-creates a step named after the measurement — convenient for quick scripts, but it means every loose measurement becomes its own one-row step in the parquet. For grouped reporting, wrap related measurements in an explicit `step()` block. `step_name` (the harness's constructor arg) is the default name `harness.run_all(test_fn)` uses when it opens a step for you.

## Operator prompts

```python
harness.prompt(
    message="Verify the chamber temperature is 25°C ± 1°C",
    prompt_type="confirm",
    timeout_seconds=30,
)
```

`prompt_type` is one of `"confirm"` (the default), `"choice"`, `"text"` or `"number"`. Pass `choices=[...]` for a choice prompt. `"input"` is not a prompt type; use `"text"`. The call returns `True`, the chosen string, the typed string or the typed number. See [Operator prompts](../../how-to/execution/operator-prompts.md).

## Context

`harness.context` is the one context object for every level. It acts on the record you are in: the vector inside `run_vector`, the run outside it. `configure()` writes an input of that record (`FieldRef.input(name)`); `observe()` writes an output (`FieldRef.output(name)`). `level="run"` is the only non-default `level` value; any other value raises `UsageError`.

```python
with harness.step(name="measure"):
    for vector in harness.vectors:
        with harness.run_vector(vector):
            harness.context.configure("fixture.id", "FIX-01")              # vector input
            harness.context.observe("temp_probe.temperature", 24.8)        # vector output
            harness.measure("output_voltage", float(dmm.measure_dc_voltage()))
```

Values written inside `run_vector` land on that vector's record. `level="run"` writes the run record and raises `RuntimeError` unless the run is active (under pytest it is; a standalone harness with a `logger` makes it active inside `step()` and `run_vector()`).

Every recorded input and output carries a `source_method`: `code` (the default), `operator`, or `stand_in`. TesterKit sets `operator` and `stand_in` for a prompt's answer; a value your code passes to `configure()` / `observe()` is `code`. `harness.prompt()` returns the answer and does not record it; pass it to `observe()` yourself.

There is no `Context.set(name, value)` method; the verb pair is `configure` / `observe`.

Bulk helpers:

```python
harness.context.configure_all({"psu.voltage": 5.0, "load": 0.5})
harness.context.observe_all({"temp_probe.temperature": 24.8})
```

`configure_all` / `observe_all` call `configure` / `observe` for every key. `observe()` routes large numeric arrays to the channel store and stashes a `channel://` URI on the record.

`context.measure(name, value, ...)` records a value without judging it: the measurement row has outcome `done` and no limit is evaluated. `harness.measure(...)` resolves a limit and judges the value (`passed` / `failed`). Use `context.measure` inside helpers that take a `Context`:

```python
def log_voltage(ctx, dmm):
    ctx.measure("output_voltage", float(dmm.measure_dc_voltage()))
```

## Run message

```python
logger.record_run_message("operator pressed Stop")   # before logger.finalize()
```

`RunEnded` carries the text as `message`, and the run row keeps it in `run_message`. The first message recorded wins. A run that ends normally has none. In pytest the plugin records it for operator Stop, a stop from outside (Ctrl-C, SIGTERM, a closed terminal, a starter that is gone), a crash outside any step, and an `on_fail` stop; a harness integrator records it themselves.

## Spec-driven limits

```python
from testerkit.models.test_config import MeasurementLimitConfig
from testerkit.parts.context import PartContext

part_ctx = PartContext.from_file("parts/power_board.yaml")

harness = TestHarness(
    logger=logger,
    step_name="characterize",
    part_context=part_ctx,
    limits={
        "output_voltage": MeasurementLimitConfig(characteristic="output_voltage", guardband_pct=10),
    },
)

harness.measure("output_voltage", float(dmm.measure_dc_voltage()))
# Limit resolved from part YAML, guardband applied, traceability columns populated
```

## Comparison with pytest-native

| Concern | `TesterKitClient` | `TestHarness` | pytest-native |
|---|---|---|---|
| Use when | Recording results only (no vectors/retry/limits/prompts); persistence handled for you | Embedding execution machinery (vectors, retry, limits, prompts, channel writes) in a non-pytest runner | Writing new tests under pytest |
| Lifecycle | `start_run()` / `run.finish()` | Explicit (`step()`, `run_vector()`) | Implicit (pytest collection + hooks) |
| Vector expansion | Not supported | Configure via `config["vectors"]` | `@pytest.mark.parametrize` / sequence step `sweeps:` |
| Limit resolution | Inline `low=`/`high=` per measurement | Explicit `limits=` / `part_context=` | Fixture + marker chain (see [TesterKit fixtures](../../reference/pytest/fixtures.md) + [TesterKit markers](../../reference/pytest/markers.md)) |
| Trace context | Not supported | `harness.context.*` | `context` fixture |
| Instrument access | Caller-managed | Caller-managed | Auto-fixtures from station YAML |

If you can use pytest-native, prefer it — every feature works out of the box. If you only need to record results from an external system, use `TesterKitClient`. Reach for `TestHarness` when you need its execution machinery and the embedding environment leaves you no choice.

## See also

- [TesterKit fixtures](../../reference/pytest/fixtures.md) + [TesterKit markers](../../reference/pytest/markers.md) — preferred entry point for pytest projects
- [pytest-native reference](../../reference/overview/pytest-native.md) — how TesterKit tests use pytest's own collection / fixtures / markers
- [Existing pytest projects](pytest-existing.md) — adopt TesterKit from a working pytest suite
- [Results API](../data/results-api.md) — post results from any external system without running a harness
- [Models](../../reference/data/models.md) — `Limit`, `RetryConfig`, `PromptConfig` shapes
