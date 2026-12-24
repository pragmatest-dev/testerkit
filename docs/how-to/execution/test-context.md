# Read and write the test context

`context` is the one fixture for reading and recording test data at every level: in a test, in a session fixture, or in a `conftest.py`. It shows the run record, the station, the part, the current sweep iteration's params, the resolved limits, and the active fixture connections. `configure()` records the stimulus inputs you set; `observe()` records the readings you take. Both write the record you are in (see [Record run-level values](#record-run-level-values)).

Take `context` as an argument when you need any of that. If a test takes one measurement against one setpoint and never sweeps, skip it.

```python
def test_rails(self, context, psu, dmm, verify):
    psu.set_voltage(context.get_param("vin"))
    verify("output_voltage", dmm.measure_dc_voltage())
```

UUT identity is at `context.run.uut` — the bare `uut` fixture is a different thing (the live driver). See [TesterKit fixtures](../../reference/pytest/fixtures.md) for the full per-test entry points.

## Skip expensive setup across a sweep

Do slow hardware setup only when it is needed, so that a 30-minute thermal soak runs twice, not twelve times. Ask the instrument whenever it can answer. For a setting that cannot be read back, use `context.changed("name")`: it returns `True` when the value differs from the last one your test asked about.

```python
@pytest.mark.testerkit_sweeps([
    {"temperature": [25, 85]},        # outer (slow)
    {"vin": [4.5, 5.0, 5.5]},          # middle
    {"load": [0.1, 0.4]},              # inner (fast)
])
def test_rails(temperature, vin, load, context, psu, chamber, uut_load, dmm, verify):
    if abs(chamber.read_temperature() - temperature) > 1.0:   # the chamber can say
        chamber.set_temperature(temperature)
        chamber.wait_for_stable()      # 20 min — skipped when already there
    if context.changed("vin"):         # a supply that cannot report its setting
        psu.set_voltage(vin)
    uut_load.set(load)
    verify("output_voltage", dmm.measure_dc_voltage())
```

The 2 × 3 × 2 sweep above runs 12 cases. Without the two checks, the chamber resoaks 12 times. With them, twice.

A vector that breaks (an error or a failed `assert`) right after a value changed makes `changed` forget that value, so a retry or the next vector runs the setup again. A missed limit does not count.

`changed("name")` is `True` on the first call — there is no remembered value to compare against. For "second iteration onward" on a swept or parametrized param, check `context.last("name") is not None`: `last` returns the previous iteration's param values as well as what you `configure`d or `observe`d.

See [Test vectors](vector-expansion.md) for sweep shapes, axis ordering, and how `testerkit_sweeps` cross-products into iterations.

## Read sweep / parametrize values

The fixture is source-agnostic — `testerkit_sweeps`, `pytest.mark.parametrize`, and `@pytest.fixture(params=...)` all land in `context.params` the same way.

```python
def test_rails(self, context, psu, dmm, verify):
    vin = context.get_param("vin", default=5.0)
    psu.set_voltage(vin)
    verify("output_voltage", dmm.measure_dc_voltage())
```

You can also take the param as a regular pytest argument (`def test_rails(self, vin, context, ...)`) and skip `get_param` — the two forms see the same value. Pick whichever reads cleaner.

`context.get_param(name, default)` returns the default if no sweep / parametrize was declared. `context.params[name]` raises `KeyError` instead — pick by whether a missing param is an error or just absent.

## Read run, station, and part

Three properties surface the entities that are active for this test.

```python
def test_serial_stamp(self, context, verify):
    serial = context.run.uut.serial            # str (UUT.serial is required); context.run itself is None outside a run
    verify("serial_present", bool(serial))
```

| Attribute         | Type                       | Equivalent fixture       |
|-------------------|----------------------------|--------------------------|
| `context.run`     | `TestRun \| None`          | (no fixture — read here) |
| `context.station` | `StationDefinition \| None`    | `station_config`         |
| `context.part`    | `PartDefinition \| None`  | `part`                   |

Each returns `None` when the corresponding tier is absent. Bringup tests (no `stations/` YAML) get `context.station is None`; tests that don't load a part get `context.part is None`. Guard with `if context.station:` before reaching for fields, or take the typed fixture (`station_config`), which also returns `None` when no station is loaded. `--station` (or `default_station`) naming a file that does not exist is not a bringup case: it stops the run with an error listing the stations found.

See [Stations](../../concepts/configuration/stations.md) and [Parts](../../concepts/configuration/parts.md) for the underlying entities.

## Record stimulus inputs with `configure()`

When a stimulus value isn't already a sweep param — for example, the PSU's *actual* output voltage after readback — stamp it with `configure()` so it lands on the row alongside the values pytest already knows about.

```python
def test_rails(self, context, psu, dmm, verify):
    psu.set_voltage(5.0)
    context.configure("psu.actual_voltage", psu.read_voltage(), unit="V")
    verify("output_voltage", dmm.measure_dc_voltage())
```

`unit=` is optional and is stored in the parquet `inputs` column alongside the value. Use bare names that match spec condition keys (`temperature`, `load`) when the value drives a band lookup; use a fixture prefix (`psu.actual_voltage`, `dmm.sample_count`) for implementation detail. Whatever you record is visible to `context.last("psu.actual_voltage")` on the next iteration.

## Record environmental readings with `observe()`

`observe()` is the sibling for readings that are *context* for the measurement rather than the measurement itself — chamber temperature, humidity, raw waveform snapshots, anything you'd want to plot alongside the value but wouldn't gate a verdict on.

```python
def test_output_voltage(self, context, dmm, temp_probe, verify):
    context.observe("temp_probe.temperature", temp_probe.read(), unit="°C")
    context.observe("temp_probe.humidity",    temp_probe.read_humidity(), unit="%RH")
    verify("output_voltage", dmm.measure_dc_voltage())
```

`unit=` is optional and is stored in the parquet `outputs` column alongside the value. Large numeric arrays (raw waveforms, sample blocks) route to the [channel store](../data/querying-channels.md) automatically — `observe()` writes the array and stashes a `channel://` URI on the row. Scalars go straight onto the row.

Inside a `context.connections` loop, `observe()` auto-stamps `uut_pin` from the active connection — the same automatic pinning that `verify` gets. A raw capture (`observe("scope.cap", wf)`) recorded while iterating pins lands with the active pin's identity so you can later filter observations by `uut_pin`.

For how inputs and outputs land on measurement rows and how to query them by role and name, see [Traceability](traceability.md).

## Record run-level values

Some values belong to the whole run, not to one step: the operator's shift, the lab's ambient temperature, a fixture revision. Write them from a session-scoped fixture before the first step, or pass `level="run"` from anywhere.

```python
# conftest.py
import pytest

@pytest.fixture(autouse=True, scope="session")
def bench_facts(context):
    context.configure("shift", "day")                          # run record (before the first step)
    context.configure("badge", "EMP-1")
    context.observe("lab_temp", 21.5, unit="degC", level="run")
```

```python
# tests/test_rail.py
import pytest

@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "unit": "V"})
def test_rail(context, verify):
    context.configure("vin", 5.0, unit="V")                    # this step's record
    context.observe("humidity", 40.0, unit="%RH")              # this step's record
    context.observe("room_temp", 22.1, unit="degC", level="run")  # run record
    verify("v_rail", 3.3)
```

After this run the run record holds inputs `shift`, `badge` and outputs `lab_temp`, `room_temp`; the step record holds input `vin` and output `humidity`. A `level="run"` value is written once, on the run record, and not on the step that emitted it.

- With no `level`, `configure` and `observe` write the record you are in. Inside a test that is the step or vector record. Before the first step (a session fixture, a `conftest.py`) a `configure` call writes both the run record and the fixture's own context, so the value is also visible through `context.params` and `context.last()` there; `observe` before the first step does the same, landing in the run record's outputs. When no run is active, both write only the context.
- `level="run"` is the only value accepted. Any other `level` raises a usage error naming `level="run"`.
- `level="run"` needs an active run; it raises `RuntimeError` otherwise.
- A prompt step with `level: run` in a sequence records the operator's answer on the run record the same way. See [Operator prompts](operator-prompts.md).

### See how a value was captured

Every recorded input and output carries a `source_method`. It is `code` for a value your test writes. TesterKit sets `operator` for an operator's typed answer and `stand_in` when the auto-answer switch (`--auto-confirm` or `TESTERKIT_AUTO_CONFIRM`) supplied the answer, and `agent` when an AI agent chose the answer itself (mock instruments only); there is no argument to set it yourself. The value is stored per input or output in the parquet `inputs` / `outputs` columns; see the [Parquet schema](../../reference/data/parquet-schema.md).

## Read back what you set last iteration

`context.last("name")` returns the value of `name` on the previous sweep iteration of the same test: a sweep or parametrize value, or whatever you set via `configure` or `observe`. It is **not** a measurement log — `last("output_voltage")` returns `None` if you `verify`d that value but never `configure`d or `observe`d it.

```python
def test_drift(self, context, dmm, verify):
    now = dmm.measure_dc_voltage()
    prev = context.last("output_voltage")
    context.observe("output_voltage", now)
    if prev is not None:
        verify("drift_v", abs(now - prev))
```

Returns `None` on the first iteration (no previous context to read from) and when the key was never stashed.

## Resolve a limit by name with `get_limit()`

`context.limits["name"]` returns the raw limit entry as it was written in a marker or sequence — useful only if you want to inspect what was declared. `context.get_limit("name")` runs the same resolver `verify` uses (marker, sequence, profile, then the part spec) and gives you back a `Limit` with concrete `low` / `high` / `nominal` numbers, evaluated for the active sweep iteration.

Reach for `get_limit` when test logic needs to *react* to a limit — adaptive sample counts, conditional setup, decision branches:

```python
def test_adaptive(self, context, dmm, verify):
    limit = context.get_limit("output_voltage")
    # Take more samples when the spec window is tight (< 5% of nominal).
    tight = (
        limit is not None
        and limit.low is not None and limit.high is not None
        and limit.nominal is not None
        and (limit.high - limit.low) < 0.05 * limit.nominal
    )
    samples = 10 if tight else 5
    readings = [dmm.measure_dc_voltage() for _ in range(samples)]
    verify("output_voltage", sum(readings) / len(readings))
```

The example assumes `output_voltage` is a direct `low` / `high` limit in a marker or sequence. If the limit names a `characteristic:`, the test has connections in scope and must also loop over `context.connections` (see below), otherwise it ends with an error at teardown.

The `Limit` object exposes `low` / `high` / `nominal` / `unit` / `comparator` plus traceability fields — see [`Limit` in the models reference](../../reference/data/models.md#limit) for the full surface. `get_limit` returns `None` when no limit is defined for that name. For *applying* a limit to a measurement, just pass `limit=...` to `verify` — the resolver runs there automatically.

See [Limits](limits.md) for limit resolution order and [Spec-driven testing](spec-driven-testing.md) for how part specs feed in.

## Iterate active fixture connections

To take the same measurement on every rail, iterate `context.connections` (after declaring `@pytest.mark.testerkit_characteristics([...])` or `@pytest.mark.testerkit_connections(...)`). Each step of the loop makes that connection the active one, and the platform stamps the row with the connection's `uut_pin`, `fixture_connection`, `instrument_role` and `instrument_channel` automatically. The row's `characteristic` comes from the limit for that measurement name, which takes the loop's active characteristic when the limit entry names none. (What a fixture connection is: see [Fixtures](../../concepts/configuration/fixtures.md).)

```python
@pytest.mark.testerkit_characteristics(["rail_3v3", "rail_5v"])
@pytest.mark.testerkit_limits(voltage={"tolerance_pct": 2.0})
def test_all_rails(self, context, dmm, verify):
    for conn in context.connections:
        # conn is the active connection; verify stamps the row with its
        # uut_pin, and the voltage limit takes this rail's characteristic.
        verify("voltage", dmm.measure_dc_voltage())
```

Iterating connections does not close any switches. Switches close only when you reach the instrument through the `pins` fixture (or `fixture_manager`) for a connection that declares `route:` in the fixture YAML.

The loop variable `conn` carries the connection's `uut_pin`, `instrument`, `instrument_channel`, and `instrument_terminal` if you need them for diagnostics or per-rail setup — but for the measurement itself, the platform handles routing and traceability stamping. Test code reads the same whether you have one rail or ten.

To walk one characteristic at a time when several are in scope, scope the iteration with `for_characteristic`:

```python
@pytest.mark.testerkit_characteristics(["rail_3v3", "rail_5v"])
@pytest.mark.testerkit_limits(**{
    "rail_3v3.voltage": {"tolerance_pct": 2.0},
    "rail_5v.voltage": {"tolerance_pct": 2.0},
})
def test_all_rails(self, context, dmm, verify):
    for char_id in context.characteristics:
        for conn in context.connections.for_characteristic(char_id):
            verify(f"{char_id}.voltage", dmm.measure_dc_voltage())
```

Characteristics can share a pin and a connection: output voltage and dropout, for example. `for_characteristic` visits that connection for each of them. When it finds no connection, the loop raises a `ConfigError` instead of skipping its checks. `context.connections` can be looped over once per test: a second loop over it visits only what the first left, which is nothing unless the first ended early. Call `for_characteristic` again for each loop you need.

A check whose limit names a `characteristic:` is only taken at that characteristic's own pins. When the active connection is at a pin of another one, `verify` and `measure` raise a `ConfigError` and store nothing for that check, so the step ends as errored.

If the test declares connections but never iterates them, the run fails — silent skips are worse than errors. The `connections` fixture is also available as a direct argument when you'd rather not reach through `context`.

See [Spec-driven testing](spec-driven-testing.md) for the characteristic / connection / spec workflow.

## Keep mutable state across sweep iterations

`context.params` is read-only — assigning to it has no effect. For a writable scratchpad shared across iterations of the same class, use a `scope="class"` pytest fixture — no TesterKit-specific API needed:

```python
import time
import pytest

class TestPowerBoard:
    @pytest.fixture(scope="class")
    def seen(self):
        return {"max_temp_c": float("-inf")}

    def test_thermal(self, context, seen, temp_probe, verify):
        t = temp_probe.read()
        seen["max_temp_c"] = max(seen["max_temp_c"], t)
        verify("max_temp_c", seen["max_temp_c"])
```

`scope="class"` keeps the dict alive for the lifetime of the class; `scope="module"` for a whole file; `scope="session"` for the entire run. The fixture is torn down by pytest at the corresponding boundary.

## Common mistakes

- **`level="step"` (or any `level` other than `"run"`) is a usage error.** Leave `level` off to write the record you are in.
- **`context.uut` is an `AttributeError`.** UUT identity is at `context.run.uut`. The bare `uut` fixture is the live driver — a different concept.
- **`context.changed("foo")` is `True` on the first call.** For a swept or parametrized param, `context.last("foo") is not None` means "from the second iteration onward."
- **`context.last("output_voltage")` returns `None` when you `verify`d but didn't `configure`/`observe`.** It reads the prior context's `configure` / `observe` stash, not the measurement log.
- **`context.limits["x"]` is the config, not the resolved limit.** Use `context.get_limit("x")` for `low` / `high` / `nominal`.
- **Reading the station inside a helper? Take the `station_config` fixture argument** instead of reaching through `context.run` — it's cleaner. The fixture returns `None` when no station is loaded; it never skips the test.

## See also

- [Writing tests](writing-tests.md) — end-to-end pytest patterns
- [Test vectors](vector-expansion.md) — sweep shapes, axis ordering, `changed()` patterns
- [Traceability](traceability.md) — how `configure` / `observe` land as inputs and outputs on measurement rows, and how to query them by role and name
- [Limits](limits.md) — resolution order for `get_limit()`
- [TesterKit fixtures](../../reference/pytest/fixtures.md) — every plugin fixture with signature
- [Parquet schema](../../reference/data/parquet-schema.md) — the row shape that holds these values
- [Fixtures concept](../../concepts/configuration/fixtures.md) — hardware fixtures vs pytest fixtures
