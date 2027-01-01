# Test harness

`TestHarness` runs a test function over sets of conditions, with limits and retries, in a program that isn't pytest. [Test harness](../integrations/test-harness.md) explains when to use it and how to save its results.

```python
# scripts/harness_example.py
from testerkit import Mock
from testerkit.execution.harness import TestHarness


class DMM:
    """Stands for your own driver class."""

    def measure_dc_voltage(self) -> float:
        raise NotImplementedError


dmm = Mock(DMM, measure_dc_voltage=3.31)

harness = TestHarness(
    config={
        "vectors": [{"vin": 4.5}, {"vin": 5.5}],
        "limits": {"v_rail": {"low": 3.2, "high": 3.4, "unit": "V"}},
    },
    step_name="line_regulation",
)

with harness.step() as step:
    for vector in harness.vectors:
        with harness.run_vector(vector):
            reading = harness.verify("v_rail", dmm.measure_dc_voltage())
            print(vector["vin"], reading.value, reading.outcome)

print(step.name, step.outcome)
```

`Mock` makes a [mock](../stations/mocks.md), which takes the place of the multimeter. The program prints:

```text
4.5 3.31 passed
5.5 3.31 passed
line_regulation passed
```

In a program that isn't pytest, `harness.context.limits` gives, by name, the limit that `harness.verify` uses. In a pytest test it gives the limit that [`verify`](python-verbs.md#verify) uses, not the harness's.

## Harness

### `TestHarness`

`TestHarness(config: Mapping[str, Any] | None = None, logger: RunScope | None = None, step_name: str = 'test', retry: RetryConfig | None = None, limits: dict[str, MeasurementLimitConfig | Limit] | None = None, part_context: PartContext | None = None, instruments: dict[str, Any] | None = None, mock_instruments: bool = False, channel_store: Any | None = None, session_id: UUID | None = None)`

| Parameter | Meaning |
|---|---|
| `config` | a dictionary with the keys `vectors`, `limits`, `retry` and `mocks` |
| `logger` | the run that saves the results. **Without it, no run is saved**; the results are only in the returned objects |
| `step_name` | the name of a step you don't name |
| `retry` | the retry settings, instead of `config["retry"]` |
| `limits` | limits by measurement name, instead of `config["limits"]` |
| `part_context` | the part, for limits and pins from its [characteristics](../parts/characteristics.md) |
| `instruments`, `mock_instruments` | instruments by role, and whether they are mocks and get the replies in `mocks` |
| `channel_store` | where `context.stream` and waveforms go |
| `session_id` | the session the files belong to |

`vectors` is a list of conditions, or a dictionary to combine: `{"expand": "product", "vin": [4.5, 5.5], "load": [0.1, 0.5]}` is every combination, and `"zip"` takes the first of each, then the second. In a dictionary without `expand`, a list is one value.

```text
ValueError: Zip expansion requires equal-length lists. Got: {'a': 2, 'b': 1}
```

### `harness.step`

`harness.step(name: str | None = None, description: str | None = None) → ContextManager[TestStep]`

For a `with` block that is one step. It gives the step, whose `outcome` is set at the end of the block. An exception that leaves the block is recorded on the step before it propagates, even outside a vector.

### `harness.context`

`harness.context → Context`

The [context](python-context.md) of the current vector, or of the step or run outside one. `level="run"`, `context.verify` and `context.measure` need a `logger`.

### `harness.prompt`

`harness.prompt(message: str, prompt_type: str = 'confirm', **kwargs: Any) → Any`

Asks the operator and returns the answer, which isn't saved. `prompt_type` is `confirm`, `choice`, `text` or `number`. `choices` and `timeout_seconds` are the other keywords it uses. In a vector, `{vin}` in the message is replaced by the value. With no terminal, no `logger` and no auto answers it raises `PromptUnavailableError`. See [Prompts](../tests/prompts.md).

### `harness.retry_config`

`harness.retry_config → RetryConfig`

The retry settings, with `max_retries`, `delay_seconds` and `when` as in [`testerkit_retry`](pytest-markers.md#testerkit_retry).

## Vector loop

### `harness.vectors`

`harness.vectors → list[Vector]`

The sets of conditions. Each is a dictionary with two methods: `params()` gives only your values, and `changed("vin")` is `True` when the value differs from the vector before. For a name that no vector so far has, and that the test didn't set, it is `False`, with a warning.

### `harness.current_vector`

`harness.current_vector → Vector | None`

The vector of the open `run_vector` block, or `None`.

### `harness.run_vector`

`harness.run_vector(vector: Vector) → ContextManager[TestVector]`

For a `with` block that runs one vector, once. It gives the vector's record, with `outcome`, `message` and `measurements`. An exception marks the vector as `failed` for an `assert` and as `errored` for anything else, Ctrl-C and `SystemExit` as `terminated`, and is then raised again.

Every `run_vector` block counts for the step and the run, also one that repeats a vector: a `RuntimeError` and then a good reading in a loop of your own leave them `errored`. To repeat a vector so that the last try counts, use `run_with_retry`.

### `harness.run_with_retry`

`harness.run_with_retry(vector: Vector, test_fn: Callable[[Vector], Any]) → TestVector`

Calls `test_fn(vector)`, and again up to `max_retries` times while the outcome isn't `passed`. With `when` set, it repeats only after that outcome. Every try is saved, and the last one counts for the step and the run. Returns the record of the last try. An exception isn't raised: it is in the record, for example as `RuntimeError: supply tripped`.

**A name decides how a returned value is saved,** never the order of the limits:

| Returned or yielded | Saved as |
|---|---|
| a dict or a named tuple, `{"v_rail": 3.31, "ripple": 0.01}` | one measurement for each name, judged with `harness.verify` |
| a pair, `("v_rail", 3.31)` | one measurement, judged |
| one number, `3.31` | one measurement, judged, named after the only limit, or its `characteristic` if it has one; otherwise after the step |
| a list, tuple or array, `[3.31, 0.04]` | one [output](../tests/inputs-and-outputs.md) named after the step, saved as [`observe`](python-verbs.md#observe) saves it; no measurements |
| `None` | nothing |

**Values without names are not checked.** In a step with limits, a function that returns only such values, or one number that finds no limit, gets a warning:

```text
Step 'rail' has limits, but its function returned values without names, so nothing was checked. They are saved as the output 'rail'. To check them, return them by name: {"v_rail": ..., "i_in": ...}.
```

A list of lists, such as `[[1, 2], [3, 4]]`, is one output too. A vector that only got an output is `done`. In a dict, a value that isn't a number makes the vector `errored`, and the other entries are still recorded.

A list or an array is saved to a [channel](../data/channels.md), so the program needs a `channel_store` or runs inside `connect`.

A function that only returns `None` or readings without a limit doesn't get `passed`, so with retries set and no `when` it is run again each time.

### `harness.run_all`

`harness.run_all(test_fn: Callable[[Vector], Any], step_name: str | None = None) → TestStep`

Opens a step and calls `run_with_retry` for each vector. Returns the step.

## Measurements

### `harness.verify`

`harness.verify(name: str, value: float | None, unit: str | None = None, limit: Limit | None = None, uut_pin: str | None = None, instrument_channel: str | None = None, fixture_connection: str | None = None) → Measurement`

Judges a reading of the current vector and saves it. Returns the measurement. A value outside the limit is `failed` and raises nothing: your program goes on. A reading without a limit is `done`, and `None` is `errored`. A limit that can't judge a value, such as `nominal` alone, raises `ConfigError` after the reading is saved as `errored`.

| Parameter | Meaning |
|---|---|
| `unit` | the unit; left out, the limit's |
| `limit` | a [`Limit`](python-types.md#limit); left out, the one in `limits` for this name, then the part's |
| `uut_pin`, `instrument_channel`, `fixture_connection` | where it was measured; left out, empty |

### `harness.measure`

`harness.measure(name: str, value: float | None, unit: str | None = None, limit: Limit | None = None, uut_pin: str | None = None, instrument_channel: str | None = None, fixture_connection: str | None = None) → Measurement`

Saves a reading without judging it: the outcome is `done`. A limit from `limits` or the part is saved with the reading. Passing `limit` is a `TypeError` that names `verify`.

## Related pages

- [Recording functions](python-verbs.md): the same in pytest.
- [Results client](python-client.md): saving results without running anything.
