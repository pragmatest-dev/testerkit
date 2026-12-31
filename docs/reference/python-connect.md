# connect

`testerkit.connect` opens a station from a script or a notebook, without pytest. [Bench sessions](../runs/bench-sessions.md) explains what a session is, and [Use the bench from Python](../runs/use-the-bench.md) shows the task.

```python
# connect_example.py
import time

from testerkit import connect

with connect("bench_01", mock=True) as station:
    psu = station.instrument("psu")
    dmm = station.instrument("dmm")
    try:
        psu.set_voltage(5.0)
        psu.set_current(0.5)
        psu.enable_output()
        time.sleep(0.1)
        print(dmm.measure_dc_voltage())
    finally:
        psu.disable_output()
    station.observe("board.temperature", 24.8, unit="degC")
    print(sorted(station.instruments))
```

`bench_01` is the station file of the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments). **`mock=True` replaces the instruments with [mocks](../stations/mocks.md). Without it, the program controls whatever answers at the station's addresses.** On a [second bench](../stations/assets.md#station-copies), those come from the bench's asset, if it has the computer's `hostname`. Check them, and change 5 V, 0.5 A and the settling time to what your unit needs. It prints:

```text
3.31
['dmm', 'psu']
```

## connect

`connect(station: str | None = None, *, data_dir: Path | None = None, mock: bool | None = None) → StationConnection`

| Parameter | Meaning |
|---|---|
| `station` | the name of the station file; left out, the station a [test run](../stations/stations.md#station-selection) on this computer chooses |
| `data_dir` | where to save; left out, the project's [data directory](../data/data-directory.md) |
| `mock` | `True` replaces every instrument with a [mock](../stations/mocks.md), `False` uses the real ones; left out, what a [test run](../stations/mocks.md#whole-bench) here would use. A role with `mock: true` is always a mock. In a run, a different value from the run's raises `ConfigError` when the connection starts |

Returns a station connection. A `with` block starts and stops it. Without one, call `start()` and `stop()`.

The addresses are those of a test run: the [asset](../stations/assets.md#station-copies) with this computer's `hostname` replaces those of the station file. An asset without a `hostname` isn't used.

A name without a station file raises `FileNotFoundError`:

```text
Station 'nope' not found. Searched:
  - ./stations/nope.yaml (project)
```

`connect` raises `ConfigError`, a kind of `ValueError`, when it can't choose a station, for a station that is only a [base](../configuration/base-definitions.md), for a station or asset file that is wrong, and for an asset that leaves out an address. This one has no name and no station file:

```text
station: no station definition found
  Fix: add stations/<name>.yaml, or run `testerkit station setup`
```

### `station.start`

`station.start() → None`

Starts the session. It connects no instrument. `instrument` and `observe` call it if you haven't.

### `station.stop`

`station.stop(outcome: str = 'passed') → None`

Disconnects the instruments, ends their reservations and closes the session. It doesn't switch outputs off. `outcome` has no effect today.

### `station.config`

`station.config → StationDefinition`

The contents of the [station file](station-file.md). On a [second bench](../stations/assets.md#station-copies), the addresses, serial numbers and location in its asset replace those of the file.

### `station.session_id`

`station.session_id → UUID`

The id under which this session's data is saved.

## Instruments

### `station.instrument`

`station.instrument(role: str, *, reserve: bool = True, timeout: float = 0) → Any`

Reserves the instrument of a [role](../stations/roles.md), connects it and returns your driver. **Protected by default:** when another program has reserved the instrument, every call raises `ResourceInUse` and no driver is opened. A second call returns the same driver. If the instrument was connected with `reserve=False`, or its reservation was released, a plain call reserves it, or raises `ResourceInUse` and leaves it connected. `reserve=False` connects outside the reservation, and your program agrees on access by itself. `timeout` is how many seconds to wait for another program's reservation: `0` doesn't wait, `-1` waits without end.

```text
KeyError: "Instrument role 'scope' not found in station 'bench_01'. Available: ['psu', 'dmm']"
```

### `station.instruments`

`station.instruments → dict[str, Any]`

The connected instruments by role.

### `station.disconnect`

`station.disconnect(role: str) → None`

Disconnects one instrument and ends its reservation.

### `station.start_instrument_server`

`station.start_instrument_server(roles: set[str] | None = None) → str`

Connects the given roles, or all, and lets other processes use them through this one. Returns its address as `host:port`. `stop` ends it. TesterKit does this itself for [shared instruments](../fixtures/shared-instruments.md) of a multi-site run.

### `station.instrument_server_address`

`station.instrument_server_address → str | None`

That address, or `None` when it isn't running.

## Reservation

A [reservation](../stations/reservation.md) keeps other TesterKit programs on this computer from using the instrument. If another one has it, these functions and `instrument` raise `ResourceInUse`:

```text
Resource 'SIM::1::INSTR' in use by PID 1274872 (station_definition='bench_sim', role='dmm', since 2026-12-26T07:52:37.870580+00:00)
```

A mock is never in use.

### `station.reserve`

`station.reserve(role: str, *, timeout: float = 0) → None`

Reserves an instrument that is already connected, for example with `instrument("dmm", reserve=False)`. Each `reserve` needs its own `release_reservation`. For a role that isn't connected, it does nothing and raises no error.

### `station.release_reservation`

`station.release_reservation(role: str) → None`

Ends one reservation. The instrument stays connected.

### `station.reservation`

`station.reservation(role: str, *, timeout: float = 0) → ContextManager[None]`

For a `with` block: reserves at the start and releases at the end, also after an error.

## Recording

### `station.observe`

`station.observe(key: str, value: object, *, unit: str | None = None, sample_interval_seconds: float | None = None) → str`

Saves a number, text, list of numbers or [`Waveform`](../tests/waveforms.md) in a [channel](../data/channels.md) and returns its address. `sample_interval_seconds` is the seconds between the values of a list. These raise `ValueError`: `sample_interval_seconds` with a waveform, which carries its own `dt`, a `unit` that differs from the waveform's own, and bytes, images and other files, which [`files.write`](python-channels-files.md) saves.

Readings of your driver are saved without it: see [Recorded driver calls](../stations/recorded-calls.md). `verify` and `measure` don't work here, because there is no run.

### `station.configure`

`station.configure(role: str, method: str, **parameters: Any) → None`

Saves an event that says you did something with an instrument, under a name you choose. It doesn't call the driver. Before `start` it saves nothing.

## Events

### `station.events`

`station.events(*, event_type: str | None = None, role: str | None = None) → list[dict]`

The [events](../data/events.md) of this session, oldest first, as dictionaries. `event_type` is, for example, `channel.started`. After `stop`, the list is empty.

### `station.on_event`

`station.on_event(callback: Callable[[dict], None], *, event_type: str | None = None, role: str | None = None, since: datetime | None = None) → Callable[[], None]`

Calls `callback` with the session's past events and with each new one. New events can arrive before the past ones, so sort by time if the order matters. `since` leaves out older ones. Returns a function that ends the subscription. Two calls can run at the same time, in different threads. Events saved in the moment before the call can be missing. Before `start` or after `stop` it raises `RuntimeError`: `Station not started`.

### Stores

`station.event_log`, `station.event_store` and `station.channel_store` are the objects behind these methods, or `None` while the station is not started. `events`, `on_event` and [`testerkit.channels`](python-channels-files.md) cover their use.

## Related pages

- [Channels and files](python-channels-files.md): more ways to save and read in a session.
