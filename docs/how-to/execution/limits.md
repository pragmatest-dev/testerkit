# Test Limits

Limits define pass/fail criteria for measurements. `verify(...)` checks its value against the configured limit and records PASSED or FAILED (a failure also raises `LimitFailure`). `measure(...)` stamps the limit on the row but never judges: its outcome is always `DONE`.

## Limit structure

```yaml
measurement_name:
  low: 3.135          # lower limit
  high: 3.465         # upper limit
  nominal: 3.3        # expected / target (for EQ/NE)
  unit: V
  comparator: GELE    # default; see table below
  spec_ref: "..."          # optional traceability pointer
  characteristic: "..."    # delegate to a part-spec characteristic
```

This shape is what a marker, a sidecar `limits:` entry, or a profile accepts. A limit needs at least one policy field that tells `verify` what to check. The flat-scalar shape above (`low` / `high` / `nominal` / `characteristic`) is the common case; the [Condition-indexed bands](#condition-indexed-bands) section below covers the `bands:` shape. To set a window around a part-spec nominal, add `tolerance_pct` or `tolerance_abs` (percent or absolute) alongside a `characteristic:`. Tolerance needs a characteristic: either its own `characteristic:` or the test's single characteristic in scope; with neither, it produces no limit.

The explicit `limit=` argument takes a narrower shape; see [Explicit `limit=` kwarg](#explicit-limit-kwarg).

| Field            | Required | Description                                     |
|------------------|:--------:|-------------------------------------------------|
| `low`            | *        | Lower limit                                     |
| `high`           | *        | Upper limit                                     |
| `nominal`        |          | Expected value (EQ/NE comparators)              |
| `unit`           |          | Unit of measure (for reporting)                 |
| `comparator`     |          | Comparison type (default `GELE`)                |
| `spec_ref`       |          | Traceability annotation (free-form string)      |
| `characteristic` |          | Delegate to `part.<char_name>` (limits and unit come from the part spec) |
| `tolerance_pct` / `tolerance_abs` |  | Window around the characteristic's nominal; needs a characteristic (its own, or the test's single one) |
| `guardband_pct`  |          | Tightens the resolved limit by this percentage (see [Guardband](#guardband)) |
| `callable`       |          | Dotted function path (`pkg.module.function`) or inline `Limit(...)` expression that returns the limit; see [Callable limits](#callable-limits) |
| `bands`          |          | Condition-indexed list, see [Condition-indexed bands](#condition-indexed-bands) |

\* At least one policy field is required: `low`, `high`, `nominal`, `characteristic`, `tolerance_pct`, `tolerance_abs`, `callable`, or `bands`. An entry with none of them fails at load. `lookup:`, `steps:` and `expr:` are not limit keys and fail at load too: use `bands:` with a `when:` per row (formula limits are not supported).

## Where limits come from

`verify` and `measure` look up the limit the same way, and both stamp the resolved limit on the row. If you pass `limit=` explicitly, it's used as-is and nothing else is checked. Otherwise the lookup tries, in order, and the **first match wins**:

1. **Explicit `limit=`** — `verify("v", val, limit={"low": ..., "high": ..., "unit": "V"})` (dict literal or `Limit(...)`).
2. **Active limits for `name`** — merged from the marker / sidecar / profile cascade (precedence below).
3. **Part spec** — if nothing matched and a part is selected, an unmatched `name` falls back to a part-spec characteristic of the same name. This fallback passes no condition values, so if that characteristic is condition-indexed (its bands use `when:`), the call always raises a `ConfigError` (`No spec band matches: ...`) instead of falling through. For condition-indexed characteristics, declare `characteristic:` explicitly so sweep values forward correctly (see [Spec-driven testing](spec-driven-testing.md#condition-indexed-example-when-accuracy-varies-with-operating-point)).
4. **None** — characterization mode: `measure` records the value with `outcome = DONE` and no limit; `verify` raises `MissingLimitError`. To let `verify` record without a limit, set `verify_requires_limit: false` in the active profile.

**Cascade precedence** (weakest → strongest, last to set a key wins): inline class marker → inline method marker → sidecar file → sidecar class → sidecar per-test → profile chain. So a sidecar entry overrides an inline decorator, and a profile overrides both.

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

Class-level applies to every method; method-level overrides per-key:

```python
@pytest.mark.testerkit_limits(output_voltage={"low": 3.2, "high": 3.4})
class TestPowerBoard:
    @pytest.mark.testerkit_limits(output_voltage={"low": 3.25, "high": 3.35})  # tighter
    def test_precise(self, measure, dmm): ...

    def test_normal(self, measure, dmm): ...     # uses class-level
```

## Sidecar YAML form

```yaml
# tests/test_power_board.yaml
limits:
  output_voltage:  {low: 3.135, high: 3.465, unit: V}
  efficiency:      {characteristic: efficiency}   # part-spec delegation
  startup_current: {high: 50, comparator: LE, unit: mA}
```

The same `limits:` field works at class-branch scope
(`tests.<Cls>.limits:`) and per-test scope (`tests.<name>.limits:`
or nested `tests.<Cls>.tests.<method>.limits:`). Per-test overrides
class overrides file-level, key-by-key.

Sidecar is the preferred home for operator-edited limits — non-developers can tune without touching Python.

## Condition-indexed bands

When a single measurement needs different limits under different conditions, add a `bands:` list inside the limit dict. Each band carries a `when:` mapping plus its own complete limit fields. At measurement time the band whose `when:` holds for the active conditions wins, and that band is resolved **on its own**: the fields next to `bands:` are not merged into it.

```yaml
# test_power_board.yaml
limits:
  output_voltage:
    unit: V                               # fallback fields, used only when no band holds
    low: 3.0
    high: 3.6
    bands:
      - {when: {input_voltage: 5.0},             unit: V, low: 3.2,   high: 3.4}
      - {when: {input_voltage: 5.0, load: 0.1},  unit: V, low: 3.234, high: 3.366}
      - {when: {input_voltage: 3.3},             unit: V, low: 3.1,   high: 3.5}
```

A `when:` value is a single value, a list of values, or a bound `{low, high, comparator, unit}` (`input_voltage: {low: 3, high: 4, unit: V}`). The names are the shipped condition names or ones you add under `dimensions:` in `testerkit.yaml`; see [Names and units](../../reference/configuration.md#names-and-units). A name that is not known, such as `vin`, fails at load and names the fix. `min` / `max` are not bound keys: use `low` / `high`.

Matching rules:

- Keys inside `when:` are **ANDed** — every key must match for the band to apply.
- Missing keys on a band mean "don't care": the first band above holds for every `load`.
- Order does not matter. When several bands hold, the innermost one — the one that lies wholly inside the others — wins: at `input_voltage=5.0, load=0.1` the second band is used, at `input_voltage=5.0, load=0.8` the first.
- Bands that overlap must be nested. Partly overlapping bands, or two bands for the same region, fail at load:

  ```text
  tests/test_pb4.yaml: limits.output_voltage.bands[1]: bands[0] and bands[1] overlap on input_voltage but neither lies inside the other
    Fix: make one row's conditions fall wholly inside the other's, or change an edge so the rows do not overlap
  ```
  Two bands that meet at an edge share it under the default `GELE` comparator; end one of them with `GELT` (or start the next with `GTLE`) to hand the edge to one band.
- Fields next to `bands:` are the fallback, used when no band holds the values. No `when: {}` entry needed.
- A value no band holds, with no fallback fields next to `bands:` (`low`/`high`/`nominal`, `characteristic`, `tolerance_*` or `callable`), errors the step (outcome `errored`); it is never silently unchecked:

  ```text
  ConfigError: no limit band holds the values {'input_voltage': 3.3, 'load': 0.4}
  ```

The match is performed against the active row's values, so it works with both `@pytest.mark.parametrize` and TesterKit sweeps — every iteration re-checks against the current row.

Bands use the same policy fields as a flat limit: `low` / `high` / `nominal`, or `tolerance_pct` / `tolerance_abs` against a part characteristic. A band does not inherit `unit` from the fields next to `bands:`; write `unit:` on every band that needs one. A band with `tolerance_*` takes its unit from the part characteristic when the band has none.

A band does inherit one thing: the test-wide characteristic. When exactly one characteristic is in scope for the test (the limit's `characteristic:`, or a single entry in `@pytest.mark.testerkit_characteristics`), a band without its own `characteristic:` uses it:

```yaml
limits:
  output_voltage:
    characteristic: output_voltage              # the test's one characteristic
    bands:
      - {when: {input_voltage: 5.0}, tolerance_pct: 2.0}     # ±2% at input_voltage=5.0
      - {when: {input_voltage: 3.3}, tolerance_pct: 5.0}     # looser at input_voltage=3.3
```

When a test has one characteristic in scope, an entry that states no `low`, `high` or `nominal` (for example `{tolerance_pct: 2}`) resolves from that characteristic. An entry that states any of them is judged by exactly those values, with or without a part, and an entry's own `characteristic:` wins over the test-wide one.

A limit without `bands:` is the flat scalar shape (`output_voltage: {low: 3.2, high: 3.4}`) — equivalent to a single catch-all that always applies.

## Explicit `limit=` kwarg

```python
measure("v", val, limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

Same shape works on `verify(name, value, limit={...})`. The dict is validated as a `Limit`: it takes `low`, `high`, `nominal`, `unit`, `comparator`, `spec_ref`, and `characteristic`. `unit` is required. Here `characteristic` only labels the row; it does not look up the part spec. Part-spec derivation, `bands`, and `tolerance_*` are not accepted here; use a marker, sidecar, or profile for those. An explicit limit is used as given, so `comparator` works here exactly as in the table below. Need the model object for type-checking or as a shared constant? Import from the top-level package: `from testerkit import Limit`.

## Part-spec delegation (`characteristic:`)

`characteristic: "<char_name>"` looks up the characteristic on the active part and takes its limits and unit from the part spec. Without a `comparator:` the derived limit is a `GELE` range; a one-sided comparator (see [One-sided limits](#one-sided-limits)) takes the spec value as its bound. Works in markers and sidecar:

```python
# part selected via --uut-part-number, or the only file in parts/
@pytest.mark.testerkit_limits(output_voltage={"characteristic": "output_voltage"})
def test_rails(...): ...
```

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

`comparator:` applies to limits with direct `low` / `high` / `nominal` values, in markers, sidecar, profile, and `limit=` alike. `LT` / `LE` take only `high`; `GT` / `GE` take only `low`:

```yaml
limits:
  startup_current: {high: 50, comparator: LE, unit: mA}    # upper bound only
  isolation:       {low: 100, comparator: GE, unit: MOhm}  # lower bound only
```

The other bound is a load error, and so is a missing own bound, unless the bound comes from the part spec: `{characteristic: output_voltage, comparator: LE}` uses the spec value as `high`, and `{characteristic: output_voltage, tolerance_pct: 2, comparator: LE}` uses the top of the tolerance window. Each error names
the fix:

```yaml invalid
limits:
  startup_current: {low: 5, comparator: LT}   # wrong side
  isolation:       {comparator: GE}           # own bound missing
  ripple:          {max: 20}                  # not a limit key
```

```text
comparator LT uses only 'high'; 'low' is not allowed.
  Fix: write {high: 5, comparator: LT}, or use GT/GE for a lower bound.
comparator GE uses only 'low'; 'low' is required.
  Fix: write {low: 5, comparator: GE}.
'max' is not a limit key. Did you mean 'high'?
```

`min` and `max` are not limit keys (use `low` and `high`). `above` and
`below` are not limit keys either: write `{low: <value>, comparator: GT}` and
`{high: <value>, comparator: LT}`. The two-sided codes, `EQ` and `NE` are not
checked this way.

## Guardband

`guardband_pct:` on a limit tightens whatever the limit resolves to: a two-sided window loses half the percentage of its width at each end, an `LE` / `LT` limit lowers `high` by that percentage of it, and a `GE` / `GT` limit raises `low`. It works on direct `low` / `high`, on `characteristic:` and `tolerance_*` limits, and on `callable:` limits.

```yaml
limits:
  output_voltage: {low: 1, high: 3, guardband_pct: 50}   # judged as 1.5 .. 2.5
```

There is no run-wide guardband option. A profile that wants a different margin names the limit again with the margin it wants; a profile's entry replaces the marker's or sidecar's whole.

## Callable limits

`callable:` computes the limit from the running test. Give a dotted path to a function that takes the context and returns a `Limit`, or an inline expression:

```yaml
limits:
  output_voltage: {callable: my_limits.output_voltage}
  ripple:         {callable: "Limit(high=ctx.get_param('vin') * 0.01, unit='V')"}
```

It works from a marker, a sidecar or a profile, in pytest tests and with `TestHarness` alike. Inline expressions run as Python: use them only in config you wrote.

## Characterization mode (no limits)

Omit all sources to record values without pass/fail:

```python
measure("thermal_resistance", measure_rtheta())   # recorded, unchecked
```

Values show up in the parquet output for post-hoc analysis.

### `MissingLimitError` — why `verify` won't fall through to "unchecked"

`verify` is judgment-bearing — calling it with no resolvable limit raises `MissingLimitError` rather than silently recording the value. The error lists the ways to supply one: pass `limit=`, configure a limit through `@pytest.mark.testerkit_limits` / sidecar / profile / part spec, or set `verify_requires_limit: false` on the active profile.

If you genuinely want to record without judging, use `measure(name, value)` instead — it records the value with `outcome = DONE` and never raises on missing limits. The two methods divide cleanly: `verify` if a pass/fail decision belongs on the row, `measure` if not.

## Best practices

1. **Prefer `verify(name, v)`** when a part spec exists — limits, UUT pin, and `spec_ref` all flow automatically
2. **Use `characteristic:`** to delegate to part-spec characteristics instead of duplicating values
3. **Keep operator-tuned values in a sidecar `limits:` field** so non-developers can edit them
4. **Match names** — the first argument to `verify` / `measure` must match the limit key
5. **Never hardcode** — no `assert 3.0 <= v <= 3.6` in test bodies; use `limits` (sidecar / profile) or `@pytest.mark.testerkit_limits` (inline) or the part spec


## See also

**Related quadrants:**

- [Concepts → Execution](../../concepts/execution/index.md) — concepts entry point for this category
- [Reference](../../reference/index.md) — reference entry point for this category
- [Integration](../../integration/index.md) — integration entry point for this category
- [Tutorial](../../tutorial/index.md) — tutorial entry point for this category
