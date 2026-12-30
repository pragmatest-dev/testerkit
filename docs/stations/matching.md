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
- **Signal:** the same name, such as `voltage`, if the part gives a value or range for it under `signals`.
- **Range:** the part's `value` or whole `range` lies inside the instrument's. An end that a [`comparator`](../limits/comparators.md) leaves out, on either side, counts as left out: `{low: 0, high: 10, comparator: GELT}` doesn't cover 10, and a part's range of that kind needs no cover there. If a [band](capabilities.md#bands) of the instrument holds and has a range, that one is used.
- **Conditions:** what the part states under `conditions`, or under `when` in a band, lies inside what the instrument states, the whole range of it. Where the part states none, the instrument's `default` for the condition or setting is assumed. [Temperature and humidity](#temperature-and-humidity) are different.

The part's signals choose among the instrument's bands too: a band for 10 to 100 kHz applies to a signal of 500 V at a `frequency` of 50 kHz. A unit can be written on a range or beside it, as in `{unit: kHz, range: {low: 0, high: 10}}`.

A part can also give its values under the characteristic's own `bands`, for [limits](../limits/spec-limits.md). Each band is compared: `low` and `high`, or `nominal` if it has neither. `typical` isn't compared. A band names no signal, so the instrument's signal in the same quantity is taken, here volts. With no such signal, or several, the result lists it under [`unchecked`](#unchecked-conditions).

Accuracy and resolution aren't compared. Check separately whether the reading is [accurate enough](../limits/measurement-confidence.md).

An instrument without a [definition](instrument-definitions.md) covers nothing. A signal listed without a range fits every value. A capability that doesn't list the signal fits no characteristic with a value under `signals`.

## One instrument, several characteristics

A channel that measures can serve characteristics on any pins. A supply channel, or another source, is wired to one pin and serves what is asked of that pin: it supplies the voltage, delivers the current and reads both back, and a source that also measures, such as a source-measure unit, measures there. So a part with inputs on two pins needs two supply channels, while one multimeter channel covers two rails.

Characteristics are at one pin if they name the same [pin](../parts/pins.md), or pins with the same `net`. One with several `pins` shares a supply channel only with one that names the same pins. Two voltages at one pin, such as 5 V and 12 V, share the channel too: a test sets them one after the other. Each value is checked by itself, so a supply that delivers 30 V or 5 A but not both together still counts.

The result is still `compatible`. If the characteristics are on different pins, `notes` says how the meter gets to them; those on one pin need no note, and of several on one pin it names one. With a switch in the station, an instrument of `type: switch`:

```text
dmm serves rail_3v3 and rail_5v through a switch; the station has scanner
```

The note doesn't say that both are wired to the switch; the [fixture](../fixtures/fixtures.md) shows that. Without a switch:

```text
dmm serves rail_3v3 and rail_5v; the station has no switch, so someone has to move the probe during the test
```

## Choice of the instrument

The choice covers as many characteristics as possible, so the order in the files doesn't matter. Then, in this order:

- A meter comes before the [readback of a supply](capabilities.md#function-and-direction). A readback is used only when nothing else can measure, and `notes` says so: `rail_3v3 is read by the readback of psu channel CH1`.
- The fewest gaps, and then the fewest [unchecked points](#unchecked-conditions), over all characteristics together.
- A pin takes as few supply channels as can serve it, and a source that also measures takes the reading at its pin.
- Meters that are free are used before one serves a second characteristic, also at one pin, such as a voltage and a current. Of the characteristics that have to share, those of one pin do.

## Result words

| Word | Meaning |
|---|---|
| `compatible` | every characteristic is covered |
| `partial` | some are covered |
| `incompatible` | none is covered |

Bench 2 is compatible. Bench 1 is partial, with 66 % covered.

## Unchecked conditions

An instrument's accuracy or range can depend on a condition, given in [bands](capabilities.md#bands). The part states its condition under `conditions`. This meter measures AC voltage from 45 Hz to 20 kHz, with no accuracy between 1 and 10 kHz:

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
        - when: {frequency: {low: 10000, high: 20000, unit: Hz}}
          range: {low: 0, high: 600, unit: V}
          accuracy: {pct_reading: 2.0}
  conditions:
    frequency:
      range: {low: 45, high: 20000, unit: Hz}
```

For a part whose ripple, at most 25 mV, is specified at 5 kHz, no band holds, and the result lists it under `problems`:

```text
dmm ac_voltage_input voltage: unspecified at voltage=0.025, frequency=5000; no band covers this point
```

A gap doesn't change the result word. A condition outside what the instrument states does: for a ripple at 100 kHz, the characteristic is missing, and `problems` says why:

```text
dmm ac_voltage_input voltage: not covered at frequency=100000; the instrument states frequency 45 to 20000
```

The instrument states a condition under `conditions` or `controls`; without that, and without a `range`, `accuracy` or `resolution` for the signal, its bands state it.

If the part calls the condition `switching_frequency`, TesterKit can't compare the two and lists it under `unchecked`. [Names are free](../limits/condition-names.md), so a different name is no proof of a gap:

```text
dmm ac_voltage_input voltage: can't check: the instrument's bands use `frequency`; the part gives `switching_frequency`, `voltage`
```

The same holds for a condition of the part that the instrument doesn't mention, such as `load`. `unchecked` doesn't change the result word, so a `compatible` station can have both lists. Read them before you rely on it.

**A signal with a `range`, `accuracy` or `resolution` outside its bands isn't checked for gaps.** That value counts for every condition that no band covers.

To stop a run with anything under `problems`, use the policy [`require_band_coverage`](../profiles/policies.md#instrument-coverage).

## Temperature and humidity

A part's `temperature` and `humidity` are those of the unit, such as in a chamber. What an instrument states about them, under `conditions` or in the `when` of a band, is about the air around the instrument. So the two aren't compared. `unchecked` names the range that the instrument's data holds in:

```yaml
# instruments/handheld_dmm.yaml (under capabilities:)
- function: dc_voltage
  direction: input
  signals:
    voltage:
      range: {low: -600, high: 600, unit: V}
      bands:
        - when: {temperature: {low: 18, high: 28, unit: degC}}
          accuracy: {pct_reading: 0.5}
```

```text
dmm dc_voltage_input voltage: the instrument's data holds at temperature 18 to 28 degC around it; check that it stands in that range
```

You get this line also when the part gives 25 °C or no temperature, because TesterKit doesn't know where the instrument stands. If the instrument is in the chamber with the unit, this line is all that tells you to check it.

The bands of a signal can give several temperature ranges. All values of the signal are then compared in one of them: the widest whose bands cover them, and the line names it. Bands of two ranges are never used together. Humidity works the same way.

Compared like any other condition are a temperature or humidity that the instrument measures, sources or sets, as a signal or under `controls`, and a condition with another name, such as `ambient_temperature`. Only the names `temperature` and `humidity`, written like this, are treated as the surroundings.

## Related pages

- [Check a match](check-a-match.md): see the result for your part.
- [Capabilities](capabilities.md): describe what an instrument can do.
- [Characteristics](../parts/characteristics.md): describe what a part needs.
- [Policies](../profiles/policies.md): what a run can require.
