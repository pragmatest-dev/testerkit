# Tolerances

A tolerance is how far a reading may be from a nominal value, such as 3.3 V ± 2 %. It is a way to write a [limit](limits.md).

TesterKit works out the ends from the nominal value and the tolerance. When you change either one, both ends follow. If your specification gives the ends themselves, write `low` and `high` instead.

## Nominal

`nominal` is the value the reading should have. In a [sequence](../sequences/sequences.md):

```yaml
# sequences/rail.yaml
steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      v_rail: {nominal: 3.3, tolerance_pct: 2, unit: V}
```

`v_rail` is the name under which the test measures the rail. A reading of 3.31 V passes:

```text
Measurements:
  v_rail: 3.31 V [passed]  limit 3.234 to 3.366
```

You can write a tolerance in a sequence, a [profile](../profiles/profiles.md) or the marker `testerkit_limits` on the test. **A `verify` call takes no tolerance.** `limit={"nominal": 3.3, "tolerance_pct": 2}` in the call stops the test with `Extra inputs are not permitted`.

Without `nominal`, the tolerance applies to the [part's](../parts/parts.md) value for the characteristic you name with `characteristic`. See [Spec limits](spec-limits.md). `{tolerance_pct: 2}` with neither makes the step errored. [`testerkit validate`](../configuration/validation.md) and the [sequence editor](../operator-ui/sequence-editor-limits.md) warn about it before a run, for a limit in a sequence, when the project has a part and the test's code shows no way to set a characteristic. **If the project has no part, the reading isn't judged:** `verify` acts as if there were no limit.

## Percent tolerance

`tolerance_pct` is a percentage of the nominal value, to each side. 2 % of 3.3 V is 0.066 V, so the limit is 3.234 to 3.366 V. For a negative nominal value the percentage is of its size: -12 V ± 5 % is -12.6 to -11.4 V.

Write the number without a percent sign. For a nominal value of 0, every percentage gives 0, so only a reading of 0 passes. Use an absolute tolerance there.

## Absolute tolerance

`tolerance_abs` is a distance to each side, in the unit of the limit:

```yaml
# sequences/rail.yaml (under limits:)
v_rail: {nominal: 3.3, tolerance_abs: 0.05, unit: V}
```

This is 3.25 to 3.35 V. For 50 mV, write `0.05` in a limit in volts.

State one of the two, and give a number of 0 or more. A negative tolerance, or both at once, is [refused](limits.md#refused-limits).

## Computed limit

The calculated ends are judged like `low` and `high`, and a failure shows them:

```text
v_rail = 3.41 V fails limit 3.234 ≤ v_rail ≤ 3.366 V
```

**A reading exactly at a calculated end can fail.** The end is a decimal calculation in the computer's number format, which rounds. Here the upper end is 3.3659999999999997, shown as 3.366, so a reading of 3.366 V fails. If a reading at the end must pass, write `low: 3.234` and `high: 3.366`.

With a one-sided [comparator](comparators.md), only the matching end is checked. `{nominal: 3.3, tolerance_pct: 2, comparator: LE}` accepts everything up to the upper end.

A tolerance next to `low` or `high` is an error:

```text
`low` / `high` and `tolerance_pct` / `tolerance_abs` are two ways to write the same window; an entry states one
```

## Related pages

- [Guardbands](guardbands.md): tighten the limit to allow for measurement error.
- [Spec limits](spec-limits.md): take the nominal value from the part.
- [Limits](limits.md): the other forms of a limit.
