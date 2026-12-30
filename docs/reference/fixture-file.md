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
| <a id="base"></a>`base` | text |  |  | Fixture definition that this one builds on: it takes over the connections and values that this file doesn't change. |
| <a id="connections"></a>`connections` | map of name to [connections](#connections) | `{}` |  | Wires from the pins of the unit to the instruments, by the name that tests use. |
| <a id="description"></a>`description` | text |  |  | What the fixture is for, as free text. |
| <a id="driver"></a>`driver` | text |  |  | Driver of the fixture's own controller, as a Python import path. |
| <a id="instruments"></a>`instruments` | map of name to [instrument keys](station-file.md#instrument-keys) | `{}` |  | Instruments that are built into the fixture, by role, written as in a station. |
| <a id="manufacturer"></a>`manufacturer` | text |  |  | Manufacturer of the fixture, saved with each run. |
| <a id="model"></a>`model` | text |  |  | Model of the fixture, saved with each run; a fixture's driver must report this model. |
| <a id="name"></a>`name` | text |  |  | Name shown to people; left out, the file name. |
| <a id="parts"></a>`parts` | list of text |  |  | Parts that the fixture is made for, by file name; left out, any part. |
| <a id="resource_name"></a>`resource_name` | text |  |  | Address of the fixture's own controller. |
| <a id="revision"></a>`revision` | text |  |  | Revision of the fixture's design, as a note. |
| <a id="serialized"></a>`serialized` | true or false | `false` |  | `true` when each copy of the fixture has a serial number on its label. |
| <a id="sites"></a>`sites` | list of [site keys](#site-keys) | `[]` |  | Places for several units that are tested at the same time, in order. |
| <a id="stations"></a>`stations` | list of text |  |  | Stations that the fixture can be used on, by file name; left out, any station. |
| <a id="uut_resource_name"></a>`uut_resource_name` | text |  |  | Address of the unit in the fixture, such as `COM3`. |

## Connections

See [Connections](../fixtures/connections.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="connections-description"></a>`description` | text |  |  | What the connection is for, as free text. |
| <a id="function"></a>`function` | text |  | [functions](value-lists.md#functions) | What is measured or supplied here; required when several connections lead to the same pin, so that a test gets the right one. |
| <a id="instrument_channel"></a>`instrument_channel` | text |  |  | Channel of the instrument, as its driver names it. |
| <a id="instrument_role"></a>`instrument_role` | text | required |  | Role of the instrument that the connection leads to, on the station or built into the fixture. |
| <a id="instrument_terminal"></a>`instrument_terminal` | text |  |  | Terminal of the channel, such as `hi` or `lo`, as a note. |
| <a id="net"></a>`net` | text |  |  | Net of the unit that the connection leads to, in place of a pin. |
| <a id="route"></a>`route` | [routes](#routes) |  |  | Switch channels to close before the instrument is used; left out, the connection is wired directly. |
| <a id="uut_pin"></a>`uut_pin` | text |  |  | Pin of the unit, by its name in the part file. |

## Routes

See [Routes](../fixtures/routes.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="channels"></a>`channels` | list of text | required |  | Channels of the switch that are closed for this connection. |
| <a id="settling_seconds"></a>`settling_seconds` | number | `0` |  | Seconds to wait after the channels are closed. |
| <a id="switch_role"></a>`switch_role` | text | required |  | Role of the switch on the station. |

## Sites

### Site keys

See [Sites](../fixtures/sites.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="site-keys-connections"></a>`connections` | map of name to [connections](#connections) or [site connection keys](#site-connection-keys) | `{}` |  | Connections of the site: only what differs from the fixture's own `connections`. |
| <a id="site-keys-description"></a>`description` | text |  |  | What the site is, as free text. |
| <a id="site-keys-name"></a>`name` | text |  |  | Name of the site, not a number; left out, the site has only its number, counted from 0. |
| <a id="site-keys-uut_resource_name"></a>`uut_resource_name` | text |  |  | Address of the unit at this site. |

### Site connection keys

See [Sites](../fixtures/sites.md).

A site entry with a shared connection's name states only what differs.

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="site-connection-keys-description"></a>`description` | text |  |  | What the connection is for at this site, as free text. |
| <a id="site-connection-keys-function"></a>`function` | text |  | [functions](value-lists.md#functions) | What is measured or supplied here at this site. |
| <a id="site-connection-keys-instrument_channel"></a>`instrument_channel` | text |  |  | Channel of the instrument at this site. |
| <a id="site-connection-keys-instrument_role"></a>`instrument_role` | text |  |  | Role of the instrument at this site. |
| <a id="site-connection-keys-instrument_terminal"></a>`instrument_terminal` | text |  |  | Terminal of the channel at this site, as a note. |
| <a id="site-connection-keys-net"></a>`net` | text |  |  | Net of the unit at this site, in place of a pin. |
| <a id="site-connection-keys-route"></a>`route` | [routes](#routes) |  |  | Switch channels to close at this site. |
| <a id="site-connection-keys-uut_pin"></a>`uut_pin` | text |  |  | Pin of the unit at this site, by its name in the part file. |
<!-- GENERATED:fixture-file:end -->
