# TesterKit markers

The TesterKit pytest plugin registers **nine markers**: `testerkit_params`, `testerkit_sweeps`, `testerkit_retry`, `testerkit_limits`, `testerkit_characteristics`, `testerkit_connections`, `testerkit_prompts`, `testerkit_auto_answers` and `testerkit_mocks`. Eight carry the fields a [sequence](../../how-to/execution/sequences.md) step takes (`limits`, `sweeps`, `mocks`, `characteristics`, `connections`, `retry`, `prompts`, and `auto_answers` for `testerkit_auto_answers`), so a value you write inline as a marker you can write in a step. `testerkit_params` has the step's `params:` as its counterpart. The sequence form of each marker is shown under it as **Sequence step equivalent**.

Pytest's own markers (`@pytest.mark.parametrize`, `@pytest.mark.skip`, `@pytest.mark.flaky` from `pytest-rerunfailures`, etc.) work unchanged. TesterKit's markers slot in alongside them.

## No-stacking rule

At most one inline `@pytest.mark.testerkit_X` decorator of each kind per test. Multi-entry payloads (a list of dicts for sweeps/mocks, multiple kwargs for limits/prompts) consolidate onto one marker. `@pytest.mark.parametrize` is the explicit exception — pytest's native stacking convention stays. Stacking a TesterKit marker on one test function fails collection with a `pytest.UsageError` that names the test and the duplicated markers (`stacked TesterKit markers not allowed`).

<!-- skip: next "pseudo-code: arguments elided or a bare signature" -->
```python
# OK
@pytest.mark.testerkit_sweeps([{"temperature": [-40, 25, 85], "load": [0.1, 0.5]}])
def test_x(...): ...

# Not OK — collection fails with pytest.UsageError
@pytest.mark.testerkit_sweeps([{"temperature": [-40, 25, 85]}])
@pytest.mark.testerkit_sweeps([{"load": [0.1, 0.5]}])
def test_x(...): ...
```

The stacking rule covers the eight markers that carry config fields; `testerkit_params` merges across stacked markers (the upper decorator wins).

---

## `testerkit_params`

Give a test's own arguments constant values. Each keyword is the name of an argument of the test that is not a fixture; the value is passed to every run of the test.

**Signature:** `@pytest.mark.testerkit_params(**by_name)`

```python
@pytest.mark.testerkit_params(vin=3.3, load=0.1)
def test_rail(verify, psu, dmm, vin: float = 5.0, load: float = 0.0): ...
```

**Sequence step equivalent:**

```yaml
# sequences/rail.yaml
params: {vin: 3.3, load: 0.1}
```

A name the test has no argument for fails collection with an error listing the test's arguments. In a sequence, the step's `params:` win over the marker. See [How-to → Sequences](../../how-to/execution/sequences.md#params).

---

## `testerkit_limits`

Pin a `Limit` per measurement name. `verify(name, value)` resolves the limit for `name` from this marker, the sequence step's `limits:`, the profile, or the active part spec, and judges the value: outside the limit it raises `LimitFailure` (a subclass of `AssertionError`) and the row is FAILED; with no limit anywhere the run's phase decides: a phase that requires `verify_limit_configured` (every built-in list; set per phase under `phases:` in `testerkit.yaml`) ends the step `ERRORED`, and any other phase records the value as DONE with a warning. A limit removed with `name: null` records the value as DONE in every phase. `verify` with no value (`None`) is `ERRORED` and raises in all of these cases. `measure(name, value)` only records the value with outcome DONE — it never judges, never errors on a missing limit, and a limit passed to it is recorded on the row but not evaluated.

**Signature:** `@pytest.mark.testerkit_limits(**by_name)` — one keyword per measurement name; each value is a dict matching `MeasurementLimitConfig`.

```python
@pytest.mark.testerkit_limits(
    output_voltage={"low": 3.135, "high": 3.465, "unit": "V"},
    output_current={"high": 0.5, "unit": "A"},
)
def test_power_rail(dmm, psu, verify):
    verify("output_voltage", dmm.measure_dc_voltage())
    verify("output_current", psu.measure_current())
```

**Sequence step equivalent:**

```yaml
# sequences/rail.yaml
limits:
  output_voltage: {low: 3.135, high: 3.465, unit: V}
  output_current: {high: 0.5, unit: A}
```

`LT` / `LE` take only `high`; `GT` / `GE` take only `low`. A wrong-side or missing bound, and the keys `min`, `max`, `above` and `below`, are errors; see [One-sided limits](../../how-to/execution/limits.md#one-sided-limits).

**Full shape:** `low`, `high`, `nominal`, `unit`, `comparator`, `spec_ref`; a `tolerance_pct:` or `tolerance_abs:` window around a `nominal` or a `characteristic:`, and `guardband_pct:`; and the `bands:` list with a `when:` predicate for condition-indexed limits. `callable:` names a function (`pkg.module.function`, called with the context) or an inline `Limit(...)` expression that returns the limit. `expr:`, `lookup:` and `steps:` are load errors: use `bands:` with a `when:` per row, and formula limits are not supported. A characteristic is active for a measurement when the test has exactly one characteristic in scope, when the test body is iterating `ctx.connections`, or when the call passes `verify(..., characteristic=...)`. An entry that states `low`, `high` or `nominal` is judged by exactly those values; the test-wide characteristic is used only by an entry that states none of them. `guardband_pct:` tightens whichever limit the entry resolves to, and there is no `--guardband` option. `comparator:` is honoured the same way whether the limit comes from the inline marker, a sequence step or a profile; with `characteristic:` or `tolerance_*` a one-sided comparator takes its bound from the part spec. See [`MeasurementLimitConfig`](../data/models.md) for the full schema and [Test limits](../../how-to/execution/limits.md#condition-indexed-bands) for the band semantics.

---

## `testerkit_sweeps`

TesterKit-native parametrize. Each entry in the list is one **axis-group dict** — single-key dicts run as one independent loop; multi-key dicts inside one entry zip together; stacked entries cross-product (top entry = outermost / slowest loop).

**Signature (inline):** `@pytest.mark.testerkit_sweeps([entries])` — one positional list of axis-group dicts; several dicts passed as separate arguments are also accepted. Single-axis is `[{"name": [values]}]`; cross-product is multiple entries; zipped paired values are multiple keys in one entry.

<!-- skip: next "pseudo-code: arguments elided or a bare signature" -->
```python
# Single axis
@pytest.mark.testerkit_sweeps([{"vin": [3.3, 5.0, 12.0]}])
def test_rail(vin, psu, dmm, verify): ...

# Cross-product — outer first, inner last
@pytest.mark.testerkit_sweeps([
    {"temperature": [-40, 25, 85]},  # outer
    {"vin": [3.3, 5.0, 12.0]},        # inner
])
def test_rail_temp_sweep(temperature, vin, psu, dmm, verify): ...

# Zipped axis — same-length lists, paired
@pytest.mark.testerkit_sweeps([{"load_a": [0.1, 0.4], "load_b": [10, 20]}])
def test_zipped(load_a, load_b, ...): ...
```

Keys in one entry step together, so their lists must have equal lengths. Unequal lengths are an error at load (inline, pytest reports it as a Pydantic `ValidationError` wrapping the message below):

<!-- skip: next "pseudo-code: arguments elided or a bare signature" -->
```python
# Error — load_a has 3 values, load_b has 2
@pytest.mark.testerkit_sweeps([{"load_a": [0.1, 0.4, 0.8], "load_b": [10, 20]}])
def test_unequal(load_a, load_b, ...): ...
```

```text
load_b: `load_b` and `load_a` change together, so they need the same number of values: `load_b` has 2, `load_a` has 3
  Fix: give both the same number of values, or write them as separate items under `sweeps:`
```

To multiply the two lists instead, put each key in its own entry (`[{"load_a": [...]}, {"load_b": [...]}]`).

**Sequence step equivalent:**

```yaml
# sequences/rail.yaml
sweeps:
  - {temperature: [-40, 25, 85]}
  - {vin: [3.3, 5.0, 12.0]}
```

**In a sequence step**, a step that states `sweeps:` replaces the test's own `testerkit_sweeps` marker whole; a step that does not state it leaves the marker in force. A profile's `steps:` entry that states `sweeps:` replaces them both, and in a bare pytest run it replaces the test's inline `testerkit_sweeps` markers, those on its class included. An argument from `@pytest.mark.parametrize` keeps its values unless the profile sweeps the same name. Inline `testerkit_sweeps` on a class and on its method both apply, and the vectors multiply; sweep a given argument at one of the two only.

In a single-key axis, argument values can be plain values or `{value: ..., id: "...", marks: [name, ...]}` dicts, which become `pytest.param` entries with that id and those pytest marks. Zipped multi-key axes and the `vectors` self-loop fixture do not take `{value, id, marks}`.

**`testerkit_sweeps` vs `@pytest.mark.parametrize`:** both work; both feed the same `inputs` lane on the vector row (query with `FieldRef.input(name)`). Use `testerkit_sweeps` when you want the same shape as a sequence step's `sweeps:` or zipped and cross-product axes in one marker. The Python helpers `linear(start=, stop=, count=)` (or `step=`), `logarithmic(start=, stop=, count=)` and `repeat(value=, count=)` (imported from `testerkit`) are the same generators as YAML, with the same named arguments; they return lists, so they work in both: `@pytest.mark.testerkit_sweeps([{"vin": linear(start=3.0, stop=5.0, count=5)}])` or `@pytest.mark.parametrize("vin", linear(start=3.0, stop=5.0, count=5))`. The generator dicts a sequence step takes (`{linear: {...}}`, `{logarithmic: {...}}`, `{repeat: {...}}`) are a load error inline in `testerkit_sweeps`, which asks for a list; write the values as a list here and use a generator in a sequence's `sweeps:`. See [Test vectors & sweeps](../../how-to/execution/vector-expansion.md) for full semantics including range expanders and the `vectors` self-loop fixture.

---

## `testerkit_mocks`

Install one or more mocks at test entry, unwound at teardown. Each entry has a `target:` and arbitrary `unittest.mock.patch.object` kwargs (`return_value`, `side_effect`, `wraps`, `spec`, etc.).

**Signature:** `@pytest.mark.testerkit_mocks([entries])` where each entry is a `MockEntry` dict. An entry with only `target:` replaces the attribute with a `MagicMock`, so calls return a `MagicMock`.

```python
@pytest.mark.testerkit_mocks([
    {"target": "dmm.measure_dc_voltage", "return_value": 3.31},
    {"target": "psu.measure_current", "side_effect": [0.1, 0.2, 0.3]},
])
def test_mocked(dmm, psu, verify): ...
```

**Sequence step equivalent:**

```yaml
# sequences/rail.yaml
mocks:
  - {target: dmm.measure_dc_voltage, return_value: 3.31}
  - {target: psu.measure_current, side_effect: [0.1, 0.2, 0.3]}
```

The target is `"<fixture>.<attr>"` — the pytest fixture name plus the attribute on the resolved fixture value. When the fixture is a station instrument role, the role is connected and identity-checked before step 1 like any role a step names (a `mocks:` entry patches one attribute of the real driver; under `--mock-instruments` or `mock: true`, of its stand-in). In the mock instruments stand-in (station `mock_config`), a method with no configured value returns `None`; that is different from a `testerkit_mocks` entry with only `target:`. See [Mock mode](../../how-to/configuration/mock-mode.md) for the three mock layers (station `mock_config`, sequence step or marker mocks, `mocker` in the test body); each layer adds to or overrides the previous one, and they are not a strict priority chain.

---

## `testerkit_characteristics`

Bind the test to a subset of the part spec's `characteristics`. The listed characteristics scope the test's limits and decide which fixture connections `ctx.connections` offers; the marker does not repeat the test body. Combine with `testerkit_connections` to select which signal-path connections to bind. A test may list several characteristics. Used by [spec-driven testing](../../how-to/execution/spec-driven-testing.md).

**Signature:** `@pytest.mark.testerkit_characteristics([ids])` — list of characteristic IDs.

```python
@pytest.mark.testerkit_characteristics(["output_voltage", "output_current"])
def test_rail(context, verify):
    for char_id in context.characteristics:
        verify(char_id, ...)
```

**Sequence step equivalent:**

```yaml
# sequences/rail.yaml (under steps[]:)
characteristics: [output_voltage, output_current]
```

---

## `testerkit_connections`

Select which fixture connections the test iterates over. Pairs with `testerkit_characteristics`. Two payload shapes:

- **List of names** — bind by fixture-connection name: `@pytest.mark.testerkit_connections(["VOUT", "VIN"])`
- **Dict mapping instrument → channels** — bind by instrument and channel selector: `@pytest.mark.testerkit_connections(dmm=["CH1", "CH2"])`

**Sequence step equivalents:**

```yaml
# sequences/rail.yaml (under steps[]:)
connections: [VOUT, VIN]              # list form
```

```yaml
# sequences/rail.yaml (under steps[]:)
connections: {dmm: [CH1, CH2]}        # dict form
```

The pytest plugin's `connections` fixture exposes the resolved `FixtureConnection` iterator for the test body. Pins whose characteristic matches no fixture connection are dropped without an error. Characteristic-derived connections match on the pin (or its net) and, when the characteristic declares one, its `function`.

---

## `testerkit_retry`

Per-test retry policy. Applied as `pytest-rerunfailures`' `flaky` marker (`max_retries` becomes `reruns`, `delay` becomes `reruns_delay`, `when` chooses which outcome is rerun); `pytest-rerunfailures` is a runtime dependency, installed with TesterKit.

**Signature:** `@pytest.mark.testerkit_retry(max_retries=, delay=, when=)`

```python
@pytest.mark.testerkit_retry(max_retries=2, delay=0.5, when="errored")
def test_flaky_settling(dmm, verify): ...
```

| Field | Type | Default | Meaning |
|---|---|---|---|
| `max_retries` | `int >= 0` | `0` | 0 = single execution, 2 = up to 2 retries beyond original (3 total) |
| `delay` | `float >= 0` | `0.0` | Seconds between attempts |
| `when` | `"failed" \| "errored" \| None` | `None` (both) | `failed` retries a missed limit or `assert`; `errored` retries an attempt where no verdict was possible (an exception, or an empty reading). Any other word is an error |

An empty reading makes `verify` raise, so a test whose last attempt still reads nothing fails in pytest and is recorded as errored.

**Sequence step equivalent:**

```yaml
# sequences/rail.yaml
retry: {max_retries: 2, delay: 0.5, when: errored}
```

VS Code's test view shows the final attempt: a test that passes on a retry shows as passed, and does not show that it was retried. The run records every attempt.

Each retry of an unswept test or a `testerkit_sweeps` / `parametrize` item is a new step row with an incremented `step_retry`. A rerun of a swept or parametrized test also records a new vector row with `vector_retry` incremented (1, 2, ...), in addition to the incremented `step_retry`. For tests that loop with the `vectors` fixture, `vector_retry` also increments for retries of one iteration inside the test body. See [Parquet schema → Retries](../data/parquet-schema.md#retries).

---

## `testerkit_prompts`

Declare operator prompts the test can invoke via the `prompt` fixture. Keyword per prompt name.

**Signature:** `@pytest.mark.testerkit_prompts(**by_name)` — each value matches `PromptConfig`.

```python
@pytest.mark.testerkit_prompts(
    inspect={"message": "Verify LED is GREEN", "prompt_type": "confirm"},
)
def test_visual(prompt, verify):
    prompt("inspect")  # blocks until operator responds
    verify("led_state", read_led_color())
```

| Field | Type | Default | Meaning |
|---|---|---|---|
| `message` | `str` | (required) | Prompt text shown to the operator |
| `prompt_type` | `"confirm" \| "choice" \| "text" \| "number"` | `"confirm"` | What the operator UI shows. `"input"` is a load error that says to use `"text"`. `prompt(...)` returns `True`, the chosen string, the typed string, or the typed number as a float |
| `choices` | `list[str] \| None` | `None` | The options of a `"choice"` prompt; required for that type |
| `timeout_seconds` | `int \| None` | `None` | Stop waiting after N seconds, whoever is answering, at the terminal included. When it is not set, the prompt waits until it is answered, or stops the run at once when the `CI` environment variable is set. On expiry (or if the operator cancels) the run is terminated (`TERMINATED`) after the current step's teardown, and a `testerkit_retry` on the test does not rerun it |
| `unit` | `str \| None` | `None` | The answer's unit, a known unit symbol; also the default `unit` of `limit` |
| `limit` | one limit entry `\| None` | `None` | Judges the answer, with the keys of a `limits:` entry. A number is also recorded as a measurement named by the prompt key, and a miss fails the test. A choice or text answer uses a text `nominal` (one of `choices`) with `comparator: EQ` (the default) or `NE` and is not a measurement; a `low`, `high` or tolerance there is an error, and a confirm prompt takes no `limit`. A prompt's `limit` and a `limits:` entry of the same name is an error, whether they come from markers, a sequence file or both |

**Sequence step equivalent:**

```yaml
# sequences/rail.yaml
prompts:
  inspect: {message: "Verify LED is GREEN", prompt_type: confirm}
```

A prompt step (`prompt:` on a step of its own) takes the same prompt shape; see [Operator prompts](../../how-to/execution/operator-prompts.md#ask-in-a-sequence-prompt-steps).

---

## `testerkit_auto_answers`

Stand-in answers for the test's prompts when the run uses `--auto-confirm` (or `TESTERKIT_AUTO_CONFIRM`). Keyword per prompt name; the value is the answer.

**Signature:** `@pytest.mark.testerkit_auto_answers(**by_prompt_name)`

```python
@pytest.mark.testerkit_prompts(
    pick_bench={"message": "Which bench?", "prompt_type": "choice",
                "choices": ["bench_01", "bench_02"]},
)
@pytest.mark.testerkit_auto_answers(pick_bench="bench_01")
def test_bench(prompt): ...
```

A value may be `{"param": "name"}` to take one of the sequence step's own params or sweep values; on a bare test it reads only the vector's own values (sweep or parametrize). When the marker is on the test and the same name is set on both the marker and the step, the step's value wins; when the marker sits on the module or class and the function, the function's wins. A confirm prompt needs no stand-in. Any other prompt with none is a `ConfigError` that names the step; the first choice and the limit's nominal are never used. A `choice` stand-in must be one of the prompt's `choices`. Stand-ins are ignored when the switch is off: the operator is asked.

**Sequence step equivalent** (the same keys at the top of the file apply to every test step and call step; the step's own value wins):

```yaml
# sequences/rail.yaml
auto_answers: {pick_bench: bench_01}
```

A prompt step takes a single `auto_answer:` for its one prompt; the top-level `auto_answers:` reach it as a default, keyed by the prompt step's name. A key that names no prompt is a load error. A profile's `steps:` entry for a sequence step takes `auto_answers:` too; an entry for a plain pytest test does not.

---

## Composing `testerkit_characteristics` + `testerkit_connections`

In the matrix, a `testerkit_characteristics` column of `[X]` also holds when the marker is absent but a limit in `testerkit_limits` (inline, sequence step or profile) carries `characteristic: X`: the characteristics in scope are then the distinct `characteristic:` values of the limits, in first-seen order, so cases 2, 3, 8, 9, 10 and 11 apply to that test. With the marker present, every limit's `characteristic:` must be in its list or the affected test is reported as ERROR in setup (`pytest.UsageError`); the session continues and other tests run.

These two markers are the two halves of selecting which connections a test iterates over `ctx.connections` (the `connections` fixture): `testerkit_characteristics` says *which characteristic* on the part, and `testerkit_connections` says *which fixture connections* to bind. They're independent, so every combination of present / absent / by-name / by-channel / fixture-loaded / fixture-absent has a defined behavior. Find the row that matches your test.

`testerkit_connections` takes one of two shapes (not both at once):

- **`[name, ...]`** — bind by fixture-connection name. Requires a fixture YAML.
- **`{instrument: [channels], ...}`** — bind by instrument → channel selector. Works without a fixture (synthesizes stubs) for early bringup.

| Case | `testerkit_characteristics` | `testerkit_connections` | Fixture loaded? | Result |
|------|---------------|----------------------|-----------------|--------|
| 1 | — | — | any | No markers and no limit naming a `characteristic:` → `ctx.connections` is `None`; the test runs once with no connection context. |
| 2 | `[X]` | — | yes | Iterate the fixture connections whose `uut_pin` (or `net`) matches a pin in `X`'s resolved pins; one connection is picked per pin, preferring an exact `function` match when the characteristic declares one. Order: characteristic order, then each characteristic's pin order (deduplicated). |
| 3 | `[X]` | — | no | The marker does not ask for a fixture, so none is chosen unless the run names one. Iterating `ctx.connections` then raises a `ConfigError` ("no fixture is selected"); a test that only needs the characteristics' limits runs without a fixture. |
| 4 | — | `[a, b]` (names) | yes | Iterate the named connections in the order listed. Unknown name → `pytest.UsageError`. |
| 5 | — | `[a, b]` (names) | no | `pytest.UsageError` — connection names are only meaningful against a fixture YAML. |
| 6 | — | `{inst: [ch]}` (channels) | yes | Match each `(instrument, channel)` against fixture connections, in listed order. No match → `pytest.UsageError`. `'all'` selects every connection on that instrument. |
| 7 | — | `{inst: [ch]}` (channels) | no | Synthesize connection stubs (`name="{inst}_ch{ch}"`, no `uut_pin`) for early bringup. `'all'` → `pytest.UsageError` (nothing to enumerate). |
| 8 | `[X]` | `[a, b]` (names) | yes | Resolve the names (case 4), then require every selected connection's `uut_pin` to fall in the union of the characteristics' pin sets. Out-of-set → `pytest.UsageError`. Listed order wins. |
| 9 | `[X]` | `[a, b]` (names) | no | `pytest.UsageError` (case 5 — a fixture is required for connection names). |
| 10 | `[X]` | `{inst: [ch]}` (channels) | yes | Resolve the channels (case 6), then require every match's `uut_pin` to fall in the union pin set. Out-of-set → `pytest.UsageError`. Listed order wins. |
| 11 | `[X]` | `{inst: [ch]}` (channels) | no | `pytest.UsageError` — fixtureless channel stubs have no `uut_pin` to cross-check against the characteristics. Drop `testerkit_characteristics` for pure bringup, or load a fixture. |

Invariants across the matrix:

- **No part loaded, or an unknown characteristic ID** → `pytest.UsageError`.
- **Iteration order** — when `testerkit_connections` is present it sets the order (user-listed); with characteristics alone, the order follows characteristic order then each characteristic's pin order.
- **A check at another characteristic's pin** — a `verify` or `measure` whose limit comes from the configuration or the part, and belongs to a characteristic, raises a `ConfigError` when the active connection is on neither one of that characteristic's pins nor a net they are on. An explicit `limit=` is not checked: its `characteristic` only labels the row. Nor is a call that names that same characteristic itself, `verify(..., characteristic=...)`.
- **Declared but un-iterated** — if connections resolve to a non-empty set and the test body never iterates `ctx.connections`, the test ends with an `AssertionError` raised at teardown, so pytest reports an ERROR, not a FAIL. An empty resolved set (case 3) is not an error by itself, but a loop over it is: see the next rule.
- **A loop with no connection** — iterating `ctx.connections`, or `ctx.connections.for_characteristic(id)`, raises a `ConfigError` when there is no connection to visit. A connection that several characteristics share is visited by `for_characteristic` for each of them; the plain loop visits it once. A second plain loop over `ctx.connections` in one test visits only what the first left, which is nothing unless the first ended early.

## Where markers live

Same vocabulary, three delivery channels:

| Channel | Example |
|---|---|
| Inline decorator | `@pytest.mark.testerkit_limits(output_voltage={"low": 3.135, "high": 3.465, "unit": "V"})` |
| Sequence step (`sequences/<id>.yaml`, selected with `--sequence <id>`) | `limits: { output_voltage: { low: 3.135, high: 3.465, unit: V } }` |
| Profile YAML (`profiles/*.yaml`) | Same shape, under `steps:`, keyed by the step's path in a sequence run or by the test in a bare pytest run; selected with `--test-profile=<name>` |

### In a sequence

Lowest first: the test's own inline markers, the sequence's top-level values, the step, the active profile's `steps:` entry for the step. The profile's entry follows the same rules as the step. See [Reference → Configuration](../configuration.md#sequence--sequencesidyaml) for every key.

| Marker | Rule |
|---|---|
| `testerkit_limits`, `testerkit_prompts` | Merged by name (measurement name, prompt name). A later layer replaces the whole entry of the same name; a new name adds; `name: null` removes (for a limit also when there is none: the value is recorded, not judged). |
| `testerkit_auto_answers` | Merged by prompt name; the sequence's top-level `auto_answers:` and the step's win over the marker, the step's over the sequence's. |
| `testerkit_params` | The step's `params:` merge by name over the marker's; a step's value wins. |
| `testerkit_sweeps`, `testerkit_mocks`, `testerkit_retry`, `testerkit_characteristics`, `testerkit_connections` | A step that states the field uses its own value and replaces the test's own marker for it whole. A step that does not state it leaves the marker in force. |

### In a bare pytest run

A profile with `steps:` and no `sequence:` sets the marker fields of plain pytest tests. Order, lowest to highest: inline marker on the module or class, inline marker on the method, profile.

| Marker | Rule |
|---|---|
| `testerkit_limits`, `testerkit_prompts` | Merged by key (measurement name, prompt name). A later source replaces the whole entry of the same key; entries with different keys accumulate. |
| `testerkit_mocks` | Inline markers merge by `target`, the method over the class. A profile that states `mocks:` replaces them all; `mocks: []` removes them. |
| `testerkit_retry`, `testerkit_connections`, `testerkit_characteristics` | One value is used, the nearest one: the profile beats the inline decorator on the method, which beats an inline marker on the class or module. The value is replaced whole, not merged. |
| `testerkit_sweeps` | Inline sweeps on the class and the method multiply. A profile that states `sweeps:` replaces them all (see [`testerkit_sweeps`](#testerkit_sweeps)). |

CLI flags (`-k`, `-m`, `--mock-instruments`, etc.) compose with these rules rather than overriding them wholesale. In a sequence run, `-k`, `-m` and test paths narrow the sequence to the steps they match. See [Test configuration](../configuration.md#sequence--sequencesidyaml) for the sequence file and [profiles](../../how-to/execution/profiles.md) for the profile.

## Config marks vs inline decorators

A [profile](../../how-to/execution/profiles.md) can attach ecosystem marks (`flaky`, `xdist_group`, ...) under a step's `marks:`, in a sequence or in a profile's `steps:`. For a sequence step, see [Escape hatches](../configuration.md#other-pytest-marks). Those marks are placed ahead of the inline decorators on the test, so for a single-valued mark the config value is the closest mark and wins:

```python
@pytest.mark.flaky(reruns=2)
def test_slow(dmm): ...
```

```yaml
# profiles/production.yaml (under steps:)
steps:
  test_slow:
    marks:
      - flaky: {reruns: 5}
```

`item.get_closest_marker("flaky").kwargs` is `{"reruns": 5}`. A `usefixtures` entry in config marks is a load error, because pytest fixes a test's fixtures before config marks apply: put `@pytest.mark.usefixtures(...)` on the test, or use an autouse fixture in conftest.py.

The `testerkit_*` markers above are not part of the closest-mark rule; their order is the resolution order in [Where markers live](#where-markers-live).

## See also

- [pytest-native reference](../overview/pytest-native.md) — how TesterKit tests use pytest's own collection / fixtures / markers
- [TesterKit fixtures reference](fixtures.md) — all the fixtures the plugin exposes
- [Models](../data/models.md) — `MeasurementLimitConfig`, `MockEntry`, `SweepEntry`, `RetryConfig`, `PromptConfig` field shapes
- [Test vectors & sweeps](../../how-to/execution/vector-expansion.md) — `testerkit_sweeps` semantics + `vectors` self-loop fixture
