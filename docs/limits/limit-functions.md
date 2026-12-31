# Limit functions

A limit function is a Python function that returns the limit for a reading, such as a ripple limit that rises by 0.5 mV for each degree.

[Bands](bands.md) give a fixed limit for each range of conditions. A limit that changes continuously would need a band for each value. When a few fixed limits are enough, use bands: they can be read in the file and are [checked before the run](vary-a-limit.md#coverage-check).

## Limit function

The function is in a Python file in the project's main folder, beside `conftest.py`:

```python
# limits.py
from testerkit import Limit


def ripple_limit(context) -> Limit:
    """Allow 40 mV at 25 degrees, and 0.5 mV more for each degree above."""
    temperature = context.inputs.get("temperature")
    return Limit(high=0.040 + 0.0005 * (temperature - 25), unit="Vpp")
```

The limit in the [sequence](../sequences/sequences.md) names it under `callable`, as file name, dot, function name:

```yaml
# sequences/ripple.yaml
steps:
  - name: ripple_over_temperature
    test: tests/test_ripple.py::test_ripple
    sweeps:
      - {temperature: [25, 85]}
    limits:
      ripple:
        callable: "limits.ripple_limit"
```

`ripple` is the name of the [measurement](../tests/measurements.md) that `tests/test_ripple.py` takes with `verify("ripple", ...)`. [Vary a limit](vary-a-limit.md#sequence-bands) shows the test and the classes that stand in for its instruments. Each reading is saved with the limit worked out for it:

```text
Measurements:
  ripple: 0.031 Vpp [passed]  limit <= 0.04  at temperature=25
  ripple: 0.062 Vpp [passed]  limit <= 0.07  at temperature=85
```

`callable` works on a step, at the top of a sequence, in a [profile](../profiles/profiles.md), in the marker on a test, and in a band. A limit in the `verify` call can't have it; there, call your function yourself.

pytest finds `limits.py` because it adds the folder of `conftest.py` to [Python's search path](https://docs.pytest.org/en/stable/explanation/pythonpath.html#import-modes).

## Signature

TesterKit calls the function for each reading, with one argument, the test's [context](../tests/context.md). `context.inputs.get("temperature")` returns a condition: a value of the [sweep](../tests/sweeps.md), a parameter, or a value the test recorded before with `context.configure`. For a name that has no value, it returns `None`. The example then raises an error, and the step is errored.

The function returns a `Limit`, with `low`, `high`, `nominal`, `comparator` and `unit` as in [Limits](limits.md).

- **State the whole limit in the function.** `low`, `high`, `nominal`, a tolerance, `comparator` or `characteristic` beside `callable` is refused before the first test, and by `testerkit validate`. A `unit` beside `callable` is refused too. With [bands](bands.md), this holds for each band and for the values outside them, except that a `unit` beside `bands` is allowed. It holds for what a function returns too: a returned limit without a unit is in it, and one in another prefix is converted to it.
- **A [guardband](guardbands.md) beside `callable` is applied** to the limit the function returns.
- **If the function returns `None`, there is no limit,** and the reading is [treated as unjudged](limits.md#unjudged-readings).

`testerkit validate` finds a misspelled function name, if [it can tell which file the module is](../configuration/validation.md):

```text
limit callable 'limits.riple_limit': module 'limits' has no function 'riple_limit'
```

A run finds it only at the reading. The step is errored, and the reading isn't saved. The same happens when the function itself raises an error. Unlike a [missing band](bands.md#no-matching-band), this loses the reading, so note it before you repeat the test.

## Python text

For a short formula, `callable` also takes the Python text itself, without a `limits.py`:

```yaml
# sequences/ripple.yaml (under limits:)
ripple:
  callable: "Limit(high=0.040 + 0.0005 * (temperature - 25), unit='Vpp')"
```

It gives the same limits as the function above. The conditions are available by name, and the context as `ctx`.

A function is the better choice when the formula needs more than one line, stands in several limits or needs a test of its own.

**The text runs as code.** Use it only in files you trust. A [launch request](../runs/launch-requests.md) that brings its own sequence or profile can't contain it, only the name of a function.

## Earlier readings

A limit can depend on what the test read before, such as a rail under load that may sit up to 0.1 V below its no-load voltage. The test records the first reading with `observe`:

```python
# tests/test_rail.py
def test_load_drop(verify, observe, dmm) -> None:
    observe("v_no_load", dmm.measure_dc_voltage())
    # switch your load on here
    verify("v_loaded", dmm.measure_dc_voltage())
```

The function reads it from the context:

```python
# limits.py
from testerkit import Limit


def load_drop_limit(context) -> Limit:
    """Allow the loaded rail up to 0.1 V below the no-load voltage."""
    no_load = context.outputs.get("v_no_load")
    return Limit(low=no_load - 0.1, high=no_load, unit="V")
```

```yaml
# sequences/rail.yaml
steps:
  - name: load_drop
    test: tests/test_rail.py::test_load_drop
    limits:
      v_loaded: {callable: "limits.load_drop_limit"}
```

With a no-load reading of 3.31 V, the saved limit is 3.21 to 3.31 V. A measured value is an [output](../tests/inputs-and-outputs.md), not an input, so it is read from `context.outputs`, not `context.inputs`.

Write it this way, not as a calculation in `limit=` of the `verify` call: a sequence or a profile can then change it like any other limit.

## Use cases

- **A limit calculated from a condition,** as above.
- **A limit that depends on an [earlier reading](#earlier-readings).** A band can't.

For a percentage around a fixed value, a [tolerance](tolerances.md) needs no code.

## Related pages

- [Limit fields](../reference/limit-fields.md): everything a limit can state.
- [Bands](bands.md): fixed limits for ranges of conditions.
