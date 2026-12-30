# Matching

Matching compares what a part needs with what a station's instruments can do. For example, a voltage converter's output delivers up to 500 mA, and the multimeter on one bench measures only up to 400 mA, so that bench doesn't match.

It reads only files, so you get the answer without a run and without hardware. A run doesn't ask for it: tests also run on a station that doesn't match.

## Match

This part has these [characteristics](../parts/characteristics.md), the electrical values it is specified by:

```yaml
# parts/buck_3v3.yaml
part_number: BUCK-3V3
name: Buck converter 3.3 V
pins:
  VIN: {designator: TP1, net: VIN}
  VOUT: {designator: TP2, net: VOUT}
characteristics:
  input_voltage:
    function: dc_voltage
    direction: input
    pin: VIN
    signals:
      voltage: {value: 5.0, unit: V}
  rail_3v3:
    function: dc_voltage
    direction: output
    pin: VOUT
    signals:
      voltage: {value: 3.3, unit: V}
  load_current:
    function: dc_current
    direction: output
    pin: VOUT
    signals:
      current:
        range: {low: 0, high: 0.5, unit: A}
```

The station Bench 1 has a power supply up to 30 V and this multimeter:

```yaml
# instruments/handheld_dmm.yaml
manufacturer: Example
model: Handheld DMM
type: dmm
capabilities:
  - function: dc_voltage
    direction: input
    signals:
      voltage:
        range: {low: -600, high: 600, unit: V}
  - function: dc_current
    direction: input
    signals:
      current:
        range: {low: -400, high: 400, unit: mA}
```

The supply covers `input_voltage` and the multimeter covers `rail_3v3`. Nothing covers `load_current`:

```text
dc_current output, current range 0 A to 500 mA
```

The message is seen from the part: its current output is what no instrument can measure. Bench 2 has the multimeter from [Write a definition](write-a-definition.md), which measures up to 3 A, and it matches.

## Compared fields

A [capability](capabilities.md) covers a characteristic when all of these fit:

- **Function:** the same word.
- **Direction:** the opposite one. A part's `output` needs an instrument's `input`. A `bidir` instrument fits `input`, `output` and `bidir`; a part's `bidir` fits nothing else.
- **Signal:** the same name, such as `voltage`, if the part gives a value or range for it.
- **Range:** the part's `value` or whole `range` lies inside the instrument's. If a [band](capabilities.md#bands) of the instrument holds and has a range, that one is used.

Accuracy and resolution aren't compared. Check separately whether the reading is [accurate enough](../limits/measurement-confidence.md).

**A value outside `signals` isn't compared.** A characteristic can state its value under its own `bands`, for [limits](../limits/spec-limits.md). Then only function and direction count, and a 50 V rail matches a 10 V meter.

An instrument without a [definition](instrument-definitions.md) covers nothing. A signal listed without a range fits every value. A capability that doesn't list the signal fits no characteristic with a value.

**Each capability is used once per channel.** A part with two rails needs two channels that measure DC voltage. With a single one, the second rail is reported as missing, although a test could measure the rails one after the other. Characteristics are taken in the order of the part's file, and each gets the first free capability in the order of the station's.

## Result words

| Word | Meaning |
|---|---|
| `compatible` | every characteristic is covered |
| `partial` | some are covered |
| `incompatible` | none is covered |

Bench 2 is compatible. Bench 1 is partial, with 66 % covered.

## Unchecked conditions

An instrument's accuracy or range can depend on a condition, given in [bands](capabilities.md#bands). The part states its condition under `conditions`. This meter measures AC voltage up to 1 kHz:

```yaml
# instruments/handheld_dmm.yaml (under capabilities:)
- function: ac_voltage
  direction: input
  signals:
    voltage:
      bands:
        - when: {frequency: {low: 45, high: 1000, unit: Hz}}
          range: {low: 0, high: 600, unit: V}
          accuracy: {pct_reading: 1.0}
  conditions:
    frequency:
      range: {low: 45, high: 1000, unit: Hz}
```

For a part whose ripple is specified at 15 kHz, no band holds, and the result lists it under `problems`:

```text
dmm ac_voltage_input voltage: unspecified at voltage=0.025, frequency=15000; no band covers this point
```

If the part calls the condition `switching_frequency`, TesterKit can't compare the two and lists it under `unchecked`. [Names are free](../limits/condition-names.md), so a different name is no proof of a gap:

```text
dmm ac_voltage_input voltage: can't check: the instrument's bands use `frequency`; the part gives `switching_frequency`, `voltage`
```

Neither changes the result word, so a `compatible` station can have both. Read them before you rely on it.

Two cases aren't reported:

- **The signal has a `range`, `accuracy` or `resolution` outside its bands.** It counts for every condition that no band covers.
- **The part gives a range,** such as 1 to 15 kHz. Only its middle is compared with the bands.

To stop a run with such a gap, use the policy [`require_band_coverage`](../profiles/policies.md#instrument-coverage).

## Related pages

- [Check a match](check-a-match.md): see the result for your part.
- [Capabilities](capabilities.md): describe what an instrument can do.
- [Characteristics](../parts/characteristics.md): describe what a part needs.
- [Policies](../profiles/policies.md): what a run can require.
