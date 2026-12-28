# Part file

Every key of a part file, `parts/<id>.yaml`.

<!-- GENERATED:part-file-example:start -->
```yaml
# examples/07-profiles/parts/buck_3v3.yaml - first entry of each key
part_number: DEMO-BUCK-3V3
name: Demo 3.3 V Buck Converter
revision: A
description: 5 V to 3.3 V buck converter, 500 mA max.
pins:
  TP_VIN:
    designator: TP1
    net: VIN_5V
    type: power
characteristics:
  input_voltage:
    function: dc_voltage
    direction: input
    unit: V
    pin: TP_VIN
    bands:
      - nominal: 5.0
```
<!-- GENERATED:part-file-example:end -->

<!-- GENERATED:part-file:start -->
## Part keys

See [Parts](../parts/parts.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="base"></a>`base` | text |  |  | Part definition that this one builds on: it takes over everything that this file doesn't change. |
| <a id="characteristics"></a>`characteristics` | map of name to [characteristics](#characteristics) | `{}` |  | What the part must do, by name: each one gives values with their limits and conditions. |
| <a id="datasheet"></a>`datasheet` | text |  |  | Path or web address of the datasheet, as a note. |
| <a id="description"></a>`description` | text |  |  | What the part is, as free text. |
| <a id="driver"></a>`driver` | text |  |  | Driver that tests use to talk to the unit, as a Python import path such as `drivers.my_board.MyBoard`. |
| <a id="name"></a>`name` | text | the file name |  | Name shown to people; left out, the file name. |
| <a id="part_number"></a>`part_number` | text | the file name |  | Part number that is saved with each run; left out, the file name. |
| <a id="pins"></a>`pins` | map of name to [pins](#pins) | `{}` |  | Pins of the part, by the name that fixtures and tests use. |
| <a id="revision"></a>`revision` | text |  |  | Revision that this file is for; a file without one is used for all revisions that have no file of their own. |
| <a id="schematic"></a>`schematic` | text |  |  | Path or web address of the schematic, as a note. |
| <a id="signal_groups"></a>`signal_groups` | map of name to [group keys](#group-keys) | `{}` |  | Buses of the part, by name. |

## Pins

See [Pins](../parts/pins.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="pins-description"></a>`description` | text |  |  | What the pin is, as free text. |
| <a id="designator"></a>`designator` | text | required |  | Marking of the pin on the board or in the schematic, such as `J1.1` or `TP5`. |
| <a id="net"></a>`net` | text |  |  | Net of the pin in the schematic; pins with the same net are one electrical point. |
| <a id="type"></a>`type` | text | `signal` | `signal`, `ground`, `power`, `reference` | What the pin carries. |

## Signal groups

### Group keys

See [Signal groups](../parts/signal-groups.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="group-keys-description"></a>`description` | text |  |  | What the bus is for, as free text. |
| <a id="parameters"></a>`parameters` | map of name to any value | `{}` |  | Settings of the bus, such as its speed, as a note; nothing checks them. |
| <a id="protocol"></a>`protocol` | text | required |  | Protocol of the bus, such as `i2c` or `spi`, as free text. |
| <a id="signals"></a>`signals` | list of [signal keys](#signal-keys) | `[]` |  | Pins of the bus, with what each one does. |

### Signal keys

See [Signal groups](../parts/signal-groups.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="index"></a>`index` | whole number |  |  | Number of the bit, for a signal with several pins. |
| <a id="pin"></a>`pin` | text | required |  | Pin that carries the signal, by its name under `pins`. |
| <a id="role"></a>`role` | text | required |  | What the signal does on the bus, such as `clock` or `data`. |

## Characteristics

See [Characteristics](../parts/characteristics.md).

An entry names at least one of `pin`, `pins`, `net` and `signal_group`.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="attributes"></a>`attributes` | map of name to [attribute keys](instrument-file.md#attribute-keys) | `{}` |  | Fixed properties of the function, by name; nothing compares them. |
| <a id="bands"></a>`bands` | list of [band keys](#band-keys) | `[]` |  | Limits, targets and accuracy, each for its conditions; a part's limits come from here. |
| <a id="conditions"></a>`conditions` | map of name to [condition keys](instrument-file.md#condition-keys) | `{}` |  | Conditions under which the values hold, by name, such as `temperature`. |
| <a id="controls"></a>`controls` | map of name to [control keys](instrument-file.md#control-keys) | `{}` |  | Settings that belong to the function, by name, such as `bandwidth`. |
| <a id="datasheet_ref"></a>`datasheet_ref` | text |  |  | Where the value stands in the datasheet; saved with each measurement of the characteristic. |
| <a id="direction"></a>`direction` | text | required | `input`, `output`, `bidir`, `transform` | Direction of the signal, seen from the part or instrument that the file describes. |
| <a id="function"></a>`function` | text | required | [functions](value-lists.md#functions) | What is measured or supplied, such as `dc_voltage`. |
| <a id="characteristics-net"></a>`net` | text |  |  | Net where the characteristic is measured, in place of a pin. |
| <a id="characteristics-pin"></a>`pin` | text |  |  | Pin where the characteristic is measured, by its name under `pins`. |
| <a id="characteristics-pins"></a>`pins` | text or list of text | `[]` |  | Several pins with the same characteristic, as a list or a range such as `GPIO[0:7]`. |
| <a id="signal_group"></a>`signal_group` | text |  |  | Bus that the characteristic belongs to, by its name under `signal_groups`. |
| <a id="characteristics-signals"></a>`signals` | map of name to [signal keys](instrument-file.md#signal-keys) | `{}` |  | Signals of the function, by name, with the range and accuracy that are compared to find a fitting instrument. |
| <a id="unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of the values in `bands`. |

## Bands

### Band keys

See [Bands](../limits/bands.md).

A `when` entry is a value, a list of values, or a mapping of range, single value or value list keys.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="accuracy"></a>`accuracy` | [accuracy keys](instrument-file.md#accuracy-keys) |  |  | Accuracy that applies under these conditions. |
| <a id="high"></a>`high` | number |  |  | Maximum in the datasheet; the upper end of the limit. |
| <a id="low"></a>`low` | number |  |  | Minimum in the datasheet; the lower end of the limit. |
| <a id="nominal"></a>`nominal` | number or text |  |  | Value that the design aims at; judges only together with a tolerance or an accuracy. |
| <a id="resolution"></a>`resolution` | [resolution keys](instrument-file.md#resolution-keys) |  |  | Resolution that applies under these conditions. |
| <a id="typical"></a>`typical` | number or text |  |  | What most units show, as a note; it never judges. |
| <a id="band-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of the band's values; left out, the unit of the entry that holds the band. |
| <a id="when"></a>`when` | map of name to [range keys](instrument-file.md#range-keys) or [single value keys](#single-value-keys) or [value list keys](#value-list-keys) or text or number or true or false or list of text or number or true or false | `{}` |  | Conditions under which the band applies: a value, a list or a range for each condition. |

### Single value keys

See [Bands](../limits/bands.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="single-value-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of `value`. |
| <a id="value"></a>`value` | number | required |  | The one value that is meant. |

### Value list keys

See [Bands](../limits/bands.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="value-list-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  | Unit of the values. |
| <a id="values"></a>`values` | list of text or number or true or false | required |  | The values that are meant; one of them is enough. |
<!-- GENERATED:part-file:end -->
