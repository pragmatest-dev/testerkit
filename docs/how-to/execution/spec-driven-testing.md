# Spec-Driven Testing

Derive test limits and [traceability](traceability.md) from the [part specification](../../concepts/configuration/parts.md). The `verify` fixture resolves the limit, UUT pin, and spec reference automatically from the active part (loaded from `parts/*.yaml`; the `part` fixture exposes that [`PartDefinition`](../../concepts/configuration/parts.md)) — you just call `verify(name, value)`.

> **Prerequisites.** A `parts/<id>.yaml` file with at least one characteristic (see [tutorial step 6](../../tutorial/06-specifications.md)). The part is chosen once per run: pass `--uut-part-number=<number>` (the file's `part_number:`, or its file name when it sets none; add `--uut-revision` when part files differ by revision), or leave it out when there is exactly one part file in `parts/`. The session header says which part was used and why. Limits also flow from [sequences](sequences.md), markers and profiles — this page focuses on the part-spec path.

## The workflow

1. Define the part YAML with typed characteristics, pins, and operating conditions
2. Run with `--uut-part-number=<number>` (or let the only part file be used)
3. Call `verify(name, value)` from the test body — everything else flows through

## Minimal example — unconditional characteristic

The simplest case: one band, no `when:` clauses. `verify("name", value)` picks up the limit straight from the part spec.

```yaml
# parts/power_board.yaml
name: "5V to 3.3V Converter"
pins:
  VOUT:
    designator: "J1.3"
    net: "VOUT_3V3"
characteristics:
  output_voltage:
    direction: output
    function: dc_voltage
    unit: V
    pins: [VOUT]
    datasheet_ref: "Section 7.2"
    bands:
      - value: 3.3
        accuracy: {pct_reading: 5}
```

```python
# tests/test_power.py
def test_output_voltage(dmm, verify):
    verify("output_voltage", dmm.measure_dc_voltage())
```

`verify` resolves the limit (3.3 V ± 5 % → 3.135..3.465), records the row, and raises `LimitFailure` on fail. The recorded fields:

- `uut_pin = "J1.3"` — copied from the pin's `designator:` field, not from the dict key (`VOUT`) you reference it by.
- `spec_ref = "Section 7.2"` — built from the characteristic's `datasheet_ref:`. When `datasheet_ref:` is absent, the literal string `"spec"` is used instead.
- `characteristic = "output_voltage"` — the dict key under `characteristics:`.

## Condition-indexed example — when accuracy varies with operating point

When a characteristic's bands have `when:` clauses (different accuracy bands per temperature / load / etc.), `verify("name", value)` picks the band whose `when:` holds for the test's active conditions (its `parametrize` or sweep values). When the measurement's name differs from the characteristic's, point it at the characteristic with `@pytest.mark.testerkit_limits` (or a sequence step's `limits:`) using `characteristic:` (see [Condition matching](#condition-matching)):

```yaml
# parts/power_board.yaml
characteristics:
  output_voltage:
    direction: output
    function: dc_voltage
    unit: V
    pins: [VOUT]
    datasheet_ref: "Section 7.2"
    bands:
      - when: {temperature: {low: 0, high: 50, comparator: GELT, unit: degC}, load: {low: 0.1, high: 0.5, unit: A}}
        value: 3.3
        accuracy: {pct_reading: 5}
      - when: {temperature: {low: 50, high: 85, unit: degC}, load: {low: 0.5, high: 1.0, unit: A}}
        value: 3.3
        accuracy: {pct_reading: 7}
```

```python
# tests/test_power.py
import pytest

@pytest.mark.testerkit_limits(output_voltage={"characteristic": "output_voltage"})
@pytest.mark.parametrize("temperature,load", [(25, 0.5), (85, 1.0)])
def test_output_voltage(temperature, load, dmm, verify, chamber, eload):
    chamber.set_temperature(temperature)
    eload.set_current(load)
    verify("output_voltage", dmm.measure_dc_voltage())
```

The parametrize cases are paired `(25, 0.5)` and `(85, 1.0)`, not crossed. A crossed `{25,85} × {0.5,1.0}` would produce `(25, 1.0)`, which matches no declared band, and the step stops with a `ConfigError` that names the characteristic and part, the conditions (`temperature=25, load=1`) and the `when:` clauses its bands apply at. Cover only the condition combinations your spec declares bands for.

`spec_ref` on the recorded row reflects the matched band's conditions in **alphabetical order by key**:

```text
spec_ref = "Section 7.2 @ load=0.5, temperature=25"
```

`"Section 7.2"` comes from the characteristic's `datasheet_ref:`; conditions are appended after `@`, alphabetized.

## Guardband

Apply a manufacturing-margin tightening with `guardband_pct:` on the limit (see [Test limits](limits.md)). In code that builds the limit itself, pass it to `get_limit`:

```python
from testerkit.parts.context import PartContext
spec = PartContext.from_file("parts/power_board.yaml")
limit = spec.get_limit("output_voltage", guardband_pct=10.0, temperature=25)
```

```text
spec:                                  3.3 V ± 5 %      → 3.135 .. 3.465
with 10 % guardband (tighten by 10 %):                  → 3.152 .. 3.449
```

## Map a test name to a spec characteristic

When a test reports a value under a different name than the spec, point the measurement at its spec characteristic with `characteristic:`:

```python
@pytest.mark.testerkit_limits(rail_3v3={"characteristic": "output_voltage"})
def test_output(context, dmm, measure):
    measure("rail_3v3", dmm.measure_dc_voltage())
```

Same effect in a [sequence](sequences.md):

```yaml
# sequences/power.yaml
limits:
  rail_3v3: {characteristic: output_voltage}
```

## Condition matching

When the limit is pointed at a characteristic through `@pytest.mark.testerkit_limits(<name>={"characteristic": "<char_id>"})` (or a sequence step's `limits:`), TesterKit reads your active sweep conditions and uses the band whose `when:` clauses all hold. Bands may overlap only when one lies wholly inside the other, and the innermost wins, so the order of the list does not matter. Drive different conditions by adding `parametrize` / `testerkit_sweeps` axes, not by passing condition kwargs to `verify`.

A bare `verify("output_voltage", value)` whose name is a characteristic of the part reads the same conditions. A test that sets no condition the bands need stops the step with a `ConfigError` naming the characteristic and the conditions it saw.

Every `when:` name in a characteristic's bands needs a value from a param, sweep or `parametrize` of the test, also the names of rows that do not apply, and also when a wider band without `when:` would have held. A test is therefore never judged against a wider limit because of a misspelled name. `PartContext.get_limit` refuses it too when you pass it conditions; with none, it returns the band that has no `when:`. TesterKit reports the name as early as it can tell:

- At load, and in `testerkit validate`, when a sequence step's own limit entry (in the step, in its test's `testerkit_limits` marker, or in a prompt step's `limit:`) reads the characteristic. A run also checks the entries its profile lays over a step. With several parts, `validate` fails only when none of the parts that have the characteristic fits, and prints `not judged:` for the others; a run checks against its own part.
- When the run starts, before anything runs, for a plain pytest test's own `testerkit_limits` entry.
- Otherwise when the measurement is taken, before the value is judged: a limit set at the top of the sequence, a marker on a class or module, or a `verify` that names the characteristic with no limit entry. The reading is recorded as errored and the step ends as errored.

## What ends up in the parquet row

Every `verify` records:

| Field            | Source                                                |
|------------------|-------------------------------------------------------|
| `measurement_name` | the `name` arg                                      |
| `measurement_value` | the `value` arg                                    |
| `limit_low` / `limit_high` / `limit_nominal` / `measurement_unit` | spec characteristic + tolerance |
| `measurement_outcome` | `passed` / `failed` (lowercase enum value)        |
| `spec_ref`       | e.g. `"Section 7.2 @ load=0.5, temperature=25"` — see [Condition-indexed example](#condition-indexed-example--when-accuracy-varies-with-operating-point) |
| `uut_pin`        | the pin's `designator:` from the part YAML (e.g. `"J1.3"`) |
| `fixture_connection`  | from the active fixture YAML                          |
| `instrument_*`   | filled in automatically from the active instrument driver |

Your test body only names the measurement and supplies the reading. Pins, limits, spec references, and conditions all live in the part YAML — TesterKit fills the traceability fields in for you. Change a limit by editing the spec, not the test.

## When to reach for `verify` vs `measure`

| Scenario                                               | Use                                     |
|--------------------------------------------------------|-----------------------------------------|
| Measurement maps to a part-spec characteristic      | `verify("output_voltage", v)`       |
| Procedure-only measurement (no part characteristic) | `measure("startup_time", t, ...)` |
| Dynamic limit from conditions                          | a function-valued limit — see [Limits guide](limits.md) |
| No limits, data collection only                        | `measure(...)` with no limits    |

When none of the resolution sources — markers, sequence, profile, or part spec — produce a limit for the named measurement, the run's phase decides what `verify` does: in a phase that requires `verify_limit_configured` the step ends `ERRORED` and the message names the measurement, so a missing limit surfaces immediately; in a phase that does not require it (`development` by default) the value is recorded unjudged with a warning. See [`verify` with no limit](limits.md#verify-with-no-limit--the-phase-decides). Use `measure` when an unchecked row is what you want.

## See also

- [Limits guide](limits.md) — `characteristic:`, callables, resolution order
- [TesterKit fixtures](../../reference/pytest/fixtures.md) — all the plugin fixtures with signatures
- [Writing Tests](writing-tests.md) — end-to-end patterns
