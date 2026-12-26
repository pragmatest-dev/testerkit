# Station file

Every key of a station file, `stations/<id>.yaml`.

<!-- GENERATED:station-file-example:start -->
```yaml
# examples/07-profiles/stations/bench_01.yaml
name: Bench 01
description: Minimal bench — PSU sources the rail input, DMM measures the rail.
instruments:
  psu:
    type: psu
    driver: drivers.PSU
    resource_name: TCPIP::192.168.1.101::INSTR
    definition: bench_psu
    mock_config:
      set_voltage: 5.0
      set_current: 0.5
      measure_voltage: {nominal: 5.0, sigma: 0.02}
      measure_current: {nominal: 0.05, sigma: 0.0018}
  dmm:
    type: dmm
    driver: drivers.DMM
    resource_name: TCPIP::192.168.1.102::INSTR
    definition: bench_dmm
    mock_config:
      measure_dc_voltage: {nominal: 3.30, sigma: 0.006}
      measure_dc_current: {nominal: 0.042, sigma: 0.003}
```
<!-- GENERATED:station-file-example:end -->

<!-- GENERATED:station-file:start -->
## Station keys

See [Stations](../stations/stations.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="base"></a>`base` | text |  |  |  |
| <a id="description"></a>`description` | text |  |  |  |
| <a id="hostname"></a>`hostname` | text |  |  |  |
| <a id="instruments"></a>`instruments` | map of name to [instrument keys](#instrument-keys) | `{}` |  |  |
| <a id="location"></a>`location` | text |  |  |  |
| <a id="manufacturer"></a>`manufacturer` | text |  |  |  |
| <a id="model"></a>`model` | text |  |  |  |
| <a id="name"></a>`name` | text | the file name |  |  |
| <a id="revision"></a>`revision` | text |  |  |  |
| <a id="timezone"></a>`timezone` | text |  |  |  |

## Instrument keys

See [Instruments](../stations/instruments.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="definition"></a>`definition` | text |  |  |  |
| <a id="instrument-keys-description"></a>`description` | text |  |  |  |
| <a id="driver"></a>`driver` | text |  |  |  |
| <a id="mock"></a>`mock` | true or false | `false` |  |  |
| <a id="mock_config"></a>`mock_config` | map of name to any value | `{}` |  |  |
| <a id="resource_name"></a>`resource_name` | text |  |  |  |
| <a id="serial_number"></a>`serial_number` | text |  |  |  |
| <a id="type"></a>`type` | text | from `definition` |  |  |
<!-- GENERATED:station-file:end -->
