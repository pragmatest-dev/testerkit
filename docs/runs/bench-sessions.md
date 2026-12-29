# Bench sessions

A bench session is a connection from your own Python code to the instruments of a [station](../stations/stations.md), without a test. For example, a script reads a multimeter ten times a second while you adjust a supply.

`testerkit.connect()` takes the address from the station's files, reserves the instrument and records its readings. To judge a unit, write a [test](../tests/tests.md) instead: a bench session has no pass or fail.

## Bench session

This works in the [`09-instrument-streaming` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/09-instrument-streaming), where a class stands in for the multimeter:

```python
from testerkit import connect

with connect("bench_01") as station:
    dmm = station.instrument("dmm")
    print(dmm.measure_voltage())
```

- `bench_01` is the station, defined in `stations/bench_01.yaml`. Without a name, `connect()` [chooses the station](../stations/stations.md#station-selection) as a test run on this computer does.
- `dmm` is the [role](../stations/roles.md) of the multimeter, its name in the station file.

On a [second bench](../stations/assets.md#station-copies), the addresses come from that bench's asset, a file about one physical bench. As in a test run, it is found by its `hostname`, the computer's name; a script can't name it another way, so an asset without one isn't used. An asset that leaves out an address raises `ConfigError` before any instrument is connected, also with `mock=True`.

[Use the bench from Python](use-the-bench.md) has a whole script.

The `with` block is one [session](../data/sessions.md), the period in which a program uses TesterKit. It has a session ID but no [run](runs.md), so it isn't listed by `testerkit runs`.

## Instruments

`station.instrument("dmm")` connects the instrument and gives you your [driver](../stations/drivers.md). Asking for the same role again gives the same one. A role that isn't in the station file is an error:

```text
KeyError: "Instrument role 'psu' not found in station 'bench_01'. Available: ['dmm']"
```

At the end of the block, also after an error, Ctrl-C, `kill` or, on Linux, a closed terminal, TesterKit calls `disconnect()` on each connected driver, or `close()` if it has no `disconnect()`. `kill` interrupts the script where it is, as Ctrl-C does: a `finally` in the script runs while the instruments are still connected, nothing after the `with` block runs, and the exit code isn't 0. **An output stays on unless your driver or your script switches it off.** A process ended with `kill -9` or in the Windows Task Manager disconnects nothing.

`connect("bench_01", mock=True)` replaces every instrument with a [mock](../stations/mocks.md), an object that takes the place of a driver and returns the values you gave it. Without `mock`, a script follows the same settings as a test run: `TESTERKIT_MOCK_INSTRUMENTS`, the `default_profile` (or the one in `TESTERKIT_TEST_PROFILE`), then `mock_instruments` in `testerkit.yaml`. `mock=False` uses the real instruments, except a role with `mock: true` in the station file.

Inside a test run, and in a script that a run starts, `connect()` uses what the run uses. Leave `mock` out: a different value raises `ConfigError` before any instrument is connected.

## Recorded data

TesterKit records what you do through the driver, with the session ID. Each `measure_voltage()` above adds a sample to the [channel](../data/channels.md) `dmm.voltage`, a signal recorded over time. Which calls are recorded depends on the driver: see [Recorded driver calls](../stations/recorded-calls.md).

To record a value that no instrument gave you, name the channel yourself:

```python
station.observe("ambient_temp", 23.5, unit="degC")
```

`station.observe` also takes a [waveform](../tests/waveforms.md), as `observe` does in a test. The channel keeps its samples, sample interval, start time, unit and attributes. A `unit=` that differs from the waveform's own unit raises `ValueError`.

`channels.stream`, after `from testerkit import channels`, records a series of your own values: see [Stream a signal](../tests/stream-a-signal.md). Don't use it for readings that TesterKit already records, or each one is saved twice.

A [file](../data/files.md) goes into the session of the block:

```python
from testerkit import files

files.write("notes", b"Fan off")
```

## Test-only functions

`verify`, `measure`, `observe` and `stream`, the functions that record values in a test, work only while a test runs. In a bench session they stop with an error that begins:

```text
RuntimeError: No active TesterKit context.
```

Use `station.observe` and `channels.stream` to record. To compare a value with a limit and save the result, write a test.

## Reservation

**Protected by default:** `station.instrument()` [reserves](../stations/reservation.md) the instrument and then connects it, so your script is the only TesterKit program that talks to it until the session ends. A test on the same computer that needs it waits until then. If another program has it, your script stops before the driver is opened, at every request until the other program lets go:

```text
testerkit.instruments.locks.ResourceInUse: Resource 'TCPIP::192.168.1.102::INSTR' in use by PID 1288471 (station_definition='bench_01', role='dmm', since 2026-12-26T03:29:05.076814+00:00)
```

- **To wait instead,** set a time in seconds: `station.instrument("dmm", timeout=30)`.
- **To connect without reserving,** pass `reserve=False`. Your program then has to agree on access by itself: nothing stops it from changing a setting during a test. `with station.reservation("dmm"):` reserves it for a few lines, and a later `station.instrument("dmm")` reserves it until the session ends. If another program has it, that call raises `ResourceInUse` and the instrument stays connected.

Mocks are not reserved.

## Related pages

- [Use the bench from Python](use-the-bench.md): connect, read and watch, step by step.
- [Sessions](../data/sessions.md): how sessions and runs relate.
- [connect](../reference/python-connect.md): every argument and method.
