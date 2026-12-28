# Set a limit

You give the 3.3 V rail of a board the limit 3.2 to 3.4 V: in the test, on the test, in a sequence and in a profile. You need a test that takes a reading with `verify`, as in [Measurements](../tests/measurements.md), and to know what a [limit](limits.md) is.

One place is enough. In the code, the limit is next to the reading. In a sequence or a profile, you can change it without an edit to the test.

The examples run on a [mock](../stations/mocks.md) power supply and multimeter, `psu` and `dmm`, defined in the example's `conftest.py`, pytest's file for shared definitions. A mock takes the place of a driver and returns preset values: here the rail always reads 3.31 V.

## Safe exit

**The examples' own tests leave the supply on.** Add this [fixture](../tests/write-a-test.md#safe-exit) to the `conftest.py` of each example you use. It sets a current limit, waits for the rail and switches the supply off, also when the test fails:

```python
# conftest.py (additions)
import time  # at the top, beside "import pytest"


@pytest.fixture
def powered_psu(psu):
    """Apply 5 V for one test, then switch the supply off."""
    try:
        psu.set_voltage(5.0)
        psu.set_current_limit(0.5)
        psu.enable_output()
        time.sleep(0.5)  # until your rail has settled
        yield psu
    finally:
        psu.disable_output()
```

Before you connect a real board, check that 5 V, 0.5 A and the wait suit it.

## Verify call

In a copy of the [`02-verify` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/02-verify), replace the test file. The limit is in the call:

```python
# tests/test_rail.py
V_RAIL = {"low": 3.2, "high": 3.4, "unit": "V"}


def test_rail_within_spec(verify, powered_psu, dmm) -> None:
    """Check the 3.3 V rail with 5 V at the input."""
    verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
```

Run `pytest`, copy the run's id from `testerkit runs`, and print the run with `testerkit show <run_id>`:

```text
Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
```

**The limit in the call is a default.** A sequence or a profile that sets a limit for `v_rail` replaces it whole, and `v_rail: null` there records the reading without judging it. The next tests have no `limit=`.

## Marker

A marker is a line above the test. In a copy of the [`03-inline-limits` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/03-inline-limits), replace the test file. `verify` finds the limit by the name `v_rail`:

```python
# tests/test_rail.py
import pytest


@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "unit": "V"})
def test_rail_within_spec(verify, powered_psu, dmm) -> None:
    """Check the 3.3 V rail with 5 V at the input."""
    verify("v_rail", dmm.measure_dc_voltage())
```

Run `pytest tests/test_rail.py`. `testerkit show` prints the same line as before.

## Sequence step

A [sequence](../sequences/sequences.md) lists the tests to run, each as a [step](../sequences/steps.md). In a copy of the [`04-sequence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence), replace the test file. Its tests state no limit:

```python
# tests/test_rail.py
def test_rail_within_spec(verify, powered_psu, dmm) -> None:
    """Check the 3.3 V rail with 5 V at the input."""
    verify("v_rail", dmm.measure_dc_voltage())


def test_no_load_voltage(verify, powered_psu, dmm) -> None:
    """Check the same rail without a load."""
    verify("v_rail", dmm.measure_dc_voltage())
```

Replace the sequence too. The limit is on the step:

```yaml
# sequences/rail.yaml
steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
```

Run it with `pytest --sequence rail`. The measurement again shows `limit 3.2 to 3.4`. If it shows no limit and `[done]`, compare the name in the file with the one in the `verify` call.

## Sequence default

When several steps measure the same rail, state the limit once at the top:

```yaml
# sequences/rail.yaml
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}

steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
  - name: no_load_voltage
    test: tests/test_rail.py::test_no_load_voltage
```

```text
Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
```

A step can still state its own `v_rail`, which replaces this one.

## Unused limit

**A limit on a step that no `verify` asked for gives a warning.** With `v_rial` for `v_rail` on the step `rail_within_spec`, the limit at the top applies, and `pytest` warns:

```text
sequences/rail.yaml: step rail_within_spec: the limit for 'v_rial' was not used.
  Measured: v_rail
```

The warning comes once for a step, after all its [vectors](../tests/sweep-a-condition.md), changes no outcome and is [saved with the run](../data/events.md#warnings). One `verify` of the name in any vector or retry is enough. A reading recorded with `measure` doesn't count.

A test that takes a measurement only sometimes, such as only above a certain temperature, gives the warning too in a run that didn't take it.

It covers the limits that a sequence or a profile states on a step. A limit at the top of the sequence, a limit on a marker and a `null` give none. Nor does a step that was skipped or stopped early, such as by a failed `verify`, or of which a vector didn't run in the same process.

## Profile

This [profile](../profiles/profiles.md) has a tighter limit for one step:

```yaml
# profiles/tight.yaml
sequence: rail   # sequences/rail.yaml
steps:
  rail_within_spec:
    limits:
      v_rail: {low: 3.25, high: 3.35, unit: V}
```

Run it with `pytest --test-profile tight`:

```text
Measurements:
  v_rail: 3.31 V [passed]  limit 3.25 to 3.35
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
```

State the whole limit: it replaces the sequence's, including the unit. The [`07-profiles` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/07-profiles) does this for development and production, with limits worked out from the [part](spec-limits.md).

## Related pages

- [Trace a limit](trace-a-limit.md): find the place a limit came from.
- [Setting precedence](../configuration/setting-precedence.md): which limit applies when several places have one.
- [Steps](../sequences/steps.md): what else a step can state.
- [Profiles](../profiles/profiles.md): what else a profile can change.
