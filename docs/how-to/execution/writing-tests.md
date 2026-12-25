# Writing Tests

```python
# tests/test_rail.py — no TesterKit decorators
def test_rail_within_spec(verify, psu, dmm):
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage())
```

```yaml
# sequences/buck.yaml — the limits, params and sweeps live here
steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
```

```bash
pytest --sequence buck
```

TesterKit tests are **plain pytest** — pytest classes or loose module-level functions that consume a few TesterKit-provided fixtures. The test says what to do; a [sequence](sequences.md) says which tests run and with which limits, params and sweeps. The same settings can also be written on the test as inline markers (below), which is what a bare `pytest` run uses. For everything that isn't TesterKit-specific (fixtures, conftest, CLI, markers, the basics of parametrize for vanilla projects), refer to the official pytest docs at <https://docs.pytest.org/>.

## `verify` vs `measure` — pick one

Both record the same measurement row (value, units, limits, traceability). They differ in the outcome and in what happens on FAIL:

- **`verify(name, value)`** — records the measurement row (value, units, limits, traceability), resolves a limit, stamps `measurement_outcome`, and **raises `AssertionError`** when the value is out of range. `None` as the value is recorded as `errored`.
- **`measure(name, value)`** — records the same row with `outcome = DONE`, whatever the value and its limit, and **never raises** on a limit. Use this for characterization sweeps where you want all points captured regardless of pass/fail.

Rule of thumb: _would a fail here stop the line?_ → `verify`. Else → `measure`.

When no limit can be resolved for a `verify` — markers, the sequence step, profile, and part spec are all checked — the run's phase decides: a phase that requires `verify_limit_configured` (every phase except `development` by default) ends the step `ERRORED` with a message naming the measurement, and one that does not records the value as `DONE` with a warning. See [`verify` with no limit](limits.md#verify-with-no-limit--the-phase-decides). Switch to `measure` if you intentionally want to record a value without judging it.

## The core per-test fixtures

| Fixture   | Role                                         | Typical verbs |
|-----------|----------------------------------------------|---------------|
| `context` | Ambient test context — run / UUT / station / vector params (when sweeping) / observations / fixture-connection state. Always available, whether the test is parametrized or not. | `get_param`, `changed`, `last`, `observe`, `configure` |
| `verify`  | Limit check + record + raise on FAIL         | `verify(name, value, limit=..., characteristic=...)` |
| `measure` | Record-only measurement — no judgment, never raises | `measure(name, value, limit=...)` |

Data flow is one-way: `test → spec → measurement row`. `verify` and `measure` automatically stamp each row with the active run, station, UUT, and instruments — you don't pass them in.

## Minimum viable test

```python
class TestPowerUp:
    def test_output_voltage(self, context, psu, dmm, verify):
        psu.set_voltage(context.get_param("vin"))
        psu.enable_output()
        verify("output_voltage", dmm.measure_dc_voltage())
```

`verify` resolves the limit from the part YAML (the part must define a characteristic of that name), writes a measurement row, and raises `AssertionError` on fail. Instrument fixtures (`psu`, `dmm`) are auto-registered from the station config. Do not define a `conftest.py` fixture with the same name: the run stops when it lists the tests, and `testerkit validate` reports it, because a test would read from your fixture while the run records the station's instrument. For custom setup and teardown, give a wrapper its own name that takes the role, for example `def powered_psu(psu):`.

## Set up and clean up

A test that powers something has to switch it off, whether the test passes, fails or is stopped. Four tools do that. Start with the first and move down when the test needs more.

The examples print a line each time the supply switches (a stand-in `psu` driver does that), so you can see what ran. The meter reads 5.5 V against a limit of 4.9 to 5.1 V, so every check fails.

**1. In the test.** Fine until the test can fail.

```python
# tests/test_one.py
def test_output_voltage(psu, dmm, verify):
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("output_voltage", dmm.measure_dc_voltage(), limit={"low": 4.9, "high": 5.1, "unit": "V"})
    psu.disable_output()
```

```text
psu output on
```

`verify` raises on a failing value, so the last line never runs: the supply stays on.

**2. A `yield` fixture.** Everything after `yield` runs when the test ends, however it ends.

```python
# tests/test_two.py
import pytest


@pytest.fixture
def powered(psu):
    psu.set_voltage(5.0)
    psu.enable_output()
    yield psu
    psu.disable_output()


def test_output_voltage(powered, dmm, verify):
    verify("output_voltage", dmm.measure_dc_voltage(), limit={"low": 4.9, "high": 5.1, "unit": "V"})
```

```text
psu output on
psu output off
```

**3. A class with a class-scoped fixture.** Give the fixture `scope="class"` and every test of the class shares one power-up. Put the setup in `try` and the undo in `finally`: when the setup itself fails halfway (the voltage is set, then enabling the output raises), the code after a bare `yield` never runs, and the `finally` still does.

```python
# tests/test_three.py
import pytest


class TestRail:
    @pytest.fixture(scope="class")
    def powered(self, psu):
        try:
            psu.set_voltage(5.0)
            psu.enable_output()
            yield psu
        finally:
            psu.disable_output()

    def test_output_voltage(self, powered, dmm, verify):
        verify("output_voltage", dmm.measure_dc_voltage(), limit={"low": 4.9, "high": 5.1, "unit": "V"})

    def test_load_step(self, powered, dmm, verify):
        verify("load_voltage", dmm.measure_dc_voltage(), limit={"low": 4.8, "high": 5.2, "unit": "V"})
```

```text
psu output on
psu output off
```

The supply goes on once and off once, after both tests (both fail here, and it still goes off).

**4. `setup:` and `cleanup:` in a sequence.** When the whole run needs the state, and you want the power-up and power-off recorded as steps with their own outcomes, write them as steps of a [sequence](sequences.md#set-up-and-clean-up). The functions are plain code; an `action:` step runs one without judging it.

```python
# tests/test_bench.py
def power_on(psu):
    psu.set_voltage(5.0)
    psu.enable_output()


def power_off(psu):
    psu.disable_output()
```

```yaml
# sequences/buck.yaml
limits:
  output_voltage: {low: 4.9, high: 5.1, unit: V}

setup:
  - {name: power_on, action: tests/test_bench.py::power_on}

steps:
  - {name: output_voltage, test: tests/test_rail.py::test_output_voltage}

cleanup:
  - {name: power_off, action: tests/test_bench.py::power_off}
```

```bash
pytest --sequence buck
```

```text
psu output on
psu output off
```

`cleanup:` runs after a failing step, after `on_fail: stop` or `pytest -x`, and after an operator stop or Ctrl-C. A failed `power_on` skips the steps and still runs `power_off`. The fixture patterns above stay valid inside a sequence: use a fixture for what one test or class needs, and `setup:` and `cleanup:` for what the whole sequence needs.

## Test classes are sequences

A pytest test class is a hardware-test **sequence** written in code — a named, ordered group of methods that run together. Each class run logs its own step start/end events, with the methods nested under it. The worst result wins: a failed measurement fails its test, which fails the class, which fails the run. The YAML form of the same idea is a sequence file; see [Concepts → Sequences](../../concepts/execution/sequences.md) for how the two relate.

It's the sequence you'd write by hand: `for each voltage: warmup → load test → cooldown`.

```python
@pytest.mark.testerkit_sweeps([{"voltage": [1, 2, 3]}])      # class becomes the outer loop
class TestPowerSequence:
    def test_warmup(self, voltage, psu, uut):
        psu.set_voltage(voltage)
        ...
    def test_load_regulation(self, voltage, eload, dmm, verify):
        ...
    def test_cooldown(self, voltage, psu):
        psu.disable_output()
```

Result: 9 step executions in **condition-first** order — full sequence per voltage:

```text
voltage=1: warmup → load_regulation → cooldown
voltage=2: warmup → load_regulation → cooldown
voltage=3: warmup → load_regulation → cooldown
```

See the [step hierarchy concepts page](../../concepts/execution/step-hierarchy.md) for the data model — how container/method/measurement events compose and how `step_path` identifies each level.

## Sweeping inputs (test vectors)

`@pytest.mark.testerkit_sweeps(...)` declares one or more nested loops
that drive the test through every combination of conditions. Each
combination is one **test vector** — pytest runs the test once per
combination, and `context.get_param("name")` reads the active value:

<!-- skip: next "pseudo-code: arguments elided or a bare signature" -->
```python
import pytest

# Single loop
@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.0, 5.5]}])
def test_rails(vin, context, verify, psu, dmm): ...

# Nested loops (cross-product). Top entry = outer/slowest.
@pytest.mark.testerkit_sweeps([
    {"temp": [25, 85]},              # outer (slow to change)
    {"vin": [4.5, 5.0, 5.5]},        # inner (fast to change)
])
def test_rails(temp, vin, context, verify, psu, chamber, dmm): ...

# Paired values (input/expected lists step together). List lengths must match.
@pytest.mark.testerkit_sweeps([{"vin": [3.3, 5.0, 5.5], "expected": [3.30, 3.31, 3.30]}])
def test_rails(vin, expected, ...): ...
```

The same shape works on a sequence step — operator-editable, no code change:

```yaml
# sequences/buck.yaml
steps:
  - name: rails
    test: tests/test_rails.py::test_rails
    sweeps:
      - {temp: [25, 85]}                # outer
      - {vin: [4.5, 5.0, 5.5]}          # inner
```

See the [Test Vectors guide](vector-expansion.md) for the full
shape, generators (`linear`, `logarithmic`, `repeat`), and the loop-ordering
note for migrating projects from `@pytest.mark.parametrize`.

### Skip expensive reconfiguration with `context.changed()`

Hardware reconfig dominates multi-parameter sweeps (PSU settle 500 ms, DMM range switch 1 s, chamber soak 5–30 min). Ask the instrument whether it is already where the vector needs it. For a setting that cannot be read back, `context.changed(key)` returns `True` on the first call and afterwards only when the value differs from the last one the test asked about; a vector that breaks (an error or a failed `assert`, not a missed limit) right after the change forgets it, so the setup runs again. Pair either with the top-to-bottom outer-to-inner ordering so the slow setup only runs when it rolls over:

```python
@pytest.mark.testerkit_sweeps([
    {"temp": [25, 85]},               # outer (3 changes)
    {"vin": [5.0, 5.5]},              # middle
    {"load": [0.1, 0.4]},             # inner
])
def test_rails(temp, vin, load, context, psu, chamber, uut_load, dmm, verify):
    if abs(chamber.read_temperature() - temp) > 1.0:
        chamber.set_temperature(temp)
        chamber.wait_for_soak()          # 20 min — skipped when already there
    if context.changed("vin"):
        psu.set_voltage(vin)
    uut_load.set(load)
    verify("output_voltage", dmm.measure_dc_voltage())
```

### Self-loop mode — `vectors` fixture

Sometimes you want to own the iteration yourself: amortize an expensive
per-test setup, stream samples into one measurement, or skip interior
rows conditionally. Ask for the ``vectors`` fixture in your signature
and TesterKit consolidates every source (inline marker, sequence step, profile) into
one matrix. The test executes as **one** pytest case; you iterate the
matrix inside:

```python
@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.0, 5.5]}])
def test_rails_sweep(vectors, psu, dmm, verify):
    for v in vectors:
        psu.set_voltage(v["vin"])
        verify("output_voltage", dmm.measure_dc_voltage())
```

Each iteration pushes the active row's values so `verify`, `context.changed`,
and row stamping behave the same as in parametrized mode. A failing `verify`
does not end the loop unless the step says `on_fail: stop`; see
[When a limit fails in the loop](vector-expansion.md#when-a-limit-fails-in-the-loop).

## Limits

When `measure(name, value)` is called without `limit=`, resolution
looks for a limit by measurement name through the layers (the test's inline markers, then the sequence, then the step; see [Concepts → Sequences](../../concepts/execution/sequences.md)), falling back to:

1. Explicit limit — `measure("v", val, limit={"low": ..., "high": ..., "unit": "V"})` (dict literal or `Limit(...)` both work)
2. Any limit from the active layers (inline `testerkit_limits` marker, sequence step, profile) whose
   key matches `name`
3. Part spec via `characteristic: "<name>"` delegation
4. None — `measure` records the value unchecked (`DONE`). A `verify` with nothing set follows the phase policy above.

```python
@pytest.mark.testerkit_limits(
    output_voltage={"low": 3.234, "high": 3.366, "unit": "V"},
    efficiency={"characteristic": "efficiency"},   # delegate to part spec
)
def test_rails(context, verify, measure, dmm):
    measure("output_voltage", dmm.measure_dc_voltage())
    verify("efficiency", compute_eff(...))
```

## TesterKit markers

| Marker                            | Purpose                                                       |
|-----------------------------------|---------------------------------------------------------------|
| `testerkit_sweeps([{argname: values, ...}, ...])` | Sweep one or more parameters across values (multiple keys in one dict = zipped; multiple dicts = cross-product) |
| `testerkit_limits(**by_name)`        | Limits by measurement name (supports `when:`-keyed bands)     |
| `testerkit_characteristics([<id>, ...])` | Attach the test to one or more part characteristics (limits + UUT pin auto-resolve) |
| `testerkit_connections([name, ...])` or `testerkit_connections(**by_instrument)` | Select fixture-connection names (positional list, like `testerkit_characteristics`) or raw instrument channels (kwargs by instrument, like `testerkit_limits`) |
| `testerkit_mocks([{target: ..., ...}, ...])` | Patch one or more methods for the test (uses `unittest.mock.patch.object`) |
| `testerkit_params(**values)`          | Constants for the test's own non-fixture arguments |
| `testerkit_prompts(name={"message": ...})` | Pause for manual operator setup before, during, or after a test |
| `testerkit_auto_answers(name=value)` | Stand-in answers for the step's prompts when `--auto-confirm` is on |
| `testerkit_retry(max_retries=N)`     | Retry on transient failure (N retries beyond original; translates to `flaky` for pytest) |

Marker fields can be authored three ways:

1. Inline Python — `@pytest.mark.testerkit_limits(...)` on the method/class
2. Sequence YAML — the same fields as keys on a step (or sequence-wide defaults) in `sequences/<id>.yaml`; see [How-to → Sequences](sequences.md)
3. Profile YAML — marker fields in a profile under `profiles/*.yaml`, applied to a sequence's steps or to a bare `pytest` run; it wins over the other two

For pytest's own markers and ecosystem plugins:

| Concern                    | Native / ecosystem                                          |
|----------------------------|-------------------------------------------------------------|
| Vanilla pytest sweeps      | `@pytest.mark.parametrize(...)` — kept working unchanged    |
| Test-to-test dependencies  | `@pytest.mark.dependency(...)` — `pytest-dependency`        |
| Retry transient failures   | `@pytest.mark.flaky(reruns=N)` — `pytest-rerunfailures` (or use `testerkit_retry` for runner-neutral form) |

Part is session-global: pick it with `--uut-part-number=<number>` (the
part file's `part_number:`, or its file name when it sets none), or let the
only part file be used. There is no per-test part override marker.

## Binding a test to characteristics or connections

`testerkit_characteristics` and `testerkit_connections` select which pins/connections a test iterates over via `context.connections`. The common bindings:

- **Bind to a part characteristic** — limits and UUT pins resolve from the part spec:
  `@pytest.mark.testerkit_characteristics(["output_voltage"])`
- **Bind to named fixture connections** — needs a fixture YAML so the names resolve:
  `@pytest.mark.testerkit_connections(["vout_1", "vout_2"])`
- **Early bringup, before a fixture YAML exists** — bind raw instrument channels:
  `@pytest.mark.testerkit_connections(dmm=["1", "2"])`

The two markers compose — a characteristic constrains which connections are valid. If you declare `testerkit_connections` but never iterate `context.connections` in the test body, the test fails, so the binding can't be silently ignored. For the full resolution rules — every combination of marker presence and fixture state — see the [markers reference](../../reference/pytest/markers.md).

## Sequence YAML

A sequence file adds marker config without touching code. Keys at the top apply to every step; keys on a step apply to that step. The test is a module-level function.

```yaml
# sequences/power_board.yaml
limits:                                           # every step inherits these
  output_voltage: {characteristic: output_voltage}   # delegates to part spec
mocks:
  - {target: "dmm.measure_dc_voltage", return_value: 3.3}

steps:
  - name: rails
    test: tests/test_power_board.py::test_rails
    sweeps:
      - {vin: [4.5, 5.0, 5.5]}                    # outer loop
      - {load_current: [0.1, 0.4, 0.8]}           # inner loop
    limits:
      efficiency: {low: 55, high: 100, unit: "%"}
```

Layers, least → most specific: the test's inline markers → the sequence's top-level keys → the step → the active profile's entry for the step. `limits` merge by name; a step that states `sweeps`, `mocks`, `retry`, `characteristics` or `connections` replaces the test's own marker for that field. The full rules are in [Concepts → Sequences](../../concepts/execution/sequences.md).

Limits that depend on the active sweep values can use a **list of
condition-indexed bands** instead of a flat dict:

```yaml
# sequences/buck.yaml
steps:
  - name: rails
    test: tests/test_power_board.py::test_rails
    limits:
      output_voltage:
        bands:
          - {when: {vin: 5.0}, low: 3.234, high: 3.366}
          - {when: {vin: 3.3}, low: 3.1,   high: 3.5}
```

When more than one band matches the current row, the innermost one wins (`{vin: 5.0}` beats a range that contains 5.0), whatever the order of the list. No match is a `ConfigError` that names the measurement and the conditions the bands apply to. See [Test Limits → Condition-indexed bands](limits.md#condition-indexed-bands) for details.

## Structuring drivers across multiple test folders

When a project has several demo or test directories that share driver wrappers, two patterns work:

**1. `conftest.py` `sys.path` shim (fastest path).** Put drivers in a sibling folder (`project/drivers/`) and prepend the parent to `sys.path` from the test folder's `conftest.py`:

```python
# tests/conftest.py
import sys
from pathlib import Path
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
```

Tests can now `from drivers import DMM`. No packaging ceremony.
**2. `pyproject.toml` package (stable).** Put drivers under `src/<project>/drivers/`, declare the project in `pyproject.toml`, and `pip install -e .`. Tests `from <project>.drivers import DMM`. More up-front work, but no `sys.path` surprises.

The conftest shim is the fastest route from "I have a folder of tests" to "green runs." Graduate to the pyproject layout when you need the drivers reusable across projects.

## Retries & test dependencies — use the pytest ecosystem

TesterKit ships `testerkit_retry` for retries (see [markers](../../reference/pytest/markers.md#testerkit_retry)) but no skip-on-failure marker. For test dependencies and other retry styles use the mature ecosystem plugins:

| Concern                  | Use                                                                 |
|--------------------------|---------------------------------------------------------------------|
| Retry transient failures | `@pytest.mark.flaky(reruns=N, reruns_delay=T)` — `pytest-rerunfailures` |
| Skip when a dep failed   | `@pytest.mark.dependency(depends=["test_a"])` — `pytest-dependency`     |

Tests are independent by default — there is no implicit prereq chain. Reach for `pytest-dependency` when you need explicit "if test_a fails, skip test_b" behavior.

## Duplicate-name guard

Each step rejects a duplicate measurement name: `verify("v")` followed by a stray `measure("v", ...)` raises `DuplicateMeasurementError` and the step is errored, since the mistake is in the test and not in the unit. Give each intentional repeat its own measurement name, or sweep the value so each vector records once.

## Graceful degradation

All three config sources are independent — tests work under any combination:

| Sequence / markers | Spec | Shape                                                   |
|--------------------|------|---------------------------------------------------------|
| —                  | —    | `measure("v", val, limit={"low": ..., "high": ..., "unit": "V"})` — explicit |
| —                  | ✓    | `verify("output_voltage", val)`                         |
| ✓                  | —    | `measure("efficiency", eff)` — auto-resolves            |
| ✓                  | ✓    | `verify` for characteristics; `measure` for procedure   |
| —       | —    | `assert 3.2 <= val <= 3.4` — pure pytest, no TesterKit machinery  |

## Instrument access

Three shapes — all feed the same cached instances:

```python
# Auto-registered role fixture (most common)
def test_a(psu, dmm, verify): ...

# By role name via accessor
def test_b(instrument):
    dmm = instrument("dmm")

# By UUT pin (requires a fixture YAML)
def test_c(pins, verify):
    pins["VIN"].set_voltage(5.0)
    verify("output_voltage", pins["VOUT"].measure_voltage())
```

## CLI

```bash
pytest tests/ \
  --uut-serial=SN12345 \
  --station=bench_1 \
  --operator="Jane Doe" \
  --test-phase=production \
  --mock-instruments \
  -v
```

Everything else is standard pytest — see <https://docs.pytest.org/en/stable/reference/reference.html>.

## Best practices

1. Prefer `verify(name, v)` when a part spec exists — limits, UUT pin, and spec ref resolve automatically
2. Use `measure` with inline kwargs or a step's `limits:` for procedure-only measurements
3. Use `context.changed()` to skip expensive reconfig across sweep iterations
4. Prefer inline `@pytest.mark.testerkit_sweeps` for code-owned sweeps; a sequence step's `sweeps:` for operator-edited sweeps
5. Keep one measurement focus per test — let `sweeps` expand sweeps, not in-function loops
6. Never hardcode limits in `assert` — put them in a step's `limits:`, a `testerkit_limits` marker, or the part spec

## Same tests, different labs

When the same test tree needs to run under different conditions — a quick
validation sweep, a full production sweep, a debug scenario — declare
**profiles** as one-file-per-scenario under `profiles/*.yaml`. `--test-profile
production` selects one by name. See
[Profiles guide](profiles.md).

## Next Steps

- [Sequences](sequences.md) — put limits, params and sweeps in a YAML file and run it with `--sequence`
- [TesterKit fixtures](../../reference/pytest/fixtures.md) — all the fixtures with signatures and examples
- [TesterKit markers](../../reference/pytest/markers.md) — the nine `testerkit_*` markers
- [pytest-native reference](../../reference/overview/pytest-native.md) — how TesterKit tests use pytest's own collection / fixtures / markers
- [Profiles](profiles.md) — named config sets for the same test tree
- [Limits guide](limits.md) — all limit forms and resolution order
- [Simulation Mode](../configuration/mock-mode.md) — running without hardware
- [Official pytest docs](https://docs.pytest.org/en/stable/) — fixtures, conftest, markers
