# Value lists

The values that fields with a fixed set take.

<!-- GENERATED:value-lists:start -->
## Functions

See [Capabilities](../stations/capabilities.md).

| Value | Meaning |
|---|---|
| <a id="ac_current"></a>`ac_current` |  |
| <a id="ac_power"></a>`ac_power` |  |
| <a id="ac_voltage"></a>`ac_voltage` |  |
| <a id="capacitance"></a>`capacitance` |  |
| <a id="charge"></a>`charge` | Accumulated charge (fC to µC) |
| <a id="conductance"></a>`conductance` | DC conductance (G = 1/R, siemens) |
| <a id="continuity"></a>`continuity` |  |
| <a id="dc_current"></a>`dc_current` |  |
| <a id="dc_power"></a>`dc_power` |  |
| <a id="dc_ratio"></a>`dc_ratio` |  |
| <a id="dc_voltage"></a>`dc_voltage` |  |
| <a id="digital_io"></a>`digital_io` |  |
| <a id="digital_pattern"></a>`digital_pattern` |  |
| <a id="diode"></a>`diode` |  |
| <a id="dissipation_factor"></a>`dissipation_factor` |  |
| <a id="duty_cycle"></a>`duty_cycle` |  |
| <a id="dynamic_load"></a>`dynamic_load` | AC/transient electronic load mode |
| <a id="excitation_current"></a>`excitation_current` | Precision current for bridge/RTD excitation |
| <a id="eye_diagram"></a>`eye_diagram` |  |
| <a id="fall_time"></a>`fall_time` |  |
| <a id="frequency"></a>`frequency` |  |
| <a id="gain"></a>`gain` | Signal transfer ratio (RF amps, lock-in, signal chain) |
| <a id="group_delay"></a>`group_delay` | Phase derivative — "group delay < 2 ns" |
| <a id="harmonics"></a>`harmonics` |  |
| <a id="heater_power"></a>`heater_power` | Heater output for cryogenic/furnace controllers |
| <a id="humidity"></a>`humidity` | Relative humidity measurement |
| <a id="impedance"></a>`impedance` |  |
| <a id="inductance"></a>`inductance` |  |
| <a id="insertion_loss"></a>`insertion_loss` | S21 magnitude — "insertion loss < 0.5 dB" |
| <a id="jitter"></a>`jitter` |  |
| <a id="lock_in_detection"></a>`lock_in_detection` | Phase-sensitive AC demodulation |
| <a id="magnetic_field"></a>`magnetic_field` |  |
| <a id="noise_figure"></a>`noise_figure` |  |
| <a id="optical_power"></a>`optical_power` |  |
| <a id="period"></a>`period` |  |
| <a id="phase"></a>`phase` |  |
| <a id="phase_noise"></a>`phase_noise` |  |
| <a id="position"></a>`position` |  |
| <a id="power_quality"></a>`power_quality` |  |
| <a id="pulse_generation"></a>`pulse_generation` | Precision delay/pulse generator output |
| <a id="pulse_width"></a>`pulse_width` |  |
| <a id="quality_factor"></a>`quality_factor` |  |
| <a id="reactance"></a>`reactance` | Reactive impedance component (Ω) |
| <a id="reference_clock"></a>`reference_clock` | 10 MHz reference oscillator I/O |
| <a id="resistance"></a>`resistance` |  |
| <a id="resistance_4w"></a>`resistance_4w` |  |
| <a id="return_loss"></a>`return_loss` | S11 magnitude — "return loss > 20 dB" |
| <a id="rf_am"></a>`rf_am` | Amplitude modulation of RF carrier |
| <a id="rf_cw"></a>`rf_cw` |  |
| <a id="rf_fm"></a>`rf_fm` | Frequency modulation of RF carrier |
| <a id="rf_iq"></a>`rf_iq` | IQ vector modulation |
| <a id="rf_pm"></a>`rf_pm` | Phase modulation of RF carrier |
| <a id="rf_power"></a>`rf_power` |  |
| <a id="rf_pulse"></a>`rf_pulse` | Pulse on/off modulation of RF carrier |
| <a id="rf_sweep"></a>`rf_sweep` | RF frequency/power sweep |
| <a id="rise_time"></a>`rise_time` |  |
| <a id="s_parameters"></a>`s_parameters` |  |
| <a id="serial_data"></a>`serial_data` |  |
| <a id="snr"></a>`snr` | Signal-to-noise ratio (also SINAD) |
| <a id="spectrum"></a>`spectrum` |  |
| <a id="susceptance"></a>`susceptance` | Imaginary admittance (siemens) |
| <a id="temperature"></a>`temperature` |  |
| <a id="thd"></a>`thd` | Total harmonic distortion (also THD+N) |
| <a id="time_interval"></a>`time_interval` |  |
| <a id="trigger"></a>`trigger` | Trigger signal input/output |
| <a id="vswr"></a>`vswr` | Voltage standing wave ratio — "VSWR < 1.5:1" |
| <a id="waveform"></a>`waveform` |  |
| <a id="wavelength"></a>`wavelength` |  |

## Instrument types

See [Instruments](../stations/instruments.md).

| Value | Meaning |
|---|---|
| <a id="ac_power_supply"></a>`ac_power_supply` |  |
| <a id="counter"></a>`counter` |  |
| <a id="current_source"></a>`current_source` |  |
| <a id="daq"></a>`daq` |  |
| <a id="digitizer"></a>`digitizer` |  |
| <a id="dmm"></a>`dmm` |  |
| <a id="downconverter"></a>`downconverter` |  |
| <a id="electrometer"></a>`electrometer` |  |
| <a id="electronic_load"></a>`electronic_load` |  |
| <a id="function_generator"></a>`function_generator` |  |
| <a id="gaussmeter"></a>`gaussmeter` |  |
| <a id="lcr_meter"></a>`lcr_meter` |  |
| <a id="lock_in_amplifier"></a>`lock_in_amplifier` |  |
| <a id="oscilloscope"></a>`oscilloscope` |  |
| <a id="power_meter"></a>`power_meter` |  |
| <a id="psu"></a>`psu` |  |
| <a id="pulse_generator"></a>`pulse_generator` |  |
| <a id="rf_signal_generator"></a>`rf_signal_generator` |  |
| <a id="smu"></a>`smu` |  |
| <a id="spectrum_analyzer"></a>`spectrum_analyzer` |  |
| <a id="switch"></a>`switch` |  |
| <a id="temperature_controller"></a>`temperature_controller` |  |
| <a id="upconverter"></a>`upconverter` |  |
| <a id="vna"></a>`vna` |  |

A synonym is read as the type beside it, with a warning.

| Synonym | Read as |
|---|---|
| <a id="dc_power_supply"></a>`dc_power_supply` | `psu` |
| <a id="digital_multimeter"></a>`digital_multimeter` | `dmm` |
| <a id="eload"></a>`eload` | `electronic_load` |
| <a id="fgen"></a>`fgen` | `function_generator` |
| <a id="optical_power_meter"></a>`optical_power_meter` | `power_meter` |
| <a id="picoammeter"></a>`picoammeter` | `electrometer` |
| <a id="power_supply"></a>`power_supply` | `psu` |
| <a id="rf_siggen"></a>`rf_siggen` | `rf_signal_generator` |
| <a id="scope"></a>`scope` | `oscilloscope` |
| <a id="signal_generator"></a>`signal_generator` | `rf_signal_generator` |

## Directions

See [Capabilities](../stations/capabilities.md).

| Value | Meaning |
|---|---|
| <a id="bidir"></a>`bidir` | Both (SMU, VNA) |
| <a id="input"></a>`input` | Signal/sense from UUT |
| <a id="output"></a>`output` | Source/drive to UUT |
| <a id="transform"></a>`transform` | Signal-path component (amplifier, filter, mixer) |

## Comparators

See [Comparators](../limits/comparators.md).

| Value | Meaning |
|---|---|
| <a id="EQ"></a>`EQ` |  |
| <a id="GE"></a>`GE` |  |
| <a id="GELE"></a>`GELE` |  |
| <a id="GELT"></a>`GELT` |  |
| <a id="GT"></a>`GT` |  |
| <a id="GTLE"></a>`GTLE` |  |
| <a id="GTLT"></a>`GTLT` |  |
| <a id="LE"></a>`LE` |  |
| <a id="LT"></a>`LT` |  |
| <a id="NE"></a>`NE` |  |

## Terminals

See [Instrument definitions](../stations/instrument-definitions.md).

| Value | Meaning |
|---|---|
| <a id="ground"></a>`ground` | Chassis / earth ground terminal |
| <a id="guard"></a>`guard` | Guard terminal (triax center) |
| <a id="hcur"></a>`hcur` | High current (impedance analyzer) |
| <a id="hi"></a>`hi` | High-side force terminal (positive) |
| <a id="hpot"></a>`hpot` | High potential (impedance analyzer) |
| <a id="lcur"></a>`lcur` | Low current (impedance analyzer) |
| <a id="lo"></a>`lo` | Low-side / return terminal (negative/ground) |
| <a id="lpot"></a>`lpot` | Low potential (impedance analyzer) |
| <a id="sense_hi"></a>`sense_hi` | Remote sense high (Kelvin connection) |
| <a id="sense_lo"></a>`sense_lo` | Remote sense low |
| <a id="signal"></a>`signal` | Single-ended signal (BNC center, probe tip) |
| <a id="terminals-trigger"></a>`trigger` | Trigger I/O |

## Connectors

See [Instrument definitions](../stations/instrument-definitions.md).

| Value | Meaning |
|---|---|
| <a id="apc_3.5"></a>`apc_3.5` |  |
| <a id="banana"></a>`banana` |  |
| <a id="binding_post"></a>`binding_post` |  |
| <a id="bnc"></a>`bnc` |  |
| <a id="d_sub_15"></a>`d_sub_15` |  |
| <a id="d_sub_9"></a>`d_sub_9` |  |
| <a id="dsub"></a>`dsub` |  |
| <a id="k_2.4mm"></a>`k_2.4mm` |  |
| <a id="phoenix"></a>`phoenix` |  |
| <a id="probe"></a>`probe` |  |
| <a id="proprietary"></a>`proprietary` |  |
| <a id="pxi"></a>`pxi` |  |
| <a id="screw_terminal"></a>`screw_terminal` |  |
| <a id="sma"></a>`sma` |  |
| <a id="smb"></a>`smb` |  |
| <a id="spring"></a>`spring` |  |
| <a id="tekvpi"></a>`tekvpi` |  |
| <a id="terminal_block"></a>`terminal_block` |  |
| <a id="triax"></a>`triax` |  |
| <a id="type_n"></a>`type_n` |  |
| <a id="v_1.85mm"></a>`v_1.85mm` |  |
| <a id="vhdci"></a>`vhdci` |  |

## Ground topologies

See [Instrument definitions](../stations/instrument-definitions.md).

| Value | Meaning |
|---|---|
| <a id="earth"></a>`earth` | Referenced to earth ground |
| <a id="floating"></a>`floating` | Channels isolated from each other (typical PSU) |
| <a id="shared"></a>`shared` | All channels share common ground (typical scope, DMM) |

## Match depths

See [Matching](../stations/matching.md).

| Value | Meaning |
|---|---|
| <a id="accuracy"></a>`accuracy` |  |
| <a id="direction"></a>`direction` |  |
| <a id="function"></a>`function` |  |
| <a id="range"></a>`range` |  |
| <a id="resolution"></a>`resolution` |  |
<!-- GENERATED:value-lists:end -->
