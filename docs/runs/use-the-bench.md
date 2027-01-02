# Use the bench from Python

At the end you have a script that reads an instrument, and a live chart of the readings in your browser. You need a project with a [station file](../stations/set-up-a-station.md). [Bench sessions](bench-sessions.md) explains what a connection does.

The steps use the [`09-instrument-streaming` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/09-instrument-streaming). Its `DMM` driver is a mock class that makes up readings and opens no connection, so the address in its station file reaches no instrument. With your own driver, check the address first: the script controls whatever instrument answers there.

## Connection

Save this file in the project folder, beside `testerkit.yaml`:

```python
# monitor.py
import time

from testerkit import channels, connect

with connect("bench_01") as station:
    dmm = station.instrument("dmm")
    with channels.stream("dmm.voltage", instrument_role="dmm") as recording:
        for _ in range(600):
            volts = dmm.measure_voltage()
            recording.write(volts)
            print(f"{volts:.3f} V")
            time.sleep(0.1)
```

`bench_01` is the name of the station file in `stations/`, `dmm` is a role in it, and `measure_voltage` is a method of your driver.

Python looks for your `drivers` folder beside the script. If you save the script in a subfolder such as `scripts/` and start it from the project folder, it stops with:

```text
testerkit.config_errors.ConfigError: instruments.dmm.driver: driver 'drivers.DMM' could not be loaded: No module named 'drivers'
```

## Reading

Start the script in the project folder. It reads for a minute, and Ctrl-C ends it earlier:

```text
$ python monitor.py
3.296 V
3.300 V
3.296 V
```

A `ConfigWarning` above the readings says that the multimeter has no calibration record.

Each reading is also saved, in the [channel](../data/channels.md) `dmm.voltage`, because the script writes it there. A call to your driver alone saves nothing.

## Live view

While the script runs, start the operator screens in a second terminal, in the same project folder:

```bash
testerkit serve
```

Open `http://localhost:8000/channels/dmm.voltage`. The page shows **live** beside the name, and the chart grows as readings arrive. They stay there after the script ends. [Channels](../operator-ui/channels.md) describes the page.

A second Python program can follow the readings too. The example has one:

```text
$ python scripts/live_dmm_reader.py
Reading dmm.voltage live for 30s (run live_dmm_monitor.py to produce).
  live:   +  1 samples (total 1), newest=3.2577790392778283
  latest: 3.2536885934249624   (the gauge value)
```

The message names the example's own script; your `monitor.py` does the same job.

The reader uses `testerkit.channels.live`, which delivers every sample, and `testerkit.channels.latest`, which delivers the newest. It doesn't connect to the multimeter, so the reservation of your script doesn't stop it. For a screen of your own, see [Custom pages](../operator-ui/custom-pages.md).

## End of session

The end of the `with` block disconnects the multimeter and ends its reservation. It doesn't switch outputs off. If your script turns a supply on, turn it off in a `finally` inside the block:

```python
with connect("bench_01") as station:
    psu = station.instrument("psu")
    try:
        psu.set_voltage(3.3)
        psu.set_current_limit(0.5)
        psu.enable_output()
        input("Measure, then press Enter to switch off.")
    finally:
        psu.disable_output()
```

This needs a role `psu` in your station file. The `psu` methods stand for those of your own driver, and 3.3 V and 0.5 A for what your unit needs.

In a notebook, where the work is spread over several cells, connect without `with`:

```python
import testerkit

station = testerkit.connect("bench_01")
dmm = station.instrument("dmm")
dmm.measure_voltage()
```

The multimeter stays reserved, and tests that need it wait, until you run `station.stop()` or the notebook's Python process ends. **Neither switches an output off:** do that first.

## Related pages

- [Bench sessions](bench-sessions.md): recorded data, reservation and what doesn't work without a test.
- [Read channel data](../data/read-channel-data.md): get the saved readings back.
