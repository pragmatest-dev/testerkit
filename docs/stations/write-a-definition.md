# Write a definition

At the end you have a [definition](instrument-definitions.md) of your instrument's model, with the ranges and accuracy from its datasheet. You need a [project](../configuration/projects.md), the datasheet, and an idea of what a [capability](capabilities.md) is.

The example is a bench multimeter, the BD-65, which isn't a real product. This is its datasheet:

| Function | Range | Condition | Accuracy, % of reading + % of range |
|---|---|---|---|
| DC voltage | 10 V | | 0.0035 + 0.0005 |
| DC voltage | 1000 V | | 0.0045 + 0.001 |
| AC voltage | 750 V | 45 Hz to 20 kHz | 0.06 + 0.03 |
| AC voltage | 750 V | 20 kHz to 50 kHz | 0.12 + 0.05 |
| DC current, separate input | 3 A | | 0.05 + 0.02 |

These commands only read and write files. They don't contact an instrument.

## Template

Copy the generic definition nearest to your instrument, under a name of your own:

```bash
testerkit instrument new bd_65 --from generic_dmm
```

```text
Created instruments/bd_65.yaml
```

## Identity

Replace the lines at the top:

```yaml
# instruments/bd_65.yaml
manufacturer: Example
model: "BD-65"
name: Example BD-65 bench multimeter
type: dmm
```

Write `model` exactly as the instrument reports it in its reply to `*IDN?`, because a run [compares the two](identity-checks.md).

## Channels

List the inputs on the front panel that you use, under `channels`. Here `"1"` is the voltage input and `"2"` the current input. If your meter takes both on the same terminals, one channel is enough:

```yaml
# instruments/bd_65.yaml (under channels:)
"1":
  terminals: [hi, lo]
"2":
  terminals: [hi, lo]
```

## Capabilities

Replace the template's list under `capabilities`. Write one entry for each function in the datasheet, and a band for each row with an accuracy of its own:

```yaml
# instruments/bd_65.yaml (under capabilities:)
- function: dc_voltage
  direction: input
  channels: ["1"]
  signals:
    voltage:
      range: {low: -1000, high: 1000, unit: V}
      bands:
        - when: {voltage: {low: -10, high: 10, unit: V}}
          accuracy: {pct_reading: 0.0035, pct_range: 0.0005}
        - when: {voltage: {low: -1000, high: 1000, unit: V}}
          accuracy: {pct_reading: 0.0045, pct_range: 0.001}
- function: ac_voltage
  direction: input
  channels: ["1"]
  signals:
    voltage:
      range: {low: 0, high: 750, unit: V}
      bands:
        - when: {frequency: {low: 45, high: 20000, unit: Hz}}
          accuracy: {pct_reading: 0.06, pct_range: 0.03}
        - when: {frequency: {low: 20000, high: 50000, comparator: GTLE, unit: Hz}}
          accuracy: {pct_reading: 0.12, pct_range: 0.05}
  conditions:
    frequency:
      range: {low: 45, high: 50000, unit: Hz}
- function: dc_current
  direction: input
  channels: ["2"]
  signals:
    current:
      range: {low: -3, high: 3, unit: A}
      accuracy: {pct_reading: 0.05, pct_range: 0.02}
```

- **Ranges of one function** are one entry. `range` is the widest span, and each range of the instrument is a band.
- **A condition,** such as the frequency, is named under `conditions` and used under `when`.
- **An edge that two rows share** belongs to one of them. `GTLE` leaves out the low end, so 20 kHz is in the first band.
- **A function you leave out** counts as one the instrument doesn't have.

[Capability examples](../reference/capability-cookbook.md) has entries for other instruments.

## File check

```bash
testerkit validate instruments/bd_65.yaml
```

```text
instruments/bd_65.yaml passed

1 passed, 0 failed
```

Without `comparator: GTLE`, both bands would hold at 20 kHz:

```text
instruments/bd_65.yaml: capabilities.1.signals.voltage.bands[1]: signals.voltage.bands[0] and signals.voltage.bands[1] overlap at frequency = 20000, and neither lies inside the other
  Fix: make the shared edge belong to one row: write `comparator: GELT` on signals.voltage.bands[0] (it ends at 20000), or `GTLE` on signals.voltage.bands[1] (it starts there)
```

The message counts from 0, so `capabilities.1` is the second entry. The path is shortened here.

The check doesn't know the datasheet. Compare the numbers yourself, and the names under `when`: a misspelled one can pass without a message. Then name the document you compared with in a line at the top of the file, such as `datasheet: bd-65-datasheet.pdf`.

To use the definition, write `definition: bd_65` in the instrument's entry in the [station file](stations.md).

## Related pages

- [Capabilities](capabilities.md): what each setting means.
- [Check a match](check-a-match.md): see which parts' needs the instrument meets.
- [Datasheet to tests](../ai-agents/datasheet-to-tests.md): let an AI agent read the datasheet.
- [Instrument definition file](../reference/instrument-file.md): every setting.
