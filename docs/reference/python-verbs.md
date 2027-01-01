# Recording functions

The functions that save something from a test: `verify`, `measure`, `observe` and `stream`. [Record a value](../tests/record-a-value.md) helps you choose.

Each exists in three forms that do the same: a [fixture](pytest-fixtures.md#recording) (`def test_rail(verify)`), an import (`from testerkit import verify`) and a method of [`context`](python-context.md#recording). The import works only while a test runs. Elsewhere it raises `RuntimeError`: "No active TesterKit context." `verify` and `measure`, in every form, are [refused in a fixture](../tests/measurements.md#in-a-fixture).

```python
# tests/test_recording.py
import time

import pytest

from testerkit import Limit, Waveform

V_RAIL = Limit(low=3.2, high=3.4, unit="V")


@pytest.fixture
def supply(psu):
    """Apply 5 V with a 0.5 A current limit, and switch off after the test."""
    psu.set_voltage(5.0)
    psu.set_current(0.5)
    try:
        psu.enable_output()
        time.sleep(0.1)
        yield psu
    finally:
        psu.disable_output()


def test_recording(supply, dmm, verify, measure, observe, stream) -> None:
    """Use each function once."""
    verify("v_rail", dmm.measure_dc_voltage(), V_RAIL)
    measure("input_current", supply.measure_current(), unit="A")
    observe("firmware", "2.1.0")
    observe("startup", Waveform(dt=0.001, Y=[0.0, 1.9, 3.3]), unit="V")
    stream("board.temperature", 24.8, unit="degC")
```

`psu` and `dmm` are instruments from the station file of the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments), [mocked](../stations/mocks.md) by `mock_instruments: true` in its `testerkit.yaml`. On a real bench, change the 5 V, the 0.5 A and the 0.1 s settling time to what your unit needs. `testerkit show` prints:

```text
Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
  input_current: 0.042 A [done]
```

## verify

`verify(name: str, value: float | int | None, limit: Any = None, *, characteristic: str | None = None, namespace: str | None = None, unit: str | None = None, connection: Connection | None = None) → Any`

Saves a number as a [measurement](../tests/measurements.md) and compares it with a limit.

| Parameter | Meaning |
|---|---|
| `name` | the measurement name, once per vector |
| `value` | a number; `None` is an empty reading |
| `limit` | a [`Limit`](python-types.md#limit) or a dictionary with the same keys. It is a default: a limit for the same name in a sequence or a profile replaces it, and `null` there records the reading without judging it. Left out, the limit is looked up by name; see [Limits](../limits/limits.md) |
| `characteristic` | the [characteristic](../parts/characteristics.md) this reading belongs to |
| `namespace` | a prefix: `namespace="psu"` saves `v_rail` as `psu.v_rail` |
| `unit` | the reading's unit; a limit that differs only in the prefix is converted to it. See [Units](../limits/units.md) |
| `connection` | the [connection](pytest-fixtures.md#connection) the reading was taken at, from `pins[...]`, `connections[...]` or a loop. The reading is saved with its pin, instrument and channel. In a loop, the loop's connection is used unless this names another. A limit from the part is only taken at its own pin |

Returns the saved measurement, with `name`, `value`, `unit`, `outcome` and the limit's fields.

| Error | When | Message |
|---|---|---|
| `LimitFailure` | the value is outside the limit; it is an `AssertionError` | `a = 3.5 V fails limit 3.2 ≤ a ≤ 3.4 V` |
| `EmptyReading` | the value is `None` | `verify('b', ...) got no value (None), so nothing could be judged. ...` |
| `TypeError` | the value is text, a list or a curve (`Waveform` or `XYData`) | `verify('c', ...): verify takes a number, not text ('2.1'). ...` |
| `ConfigError` | two units that don't convert, or an unknown unit beside a limit | `the reading is in A and its limit is in V, which does not convert to it` |
| `DuplicateMeasurementError` | the name is already saved in this vector | `Measurement 'a' already recorded in step 'test_errors'. ...` |
| `ConfigError` | no limit, in a phase that [requires one](../profiles/policies.md) | `verify('v_rail', ...) has no limit, and phase ...` |

`LimitFailure`, `EmptyReading` and the `ConfigError` about units are raised after the reading is saved. In a loop over `vectors`, a value outside the limit is by default raised only after the loop.

## measure

`measure(name: str, value: float | int | None, limit: Any = None, *, characteristic: str | None = None, namespace: str | None = None, unit: str | None = None, connection: Connection | None = None) → Any`

Saves a number as a measurement without judging it. The outcome is `done`. The parameters are those of `verify`. A limit is saved with the reading and not compared. If the limit can't be used, for example because its unit is unknown or doesn't convert to the reading's, the reading is saved as `errored` and `ConfigError` is raised.

Returns the saved measurement. Text that is not a number raises `ValueError`, and a list or a curve `TypeError`. Text such as `"3.3"` is saved as the number. A name used twice raises `DuplicateMeasurementError`. `None` is saved as an empty value.

## observe

`observe(key: str, value: Any, *, namespace: str | None = None, unit: str | None = None, level: str | None = None) → None`

Saves a value as an [output](../tests/inputs-and-outputs.md). What the value is decides where it goes:

| Value | Saved in |
|---|---|
| number, text, `True` or `False`, `None` | the step itself |
| `Waveform`, or a list, array or dictionary of numbers or text | a [channel](../data/channels.md) |
| `XYData`, bytes, `Path` of a file, image, Pydantic model | a [file](../data/files.md) |
| an open `channels.stream`, or the address that `stream` returned | nothing new; the step refers to the samples recorded in this step or vector |
| an open `files.stream` | nothing new; the step refers to the file |

`unit` is the unit and `namespace` a prefix, as in `verify`. `level="run"` saves the value on the run in place of the step. Returns `None`.

A second `observe` of a name in the same place (the step, one vector of a loop, or the run) replaces the first and [warns](../tests/inputs-and-outputs.md#outputs). The same value twice doesn't warn.

The `t0` of a `Waveform` is saved as the time of the sample, and its `unit` and `attributes` with the channel. The first waveform under a name in a session sets the attributes.

## stream

`stream(name: str, sample: Any, *, namespace: str | None = None, unit: str | None = None, instrument_role: str = '', instrument_channel: str = '', uut_pin: str = '') → str`

Adds one sample to a [channel](../data/channels.md). The step doesn't refer to the channel; use `observe` for that.

`name` is the channel and `sample` a number, text, a list of numbers or a dictionary. `unit` is fixed by the first call. `instrument_role`, `instrument_channel` and `uut_pin` say where the signal comes from; samples with other values here form a separate series under the same name.

Returns the channel's address, which starts with `channel://`.

```text
ValueError: Channel 's1': unit 'V' is fixed for this session; cannot change to 'mV'
ValueError: Channel 's1': type 'float' is fixed for this session; cannot change to 'str'
ValueError: Channel s2: value type bytes is not numeric. Save it as a file: from testerkit import files; files.write(name, value)
```

See [Stream a signal](../tests/stream-a-signal.md).

## Related pages

- [Measurements](../tests/measurements.md): what is saved with a reading.
- [Channels and files](python-channels-files.md): the same stores, outside a test too.
