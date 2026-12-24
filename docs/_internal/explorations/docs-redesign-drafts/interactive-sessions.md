# Use the bench from Python

A new board arrives and there is no test yet. You want to turn the supply on, read a voltage and try things. With `connect()` you get the bench's instruments in a script or a notebook, by the same names your tests use.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter. The notebook cells were run as one script on an older version, not in Jupyter. WAITS: question 8 (this title, or "Interactive sessions"). The published docs link to `examples/interactive_station.py`; it isn't linked here because it doesn't start.

## Read a voltage

You need a [station file](../set-up-the-bench/stations.md) and [drivers](../set-up-the-bench/instrument-drivers.md). Then:

```python
# scripts/bench_up.py
from testerkit import connect

with connect("bench_1") as station:
    psu = station.instrument("psu")
    dmm = station.instrument("dmm")
    try:
        psu.set_voltage(5.0)
        psu.enable_output()
        print("output:", dmm.measure_dc_voltage(), "V")
    finally:
        psu.disable_output()
```

```bash
PYTHONPATH=. python scripts/bench_up.py
```

```text
output: 3.29 V
```

`PYTHONPATH=.` lets Python find your `drivers` folder. On Windows, run `$env:PYTHONPATH = "."` in PowerShell first. Without it you get:

```text
ConfigError: instruments.psu.driver: driver 'drivers.bench.PSU' could not be loaded: No module named 'drivers'
```

> **Keep the `try` and `finally`.** Leaving `with` closes the connection. It doesn't turn the output off, because TesterKit can't know what is safe for your bench.

## In a notebook

In a [Jupyter](https://jupyter.org/install) notebook, `with` would close the bench at the end of the cell. Open and close it yourself, and start the notebook in your project folder:

```python
# first cell
from testerkit import connect

station = connect("bench_1")
station.start()
psu = station.instrument("psu")
dmm = station.instrument("dmm")
```

```python
# as many cells as you like
psu.set_voltage(5.0)
psu.enable_output()
dmm.measure_dc_voltage()
```

```python
# last cell
psu.disable_output()
station.stop()
```

Until `station.stop()`, or until you shut the notebook's kernel down, these two instruments are yours. A test on the same bench waits for them, with no message and no time limit, so it looks as if it hangs. A second script is refused at once:

```text
ResourceInUse: Resource 'TCPIP::192.168.1.101::INSTR' in use by PID 51234 (station_definition='bench_1', role='psu', …)
```

## Find the readings again

This is not a test run. Nothing is judged, and it isn't in Results. Each reading and setting is still saved, and you find them on the **Channels** and **Events** screens. `station.session_id` tells you which are yours.

To keep a judged result from a script, see [Your own test runner](../connect-other-tools/your-own-test-runner.md).

## Turn it into a test

When the readings make sense, move the same lines into a test. The names stay; TesterKit passes the instruments in:

```python
# tests/test_power_board.py
def test_output_voltage(psu, dmm, verify):
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("output_voltage", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

Turn the supply off in a [cleanup step](../build-tests/order-dependencies-and-stopping.md).

## Good to know

- **No bench?** `connect("bench_1", mock=True)` returns the values from `mock_config` in the station file.
- **A wrong name lists the right ones:** `Instrument role 'scope' not found in station 'bench_1'. Available: ['psu', 'dmm']`.
- **Stop it with Ctrl-C.** `kill <pid>` closes the instruments, and the script carries on without them.
- **Leaving out the station name** uses `default_station` from `testerkit.yaml`.

All methods are in the [connect reference](../reference/runtime/connect.md).
