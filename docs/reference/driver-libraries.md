# Driver libraries

TesterKit records the calls your test makes to an instrument's driver. For a class that comes directly from one of these libraries, it follows the library's own way of naming things. [Recorded driver calls](../stations/recorded-calls.md) explains what is recorded and where it goes. TesterKit doesn't install any of the libraries.

## Libraries

The library is recognised by the package of the class you name under `driver` in the [station file](station-file.md). `pymeasure.instruments.agilent.Agilent34410A`, for example, comes from `pymeasure`.

The style says how the library names a reading: by an attribute, by SCPI text or by a method.

| Style | Packages |
|---|---|
| attributes | `pymeasure`, `instruments` (InstrumentKit), `instrumental`, `ivi`, `slave`, `lantz`, `qcodes`, `tm_devices` |
| SCPI text | `pyvisa`, `vxi11`, `RsInstrument`, `easy_scpi`, `tm_devices` |
| NI modules | `nidaqmx`, `niscope`, `nidcpower`, `nidmm`, `nifgen`, `niswitch`, `nidigital` |
| motion | `thorlabs_apt`, `thorlabs_apt_device`, `zaber_motion`, `pipython` |
| Modbus registers | `pymodbus` |
| Ophyd devices | `ophyd` |

`yaqc`, `epics`, `lakeshore`, `seabreeze`, `zhinst`, `dwfpy`, `picosdk` and `pylablib` are known by name, but their calls are recorded like those of [any other class](#fallback).

**MinimalModbus isn't recognised.** Its methods are recorded by their names, and the saved setting of `write_register(24, 95)` is 24, the address. Write a class of your own around it, with a method such as `set_temperature(value)`.

## Recorded calls

The channel's name begins with the instrument's [role](../stations/roles.md) and a dot, for example `dmm.voltage`. In these examples it is left out.

| Style | Your code | Recorded as |
|---|---|---|
| attributes | `dmm.voltage` | reading `voltage` |
| | `psu.voltage = 5.0` | setting `voltage` |
| SCPI text | `query("MEAS:VOLT:DC?")` | reading `meas_volt_dc` |
| | `write("VOLT 3.3")` | setting `volt`, the text `3.3` |
| | `write_float("SOUR:POW", -10.0)` | setting `sour_pow`, −10 |
| | `read()` | reading `raw_read` |
| NI-DAQmx | `read()`, `write(2.0)` | reading or setting `data` |
| other NI modules | `read()`, `fetch()`, `measure()` | reading with the method's name |
| | `write_waveform(…)`, `send_software_trigger()` | setting with the method's name |
| | `configure_…`, `commit()`, `abort()`, `self_test()`, `self_cal()` | configuration |
| motion | `move_absolute(5)` | setting `position` |
| | `get_position()` | reading `position` |
| Modbus registers | `write_register(24, 95)` | setting `write_register`, 95 |
| Ophyd | `read()` | one reading for each name it returns |
| | `set(4)`, `put(4)` | setting `setpoint` |

- **Attributes:** methods with a name such as `measure_…` are recorded too, as for any other class.
- **SCPI text:** a command without a value, such as `*RST`, is a setting without a value. With RsInstrument and `easy_scpi`, the value of `write("VOLT 3.3")` or `write_str("SOUR:POW -10")` is missing; use `write_float` of RsInstrument. `read()` is recorded only for `pyvisa` and `vxi11`.
- **Modbus registers:** a read method of PyModbus returns an object, which can't be saved. You get a warning, and your test still gets the object. Save the register's value with [`measure` or `verify`](../tests/record-a-value.md).
- **Parts of a driver:** a call on an object inside the driver, such as `task.timing.cfg_samp_clk_timing(1000)` of NI-DAQmx, isn't recorded.
- **Not recorded:** `start()`, `stop()`, `close()` and `wait_until_done()` of NI-DAQmx, `initiate()`, `close()` and `reset()` of the other NI modules, and `stop()` of a motion controller.

## Fallback

Every other class is recorded [by the names of its methods](../stations/recorded-calls.md#recorded-calls), such as `measure_…` and `set_…`. This is also so for your own class built on a class of a library above. To have a reading of it recorded, add a method such as `measure_voltage()`.

To add a library, a Python package can bring its own rules. [Extension points](../integrations/extension-points.md) lists where your code can join in.
