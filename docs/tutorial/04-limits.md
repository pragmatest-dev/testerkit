# Step 4: Add Limits

**Goal:** Decide pass/fail for a measurement.

The scaffold's test from step 1 decides pass/fail because a **limit** is attached to it with the `testerkit_limits` marker. This step covers the limit shape and the two ways to attach a limit from code: inline on the call with `limit=`, or via the `testerkit_limits` marker on the test function. Both end up as the same limit.

## The limit shape

A limit is a plain dict — the same flat shape inline or on a marker:

```python
limit = {
    "low": 3.135,    # Minimum acceptable value
    "high": 3.465,   # Maximum acceptable value
    "nominal": 3.3,  # Expected value (optional)
    "unit": "V",     # Unit of measure (required)
}
```

Both `verify(name, value, limit=...)` and `measure(name, value, limit=...)` accept this dict directly. It's validated against the [`Limit`](../reference/data/models.md#model-limit) model. If you'd rather construct it explicitly — for IDE type-checking or a shared constant — `Limit` is re-exported from the top-level package:

```python
from testerkit import Limit

V_RAIL = Limit(low=3.135, high=3.465, unit="V")
```

The dict form is what tutorials and examples use; reach for `Limit(...)` when you want the model object.

## How a measurement is checked

`verify(...)` records a [`Measurement`](../reference/data/models.md#model-measurement) row with the value, units, and limit, compares the value to the limit, and raises on FAIL. `measure(...)` records the same row but never compares: its outcome is always `done`, even when you pass a `limit=` (the limit is stored on the row, not checked). Each row carries an `Outcome`:

| Outcome | String value | Meaning |
|---------|--------------|---------|
| `Outcome.PASSED` | `"passed"` | Value within limits |
| `Outcome.FAILED` | `"failed"` | Value outside limits |
| `Outcome.SKIPPED` | `"skipped"` | Test was skipped |
| `Outcome.ERRORED` | `"errored"` | Test encountered an error |
| `Outcome.TERMINATED` | `"terminated"` | Operator stopped the run and cleanup ran (fixtures torn down, safe state reached) |
| `Outcome.ABORTED` | `"aborted"` | Run ended without cleanup — the rig may not be in a known state; check it by hand |
| `Outcome.DONE` | `"done"` | Recorded by `measure` (limit or not), or container with no measurements |

A parent step takes the **worst** outcome of its children, ranked `skipped < done < passed < failed < errored < terminated < aborted` (so a parent with one skipped child and one passing child still resolves to `passed`).

## Inline limit on the call

The simplest form — pass `limit=` directly to `verify` or `measure`:

```python
def test_output_voltage(dmm, verify):
    verify(
        "output_voltage",
        dmm.measure_dc_voltage(),
        limit={"low": 3.135, "high": 3.465, "unit": "V"},
    )
```

Inline limits are fine for one-off tests. They clutter the test body when limits get long or vary per test.

## Limit via marker

`testerkit_limits` pulls the limit out of the body and pins it at the top of the test:

```python
import pytest

@pytest.mark.testerkit_limits(
    output_voltage={"low": 3.135, "high": 3.465, "unit": "V"},
)
def test_output_voltage(dmm, verify):
    verify("output_voltage", dmm.measure_dc_voltage())
```

The marker accepts one keyword per measurement name. `verify("output_voltage", ...)` resolves the limit from the marker without an explicit `limit=`. You can apply `@pytest.mark.testerkit_limits` at function, class, or module level — class scope applies to every method on the class.

## Comparators

By default, limits use `GELE` (greater-or-equal to low, less-or-equal to high): `low <= value <= high`. Other comparators are available when the test needs a different shape:

```python
# Upper limit only
limit = {"high": 1.0, "unit": "A", "comparator": "LE"}      # value <= 1.0

# Lower limit only
limit = {"low": 0.0, "unit": "V", "comparator": "GE"}       # value >= 0.0

# Must equal nominal
limit = {"nominal": 5.0, "unit": "V", "comparator": "EQ"}
```

Full list:

| Comparator | Pass condition |
|------------|----------------|
| `GELE` | `low <= value <= high` (default) |
| `GELT` | `low <= value < high` |
| `GTLE` | `low < value <= high` |
| `GTLT` | `low < value < high` |
| `EQ` | `value == nominal` |
| `NE` | `value != nominal` |
| `GE` | `value >= low` |
| `GT` | `value > low` |
| `LE` | `value <= high` |
| `LT` | `value < high` |

## Recording without judging

`measure` records a value without comparing it to a limit. The row carries `Outcome.DONE` whether or not you pass `limit=`:

```python
def test_voltage(dmm, measure):
    measure("output_voltage", dmm.measure_dc_voltage())
```

`verify` expects a limit: calling it with none (no inline `limit=`, no marker, no sequence or profile limit, no part spec) ends the step `ERRORED`, with a message naming the measurement and how to fix it. That includes a plain `pytest` run, which counts as the `development` phase (by default; `phases:` in `testerkit.yaml` can change a phase's requirements). Only a phase that does not require a limit, such as the built-in `characterization`, records the value unjudged instead. A test that should only record a value uses `measure`. The [limits guide](../how-to/execution/limits.md#verify-with-no-limit--the-phase-decides) covers which phases do what.

## Next

For limits that differ by temperature or load, see [condition-indexed bands](../how-to/execution/limits.md#condition-indexed-bands). [Test limits](../how-to/execution/limits.md) lists every place a limit can come from.

## What you learned

- The limit dict — `low`, `high`, `nominal`, `unit`, `comparator`
- Inline limits via `verify(..., limit={...})` or `measure(..., limit={...})`
- The `testerkit_limits` marker for attaching limits at class or function level
- The `Outcome` ladder and what each value means
- The `Comparator` enum for non-`GELE` checks
- Recording without judging via `measure`, which always records `done`, or a phase whose requirements do not include a limit

## Continue

[Step 5](05-configuration.md) covers test configuration in YAML. It is optional: a project whose limits live in markers can stop here.

← [Step 3: pytest-native tests](03-fixtures.md)  |  [Step 5: Test Configuration →](05-configuration.md)
