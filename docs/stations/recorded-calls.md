# Recorded driver calls

A recorded driver call is a reading or a setting that TesterKit saves by itself when your test calls the [driver](drivers.md), such as the value returned by `dmm.measure_dc_voltage()`.

You write nothing for it in the test. The recorded values have no limit and don't change the outcome of a test. To judge a reading, or to save it under a name of your choice, use [`verify` or `measure`](../tests/record-a-value.md).

## Recorded calls

This is the middle of [the test in Instruments](instruments.md), which sets a supply, reads a multimeter and switches the output off at the end. `psu` and `dmm` are the names of the instruments in the station file:

```python
# tests/test_rail.py (excerpt)
psu.set_voltage(5.0)
psu.set_current_limit(0.5)
psu.enable_output()
time.sleep(0.5)  # until your rail has settled
verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
```

TesterKit goes by how the method's name starts:

| Name starts with | Recorded as | Here |
|---|---|---|
| `measure_`, `read_`, `get_`, `query_`, `fetch_` | A reading: a sample in a [channel](../data/channels.md), a signal recorded over time | `3.31` in the channel `dmm.dc_voltage` |
| `set_`, `write_` | A setting: a sample in a channel, and an [event](../data/events.md), an entry in the log of what happened | `5.0` in the channel `psu.voltage`, and an `instrument.set` event |
| `configure_`, `setup_`, `init_` | A configuration: an `instrument.configured` event | |
| Anything else | Not recorded | `enable_output` |

The channel's name is the instrument's name, a dot and the method's name without its start.

What is saved:

- **A reading:** the value the method returned. A method that returns `None` leaves no sample.
- **A setting:** the first argument, or the one named `value`. The instrument may have set another value.
- **A configuration:** the arguments you pass by name. `configure_range(10, digits=6)` saves `digits` and not the `10`.

A call that ends with an error isn't recorded. Neither is a call your driver makes to itself: `measure_dc_voltage()` is recorded once, although it calls `query()` inside.

`connect`, `disconnect`, `close`, `shutdown` and `reset` are never recorded, and neither are names that start with `_`.

## Recognised libraries

Some driver libraries name things differently. When `driver` names a class that comes directly from a library TesterKit recognises, it follows that library's own style. For example, PyMeasure uses attributes in place of methods:

```python
print(dmm.voltage)      # a reading in the channel dmm.voltage
dmm.voltage_nplc = 1    # a setting: dmm.voltage_nplc, and an event
```

[Driver libraries](../reference/driver-libraries.md) lists them.

## Other drivers

For every other class, the names in the table decide. Reading an attribute such as `dmm.voltage` is then not recorded. This applies to:

- **Your own class,** also when it is built on a library's class.
- **An instrument without a driver,** where the test gets PyVISA's own object. Its `query()` and `write()` are not recorded.
- **An instrument that several [sites](../fixtures/sites.md) of a run share,** whatever its library.
- **A [mock](mocks.md),** an object that takes the place of a driver and returns the values you gave it. Its calls are recorded like real ones, and the run marks the instrument as mocked.

TesterKit gives no warning for a call it doesn't record. To have one recorded, rename the method or add one with a name from the table, or save the value in the test.

## Stored data

A step links to the channels it read. `testerkit show` prints the link under the step, shortened here:

```text
Step Results:
   0. test_rail: passed (1 measurements)
      observed dmm.dc_voltage=channel://dmm.dc_voltage?session=f89be58b
```

The samples have a time and no unit, except a returned `Waveform`, which keeps its own. A list of numbers is one sample. A setting's channel isn't linked to the step.

If a value can't be stored, you get a warning, and the call still returns its value to the test.

The same calls are recorded in a [bench session](../runs/bench-sessions.md), where a script uses the instruments without a test. Don't also save these readings with [`stream`](../tests/stream-a-signal.md), TesterKit's call for recording a signal, or each one is saved twice.

## Related pages

- [Channels](../data/channels.md): find and open the recorded signals.
- [Events](../data/events.md): the log with the settings.
- [Bring a driver](bring-a-driver.md): name your methods.
