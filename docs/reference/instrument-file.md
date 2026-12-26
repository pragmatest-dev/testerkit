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
| <a id="attributes"></a>`attributes` | map of name to [attribute keys](#attribute-keys) | `{}` |  |  |
| <a id="base"></a>`base` | text |  |  |  |
| <a id="capabilities"></a>`capabilities` | list of [capability keys](#capability-keys) | `[]` |  |  |
| <a id="channels"></a>`channels` | map of name to [channels](#channels) | `{}` |  |  |
| <a id="datasheet"></a>`datasheet` | text |  |  |  |
| <a id="description"></a>`description` | text |  |  |  |
| <a id="driver"></a>`driver` | text |  |  |  |
| <a id="form_factor"></a>`form_factor` | text |  |  |  |
| <a id="interfaces"></a>`interfaces` | list of text | `[]` |  |  |
| <a id="manufacturer"></a>`manufacturer` | text | required |  |  |
| <a id="model"></a>`model` | text | required |  |  |
| <a id="name"></a>`name` | text | `manufacturer` and `model` |  |  |
| <a id="revision"></a>`revision` | text |  |  |  |
| <a id="type"></a>`type` | text | required |  |  |

## Channels

See [Instrument definitions](../stations/instrument-definitions.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="connector"></a>`connector` | text |  | [connectors](value-lists.md#connectors) |  |
| <a id="connector_pin"></a>`connector_pin` | map of name to whole number or text |  |  |  |
| <a id="ground"></a>`ground` | text | `shared` | `floating`, `shared`, `earth` |  |
| <a id="label"></a>`label` | text |  |  |  |
| <a id="optional"></a>`optional` | true or false | `false` |  |  |
| <a id="terminals"></a>`terminals` | list of text | `[]` | [terminals](value-lists.md#terminals) |  |

## Capabilities

### Capability keys

See [Capabilities](../stations/capabilities.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="capability-keys-attributes"></a>`attributes` | map of name to [attribute keys](#attribute-keys) | `{}` |  |  |
| <a id="bands"></a>`bands` | list of [band keys](#band-keys) | `[]` |  |  |
| <a id="capability-keys-channels"></a>`channels` | text or list of text | `[]` |  |  |
| <a id="conditions"></a>`conditions` | map of name to [condition keys](#condition-keys) | `{}` |  |  |
| <a id="controls"></a>`controls` | map of name to [control keys](#control-keys) | `{}` |  |  |
| <a id="direction"></a>`direction` | text | required | `input`, `output`, `bidir`, `transform` |  |
| <a id="function"></a>`function` | text | required | [functions](value-lists.md#functions) |  |
| <a id="readback"></a>`readback` | true or false | `false` |  |  |
| <a id="signals"></a>`signals` | map of name to [signal keys](#signal-keys) | `{}` |  |  |
| <a id="unit"></a>`unit` | [unit symbol](units.md) |  |  |  |

### Signal keys

See [Capabilities](../stations/capabilities.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="accuracy"></a>`accuracy` | [accuracy keys](#accuracy-keys) |  |  |  |
| <a id="signal-keys-bands"></a>`bands` | list of [band keys](#band-keys) |  |  |  |
| <a id="qualifier"></a>`qualifier` | text |  | `guaranteed`, `typical`, `nominal`, `supplemental` |  |
| <a id="range"></a>`range` | [range keys](#range-keys) |  |  |  |
| <a id="resolution"></a>`resolution` | [resolution keys](#resolution-keys) |  |  |  |
| <a id="signal-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  |  |
| <a id="value"></a>`value` | number |  |  |  |

### Condition keys

See [Capabilities](../stations/capabilities.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="condition-keys-bands"></a>`bands` | list of [band keys](#band-keys) |  |  |  |
| <a id="default"></a>`default` | number or text or true or false |  |  |  |
| <a id="options"></a>`options` | list of number or text or true or false |  |  |  |
| <a id="condition-keys-range"></a>`range` | [range keys](#range-keys) |  |  |  |
| <a id="condition-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  |  |

### Control keys

See [Capabilities](../stations/capabilities.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="control-keys-bands"></a>`bands` | list of [band keys](#band-keys) |  |  |  |
| <a id="control-keys-default"></a>`default` | number or text or true or false |  |  |  |
| <a id="control-keys-options"></a>`options` | list of number or text or true or false |  |  |  |
| <a id="control-keys-range"></a>`range` | [range keys](#range-keys) |  |  |  |
| <a id="control-keys-resolution"></a>`resolution` | [resolution keys](#resolution-keys) |  |  |  |
| <a id="control-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  |  |

### Attribute keys

See [Capabilities](../stations/capabilities.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="attribute-keys-bands"></a>`bands` | list of [band keys](#band-keys) |  |  |  |
| <a id="attribute-keys-options"></a>`options` | list of number or text or true or false |  |  |  |
| <a id="attribute-keys-qualifier"></a>`qualifier` | text |  | `guaranteed`, `typical`, `nominal`, `supplemental` |  |
| <a id="attribute-keys-range"></a>`range` | [range keys](#range-keys) |  |  |  |
| <a id="attribute-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  |  |
| <a id="attribute-keys-value"></a>`value` | number or text or true or false |  |  |  |

## Ranges and accuracy

### Range keys

See [Capabilities](../stations/capabilities.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="comparator"></a>`comparator` | text | `GELE` | `EQ`, `NE`, `LT`, `LE`, `GT`, `GE`, `GELE`, `GELT`, `GTLE`, `GTLT` |  |
| <a id="high"></a>`high` | number |  |  |  |
| <a id="low"></a>`low` | number |  |  |  |
| <a id="range-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  |  |

### Accuracy keys

See [Measurement confidence](../limits/measurement-confidence.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="absolute"></a>`absolute` | number |  |  |  |
| <a id="pct_range"></a>`pct_range` | number |  |  |  |
| <a id="pct_reading"></a>`pct_reading` | number |  |  |  |
| <a id="accuracy-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  |  |

### Resolution keys

See [Capabilities](../stations/capabilities.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="bits"></a>`bits` | whole number |  |  |  |
| <a id="digits"></a>`digits` | number |  |  |  |
| <a id="resolution-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  |  |
| <a id="resolution-keys-value"></a>`value` | number |  |  |  |

## Bands

### Band keys

See [Bands](../limits/bands.md).

A `when` entry is a value, a list of values, or a mapping of range, single value or value list keys.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="band-keys-accuracy"></a>`accuracy` | [accuracy keys](#accuracy-keys) |  |  |  |
| <a id="band-keys-qualifier"></a>`qualifier` | text |  | `guaranteed`, `typical`, `nominal`, `supplemental` |  |
| <a id="band-keys-range"></a>`range` | [range keys](#range-keys) |  |  |  |
| <a id="band-keys-resolution"></a>`resolution` | [resolution keys](#resolution-keys) |  |  |  |
| <a id="band-keys-unit"></a>`unit` | [unit symbol](units.md) |  |  |  |
| <a id="band-keys-value"></a>`value` | number or text |  |  |  |
| <a id="when"></a>`when` | map of name to [range keys](#range-keys) or [single value keys](#single-value-keys) or [value list keys](#value-list-keys) or text or number or true or false or list of text or number or true or false | `{}` |  |  |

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
<!-- GENERATED:instrument-file:end -->
