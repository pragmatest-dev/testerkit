# Value lists

The values that fields with a fixed set take.

<!-- GENERATED:value-lists:start -->
## Functions

See [Capabilities](../stations/capabilities.md).

| Value | Meaning |
|---|---|
| <a id="ac_current"></a>`ac_current` | AC current, as an RMS value |
| <a id="ac_power"></a>`ac_power` | AC power |
| <a id="ac_voltage"></a>`ac_voltage` | AC voltage, as an RMS value |
| <a id="capacitance"></a>`capacitance` | Capacitance |
| <a id="charge"></a>`charge` | Accumulated charge (fC to µC) |
| <a id="conductance"></a>`conductance` | DC conductance (G = 1/R, siemens) |
| <a id="continuity"></a>`continuity` | Whether two points are connected |
| <a id="dc_current"></a>`dc_current` | DC current |
| <a id="dc_power"></a>`dc_power` | DC power |
| <a id="dc_ratio"></a>`dc_ratio` | Ratio of two DC voltages |
| <a id="dc_voltage"></a>`dc_voltage` | DC voltage |
| <a id="digital_io"></a>`digital_io` | State of digital lines, high or low |
| <a id="digital_pattern"></a>`digital_pattern` | Sequence of digital states on several lines |
| <a id="diode"></a>`diode` | Forward voltage of a diode |
| <a id="dissipation_factor"></a>`dissipation_factor` | Dissipation factor D of a capacitor, 1/Q |
| <a id="duty_cycle"></a>`duty_cycle` | Part of a cycle in which a signal is high |
| <a id="dynamic_load"></a>`dynamic_load` | AC/transient electronic load mode |
| <a id="excitation_current"></a>`excitation_current` | Precision current for bridge/RTD excitation |
| <a id="eye_diagram"></a>`eye_diagram` | Eye opening of a serial data signal |
| <a id="fall_time"></a>`fall_time` | Time that a falling edge takes |
| <a id="frequency"></a>`frequency` | Frequency of a signal |
| <a id="gain"></a>`gain` | Signal transfer ratio (RF amps, lock-in, signal chain) |
| <a id="group_delay"></a>`group_delay` | Phase derivative — "group delay < 2 ns" |
| <a id="harmonics"></a>`harmonics` | Power of the harmonics of a signal |
| <a id="heater_power"></a>`heater_power` | Heater output for cryogenic/furnace controllers |
| <a id="humidity"></a>`humidity` | Relative humidity measurement |
| <a id="impedance"></a>`impedance` | Impedance at a given frequency |
| <a id="inductance"></a>`inductance` | Inductance |
| <a id="insertion_loss"></a>`insertion_loss` | S21 magnitude — "insertion loss < 0.5 dB" |
| <a id="jitter"></a>`jitter` | Variation of the edges of a signal in time |
| <a id="lock_in_detection"></a>`lock_in_detection` | Phase-sensitive AC demodulation |
| <a id="magnetic_field"></a>`magnetic_field` | Magnetic field (flux density) |
| <a id="noise_figure"></a>`noise_figure` | How much noise a device adds to a signal |
| <a id="optical_power"></a>`optical_power` | Optical power |
| <a id="period"></a>`period` | Time that one cycle of a signal takes |
| <a id="phase"></a>`phase` | Phase between two signals |
| <a id="phase_noise"></a>`phase_noise` | Phase noise of a carrier at an offset from it |
| <a id="position"></a>`position` | Position of a stage or an encoder |
| <a id="power_quality"></a>`power_quality` | Quality of an AC supply, such as its power factor |
| <a id="pulse_generation"></a>`pulse_generation` | Precision delay/pulse generator output |
| <a id="pulse_width"></a>`pulse_width` | Duration of a pulse |
| <a id="quality_factor"></a>`quality_factor` | Quality factor Q of a coil or capacitor |
| <a id="reactance"></a>`reactance` | Reactive impedance component (Ω) |
| <a id="reference_clock"></a>`reference_clock` | 10 MHz reference oscillator I/O |
| <a id="resistance"></a>`resistance` | Resistance with two wires, test leads included |
| <a id="resistance_4w"></a>`resistance_4w` | Resistance with four wires, without the test leads |
| <a id="return_loss"></a>`return_loss` | S11 magnitude — "return loss > 20 dB" |
| <a id="rf_am"></a>`rf_am` | Amplitude modulation of RF carrier |
| <a id="rf_cw"></a>`rf_cw` | RF carrier without modulation |
| <a id="rf_fm"></a>`rf_fm` | Frequency modulation of RF carrier |
| <a id="rf_iq"></a>`rf_iq` | RF carrier with IQ (vector) modulation |
| <a id="rf_pm"></a>`rf_pm` | Phase modulation of RF carrier |
| <a id="rf_power"></a>`rf_power` | Power of an RF signal |
| <a id="rf_pulse"></a>`rf_pulse` | Pulse on/off modulation of RF carrier |
| <a id="rf_sweep"></a>`rf_sweep` | RF signal whose frequency or power is swept |
| <a id="rise_time"></a>`rise_time` | Time that a rising edge takes |
| <a id="s_parameters"></a>`s_parameters` | Reflection and transmission of an RF network (S-parameters) |
| <a id="serial_data"></a>`serial_data` | Data on a serial bus such as UART, SPI or I2C |
| <a id="snr"></a>`snr` | Signal-to-noise ratio (also SINAD) |
| <a id="spectrum"></a>`spectrum` | Power of a signal over frequency |
| <a id="susceptance"></a>`susceptance` | Imaginary admittance (siemens) |
| <a id="temperature"></a>`temperature` | Temperature |
| <a id="thd"></a>`thd` | Total harmonic distortion (also THD+N) |
| <a id="time_interval"></a>`time_interval` | Time between two events |
| <a id="trigger"></a>`trigger` | Trigger signal input/output |
| <a id="vswr"></a>`vswr` | Voltage standing wave ratio — "VSWR < 1.5:1" |
| <a id="waveform"></a>`waveform` | Course of a signal over time, captured or generated |
| <a id="wavelength"></a>`wavelength` | Wavelength of light |

## Instrument types

See [Instruments](../stations/instruments.md).

| Value | Meaning |
|---|---|
| <a id="ac_power_supply"></a>`ac_power_supply` | AC power supply |
| <a id="counter"></a>`counter` | Frequency counter or timer |
| <a id="current_source"></a>`current_source` | Precision current source |
| <a id="daq"></a>`daq` | Data acquisition device |
| <a id="digitizer"></a>`digitizer` | Digitizer that records waveforms |
| <a id="dmm"></a>`dmm` | Digital multimeter |
| <a id="downconverter"></a>`downconverter` | Converter to a lower frequency |
| <a id="electrometer"></a>`electrometer` | Electrometer or picoammeter |
| <a id="electronic_load"></a>`electronic_load` | Electronic load |
| <a id="function_generator"></a>`function_generator` | Function or arbitrary waveform generator |
| <a id="gaussmeter"></a>`gaussmeter` | Gaussmeter for magnetic fields |
| <a id="lcr_meter"></a>`lcr_meter` | LCR meter |
| <a id="lock_in_amplifier"></a>`lock_in_amplifier` | Lock-in amplifier |
| <a id="oscilloscope"></a>`oscilloscope` | Oscilloscope |
| <a id="power_meter"></a>`power_meter` | RF or optical power meter |
| <a id="psu"></a>`psu` | DC power supply |
| <a id="pulse_generator"></a>`pulse_generator` | Pulse or delay generator |
| <a id="rf_signal_generator"></a>`rf_signal_generator` | RF signal generator |
| <a id="smu"></a>`smu` | Source-measure unit |
| <a id="spectrum_analyzer"></a>`spectrum_analyzer` | Spectrum analyzer |
| <a id="switch"></a>`switch` | Switch or relay matrix |
| <a id="temperature_controller"></a>`temperature_controller` | Temperature controller |
| <a id="upconverter"></a>`upconverter` | Converter to a higher frequency |
| <a id="vna"></a>`vna` | Vector network analyzer |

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
| <a id="EQ"></a>`EQ` | Passes when the value equals `nominal` |
| <a id="GE"></a>`GE` | Passes above `low` and at `low` |
| <a id="GELE"></a>`GELE` | Passes between `low` and `high`, both included |
| <a id="GELT"></a>`GELT` | Passes between `low` and `high`, only `low` included |
| <a id="GT"></a>`GT` | Passes above `low` |
| <a id="GTLE"></a>`GTLE` | Passes between `low` and `high`, only `high` included |
| <a id="GTLT"></a>`GTLT` | Passes between `low` and `high`, neither included |
| <a id="LE"></a>`LE` | Passes below `high` and at `high` |
| <a id="LT"></a>`LT` | Passes below `high` |
| <a id="NE"></a>`NE` | Passes when the value differs from `nominal` |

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
| <a id="apc_3.5"></a>`apc_3.5` | 3.5 mm precision coaxial |
| <a id="banana"></a>`banana` | 4 mm banana socket |
| <a id="binding_post"></a>`binding_post` | Binding post |
| <a id="bnc"></a>`bnc` | BNC, coaxial |
| <a id="d_sub_15"></a>`d_sub_15` | D-sub with 15 pins |
| <a id="d_sub_9"></a>`d_sub_9` | D-sub with 9 pins |
| <a id="dsub"></a>`dsub` | D-sub, any number of pins |
| <a id="k_2.4mm"></a>`k_2.4mm` | 2.4 mm precision coaxial |
| <a id="phoenix"></a>`phoenix` | Pluggable terminal block of the Phoenix type |
| <a id="probe"></a>`probe` | Connection for a probe |
| <a id="proprietary"></a>`proprietary` | Connector of the manufacturer's own |
| <a id="pxi"></a>`pxi` | PXI backplane connector |
| <a id="screw_terminal"></a>`screw_terminal` | Screw terminal |
| <a id="sma"></a>`sma` | SMA, coaxial |
| <a id="smb"></a>`smb` | SMB, coaxial |
| <a id="spring"></a>`spring` | Spring terminal |
| <a id="tekvpi"></a>`tekvpi` | TekVPI, for oscilloscope probes |
| <a id="terminal_block"></a>`terminal_block` | Terminal block |
| <a id="triax"></a>`triax` | Triaxial, with shield and guard |
| <a id="type_n"></a>`type_n` | Type N, coaxial |
| <a id="v_1.85mm"></a>`v_1.85mm` | 1.85 mm precision coaxial (V) |
| <a id="vhdci"></a>`vhdci` | VHDCI, high-density |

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
| <a id="accuracy"></a>`accuracy` | Also the accuracy must be good enough |
| <a id="direction"></a>`direction` | Also the direction must fit |
| <a id="function"></a>`function` | The function must be the same |
| <a id="range"></a>`range` | Also the range must include the required one |
| <a id="resolution"></a>`resolution` | Also the resolution must be fine enough |
<!-- GENERATED:value-lists:end -->
