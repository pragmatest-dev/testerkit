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
      - value: 5.0
```
<!-- GENERATED:part-file-example:end -->

<!-- GENERATED:part-file:start -->
## Part keys

See [Parts](../parts/parts.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="base"></a>`base` | text |  |  |  |
| <a id="characteristics"></a>`characteristics` | map of name to [characteristics](#characteristics) | `{}` |  |  |
| <a id="datasheet"></a>`datasheet` | text |  |  |  |
| <a id="description"></a>`description` | text |  |  |  |
| <a id="driver"></a>`driver` | text |  |  |  |
| <a id="name"></a>`name` | text | the file name |  |  |
| <a id="part_number"></a>`part_number` | text | the file name |  |  |
| <a id="pins"></a>`pins` | map of name to [pins](#pins) | `{}` |  |  |
| <a id="revision"></a>`revision` | text |  |  |  |
| <a id="schematic"></a>`schematic` | text |  |  |  |
| <a id="signal_groups"></a>`signal_groups` | map of name to [group keys](#group-keys) | `{}` |  |  |

## Pins

See [Pins](../parts/pins.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="pins-description"></a>`description` | text |  |  |  |
| <a id="designator"></a>`designator` | text | required |  |  |
| <a id="net"></a>`net` | text |  |  |  |
| <a id="type"></a>`type` | text | `signal` | `signal`, `ground`, `power`, `reference` |  |

## Signal groups

### Group keys

See [Signal groups](../parts/signal-groups.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="group-keys-description"></a>`description` | text |  |  |  |
| <a id="parameters"></a>`parameters` | map of name to any value | `{}` |  |  |
| <a id="protocol"></a>`protocol` | text | required |  |  |
| <a id="signals"></a>`signals` | list of [signal keys](#signal-keys) | `[]` |  |  |

### Signal keys

See [Signal groups](../parts/signal-groups.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="index"></a>`index` | whole number |  |  |  |
| <a id="pin"></a>`pin` | text | required |  |  |
| <a id="role"></a>`role` | text | required |  |  |

## Characteristics

See [Characteristics](../parts/characteristics.md).

An entry names at least one of `pin`, `pins`, `net` and `signal_group`.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="attributes"></a>`attributes` | map of name to [attribute keys](instrument-file.md#attribute-keys) | `{}` |  |  |
| <a id="bands"></a>`bands` | list of [band keys](#band-keys) | `[]` |  |  |
| <a id="conditions"></a>`conditions` | map of name to [condition keys](instrument-file.md#condition-keys) | `{}` |  |  |
| <a id="controls"></a>`controls` | map of name to [control keys](instrument-file.md#control-keys) | `{}` |  |  |
| <a id="datasheet_ref"></a>`datasheet_ref` | text |  |  |  |
| <a id="direction"></a>`direction` | text | required | `input`, `output`, `bidir`, `transform` |  |
| <a id="function"></a>`function` | text | required | [functions](value-lists.md#functions) |  |
| <a id="characteristics-net"></a>`net` | text |  |  |  |
| <a id="characteristics-pin"></a>`pin` | text |  |  |  |
| <a id="characteristics-pins"></a>`pins` | text or list of text | `[]` |  |  |
| <a id="signal_group"></a>`signal_group` | text |  |  |  |
| <a id="characteristics-signals"></a>`signals` | map of name to [signal keys](instrument-file.md#signal-keys) | `{}` |  |  |
| <a id="unit"></a>`unit` | [unit symbol](units.md) |  |  |  |

## Bands

### Band keys

See [Bands](../limits/bands.md).

A `when` entry is a value, a list of values, or a mapping of range, single value or value list keys.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="accuracy"></a>`accuracy` | [accuracy keys](instrument-file.md#accuracy-keys) |  |  |  |
| <a id="qualifier"></a>`qualifier` | text |  | `guaranteed`, `typical`, `nominal`, `supplemental` |  |
| <a id="range"></a>`range` | [range keys](instrument-file.md#range-keys) |  |  |  |
| <a id="resolution"></a>`resolution` | [resolution keys](instrument-file.md#resolution-keys) |  |  |  |
| <a id="band-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  |  |
| <a id="value"></a>`value` | number or text |  |  |  |
| <a id="when"></a>`when` | map of name to [range keys](instrument-file.md#range-keys) or [single value keys](#single-value-keys) or [value list keys](#value-list-keys) or text or number or true or false or list of text or number or true or false | `{}` |  |  |

### Single value keys

See [Bands](../limits/bands.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="single-value-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  |  |
| <a id="single-value-keys-value"></a>`value` | number | required |  |  |

### Value list keys

See [Bands](../limits/bands.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="value-list-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  |  |
| <a id="values"></a>`values` | list of text or number or true or false | required |  |  |
<!-- GENERATED:part-file:end -->
