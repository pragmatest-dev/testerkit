# Identity checks

An identity check compares what an instrument says about itself with what your files say should be there. For example, the station file expects a 34461A multimeter, and a power supply answers at its address.

The [station file](stations.md) says where an instrument is, and only the instrument can say which one it is. Without the check, a run could take its readings from another instrument after a change of cabling or addresses.

## Check

The role `dmm`, the multimeter's name on this bench, has a `definition`:

```yaml
# stations/bench_01.yaml
name: Bench 01
instruments:
  dmm:
    definition: keysight_technologies_34461a
    driver: drivers.bench.DMM
    resource_name: "TCPIP0::192.168.1.102::inst0::INSTR"
```

The [definition](instrument-definitions.md) is a file that describes the model:

```yaml
# instruments/keysight_technologies_34461a.yaml
manufacturer: Keysight Technologies
model: "34461A"
type: dmm
```

When a run connects `dmm`, before the first test, TesterKit reads the model from the [driver](drivers.md#reported-identity), your class for the instrument. If the driver doesn't give a manufacturer together with a model or a serial number, TesterKit sends `*IDN?` through the driver's `query()`.

It compares:

- **The model** with `model` in the definition.
- **The serial number** with `serial_number` in the station file, if you [set one](#pinned-serial).

Capital letters and spaces at the ends don't matter. Everything else does, so write the model exactly as the instrument reports it. The manufacturer is saved and not compared.

A role without a definition and without a serial number isn't checked. What it reports is still saved with the run. A [mock](mocks.md), an object that takes the place of a driver and returns the values you gave it, isn't checked either.

The check is made once, at connection. An instrument swapped later in the run isn't noticed.

## Mismatch

A clear difference stops the run, in every [phase](../profiles/phases.md) of testing, development included. No test runs:

```text
ERROR: dmm: the instrument at 'TCPIP0::192.168.1.101::inst0::INSTR' is not the one the role declares (model: expected '34461A', found 'E36312A'). Fix: point the role's resource_name at the right instrument, or correct the definition's model / the role's serial_number.
```

Here the address of `dmm` was the supply's. TesterKit has sent the supply only `*IDN?` and whatever your driver sends when it is created, connects and disconnects. So change no settings in `connect()` or `disconnect()`: both can reach the wrong instrument.

If a test asks for an instrument while it runs, with TesterKit's fixture `instrument`, as in `instrument("dmm")`, the check comes at that moment. That test fails and the run ends there.

## Unclear identity

A difference stops a run only if the identity is clear, which means one of these:

- **The driver has `manufacturer` and `model`** as attributes.
- **The reply to `*IDN?` has the four standard fields,** with a manufacturer and a model.

Drivers come from many libraries, and an attribute named `model` or `serial` can mean something else, such as a port. TesterKit doesn't stop a run on such a guess. The run goes on, with a warning:

```text
UserWarning: dmm: could not query instrument identity, so the declared model / serial number was not verified (it may have answered serial number '/dev/ttyUSB0')
```

You get the first part of the warning alone if the driver reports nothing, or if the instrument doesn't answer `*IDN?`.

**After this warning, the run can be using the wrong instrument.** No phase refuses it by default. A phase that turns on [`instruments_in_calibration`](calibration.md#phase-policy) refuses it if no serial number is known either. [Bring a driver](bring-a-driver.md#identity-methods) shows how to make a driver report its identity.

## Pinned serial

A second 34461A passes the check of the model. To accept only one particular meter, add its serial number to the role:

```yaml
# stations/bench_01.yaml
name: Bench 01
instruments:
  dmm:
    definition: keysight_technologies_34461a
    driver: drivers.bench.DMM
    resource_name: "TCPIP0::192.168.1.102::inst0::INSTR"
    serial_number: "MY53000001"
```

Put a serial number made only of digits in quotes, because YAML reads it as a number. When the other meter answers, the run stops:

```text
ERROR: dmm: the instrument at 'TCPIP0::192.168.1.102::inst0::INSTR' is not the one the role declares (serial number: expected 'MY53000001', found 'MY53000002'). Fix: point the role's resource_name at the right instrument, or correct the definition's model / the role's serial_number.
```

If the instrument doesn't report a serial number, TesterKit saves the one you wrote with the run and uses the [calibration](calibration.md) of that instrument, whose [asset](assets.md#asset-lookup) must have exactly this number, including upper and lower case. After a swap, both are then wrong, and only the warning above tells you.

Without a pinned serial number, any instrument of the right model is accepted, and the run saves the serial number that it reports.

## Related pages

- [Assets](assets.md): the file for one physical instrument, found by its serial number.
- [Drivers](drivers.md): what a driver may report.
- [Instrument definitions](instrument-definitions.md): the file with the model.
