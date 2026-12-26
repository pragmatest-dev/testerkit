# Instrument definitions

An instrument definition is a file that describes one model of instrument, such as the Keysight Technologies 34461A multimeter. It says what the model is called and, if you add it, what the model can measure or supply. It lives in the project's `instruments/` folder.

Without a definition, TesterKit knows only what the [station file](stations.md) says about an instrument: its address and its driver. It can't tell whether the right model answers there, or whether the instrument can measure what a part needs. A test that only takes readings [doesn't need one](#minimum-definition).

## Definition

This is a complete definition:

```yaml
# instruments/keysight_technologies_34461a.yaml
manufacturer: Keysight Technologies
model: "34461A"
type: dmm
```

The file name without `.yaml`, `keysight_technologies_34461a`, is the definition's id. An instrument in the station file names it with `definition`:

```yaml
# stations/bench_01.yaml
name: Bench 01
instruments:
  dmm:
    definition: keysight_technologies_34461a
    driver: drivers.bench.DMM
    resource_name: "TCPIP0::192.168.1.102::inst0::INSTR"
```

`dmm` under `instruments` is the [role](roles.md), the name tests use. `driver` is your own Python class for the instrument, and `resource_name` is its [address](addresses.md). Replace the address with your own.

A definition describes the model, so two meters of the same model share one. The serial number and calibration of each meter belong in its [asset](assets.md).

A file whose name starts with `_` or contains `.variants.` is left out of the list of definitions and of [matching](matching.md).

The file can be in a subfolder of `instruments/`, but its name must be unique in the project. A name without a file is an error, shown here with the path shortened:

```text
stations/bench_01.yaml: instruments.dmm.definition: there is no instrument definition 'nosuch'
  Fix: name a file in the project's instruments/ (its file name without .yaml)
```

## Type

`type` is the kind of instrument, such as `dmm`, `psu` or `oscilloscope`. The type is a category, and the definition is one model in it. A role with a `definition` needs no `type` of its own.

TesterKit has a [list of types](../reference/instrument-file.md), and any other word is accepted too. A few common synonyms are replaced, with a warning:

```text
ConfigWarning: instrument type 'scope' is a synonym; read as 'oscilloscope'
```

## Generic templates

TesterKit comes with generic definitions to copy, and with none for a vendor's model. This copies the one for a multimeter:

```bash
testerkit instrument new --from generic_dmm
```

```text
Created instruments/generic_dmm.yaml
```

This is the start of the file:

```yaml
# instruments/generic_dmm.yaml
manufacturer: Generic
model: ""  # a template names no model; set it to the instrument you connect
name: Generic Digital Multimeter
description: General-purpose DMM for DC/AC voltage, current, and resistance measurement
type: dmm
```

The [channels and capabilities](capabilities.md) follow. **The ranges in a template aren't those of your instrument.** Replace them with the ones in its datasheet, as [Write a definition](write-a-definition.md) shows. While `model` is empty, TesterKit doesn't check which model answers.

TesterKit uses a template only after you copy it into your project. A command with an unknown name lists the templates there are.

## Definition uses

| What TesterKit does | What it reads |
|---|---|
| [Checks the model](identity-checks.md) when a run connects the instrument | `model` |
| Finds the instrument's [asset](assets.md), with its calibration | the definition's name, and the serial number |
| [Matches](matching.md) stations to a part | `capabilities` |
| Checks [instrument coverage](../profiles/policies.md#instrument-coverage), if the phase asks for it | `bands` in the capabilities |
| Chooses the driver, if the role has none | `driver` |

The optional `datasheet` names the document the file was [compared with](write-a-definition.md#file-check).

## Minimum definition

A role with a `type`, a `driver` and an address works without a definition. Add one when you want any of the uses above. For the model check and the asset, the three lines at the top of this page are enough. Matching needs capabilities.

[`testerkit station setup`](set-up-a-station.md) writes such a short definition for each model it finds that has none.

## Related pages

- [Write a definition](write-a-definition.md): from a datasheet to a file.
- [Capabilities](capabilities.md): what an instrument can measure or supply.
- [Identity checks](identity-checks.md): what happens when another model answers.
- [Base definitions](../configuration/base-definitions.md): a definition built on another.
- [Instrument definition file](../reference/instrument-file.md): every setting.
