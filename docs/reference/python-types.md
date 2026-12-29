# Types

The types and helper functions you import from `testerkit`.

```python
# scripts/types_example.py
from testerkit import Limit, Mock, Outcome, Waveform, XYData, linear, logarithmic, repeat


class DMM:
    """Stands for your own driver class."""

    def measure_dc_voltage(self) -> float:
        raise NotImplementedError


limit = Limit(low=3.2, high=3.4, unit="V")
print(3.31 in limit, 3.5 in limit)

wave = Waveform(dt=0.001, Y=[0.0, 1.9, 3.3])
print(wave.num_samples, wave.duration)

curve = XYData(x=[0.1, 0.5], y=[3.31, 3.28], x_unit="A", y_unit="V")
print(curve.x_unit, curve.y)

print(Outcome.PASSED == "passed")

dmm = Mock(DMM, measure_dc_voltage=3.31)
print(dmm.measure_dc_voltage(), isinstance(dmm, DMM))

print(linear(start=4.5, stop=5.5, count=3))
print(linear(start=0, stop=10, step=5))
print(logarithmic(start=10, stop=1000, count=3))
print(repeat(value=5.0, count=3))
```

It uses no instrument and prints:

```text
True False
3 0.003
A [3.31, 3.28]
True
3.31 True
[4.5, 5.0, 5.5]
[0, 5, 10]
[10.0, 100.0, 1000.0]
[5.0, 5.0, 5.0]
```

## Limit

`Limit(low=None, high=None, nominal=None, unit="", characteristic=None, spec_ref=None, comparator="GELE")`

A [limit](../limits/limits.md) for `verify`. It takes keywords only, as `Waveform` and `XYData` do.

| Field | Meaning |
|---|---|
| `low`, `high` | the ends |
| `nominal` | the expected value; `EQ` and `NE` compare with it |
| `unit` | the unit |
| `characteristic` | the id of the part's characteristic it comes from |
| `spec_ref` | the place in the specification, as text |
| `comparator` | the rule for comparing, by default both ends included. See [Comparators](../limits/comparators.md) |

`value in limit` is `True` when a number is within the limit. For anything that is not a number, and for `NaN`, it is `False`.

An unknown field, an unknown comparator or an end the comparator doesn't use raises `ValidationError`:

```text
comparator LE uses only 'high'; 'low' is not allowed.
  Fix: write {high: 5, comparator: LE}, or use GT/GE for a lower bound.
```

A `low` above `high` is accepted, and then no value is within the limit. **`nominal` alone accepts every value,** unless `comparator` is `EQ` or `NE`. `verify` [refuses such a limit](../limits/limits.md#limit-forms).

## Waveform

`Waveform(dt, Y, t0=None, unit=None, attributes={})`

Samples at equal time steps.

| Member | Meaning |
|---|---|
| `dt` | seconds between samples, required |
| `Y` | the samples, required |
| `t0` | the time of the first sample, with a time zone |
| `unit` | the unit of the samples. `attributes={"unit": ...}` sets it too, and two different units are refused |
| `attributes` | a dictionary of your own facts, such as the trigger level |
| `num_samples` | the number of samples |
| `duration` | `num_samples` times `dt`, in seconds |
| `time_axis()` | the time of each sample; without `t0` it raises `ValueError` |

See [Waveforms](../tests/waveforms.md).

## XYData

`XYData(x, y, x_unit=None, y_unit=None, x_name=None, y_name=None)`

Pairs of values, such as a current-voltage curve. `x` and `y` are lists of numbers and required. The units and names label the axes. `observe` saves it as a file. Lists of different lengths are not refused. An argument that `XYData` or `Waveform` doesn't know is refused.

## Outcome

The outcome of a measurement, step or run. Each equals its text: `Outcome.PASSED == "passed"`.

| Member | Text |
|---|---|
| `Outcome.PASSED` | `passed` |
| `Outcome.FAILED` | `failed` |
| `Outcome.ERRORED` | `errored` |
| `Outcome.SKIPPED` | `skipped` |
| `Outcome.DONE` | `done` |
| `Outcome.TERMINATED` | `terminated` |
| `Outcome.ABORTED` | `aborted` |

[Outcomes](../runs/outcomes.md) says what each means.

## Mock

`Mock(cls, **values)`

A mock: an object that takes the place of a driver and returns the values you gave it. `isinstance` accepts it as your driver class `cls`, and it opens no connection. The class's own `__init__` doesn't run, so attributes set there don't exist.

Each keyword names a method or property of the class. Its value decides the reply:

| Value | Reply |
|---|---|
| a number or text | that value, whatever the arguments |
| `{"MEAS:VOLT?": "3.31"}` | looked up by the first argument; `None` if it isn't there |
| `{"nominal": 3.3, "sigma": 0.01}` | a random value around 3.3, new at each call |
| a function | what the function returns for the same arguments |

The dictionary forms work for methods only; a property returns the dictionary itself. A method without a keyword does nothing and returns `None`. A name the class doesn't have raises `AttributeError`. A misspelled keyword is not an error.

In a project, the station file can hold these values instead. See [Mocks](../stations/mocks.md).

## Generators

They return a list of values for [`testerkit_sweeps`](pytest-markers.md#testerkit_sweeps). A sequence file has the same generators under the same names. They take keywords only.

### `linear`

`linear(*, start: float, stop: float, step: float | None = None, count: int | None = None) → list[float] | list[int]`

Values from `start` to `stop`, both included. Give either `count`, the number of values, or `step`, the distance between them. `step` is positive also when `stop` is below `start`.

```text
ConfigError: linear step 0.3 does not land on stop 1 (last value 0.9)
  Fix: use step 0.25, or count, or stop 0.9
```

### `logarithmic`

`logarithmic(*, start: float, stop: float, count: int) → list[float]`

`count` values from `start` to `stop`, both included, each the same factor above the one before. Both ends must be greater than 0.

### `repeat`

`repeat(*, value: T, count: int) → list[T]`

The same value `count` times.

## Related pages

- [Recording functions](python-verbs.md): where a `Limit`, `Waveform` or `XYData` goes.
- [Sweeps](../tests/sweeps.md): what the generators are for.
