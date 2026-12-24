# TesterKit fixtures

The bundled pytest plugin registers a set of public fixtures. Take any of them in a test's signature; pytest resolves and injects them by name. Names beginning with `_` are internal and may change without notice.

This page is the comprehensive reference. For a guided introduction see the [tutorial](../../tutorial/); for the `@pytest.mark.testerkit_*` markers see [TesterKit markers](markers.md).

## At a glance

Grouped by what you reach for the fixture **for**:

| Group | What you'd reach for it for | Fixtures |
|---|---|---|
| Recording measurements | Write a measurement row, resolve a limit, raise on FAIL, prompt the operator | `verify`, `measure`, `limits`, `prompt` |
| Recording outputs & streams | Record a read-back value, or append samples to a channel | `observe`, `stream` |
| Talking to instruments | Get a driver instance, route a signal, hit a UUT pin | `instruments`, `instrument`, `instrument_records`, `uut`, `pins`, `routes`, `fixture_manager` |
| Reading and writing run, step and vector state | Active sweep params, configured inputs, observed outputs, run-level values, the connection currently being iterated | `context`, `connections` |
| Reading loaded configuration | The typed YAML / CLI that shaped this run | `part`, `station_config`, `fixture_config`, `mock_instruments` |
| Flow control | Drive the test body's iteration | `vectors` |

Plus **one role-named fixture per instrument the station YAML declares** (e.g. `dmm`, `psu`, `scope`). See [Per-role auto-fixtures](#per-role-auto-fixtures).

Every fixture above is available in every test — pytest resolves any of them by name. The "what you'd reach for it for" column is intent, not availability. Most have a "no project state" default (`part` returns `None`, `instruments` returns `{}`, `connections` returns `None`, `routes`, `uut` and `sync` return `None`), so taking one in a vanilla project is safe. `pins` and `fixture_manager` are the exceptions: without a fixture file and instruments they raise `pytest.UsageError`.

---

## Recording measurements

The verbs you write into test bodies. Most tests need `verify` and nothing else from this group.

### `verify` — function

Callable: `verify(name, value, limit=None, characteristic=None, namespace=None, unit=None)`. Records the measurement row (value, units, limits, traceability), resolves a limit (see [Limits](../../how-to/execution/limits.md#where-limits-come-from) for where limits come from), stamps `measurement_outcome`, and **raises `AssertionError`** when the value is out of range. `value` is a number or `None`; any other type raises `TypeError` (use `observe` for arrays, waveforms and blobs).

`limit=` accepts either a `Limit` model or a dict literal — `verify` coerces dicts via `Limit.model_validate(...)`.

```python
def test_rail(dmm, verify):
    verify("output_voltage", dmm.measure_dc_voltage())            # limit resolves from step/marker

def test_rail_inline(dmm, verify):
    verify("vout", dmm.measure_dc_voltage(),
           limit={"low": 3.2, "high": 3.4, "unit": "V"})          # inline dict literal
```

Same record-side effect as `measure`; the only difference is `verify` raises on FAIL. Use `verify` when a fail should stop the line. With no resolvable limit the run's phase decides: a phase that requires `verify_limit_configured` (every phase except `development` by default) ends the step `ERRORED`, and one that does not records the value as `DONE` with a warning (see [`verify` with no limit](../../how-to/execution/limits.md#verify-with-no-limit--the-phase-decides)). Use `measure` to record a value without judging it.

### `measure` — function

Callable: `measure(name, value, limit=None, characteristic=None, namespace=None, unit=None)`. The record-only sibling of `verify` — records a measurement row with `outcome = DONE` and **never raises**, even when no limit resolves. Use it when a value should be captured but not pass/fail judged (characterization, diagnostics, sweeps you plot post-hoc).

```python
def test_voltage(dmm, measure):
    v = dmm.measure_dc_voltage()
    measure("output_voltage", v, limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

`limit=` accepts either a `Limit` model or a dict literal. Same recording path as `verify`, just no FAIL-side effect — use it when a failing measurement shouldn't abort the test.

### `limits` — function

Read-only `name → Limit` mapping for the current test, resolved from the same chain as `verify`. Use for ad-hoc pythonic assertions:

```python
def test_inline_check(dmm, limits):
    v = dmm.measure_dc_voltage()
    assert v in limits["output_voltage"]
```

`limits[name]` raises `KeyError` when no limit is configured — there is no silent default.

### `prompt` — function

Returns a callable that resolves operator prompts declared via `@pytest.mark.testerkit_prompts`:

```python
@pytest.mark.testerkit_prompts(
    inspect={"message": "Verify LED is GREEN", "prompt_type": "confirm"},
)
def test_visual(prompt, verify):
    prompt("inspect")  # blocks until operator responds
    verify("led_state", read_led_color())
```

The answer is recorded as an output of the step, with `source_method` `operator`. A prompt with a `limit:` is judged like `verify`, and a miss fails the test.

With `--auto-confirm` (or `TESTERKIT_AUTO_CONFIRM` set) the operator is not asked. A `confirm` prompt answers `True`; any other prompt answers with its stand-in from [`testerkit_auto_answers`](markers.md#testerkit_auto_answers) and a prompt with no stand-in raises a `ConfigError` naming the step. Stand-in answers are recorded with `source_method` `stand_in`, and the run is stamped `test_phase=development` at run start. Without the switch, every run publishes the question and waits for an answer from the terminal, the operator UI, `testerkit dialogs answer` or an agent; a `timeout_seconds` on the prompt ends the wait. Under `CI` (the standard environment variable, set to anything but empty, `0` or `false`) a prompt with no `timeout_seconds` stops the whole run like a prompt timeout (no further test, no retry, a run message naming `TESTERKIT_AUTO_CONFIRM`), since nobody is there to answer it.

See [`testerkit_prompts`](markers.md#testerkit_prompts) for the marker shape.

---

## Recording outputs & streams

The verbs for read-back values and continuous samples. Like `verify`/`measure`, these are callable fixtures — take the name in the test signature, then call it. Each wraps the matching `context` method.

### `observe` — function

Callable: `observe(name, value, *, namespace=None, unit=None)`. Records a read-back value (the response side — a measured output, not a pass/fail judgment) on the record the test is in: the step, or the vector inside a sweep. The value's shape decides where it lands: scalars stay inline; arrays / `Waveform` go to the ChannelStore; blobs go to the FileStore — with a `channel://` / `file://` reference stamped on the record.

```python
def test_rail(dmm, scope, observe):
    observe("v_rail", dmm.measure_dc_voltage())   # output, recorded not judged
    observe("scope_cap", scope.capture())          # Waveform → ChannelStore
```

The fixture has no `level=` argument. To record a run-level output, call `context.observe(..., level="run")`.

See [the three verbs](../../concepts/data/three-verbs.md) for how a value routes to the right store by shape.

### `stream` — function

Callable: `stream(name, sample, *, namespace=None, unit=None) -> str`. Appends one sample to a named channel timeline (continuous capture). Returns the `channel://` reference. Use it for a live sensor feed or free-running acquisition, where the channel — not the individual call — is the unit you query later.

```python
def test_soak(dmm, stream):
    for _ in range(n):
        stream("supply_rail", dmm.measure_dc_voltage(), unit="V")
```

---

## Talking to instruments

These fixtures need a station YAML to produce useful results. Without one they return empty dicts / `None`.

### `instruments` — session

Three ways to reach an instrument, and when each one is connected and identity-checked:

| You write | It means | Connected and checked |
|---|---|---|
| a role fixture (`def test_x(dmm)`) | that one station role | before step 1, with every other role the selected tests and steps name |
| `instrument("dmm")` | that role, looked up inside the test body | the first time it is asked for; a mismatch, a failed connect or, outside `development`, no answer to the identity check errors that step and stops the run |
| `instruments` | the whole bench: every station role | every role, before step 1 |

Holds the instruments the run uses. Every role the selected tests take as arguments, and every role their sequence steps name (a step's `mocks:` target role included), is connected and identity-checked after collection, before step 1; a test that takes `instruments` itself counts as taking every station role. Calibration is judged at the same point when the phase requires `instruments_in_calibration`. A role reached only by name (`instrument("dmm")`) connects and is checked the first time it is asked for; a role no selected test takes or looks up is never connected. Everything is disconnected at session end. Mocks every instrument when `--mock-instruments` is on, and any instrument whose station entry sets `mock: true`. A real role whose instrument is not the one it declares stops the run before step 1; outside `development`, so does one that [does not answer the identity check](../../tutorial/07-real-instruments.md#identity-check).

```python
def test_voltage(instruments):
    dmm = instruments["dmm"]
    assert dmm.measure_dc_voltage() > 3.0
```

In most tests you take **role names directly** as fixtures (`def test_x(dmm, psu)`) — see [Per-role auto-fixtures](#per-role-auto-fixtures) — and never need `instruments` itself.

### `instrument` — function

Returns a callable accessor: `instrument("dmm")` returns the driver for that role. A role not yet connected connects (and is identity-checked) on this call. Inside a sequence step that sets `roles:`, the call follows the re-pointing (see [Per-role auto-fixtures](#per-role-auto-fixtures)). A role the station does not have raises `KeyError` listing the available roles. In a multi-site run whose sites share an instrument, a test that takes `instrument` (or `instruments`) is refused before any site starts: take the roles you use by name instead. See [Sharing one instrument across sites](../../how-to/execution/multi-uut-testing.md#sharing-one-instrument-across-sites).

```python
def test_one(instrument):
    dmm = instrument("dmm")

def test_all(instrument):
    dmms = instrument.by_type("pymeasure.instruments.keithley.Keithley2000")
```

### `instrument_records` — session

Returns `dict[role_name, InstrumentRecord]` — the resolved instrument metadata (driver, resource name, identity, calibration, mocked flag) before connection. Useful for tests that need identity or calibration info without taking the live driver. Reading it connects nothing.

### `uut` — session

Yields the connected UUT driver (resolved from `PartDefinition.driver` + `FixtureDefinition.uut_resource_name`), or `None` when the part has no driver. Mocked when `--mock-instruments` is on. The session connects the driver at start, before it asks for any serial, so a serial the unit reports needs no prompt, and a part number or revision it reports is checked against the part file; this fixture yields that same connected instance. A driver that fails to connect stops the run, naming the part's `driver:` and `--mock-instruments`; one that cannot be imported only warns, and `uut` is then `None`. Under `--mock-instruments` the mock reports nothing, so a required serial is still asked for. The driver comes from the part the session chose, so overriding the `part` fixture in a `conftest.py` does not change which driver `uut` yields.

```python
def test_firmware(uut):
    assert uut.get_version().startswith("2.")
```

### `pins` — session

Returns a pin accessor for UUT-centric access: `pins["VOUT"]` gives the instrument the fixture file maps to that UUT pin, and activates the route first if a switch is in the path.

```python
def test_output(pins):
    pins["VIN"].set_voltage(5.0)
    pins["VIN"].enable_output()
    assert pins["VOUT"].measure_voltage() > 3.0
```

Raises `pytest.UsageError` if no fixture config or instruments are loaded.

### `routes` — function

Yields the route manager for explicit switch routing, or `None` when no routes exist:

```python
def test_vout(dmm, routes):
    with routes.for_pin("VOUT"):
        v = dmm.measure_voltage()
```

`routes.deactivate_all()` runs automatically at test teardown.

### `fixture_manager` — session

Returns the fixture manager, for the rare test that needs lookup (e.g. net name → connection) beyond what `pins` exposes. Raises `pytest.UsageError` if no fixture config or instruments are loaded:

```python
def test_lookup(fixture_manager):
    conn = fixture_manager.get_connection_for_net("VOUT_3V3")
    inst = fixture_manager.get_instrument_for_connection(conn.name)
```

---

## Reading and writing run, step and vector state

The one `context` fixture, and the connection currently being iterated.

### `context` — session

```python
# tests/conftest.py
import pytest

@pytest.fixture(scope="session", autouse=True)
def stamp_run(context):
    context.configure("fixture_serial", "FIX-001")        # run record: before the first step
    context.observe("ambient_temp", 23.5, unit="degC")


# tests/test_rail.py
def test_rail(context, psu, dmm, verify):
    context.configure("vin", 5.0, unit="V")                # this step's (or vector's) input
    context.configure("operator_badge", "EMP-12345", level="run")   # the run's input
    psu.set_voltage(context.get_param("vin"))
    verify("vout", dmm.measure_dc_voltage())
```

`context` is the one context fixture for every level. It is session-scoped, so a session fixture or `conftest.py` can take it, and it acts on whichever record is current when you call it: inside a sweep iteration, that iteration's vector; inside a test, the step; before the first step, the run.

`context.configure(key, value, *, unit=None, level=None)` records an input; `context.observe(key, value, *, namespace=None, unit=None, level=None)` records an output. With no `level`, the value lands on the record you are in. A call made before the first step (a session fixture, `conftest.py`) writes the run record. `level="run"` writes the run record from anywhere and is the only accepted value; any other `level` raises `pytest.UsageError`. `level="run"` outside an active run raises `RuntimeError`.

| Method | Returns | Purpose |
|---|---|---|
| `context.configure(key, value, *, unit=None, level=None)` | `None` | Record an input (setpoint, setting). |
| `context.observe(key, value, *, namespace=None, unit=None, level=None)` | `None` | Record an output (read-back). Same shape routing as the [`observe` fixture](#observe--function). |
| `context.get_param(name, default=None)` | `Any` | Read a sweep / parametrize value. |
| `context.params` | `dict` | All active params for this row. |
| `context.changed(key)` | `bool` | True if `key` differs from the last value the test asked about; True on the first call, and again after a vector that broke (an error or a failed `assert`, not a missed limit) right after the change. |
| `context.last(key, default=None)` | `Any` | Prior iteration's value for `key`. |
| `context.observations` | `dict` | All recorded observations. |
| `context.get_limit(name)` | `Limit \| None` | The limit `verify` would resolve for `name`. |
| `context.limits` | mapping | Read-only view of the active limits as written in config. |
| `context.characteristics` | `tuple[str, ...]` | Active characteristic IDs from `testerkit_characteristics`. |
| `context.part` | `PartDefinition \| None` | Active part definition (= `part` fixture). |
| `context.station` | `StationDefinition \| None` | Active station config (= `station_config` fixture). |
| `context.run` | run record `\| None` | The current run: id, UUT, station, part, operator. |

Each recorded input and output carries a `source_method`: `code` for values a test writes. See [Read and write the test context](../../how-to/execution/test-context.md) for task recipes.

### `connections` — function

Returns the connection iterator resolved from `testerkit_characteristics` / `testerkit_connections` markers, or `None` when no markers are declared.

```python
def test_per_pin(connections, dmm):
    for conn in connections:
        v = dmm.measure_voltage()
```

---

## Reading loaded configuration

Typed accessors over the YAML / CLI that shaped this run. Each one resolves to its model OR `None` (or an empty dict / bool) — taking one in a vanilla project is safe.

### `part` — session

Returns the active `PartDefinition` loaded from `parts/*.yaml` (identity, pins, characteristics), or `None` if the project has no part files. A `--uut-part-number` that matches no part stops the run with a `UsageError`; so does a `parts/` directory with several files and no selector when nobody can be asked. In a non-development phase the operator is asked to pick the part number (and, for a number with several revisions, the revision) instead; `development`, collect-only runs and multi-site workers never ask. `TESTERKIT_UUT_PART_NUMBER` and `TESTERKIT_UUT_REVISION` act as the flags. For derived limits use the `limits` fixture or `context.get_limit(name)`.

Resolution chain (first match wins):
1. `--uut-part-number <pn>` (with `--uut-revision <rev>`) — match against `part_number:` across `parts/*.yaml`, without regard to case; a part file without `part_number:` answers to its file name. A file that states `revision:` serves only that revision and wins over a file with no `revision:` for it. A number whose files state several revisions, with no `--uut-revision`, is asked at a prompt where prompts are allowed, otherwise stops the run with the fix `pass --uut-revision <rev> to choose one`; a revision no file serves stops it naming the revisions found.
2. Single-file fallback when `parts/` holds exactly one part file (with `--uut-revision`, that file must not state a different revision). With several part files and no `--uut-part-number` (and nobody to ask), the run stops with `ERROR: part: 2 part definitions found (example_part, power_board) and nothing selects one` and the fix `pass --uut-part-number <number> (and --uut-revision <rev>)`.
3. `None` when there is no `parts/` directory.

The session header names the choice: `part:  example_part   (the only part definition)`.
```python
def test_spec(part, context, dmm, verify):
    if part:
        assert part.part_number == "DEMO-BUCK-3V3"
    verify("output_voltage", dmm.measure_dc_voltage())  # limit resolves from the part spec
```

### `station_config` — session

Returns the `StationDefinition` of the one station chosen for the run (see [how one station is chosen](../../concepts/configuration/stations.md#how-one-station-is-chosen)), or `None` when the project has no station file. `context.station` returns the same value.

### `fixture_config` — session

Returns the `FixtureDefinition` resolved from `--fixture` / `fixtures/*.yaml`, or `None`. For a multi-site fixture file, it holds only the running site's merged `connections` and `uut_resource_name`.

Run-level values (an operator badge, a fixture serial) are written with [`context`](#context--session) and `level="run"`; there is no separate run-level fixture.

### `mock_instruments` — session

Returns `bool`. The first source that is set decides: `--mock-instruments` (True) or `--no-mock-instruments` (False), then the `TESTERKIT_MOCK_INSTRUMENTS` environment variable (`1` is True, any other value False), then the selected profile's `mock_instruments:`, then `mock_instruments:` in `testerkit.yaml`, then False. The same value drives the `instruments` fixture's behavior; tests rarely take it directly except for diagnostic branches.

---

## Flow control

One fixture drives the test body's iteration shape, not just exposes data. `vectors` collapses pytest's per-row case multiplication into one in-body loop.

### `vectors` — function

Taking `vectors` in the test signature switches collection to **self-loop mode**: the function-level vector sources (`@pytest.mark.parametrize`, function-level `testerkit_sweeps`, a sequence step's `sweeps:`, profile overrides) are consolidated into one matrix at collection time, and the test runs as a single pytest case. (Class- or module-level `testerkit_sweeps` still fan out as separate pytest cases — one per outer condition — each running the consolidated inner matrix.) The test body iterates the matrix itself:

```python
def test_sweep(vectors, psu, dmm, measure):
    for v in vectors:
        psu.set_voltage(v["vin"])
        measure("vout", dmm.measure_dc_voltage())
```

Each `for` iteration pushes the row's params + index into active state so `measure`, `verify`, and `context` see the same row-scoped context they would in normal (one-case-per-row) mode. A failing `verify` in the loop follows the step's `on_fail`: `continue` (the default) records it, goes on and fails the test when the body ends; `stop`, or pytest's `-x`, ends the loop. The fixture fails the test at teardown if the matrix is non-empty but the body iterated zero times.

Choose self-loop mode when an outer setup (thermal soak, supply ramp) shouldn't repeat per row; choose normal parametrize mode when you want pytest to report one case per row.

---

## Per-role auto-fixtures

When the plugin finds a station YAML at `pytest_configure`, it dynamically registers one session-scoped fixture per `instruments:` role. A station YAML like

```yaml
# stations/bench_1.yaml
name: bench
instruments:
  dmm: {type: dmm, driver: drivers.dmm.DMM, resource_name: "GPIB0::16::INSTR"}
  psu: {type: psu, driver: drivers.psu.PSU, resource_name: "GPIB0::5::INSTR"}
  scope: {type: scope, mock: true}
```

exposes `dmm`, `psu`, and `scope` as fixtures, each returning the connected driver for that role:

```python
def test_rail(dmm, psu, verify):
    psu.set_voltage(5.0)
    verify("vout", dmm.measure_dc_voltage())
```

These names are not hard-coded — they come from your station YAML at session start.

A role fixture is session-scoped, but a test reserves its instrument only for itself: when the sites of a run share an instrument, the test reserves it before its setup and releases it after its teardown, once for the whole step (every sweep value and retry). A test class keeps, from before its first test until after its last teardown, only the roles it names with `usefixtures` and what its `scope="class"` fixtures of yours take (as an argument, through `usefixtures`, `autouse`, another fixture, or `pins` / `fixture_manager`); its tests reserve the rest themselves. A fixture of yours with `module`, `package` or `session` scope that takes a shared instrument is refused before any site starts. See [Reservation](../../concepts/configuration/fixtures.md) and [Multi-UUT testing](../../how-to/execution/multi-uut-testing.md).

### Re-pointing a role in a sequence step

A sequence step's `roles:` points a role name the test uses at a different role of the station:

```yaml
# sequences/rail.yaml
steps:
  - name: aux_rail
    test: tests/test_rail.py::test_rail
    roles: {dmm: dmm_b}            # this step's `dmm` is the station's `dmm_b`
```

For that step, every request for `dmm` gets the `dmm_b` instrument: the test argument `dmm`, `instrument("dmm")`, and any function-scoped fixture that takes `dmm`. The step's `instruments` list records `dmm_b`. A session-scoped (or module- or class-scoped) fixture that takes `dmm` cannot follow, so collection stops with a load error naming that fixture and the fix: make it function-scoped, or do not re-point `dmm`. A step whose test and fixtures never request the re-pointed role is also a load error. See [Roles](../../how-to/execution/sequences.md#roles) for the YAML and the `roles:` list a sequence can declare.

---

## See also

- [TesterKit markers](markers.md) — the `@pytest.mark.testerkit_*` decorators and their sequence-step equivalents
- [pytest-native reference](../overview/pytest-native.md) — how the bundled plugin uses pytest's own collection / fixtures / markers
- [Models](../data/models.md) — `Limit`, `MeasurementLimitConfig`, `StationDefinition`, `FixtureDefinition` field shapes
- [Test vectors & sweeps](../../how-to/execution/vector-expansion.md) — `testerkit_sweeps`, `parametrize`, and the `vectors` self-loop fixture
- [Spec-driven testing](../../how-to/execution/spec-driven-testing.md) — `testerkit_characteristics` + `connections` workflow
