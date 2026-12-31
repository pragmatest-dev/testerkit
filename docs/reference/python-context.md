# Context

Every member of `context`, the [fixture](pytest-fixtures.md#context) that gives a test what is active now. `inputs`, `outputs`, `configure`, `run`, `observe`, `measure`, `verify`, `stream`, `part` and `connections` are also [fixtures](pytest-fixtures.md) of the same name. [Context](../tests/context.md) explains it with examples.

```python
# tests/test_context_members.py
def test_context_members(context) -> None:
    """Save a setting and a reading, and read them back."""
    context.configure("vin", 5.0, unit="V")
    context.configure("ambient", 23.5, unit="degC", level="run")
    context.observe("ripple", 0.012, unit="V")
    print(context.inputs["vin"], context.outputs["ripple"])
    print(context.inputs, context.configured_units)
    print(context.run.uut.uut_serial_number, context.station.name, context.part.part_number)
```

This test touches no instrument. It prints:

```text
5.0 0.012
{'vin': 5.0} {'vin': 'V'}
SN001 Bench 01 DEMO-BUCK-3V3
```

## Recording

### `context.configure`

`context.configure(key: str, value: Any, *, unit: str | None = None, level: str | None = None) → None`

Saves an [input](../tests/inputs-and-outputs.md): a condition you set, such as a supply voltage. In a test it belongs to the current step or vector. In a session fixture, before the first step, it belongs to the run. `level="run"` saves it on the run from anywhere. It doesn't set the instrument.

Any other `level` raises `UsageError`: `level='step' is not allowed; use level="run"`.

### `context.configure_all`

`context.configure_all(values: dict[str, Any]) → None`

Calls `configure` for each entry, without units.

### `context.observe`

`context.observe(key: str, value: Any, *, namespace: str | None = None, unit: str | None = None, level: str | None = None) → None`

As [`observe`](python-verbs.md#observe).

### `context.observe_all`

`context.observe_all(values: dict[str, Any]) → None`

Calls `observe` for each entry, without units.

### `context.verify`

`context.verify(name: str, value: float | int | None, limit: Any = None, *, characteristic: str | None = None, namespace: str | None = None, unit: str | None = None, connection: Connection | None = None) → Any`

The same as [`verify`](python-verbs.md#verify).

### `context.measure`

`context.measure(name: str, value: float | int | None, limit: Limit | None = None, *, characteristic: str | None = None, namespace: str | None = None, unit: str | None = None, connection: Connection | None = None) → Measurement`

The same as [`measure`](python-verbs.md#measure).

### `context.stream`

`context.stream(name: str, sample: Any, *, namespace: str | None = None, unit: str | None = None, instrument_role: str = '', instrument_channel: str = '', uut_pin: str = '') → str`

The same as [`stream`](python-verbs.md#stream).

### `context.set_params`

`context.set_params(values: dict[str, Any]) → None`

Sets values that `inputs` returns, without marking them as configured.

### `context.set_observations`

`context.set_observations(values: dict[str, Any]) → None`

Sets values that `outputs` returns, as they are: an array or a file is not moved to a channel or a file as `observe` does.

## Reading

### `context.inputs`

`context.inputs → Mapping[str, Any]`

The inputs of the test, read-only: swept values, sequence parameters and what `configure` saved. An input saved on the run, with `level="run"` or in a session fixture, is not found; the same goes for `configured_params`.

```python
context.inputs["vin"]
context.inputs.get("temperature", 25)
"temperature" in context.inputs
```

A name that isn't there, in brackets, is a `KeyError` that names it, gives the closest name there is, and says so when it is saved on the run. It is a view: it always shows the current step or vector.

### `context.configured_params`

`context.configured_params → dict[str, Any]`

Only those saved with `configure`.

### `context.configured_units`

`context.configured_units → dict[str, str]`

Their units. A name without a unit is absent.

### `context.configured_source_methods`

`context.configured_source_methods → dict[str, str]`

How each was captured, for those that didn't come from code, such as an operator's answer.

### `context.outputs`

`context.outputs → Mapping[str, Any]`

The values saved with `observe` in this test, without `level="run"`, read-only, with the same lookups as `inputs`. For a waveform or a file the value is the address, which starts with `channel://` or `file://`.

### `context.observed_units`

`context.observed_units → dict[str, str]`

Their units, and those of values this test saved with `level="run"`.

### `context.observed_source_methods`

`context.observed_source_methods → dict[str, str]`

How each was captured, for those that didn't come from code.

### `context.get_limit`

`context.get_limit(name: str) → Limit | None`

The limit `verify` would use for a name, from a marker, a sequence, a profile or the part. `None` when there is none. A limit in the `verify` call is not found.

### `context.limits`

`context.limits → LimitsView`

The limits set for this test, by name, as written: bands and tolerances are not worked out. `context.limits.for_characteristic("rail_3v3")` returns the limits that name this characteristic. A limit that names none belongs to the characteristic its measurement is named after. Another one is included only if it is the step's only characteristic, or inside a loop over its connections.

### `context.characteristics`

`context.characteristics → tuple[str, ...]`

The ids of the [characteristics](../parts/characteristics.md) this test measures.

### `context.connections`

The same as the [`connections`](pytest-fixtures.md#connections) fixture. `context.connections["vout_measure"]` finds any connection of the fixture, also one the step doesn't list. It is for a test that takes `context` anyway. Unlike the argument `connections`, it doesn't make TesterKit look for a [fixture that fits](../runs/run-selection.md): name the fixture, or a loop over it is `errored`.

### `context.child`

`context.child() → Context`

A new context that starts with these values. A value set on it is not returned by the original.

## Change detection

### `context.changed`

`context.changed(key: str) → bool`

`True` when the value of `key` differs from the one in the last vector that asked about it, and the first time. A vector that was told `True` and then stops with an error, a skip or a failed `assert` is forgotten, so the next one is told `True` again.

For a name that was never set in this test, now or in an earlier vector, it is `False`, with a warning that names the line. A value of `None` counts as set. A helper that runs in several tests can ask first: `if "temperature" in context.inputs:`. [Change detection](../tests/context.md#change-detection) has the details and an example.

### `context.last`

`context.last(key: str, default: Any = None) → Any`

The value `key` had in the vector before: an input or, if there is none of that name, an output. `default` in the first vector and if that vector didn't have it. In a loop over `vectors`, it finds only the swept values, not what the loop saved with `configure` or `observe`.

Without a `default`, a name that is neither an input nor an output of the test gives a warning, once a vector has run to its end.

## Run information

### `context.run`

`context.run → TestRun | None`

The current run. `run.uut` has `uut_serial_number`, `uut_part_number`, `uut_revision` and `uut_lot_number`; `run.run_id` and `run.test_phase` are the run's id and [phase](../profiles/phases.md). Every field: [Data models](data-models.md).

### `context.station`

`context.station → StationDefinition | None`

The contents of the [station file](station-file.md).

### `context.part`

`context.part → PartDefinition | None`

The contents of the [part file](part-file.md).

Each of the three is `None` when there is none.

## Related pages

- [Inputs and outputs](../tests/inputs-and-outputs.md): what `configure` and `observe` save.
- [Recording functions](python-verbs.md): parameters and errors.
