# Measurements

A measurement is a number saved under a name, with its outcome and, when given, its unit and limit. This test, from the [`02-verify` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/02-verify), makes one:

```python
# tests/test_rail.py (excerpt)
V_RAIL = {"low": 3.2, "high": 3.4, "unit": "V"}


def test_rail_within_spec(verify, psu, dmm) -> None:
    """Source 5 V into the rail input and log the output voltage."""
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
```

[pytest](https://docs.pytest.org/en/stable/), a testing library, runs the test. `psu` and `dmm` are the power supply and the multimeter, which the example defines in `conftest.py`, pytest's file for shared definitions. Both are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. `V_RAIL` is the limit. `verify` is an [argument](tests.md#arguments) that TesterKit provides. The tests here leave the supply on; [Write a test](write-a-test.md) shows a safe end.

With Python's `assert` alone, the test can fail but no measurement is saved. `verify` saves the value and fails the test if it is outside the limit. `assert` fits a check without a number, such as a firmware version.

## Measurement

TesterKit's `show` command prints the measurement with its outcome in square brackets:

```text
Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
```

With the mock multimeter set to 3.12 V:

```text
Measurements:
  v_rail: 3.12 V [failed]  limit 3.2 to 3.4
```

pytest shows the reason:

```text
E       testerkit.execution.verify.LimitFailure: v_rail = 3.12 V fails limit 3.2 ≤ v_rail ≤ 3.4 V
```

## verify

The [limit](../limits/limits.md) can be in the call, as here, or elsewhere, such as in a [sequence](../sequences/sequences.md), the YAML file that lists what to run.

- **Inside the limit:** the measurement is saved as passed, and the test goes on.
- **Outside the limit:** it is saved as failed, and the test stops at that line.
- **No limit found:** the [phase](../profiles/phases.md) decides. This is the stage of testing the product is in, such as validation. In `development`, the default, a number is saved as done, with a warning. In any other phase, the test stops with an error and the reading is not saved. Each phase has a [setting](../profiles/policies.md) that chooses between these results, so the same test code works before a phase has limits.

A [sweep](sweeps.md) runs a test under several conditions, such as three input voltages. When the test itself loops over them with TesterKit's `vectors` fixture, by default a reading outside the limit fails the test only after the remaining conditions have run.

## measure

`measure`, also from TesterKit, saves a number without judging it. A second test beside the first, with the same `psu`, records the input current:

```python
# tests/test_current.py
def test_input_current(psu, measure) -> None:
    """Record the input current without judging it."""
    psu.set_voltage(5.0)
    psu.enable_output()
    measure("input_current", psu.measure_current(), unit="A")
```

```text
Measurements:
  input_current: 0.042 A [done]
```

`measure` compares nothing, even with a limit from the call or a sequence. The measurement is saved as done, whatever the value, and so is a test that judges nothing else. The limit is saved with it for reference, and `testerkit show` marks it `(not judged)`.

## In a fixture

A [pytest fixture](https://docs.pytest.org/en/stable/explanation/fixtures.html) isn't a test, so it can't take a measurement. `measure` or `verify` while a fixture is set up or torn down is an error, nothing is saved for it, and the test is errored. That covers every scope, and `setup_method` and `setUpClass`, which pytest runs as fixtures. Take the reading in the test:

```python
@pytest.fixture
def powered(psu):
    psu.set_voltage(5.0)
    psu.enable_output()
    yield
    psu.disable_output()


def test_idle_current(powered, psu, verify) -> None:
    verify("i_idle", psu.measure_current(), limit={"high": 0.05, "unit": "A"})
```

A fixture can also hand the test a function that measures, for the test to call.

## Saved fields

A measurement has these fields:

- **Name** and **value.**
- **Unit,** from the limit or from `unit=` in the call, otherwise empty.
- **Outcome:** passed or failed after a comparison, done when none was asked for (`measure`, or no limit), errored for an empty reading in `verify` or a limit that can't be worked out.
- **Limit,** when there is one: its low and high ends, nominal value and [comparator](../limits/comparators.md), the rule for comparing. Changing the limit later doesn't change saved measurements.
- **Time.**
- **Origin,** when your project describes it: the product's [characteristic](../parts/characteristics.md), such as output voltage, the pin, and the instrument and channel.

[Inputs and outputs](inputs-and-outputs.md) covers conditions, such as the input voltage.

## Names

A sequence lists limits by measurement name. After a rename, `verify` no longer finds a limit listed under the old name; a limit in the call still applies. TesterKit also groups results by name, so new results are [grouped apart](../analysis/comparable-results.md) from the old ones.

A test can save a name once, or once for each set of conditions in a sweep or each [connection](../fixtures/connections.md), an instrument wired to a pin, that it loops over. In a plain `for` loop, the second use of the name stops the test with an error, and that reading is not saved.

## Empty readings

Some readings carry no usable number:

- **`None`:** the code that reads the instrument returned no value. `verify` saves an empty measurement as errored, unless a required limit is missing, and stops the test.
- **`NaN`,** "not a number", fails every limit. It means no valid result, such as the rise time of a rail that never rose.
- **`9.91E37`,** which many instruments send for "not a number", is compared like any number, so it passes a limit with only a low end. Give the limit a high end too, such as `{low: 3, high: 5}`, or turn the value into `NaN` where you read the instrument.

`measure` saves each of these as done.

## Related pages

- [Record a value](record-a-value.md): choose the right function.
- [Limits](../limits/limits.md): how a limit is written and where.
- [Data model](../data/data-model.md): how saved results are organised.
- [Recording functions](../reference/python-verbs.md): every argument of `verify` and `measure`.
