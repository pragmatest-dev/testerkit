# Capabilities

A capability is one thing an instrument can measure or supply, such as measuring DC voltage up to 1000 V. The capabilities of a model are listed in its [definition](instrument-definitions.md).

TesterKit compares them with what a part needs, to [find the stations](matching.md) that can test it. Tests run without them.

## Capability

This multimeter measures DC voltage in two ranges:

```yaml
# instruments/bd_65.yaml
manufacturer: Example
model: BD-65
type: dmm
channels:
  "1":
    terminals: [hi, lo]
capabilities:
  - function: dc_voltage
    direction: input
    channels: ["1"]
    signals:
      voltage:
        range: {low: -1000, high: 1000, unit: V}
        resolution: {digits: 6.5}
        bands:
          - when: {voltage: {low: -10, high: 10, unit: V}}
            accuracy: {pct_reading: 0.0035, pct_range: 0.0005}
          - when: {voltage: {low: -1000, high: 1000, unit: V}}
            accuracy: {pct_reading: 0.0045, pct_range: 0.001}
```

The BD-65 isn't a real product. `voltage` is a signal, the quantity that is measured or supplied. A capability can also have:

| Setting | What it holds | Example |
|---|---|---|
| `conditions` | what the accuracy depends on | the frequency of an AC voltage |
| `controls` | what you can set on the instrument | AC or DC coupling |
| `attributes` | fixed facts, which TesterKit doesn't compare | bandwidth |

You choose the names in these groups and under `signals`. Matching goes by name, so use the same ones as in the [part's file](../parts/characteristics.md): `voltage` here and `vout` there don't match.

## Function and direction

`function` is the kind of measurement or supply. It comes from a [fixed list](../reference/instrument-file.md), with names such as `dc_voltage`, `resistance` and `waveform`.
`direction` is seen from the instrument:

- `input`: the instrument measures, like a multimeter.
- `output`: it supplies, like a power supply.
- `bidir`: it does both, like a source-measure unit.
- `transform`: the signal passes through it, as in an amplifier.

In a part's file, the direction is seen from the part. A 3.3 V rail is an `output` of the part and needs an `input` of the instrument.

A power supply can often measure its own output. Mark such a capability with `readback: true`. The [System designer](../operator-ui/designer.md) then doesn't propose it for a pin. [Matching](matching.md#choice-of-the-instrument) uses it only when nothing else can measure, and says so.

## Range

`range` is the span from `low` to `high` that the instrument can measure or supply, with both ends included unless a [`comparator`](../limits/comparators.md) leaves one out. Without one of them, that side is open. Units are converted: 500 mA in a part is compared with 3 A here.

If the instrument measures both polarities, write a negative `low`. With `low: 0`, a part's -12 V rail is outside the range.

## Accuracy

`accuracy` is written as datasheets give it:

- `pct_reading`: percent of the reading.
- `pct_range`: percent of the range the instrument is set to. TesterKit doesn't ask the instrument for this setting.
- `absolute`: a fixed amount.

The parts are added. A reading of 3.3 V in the 10 V range of the BD-65 can be off by 0.0035 % of 3.3 V plus 0.0005 % of 10 V, which is about 0.17 mV.

`resolution` is the smallest step, as `digits`, `bits` or a `value`.

Neither changes a reading or its outcome. [Measurement confidence](../limits/measurement-confidence.md) shows what an instrument's accuracy means for a limit.

## Bands

A band is a datasheet row that applies under a condition. `when` names the condition: a signal, condition or control of the same capability.

Above, the first band holds for readings from -10 to 10 V, and the second for all others up to 1000 V. As with the [bands of a limit](../limits/bands.md), the innermost band that holds is used, and a partial overlap is an error.

A band can replace `range`, `accuracy` and `resolution`. What it leaves out comes from the signal. Where no band holds, the signal's own values apply.

**A misspelled name under `when` can go unnoticed,** for example when it is misspelled in every band. Those bands then never hold.

## Channels

`channels` at the top of the file lists the instrument's connections. Each has a name and its `terminals`, such as `hi`, `lo` and `sense_hi`, which come from a [fixed list](../reference/instrument-file.md).

`channels` in a capability says which of them have it. Write one name or a list of names; a range in one text, such as `"CH[1:4]"`, is refused. Matching counts the capability once for each channel, or once if none is given. The names in a capability aren't checked against the list at the top.

## Related pages

- [Write a definition](write-a-definition.md): capabilities from a datasheet table.
- [Matching](matching.md): how capabilities are compared with a part.
- [Characteristics](../parts/characteristics.md): the same description for a part.
- [Capability examples](../reference/capability-cookbook.md): entries for other kinds of instrument.
- [Instrument definition file](../reference/instrument-file.md): every setting.
