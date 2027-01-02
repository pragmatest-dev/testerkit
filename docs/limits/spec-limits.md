# Spec limits

A spec limit is a [limit](limits.md) that takes its value from the [part](../parts/parts.md), which describes your product. For example, the part says that a rail is 3.3 V, and the limit adds ± 2 %.

The value then stands in one place. When it changes in the part, each limit linked to it follows. Without the link, every step that measures the rail needs its own copy of 3.3 V. If your project has no part file, write the numbers in the limit instead.

## Linked limit

A [characteristic](../parts/characteristics.md) is one specified property of the part. The [`05-part-spec` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/05-part-spec) has one named `rail_3v3`:

```yaml
# parts/buck_3v3.yaml (under characteristics:)
rail_3v3:
  function: dc_voltage
  direction: output
  unit: V
  pin: TP_VOUT
  bands:
    - nominal: 3.3
```

A step of the [sequence](../sequences/sequences.md) links its limit to it:

```yaml
# sequences/rail.yaml
steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      rail_3v3: {tolerance_pct: 2}
```

- `rail_3v3` is the name under which the test measures the rail. It is also the name of the entry in the part, so the limit is about that characteristic.
- `tolerance_pct` is the [tolerance](tolerances.md) around the part's value.

**Name a measurement after its characteristic.** Where one characteristic is measured more than once, such as with and without a load, give each measurement its own name and name the characteristic in its limit: `v_no_load: {characteristic: rail_3v3, tolerance_pct: 2}`.

You can write the link in a sequence, a [profile](../profiles/profiles.md) or the marker `testerkit_limits` on the test. **In a `verify` call, `characteristic` is only a label.** `limit={"characteristic": "rail_3v3"}` there has nothing to compare with, which is [an error](limits.md#limit-forms).

## Computed limit

TesterKit works out the limit when the reading is judged:

```text
Measurements:
  rail_3v3: 3.31 V [passed]  limit 3.234 to 3.366
```

With `nominal: 3.35` in the part, the same step has the limit 3.283 to 3.417 V. The unit also comes from the part. A `unit` in the limit says what its `tolerance_abs` or `guardband_abs` is in, and must differ from the part's only in the prefix. Beside `characteristic` alone, or with only `tolerance_pct`, it is refused.

What the limit states decides which values of the band are used:

| Limit | Accepts |
|---|---|
| `characteristic` with a tolerance | the part's `nominal` ± the tolerance |
| `characteristic` alone | the part's `low` and `high`, or its `nominal` ± its `accuracy` |
| `characteristic` with `low` or `high` | what `low` and `high` say; the part's values aren't used |
| `characteristic` with `nominal` and a tolerance | `nominal` ± the tolerance; the part's values aren't used |

A [band](../parts/characteristics.md#bands) states `low` and `high`, or `nominal` with `accuracy`. With `{nominal: 3.3, accuracy: {absolute: 0.05}}` or `{low: 3.25, high: 3.35}` in the part, `characteristic` alone accepts 3.25 to 3.35 V. For a percentage of the nominal value, write `{pct_reading: 2}`.

**With `characteristic` alone, a band with only `typical`, or with `nominal` and no `accuracy`, judges nothing.** The reading is treated as one with [no limit](limits.md#unjudged-readings).

With `low`, `high` or `nominal`, the unit still comes from the part, unless the limit states one.

A [band of a limit](bands.md) does not take the `characteristic` beside `bands`. Name it in each band that uses the part.

A reading with the same name as a characteristic, such as `verify("rail_3v3", ...)`, gets the limit of the second row when no other place has a limit for it.

## Saved link

The measurement is saved with the calculated ends and with `characteristic`, so you can find the readings that belong to one line of the specification.

It also has `spec_ref`, a text that says where the limit comes from. A failure prints it, here with `tolerance_pct: 0.1`:

```text
rail_3v3 = 3.31 V fails limit 3.2967 ≤ rail_3v3 ≤ 3.3033 V
  spec: rail_3v3
```

- For a characteristic with a tolerance, `spec_ref` is the characteristic's name. A `spec_ref` you write in that limit isn't used.
- For a characteristic alone, it is the `datasheet_ref` you write in the characteristic, such as `DS-001 table 4`, or `spec` if there is none, followed by the test's conditions if it has any. A `spec_ref` in the limit isn't used here either.
- For a limit with its own numbers, it is what you write: `{low: 3.2, high: 3.4, unit: V, spec_ref: DS-001 table 4}`.

## One-sided checks

With a one-sided [comparator](comparators.md), the limit uses the matching end:

| Limit | Accepts |
|---|---|
| `{characteristic: rail_3v3, tolerance_pct: 2, comparator: LE}` | up to 3.366 V |
| `{characteristic: rail_3v3, tolerance_pct: 2, comparator: GE}` | from 3.234 V |

Without a tolerance, `LE` uses the band's `high` and `GE` its `low`. The step is errored when the band states one end and not the one the comparator needs, and when it states only `nominal` and the comparator is `LE`, `LT`, `GE`, `GT`, `EQ` or `NE`.

For a sequence step with a known part, `testerkit validate`, the sequence editor and the start of a run check the comparator at the planned conditions. For example, a step with `comparator: GE` can run at 25 °C if the band there gives a minimum. A band with only a maximum at 55 °C matters only if the step also runs there.

## Fixture requirement

A [fixture](../fixtures/fixtures.md) file describes how the part's pins are wired to the instruments. **A spec limit doesn't need one.** The example has none, and its readings are saved without a pin.

A fixture that wires the characteristic's pin changes nothing for a test that only calls `verify`. To save the pin with the reading, [loop over the connections](../fixtures/use-connections.md) or name the connection with `connection=`.

## Related pages

- [Derive limits from a part](derive-limits.md): link the limits of a step.
- [Policies](../profiles/policies.md#spec-traceability): require that every reading names a characteristic.
- [Comparable results](../analysis/comparable-results.md): which readings count as the same measurement.
