# pytest fixtures

Every [pytest fixture](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are) TesterKit provides. A test gets one by naming it as an argument. [Tests](../tests/tests.md) explains how.

**Scope** says how long pytest keeps the value: *test* is made again for each test, *session* is made once for the whole pytest run.

The outputs on this page come from a project with the [station](../stations/stations.md), part and fixture files of the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments), where `mock_instruments: true` in `testerkit.yaml` replaces the instruments with [mocks](../stations/mocks.md).

## Recording

### `verify`

Saves a number as a measurement and judges it against a limit. Scope: test. Signature, errors and example: [Recording functions](python-verbs.md#verify).

### `measure`

Saves a number as a measurement without judging it. Scope: test. See [Recording functions](python-verbs.md#measure).

### `observe`

Saves a value of any kind as an output. Scope: test. See [Recording functions](python-verbs.md#observe).

### `configure`

Saves an input, as [`context.configure`](python-context.md#contextconfigure) does. Scope: session.

### `stream`

Adds one sample to a channel. Scope: test. See [Recording functions](python-verbs.md#stream).

### `limits`

A read-only mapping from measurement name to the [`Limit`](python-types.md#limit) that [`verify`](python-verbs.md#verify) would use right now, the same as [`context.limits`](python-context.md#contextlimits). Scope: session; it follows the test that is running. The limit can come from a marker, a sequence, a profile or the [part](../parts/parts.md). In a loop over [`vectors`](#vectors) or [`connections`](#connections), it is the one for the current vector or connection.

| Call | Returns |
|---|---|
| `limits["v_rail"]` | the limit; a name without one raises `KeyError`, which names the closest name |
| `limits.get("v_rail")` | the limit, or `None` |
| `"v_rail" in limits` | whether there is a limit |
| `for name in limits`, `len(limits)` | only the names written for the test, by a marker, a sequence or a profile, not those of the part |
| `limits.items()`, `limits.values()` | the limits of those names; a name that gives none, as a band or a function may, is left out |

```python
# tests/test_limits.py
import pytest


@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "unit": "V"})
def test_limits(limits) -> None:
    """Compare with a limit without saving a measurement."""
    assert 3.31 in limits["v_rail"]
```

`limits` doesn't know the arguments of a `verify` call: a limit, `unit=` or `characteristic=` written there. With `unit=`, `verify` converts the limit to the unit of the reading, and `limits` still gives it as written:

```python
# tests/test_limit_unit.py
import pytest


@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "unit": "V"})
def test_limit_unit(limits, verify) -> None:
    """Judge a reading in millivolts."""
    print(limits["v_rail"].low, limits["v_rail"].unit)
    verify("v_rail", 3310.0, unit="mV")  # judged against 3200 to 3400 mV
```

```text
3.2 V
```

A band that doesn't fit the conditions is an error, as it is for `verify`. See [Limits](../limits/limits.md).

### `vectors`

The vectors of the test's sweeps, for a test that loops over them itself. Scope: test. Taking this fixture makes pytest run the test once for all vectors of its own sweep. A sweep on the whole sequence or, without a sequence, on the class still repeats it. Each item is a dictionary of the swept values and `_index`, its position; `vector.params()` leaves that out. `len(vectors)` is the number of vectors.

```python
# tests/test_vectors.py
import pytest


@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.5]}, {"reading": [1, 2]}])
def test_vectors(vectors) -> None:
    """Print the conditions of each vector."""
    for vector in vectors:
        print(vector["vin"], vector["reading"])
```

```text
4.5 1
4.5 2
5.5 1
5.5 2
```

A test that never starts the loop gets an error at its end:

```text
tests/test_vec.py::test_a: ``vectors`` fixture was not iterated (2 rows available, 0 consumed). Use ``for v in vectors: ...`` in the test body.
```

See [Sweeps](../tests/sweeps.md).

## Values

### `inputs`

The same object as [`context.inputs`](python-context.md#contextinputs): the inputs of the current step or vector, read-only. Scope: session; it follows the test that is running, and in a loop over `vectors` the current vector.

```python
# tests/test_inputs.py
def test_inputs(configure, inputs) -> None:
    """Save an input and read it back."""
    configure("vin", 5.0, unit="V")
    print(inputs["vin"], inputs.get("temperature", 25))
```

```text
5.0 25
```

### `outputs`

The same object as [`context.outputs`](python-context.md#contextoutputs): the values `observe` saved, read-only. Scope: session.

## Instruments

### Role fixtures

For each [role](../stations/roles.md) in the station file, a fixture with the role's name, such as `dmm` or `psu`. The same goes for instruments built into the [test fixture](../fixtures/fixtures.md#fixture-hardware); a test fixture with its own driver has its id as the role. Scope: session. It returns your driver, connected, or a mock. See [Instruments](../stations/instruments.md).

### `instrument`

Gives an instrument by a role name that is only known as text. Scope: test.

| Call | Returns |
|---|---|
| `instrument("dmm")` | the instrument of that role |
| `instrument.roles()` | the role names, sorted |
| `instrument.by_type("drivers.DMM")` | a dictionary of role to instrument, for the roles whose `driver` is that import path |

An unknown role raises `KeyError`:

```text
No instrument with role 'scope'. Available: dmm, psu
```

### `instruments`

A dictionary of role to instrument. Scope: session. A test that takes it uses every role of the station.

### `instrument_records`

A dictionary of role to a record of the instrument: `role`, `driver`, `resource_name`, `mocked`, and its identity and calibration. Scope: session. See [Assets](../stations/assets.md).

### `mock_instruments`

`True` when mocks are switched on for the whole run, otherwise `False`. It stays `False` when only one role has `mock: true` in the station file; `instrument_records["dmm"].mocked` tells it for one role. Scope: session. See [Mocks](../stations/mocks.md).

## Unit and part

### `uut`

The driver for talking to the unit under test, connected. `None` when the part names no driver. Scope: session. The unit's serial number is not here but in [`context.run.uut`](python-context.md#contextrun). See [UUT drivers](../parts/uut-drivers.md).

### `part`

The [part](../parts/parts.md) this run uses, with `part_number`, `pins` and `characteristics`. `None` without a part file. Scope: session.

## Wiring

### `pins`

The [connections](../fixtures/connections.md) by the pin they are at, in the [fixture file](../fixtures/fixtures.md). Scope: session. Without a fixture file or a station, taking it is an error.

| Call | Returns |
|---|---|
| `pins["TP_VOUT"]` | the [connection](#connection) at that pin |
| `pins.get("TP_VOUT")` | the same, or `None` for a pin without a connection |
| `pins.keys()`, `pins.values()`, `pins.items()` | the pins, the connections, or both |

```python
# tests/test_pins.py
def test_pins(pins) -> None:
    """Read the multimeter through the pin it is wired to."""
    vout = pins["TP_VOUT"]
    print(vout.instrument.measure_dc_voltage(vout.instrument_channel))
```

```text
3.31
```

An unknown pin raises `KeyError`:

```text
No fixture connection for UUT pin 'NOPE'
```

A pin with two connections is an error that lists both.

### `connections`

The [connections](../fixtures/connections.md) of the test, those of `context.connections`. Scope: test. A loop visits those chosen by `testerkit_characteristics` or `testerkit_connections`. A limit chooses none. It makes each one the active connection, and `verify` saves its pin, instrument and channel with the reading. Before the test, it [reserves](../stations/reservation.md) and connects the instruments of those chosen, or of all the site's connections when none is chosen. [Use connections in a test](../fixtures/use-connections.md) shows the loop.

| Call | Returns |
|---|---|
| `connections["vout_measure"]` | that [connection](#connection), any one of the fixture, without making it active |
| `connections.keys()`, `connections.values()`, `len(connections)` | the names, the connections, or the number that a loop visits; where a loop is an error, so is each of these |
| `connections.for_characteristic("rail_3v3")` | those of one [characteristic](../parts/characteristics.md), for a loop, whether or not the test's step or marker lists it |

A loop with no connection to visit is an error. A step or marker that lists `connections` or `characteristics`, with a test that passes and uses none of their connections, gives a warning; the outcome is unchanged:

```text
ConfigWarning: tests/test_conn2.py::test_a: The step lists connections: [vout_measure], but the test used none of them.
```

### Connection

What `pins[...]`, `connections[...]` and a loop give.

| Member | Value |
|---|---|
| `instrument` | your driver for the instrument on the wire; with a [route](../fixtures/routes.md), use it only while the route is closed |
| `instrument_channel` | the channel, as text, or `None` |
| `name`, `uut_pin`, `net`, `instrument_role`, `instrument_terminal`, `function`, `route`, `description` | the [fields of the fixture file](fixture-file.md) |

It has none of the instrument's methods: calling one is an error. The test passes the channel to the driver. TesterKit warns when a driver method with a `channel` argument used another one than the wired one.

### `routes`

Closes and opens the switch channels of a [route](../fixtures/routes.md); nothing else does. `None` when the fixture file has no routes. Scope: test; routes still closed at the end of the test are opened.

| Call | What it does |
|---|---|
| `with routes.for_pin("TP_VOUT"):` | closes the route of that pin, waits its settling time, and opens it at the end of the block |
| `routes.close(name)`, `routes.open(name)` | close or open the route of one connection |
| `routes.open_all()` | opens every route this test closed |
| `routes.closed_routes` | the closed routes, by connection name |

For a pin or connection without a route, `for_pin` and `close` raise `KeyError`.

### `fixture_manager`

Finds connections and instruments by more than the pin. Scope: session. Without a fixture file or a station, taking it is an error.

| Call | Returns |
|---|---|
| `get_connection(name)`, `get_connection_for_pin(pin)`, `get_connection_for_net(net)` | the entry of the fixture file, with its fields. It has no `instrument`: use `get_instrument_for_connection` |
| `get_instrument_for_connection(name)`, `get_instrument_for_pin(pin)` | an instrument, not the connection |
| `get_channel_for_connection(name)`, `get_channel_for_pin(pin)` | the instrument channel, or `None` |
| `has_pin(pin)`, `list_pins()`, `list_connections()` | whether a pin is wired, and the names |
| `route(role)` | the fixture file's entry for the active connection in a loop over `connections`, or `None` outside one. It closes no route: with the [route not closed](../fixtures/routes.md#route-not-closed) it raises `RouteNotClosedError`. If the active connection belongs to another role, it raises `RuntimeError` |

### `fixture`

The contents of the fixture file, reduced to this [site](../fixtures/sites.md), or `None` without one. Scope: session. `context.fixture` is the same object.

## Run information

A part of `context` that a test reads or calls is a fixture of the same name, and gives the same thing: `configure`, `connections`, `fixture`, `inputs`, `limits`, `measure`, `observe`, `outputs`, `part`, `run`, `station`, `stream` and `verify`. `changed` and `last` are on `context` only. A fixture of your own with one of these names replaces TesterKit's in your tests.

### `run`

[`context.run`](python-context.md#contextrun), the current run. Scope: session.

### `context`

What is active now: the run, the station, the part, the conditions and the limits. Scope: session; it follows the test that is running. Every member: [Context](python-context.md).

### `station`

The contents of the station file, or `None` without a station. Scope: session. `context.station` is the same object. A [role](../stations/roles.md) named `station`, `fixture` or `limits` takes the argument instead, and gives that instrument; `context` is not changed.

## Prompts

### `prompt`

Asks the operator a question set with `testerkit_prompts` or in a sequence, and returns the answer. Scope: test. `prompt("color")` asks the one named `color`; `prompt()` works when the test has exactly one.

The answer is `True` for a `confirm` prompt, text for `choice` and `text`, and a number for `number`. It is saved as an output.

```text
prompt('nope'): no such key in testerkit_prompts markers for tests/test_markers.py::test_prompt; known keys: ['color', 'insert', 'lux']. To ask it, write above the test:
@pytest.mark.testerkit_prompts(nope={"message": "..."})
```

See [Prompts](../tests/prompts.md).

## Related pages

- [pytest markers](pytest-markers.md): the settings these fixtures read.
- [pytest options](pytest-options.md): the command line.
