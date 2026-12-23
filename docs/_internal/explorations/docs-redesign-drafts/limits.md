# Limits

A limit says which readings pass. You write it once, and TesterKit judges every reading against it and saves it with the reading, so an old result still shows what it was judged by.

This page is for whoever decides what's good enough. If you don't know that yet, record the value with `measure` and choose a limit when you have some readings. [A limit you don't have yet](../fundamentals/where-a-limit-comes-from.md#a-limit-you-dont-have-yet) explains why that beats a guess, and [Record a value](record-a-value.md) shows how.

> **Draft note, remove before publishing.** Checked on main `87c5dabd` (0.7.2), run 2026-12-23. Outputs are trimmed to the lines that matter.

## Give a lowest and a highest value

```python
# tests/test_rail.py
def test_rail(powered, dmm, verify):
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

```text
E   testerkit.execution.verify.LimitFailure: v_rail = 3.05 V fails limit 3.2 ≤ v_rail ≤ 3.4 V
```

A reading exactly on the limit passes: 3.4 V is good here.

## Keep limits out of the code

People who don't write Python need to read and change limits. Put them in the [sequence](sequences.md), under the name the test gives to `verify`:

```yaml
# sequences/power_board.yaml
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
  ripple: {high: 50, unit: mV}

steps:
  - name: rail
    test: tests/test_rail.py::test_rail
  - name: ripple
    test: tests/test_rail.py::test_ripple
```

```python
    verify("v_rail", dmm.measure_dc_voltage())
```

> **Take the limit out of the test when you move it.** A limit written inside `verify` beats every file, and nothing tells you.

## Choose how to say it

| You want | Write |
|---|---|
| Between two values | `{low: 3.2, high: 3.4, unit: V}` |
| Not above | `{high: 50, unit: mV}` |
| Not below | `{low: 100, unit: Mohm}` |
| A value, give or take a percentage | `{nominal: 2.5, tolerance_pct: 1, unit: V}` |
| A value, give or take an amount | `{nominal: 3.3, tolerance_abs: 0.1, unit: V}` |
| Exactly this value, such as a count | `{nominal: 4, comparator: EQ}` |

TesterKit works out the edges and saves them. After a run, look at the limit it really used:

```text
  led_count: 4 [passed]  limit == 4
  v_rail: 3.4 V [passed]  limit 3.2 to 3.4
  v_ref: 2.51 V [passed]  limit 2.475 to 2.525
  ripple: 61 mV [failed]  limit <= 50
```

The two tolerance forms work in a sequence, a [profile](profiles.md) and a [marker](../reference/pytest/markers.md), not inside `verify`.

A `comparator` is only needed for something unusual, such as a limit whose edge fails. The [reference](../reference/data/models.md#comparator) lists them.

**[`nominal` alone is no limit](../fundamentals/where-a-limit-comes-from.md#nominal-alone-is-not-a-limit).** Inside `verify`, `limit={"nominal": 3.3, "unit": "V"}` passes every reading:

```text
  v_rail: 9.9 V [passed]
```

In a file it means exactly 3.3, so a good 3.31 V fails. Always add a tolerance, or write `low` and `high`.

**Don't use `EQ` for a voltage.** A meter almost never returns exactly 3.3.

## Use another limit for one step or one customer

A limit can be written in several places. For each name, a step's limit wins over one at the top of the sequence, and a [profile](profiles.md) wins over both.

```yaml
# profiles/customer_a.yaml
description: Tighter rail for customer A
sequence: power_board
steps:
  rail:
    limits:
      v_rail: {low: 3.25, high: 3.35, unit: V}
```

**Write the whole limit again, not only the part that changes.** A limit replaces the weaker one whole. With `v_rail: {low: 3.25, unit: V}` there is no high limit left, and 3.9 V passes.

To stop judging a reading and only record it, write `v_rail: null`. [Where a setting comes from](../fundamentals/where-a-setting-comes-from.md#combined-or-replaced) has the full order.

## Allow for the meter's error

Near a limit, [the meter's error can pass a bad board](../fundamentals/how-far-to-trust-a-result.md#the-meter-can-be-wrong-both-ways). A **guardband** pulls the limit in and makes that less likely:

```yaml
  v_rail: {low: 3.2, high: 3.4, unit: V, guardband_pct: 10}
```

The width is 0.2 V. 10% of it is 0.02 V, half at each end, so readings are judged from 3.21 to 3.39 V.

[The better the meter, the less you need](../fundamentals/how-far-to-trust-a-result.md#is-the-meter-good-enough-for-this-limit), so you set it for each limit, not for a whole phase.

**On a limit with only one side, it does nothing unless you add a comparator,** and nothing tells you. `{high: 50, guardband_pct: 10}` still passes 48. With `comparator: LE` it's judged at 45.

## Check before you run

```bash
testerkit validate
```

It finds a wrong key, an unknown unit, or two ways to say the same limit:

```text
'min' is not a limit key. Did you mean 'low'?
```

It doesn't know which names your tests use. If you write `v_rial`, it says `OK`.

## Good to know

- **The unit is a label. Nothing is converted.** If the limit is 50 mV and the driver returns 0.06 for 60 mV, the reading passes. Make sure both use the same unit.
- **`low` above `high` isn't found by `validate`.** Nothing can pass such a limit, so a good board shows it at once.
- **A missed limit doesn't stop a sequence.** The other steps still run. [Change that](order-dependencies-and-stopping.md).

If the limit depends on temperature, load or input voltage, see [Limits that change with conditions](limits-that-change-with-conditions.md). To take limits from the product's spec, see [Limits from a part spec](limits-from-a-part-spec.md).

## Open

- OPEN: Should a guardband on a one-sided limit work without a comparator, or be refused? (docs-plan.md, question 3; issue 3)
- OPEN: Should a name under `limits:` that no test uses be an error? (docs-plan.md, question 4; issue 49)
- OPEN: Should a limit inside `verify` that hides one in a file give a warning? (docs-plan.md, question 5; issue 50)
- WAITS: the limits rule (Y230). A number with only `nominal` will be an error, in a file and inside `verify`. The paragraph about it then says so, and the output goes.
- WAITS: Limits from a part spec. Nobody has written that page yet.
