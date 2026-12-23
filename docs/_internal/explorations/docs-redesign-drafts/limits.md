# Limits

A limit says which readings pass. You write it once, and TesterKit judges every reading against it and saves it with the reading, so an old result still shows what it was judged by.

This page is for whoever decides what's good enough. If you don't know that yet, record the value with `measure` and choose a limit when you have some readings. See [Record a value](record-a-value.md).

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

> **Take the limit out of the test when you move it.** A limit inside `verify` always wins, and nothing tells you that the one in the file isn't used.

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

The two tolerance forms work in a sequence, a [profile](profiles.md) and a [marker](../../reference/pytest/markers.md), not inside `verify`.

A `comparator` is only needed for something unusual, such as a limit whose edge fails. The [reference](../../reference/data/models.md#comparator) lists them.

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

**Write the whole limit again, not only the part that changes.** The new one replaces the old one completely. With `v_rail: {low: 3.25, unit: V}` there is no high limit left, and 3.9 V passes.

To stop judging a reading and only record it, write `v_rail: null`. [Where a setting comes from](../fundamentals/where-a-setting-comes-from.md) has the full order.

## Allow for the meter's error

A meter that reads 3.39 V may be looking at 3.41 V. A **guardband** pulls the limit in, so that a reading near the edge fails and not the customer's board:

```yaml
  v_rail: {low: 3.2, high: 3.4, unit: V, guardband_pct: 10}
```

The width is 0.2 V. 10% of it is 0.02 V, half at each end, so readings are judged from 3.21 to 3.39 V.

Choose it from how well this reading is measured: a good meter needs little. That's why you set it for each limit, and why there is no guardband for a whole phase.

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
- **`{nominal: 3.3}` alone isn't a tolerance.** Add `tolerance_pct` or `tolerance_abs`.
- **`low` above `high` isn't found by `validate`.** Nothing can pass such a limit, so a good board shows it at once.
- **A missed limit doesn't stop a sequence.** The other steps still run. [Change that](order-dependencies-and-stopping.md).

If the limit depends on temperature, load or input voltage, see [Limits that change with conditions](limits-that-change-with-conditions.md). To take limits from the product's spec, see [Limits from a part spec](limits-from-a-part-spec.md).

## Open

- OPEN: Should a guardband on a one-sided limit work without a comparator, or be refused? (docs-plan.md, question 3; issue 3)
- OPEN: Should a name under `limits:` that no test uses be an error? (docs-plan.md, question 4; issue 49)
- OPEN: Should a limit inside `verify` that hides one in a file give a warning? (docs-plan.md, question 5; issue 50)
- WAITS: the limits rule (Y230). `nominal` alone will be an error. Today it means "exactly equal" in a file, and passes every reading inside `verify`.
- WAITS: the pages for bands and for part specs. Both links are to pages nobody has written yet.
