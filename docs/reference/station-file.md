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
| <a id="base"></a>`base` | text |  |  | Station definition that this one builds on: it takes over the roles and values that this file doesn't change. |
| <a id="description"></a>`description` | text |  |  | What the station is for, as free text. |
| <a id="hostname"></a>`hostname` | text |  |  | Network name of the station's computer; a run on that computer picks this station when no option names another. |
| <a id="instruments"></a>`instruments` | map of name to [instrument keys](#instrument-keys) | `{}` |  | Instruments of the station, by role: the name that tests use, such as `dmm`. |
| <a id="location"></a>`location` | text |  |  | Where the station is, as free text. |
| <a id="manufacturer"></a>`manufacturer` | text |  |  | Manufacturer of the station, saved with each run. |
| <a id="model"></a>`model` | text |  |  | Model of the station, saved with each run. |
| <a id="name"></a>`name` | text | the file name |  | Name shown to people; left out, the file name. |
| <a id="revision"></a>`revision` | text |  |  | Revision of the station's design, as a note. |
| <a id="timezone"></a>`timezone` | text |  |  | Time zone of the station, such as `America/Los_Angeles`, for the local time of its runs; left out, the time zone of the computer. |

## Instrument keys

See [Instruments](../stations/instruments.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="definition"></a>`definition` | text |  |  | Instrument definition of the role: its file name in `instruments/` without `.yaml`; it gives the kind, the driver and the capabilities. |
| <a id="instrument-keys-description"></a>`description` | text |  |  | What the instrument does on this station, as free text. |
| <a id="driver"></a>`driver` | text |  |  | Driver of the instrument, as a Python import path such as `drivers.my_dmm.MyDMM`; left out, it is taken from the definition. |
| <a id="mock"></a>`mock` | true or false | `false` |  | `true` uses a mock in place of this instrument, also when the run uses real hardware. |
| <a id="mock_config"></a>`mock_config` | map of name to any value | `{}` |  | What the mock returns: the name of a driver method and its value. |
| <a id="resource_name"></a>`resource_name` | text |  |  | Address of the instrument, such as `TCPIP::192.168.1.10::INSTR`. |
| <a id="serial_number"></a>`serial_number` | text |  |  | Serial number of the unit that must answer at the address; a run doesn't start when another unit answers. |
| <a id="type"></a>`type` | text | from `definition` |  | Kind of instrument, such as `dmm`; left out, it is taken from the definition. |
<!-- GENERATED:station-file:end -->
