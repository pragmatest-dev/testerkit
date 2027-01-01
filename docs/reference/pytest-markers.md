# pytest markers

Every [pytest marker](https://docs.pytest.org/en/stable/how-to/mark.html) TesterKit reads, and its arguments. [Settings on a test](../configuration/settings-on-a-test.md) explains when to use a marker and when a file.

## Markers

| Marker | Sets |
|---|---|
| [`testerkit_limits`](#testerkit_limits) | limits, by measurement name |
| [`testerkit_sweeps`](#testerkit_sweeps) | the conditions the test repeats at |
| [`testerkit_retry`](#testerkit_retry) | how often a test is run again |
| [`testerkit_characteristics`](#testerkit_characteristics) | the part characteristics the test measures |
| [`testerkit_connections`](#testerkit_connections) | the fixture connections the test uses |
| [`testerkit_mocks`](#testerkit_mocks) | mock values, for this test only |
| [`testerkit_prompts`](#testerkit_prompts) | questions for the operator |
| [`testerkit_auto_answers`](#testerkit_auto_answers) | prepared answers to them |
| [`testerkit_params`](#testerkit_params) | values for the test's own arguments |

A test can have each marker once, except `testerkit_params`. A second one of the same name on the same function stops pytest before the first test:

```text
ERROR: tests/test_stack.py::test_a: stacked TesterKit markers not allowed: ['testerkit_retry']. Consolidate into one marker per type — multi-entry payloads (list of dicts for sweeps/mocks, multiple kwargs for limits/prompts) are supported on a single marker.
```

A marker on a test class applies to its tests. Limits and `testerkit_params` values from the class and from the test are combined by name, and the test's own wins.

## Arguments

This file uses markers from the list. `dmm` is the multimeter of the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments), mocked by `mock_instruments: true` in its `testerkit.yaml`, and `vout_measure` is a connection in its fixture file.

```python
# tests/test_rail_markers.py
import pytest

from testerkit import linear


@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "unit": "V"})
@pytest.mark.testerkit_sweeps([{"vin": linear(start=4.5, stop=5.5, count=3)}])
@pytest.mark.testerkit_retry(max_retries=2, delay_seconds=0.5, when="failed")
def test_line_regulation(verify, dmm, vin: float) -> None:
    """Runs once for each input voltage."""
    verify("v_rail", dmm.measure_dc_voltage())


@pytest.mark.testerkit_characteristics(["rail_3v3"])
@pytest.mark.testerkit_connections(["vout_measure"])
@pytest.mark.testerkit_limits(v_rail={"characteristic": "rail_3v3", "tolerance_pct": 2})
@pytest.mark.testerkit_mocks([{"target": "dmm.measure_dc_voltage", "return_value": 3.29}])
def test_rail_at_pin(connections, verify) -> None:
    """Uses the part's value for the limit, and one simulated reply."""
    for connection in connections:
        reading = connection.instrument.measure_dc_voltage(connection.instrument_channel)
        verify("v_rail", reading)
```

```text
Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=4.5
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5.5
  v_rail: 3.29 V [passed]  limit 3.234 to 3.366
```

### `testerkit_limits`

`testerkit_limits(<name>=<limit>, ...)`

One keyword for each measurement name. The value is a dictionary with the keys in [Limit fields](limit-fields.md), or `None`, which records the value without judging it. A wrong key stops pytest with an `INTERNALERROR` and a long traceback; its last lines name the key. See [Limits](../limits/limits.md).

### `testerkit_sweeps`

`testerkit_sweeps([{<name>: [<value>, ...]}, ...])`

A list of dictionaries, each with the names and values of one level. The first is the outer loop, and every combination of the levels runs. Names in the same dictionary step together, so their lists need the same length:

```text
tests/test_zip.py::test_a: testerkit_sweeps: load: `load` and `vin` change together, so they need the same number of values: `load` has 1, `vin` has 2
  Fix: give both the same number of values, or write them as separate items under `sweeps:`
```

It takes no keywords: `testerkit_sweeps(vin=[1, 2])` is an error. See [Sweeps](../tests/sweeps.md).

### `testerkit_retry`

`testerkit_retry(max_retries=0, delay_seconds=0.0, when=None)`

| Argument | Meaning |
|---|---|
| `max_retries` | runs after the first one; 2 means at most three runs |
| `delay_seconds` | seconds between runs |
| `when` | `"failed"` retries only a missed limit, a false `assert` or a `pytest.fail()` in the test, `"errored"` only other errors; left out, both |

See [Retries](../tests/retries.md).

### `testerkit_characteristics`

`testerkit_characteristics([<id>, ...])`

Ids of [characteristics](../parts/characteristics.md) in the part file, as a list or as separate arguments. Their pins choose the connections of the test. An unknown id is an error when the test starts:

```text
Characteristic 'nope' not found in part 'buck_3v3'.
```

### `testerkit_connections`

`testerkit_connections([<connection>, ...])` or `testerkit_connections(<role>=[<channel>, ...])`

Either names of [connections](../fixtures/connections.md) in the fixture file, or channels of an instrument, such as `dmm=["1"]`. `dmm="all"` takes each connection of that role. Channels also work without a fixture file, `"all"` does not. Both forms together are an error. An unknown name is an error when the test starts:

```text
Fixture connection 'nope' not found in fixture config.
```

### `testerkit_mocks`

`testerkit_mocks([{"target": "<fixture>.<attribute>", ...}, ...])`

`target` names a pytest fixture and one of its attributes, such as `dmm.measure_dc_voltage`. The other keys are those of [`unittest.mock.patch.object`](https://docs.python.org/3/library/unittest.mock.html#patch-object), such as `return_value` and `side_effect`. The attribute is put back after the test.

It replaces only that attribute. On a run with real instruments, every other call still reaches the hardware. See [Mocks](../stations/mocks.md).

### `testerkit_prompts`

`testerkit_prompts(<name>=<prompt>, ...)`

One keyword for each question, with a dictionary:

| Key | Meaning |
|---|---|
| `message` | the question, required |
| `prompt_type` | `confirm` (default), `choice`, `text` or `number` |
| `choices` | the options of a `choice` prompt |
| `timeout_seconds` | how long to wait |
| `unit` | the unit of a `number` |
| `limit` | judges the answer; not for `confirm` |
| `image` | a [picture](../tests/prompts.md#pictures) shown with the question: a file in the project |

A string alone is the message of a `confirm` prompt. The [`prompt`](pytest-fixtures.md#prompt) fixture asks the question. A wrong key or a `choice` without `choices` stops pytest with an `INTERNALERROR`, whose last lines name the mistake. See [Prompts](../tests/prompts.md).

### `testerkit_auto_answers`

`testerkit_auto_answers(<name>=<answer>, ...)`

The answer to use for each prompt when [auto answers](../tests/automatic-answers.md) are on. Without them it has no effect.

### `testerkit_params`

`testerkit_params(<argument>=<value>, ...)`

Gives an argument of the test one fixed value, as `params` does on the [step of a sequence](../sequences/parameters.md#step-values):

```python
# tests/test_channel.py
import pytest


@pytest.mark.testerkit_params(channel=1)
def test_rail(verify, dmm, channel: int) -> None:
    verify("v_rail", dmm.measure_dc_voltage(channel=channel), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

- In a sequence, the step's `params` replace the values it names, and the others stay.
- If a sweep has the same argument, the sweep applies.
- An unknown argument stops pytest before the first test: `test_rail` has no argument `chanel`.
- The value is saved with the reading as one of its [inputs](../tests/inputs-and-outputs.md), in a sequence and without one.
- On a class or a module, every test it covers needs the argument.

## File equivalents

In a step of a sequence, the setting has the marker's name without `testerkit_`:

```yaml
# sequences/rail_markers.yaml
steps:
  - name: line_regulation
    test: tests/test_rail_plain.py::test_line_regulation
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
    sweeps:
      - vin: {linear: {start: 4.5, stop: 5.5, count: 3}}
    retry: {max_retries: 2, delay_seconds: 0.5, when: failed}
  - name: rail_at_pin
    test: tests/test_rail_plain.py::test_rail_at_pin
    characteristics: [rail_3v3]
    connections: [vout_measure]
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
    mocks:
      - target: dmm.measure_dc_voltage
        return_value: 3.29
```

`tests/test_rail_plain.py` has the same two tests without their markers. `prompts` and `auto_answers` take the same names and values as their markers. Every key of a step: [Sequence file](sequence-file.md). Which value applies when both exist: [Setting precedence](../configuration/setting-precedence.md).

## Related pages

- [pytest fixtures](pytest-fixtures.md): what a test can take as an argument.
- [Types](python-types.md#generators): `linear`, `logarithmic` and `repeat` for sweeps.
