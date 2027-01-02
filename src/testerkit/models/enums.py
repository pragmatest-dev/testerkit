"""Shared enums for TesterKit configuration — capability vocabulary.

These enums are the shared vocabulary between parts and instruments.
They define WHAT can be measured/sourced (MeasurementFunction),
in which direction (Direction), and with what physical properties.
"""

from collections.abc import Iterable
from enum import StrEnum
from typing import Any

from pydantic import Field

from testerkit.config_errors import warn_of_file

# =============================================================================
# Core Capability Enums
# =============================================================================


def one_of(values: Iterable[str]) -> Any:
    """``Annotated`` metadata that lists *values* as the allowed ones in a JSON schema.

    The value itself is not checked here: the code that reads it answers a wrong one, and says
    what is right or what an old name is now.
    """
    return Field(json_schema_extra={"enum": [str(value) for value in values]})


class Direction(StrEnum):
    """Direction of signal flow for a capability."""

    INPUT = "input"  # Signal/sense from UUT
    OUTPUT = "output"  # Source/drive to UUT
    BIDIR = "bidir"  # Both (SMU, VNA)
    TRANSFORM = "transform"  # Signal-path component (amplifier, filter, mixer)


class MeasurementFunction(StrEnum):
    """Named signal measurement/stimulus functions.

    Standards-grounded taxonomy derived from IVI Foundation instrument classes,
    IEEE 1641 signal primitives, and SCPI naming conventions. Designed for ALL
    electronics hardware test: DC, AC, RF, mixed-signal, digital, optical, thermal.

    Design principles:
    - One enum for instruments AND parts (direction distinguishes measure vs source)
    - Functions describe WHAT, not HOW (dc_voltage not dmm_dc_volts)
    - Flat enum (grouped by comment only, no hierarchy)
    - Waveform shapes are parameters, not functions (use WaveformShape enum)
    - Instrument-class-neutral (both DMM and scope can measure dc_voltage)
    """

    # DMM functions (IVI-DMM)
    DC_VOLTAGE = "dc_voltage"  # DC voltage
    AC_VOLTAGE = "ac_voltage"  # AC voltage, as an RMS value
    DC_CURRENT = "dc_current"  # DC current
    AC_CURRENT = "ac_current"  # AC current, as an RMS value
    RESISTANCE = "resistance"  # Resistance with two wires, test leads included
    RESISTANCE_4W = "resistance_4w"  # Resistance with four wires, without the test leads
    CAPACITANCE = "capacitance"  # Capacitance
    INDUCTANCE = "inductance"  # Inductance
    IMPEDANCE = "impedance"  # Impedance at a given frequency
    FREQUENCY = "frequency"  # Frequency of a signal
    PERIOD = "period"  # Time that one cycle of a signal takes
    TEMPERATURE = "temperature"  # Temperature

    # Oscilloscope / waveform capture (IVI-Scope)
    WAVEFORM = "waveform"  # Course of a signal over time, captured or generated

    # Power supply / load functions (IVI-DCPwr)
    DC_POWER = "dc_power"  # DC power
    AC_POWER = "ac_power"  # AC power

    # SMU functions (combined source-measure)
    # Use DC_VOLTAGE/DC_CURRENT with direction=bidir for SMU

    # RF functions (IVI-RFSigGen, IVI-PwrMeter, IVI-SpecAn)
    RF_POWER = "rf_power"  # Power of an RF signal
    RF_CW = "rf_cw"  # RF carrier without modulation
    RF_AM = "rf_am"  # Amplitude modulation of RF carrier
    RF_FM = "rf_fm"  # Frequency modulation of RF carrier
    RF_PM = "rf_pm"  # Phase modulation of RF carrier
    RF_SWEEP = "rf_sweep"  # RF signal whose frequency or power is swept
    RF_IQ = "rf_iq"  # RF carrier with IQ (vector) modulation
    RF_PULSE = "rf_pulse"  # Pulse on/off modulation of RF carrier
    S_PARAMETERS = "s_parameters"  # Reflection and transmission of an RF network (S-parameters)
    SPECTRUM = "spectrum"  # Power of a signal over frequency
    PHASE_NOISE = "phase_noise"  # Phase noise of a carrier at an offset from it
    NOISE_FIGURE = "noise_figure"  # How much noise a device adds to a signal
    HARMONICS = "harmonics"  # Power of the harmonics of a signal

    # Digital / logic (IVI-Counter, digital I/O)
    DIGITAL_PATTERN = "digital_pattern"  # Sequence of digital states on several lines
    DIGITAL_IO = "digital_io"  # State of digital lines, high or low
    SERIAL_DATA = "serial_data"  # Data on a serial bus such as UART, SPI or I2C

    # DMM specialty functions
    DIODE = "diode"  # Forward voltage of a diode
    CONTINUITY = "continuity"  # Whether two points are connected
    DC_RATIO = "dc_ratio"  # Ratio of two DC voltages

    # RLC meter functions (IVI-LCR)
    QUALITY_FACTOR = "quality_factor"  # Quality factor Q of a coil or capacitor
    DISSIPATION_FACTOR = "dissipation_factor"  # Dissipation factor D of a capacitor, 1/Q

    # Time/edge measurements (IVI-Counter, IVI-Scope)
    TIME_INTERVAL = "time_interval"  # Time between two events
    PULSE_WIDTH = "pulse_width"  # Duration of a pulse
    DUTY_CYCLE = "duty_cycle"  # Part of a cycle in which a signal is high
    RISE_TIME = "rise_time"  # Time that a rising edge takes
    FALL_TIME = "fall_time"  # Time that a falling edge takes

    # Phase measurement
    PHASE = "phase"  # Phase between two signals

    # Signal integrity
    POWER_QUALITY = "power_quality"  # Quality of an AC supply, such as its power factor
    JITTER = "jitter"  # Variation of the edges of a signal in time
    EYE_DIAGRAM = "eye_diagram"  # Eye opening of a serial data signal

    # Signal quality metrics (part datasheet specs)
    THD = "thd"  # Total harmonic distortion (also THD+N)
    SNR = "snr"  # Signal-to-noise ratio (also SINAD)
    GAIN = "gain"  # Signal transfer ratio (RF amps, lock-in, signal chain)

    # RF network measurements (VNA-derived, but named part specs)
    RETURN_LOSS = "return_loss"  # S11 magnitude — "return loss > 20 dB"
    INSERTION_LOSS = "insertion_loss"  # S21 magnitude — "insertion loss < 0.5 dB"
    VSWR = "vswr"  # Voltage standing wave ratio — "VSWR < 1.5:1"
    GROUP_DELAY = "group_delay"  # Phase derivative — "group delay < 2 ns"

    # Optical (IVI-OpticalAttenuator, IVI-OpticalPowerMeter)
    OPTICAL_POWER = "optical_power"  # Optical power
    WAVELENGTH = "wavelength"  # Wavelength of light

    # Environmental
    HUMIDITY = "humidity"  # Relative humidity measurement

    # Electrometer / charge measurement
    CHARGE = "charge"  # Accumulated charge (fC to µC)

    # Magnetic field (Gaussmeter)
    MAGNETIC_FIELD = "magnetic_field"  # Magnetic field (flux density)

    # Position/motion (encoder, stage)
    POSITION = "position"  # Position of a stage or an encoder

    # Lock-in amplifier
    LOCK_IN_DETECTION = "lock_in_detection"  # Phase-sensitive AC demodulation

    # Cryogenic/thermal control
    HEATER_POWER = "heater_power"  # Heater output for cryogenic/furnace controllers
    EXCITATION_CURRENT = "excitation_current"  # Precision current for bridge/RTD excitation

    # Pulse/trigger
    PULSE_GENERATION = "pulse_generation"  # Precision delay/pulse generator output
    TRIGGER = "trigger"  # Trigger signal input/output
    REFERENCE_CLOCK = "reference_clock"  # 10 MHz reference oscillator I/O

    # Impedance components (LCR meter)
    CONDUCTANCE = "conductance"  # DC conductance (G = 1/R, siemens)
    REACTANCE = "reactance"  # Reactive impedance component (Ω)
    SUSCEPTANCE = "susceptance"  # Imaginary admittance (siemens)

    # Electronic load
    DYNAMIC_LOAD = "dynamic_load"  # AC/transient electronic load mode


class WaveformShape(StrEnum):
    """Waveform shapes for function generator outputs.

    Used as a parameter value for capabilities with function=WAVEFORM,
    not as separate MeasurementFunction values. Per IEEE 1641, waveform
    shapes are characteristics of the signal, not distinct signal types.
    """

    SINE = "sine"
    SQUARE = "square"
    TRIANGLE = "triangle"
    RAMP = "ramp"
    PULSE = "pulse"
    ARBITRARY = "arbitrary"
    NOISE = "noise"
    DC = "dc"


class TerminalRole(StrEnum):
    """Physical terminal on an instrument channel (ATE/IVI standard names)."""

    HI = "hi"  # High-side force terminal (positive)
    LO = "lo"  # Low-side / return terminal (negative/ground)
    SENSE_HI = "sense_hi"  # Remote sense high (Kelvin connection)
    SENSE_LO = "sense_lo"  # Remote sense low
    GUARD = "guard"  # Guard terminal (triax center)
    GROUND = "ground"  # Chassis / earth ground terminal
    SIGNAL = "signal"  # Single-ended signal (BNC center, probe tip)
    TRIGGER = "trigger"  # Trigger I/O
    HCUR = "hcur"  # High current (impedance analyzer)
    HPOT = "hpot"  # High potential (impedance analyzer)
    LCUR = "lcur"  # Low current (impedance analyzer)
    LPOT = "lpot"  # Low potential (impedance analyzer)


class GroundTopology(StrEnum):
    """How channel grounds relate to each other and earth."""

    FLOATING = "floating"  # Channels isolated from each other (typical PSU)
    SHARED = "shared"  # All channels share common ground (typical scope, DMM)
    EARTH = "earth"  # Referenced to earth ground


class ConnectorType(StrEnum):
    """Physical connector type on instrument."""

    BINDING_POST = "binding_post"  # Binding post
    BANANA = "banana"  # 4 mm banana socket
    BNC = "bnc"  # BNC, coaxial
    TERMINAL_BLOCK = "terminal_block"  # Terminal block
    PROBE = "probe"  # Connection for a probe
    TRIAX = "triax"  # Triaxial, with shield and guard
    SMA = "sma"  # SMA, coaxial
    SMB = "smb"  # SMB, coaxial
    SPRING = "spring"  # Spring terminal
    PXI = "pxi"  # PXI backplane connector
    SCREW_TERMINAL = "screw_terminal"  # Screw terminal
    DSUB = "dsub"  # D-sub, any number of pins
    VHDCI = "vhdci"  # VHDCI, high-density
    APC_35 = "apc_3.5"  # 3.5 mm precision coaxial
    TYPE_N = "type_n"  # Type N, coaxial
    K_24MM = "k_2.4mm"  # 2.4 mm precision coaxial
    V_185MM = "v_1.85mm"  # 1.85 mm precision coaxial (V)
    PHOENIX = "phoenix"  # Pluggable terminal block of the Phoenix type
    TEKVPI = "tekvpi"  # TekVPI, for oscilloscope probes
    D_SUB_9 = "d_sub_9"  # D-sub with 9 pins
    D_SUB_15 = "d_sub_15"  # D-sub with 15 pins
    PROPRIETARY = "proprietary"  # Connector of the manufacturer's own


# Coaxial connectors that inherently include a shield/ground conductor
COAXIAL_CONNECTORS: frozenset[ConnectorType] = frozenset(
    {
        ConnectorType.BNC,
        ConnectorType.SMA,
        ConnectorType.SMB,
        ConnectorType.TYPE_N,
        ConnectorType.APC_35,
        ConnectorType.K_24MM,
        ConnectorType.V_185MM,
    }
)

# Triax connectors have both shield AND guard
TRIAX_CONNECTORS: frozenset[ConnectorType] = frozenset(
    {
        ConnectorType.TRIAX,
    }
)


class MatchDepth(StrEnum):
    """How deep to check when matching capabilities.

    Each level includes all checks from previous levels. ``RANGE`` is the default.
    """

    FUNCTION = "function"  # The function must be the same
    DIRECTION = "direction"  # Also the direction must fit
    RANGE = "range"  # Also the range must include the required one
    ACCURACY = "accuracy"  # Also the accuracy must be good enough
    RESOLUTION = "resolution"  # Also the resolution must be fine enough


class Comparator(StrEnum):
    """Limit comparators per ATML/IEEE 1671.

    Used for limit checking in both instrument capabilities and part specs.
    The comparator defines how a measured value is compared against limits.
    """

    EQ = "EQ"  # Passes when the value equals `nominal`
    NE = "NE"  # Passes when the value differs from `nominal`
    LT = "LT"  # Passes below `high`
    LE = "LE"  # Passes below `high` and at `high`
    GT = "GT"  # Passes above `low`
    GE = "GE"  # Passes above `low` and at `low`
    GELE = "GELE"  # Passes between `low` and `high`, both included
    GELT = "GELT"  # Passes between `low` and `high`, only `low` included
    GTLE = "GTLE"  # Passes between `low` and `high`, only `high` included
    GTLT = "GTLT"  # Passes between `low` and `high`, neither included


class InstrumentType(StrEnum):
    """Instrument classification vocabulary.

    The 13 IVI Foundation instrument classes form the core, extended with
    additional types common in electronics test (SMU, DAQ, LCR, etc.).

    Advisory, not enforced — InstrumentDefinition.type is str so users
    can add custom types without modifying testerkit. The normalizer warns
    on unknown types.
    """

    # IVI Foundation classes (https://www.ivifoundation.org/About-IVI/Instrument-Classes.html)
    DMM = "dmm"  # Digital multimeter
    OSCILLOSCOPE = "oscilloscope"  # Oscilloscope
    FUNCTION_GENERATOR = "function_generator"  # Function or arbitrary waveform generator
    PSU = "psu"  # DC power supply
    AC_POWER_SUPPLY = "ac_power_supply"  # AC power supply
    SWITCH = "switch"  # Switch or relay matrix
    POWER_METER = "power_meter"  # RF or optical power meter
    SPECTRUM_ANALYZER = "spectrum_analyzer"  # Spectrum analyzer
    RF_SIGNAL_GENERATOR = "rf_signal_generator"  # RF signal generator
    UPCONVERTER = "upconverter"  # Converter to a higher frequency
    DOWNCONVERTER = "downconverter"  # Converter to a lower frequency
    DIGITIZER = "digitizer"  # Digitizer that records waveforms
    COUNTER = "counter"  # Frequency counter or timer

    # Extended types (not in IVI but common in electronics test)
    SMU = "smu"  # Source-measure unit
    ELECTRONIC_LOAD = "electronic_load"  # Electronic load
    DAQ = "daq"  # Data acquisition device
    LCR_METER = "lcr_meter"  # LCR meter
    VNA = "vna"  # Vector network analyzer
    TEMPERATURE_CONTROLLER = "temperature_controller"  # Temperature controller
    ELECTROMETER = "electrometer"  # Electrometer or picoammeter
    LOCK_IN_AMPLIFIER = "lock_in_amplifier"  # Lock-in amplifier
    CURRENT_SOURCE = "current_source"  # Precision current source
    PULSE_GENERATOR = "pulse_generator"  # Pulse or delay generator
    GAUSSMETER = "gaussmeter"  # Gaussmeter for magnetic fields


_INSTRUMENT_TYPE_SYNONYMS: dict[str, InstrumentType] = {
    "digital_multimeter": InstrumentType.DMM,
    "scope": InstrumentType.OSCILLOSCOPE,
    "power_supply": InstrumentType.PSU,
    "dc_power_supply": InstrumentType.PSU,
    "fgen": InstrumentType.FUNCTION_GENERATOR,
    "eload": InstrumentType.ELECTRONIC_LOAD,
    "rf_siggen": InstrumentType.RF_SIGNAL_GENERATOR,
    "signal_generator": InstrumentType.RF_SIGNAL_GENERATOR,
    "picoammeter": InstrumentType.ELECTROMETER,
    "optical_power_meter": InstrumentType.POWER_METER,
}


def canonical_instrument_type(raw: str) -> str:
    """The canonical ``InstrumentType`` name for *raw*; a synonym warns and is replaced.

    Lowercases and strips *raw*. A name that is neither a synonym nor a known type is
    returned as written: types are advisory and custom ones are allowed.
    """
    normalized = raw.strip().lower()
    canonical = _INSTRUMENT_TYPE_SYNONYMS.get(normalized)
    if canonical is None:
        return normalized
    if synonym := instrument_type_synonym(raw):
        warn_of_file(synonym[0])
    return canonical.value


def instrument_type_synonym(raw: str) -> tuple[str, str] | None:
    """What is said of *raw*, and what to do, when it is a synonym of an instrument type."""
    canonical = _INSTRUMENT_TYPE_SYNONYMS.get(raw.strip().lower())
    if canonical is None:
        return None
    return (
        f"instrument type {raw!r} is a synonym; read as {canonical.value!r}",
        f"write `{canonical.value}`",
    )
