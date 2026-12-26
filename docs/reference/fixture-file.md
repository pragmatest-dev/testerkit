# Fixture file

Every key of a fixture file, `fixtures/<id>.yaml`.

<!-- GENERATED:fixture-file-example:start -->
```yaml
# examples/07-profiles/fixtures/buck_3v3_bench.yaml
name: Buck 3.3 V Bench Fixture
description: Direct-wire bench fixture — PSU on VIN, DMM on VOUT.
parts: [buck_3v3]
stations: [bench_01]
connections:
  vin_source:
    uut_pin: TP_VIN
    net: VIN_5V
    instrument_role: psu
    instrument_channel: CH1
    instrument_terminal: hi
  vout_measure:
    uut_pin: TP_VOUT
    net: VOUT_3V3
    instrument_role: dmm
    instrument_channel: '1'
    instrument_terminal: hi
```
<!-- GENERATED:fixture-file-example:end -->

<!-- GENERATED:fixture-file:start -->
## Fixture keys

See [Fixtures](../fixtures/fixtures.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="base"></a>`base` | text |  |  |  |
| <a id="connections"></a>`connections` | map of name to [connections](#connections) | `{}` |  |  |
| <a id="description"></a>`description` | text |  |  |  |
| <a id="driver"></a>`driver` | text |  |  |  |
| <a id="instruments"></a>`instruments` | map of name to [instrument keys](station-file.md#instrument-keys) | `{}` |  |  |
| <a id="manufacturer"></a>`manufacturer` | text |  |  |  |
| <a id="model"></a>`model` | text |  |  |  |
| <a id="name"></a>`name` | text |  |  |  |
| <a id="parts"></a>`parts` | list of text |  |  |  |
| <a id="resource_name"></a>`resource_name` | text |  |  |  |
| <a id="revision"></a>`revision` | text |  |  |  |
| <a id="serialized"></a>`serialized` | true or false | `false` |  |  |
| <a id="sites"></a>`sites` | list of [site keys](#site-keys) | `[]` |  |  |
| <a id="stations"></a>`stations` | list of text |  |  |  |
| <a id="uut_resource_name"></a>`uut_resource_name` | text |  |  |  |

## Connections

See [Connections](../fixtures/connections.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="connections-description"></a>`description` | text |  |  |  |
| <a id="function"></a>`function` | text |  | [functions](value-lists.md#functions) |  |
| <a id="instrument_channel"></a>`instrument_channel` | text |  |  |  |
| <a id="instrument_role"></a>`instrument_role` | text | required |  |  |
| <a id="instrument_terminal"></a>`instrument_terminal` | text |  |  |  |
| <a id="net"></a>`net` | text |  |  |  |
| <a id="route"></a>`route` | [routes](#routes) |  |  |  |
| <a id="uut_pin"></a>`uut_pin` | text |  |  |  |

## Routes

See [Routes](../fixtures/routes.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="channels"></a>`channels` | list of text | required |  |  |
| <a id="settling_ms"></a>`settling_ms` | number | `0` |  |  |
| <a id="switch_role"></a>`switch_role` | text | required |  |  |

## Sites

### Site keys

See [Sites](../fixtures/sites.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="site-keys-connections"></a>`connections` | map of name to [connections](#connections) or [site connection keys](#site-connection-keys) | `{}` |  |  |
| <a id="site-keys-description"></a>`description` | text |  |  |  |
| <a id="site-keys-name"></a>`name` | text |  |  |  |
| <a id="site-keys-uut_resource_name"></a>`uut_resource_name` | text |  |  |  |

### Site connection keys

See [Sites](../fixtures/sites.md).

A site entry with a shared connection's name states only what differs.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="site-connection-keys-description"></a>`description` | text |  |  |  |
| <a id="site-connection-keys-function"></a>`function` | text |  | [functions](value-lists.md#functions) |  |
| <a id="site-connection-keys-instrument_channel"></a>`instrument_channel` | text |  |  |  |
| <a id="site-connection-keys-instrument_role"></a>`instrument_role` | text |  |  |  |
| <a id="site-connection-keys-instrument_terminal"></a>`instrument_terminal` | text |  |  |  |
| <a id="site-connection-keys-net"></a>`net` | text |  |  |  |
| <a id="site-connection-keys-route"></a>`route` | [routes](#routes) |  |  |  |
| <a id="site-connection-keys-uut_pin"></a>`uut_pin` | text |  |  |  |
<!-- GENERATED:fixture-file:end -->
