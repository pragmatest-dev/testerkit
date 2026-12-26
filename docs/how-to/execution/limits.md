# Test Limits

Limits define pass/fail criteria for measurements. `verify(...)` checks its value against the configured limit and records PASSED or FAILED (a failure also raises `LimitFailure`; a `None` value records ERRORED). `measure(...)` stamps the limit on the row but never judges: its outcome is always `DONE`.

## Limit structure

```yaml
# sequences/power_board.yaml (under limits:)
measurement_name:
  low: 3.135          # lower limit
  high: 3.465         # upper limit
  nominal: 3.3        # expected / target (for EQ/NE)
  unit: V
  comparator: GELE    # default; see table below
  spec_ref: "..."          # optional traceability pointer
  characteristic: "..."    # delegate to a part-spec characteristic
```

This shape is what a marker, a `limits:` entry in a [sequence](sequences.md), or a profile accepts. A limit needs at least one policy field that tells `verify` what to check. The flat-scalar shape above (`low` / `high` / `nominal` / `characteristic`) is the common case; the [Condition-indexed bands](#condition-indexed-bands) section below covers the `bands:` shape. To set a window, state a `nominal` and add `tolerance_pct` or `tolerance_abs` (percent or absolute): `{nominal: 3.3, tolerance_pct: 5}` judges 3.135 to 3.465. To take the nominal from the part spec instead, leave `nominal` out and add the tolerance alongside a `characteristic:`, either the entry's own or the test's single characteristic in scope. A tolerance with neither a `nominal` nor a characteristic errors the step when its limit resolves with a part selected (``the limit states a tolerance but no `nominal` and no `characteristic:` ``); with no part the step has no limit (see [`verify` with no limit](#verify-with-no-limit--the-phase-decides)). `low` / `high` and a tolerance are two ways to write one window, so an entry states one of them.

The explicit `limit=` argument takes a narrower shape; see [Explicit `limit=` kwarg](#explicit-limit-kwarg).

| Field            | Required | Description                                     |
|------------------|:--------:|-------------------------------------------------|
| `low`            | *        | Lower limit                                     |
| `high`           | *        | Upper limit                                     |
| `nominal`        |          | Expected value: the centre of a `tolerance_*` window, or on its own the value `verify` compares for equality (`EQ`) |
| `unit`           |          | Unit of measure (for reporting)                 |
| `comparator`     |          | Comparison type (default `GELE`)                |
| `spec_ref`       |          | Traceability annotation (free-form string)      |
| `characteristic` |          | Delegate to `part.<char_name>` (limits and unit come from the part spec) |
| `tolerance_pct` / `tolerance_abs` |  | Window around `nominal`, or around the characteristic's nominal when the entry names no `nominal`; not combined with `low` / `high` |
| `guardband_pct`  |          | Tightens the resolved limit by this percentage (see [Guardband](#guardband)) |
| `callable`       |          | Dotted function path (`pkg.module.function`) or inline [`Limit`](../../reference/data/models.md#limit)`(...)` expression that returns the limit; see [Computed limits](#computed-limits) |
| `bands`          |          | Condition-indexed list, see [Condition-indexed bands](#condition-indexed-bands) |

\* At least one policy field is required: `low`, `high`, `nominal`, `characteristic`, `tolerance_pct`, `tolerance_abs`, `callable`, or `bands`. An entry with none of them fails at load.

## Where limits come from

`verify` and `measure` look up the limit the same way, and both stamp the resolved limit on the row. If you pass `limit=` explicitly, it's used as-is and nothing else is checked. Otherwise the lookup tries, in order, and the **first match wins**:

1. **Explicit `limit=`** — `verify("v", val, limit={"low": ..., "high": ..., "unit": "V"})` (dict literal or [`Limit`](../../reference/data/models.md#limit)`(...)`).
2. **Active limits for `name`** — merged from the marker / sequence / profile cascade (precedence below).
3. **Part spec** — if nothing matched and a part is selected, an unmatched `name` falls back to the part-spec characteristic of the same name, read at the active vector's values (the sweep point the step is running; see [Step Hierarchy](../../concepts/execution/step-hierarchy.md)). If that characteristic is condition-indexed (its bands use `when:`) and no band holds those values, the step errors with a `ConfigError` naming the characteristic and the values; it is never silently unchecked. A `name` that is not a characteristic of the part gets no limit from this step (see [Spec-driven testing](spec-driven-testing.md#condition-indexed-example--when-accuracy-varies-with-operating-point)).
4. **None** — nothing sets a limit. `measure` records the value with `outcome = DONE` and no limit. For `verify` the run's phase decides, see [`verify` with no limit](#verify-with-no-limit--the-phase-decides).

**Cascade precedence** (weakest → strongest, last to set a key wins): inline class marker → inline method marker → sequence `limits:` → step `limits:`. So a sequence entry overrides an inline decorator, and a step entry overrides the sequence's. A profile's `steps.<name>.limits` is the last layer, over all of these, for a sequence step and for a bare test alike (see [Profiles](profiles.md)).

## Marker form

```python
import pytest

@pytest.mark.testerkit_limits(
    output_voltage={"low": 3.234, "high": 3.366, "unit": "V"},
    efficiency={"characteristic": "efficiency"},    # delegate to part spec
    startup_current={"high": 50, "comparator": "LE", "unit": "mA"},
)
def test_rails(context, measure, dmm):
    measure("output_voltage", dmm.measure_dc_voltage())
    measure("startup_current", measure_startup(...))
```

A `characteristic:` entry puts that characteristic in scope for the test. When the fixture maps the characteristic's pin, the test body must iterate `context.connections` (as in the example under [Part-spec delegation](#part-spec-delegation-characteristic)); a test that does not ends with an ERROR at teardown: `declared connections but did not iterate ctx.connections`. See the [connections matrix](../../reference/pytest/markers.md#composing-testerkit_characteristics--testerkit_connections).

Class-level applies to every method; method-level overrides per-key:

```python
@pytest.mark.testerkit_limits(output_voltage={"low": 3.2, "high": 3.4})
class TestPowerBoard:
    @pytest.mark.testerkit_limits(output_voltage={"low": 3.25, "high": 3.35})  # tighter
    def test_precise(self, measure, dmm): ...

    def test_normal(self, measure, dmm): ...     # uses class-level
```

## Sequence YAML form

```yaml
# sequences/power_board.yaml
limits:                                           # every step inherits these
  output_voltage:  {low: 3.135, high: 3.465, unit: V}
  efficiency:      {characteristic: efficiency}   # part-spec delegation
  startup_current: {high: 50, comparator: LE, unit: mA}

steps:
  - name: rails
    test: tests/test_power_board.py::test_rails
  - name: tight_rails
    test: tests/test_power_board.py::test_rails
    limits:
      output_voltage: {low: 3.234, high: 3.366, unit: V}   # replaces the sequence's entry for this step
      startup_current: null                                 # removes it for this step
```

`limits:` at the top of the file are defaults for every step; a step's `limits:` merge by name, and a repeated name replaces the entry whole. `name: null` means "record this value and do not judge it": it removes a limit from a weaker layer and keeps the part's characteristic of that name from applying. Nothing needs to set a limit for the name first, so it also works on a step that has none, at the top of a sequence, and on a test as `testerkit_limits(name=None)`. A later layer that gives the name a limit judges it again. See [How-to → Sequences](sequences.md#limits).

A sequence is the preferred home for operator-edited limits — non-developers can tune without touching Python.

In a sequence (a step's `limits:` or the top-level `limits:`), a limit's `low`, `high`, `nominal` and `characteristic:`, and the same four fields of a band, can read a [sequence param](sequences.md#sequence-params) with `{param: name}`:

```yaml
# sequences/power_board.yaml
params:
  vmin: 3.2
  vmax: 3.4
  rail: output_voltage

steps:
  - name: rail
    test: tests/test_power_board.py::test_rails
    limits:
      output_voltage: {low: {param: vmin}, high: {param: vmax}, unit: V}
  - name: rail_from_part
    test: tests/test_power_board.py::test_rails
    limits:
      output_voltage: {characteristic: {param: rail}, tolerance_pct: 2}
```

`{param: ...}` anywhere else under `limits:` is a load error.

## Condition-indexed bands

When a single measurement needs different limits under different conditions, add a `bands:` list inside the limit dict. Each band carries a `when:` mapping plus its own limit fields. At measurement time the band whose `when:` holds for the active conditions wins, and that band is resolved on its own: the fields next to `bands:` are not merged into it, except the four a band inherits (see below).

```yaml
# sequences/power_board.yaml (under limits:)
limits:
  output_voltage:
    unit: V                               # inherited by the bands; low/high below are the fallback
    low: 3.0
    high: 3.6
    bands:
      - {when: {input_voltage: 5.0},             unit: V, low: 3.2,   high: 3.4}
      - {when: {input_voltage: 5.0, load: 0.1},  unit: V, low: 3.234, high: 3.366}
      - {when: {input_voltage: 3.3},             unit: V, low: 3.1,   high: 3.5}
```

A `when:` value is a single value, a list of values, or a bound `{low, high, comparator, unit}` (`input_voltage: {low: 3, high: 4, unit: V}`); a bound takes only `low`, `high`, `comparator` and `unit`. A single value or a list can also carry a unit: `{value: 5, unit: V}` or `{values: [3.3, 5], unit: V}`.

A `when:` name is any name you write. The band holds when a sweep, a `@pytest.mark.parametrize` argument or a param of the same name supplies a value (a default on the test function's own argument does not, and `context.configure` does not choose a band); the match is exact, so a part's `when: {load_current: ...}` and a test's `sweeps: [{load_current: [...]}]` use the same spelling. A `when:` name that no param, sweep or `parametrize` of the step supplies, and no loop of the sequence, is a load error. A plain pytest test is refused when the run starts for its own `testerkit_limits` entry, and every other limit is checked when the measurement is taken: the reading is recorded as errored and the step ends as errored. This covers the bands of a part characteristic too; see [Condition matching](spec-driven-testing.md#condition-matching) for when those are checked.

To catch a misspelled name, list the names your project uses under `dimensions:` in `testerkit.yaml`. Each is a name with an optional `description:`:

```yaml
# testerkit.yaml (under dimensions:)
dimensions:
  load_current: {description: Load on the rail}
  ambient:
```

A `when:` name that is close to a listed name and is not one itself loads with a warning:

```text
ConfigWarning: `when:` name 'load_curent' is close to the project name 'load_current'
```

A project that lists no `dimensions:` is never warned. See [Names and units](../../reference/configuration.md#names-and-units).

A band's `unit:` says what its own numbers are written in. Bands of one name written in `mV` and `V` compare in the base unit of their quantity, and a sweep value or param, a bare number, is read in that base unit:

```yaml
# sequences/power_board.yaml
limits:
  output_voltage:
    unit: V
    bands:
      - {when: {load_current: {low: 0, high: 500, comparator: GELT, unit: mA}}, low: 3.2, high: 3.4}
      - {when: {load_current: {low: 0.5, high: 1, unit: A}}, low: 3.1, high: 3.3}
```

A sweep value of `0.25` holds the first band (0.25 A is 250 mA); `0.75` holds the second. Units of one quantity (`mA` and `A`) convert. One name written in units of two quantities (`mA` and `V`) fails at load:

```text
`when:` name 'load_current' is written in 'mA' (current) and 'V' (voltage), which are different quantities
  Fix: write every bound of one name in units of one quantity
```

Matching rules:

- Keys inside `when:` are **ANDed** — every key must match for the band to apply.
- Missing keys on a band mean "don't care": the first band above holds for every `load`.
- Order does not matter. When several bands hold, the innermost one — the one that lies wholly inside the others — wins: at `input_voltage=5.0, load=0.1` the second band is used, at `input_voltage=5.0, load=0.8` the first.
- Bands that overlap must be nested. Partly overlapping bands, or two bands for the same region, fail at load:

  ```yaml
  # sequences/power_board.yaml (under limits:, invalid)
  limits:
    output_voltage:
      unit: V
      bands:
        - {when: {input_voltage: {low: 3, high: 5}}, low: 3.2,   high: 3.4}
        - {when: {input_voltage: {low: 4, high: 6}}, low: 3.234, high: 3.366}
  ```

  ```text
  sequences/power_board.yaml: limits.output_voltage.bands[1]: bands[0] and bands[1] overlap at input_voltage between 4 and 5, and neither lies inside the other
    Fix: make one row's conditions fall wholly inside the other's, or change an edge so the rows do not overlap
  ```
  Two bands that meet at an edge share it under the default `GELE` comparator; end one of them with `GELT` (or start the next with `GTLE`) to hand the edge to one band. The error for such a pair names the shared value and the comparator to change.
- Fields next to `bands:` are the fallback, used when no band holds the values. No `when: {}` entry needed.
- A value no band holds, with no fallback fields next to `bands:` (`low`/`high`/`nominal`, `characteristic`, `tolerance_*` or `callable`) is never silently unchecked. In a sequence step whose values come from `sweeps:` or `@pytest.mark.parametrize`, the gap is found at load: `testerkit validate` and `pytest` stop before any step runs.

  ```text
  steps.rail.limits.output_voltage.bands: no band of limit `output_voltage` holds the planned vector input_voltage=4, load=0.1; the bands apply when: {input_voltage: 5}, {input_voltage: 3.3}
    Fix: add a band whose `when:` covers it, or give the limit its own low/high
  ```

  From a marker or a profile, the same gap errors the step when it runs (outcome `errored`):

  ```text
  limits.output_voltage.bands: measurement 'output_voltage': no limit band holds input_voltage=4; the bands apply when: {input_voltage: 5}, {input_voltage: 3.3}
    Fix: add a band whose `when:` covers these values, or give the limit its own low/high
  ```

The match is performed against the active row's values, so it works with both `@pytest.mark.parametrize` and TesterKit sweeps — every iteration re-checks against the current row.

Bands use the same policy fields as a flat limit: `low` / `high` / `nominal`, or `tolerance_pct` / `tolerance_abs` against a part characteristic. A band states only what differs from the fields next to `bands:`. It inherits their `characteristic`, `unit`, `comparator` and tolerance, and everything else it states itself. A band that states its own `low` / `high` or `callable` does not inherit the tolerance, since `low` / `high` and a tolerance are not combined. A band with `tolerance_*` takes its unit from the part characteristic when neither the band nor the entry has one.

A band also uses the test-wide characteristic. When exactly one characteristic is in scope for the test (the limit's `characteristic:`, or a single entry in `@pytest.mark.testerkit_characteristics`), a band without its own `characteristic:` uses it:

```yaml
# sequences/power_board.yaml
limits:
  output_voltage:
    characteristic: output_voltage              # inherited by every band
    unit: V                                     # inherited by every band
    bands:
      - {when: {input_voltage: 5.0}, tolerance_pct: 2.0}     # ±2% at input_voltage=5.0
      - {when: {input_voltage: 3.3}, tolerance_pct: 5.0}     # looser at input_voltage=3.3
```

A band that states only a `when:` and a `nominal` inherits the entry's tolerance:

```yaml
# sequences/power_board.yaml
limits:
  output_voltage:
    tolerance_pct: 2.0                          # inherited by the rows below
    bands:
      - {when: {input_voltage: 5.0}, nominal: 3.3}
      - {when: {input_voltage: 3.3}, nominal: 3.0}
```

When a test has one characteristic in scope, an entry that states no `low`, `high` or `nominal` (for example `{tolerance_pct: 2}`) resolves from that characteristic. An entry that states `low`, `high` or `nominal` is judged by exactly those values, with or without a part (`nominal` alone is judged for equality, and `nominal` with a tolerance is the window around it), and an entry's own `characteristic:` wins over the test-wide one.

A limit without `bands:` is the flat scalar shape (`output_voltage: {low: 3.2, high: 3.4}`) — equivalent to a single catch-all that always applies.

## Explicit `limit=` kwarg

```python
measure("v", val, limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

Same shape works on `verify(name, value, limit={...})`. The dict is validated as a [`Limit`](../../reference/data/models.md#limit): it takes `low`, `high`, `nominal`, `unit`, `comparator`, `spec_ref`, and `characteristic`. `unit` is optional: leave it out for a value with no unit, or pass `unit=` on the call instead. A unit TesterKit does not know, such as a typo, gives a warning, and the reading is recorded with the unit as written; in a YAML file it is an error. Here `characteristic` only labels the row; it never supplies the limit, and the pin and other traceability come from the fixture connection or a part characteristic named like the measurement. Part-spec derivation, `bands`, and `tolerance_*` are not accepted here; use a marker, a sequence, or a profile for those. An explicit limit is used as given, so `comparator` works here exactly as in the table below. Need the model object for type-checking or as a shared constant? Import from the top-level package: `from testerkit import Limit`.

## Part-spec delegation (`characteristic:`)

`characteristic: "<char_name>"` looks up the characteristic on the active part and takes its limits and unit from the part spec. Without a `comparator:` the derived limit is a `GELE` range; a one-sided comparator (see [One-sided limits](#one-sided-limits)) takes the matching edge of the spec window as its bound. Works in markers and sequences:

```python
# part selected via --uut-part-number, or the only file in parts/
@pytest.mark.testerkit_limits(output_voltage={"characteristic": "output_voltage"})
def test_rails(context, dmm, verify):
    for _ in context.connections:        # required when the fixture maps the pin
        verify("output_voltage", float(dmm.measure_dc_voltage()))
```

The `characteristic:` limit puts that characteristic in scope, so a fixture connection on its pin makes the test iterate `context.connections`. A test that never iterates it ends with an ERROR at teardown (`declared connections but did not iterate ctx.connections`). A loop that has no connection to visit, or that starts with no fixture selected, raises a `ConfigError`: its checks would be skipped.

Every limit a step has puts its characteristic in scope, including limits at the top of a sequence, which every step gets. With limits on several characteristics, `context.connections` visits the pins of all of them, and a check at a pin that is not its own raises a `ConfigError`. Put each limit on the step that uses it, or loop over `context.connections.for_characteristic("output_voltage")`, which visits the connection for each of that characteristic's pins, also when another characteristic shares it. Pytest's warnings summary names such steps, unless the step states its `characteristics:` or `connections:`.

Use this when the part YAML is the source of truth and tests are thin wrappers.

## Comparators

| Comparator       | Pass condition           |
|------------------|--------------------------|
| `GELE` (default) | `low ≤ value ≤ high`     |
| `GELT`           | `low ≤ value < high`     |
| `GTLE`           | `low < value ≤ high`     |
| `GTLT`           | `low < value < high`     |
| `GE`             | `value ≥ low`            |
| `GT`             | `value > low`            |
| `LE`             | `value ≤ high`           |
| `LT`             | `value < high`           |
| `EQ`             | `value == nominal`       |
| `NE`             | `value ≠ nominal`        |

### One-sided limits

`comparator:` applies to limits with direct `low` / `high` / `nominal` values, in markers, sequences, profile, and `limit=` alike. `LT` / `LE` take only `high`; `GT` / `GE` take only `low`:

```yaml
# sequences/power_board.yaml
limits:
  startup_current: {high: 50, comparator: LE, unit: mA}    # upper bound only
  isolation:       {low: 100, comparator: GE, unit: Mohm}  # lower bound only
```

The other bound is a load error, and so is a missing own bound, unless the bound comes from the part spec, a tolerance or a `callable:`. A one-sided comparator takes the matching edge of the window: the top for `LE` / `LT`, the bottom for `GE` / `GT`. With `output_voltage` at `value: 3.3` and `accuracy: {pct_reading: 2}` in the part:

| Limit entry | Resolves to |
|-------------|-------------|
| `{characteristic: output_voltage, comparator: LE}` | `high: 3.366` |
| `{characteristic: output_voltage, comparator: GE}` | `low: 3.234` |
| `{characteristic: output_voltage, tolerance_pct: 5, comparator: LE}` | `high: 3.465` |
| `{nominal: 3.3, tolerance_pct: 5, comparator: GE}` | `low: 3.135` |

A band with a `value` and no `accuracy` is a window of one point: its edge is the value, so `LE` on `value: 1.2` gives `high: 1.2`. Each error names
the fix; the loader raises the first error of a `limits:` block, so each invalid entry below is its own block:

```yaml
# sequences/power_board.yaml (under limits:, invalid)
limits:
  startup_current: {low: 5, comparator: LT}   # wrong side
```

```text
comparator LT uses only 'high'; 'low' is not allowed.
  Fix: write {high: 5, comparator: LT}, or use GT/GE for a lower bound.
```

```yaml
# sequences/power_board.yaml (under limits:, invalid)
limits:
  isolation: {comparator: GE}                 # own bound missing
```

```text
comparator GE uses only 'low'; 'low' is required.
  Fix: write {low: 5, comparator: GE}.
```

```yaml
# sequences/power_board.yaml (under limits:, invalid)
limits:
  ripple: {max: 20}                           # not a limit key
```

```text
'max' is not a limit key. Did you mean 'high'?
```

`min` and `max` are not limit keys (use `low` and `high`). `above` and
`below` are not limit keys either: write `{low: <value>, comparator: GT}` and
`{high: <value>, comparator: LT}`. The two-sided codes, `EQ` and `NE` are not
checked this way.

## Guardband

`guardband_pct:` on a limit tightens whatever the limit resolves to: a two-sided window loses half the percentage of its width at each end, an `LE` / `LT` limit lowers `high` by that percentage of it, and a `GE` / `GT` limit raises `low`. It works on direct `low` / `high`, on `characteristic:` and `tolerance_*` limits, and on `callable:` limits.

```yaml
# sequences/power_board.yaml
limits:
  output_voltage: {low: 1, high: 3, guardband_pct: 50}   # judged as 1.5 .. 2.5
```

There is no run-wide guardband option. A profile that wants a different margin names the limit again with the margin it wants; a profile's entry replaces the marker's or sequence's whole.

## Values that are refused

A value that can never be right stops the run before the test that carries it, and `testerkit validate` reports it for the files it reads. The message names the file or test, the measurement and the field.

| Refused | Field named |
|---------|-------------|
| `low` above `high` (equal is allowed) | `low` |
| A negative `tolerance_pct` or `tolerance_abs` | that field |
| `tolerance_pct` and `tolerance_abs` together | `tolerance_abs` |
| `guardband_pct` below 0 | `guardband_pct` |
| `guardband_pct` above 100 on a two-sided window | `guardband_pct` |

This holds in a marker, a sequence, a profile and a band. A value read with `{param: name}` is checked once it is read. `testerkit validate` reads a test's markers when a sequence uses the test. A `limit=` given to `verify` and the bands of a part file are not checked for these.

## Computed limits

`callable:` computes the limit from the running test. Give a dotted path to a function that takes the context and returns a [`Limit`](../../reference/data/models.md#limit), or an inline expression:

```yaml
# sequences/power_board.yaml
limits:
  output_voltage: {callable: my_limits.output_voltage}
  ripple:         {callable: "Limit(high=ctx.get_param('vin') * 0.01, unit='V')"}
```

It works from a marker, a sequence or a profile, in pytest tests and with `TestHarness` alike. Inline expressions run as Python: use them only in config you wrote. A sequence or profile given [in the launch itself](sequences.md#run-a-sequence-that-is-not-saved) takes the dotted path only.

## Characterization mode (no limits)

Omit all sources to record values without pass/fail:

```python
measure("thermal_resistance", measure_rtheta())   # recorded, unchecked
```

Values show up in the parquet output for post-hoc analysis.

### `verify` with no limit — the phase decides

`verify` is judgment-bearing, so a `verify` that finds no limit is one of three cases:

| State | What happens | Outcome |
|-------|--------------|---------|
| A limit is configured (`limit=`, marker, sequence, profile or part spec) | The value is judged | `PASSED` or `FAILED` |
| `name: null`, on purpose | The value is recorded and not judged, in every phase | `DONE` |
| Nothing is set | The run's phase decides | `ERRORED` or `DONE` |

For "nothing is set", the phase's `verify_limit_configured` requirement (see [phase requirements](../../reference/configuration.md#phase-requirements)) decides:

- **The phase requires it.** It is on by default in every phase except `development`. The step ends `ERRORED`, a configuration mistake rather than a failed unit. The message names the measurement, the phase, the requirement with the `testerkit.yaml` line that turned it on (or `built in`), and the fix.
- **The phase does not require it.** `development`, and a phase that sets `verify_limit_configured: false`. The value is recorded and the step ends `DONE`, with one warning per measurement name for the run.

An `ERRORED` step is not a failure of the unit, but an `ERRORED` run is not a pass, so the yield views count it against yield. To run a phase without the check, set `verify_limit_configured: false` under it; to record one measurement without judging it, write `name: null` under `limits:` or use `measure(name, value)`, which always records the value with `outcome = DONE`. The two methods divide cleanly: `verify` if a pass/fail decision belongs on the row, `measure` if not.

## Best practices

1. **Prefer `verify(name, v)`** when a part spec exists — limits, UUT pin, and `spec_ref` all flow automatically
2. **Use `characteristic:`** to delegate to part-spec characteristics instead of duplicating values
3. **Keep operator-tuned values in a sequence's `limits:`** so non-developers can edit them
4. **Match names** — the first argument to `verify` / `measure` must match the limit key
5. **Never hardcode** — no `assert 3.0 <= v <= 3.6` in test bodies; use `limits` (sequence / profile) or `@pytest.mark.testerkit_limits` (inline) or the part spec


## See also

**Related quadrants:**

- [Concepts → Execution](../../concepts/execution/index.md) — concepts entry point for this category
- [Reference](../../reference/index.md) — reference entry point for this category
- [Integration](../../integration/index.md) — integration entry point for this category
- [Tutorial](../../tutorial/index.md) — tutorial entry point for this category
