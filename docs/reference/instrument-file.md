# Instrument definition file

Every key of an instrument definition, `instruments/<id>.yaml`.

<!-- GENERATED:instrument-file-example:start -->
```yaml
# examples/07-profiles/instruments/generic_dmm.yaml - first entry of each key
manufacturer: Generic
model: ""  # a template names no model; set it to the instrument you connect
name: Generic Digital Multimeter
description: General-purpose DMM for DC/AC voltage, current, and resistance measurement
type: dmm
channels:
  '1':
    terminals:
    - hi
    - lo
    connector: binding_post
    ground: shared
capabilities:
- function: dc_voltage
  direction: input
  signals:
    voltage:
      range:
        low: 0.001
        high: 1000
        unit: V
```
<!-- GENERATED:instrument-file-example:end -->

<!-- GENERATED:instrument-file:start -->
## Definition keys

See [Instrument definitions](../stations/instrument-definitions.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="attributes"></a>`attributes` | map of name to [attribute keys](#attribute-keys) | `{}` |  | Fixed properties from the datasheet, such as a bandwidth, by name; nothing compares them. |
| <a id="base"></a>`base` | text |  |  | Instrument definition that this one builds on: it takes over everything that this file doesn't change. |
| <a id="capabilities"></a>`capabilities` | list of [capability keys](#capability-keys) | `[]` |  | What the instrument can measure or supply, to check whether it fits a part. |
| <a id="channels"></a>`channels` | map of name to [channels](#channels) | `{}` |  | Channels of the instrument, by the name that its driver uses. |
| <a id="datasheet"></a>`datasheet` | text |  |  | Path or web address of the datasheet. |
| <a id="description"></a>`description` | text |  |  | What the instrument is, as free text. |
| <a id="driver"></a>`driver` | text |  |  | Driver used for a role that names none, as a Python import path such as `drivers.my_dmm.MyDMM`. |
| <a id="form_factor"></a>`form_factor` | text |  |  | Build of the instrument, such as `bench` or `pxi`, as a note. |
| <a id="interfaces"></a>`interfaces` | list of text | `[]` |  | Connections that the instrument has, such as `usb` or `lan`, as a note. |
| <a id="manufacturer"></a>`manufacturer` | text | required |  | Manufacturer of the instrument. |
| <a id="model"></a>`model` | text | required |  | Model of the instrument; the connected instrument must report this model. |
| <a id="name"></a>`name` | text | `manufacturer` and `model` |  | Name shown to people; left out, the manufacturer and the model. |
| <a id="revision"></a>`revision` | text |  |  | Revision of the datasheet or hardware that this file describes. |
| <a id="type"></a>`type` | text | required |  | Kind of instrument, such as `dmm` or `psu`; a kind of your own is allowed. |

## Channels

See [Instrument definitions](../stations/instrument-definitions.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="connector"></a>`connector` | text |  | [connectors](value-lists.md#connectors) | Kind of connector, as a note. |
| <a id="connector_pins"></a>`connector_pins` | map of name to whole number or text or list of whole number or text |  |  | Pins or contacts of each terminal in the connector: one, or a list of them, as a note. |
| <a id="ground"></a>`ground` | text | `shared` | `floating`, `shared`, `earth` | How the ground of the channel is connected to the other channels and to earth. |
| <a id="label"></a>`label` | text |  |  | Name of the channel on the front panel, such as `6V/5A Output`. |
| <a id="optional"></a>`optional` | true or false | `false` |  | True for a channel that only some versions of the instrument have, as a note. |
| <a id="terminals"></a>`terminals` | list of text | `[]` | [terminals](value-lists.md#terminals) | Terminals of the channel, such as `hi` and `lo`. |

## Capabilities

### Capability keys

See [Capabilities](../stations/capabilities.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="capability-keys-attributes"></a>`attributes` | map of name to [attribute keys](#attribute-keys) | `{}` |  | Fixed properties of the function, by name; nothing compares them. |
| <a id="bands"></a>`bands` | list of [band keys](#band-keys) | `[]` |  | Values, ranges and accuracy, each for its conditions; a part's limits come from here. |
| <a id="capability-keys-channels"></a>`channels` | text or list of text | `[]` |  | Channels that can do this: one name or a list of names; left out, the instrument as a whole. |
| <a id="conditions"></a>`conditions` | map of name to [condition keys](#condition-keys) | `{}` |  | Conditions under which the values hold, by name, such as `temperature`. |
| <a id="controls"></a>`controls` | map of name to [control keys](#control-keys) | `{}` |  | Settings that belong to the function, by name, such as `bandwidth`. |
| <a id="direction"></a>`direction` | text | required | `input`, `output`, `bidir`, `transform` | Direction of the signal, seen from the part or instrument that the file describes. |
| <a id="function"></a>`function` | text | required | [functions](value-lists.md#functions) | What is measured or supplied, such as `dc_voltage`. |
| <a id="readback"></a>`readback` | true or false | `false` |  | True for a meter that is built into a supply and reads back its own output. |
| <a id="signals"></a>`signals` | map of name to [signal keys](#signal-keys) | `{}` |  | Signals of the function, by name, with the range and accuracy that are compared to find a fitting instrument. |
| <a id="unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of the values in `bands`. |

### Signal keys

See [Capabilities](../stations/capabilities.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="accuracy"></a>`accuracy` | [accuracy keys](#accuracy-keys) |  |  | Accuracy of the signal over the whole range, where no band says otherwise. |
| <a id="signal-keys-bands"></a>`bands` | list of [band keys](#band-keys) |  |  | Accuracy, resolution or range that holds only under some conditions. |
| <a id="qualifier"></a>`qualifier` | text |  | `guaranteed`, `typical`, `nominal`, `supplemental` | How binding the datasheet value is, as a note. |
| <a id="range"></a>`range` | [range keys](#range-keys) |  |  | Range that the signal covers. |
| <a id="resolution"></a>`resolution` | [resolution keys](#resolution-keys) |  |  | Resolution of the signal over the whole range, where no band says otherwise. |
| <a id="signal-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of the signal. |
| <a id="value"></a>`value` | number |  |  | One fixed value, for a signal without a range. |

### Condition keys

See [Capabilities](../stations/capabilities.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="condition-keys-bands"></a>`bands` | list of [band keys](#band-keys) |  |  | Ranges of this condition that hold only under other conditions. |
| <a id="default"></a>`default` | number or text or true or false |  |  | Value that is assumed when the part states none. |
| <a id="options"></a>`options` | list of number or text or true or false |  |  | Values of the condition with which the values hold. |
| <a id="condition-keys-range"></a>`range` | [range keys](#range-keys) |  |  | Range of the condition within which the values hold. |
| <a id="condition-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of the condition. |

### Control keys

See [Capabilities](../stations/capabilities.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="control-keys-bands"></a>`bands` | list of [band keys](#band-keys) |  |  | Ranges of the setting that hold only under some conditions. |
| <a id="control-keys-default"></a>`default` | number or text or true or false |  |  | Value that is assumed when the part states none. |
| <a id="control-keys-options"></a>`options` | list of number or text or true or false |  |  | Values that the setting can take. |
| <a id="control-keys-range"></a>`range` | [range keys](#range-keys) |  |  | Range in which the setting can be adjusted. |
| <a id="control-keys-resolution"></a>`resolution` | [resolution keys](#resolution-keys) |  |  | Smallest step in which the setting can be adjusted. |
| <a id="control-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of the setting. |

### Attribute keys

See [Capabilities](../stations/capabilities.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="attribute-keys-bands"></a>`bands` | list of [band keys](#band-keys) |  |  | Values of the property that hold only under some conditions. |
| <a id="attribute-keys-options"></a>`options` | list of number or text or true or false |  |  | Values that the property can have. |
| <a id="attribute-keys-qualifier"></a>`qualifier` | text |  | `guaranteed`, `typical`, `nominal`, `supplemental` | How binding the datasheet value is, as a note. |
| <a id="attribute-keys-range"></a>`range` | [range keys](#range-keys) |  |  | Range of the property. |
| <a id="attribute-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of the property. |
| <a id="attribute-keys-value"></a>`value` | number or text or true or false |  |  | Value of the property. |

## Ranges and accuracy

### Range keys

See [Capabilities](../stations/capabilities.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="comparator"></a>`comparator` | text | `GELE` | `EQ`, `NE`, `LT`, `LE`, `GT`, `GE`, `GELE`, `GELT`, `GTLE`, `GTLT` | Which ends belong to the range: `GELE` includes both. |
| <a id="high"></a>`high` | number |  |  | Highest value; left out, there is no upper end. |
| <a id="low"></a>`low` | number |  |  | Lowest value; left out, there is no lower end. |
| <a id="range-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of `low` and `high`. |

### Accuracy keys

See [Measurement confidence](../limits/measurement-confidence.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="absolute"></a>`absolute` | number |  |  | Fixed part of the error, in `unit`. |
| <a id="pct_range"></a>`pct_range` | number |  |  | Part of the error that depends on the range, in % of the range. |
| <a id="pct_reading"></a>`pct_reading` | number |  |  | Part of the error that grows with the reading, in % of the reading. |
| <a id="accuracy-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of `absolute`; left out, the unit of the value. |

### Resolution keys

See [Capabilities](../stations/capabilities.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="bits"></a>`bits` | whole number |  |  | Resolution in bits, for a converter. |
| <a id="digits"></a>`digits` | number |  |  | Resolution in display digits, such as `6.5`. |
| <a id="resolution-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of `value`; left out, the unit of the signal. |
| <a id="resolution-keys-value"></a>`value` | number |  |  | Smallest step that can be told apart, in `unit`. |

## Bands

### Band keys

See [Bands](../limits/bands.md).

A `when` entry is a value, a list of values, or a mapping of range, single value or value list keys.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="band-keys-accuracy"></a>`accuracy` | [accuracy keys](#accuracy-keys) |  |  | Accuracy that applies under these conditions. |
| <a id="band-keys-qualifier"></a>`qualifier` | text |  | `guaranteed`, `typical`, `nominal`, `supplemental` | How binding the datasheet value is, as a note. |
| <a id="band-keys-range"></a>`range` | [range keys](#range-keys) |  |  | Range that applies under these conditions. |
| <a id="band-keys-resolution"></a>`resolution` | [resolution keys](#resolution-keys) |  |  | Resolution that applies under these conditions. |
| <a id="band-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of the band's values; left out, the unit of the entry that holds the band. |
| <a id="band-keys-value"></a>`value` | number or text |  |  | Expected value under these conditions. |
| <a id="when"></a>`when` | map of name to [range keys](#range-keys) or [single value keys](#single-value-keys) or [value list keys](#value-list-keys) or text or number or true or false or list of text or number or true or false | `{}` |  | Conditions under which the band applies: a value, a list or a range for each condition. |

### Single value keys

See [Bands](../limits/bands.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="single-value-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of `value`. |
| <a id="single-value-keys-value"></a>`value` | number | required |  | The one value that is meant. |

### Value list keys

See [Bands](../limits/bands.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="value-list-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of the values. |
| <a id="values"></a>`values` | list of text or number or true or false | required |  | The values that are meant; one of them is enough. |
<!-- GENERATED:instrument-file:end -->
