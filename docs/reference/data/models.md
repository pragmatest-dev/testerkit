# Models reference

Every TesterKit YAML file, on-the-wire API payload, parquet row, and event-log record is validated against a Pydantic model. This page enumerates those models grouped by source file, plus the shared enum vocabulary they reference.

The per-module field tables and the shared enums section are generated from source — `src/testerkit/models/*.py` and `src/testerkit/data/models.py`. To regenerate after touching the models, run:

```bash
uv run python scripts/generate_reference_docs.py models
```

The hand-written ERD below stays put; it changes only when relationships change shape, not on every field rename.

For conceptual framing of the capability-side models (`InstrumentCapability`, `PartCharacteristic`, `SpecBand`, `Signal`, `Condition`, `Control`, `Attribute`, `ChannelTopology`), see [concepts/capabilities](../../concepts/configuration/capabilities.md). For the event log subclasses of `EventBase`, see [event-types.md](event-types.md).

## Shared enums (`testerkit.models.enums`)

These values are referenced from many of the per-module tables below.

<!-- GENERATED:models-shared-enums:start -->
### `Direction`

Direction of signal flow for a capability.

| Value | Description |
|---|---|
| `'input'` | Signal/sense from UUT |
| `'output'` | Source/drive to UUT |
| `'bidir'` | Both (SMU, VNA) |
| `'transform'` | Signal-path component (amplifier, filter, mixer) |

### `MeasurementFunction`

Named signal measurement/stimulus functions.

| Value | Description |
|---|---|
| `'dc_voltage'` |  |
| `'ac_voltage'` |  |
| `'dc_current'` |  |
| `'ac_current'` |  |
| `'resistance'` |  |
| `'resistance_4w'` |  |
| `'capacitance'` |  |
| `'inductance'` |  |
| `'impedance'` |  |
| `'frequency'` |  |
| `'period'` |  |
| `'temperature'` |  |
| `'waveform'` |  |
| `'dc_power'` |  |
| `'ac_power'` |  |
| `'rf_power'` |  |
| `'rf_cw'` |  |
| `'rf_am'` | Amplitude modulation of RF carrier |
| `'rf_fm'` | Frequency modulation of RF carrier |
| `'rf_pm'` | Phase modulation of RF carrier |
| `'rf_sweep'` | RF frequency/power sweep |
| `'rf_iq'` | IQ vector modulation |
| `'rf_pulse'` | Pulse on/off modulation of RF carrier |
| `'s_parameters'` |  |
| `'spectrum'` |  |
| `'phase_noise'` |  |
| `'noise_figure'` |  |
| `'harmonics'` |  |
| `'digital_pattern'` |  |
| `'digital_io'` |  |
| `'serial_data'` |  |
| `'diode'` |  |
| `'continuity'` |  |
| `'dc_ratio'` |  |
| `'quality_factor'` |  |
| `'dissipation_factor'` |  |
| `'time_interval'` |  |
| `'pulse_width'` |  |
| `'duty_cycle'` |  |
| `'rise_time'` |  |
| `'fall_time'` |  |
| `'phase'` |  |
| `'power_quality'` |  |
| `'jitter'` |  |
| `'eye_diagram'` |  |
| `'thd'` | Total harmonic distortion (also THD+N) |
| `'snr'` | Signal-to-noise ratio (also SINAD) |
| `'gain'` | Signal transfer ratio (RF amps, lock-in, signal chain) |
| `'return_loss'` | S11 magnitude — "return loss > 20 dB" |
| `'insertion_loss'` | S21 magnitude — "insertion loss < 0.5 dB" |
| `'vswr'` | Voltage standing wave ratio — "VSWR < 1.5:1" |
| `'group_delay'` | Phase derivative — "group delay < 2 ns" |
| `'optical_power'` |  |
| `'wavelength'` |  |
| `'humidity'` | Relative humidity measurement |
| `'charge'` | Accumulated charge (fC to µC) |
| `'magnetic_field'` |  |
| `'position'` |  |
| `'lock_in_detection'` | Phase-sensitive AC demodulation |
| `'heater_power'` | Heater output for cryogenic/furnace controllers |
| `'excitation_current'` | Precision current for bridge/RTD excitation |
| `'pulse_generation'` | Precision delay/pulse generator output |
| `'trigger'` | Trigger signal input/output |
| `'reference_clock'` | 10 MHz reference oscillator I/O |
| `'conductance'` | DC conductance (G = 1/R, siemens) |
| `'reactance'` | Reactive impedance component (Ω) |
| `'susceptance'` | Imaginary admittance (siemens) |
| `'dynamic_load'` | AC/transient electronic load mode |

### `WaveformShape`

Waveform shapes for function generator outputs.

| Value | Description |
|---|---|
| `'sine'` |  |
| `'square'` |  |
| `'triangle'` |  |
| `'ramp'` |  |
| `'pulse'` |  |
| `'arbitrary'` |  |
| `'noise'` |  |
| `'dc'` |  |

### `TerminalRole`

Physical terminal on an instrument channel (ATE/IVI standard names).

| Value | Description |
|---|---|
| `'hi'` | High-side force terminal (positive) |
| `'lo'` | Low-side / return terminal (negative/ground) |
| `'sense_hi'` | Remote sense high (Kelvin connection) |
| `'sense_lo'` | Remote sense low |
| `'guard'` | Guard terminal (triax center) |
| `'ground'` | Chassis / earth ground terminal |
| `'signal'` | Single-ended signal (BNC center, probe tip) |
| `'trigger'` | Trigger I/O |
| `'hcur'` | High current (impedance analyzer) |
| `'hpot'` | High potential (impedance analyzer) |
| `'lcur'` | Low current (impedance analyzer) |
| `'lpot'` | Low potential (impedance analyzer) |

### `GroundTopology`

How channel grounds relate to each other and earth.

| Value | Description |
|---|---|
| `'floating'` | Channels isolated from each other (typical PSU) |
| `'shared'` | All channels share common ground (typical scope, DMM) |
| `'earth'` | Referenced to earth ground |

### `ConnectorType`

Physical connector type on instrument.

| Value | Description |
|---|---|
| `'binding_post'` |  |
| `'banana'` |  |
| `'bnc'` |  |
| `'terminal_block'` |  |
| `'probe'` |  |
| `'triax'` |  |
| `'sma'` |  |
| `'smb'` |  |
| `'spring'` |  |
| `'pxi'` |  |
| `'screw_terminal'` |  |
| `'dsub'` |  |
| `'vhdci'` |  |
| `'apc_3.5'` |  |
| `'type_n'` |  |
| `'k_2.4mm'` |  |
| `'v_1.85mm'` |  |
| `'phoenix'` |  |
| `'tekvpi'` |  |
| `'d_sub_9'` |  |
| `'d_sub_15'` |  |
| `'proprietary'` |  |

### `MatchDepth`

How deep to check when matching capabilities.

| Value | Description |
|---|---|
| `'function'` |  |
| `'direction'` |  |
| `'range'` |  |
| `'accuracy'` |  |
| `'resolution'` |  |

### `Comparator`

Limit comparators per ATML/IEEE 1671.

| Value | Description |
|---|---|
| `'EQ'` |  |
| `'NE'` |  |
| `'LT'` |  |
| `'LE'` |  |
| `'GT'` |  |
| `'GE'` |  |
| `'GELE'` |  |
| `'GELT'` |  |
| `'GTLE'` |  |
| `'GTLT'` |  |

### `InstrumentType`

Instrument classification vocabulary.

| Value | Description |
|---|---|
| `'dmm'` |  |
| `'oscilloscope'` |  |
| `'function_generator'` |  |
| `'psu'` |  |
| `'ac_power_supply'` |  |
| `'switch'` |  |
| `'power_meter'` |  |
| `'spectrum_analyzer'` |  |
| `'rf_signal_generator'` |  |
| `'upconverter'` |  |
| `'downconverter'` |  |
| `'digitizer'` |  |
| `'counter'` |  |
| `'smu'` |  |
| `'electronic_load'` |  |
| `'daq'` |  |
| `'lcr_meter'` |  |
| `'vna'` |  |
| `'temperature_controller'` |  |
| `'electrometer'` |  |
| `'lock_in_amplifier'` |  |
| `'current_source'` |  |
| `'pulse_generator'` |  |
| `'gaussmeter'` |  |
<!-- GENERATED:models-shared-enums:end -->

## Per-module field tables

<!-- GENERATED:models-by-module:start -->
### Project & station YAML — `testerkit.models.project`

#### `ProfileStep`

One ``steps:`` entry of a profile: overrides for the step at one path.

| Field | Type | Default |
|---|---|---|
| `limits` | `dict[str, SequenceLimit \| None]` | `{}` |
| `params` | `dict[str, Any]` | `{}` |
| `sweeps` | `list[SequenceSweepEntry]` | `[]` |
| `mocks` | `list[MockEntry]` | `[]` |
| `retry` | `RetryConfig \| None` | `None` |
| `prompts` | `dict[str, PromptConfig \| None]` | `{}` |
| `characteristics` | `list[str]` | `[]` |
| `connections` | `list[str] \| dict[str, Any] \| None` | `None` |
| `requires` | `list[str]` | `[]` |
| `roles` | `dict[str, str]` | `{}` |
| `description` | `str \| None` | `None` |
| `auto_answers` | `dict[str, Any]` | `{}` |
| `marks` | `list[dict[str, Any]]` | `[]` |
| `on_fail` | `Literal['continue', 'stop'] \| None` | `None` |
| `on_error` | `Literal['continue', 'stop'] \| None` | `None` |
| `timeout_seconds` | `float \| None` | `None` |
| `skip` | `bool \| str \| None` | `None` |
| `prompt` | `PromptConfig \| None` | `None` |
| `auto_answer` | `Any` | `None` |

#### `ProfileConfig`

A profile: one flat file that picks a run's phase, fixture and sequence and overrides the sequence's steps by path.

| Field | Type | Default |
|---|---|---|
| `description` | `str \| None` | `None` |
| `test_phase` | `str \| None` | `None` |
| `sequence` | `str \| None` | `None` |
| `params` | `dict[str, Any]` | `{}` |
| `roles` | `dict[str, str]` | `{}` |
| `steps` | `dict[str, ProfileStep]` | `{}` |
| `stations` | `list[str] \| None` | `None` |
| `fixture` | `str \| None` | `None` |
| `mock_instruments` | `bool \| None` | `None` |
| `auto_confirm` | `bool \| None` | `None` |
| `on_fail` | `Literal['continue', 'stop'] \| None` | `None` |
| `on_error` | `Literal['continue', 'stop'] \| None` | `None` |
| `timeout_seconds` | `float \| None` | `None` |

#### `ProfileEntry`

A profile with its name, as listed by the browsing scan.

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `config` | `ProfileConfig` | *required* |
| `version` | `str \| None` | `None` |

#### `MultiSiteConfig`

Multi-site orchestration knobs.

| Field | Type | Default |
|---|---|---|
| `child_grace_seconds` | `float` | `5.0` |

#### `PhasePolicy`

The settings of one phase: ``phases.<phase>`` in ``testerkit.yaml``.

| Field | Type | Default |
|---|---|---|
| `verify_limit_configured` | `bool \| None` | `None` |
| `unit_serial_recorded` | `bool \| None` | `None` |
| `required_inputs_recorded` | `bool \| None` | `None` |
| `files_committed` | `bool \| None` | `None` |
| `all_steps_selected` | `bool \| None` | `None` |
| `fixture_serial_recorded` | `bool \| None` | `None` |
| `instruments_in_calibration` | `bool \| None` | `None` |
| `measurements_linked_to_spec` | `bool \| None` | `None` |
| `bands_covered` | `bool \| None` | `None` |

#### `ServerConfig`

TesterKit cloud server connection settings — ``server:`` in ``testerkit.yaml``.

| Field | Type | Default |
|---|---|---|
| `url` | `str \| None` | `None` |

#### `ProjectConfig`

Schema for testerkit.yaml project config files — all fields at root.

| Field | Type | Default |
|---|---|---|
| `name` | `str` | *required* |
| `data_dir` | `str \| None` | `None` |
| `server` | `ServerConfig` | *via* `ServerConfig()` |
| `channels` | `ChannelOptions` | *via* `ChannelOptions()` |
| `files` | `FileOptions` | *via* `FileOptions()` |
| `session` | `SessionOptions` | *via* `SessionOptions()` |
| `stream` | `StreamTuning` | *via* `StreamTuning()` |
| `default_station` | `str \| None` | `None` |
| `default_fixture` | `str \| None` | `None` |
| `default_sequence` | `str \| None` | `None` |
| `default_profile` | `str \| None` | `None` |
| `mock_instruments` | `bool` | `False` |
| `profiles` | `dict[str, ProfileConfig]` | `{}` |
| `required_inputs` | `dict[str, PromptConfig]` | `{}` |
| `multi_site` | `MultiSiteConfig` | *via* `MultiSiteConfig()` |
| `dimensions` | `dict[str, ConditionName]` | `{}` |
| `units` | `dict[str, Unit]` | `{}` |
| `phases` | `dict[str, PhasePolicy]` | `{}` |

### Station — `testerkit.models.station`

#### `StationInstrumentConfig`

Single instrument entry in a station file.

| Field | Type | Default |
|---|---|---|
| `type` | `str \| None` | `None` |
| `driver` | `str \| None` | `None` |
| `resource_name` | `str \| None` | `None` |
| `definition` | `str \| None` | `None` |
| `serial_number` | `str \| None` | `None` |
| `mock` | `bool` | `False` |
| `description` | `str \| None` | `None` |
| `mock_config` | `dict[str, Any]` | `{}` |

#### `StationDefinition`

Schema for stations/*.yaml files — all fields at root.

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `name` | `str \| None` | `None` |
| `base` | `str \| None` | `None` |
| `hostname` | `str \| None` | `None` |
| `location` | `str \| None` | `None` |
| `manufacturer` | `str \| None` | `None` |
| `model` | `str \| None` | `None` |
| `revision` | `str \| None` | `None` |
| `timezone` | `str \| None` | `None` |
| `description` | `str \| None` | `None` |
| `instruments` | `dict[str, StationInstrumentConfig]` | `{}` |

### Part — `testerkit.models.part`

#### `Pin`

Physical pin/pad on the UUT (ATML: Port).

| Field | Type | Default |
|---|---|---|
| `designator` | `str` | *required* |
| `net` | `str \| None` | `None` |
| `type` | `PinRole` | `PinRole.SIGNAL` |
| `description` | `str \| None` | `None` |

#### `BusSignal`

A signal within a bus group.

| Field | Type | Default |
|---|---|---|
| `pin` | `str` | *required* |
| `role` | `str` | *required* |
| `index` | `int \| None` | `None` |

#### `SignalGroup`

Grouped signals forming a bus interface (ATML: Bus).

| Field | Type | Default |
|---|---|---|
| `protocol` | `str` | *required* |
| `signals` | `list[BusSignal]` | `[]` |
| `parameters` | `dict[str, Any]` | `{}` |
| `description` | `str \| None` | `None` |

#### `PartCharacteristic`

Part capability + physical interface + traceability (ATML: UUT Characteristic).

| Field | Type | Default |
|---|---|---|
| `function` | `MeasurementFunction` | *required* |
| `direction` | `Direction` | *required* |
| `signals` | `dict[str, Signal]` | `{}` |
| `conditions` | `dict[str, Condition]` | `{}` |
| `controls` | `dict[str, Control]` | `{}` |
| `attributes` | `dict[str, Attribute]` | `{}` |
| `unit` | `str \| None` | `None` |
| `bands` | `list[SpecBand]` | `[]` |
| `pin` | `str \| None` | `None` |
| `pins` | `str \| list[str]` | `[]` |
| `net` | `str \| None` | `None` |
| `signal_group` | `str \| None` | `None` |
| `datasheet_ref` | `str \| None` | `None` |

#### `PartDefinition`

Part definition (ATML: UUT Description).

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `name` | `str \| None` | `None` |
| `part_number` | `str \| None` | `None` |
| `base` | `str \| None` | `None` |
| `description` | `str \| None` | `None` |
| `revision` | `str \| None` | `None` |
| `datasheet` | `str \| None` | `None` |
| `schematic` | `str \| None` | `None` |
| `driver` | `str \| None` | `None` |
| `pins` | `dict[str, Pin]` | `{}` |
| `signal_groups` | `dict[str, SignalGroup]` | `{}` |
| `characteristics` | `dict[str, PartCharacteristic]` | `{}` |

#### `PinRole`

Role of a physical UUT pin in the test system.

| Value | Description |
|---|---|
| `'signal'` | Measured/stimulated signal |
| `'ground'` | Current return / reference |
| `'power'` | Power input/output (VIN, VOUT) |
| `'reference'` | Voltage reference, not driven |

### Test config (markers, limits, fixtures) — `testerkit.models.test_config`

#### `ParamRef`

``{param: name}`` — a value taken from the sequence's declared params.

| Field | Type | Default |
|---|---|---|
| `param` | `str` | *required* |

#### `GeneratorCall`

A single-key generator mapping ``{<generator name>: {named args}}``, held unexpanded.

| Field | Type | Default |
|---|---|---|
| `name` | `str` | *required* |
| `args` | `dict[str, Any]` | *required* |

#### `SweepEntry`

One sweep level: ``{argname: [values], ...}``.

| Field | Type | Default |
|---|---|---|
| `root` | `dict[str, list[Any]]` | *required* |

#### `SequenceSweepEntry`

One sweep level of a sequence or step: ``{argname: argvalues, ...}``.

| Field | Type | Default |
|---|---|---|
| `root` | `dict[str, list[Any] \| ParamRef \| GeneratorCall]` | *required* |

#### `MockEntry`

One per-test mock — a target plus arbitrary ``patch.object`` kwargs.

| Field | Type | Default |
|---|---|---|
| `target` | `str` | *required* |

#### `RetryConfig`

Runner-neutral retry config — translates to ``flaky`` under pytest.

| Field | Type | Default |
|---|---|---|
| `max_retries` | `int` | `0` |
| `delay` | `float` | `0.0` |
| `when` | `Literal['failed', 'errored'] \| None` | `None` |

#### `TestEntry`

The TesterKit-marker fields one test carries once its layers are merged.

| Field | Type | Default |
|---|---|---|
| `limits` | `dict[str, MeasurementLimitConfig]` | `{}` |
| `sweeps` | `list[SweepEntry]` | `[]` |
| `mocks` | `list[MockEntry]` | `[]` |
| `characteristics` | `list[str]` | `[]` |
| `connections` | `list[str] \| dict[str, Any] \| None` | `None` |
| `retry` | `RetryConfig \| None` | `None` |
| `prompts` | `dict[str, PromptConfig]` | `{}` |
| `marks` | `list[dict[str, Any]]` | `[]` |

#### `Limit`

A test limit with optional unit and spec reference.

| Field | Type | Default |
|---|---|---|
| `low` | `float \| None` | `None` |
| `high` | `float \| None` | `None` |
| `nominal` | `float \| str \| None` | `None` |
| `unit` | `str` | `''` |
| `characteristic` | `str \| None` | `None` |
| `spec_ref` | `str \| None` | `None` |
| `comparator` | `Comparator` | `Comparator.GELE` |

#### `SwitchRoute`

Switch routing for a fixture point.

| Field | Type | Default |
|---|---|---|
| `switch_role` | `str` | *required* |
| `channels` | `list[str]` | *required* |
| `settling_ms` | `float` | `0` |

#### `FixtureConnection`

A named connection on a test fixture.

| Field | Type | Default |
|---|---|---|
| `name` | `str` | `''` |
| `instrument_role` | `str` | *required* |
| `instrument_channel` | `str \| None` | `None` |
| `instrument_terminal` | `str \| None` | `None` |
| `description` | `str \| None` | `None` |
| `uut_pin` | `str \| None` | `None` |
| `net` | `str \| None` | `None` |
| `function` | `MeasurementFunction \| None` | `None` |
| `route` | `SwitchRoute \| None` | `None` |

#### `FixtureConnectionOverride`

The fields a site states for a connection the fixture already wires (Y122).

| Field | Type | Default |
|---|---|---|
| `instrument_role` | `str \| None` | `None` |
| `instrument_channel` | `str \| None` | `None` |
| `instrument_terminal` | `str \| None` | `None` |
| `description` | `str \| None` | `None` |
| `uut_pin` | `str \| None` | `None` |
| `net` | `str \| None` | `None` |
| `function` | `MeasurementFunction \| None` | `None` |
| `route` | `SwitchRoute \| None` | `None` |

#### `FixtureSite`

A UUT site within a multi-UUT fixture.

| Field | Type | Default |
|---|---|---|
| `name` | `str \| None` | `None` |
| `connections` | `dict[str, FixtureConnection \| FixtureConnectionOverride]` | `{}` |
| `uut_resource_name` | `str \| None` | `None` |
| `description` | `str \| None` | `None` |

#### `FixtureDefinition`

Test fixture definition (UUT interface).

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `name` | `str \| None` | `None` |
| `base` | `str \| None` | `None` |
| `parts` | `list[str] \| None` | `None` |
| `stations` | `list[str] \| None` | `None` |
| `serialized` | `bool` | `False` |
| `manufacturer` | `str \| None` | `None` |
| `model` | `str \| None` | `None` |
| `revision` | `str \| None` | `None` |
| `uut_resource_name` | `str \| None` | `None` |
| `driver` | `str \| None` | `None` |
| `resource_name` | `str \| None` | `None` |
| `instruments` | `dict[str, StationInstrumentConfig]` | `{}` |
| `connections` | `dict[str, FixtureConnection]` | `{}` |
| `sites` | `list[FixtureSite]` | `[]` |
| `description` | `str \| None` | `None` |

#### `PromptConfig`

Configuration for operator prompts.

| Field | Type | Default |
|---|---|---|
| `message` | `str` | *required* |
| `prompt_type` | `Literal['confirm', 'choice', 'text', 'number']` | `'confirm'` |
| `choices` | `list[str] \| None` | `None` |
| `timeout_seconds` | `int \| None` | `None` |
| `unit` | `str \| None` | `None` |
| `limit` | `MeasurementLimitConfig \| None` | `None` |

#### `MeasurementLimitConfig`

Per-measurement limit policy — direct, characteristic-derived, banded, or callable.

| Field | Type | Default |
|---|---|---|
| `when` | `dict[str, Any]` | `{}` |
| `bands` | `list[MeasurementLimitConfig]` | `[]` |
| `low` | `float \| None` | `None` |
| `high` | `float \| None` | `None` |
| `nominal` | `float \| str \| None` | `None` |
| `unit` | `str \| None` | `None` |
| `spec_ref` | `str \| None` | `None` |
| `characteristic` | `str \| None` | `None` |
| `guardband_pct` | `float \| None` | `None` |
| `comparator` | `Comparator \| None` | `None` |
| `tolerance_pct` | `float \| None` | `None` |
| `tolerance_abs` | `float \| None` | `None` |
| `callable` | `str \| None` | `None` |

### Capabilities (catalog signal/condition/control/attribute) — `testerkit.models.capability`

#### `RangeSpec`

An interval: ``{low, high, comparator, unit}``, the one bound shape (Y22).

| Field | Type | Default |
|---|---|---|
| `low` | `float \| None` | `None` |
| `high` | `float \| None` | `None` |
| `comparator` | `Comparator` | `Comparator.GELE` |
| `unit` | `str` | `''` |

#### `PointSpec`

A single numeric value with optional unit.

| Field | Type | Default |
|---|---|---|
| `value` | `float` | *required* |
| `unit` | `str` | `''` |

#### `ListSpec`

A discrete set of allowed values with optional unit.

| Field | Type | Default |
|---|---|---|
| `values` | `list[str \| float \| bool]` | *required* |
| `unit` | `str` | `''` |

#### `AccuracySpec`

Specification for measurement accuracy.

| Field | Type | Default |
|---|---|---|
| `pct_reading` | `float \| None` | `None` |
| `pct_range` | `float \| None` | `None` |
| `absolute` | `float \| None` | `None` |
| `unit` | `str \| None` | `None` |

#### `ResolutionSpec`

Specification for measurement resolution.

| Field | Type | Default |
|---|---|---|
| `bits` | `int \| None` | `None` |
| `digits` | `float \| None` | `None` |
| `value` | `float \| None` | `None` |
| `unit` | `str \| None` | `None` |

#### `ChannelTopology`

Physical topology of a single instrument channel.

| Field | Type | Default |
|---|---|---|
| `label` | `str \| None` | `None` |
| `terminals` | `list[TerminalRole]` | `[]` |
| `connector` | `ConnectorType \| None` | `None` |
| `connector_pin` | `dict[str, int \| str] \| None` | `None` |
| `ground` | `GroundTopology` | `GroundTopology.SHARED` |
| `optional` | `bool` | `False` |

#### `SpecBand`

Condition-dependent specification override for a parameter.

| Field | Type | Default |
|---|---|---|
| `when` | `dict[str, RangeSpec \| PointSpec \| ListSpec \| str \| float \| bool \| list[str \| float \| bool]]` | `{}` |
| `range` | `RangeSpec \| None` | `None` |
| `value` | `float \| str \| None` | `None` |
| `unit` | `str \| None` | `None` |
| `accuracy` | `AccuracySpec \| None` | `None` |
| `resolution` | `ResolutionSpec \| None` | `None` |
| `qualifier` | `SpecQualifier \| None` | `None` |

#### `Signal`

A measurable/sourceable parameter — the primary signal dimension.

| Field | Type | Default |
|---|---|---|
| `range` | `RangeSpec \| None` | `None` |
| `accuracy` | `AccuracySpec \| None` | `None` |
| `resolution` | `ResolutionSpec \| None` | `None` |
| `value` | `float \| None` | `None` |
| `unit` | `str \| None` | `None` |
| `bands` | `list[SpecBand] \| None` | `None` |
| `qualifier` | `SpecQualifier \| None` | `None` |

#### `Condition`

An operating condition that affects accuracy of other parameters.

| Field | Type | Default |
|---|---|---|
| `range` | `RangeSpec \| None` | `None` |
| `options` | `list[float \| str \| bool] \| None` | `None` |
| `unit` | `str \| None` | `None` |
| `default` | `float \| str \| bool \| None` | `None` |
| `bands` | `list[SpecBand] \| None` | `None` |

#### `Control`

A user-configurable knob or setting.

| Field | Type | Default |
|---|---|---|
| `range` | `RangeSpec \| None` | `None` |
| `options` | `list[float \| str \| bool] \| None` | `None` |
| `unit` | `str \| None` | `None` |
| `default` | `float \| str \| bool \| None` | `None` |
| `resolution` | `ResolutionSpec \| None` | `None` |
| `bands` | `list[SpecBand] \| None` | `None` |

#### `Attribute`

A fixed hardware fact or performance characteristic.

| Field | Type | Default |
|---|---|---|
| `value` | `float \| str \| bool \| None` | `None` |
| `range` | `RangeSpec \| None` | `None` |
| `options` | `list[float \| str \| bool] \| None` | `None` |
| `unit` | `str \| None` | `None` |
| `bands` | `list[SpecBand] \| None` | `None` |
| `qualifier` | `SpecQualifier \| None` | `None` |

#### `Capability`

What a signal endpoint can do — shared by parts and instruments.

| Field | Type | Default |
|---|---|---|
| `function` | `MeasurementFunction` | *required* |
| `direction` | `Direction` | *required* |
| `signals` | `dict[str, Signal]` | `{}` |
| `conditions` | `dict[str, Condition]` | `{}` |
| `controls` | `dict[str, Control]` | `{}` |
| `attributes` | `dict[str, Attribute]` | `{}` |
| `unit` | `str \| None` | `None` |
| `bands` | `list[SpecBand]` | `[]` |

#### `InstrumentCapability`

Instrument capability + channels + operational metadata.

| Field | Type | Default |
|---|---|---|
| `function` | `MeasurementFunction` | *required* |
| `direction` | `Direction` | *required* |
| `signals` | `dict[str, Signal]` | `{}` |
| `conditions` | `dict[str, Condition]` | `{}` |
| `controls` | `dict[str, Control]` | `{}` |
| `attributes` | `dict[str, Attribute]` | `{}` |
| `unit` | `str \| None` | `None` |
| `bands` | `list[SpecBand]` | `[]` |
| `channels` | `str \| list[str]` | `[]` |
| `readback` | `bool` | `False` |

#### `SpecQualifier`

Qualification level for a specification value.

| Value | Description |
|---|---|
| `'guaranteed'` |  |
| `'typical'` |  |
| `'nominal'` |  |
| `'supplemental'` |  |

### Catalog entry — `testerkit.models.catalog`

#### `InstrumentDefinition`

Structured capability data for a specific instrument make/model.

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `manufacturer` | `str` | *required* |
| `model` | `str` | *required* |
| `name` | `str \| None` | `None` |
| `description` | `str \| None` | `None` |
| `type` | `str` | *required* |
| `base` | `str \| None` | `None` |
| `datasheet` | `str \| None` | `None` |
| `revision` | `str \| None` | `None` |
| `driver` | `str \| None` | `None` |
| `interfaces` | `list[str]` | `[]` |
| `form_factor` | `str \| None` | `None` |
| `channels` | `dict[str, ChannelTopology]` | `{}` |
| `attributes` | `dict[str, Attribute]` | `{}` |
| `capabilities` | `list[InstrumentCapability]` | `[]` |

### Instrument record — `testerkit.models.instrument`

#### `InstrumentInfo`

Instrument identity queried from device.

| Field | Type | Default |
|---|---|---|
| `manufacturer` | `str \| None` | `None` |
| `model` | `str \| None` | `None` |
| `serial` | `str \| None` | `None` |
| `firmware` | `str \| None` | `None` |

#### `CalibrationInfo`

Calibration status from configuration.

| Field | Type | Default |
|---|---|---|
| `due_date` | `date \| None` | `None` |
| `last_cal` | `date \| None` | `None` |
| `certificate` | `str \| None` | `None` |
| `lab` | `str \| None` | `None` |

#### `InstrumentRecord`

Complete instrument record combining identity and calibration.

| Field | Type | Default |
|---|---|---|
| `role` | `str` | *required* |
| `resource_name` | `str` | *required* |
| `protocol` | `str` | `'visa'` |
| `info` | `InstrumentInfo` | *via* `InstrumentInfo()` |
| `calibration` | `CalibrationInfo` | *via* `CalibrationInfo()` |
| `driver` | `str \| None` | `None` |
| `definition` | `str \| None` | `None` |
| `serial_number` | `str \| None` | `None` |
| `declared_model` | `str \| None` | `None` |
| `reported_cal_due` | `date \| None` | `None` |
| `identity_reported` | `bool` | `False` |
| `mocked` | `bool` | `False` |

#### `ServedIdentity`

A served role's identity check, made once where it connects, handed to each site.

| Field | Type | Default |
|---|---|---|
| `expected` | `InstrumentInfo` | *via* `InstrumentInfo()` |
| `actual` | `InstrumentInfo` | *via* `InstrumentInfo()` |
| `reported` | `bool` | `False` |
| `mismatches` | `list[str]` | `[]` |

#### `ChannelKind`

Classification for instrument channels/attributes.

| Value | Description |
|---|---|
| `'read'` |  |
| `'set'` |  |
| `'control'` |  |
| `'configure'` |  |

### Asset records — `testerkit.models.asset`

#### `AssetRole`

One role's per-copy facts in a station or fixture asset.

| Field | Type | Default |
|---|---|---|
| `resource_name` | `str \| None` | `None` |
| `serial_number` | `str \| None` | `None` |

#### `_AssetBase`

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `serial_number` | `str` | *required* |
| `location` | `str \| None` | `None` |

#### `InstrumentAsset`

A physical copy of an instrument: its serial and calibration.

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `serial_number` | `str` | *required* |
| `location` | `str \| None` | `None` |
| `instrument` | `str` | *required* |
| `cal_due` | `date \| None` | `None` |
| `cal_last` | `date \| None` | `None` |
| `cal_certificate` | `str \| None` | `None` |
| `cal_lab` | `str \| None` | `None` |

#### `StationAsset`

A physical copy of a station: its machine and its instruments' connection strings.

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `serial_number` | `str` | *required* |
| `location` | `str \| None` | `None` |
| `station` | `str` | *required* |
| `hostname` | `str \| None` | `None` |
| `instruments` | `dict[str, AssetRole]` | `{}` |

#### `FixtureAssetSite`

One site's per-copy facts in a fixture asset.

| Field | Type | Default |
|---|---|---|
| `uut_resource_name` | `str \| None` | `None` |

#### `FixtureAsset`

A physical copy of a fixture.

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `serial_number` | `str` | *required* |
| `location` | `str \| None` | `None` |
| `fixture` | `str` | *required* |
| `uut_resource_name` | `str \| None` | `None` |
| `sites` | `dict[str, FixtureAssetSite]` | `{}` |
| `resource_name` | `str \| None` | `None` |
| `instruments` | `dict[str, AssetRole]` | `{}` |
| `cal_due` | `date \| None` | `None` |
| `cal_last` | `date \| None` | `None` |
| `cal_certificate` | `str \| None` | `None` |
| `cal_lab` | `str \| None` | `None` |

#### `AssetFile`

Schema for assets/*.yaml: the kind is the one of ``instrument:``, ``fixture:``, ``station:`` that is present.

| Field | Type | Default |
|---|---|---|
| `root` | `InstrumentAsset \| FixtureAsset \| StationAsset` | *required* |

### Runtime data (events, runs, steps, measurements) — `testerkit.data.models`

#### `Measurement`

A single measurement with optional limit checking.

| Field | Type | Default |
|---|---|---|
| `name` | `str` | *required* |
| `step_path` | `str` | `''` |
| `value` | `float \| None` | *required* |
| `unit` | `str \| None` | `None` |
| `limit_low` | `float \| None` | `None` |
| `limit_high` | `float \| None` | `None` |
| `limit_nominal` | `float \| None` | `None` |
| `outcome` | `Outcome \| None` | `None` |
| `characteristic` | `str \| None` | `None` |
| `spec_ref` | `str \| None` | `None` |
| `limit_comparator` | `str \| None` | `None` |
| `timestamp` | `datetime` | *via* `_utcnow()` |
| `uut_pin` | `str \| None` | `None` |
| `instrument_role` | `str \| None` | `None` |
| `instrument_channel` | `str \| None` | `None` |
| `fixture_connection` | `str \| None` | `None` |

#### `TestVector`

A test vector execution with its input parameters and observations.

| Field | Type | Default |
|---|---|---|
| `id` | `UUID` | *via* `uuid4()` |
| `test_step_id` | `UUID \| None` | `None` |
| `index` | `int` | `0` |
| `params` | `dict[str, Any]` | `{}` |
| `observations` | `dict[str, Any]` | `{}` |
| `param_units` | `dict[str, str]` | `{}` |
| `observation_units` | `dict[str, str]` | `{}` |
| `observation_pins` | `dict[str, str]` | `{}` |
| `param_source_methods` | `dict[str, str]` | `{}` |
| `observation_source_methods` | `dict[str, str]` | `{}` |
| `retry` | `int` | `0` |
| `max_retries` | `int` | `0` |
| `outcome` | `Outcome \| None` | `None` |
| `measurements` | `list[Measurement]` | `[]` |
| `started_at` | `datetime` | *via* `_utcnow()` |
| `ended_at` | `datetime \| None` | `None` |
| `message` | `str \| None` | `None` |

#### `TestStep`

A test step containing test vectors.

| Field | Type | Default |
|---|---|---|
| `id` | `UUID` | *via* `uuid4()` |
| `name` | `str` | *required* |
| `step_path` | `str` | `''` |
| `description` | `str \| None` | `None` |
| `step_type` | `str \| None` | `None` |
| `step_section` | `str \| None` | `None` |
| `step_target` | `str \| None` | `None` |
| `markers` | `str \| None` | `None` |
| `started_at` | `datetime` | *via* `_utcnow()` |
| `ended_at` | `datetime \| None` | `None` |
| `outcome` | `Outcome \| None` | `None` |
| `retry` | `int` | `0` |
| `vectors` | `list[TestVector]` | `[]` |
| `measurements` | `list[Measurement]` | `[]` |
| `inputs` | `dict[str, Any]` | `{}` |
| `outputs` | `dict[str, Any]` | `{}` |
| `message` | `str \| None` | `None` |
| `instrument_records` | `list[dict[str, Any]] \| None` | `None` |

#### `CollectedItem`

One planned step: the run's plan holds one entry per step, stored before its sweeps expand.

| Field | Type | Default |
|---|---|---|
| `step_target` | `str` | *required* |
| `markers` | `str \| None` | `None` |
| `step_path` | `str` | `''` |
| `step_index` | `int` | `0` |
| `step_type` | `str` | `'test'` |
| `step_section` | `str \| None` | `None` |
| `vector_count_planned` | `int` | `1` |
| `sweeps` | `list[dict[str, Any]]` | `[]` |
| `outer_sweeps` | `list[dict[str, Any]]` | `[]` |
| `skip_reason` | `str \| None` | `None` |

#### `UUT`

Device under test identification.

| Field | Type | Default |
|---|---|---|
| `serial` | `str` | *required* |
| `part_number` | `str \| None` | `None` |
| `revision` | `str \| None` | `None` |
| `lot_number` | `str \| None` | `None` |

#### `RunSummary`

Lightweight run header read from parquet index (no steps/measurements).

| Field | Type | Default |
|---|---|---|
| `test_run_id` | `str` | *required* |
| `session_id` | `str \| None` | `None` |
| `site_index` | `int \| None` | `None` |
| `site_name` | `str \| None` | `None` |
| `started_at` | `datetime \| None` | `None` |
| `ended_at` | `datetime \| None` | `None` |
| `uut_serial_number` | `str \| None` | `None` |
| `uut_part_number` | `str \| None` | `None` |
| `part_definition` | `str \| None` | `None` |
| `station_definition` | `str \| None` | `None` |
| `station_name` | `str \| None` | `None` |
| `station_hostname` | `str \| None` | `None` |
| `fixture_definition` | `str \| None` | `None` |
| `test_phase` | `str \| None` | `None` |
| `operator` | `str \| None` | `None` |
| `outcome` | `str \| None` | `None` |
| `total_measurements` | `int` | `0` |
| `total_steps` | `int` | `0` |
| `project_name` | `str \| None` | `None` |
| `file_path` | `str \| None` | `None` |

#### `TestRun`

A complete test run with steps and measurements.

| Field | Type | Default |
|---|---|---|
| `id` | `UUID` | *via* `uuid4()` |
| `session_id` | `UUID` | *via* `uuid4()` |
| `started_at` | `datetime` | *via* `_utcnow()` |
| `ended_at` | `datetime \| None` | `None` |
| `site_index` | `int` | `0` |
| `site_name` | `str \| None` | `None` |
| `uut` | `UUT` | *required* |
| `uut_identity_source` | `str \| None` | `None` |
| `part_definition` | `str \| None` | `None` |
| `part_name` | `str \| None` | `None` |
| `part_revision` | `str \| None` | `None` |
| `station_definition` | `str \| None` | `None` |
| `station_name` | `str \| None` | `None` |
| `station_location` | `str \| None` | `None` |
| `station_hostname` | `str \| None` | `None` |
| `station_serial_number` | `str \| None` | `None` |
| `station_manufacturer` | `str \| None` | `None` |
| `station_model` | `str \| None` | `None` |
| `station_utc_offset_minutes` | `int \| None` | `None` |
| `station_timezone` | `str \| None` | `None` |
| `machine_id` | `str \| None` | `None` |
| `config_hash` | `str \| None` | `None` |
| `fixture_definition` | `str \| None` | `None` |
| `fixture_serial_number` | `str \| None` | `None` |
| `fixture_manufacturer` | `str \| None` | `None` |
| `fixture_model` | `str \| None` | `None` |
| `test_phase` | `str \| None` | `None` |
| `sequence_id` | `str \| None` | `None` |
| `profile` | `str \| None` | `None` |
| `session_inputs` | `dict[str, str]` | `{}` |
| `operator_id` | `str \| None` | `None` |
| `operator_name` | `str \| None` | `None` |
| `git_commit` | `str \| None` | `None` |
| `git_branch` | `str \| None` | `None` |
| `git_remote` | `str \| None` | `None` |
| `project_name` | `str \| None` | `None` |
| `outcome` | `Outcome \| None` | `None` |
| `message` | `str \| None` | `None` |
| `inputs` | `dict[str, Any]` | `{}` |
| `outputs` | `dict[str, Any]` | `{}` |
| `steps` | `list[TestStep]` | `[]` |
| `collected_items` | `list[CollectedItem]` | `[]` |
| `environment_json` | `str \| None` | `None` |

#### `Waveform`

Time-series waveform data with metadata.

| Field | Type | Default |
|---|---|---|
| `t0` | `datetime \| None` | `None` |
| `dt` | `float` | *required* |
| `Y` | `list[float]` | *required* |
| `attributes` | `dict[str, Any]` | `{}` |

#### `XYData`

Paired x/y arrays for related-but-non-time-series data.

| Field | Type | Default |
|---|---|---|
| `x` | `list[float]` | *required* |
| `y` | `list[float]` | *required* |
| `x_unit` | `str \| None` | `None` |
| `y_unit` | `str \| None` | `None` |
| `x_name` | `str \| None` | `None` |
| `y_name` | `str \| None` | `None` |

#### `Outcome`

Canonical terminal outcome of a measurement / step / run.

| Value | Description |
|---|---|
| `'passed'` |  |
| `'failed'` |  |
| `'skipped'` |  |
| `'errored'` |  |
| `'terminated'` |  |
| `'aborted'` |  |
| `'done'` |  |

### Channel store records — `testerkit.data.channels.models`

#### `WiringFilter`

Which of a name's streams a read selects, by wiring.

| Field | Type | Default |
|---|---|---|
| `instrument_role` | `str \| None` | `None` |
| `instrument_channel` | `str \| None` | `None` |
| `uut_pin` | `str \| None` | `None` |
| `site` | `str \| None` | `None` |

#### `ChannelDescriptor`

Metadata for a single channel, written once when first seen.

| Field | Type | Default |
|---|---|---|
| `channel_id` | `str` | *required* |
| `value_type` | `str` | `'scalar:float'` |
| `instrument_role` | `str` | `''` |
| `instrument_resource_name` | `str \| None` | `None` |
| `instrument_channel` | `str \| None` | `None` |
| `uut_pin` | `str \| None` | `None` |
| `site` | `str` | `''` |
| `unit` | `str \| None` | `None` |
| `hostname` | `str` | `''` |
| `session_id` | `str` | `''` |
| `attributes` | `dict[str, Any]` | `{}` |
| `first_seen` | `datetime` | *via* `_utcnow()` |

#### `ChannelRecent`

The recent-samples block of a stream's listing row: the sparkline series and the latest value (see ``channels_recent_query``).

| Field | Type | Default |
|---|---|---|
| `latest` | `Any` | `None` |
| `samples` | `list[Any]` | `[]` |
| `last_updated` | `str \| None` | `None` |

#### `ChannelWithRecent`

A stream's descriptor plus its ``recent`` block — one row of ``/channels``.

| Field | Type | Default |
|---|---|---|
| `channel_id` | `str` | *required* |
| `value_type` | `str` | `'scalar:float'` |
| `instrument_role` | `str` | `''` |
| `instrument_resource_name` | `str \| None` | `None` |
| `instrument_channel` | `str \| None` | `None` |
| `uut_pin` | `str \| None` | `None` |
| `site` | `str` | `''` |
| `unit` | `str \| None` | `None` |
| `hostname` | `str` | `''` |
| `session_id` | `str` | `''` |
| `attributes` | `dict[str, Any]` | `{}` |
| `first_seen` | `datetime` | *via* `_utcnow()` |
| `recent` | `ChannelRecent` | *via* `ChannelRecent()` |

#### `ChannelStreamData`

One stream's rows in a multi-stream query result.

| Field | Type | Default |
|---|---|---|
| `instrument_role` | `str` | `''` |
| `instrument_channel` | `str` | `''` |
| `uut_pin` | `str` | `''` |
| `site` | `str` | `''` |
| `data` | `list[dict[str, Any]]` | `[]` |

#### `ChannelQueryResult`

The result of a channel query: one stream's rows (``data``) or, when the name matched several streams, one entry per stream (``streams``).

| Field | Type | Default |
|---|---|---|
| `channel_id` | `str` | *required* |
| `data` | `list[dict[str, Any]] \| None` | `None` |
| `streams` | `list[ChannelStreamData] \| None` | `None` |

#### `ChannelSample`

A single channel data point delivered to subscribers.

| Field | Type | Default |
|---|---|---|
| `channel_id` | `str` | *required* |
| `received_at` | `datetime` | *required* |
| `sampled_at` | `datetime \| None` | `None` |
| `value` | `Any` | *required* |
| `unit` | `str \| None` | `None` |
| `sample_interval` | `float \| None` | `None` |
| `source_method` | `str` | `''` |
| `session_id` | `str \| None` | `None` |
| `sample_offset` | `int` | `-1` |
| `wiring` | `str` | `''` |
| `site` | `str` | `''` |

#### `ChannelKind`

What a channel's values are, as readers list and choose channels.

| Value | Description |
|---|---|
| `'number'` |  |
| `'bool'` |  |
| `'text'` |  |
| `'array'` |  |
| `'record'` |  |

#### `SubscribePolicy`

How a live subscriber's ring handles samples it hasn't drained yet.

| Value | Description |
|---|---|
| `'all'` |  |
| `'latest'` |  |

### HTTP API request shapes — `testerkit.api.models`

#### `InlineSequence`

A sequence given in the launch: the ``sequences/<id>.yaml`` schema, with no id (it runs as ``inline``).

| Field | Type | Default |
|---|---|---|
| `id` | `str` | `'inline'` |
| `description` | `str \| None` | `None` |
| `roles` | `list[str]` | `[]` |
| `reserve` | `list[str]` | `[]` |
| `params` | `dict[str, Any]` | `{}` |
| `sweeps` | `list[SequenceSweepEntry]` | `[]` |
| `limits` | `dict[str, SequenceLimit \| None]` | `{}` |
| `retry` | `RetryConfig \| None` | `None` |
| `prompts` | `dict[str, PromptConfig \| None]` | `{}` |
| `mocks` | `list[MockEntry]` | `[]` |
| `marks` | `list[dict[str, Any]]` | `[]` |
| `auto_answers` | `dict[str, Any]` | `{}` |
| `on_fail` | `Literal['continue', 'stop'] \| None` | `None` |
| `on_error` | `Literal['continue', 'stop'] \| None` | `None` |
| `timeout_seconds` | `float \| None` | `None` |
| `setup` | `list[SequenceStep \| ActionStep \| CallStep \| PromptStep]` | `[]` |
| `steps` | `list[SequenceStep \| ActionStep \| CallStep \| PromptStep]` | `[]` |
| `cleanup` | `list[SequenceStep \| ActionStep \| CallStep \| PromptStep]` | `[]` |

#### `LaunchRequest`

Request to launch a test run.

| Field | Type | Default |
|---|---|---|
| `uut_part_number` | `str \| None` | `None` |
| `uut_revision` | `str \| None` | `None` |
| `uut_serial_number` | `str \| None` | `None` |
| `uut_serial_numbers` | `dict[str, str] \| None` | `None` |
| `uut_lot_number` | `str \| None` | `None` |
| `station_definition` | `str \| None` | `None` |
| `station_serial_number` | `str \| None` | `None` |
| `fixture_definition` | `str \| None` | `None` |
| `fixture_serial_number` | `str \| None` | `None` |
| `site` | `str \| None` | `None` |
| `test_path` | `str \| list[str] \| None` | `None` |
| `keyword` | `str \| None` | `None` |
| `sequence` | `str \| None` | `None` |
| `no_sequence` | `bool` | `False` |
| `test_profile` | `str \| None` | `None` |
| `no_test_profile` | `bool` | `False` |
| `test_phase` | `str \| None` | `None` |
| `rehearse` | `bool` | `False` |
| `operator_id` | `str \| None` | `None` |
| `mock_instruments` | `bool \| None` | `None` |
| `auto_confirm` | `bool` | `False` |
| `started_by` | `Literal['operator', 'agent']` | `'operator'` |
| `inline_sequence` | `InlineSequence \| None` | `None` |
| `inline_profile` | `ProfileConfig \| None` | `None` |
| `inputs` | `dict[str, str] \| None` | `None` |

#### `RunStatus`

Where a run stands, for any run in the project however it was started.

| Field | Type | Default |
|---|---|---|
| `run_id` | `str` | *required* |
| `status` | `Literal['pending', 'running', 'ended']` | *required* |
| `outcome` | `Outcome \| None` | `None` |
| `message` | `str \| None` | `None` |
| `started_at` | `datetime \| None` | `None` |
| `ended_at` | `datetime \| None` | `None` |
| `progress_pct` | `int` | `0` |
| `current_step` | `str \| None` | `None` |
| `sequence_id` | `str \| None` | `None` |

#### `ActiveRun`

Public summary of one tracked run: its ``RunStatus`` (one vocabulary for a run everywhere, read from the run's own record) with the unit and station it was launched for.

| Field | Type | Default |
|---|---|---|
| `run_id` | `str` | *required* |
| `status` | `Literal['pending', 'running', 'ended']` | *required* |
| `outcome` | `Outcome \| None` | `None` |
| `message` | `str \| None` | `None` |
| `started_at` | `datetime \| None` | `None` |
| `ended_at` | `datetime \| None` | `None` |
| `progress_pct` | `int` | `0` |
| `current_step` | `str \| None` | `None` |
| `sequence_id` | `str \| None` | `None` |
| `uut_serial_number` | `str \| None` | `None` |
| `station_definition` | `str \| None` | `None` |

#### `DialogRespondRequest`

Request body for responding to a dialog.

| Field | Type | Default |
|---|---|---|
| `confirmed` | `bool` | `False` |
| `choice` | `int \| None` | `None` |
| `value` | `str \| None` | `None` |
| `cancelled` | `bool` | `False` |
| `answered_by` | `Literal['operator', 'agent']` | `'operator'` |

#### `NewRequest`

Request body for creating an entity from a template via ``POST /new/{entity_type}``.

| Field | Type | Default |
|---|---|---|
| `template` | `str` | *required* |
| `id` | `str \| None` | `None` |
| `project` | `str \| None` | `None` |

#### `SaveRequest`

Request body for saving an entity via the unified save endpoint.

| Field | Type | Default |
|---|---|---|
| `content` | `dict[str, Any]` | *required* |
| `project` | `str \| None` | `None` |
| `version` | `str \| None` | `None` |
| `preview` | `bool` | `False` |

### HTTP API response shapes — `testerkit.api.responses`

#### `RunResponse`

One run as the API lists it: ``file_path``, a storage path, is left out.

| Field | Type | Default |
|---|---|---|
| `run_id` | `str \| None` | `None` |
| `session_id` | `str \| None` | `None` |
| `site_index` | `int \| None` | `None` |
| `site_name` | `str \| None` | `None` |
| `uut_serial_number` | `str \| None` | `None` |
| `uut_part_number` | `str \| None` | `None` |
| `uut_revision` | `str \| None` | `None` |
| `uut_lot_number` | `str \| None` | `None` |
| `uut_identity_source` | `str \| None` | `None` |
| `station_definition` | `str \| None` | `None` |
| `station_name` | `str \| None` | `None` |
| `station_hostname` | `str \| None` | `None` |
| `station_serial_number` | `str \| None` | `None` |
| `station_manufacturer` | `str \| None` | `None` |
| `station_model` | `str \| None` | `None` |
| `station_utc_offset_minutes` | `int \| None` | `None` |
| `station_timezone` | `str \| None` | `None` |
| `machine_id` | `str \| None` | `None` |
| `config_hash` | `str \| None` | `None` |
| `fixture_definition` | `str \| None` | `None` |
| `fixture_serial_number` | `str \| None` | `None` |
| `fixture_manufacturer` | `str \| None` | `None` |
| `fixture_model` | `str \| None` | `None` |
| `outcome` | `str \| None` | `None` |
| `message` | `str \| None` | `None` |
| `started_at` | `datetime \| None` | `None` |
| `ended_at` | `datetime \| None` | `None` |
| `num_measurements` | `int \| None` | `None` |
| `num_steps` | `int \| None` | `None` |
| `test_phase` | `str \| None` | `None` |
| `sequence_id` | `str \| None` | `None` |
| `profile_id` | `str \| None` | `None` |
| `part_definition` | `str \| None` | `None` |
| `part_name` | `str \| None` | `None` |
| `part_revision` | `str \| None` | `None` |
| `operator_id` | `str \| None` | `None` |
| `operator_name` | `str \| None` | `None` |
| `project_name` | `str \| None` | `None` |
| `station_location` | `str \| None` | `None` |
| `git_commit` | `str \| None` | `None` |
| `git_branch` | `str \| None` | `None` |
| `git_remote` | `str \| None` | `None` |
| `python_version` | `str \| None` | `None` |
| `testerkit_version` | `str \| None` | `None` |
| `env_fingerprint` | `str \| None` | `None` |

#### `RunsListResponse`

``GET /runs`` — list of recent runs (denormalized run-level summaries).

| Field | Type | Default |
|---|---|---|
| `runs` | `list[RunResponse]` | *required* |

#### `StepResponse`

One step or vector row as the API answers it: ``file_path``, a storage path, is left out.

| Field | Type | Default |
|---|---|---|
| `run_id` | `str \| None` | `None` |
| `session_id` | `str \| None` | `None` |
| `site_index` | `int \| None` | `None` |
| `site_name` | `str \| None` | `None` |
| `step_index` | `int \| None` | `None` |
| `step_name` | `str \| None` | `None` |
| `step_path` | `str \| None` | `None` |
| `parent_path` | `str \| None` | `None` |
| `vector_index` | `int \| None` | `None` |
| `vector_outer_index` | `int \| None` | `None` |
| `vector_retry` | `int \| None` | `None` |
| `outcome` | `str \| None` | `None` |
| `message` | `str \| None` | `None` |
| `started_at` | `datetime \| None` | `None` |
| `ended_at` | `datetime \| None` | `None` |
| `duration_s` | `float \| None` | `None` |
| `measurement_count` | `int \| None` | `None` |
| `step_retry` | `int \| None` | `None` |
| `markers` | `str \| None` | `None` |
| `step_type` | `str \| None` | `None` |
| `step_section` | `str \| None` | `None` |
| `step_target` | `str \| None` | `None` |
| `uut_serial_number` | `str \| None` | `None` |
| `station_definition` | `str \| None` | `None` |
| `inputs` | `dict[str, Any]` | `{}` |
| `outputs` | `dict[str, Any]` | `{}` |

#### `StepNodeResponse`

One node of the step tree: the step, its vector rows and its child steps.

| Field | Type | Default |
|---|---|---|
| `step` | `StepResponse` | *required* |
| `vectors` | `list[StepResponse]` | `[]` |
| `children` | `list[StepNodeResponse]` | `[]` |

#### `MeasurementsListResponse`

``GET /runs/{run_id}/measurements`` — flat measurement rows.

| Field | Type | Default |
|---|---|---|
| `measurements` | `list[dict[str, Any]]` | *required* |

#### `StepsListResponse`

``GET /runs/{run_id}/steps`` — ordered step rows.

| Field | Type | Default |
|---|---|---|
| `steps` | `list[StepResponse]` | *required* |

#### `StepsTreeResponse`

``GET /runs/{run_id}/steps/tree`` — hierarchical step tree.

| Field | Type | Default |
|---|---|---|
| `tree` | `list[StepNodeResponse]` | *required* |

#### `RunLaunchResponse`

``POST /runs`` — kick-off acknowledgement.

| Field | Type | Default |
|---|---|---|
| `run_id` | `str` | *required* |
| `status` | `Literal['running']` | *required* |
| `live_url` | `str \| None` | `None` |

#### `ActiveRunsResponse`

``GET /active`` — currently-tracked runs.

| Field | Type | Default |
|---|---|---|
| `active_runs` | `list[ActiveRun]` | *required* |
| `count` | `int` | *required* |

#### `DialogsListResponse`

``GET /dialogs`` — the open operator dialogs of the project.

| Field | Type | Default |
|---|---|---|
| `dialogs` | `list[OpenDialog]` | *required* |

#### `DialogRespondAck`

``POST /dialogs/{dialog_id}/respond`` — the answer was offered; the asking run decides.

| Field | Type | Default |
|---|---|---|
| `status` | `Literal['offered']` | *required* |

#### `StationResponse`

``GET /stations/{id}`` — the station with its id.

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `name` | `str \| None` | `None` |
| `base` | `str \| None` | `None` |
| `hostname` | `str \| None` | `None` |
| `location` | `str \| None` | `None` |
| `manufacturer` | `str \| None` | `None` |
| `model` | `str \| None` | `None` |
| `revision` | `str \| None` | `None` |
| `timezone` | `str \| None` | `None` |
| `description` | `str \| None` | `None` |
| `instruments` | `dict[str, StationInstrumentConfig]` | `{}` |
| `files` | `DefinitionFiles` | *required* |
| `version` | `str \| None` | `None` |

#### `PartResponse`

``GET /parts/{id}`` — the part with its id.

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `name` | `str \| None` | `None` |
| `part_number` | `str \| None` | `None` |
| `base` | `str \| None` | `None` |
| `description` | `str \| None` | `None` |
| `revision` | `str \| None` | `None` |
| `datasheet` | `str \| None` | `None` |
| `schematic` | `str \| None` | `None` |
| `driver` | `str \| None` | `None` |
| `pins` | `dict[str, Pin]` | `{}` |
| `signal_groups` | `dict[str, SignalGroup]` | `{}` |
| `characteristics` | `dict[str, PartCharacteristic]` | `{}` |
| `files` | `DefinitionFiles` | *required* |
| `version` | `str \| None` | `None` |

#### `SequenceResponse`

``GET /sequences/{id}`` — the sequence with its id.

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `description` | `str \| None` | `None` |
| `roles` | `list[str]` | `[]` |
| `reserve` | `list[str]` | `[]` |
| `params` | `dict[str, Any]` | `{}` |
| `sweeps` | `list[SequenceSweepEntry]` | `[]` |
| `limits` | `dict[str, SequenceLimit \| None]` | `{}` |
| `retry` | `RetryConfig \| None` | `None` |
| `prompts` | `dict[str, PromptConfig \| None]` | `{}` |
| `mocks` | `list[MockEntry]` | `[]` |
| `marks` | `list[dict[str, Any]]` | `[]` |
| `auto_answers` | `dict[str, Any]` | `{}` |
| `on_fail` | `Literal['continue', 'stop'] \| None` | `None` |
| `on_error` | `Literal['continue', 'stop'] \| None` | `None` |
| `timeout_seconds` | `float \| None` | `None` |
| `setup` | `list[SequenceStep \| ActionStep \| CallStep \| PromptStep]` | `[]` |
| `steps` | `list[SequenceStep \| ActionStep \| CallStep \| PromptStep]` | `[]` |
| `cleanup` | `list[SequenceStep \| ActionStep \| CallStep \| PromptStep]` | `[]` |
| `version` | `str \| None` | `None` |

#### `FixtureResponse`

``GET /fixtures/{id}`` — the fixture with its id.

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `name` | `str \| None` | `None` |
| `base` | `str \| None` | `None` |
| `parts` | `list[str] \| None` | `None` |
| `stations` | `list[str] \| None` | `None` |
| `serialized` | `bool` | `False` |
| `manufacturer` | `str \| None` | `None` |
| `model` | `str \| None` | `None` |
| `revision` | `str \| None` | `None` |
| `uut_resource_name` | `str \| None` | `None` |
| `driver` | `str \| None` | `None` |
| `resource_name` | `str \| None` | `None` |
| `instruments` | `dict[str, StationInstrumentConfig]` | `{}` |
| `connections` | `dict[str, FixtureConnection]` | `{}` |
| `sites` | `list[FixtureSite]` | `[]` |
| `description` | `str \| None` | `None` |
| `files` | `DefinitionFiles` | *required* |
| `version` | `str \| None` | `None` |

#### `InstrumentResponse`

``GET /instruments/{id}`` — the instrument definition with its id.

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `manufacturer` | `str` | *required* |
| `model` | `str` | *required* |
| `name` | `str \| None` | `None` |
| `description` | `str \| None` | `None` |
| `type` | `str` | *required* |
| `base` | `str \| None` | `None` |
| `datasheet` | `str \| None` | `None` |
| `revision` | `str \| None` | `None` |
| `driver` | `str \| None` | `None` |
| `interfaces` | `list[str]` | `[]` |
| `form_factor` | `str \| None` | `None` |
| `channels` | `dict[str, ChannelTopology]` | `{}` |
| `attributes` | `dict[str, Attribute]` | `{}` |
| `capabilities` | `list[InstrumentCapability]` | `[]` |
| `files` | `DefinitionFiles` | *required* |
| `version` | `str \| None` | `None` |

#### `PartsListResponse`

``GET /parts`` — each part as ``GET /parts/{id}`` returns it (Y218 (68)).

| Field | Type | Default |
|---|---|---|
| `parts` | `list[PartResponse]` | *required* |
| `problems` | `list[ConfigProblem]` | *required* |

#### `PartRequirementsResponse`

``GET /parts/{part_id}/requirements`` — required capabilities.

| Field | Type | Default |
|---|---|---|
| `part_id` | `str` | *required* |
| `requirements` | `list[RequirementSummary]` | *required* |

#### `StationsListResponse`

``GET /stations`` — each station as ``GET /stations/{id}`` returns it (Y218 (68)).

| Field | Type | Default |
|---|---|---|
| `stations` | `list[StationResponse]` | *required* |
| `problems` | `list[ConfigProblem]` | *required* |

#### `SequenceSummary`

One sequence in ``GET /sequences``: its id and interface, e.g. ``buck(temp=25, vin=5.0)``.

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `interface` | `str` | *required* |
| `description` | `str \| None` | `None` |
| `step_count` | `int` | *required* |
| `version` | `str \| None` | `None` |

#### `SequencesListResponse`

``GET /sequences`` — sequence summaries.

| Field | Type | Default |
|---|---|---|
| `sequences` | `list[SequenceSummary]` | *required* |
| `problems` | `list[ConfigProblem]` | *required* |

#### `FixturesListResponse`

``GET /fixtures`` — each fixture as ``GET /fixtures/{id}`` returns it (Y218 (68)).

| Field | Type | Default |
|---|---|---|
| `fixtures` | `list[FixtureResponse]` | *required* |
| `problems` | `list[ConfigProblem]` | *required* |

#### `ProfilesListResponse`

``GET /profiles`` — every profile (each is its own file).

| Field | Type | Default |
|---|---|---|
| `profiles` | `list[ProfileEntry]` | *required* |
| `problems` | `list[ConfigProblem]` | *required* |

#### `LimitOrigin`

One limit of a step and the layer it comes from.

| Field | Type | Default |
|---|---|---|
| `name` | `str` | *required* |
| `origin` | `Literal['profile', 'step', 'sequence default', 'removed by profile', 'removed by step']` | *required* |
| `value` | `str \| None` | `None` |

#### `SettingView`

One resolved setting of a step (params, sweeps, retry, marks, the stop and timeout settings) and its layer.

| Field | Type | Default |
|---|---|---|
| `name` | `str` | *required* |
| `value` | `str \| None` | `None` |
| `origin` | `Literal['profile', 'step', 'sequence default', 'profile default', 'removed by profile', 'removed by step']` | *required* |

#### `ProfileStepView`

One step of a profile's sequence as the profile leaves it.

| Field | Type | Default |
|---|---|---|
| `path` | `str` | *required* |
| `kind` | `Literal['test', 'action', 'call', 'prompt']` | *required* |
| `target` | `str` | *required* |
| `description` | `str \| None` | `None` |
| `skipped` | `bool` | *required* |
| `overrides` | `list[str]` | *required* |
| `limits` | `list[LimitOrigin]` | *required* |
| `marks` | `list[str]` | *required* |
| `settings` | `list[SettingView]` | `[]` |

#### `ProfileKeyMatch`

One ``steps:`` key of a profile and what it names.

| Field | Type | Default |
|---|---|---|
| `key` | `str` | *required* |
| `matched` | `list[str]` | *required* |

#### `ProfileDetail`

``GET /profiles/{id}``: a profile plus, when it names a sequence, its steps resolved.

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `config` | `ProfileConfig` | *required* |
| `steps` | `list[ProfileStepView]` | *required* |
| `keys` | `list[ProfileKeyMatch]` | *required* |
| `version` | `str \| None` | `None` |

#### `StationCapabilitiesResponse`

``GET /stations/{station_id}/capabilities`` — what the station provides.

| Field | Type | Default |
|---|---|---|
| `station_id` | `str` | *required* |
| `capabilities` | `list[CapabilitySummary]` | *required* |

#### `InstrumentTypesResponse`

``GET /instruments/types`` — distinct catalog instrument types.

| Field | Type | Default |
|---|---|---|
| `instrument_types` | `list[str]` | *required* |
| `problems` | `list[ConfigProblem]` | *required* |

#### `InstrumentsListResponse`

``GET /instruments`` — each as ``GET /instruments/{id}`` returns it (Y218 (68)).

| Field | Type | Default |
|---|---|---|
| `instruments` | `list[InstrumentResponse]` | *required* |
| `problems` | `list[ConfigProblem]` | *required* |

#### `AssetRow`

One asset record: a physical copy of an instrument, a fixture or a station.

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `kind` | `Literal['instrument', 'fixture', 'station']` | *required* |
| `serial_number` | `str` | *required* |
| `location` | `str \| None` | `None` |
| `instrument` | `str \| None` | `None` |
| `fixture` | `str \| None` | `None` |
| `station` | `str \| None` | `None` |
| `hostname` | `str \| None` | `None` |
| `uut_resource_name` | `str \| None` | `None` |
| `resource_name` | `str \| None` | `None` |
| `sites` | `dict[str, FixtureAssetSite] \| None` | `None` |
| `instruments` | `dict[str, AssetRole] \| None` | `None` |
| `cal_due` | `date \| None` | `None` |
| `cal_last` | `date \| None` | `None` |
| `cal_certificate` | `str \| None` | `None` |
| `cal_lab` | `str \| None` | `None` |
| `version` | `str \| None` | `None` |

#### `AssetsResponse`

``GET /assets`` — asset records: one per physical copy of an instrument, fixture or station.

| Field | Type | Default |
|---|---|---|
| `assets` | `list[AssetRow]` | *required* |
| `problems` | `list[ConfigProblem]` | *required* |

#### `MetricsResponse`

Shared shape for ``GET /metrics/*`` endpoints.

| Field | Type | Default |
|---|---|---|
| `data` | `list[dict[str, Any]]` | `[]` |

#### `InputSetCellsResponse`

``POST /metrics/input-set-cells`` — one cell per input set, scope, outcome, attempt and limit set over the requested window.

| Field | Type | Default |
|---|---|---|
| `data` | `list[InputSetCell]` | *required* |

#### `InputSetCellsBatchResponse`

``POST /metrics/input-set-cells/batch`` — one single-route response per request, in the order of the requests.

| Field | Type | Default |
|---|---|---|
| `data` | `list[InputSetCellsResponse]` | *required* |

#### `InputSetDaysResponse`

``POST /metrics/input-set-days`` — the day rows behind the cells of the requested window, oldest day first.

| Field | Type | Default |
|---|---|---|
| `data` | `list[MeasurementDaySummaryRow]` | *required* |

#### `InputSetsResponse`

``POST /metrics/input-sets`` — the input sets of one measurement identity: short code and full canonical set.

| Field | Type | Default |
|---|---|---|
| `data` | `list[InputSetsCatalogRow]` | *required* |

#### `MeasurementIdentitiesResponse`

``GET /metrics/measurement-identities`` — the measurement identities seen on each part and station.

| Field | Type | Default |
|---|---|---|
| `data` | `list[MeasurementCombinationsCatalogRow]` | *required* |

#### `StationDayLabelResponse`

``GET /metrics/station-day-label`` — the label for the station days of the runs in view.

| Field | Type | Default |
|---|---|---|
| `data` | `StationDayLabel` | *required* |

#### `InputSetValuesResponse`

``POST /metrics/input-set-values`` — the raw measurement rows of one input set, with the requested ``include`` fields in each row's ``inputs`` / ``outputs`` (``file_path`` omitted).

| Field | Type | Default |
|---|---|---|
| `data` | `list[InputSetValueRow]` | *required* |

#### `FileCatalogRow`

One artifact of the file catalog. ``uri`` is the address of its bytes.

| Field | Type | Default |
|---|---|---|
| `uri` | `str` | *required* |
| `session_id` | `str \| None` | *required* |
| `run_id` | `str \| None` | *required* |
| `name` | `str \| None` | *required* |
| `path` | `str \| None` | *required* |
| `mime` | `str \| None` | *required* |
| `extension` | `str \| None` | *required* |
| `size_bytes` | `int \| None` | *required* |
| `instrument_role` | `str \| None` | *required* |
| `instrument_resource_name` | `str \| None` | *required* |
| `created_at` | `datetime \| None` | *required* |
| `attributes` | `str \| None` | *required* |

#### `FilesCatalogResponse`

``GET /files/catalog`` — catalog rows, newest first.

| Field | Type | Default |
|---|---|---|
| `files` | `list[FileCatalogRow]` | *required* |

#### `EventsResponse`

``GET /events`` — matching events, oldest first.

| Field | Type | Default |
|---|---|---|
| `events` | `list[dict[str, Any]]` | *required* |
| `count` | `int` | *required* |

#### `SessionsResponse`

``GET /sessions`` — the ``session.started`` event of each listed session.

| Field | Type | Default |
|---|---|---|
| `sessions` | `list[dict[str, Any]]` | *required* |
| `count` | `int` | *required* |

#### `SessionDetailResponse`

``GET /sessions/{session_id}`` — every event of one session.

| Field | Type | Default |
|---|---|---|
| `session_id` | `str` | *required* |
| `events` | `list[dict[str, Any]]` | *required* |

#### `ChannelsListResponse`

``GET /channels`` — one descriptor per stream and kind.

| Field | Type | Default |
|---|---|---|
| `channels` | `list[ChannelDescriptor]` | *required* |

#### `ChannelsRecentResponse`

``GET /channels/_recent`` — each stream and kind's descriptor with its recent samples.

| Field | Type | Default |
|---|---|---|
| `channels` | `list[ChannelWithRecent]` | *required* |

#### `ChannelDataResponse`

``GET /channels/{channel_id}`` when one stream (or none) matches.

| Field | Type | Default |
|---|---|---|
| `channel_id` | `str` | *required* |
| `data` | `list[dict[str, Any]]` | *required* |

#### `ChannelStreamsResponse`

``GET /channels/{channel_id}`` when the name matches several streams.

| Field | Type | Default |
|---|---|---|
| `channel_id` | `str` | *required* |
| `streams` | `list[ChannelStreamData]` | *required* |

#### `DiscoveredResource`

One instrument a scan found; identity fields are null when it reported none.

| Field | Type | Default |
|---|---|---|
| `resource_name` | `str` | *required* |
| `protocol` | `str` | *required* |
| `manufacturer` | `str \| None` | *required* |
| `model` | `str \| None` | *required* |
| `serial` | `str \| None` | *required* |
| `type` | `str \| None` | *required* |
| `definition` | `str \| None` | *required* |

#### `DiscoverResponse`

``GET /discover`` — the instruments found.

| Field | Type | Default |
|---|---|---|
| `success` | `bool` | *required* |
| `count` | `int` | *required* |
| `protocols_scanned` | `list[str]` | *required* |
| `available_protocols` | `list[str]` | *required* |
| `resources` | `list[DiscoveredResource]` | *required* |

#### `OpenEntityResponse`

``GET /open`` — the UI address of an entity.

| Field | Type | Default |
|---|---|---|
| `success` | `bool` | *required* |
| `url` | `str` | *required* |
| `message` | `str` | *required* |

#### `YamlSchemaResponse`

``GET /schema/{yaml_type}`` — the JSON Schema of one YAML file type.

| Field | Type | Default |
|---|---|---|
| `success` | `bool` | *required* |
| `type` | `str` | *required* |
| `schema` | `dict[str, Any]` | *required* |

#### `SaveResponse`

``POST /save/{entity_type}/{entity_id}`` — what was written, or would be.

| Field | Type | Default |
|---|---|---|
| `success` | `bool` | *required* |
| `id` | `str \| None` | `None` |
| `path` | `str` | *required* |
| `diff` | `str \| None` | `None` |
| `version` | `str \| None` | `None` |
| `warnings` | `list[str] \| None` | `None` |

#### `NewEntityResponse`

``POST /new/{entity_type}`` — the definition copied from a template.

| Field | Type | Default |
|---|---|---|
| `success` | `bool` | *required* |
| `id` | `str` | *required* |
| `path` | `str` | *required* |
| `template` | `str` | *required* |

#### `ReadTemplateResponse`

``GET /read`` of a ``template:`` path.

| Field | Type | Default |
|---|---|---|
| `type` | `Literal['template', 'reference']` | *required* |
| `name` | `str` | *required* |
| `content` | `str` | *required* |
| `notes` | `list[str] \| None` | `None` |

#### `DirectoryEntry`

One entry of a directory.

| Field | Type | Default |
|---|---|---|
| `name` | `str` | *required* |
| `type` | `Literal['dir', 'file']` | *required* |

#### `ReadDirectoryResponse`

``GET /read`` of a directory.

| Field | Type | Default |
|---|---|---|
| `type` | `Literal['directory']` | *required* |
| `path` | `str` | *required* |
| `contents` | `list[DirectoryEntry]` | *required* |

#### `ReadFileResponse`

``GET /read`` of a project file or a ``docs:`` page.

| Field | Type | Default |
|---|---|---|
| `type` | `Literal['file', 'docs']` | *required* |
| `path` | `str` | *required* |
| `content` | `str` | *required* |

#### `ValidatedFile`

One validated file.

| Field | Type | Default |
|---|---|---|
| `file` | `str` | *required* |
| `status` | `Literal['OK', 'FAIL']` | *required* |
| `errors` | `list[str]` | *required* |

#### `ValidateResponse`

``GET /validate`` — one result per file; ``not_checked`` says why the rest was skipped.

| Field | Type | Default |
|---|---|---|
| `files` | `list[ValidatedFile]` | *required* |
| `passed` | `int` | *required* |
| `failed` | `int` | *required* |
| `not_checked` | `str \| None` | `None` |

#### `EnumCandidate`

One enum value an abbreviation can mean.

| Field | Type | Default |
|---|---|---|
| `enum_value` | `str` | *required* |
| `enum_type` | `str` | *required* |
| `name` | `str` | *required* |
| `instrument_classes` | `list[str]` | *required* |
| `matched_on` | `str` | *required* |

#### `EnumLookupResponse`

``GET /enum/{abbrev}`` — candidates; ``message`` is present when there is none.

| Field | Type | Default |
|---|---|---|
| `term` | `str` | *required* |
| `candidates` | `list[EnumCandidate]` | *required* |
| `message` | `str \| None` | `None` |

#### `EnumReferenceResponse`

``GET /enum-reference`` — the reference table as markdown.

| Field | Type | Default |
|---|---|---|
| `markdown` | `str` | *required* |

### Definition files (in a definition's response) — `testerkit.models.definition_files`

#### `DefinitionFile`

One file of a definition's chain: its id and its path (relative to ``relative_to``, or absolute for a file outside it).

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `path` | `str` | *required* |

#### `DefinitionFiles`

The files a definition was merged from — itself first, then each base — and the folder their paths are relative to (Y218 (48)).

| Field | Type | Default |
|---|---|---|
| `relative_to` | `str` | *required* |
| `chain` | `list[DefinitionFile]` | *required* |

#### `SaveResult`

What saving a definition file did, or with ``preview`` would do.

| Field | Type | Default |
|---|---|---|
| `path` | `Path` | *required* |
| `diff` | `str` | *required* |
| `version` | `str \| None` | *required* |

### Capability matching (the `match` response) — `testerkit.matching.service`

#### `CapabilityRequirement`

A required instrument capability derived from a part characteristic.

| Field | Type | Default |
|---|---|---|
| `capability` | `PartCharacteristic` | *required* |
| `characteristic_name` | `str` | *required* |
| `pins` | `list[str]` | `[]` |

#### `StationCapability`

A capability provided by a station instrument.

| Field | Type | Default |
|---|---|---|
| `capability` | `InstrumentCapability` | *required* |
| `instrument_type` | `str` | *required* |
| `role` | `str` | *required* |
| `channel` | `str \| None` | `None` |

#### `CapabilityMatch`

Result of matching a single requirement to a capability.

| Field | Type | Default |
|---|---|---|
| `requirement` | `CapabilityRequirement` | *required* |
| `matched_by` | `StationCapability \| None` | `None` |
| `satisfied` | `bool` | `False` |
| `unspecified` | `list[str]` | `[]` |
| `unchecked` | `list[str]` | `[]` |

#### `MatchResult`

Result of matching all requirements against available capabilities.

| Field | Type | Default |
|---|---|---|
| `compatible` | `bool` | `False` |
| `matches` | `list[CapabilityMatch]` | `[]` |
| `missing` | `list[CapabilityRequirement]` | `[]` |
| `unused` | `list[StationCapability]` | `[]` |
| `unchecked` | `list[str]` | `[]` |
| `problems` | `list[str]` | `[]` |

#### `StationMatch`

Summary of a station's compatibility with a part.

| Field | Type | Default |
|---|---|---|
| `station_id` | `str` | *required* |
| `station_name` | `str` | *required* |
| `compatible` | `bool` | *required* |
| `match_result` | `MatchResult` | *required* |

#### `PartialStationMatch`

Summary of a station's partial compatibility with a part.

| Field | Type | Default |
|---|---|---|
| `station_id` | `str` | *required* |
| `station_name` | `str` | *required* |
| `location` | `str \| None` | `None` |
| `coverage_pct` | `int` | *required* |
| `satisfied_count` | `int` | *required* |
| `total_count` | `int` | *required* |
| `missing` | `list[str]` | `[]` |

#### `MatchStationRow`

One station's coverage of a part in ``GET /match?part_definition=X``.

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `name` | `str \| None` | `None` |
| `location` | `str \| None` | `None` |
| `coverage` | `int` | *required* |
| `satisfied` | `int` | *required* |
| `total` | `int` | *required* |
| `missing` | `list[str]` | *required* |
| `problems` | `list[str]` | `[]` |
| `unchecked` | `list[str]` | `[]` |

#### `MatchedBy`

The station capability that covers a requirement.

| Field | Type | Default |
|---|---|---|
| `role` | `str` | *required* |
| `capability` | `str` | *required* |
| `channel` | `str \| None` | `None` |

#### `RequirementMatch`

One requirement and what covers it (``None``: nothing does).

| Field | Type | Default |
|---|---|---|
| `characteristic` | `str \| None` | `None` |
| `function` | `str` | *required* |
| `direction` | `str` | *required* |
| `matched_by` | `MatchedBy \| None` | `None` |

#### `MatchSingleResponse`

``GET /match?part_definition=X&station_definition=Y`` — that station's row plus what covers each requirement (Y218 (47)).

| Field | Type | Default |
|---|---|---|
| `id` | `str` | *required* |
| `name` | `str \| None` | `None` |
| `location` | `str \| None` | `None` |
| `coverage` | `int` | *required* |
| `satisfied` | `int` | *required* |
| `total` | `int` | *required* |
| `missing` | `list[str]` | *required* |
| `problems` | `list[str]` | `[]` |
| `unchecked` | `list[str]` | `[]` |
| `compatible` | `bool` | *required* |
| `matches` | `list[RequirementMatch]` | *required* |

#### `MatchBuckets`

Stations grouped by how much of the part they cover.

| Field | Type | Default |
|---|---|---|
| `compatible` | `list[MatchStationRow]` | *required* |
| `partial` | `list[MatchStationRow]` | *required* |
| `incompatible` | `list[MatchStationRow]` | *required* |

#### `MatchAllResponse`

``GET /match?part_definition=X`` — all-stations match result.

| Field | Type | Default |
|---|---|---|
| `part_id` | `str` | *required* |
| `stations` | `MatchBuckets` | *required* |

### Query API row records — `testerkit.analysis.runs_query`

#### `RunRow`

One row from the ``runs`` table — denormalized run-level summary.

| Field | Type | Default |
|---|---|---|
| `file_path` | `str \| None` | `None` |
| `run_id` | `str \| None` | `None` |
| `session_id` | `str \| None` | `None` |
| `site_index` | `int \| None` | `None` |
| `site_name` | `str \| None` | `None` |
| `uut_serial_number` | `str \| None` | `None` |
| `uut_part_number` | `str \| None` | `None` |
| `uut_revision` | `str \| None` | `None` |
| `uut_lot_number` | `str \| None` | `None` |
| `uut_identity_source` | `str \| None` | `None` |
| `station_definition` | `str \| None` | `None` |
| `station_name` | `str \| None` | `None` |
| `station_hostname` | `str \| None` | `None` |
| `station_serial_number` | `str \| None` | `None` |
| `station_manufacturer` | `str \| None` | `None` |
| `station_model` | `str \| None` | `None` |
| `station_utc_offset_minutes` | `int \| None` | `None` |
| `station_timezone` | `str \| None` | `None` |
| `machine_id` | `str \| None` | `None` |
| `config_hash` | `str \| None` | `None` |
| `fixture_definition` | `str \| None` | `None` |
| `fixture_serial_number` | `str \| None` | `None` |
| `fixture_manufacturer` | `str \| None` | `None` |
| `fixture_model` | `str \| None` | `None` |
| `outcome` | `str \| None` | `None` |
| `message` | `str \| None` | `None` |
| `started_at` | `datetime \| None` | `None` |
| `ended_at` | `datetime \| None` | `None` |
| `num_measurements` | `int \| None` | `None` |
| `num_steps` | `int \| None` | `None` |
| `test_phase` | `str \| None` | `None` |
| `sequence_id` | `str \| None` | `None` |
| `profile_id` | `str \| None` | `None` |
| `part_definition` | `str \| None` | `None` |
| `part_name` | `str \| None` | `None` |
| `part_revision` | `str \| None` | `None` |
| `operator_id` | `str \| None` | `None` |
| `operator_name` | `str \| None` | `None` |
| `project_name` | `str \| None` | `None` |
| `station_location` | `str \| None` | `None` |
| `git_commit` | `str \| None` | `None` |
| `git_branch` | `str \| None` | `None` |
| `git_remote` | `str \| None` | `None` |
| `python_version` | `str \| None` | `None` |
| `testerkit_version` | `str \| None` | `None` |
| `env_fingerprint` | `str \| None` | `None` |

#### `RefusedRunFiles`

Run files the index refused, counted by reason.

| Field | Type | Default |
|---|---|---|
| `older_format` | `int` | `0` |
| `older_versions` | `list[str]` | `[]` |
| `newer_format` | `int` | `0` |
| `newer_versions` | `list[str]` | `[]` |
| `unreadable` | `int` | `0` |
| `not_stored` | `int` | `0` |

#### `RefusedRun`

One run the index refused, as recorded at refusal.

| Field | Type | Default |
|---|---|---|
| `run_id` | `str \| None` | `None` |
| `started_at` | `datetime \| None` | `None` |
| `uut_serial_number` | `str \| None` | `None` |
| `project_name` | `str \| None` | `None` |
| `station_name` | `str \| None` | `None` |
| `reason` | `RefusalReason` | *required* |
| `error` | `str \| None` | `None` |
| `refused_version` | `str \| None` | `None` |
| `last_attempt` | `datetime \| None` | `None` |
| `file` | `str` | *required* |

### Query API row records (steps) — `testerkit.analysis.steps_query`

#### `StepRow`

One row from the ``steps`` table — full denormalized run + step context.

| Field | Type | Default |
|---|---|---|
| `file_path` | `str \| None` | `None` |
| `run_id` | `str \| None` | `None` |
| `session_id` | `str \| None` | `None` |
| `site_index` | `int \| None` | `None` |
| `site_name` | `str \| None` | `None` |
| `step_index` | `int \| None` | `None` |
| `step_name` | `str \| None` | `None` |
| `step_path` | `str \| None` | `None` |
| `parent_path` | `str \| None` | `None` |
| `vector_index` | `int \| None` | `None` |
| `vector_outer_index` | `int \| None` | `None` |
| `vector_retry` | `int \| None` | `None` |
| `outcome` | `str \| None` | `None` |
| `message` | `str \| None` | `None` |
| `started_at` | `datetime \| None` | `None` |
| `ended_at` | `datetime \| None` | `None` |
| `duration_s` | `float \| None` | `None` |
| `measurement_count` | `int \| None` | `None` |
| `step_retry` | `int \| None` | `None` |
| `markers` | `str \| None` | `None` |
| `step_type` | `str \| None` | `None` |
| `step_section` | `str \| None` | `None` |
| `step_target` | `str \| None` | `None` |
| `uut_serial_number` | `str \| None` | `None` |
| `station_definition` | `str \| None` | `None` |
| `inputs` | `dict[str, Any]` | `{}` |
| `outputs` | `dict[str, Any]` | `{}` |

#### `StepNode`

One node in a hierarchical step tree, built from ``step_path``.

| Field | Type | Default |
|---|---|---|
| `step` | `StepRow` | *required* |
| `vectors` | `list[StepRow]` | `[]` |
| `children` | `list[StepNode]` | `[]` |

### Query API facets & filters — `testerkit.analysis.measurement_facets`

#### `FieldRef`

Reference to a named field, identified by (role, name).

| Field | Type | Default |
|---|---|---|
| `role` | `FieldRole` | *required* |
| `name` | `str` | *required* |
| `value_type` | `str \| None` | `None` |

#### `FixedColumnDescriptor`

One plottable fixed column from the measurements view.

| Field | Type | Default |
|---|---|---|
| `name` | `str` | *required* |
| `column_type` | `str` | *required* |

#### `DynamicFieldDescriptor`

One role-keyed field discovered in the catalog.

| Field | Type | Default |
|---|---|---|
| `role` | `FieldRole` | *required* |
| `name` | `str` | *required* |
| `value_types` | `list[str]` | *required* |

#### `ColumnSchema`

Return type of ``MeasurementsQuery.describe_columns()``.

| Field | Type | Default |
|---|---|---|
| `fixed` | `list[FixedColumnDescriptor]` | *required* |
| `fields` | `list[DynamicFieldDescriptor]` | *required* |

#### `FacetSpec`

Self-describing definition of one filter facet.

| Field | Type | Default |
|---|---|---|
| `column` | `str` | *required* |
| `kind` | `FacetKind` | *required* |
| `enum_class` | `type[StrEnum] \| None` | `None` |
| `label` | `str` | *required* |
| `description` | `str` | `''` |
| `param` | `str` | `''` |
| `expr` | `str` | `''` |

#### `FacetOption`

One pickable value within a facet, with the row count it covers.

| Field | Type | Default |
|---|---|---|
| `value` | `str` | *required* |
| `count` | `int` | *required* |

#### `SummaryCounts`

Cardinality stats for the cardinality badge — single query result.

| Field | Type | Default |
|---|---|---|
| `total_rows` | `int` | *required* |
| `distinct_runs` | `int` | *required* |
| `distinct_measurements` | `int` | *required* |
| `distinct_parts` | `int` | *required* |

#### `ParametricRow`

One long-format row from a scatter / line / bar parametric query.

| Field | Type | Default |
|---|---|---|
| `x` | `float \| str \| datetime \| date \| None` | `None` |
| `y` | `float` | *required* |
| `group` | `str` | `''` |

#### `HistogramRow`

One bin in a histogram result. ``x`` is the bin midpoint.

| Field | Type | Default |
|---|---|---|
| `bin` | `int` | *required* |
| `x` | `float` | *required* |
| `y` | `int` | *required* |
| `group` | `str` | `''` |

#### `YieldRow`

One row from :meth:`MeasurementsQuery.yield_summary` or :meth:`MeasurementsQuery.yield_overall`.

| Field | Type | Default |
|---|---|---|
| `part` | `str` | *required* |
| `station` | `str` | *required* |
| `phase` | `str` | *required* |
| `period` | `object` | *required* |
| `total_runs` | `int` | *required* |
| `passed` | `int` | *required* |
| `failed` | `int` | *required* |
| `errored` | `int` | *required* |
| `unique_serials` | `int` | *required* |
| `first_pass_total` | `int` | *required* |
| `first_pass_passed` | `int` | *required* |
| `final_passed` | `int` | *required* |
| `avg_duration_s` | `float \| None` | `None` |
| `p95_duration_s` | `float \| None` | `None` |
| `min_duration_s` | `float \| None` | `None` |
| `max_duration_s` | `float \| None` | `None` |
| `rty` | `float \| None` | `None` |
| `dpmo` | `float \| None` | `None` |
| `dppm` | `float \| None` | `None` |

#### `ParetoRow`

One row from :meth:`MeasurementsQuery.pareto`.

| Field | Type | Default |
|---|---|---|
| `part` | `str` | *required* |
| `station` | `str` | *required* |
| `step_name` | `str \| None` | `None` |
| `measurement_name` | `str \| None` | `None` |
| `total_count` | `int` | *required* |
| `fail_count` | `int` | *required* |
| `fail_rate` | `float \| None` | `None` |

#### `PpkRow`

One row from :meth:`MeasurementsQuery.ppk` — one homogeneous population: one (part, station, measurement_name, characteristic, uut_pin) sharing a single spec limit pair. Splitting on characteristic / pin / limits keeps Ppk over a single distribution instead of pooling differing specs under a shared name.

| Field | Type | Default |
|---|---|---|
| `part` | `str` | *required* |
| `station` | `str` | *required* |
| `measurement_name` | `str` | *required* |
| `characteristic` | `str \| None` | `None` |
| `uut_pin` | `str \| None` | `None` |
| `n` | `int` | *required* |
| `mean` | `float \| None` | `None` |
| `sigma` | `float \| None` | `None` |
| `lsl` | `float \| None` | `None` |
| `usl` | `float \| None` | `None` |
| `pp` | `float \| None` | `None` |
| `ppk` | `float \| None` | `None` |

#### `TrendRow`

One row from :meth:`MeasurementsQuery.trend` — one (part, station, phase, period).

| Field | Type | Default |
|---|---|---|
| `part` | `str` | *required* |
| `station` | `str` | *required* |
| `phase` | `str` | *required* |
| `period` | `object` | *required* |
| `total` | `int` | *required* |
| `passed` | `int` | *required* |
| `yield_pct` | `float \| None` | `None` |

#### `RetestRow`

One row from :meth:`MeasurementsQuery.retest` — one (part, station, phase, period).

| Field | Type | Default |
|---|---|---|
| `part` | `str` | *required* |
| `station` | `str` | *required* |
| `phase` | `str` | *required* |
| `period` | `object` | *required* |
| `total_serials` | `int` | *required* |
| `retested_count` | `int` | *required* |
| `retest_rate` | `float \| None` | `None` |
| `avg_retries` | `float \| None` | `None` |

#### `TimeLossRow`

One row from :meth:`MeasurementsQuery.time_loss` — one (part, station, phase, period).

| Field | Type | Default |
|---|---|---|
| `part` | `str` | *required* |
| `station` | `str` | *required* |
| `phase` | `str` | *required* |
| `period` | `object` | *required* |
| `total_time_s` | `float \| None` | `None` |
| `pass_time_s` | `float \| None` | `None` |
| `fail_time_s` | `float \| None` | `None` |
| `error_time_s` | `float \| None` | `None` |

#### `LimitBandRow`

One point of a measurement's limit envelope, keyed by the chart's X.

| Field | Type | Default |
|---|---|---|
| `x` | `float \| str \| datetime \| date \| None` | `None` |
| `low` | `float \| None` | `None` |
| `high` | `float \| None` | `None` |

#### `FilterSet`

Current filter state — URL-shareable, validated against ``MEASUREMENT_FACETS``.

| Field | Type | Default |
|---|---|---|
| `string_filters` | `dict[str, list[str]]` | `{}` |
| `enum_filters` | `dict[str, list[str]]` | `{}` |
| `since` | `date \| None` | `None` |
| `until` | `date \| None` | `None` |

#### `FieldRole`

Which role a recorded field plays in a measurement vector.

| Value | Description |
|---|---|
| `'input'` |  |
| `'output'` |  |
| `'measurement'` |  |

#### `FacetKind`

How a facet's options are sourced and displayed in the UI.

| Value | Description |
|---|---|
| `'enum'` |  |
| `'string'` |  |
| `'date'` |  |
<!-- GENERATED:models-by-module:end -->

## Entity-relationship diagram

```mermaid
erDiagram
    %% ============================================
    %% CAPABILITIES MODULE (Shared Enums & Types)
    %% ============================================

    Direction {
        INPUT string
        OUTPUT string
        BIDIR string
        TRANSFORM string
    }

    MeasurementFunction {
        dc_voltage string
        ac_voltage string
        dc_current string
        ac_current string
        resistance string
        resistance_4w string
        frequency string
        waveform string
        dc_power string
        temperature string
        rf_power string
        rf_cw string
        digital_io string
        optical_power string
        etc string
    }

    Comparator {
        EQ string
        NE string
        LT_LE_GT_GE string
        GELE_etc string
    }

    MatchDepth {
        function string
        direction string
        range string
        accuracy string
        resolution string
    }

    SpecBand {
        when dict
        range RangeSpec
        value float_or_str
        unit string
        accuracy AccuracySpec
        resolution ResolutionSpec
        qualifier SpecQualifier
    }

    Signal {
        range RangeSpec
        accuracy AccuracySpec
        resolution ResolutionSpec
        value float
        unit string
        bands list
        qualifier SpecQualifier
    }

    Condition {
        range RangeSpec
    }

    Control {
        range RangeSpec
        options list
        unit string
        default string
    }

    Attribute {
        value string
        unit string
    }

    InstrumentCapability {
        function MeasurementFunction
        direction Direction
        signals dict
        conditions dict
        controls dict
        attributes dict
        channels list
        readback bool
    }

    InstrumentDefinition {
        id string
        manufacturer string
        model string
        name string
        type string
        channels dict
        capabilities list
    }

    ChannelTopology {
        label string
        terminals list
        connector string
        ground string
    }

    %% ============================================
    %% PARTS MODULE
    %% ============================================

    PartDefinition {
        id string PK
        name string
        part_number string
        base string
        description string
        revision string
        datasheet string
    }

    Pin {
        name string PK
        net string
        role PinRole
        description string
    }

    PinRole {
        signal string
        ground string
        power string
        reference string
    }

    SignalGroup {
        protocol string
        signals list
        parameters dict
    }

    PartCharacteristic {
        function MeasurementFunction
        direction Direction
        unit string
        pin string
        net string
        signal_group string
        datasheet_ref string
        signals dict
        conditions dict
        controls dict
        attributes dict
        bands list FK
    }

    %% ============================================
    %% CONFIG MODULE — Station & Instruments
    %% ============================================

    StationDefinition {
        id string PK
        name string
        base string FK
        hostname string
        location string
        timezone string
        description string
        instruments dict
    }

    StationInstrumentConfig {
        type string
        driver string
        resource_name string
        definition string FK
        serial_number string
        mock bool
        description string
        mock_config dict
    }

    %% ============================================
    %% CONFIG MODULE — Fixtures
    %% ============================================

    FixtureDefinition {
        id string PK
        name string
        parts list FK
        stations list FK
        serialized bool
    }

    FixtureConnection {
        name string PK
        uut_pin string FK
        net string
        instrument_role string FK
        instrument_channel string
        instrument_terminal string
    }

    %% ============================================
    %% TEST CONFIGURATION — sequences/<id>.yaml
    %% ============================================
    %% Tests are code-driven (pytest functions in tests/test_*.py).
    %% A sequence file lists steps; each step runs one test with its own
    %% limits, params, sweeps, mocks, retry, prompts.

    SequenceConfig {
        params dict
        sweeps list
        limits dict
        retry RetryConfig
        prompts dict
        mocks list
        steps list
    }

    SequenceStep {
        name string
        test string
        limits dict
        params dict
        sweeps list
        mocks list
        retry RetryConfig
        prompts dict
        characteristics list
        connections any
        roles dict
    }

    TestEntry {
        limits dict
        sweeps list
        mocks list
        characteristics list
        connections any
        retry RetryConfig
        prompts dict
        runner opaque
        tests dict
    }

    SweepEntry {
        params dict
    }

    MockEntry {
        target string
        return_value any
    }

    RetryConfig {
        max_retries int
        delay float
        on list
    }

    PromptConfig {
        id string PK
        message string
        prompt_type string
        choices list
        timeout_seconds int
    }

    Limit {
        low float
        high float
        nominal float
        unit string
        spec_ref string FK
        comparator Comparator
    }

    %% ============================================
    %% DATA MODULE — Test Results
    %% ============================================

    TestRun {
        id uuid PK
        session_id uuid
        started_at datetime
        ended_at datetime
        uut UUT
        part_definition string
        station_definition string FK
        station_hostname string
        fixture_definition string
        test_phase string
        profile string
        outcome Outcome
        steps list
    }

    UUT {
        serial string PK
        part_number string
        revision string
        lot_number string
    }

    TestStep {
        id uuid PK
        name string
        step_path string
        outcome Outcome
        vectors list
    }

    TestVector {
        id uuid PK
        index int
        params dict
        observations dict
        stimulus list
        retry int
        outcome Outcome
        measurements list
    }

    Measurement {
        name string
        value float
        unit string
        limit_low float
        limit_high float
        limit_nominal float
        limit_comparator string
        outcome Outcome
        uut_pin string
        instrument_role string
        instrument_channel string
        fixture_connection string
    }

    Outcome {
        passed string
        failed string
        skipped string
        errored string
        aborted string
        terminated string
        done string
    }

    %% ============================================
    %% RELATIONSHIPS
    %% ============================================

    %% Part structure
    PartDefinition ||--o{ Pin : "has"
    PartDefinition ||--o{ SignalGroup : "has"
    PartDefinition ||--o{ PartCharacteristic : "has"
    PartCharacteristic ||--o{ SpecBand : "has specs"
    PartCharacteristic }o--o{ Pin : "applies to"

    %% Capability relationships
    InstrumentCapability }o--|| Direction : "has"
    InstrumentCapability }o--|| MeasurementFunction : "has"
    Signal ||--o{ SpecBand : "bands"
    InstrumentCapability ||--o{ Signal : "has"
    InstrumentCapability ||--o{ Condition : "has"
    InstrumentCapability ||--o{ Control : "has"
    InstrumentCapability ||--o{ Attribute : "has"
    InstrumentDefinition ||--o{ InstrumentCapability : "provides"
    InstrumentDefinition ||--o{ ChannelTopology : "has channels"
    PartCharacteristic }o--|| Direction : "has"
    PartCharacteristic }o--|| MeasurementFunction : "has"

    %% Station structure
    StationDefinition }o--o| StationDefinition : "base"
    StationDefinition ||--o{ StationInstrumentConfig : "has"
    StationInstrumentConfig }o--o| InstrumentDefinition : "definition"

    %% Fixture structure
    FixtureDefinition }o--o| PartDefinition : "for"
    FixtureDefinition ||--o{ FixtureConnection : "has"
    FixtureConnection }o--o| Pin : "connects"
    FixtureConnection }o--|| StationInstrumentConfig : "routes to"

    %% Test configuration (sequence YAML)
    SequenceConfig ||--o{ SequenceStep : "steps:"
    SequenceStep ||--o{ SweepEntry : "sweeps:"
    SequenceStep ||--o{ MockEntry : "mocks:"
    SequenceStep ||--o{ Limit : "limits:"
    SequenceStep ||--o{ PromptConfig : "prompts:"
    SequenceStep }o--o| RetryConfig : "retry:"
    Limit }o--o| PartCharacteristic : "from"

    %% Test execution results
    TestRun ||--|| UUT : "tests"
    TestRun }o--|| StationDefinition : "on"
    TestRun ||--o{ TestStep : "contains"
    TestStep ||--o{ TestVector : "contains"
    TestVector ||--o{ Measurement : "measurements"
    Measurement }o--|| Outcome : "has"
    TestVector }o--|| Outcome : "has"
    TestStep }o--|| Outcome : "has"
    TestRun }o--|| Outcome : "has"
```

## Capability matching at a glance

<!-- skip: next "pseudo-code: arguments elided or a bare signature" -->
```python
# Part defines what it needs tested
part.characteristics["output_voltage"]
    → function: dc_voltage
    → direction: OUTPUT   # UUT provides voltage

# Station instruments provide capabilities
station.instruments["dmm_main"]
    → capabilities: [
        InstrumentCapability(function=dc_voltage, direction=INPUT,
            signals={voltage: Signal(range=RangeSpec(min=0, max=1000))})
      ]

# Match: function ✓, direction pair (OUTPUT↔INPUT) ✓, range contains 3.3V ✓
```

See [concepts/capabilities](../../concepts/configuration/capabilities.md) for the full matching story.

## See also

- [Event types](event-types.md) — every `EventBase` subclass
- [Configuration](../configuration.md) — YAML schema reference (uses these same models)
- [Parquet schema](parquet-schema.md) — the materialized row shape
- [Instrument definition schema](../instruments/schema.md) — `InstrumentDefinition` in depth
- [Capabilities (concept)](../../concepts/configuration/capabilities.md) — `InstrumentCapability` / `PartCharacteristic` design
- [Context architecture (how-to)](../../how-to/execution/test-context.md) — the runtime `Context` class (not a `BaseModel`)
