# Measurement confidence

Measurement confidence is how sure you can be that the real value is inside the [limit](limits.md) when the reading is. For example, a meter reads 3.330 V on a rail with the limit 3.267 to 3.333 V, but the meter can be off by 17 mV.

TesterKit compares the reading with the limit, as a number. It doesn't work out the measurement uncertainty and adds no margin by itself. In the middle of the limit, a small error changes nothing. Near an end, it can decide the result.

## Meaning of passed

`passed` on a reading means that the number was inside its limit. It leaves open:

- how far the reading is from the real value
- what no step measures
- conditions the test didn't set, such as another temperature
- readings without a limit, which are saved as `done`

[Outcomes](../runs/outcomes.md) has the outcomes of steps and runs.

## Instrument accuracy

An instrument's accuracy can be written in its [definition](../stations/instrument-definitions.md), the file that describes the model:

```yaml
# instruments/handheld_dmm.yaml
type: dmm
manufacturer: Example
model: Handheld DMM
capabilities:
  - function: dc_voltage
    direction: input
    signals:
      voltage:
        range: {low: 0, high: 6, unit: V}
        accuracy: {pct_reading: 0.5}
```

`pct_reading` is a percentage of the reading. For 3.330 V, 0.5 % is about 0.017 V, so the rail is between 3.313 and 3.347 V. The upper limit is 3.333 V:

```text
v_rail: 3.33 V [passed]  limit 3.267 to 3.333
```

**A run doesn't compare the accuracy with the limit.** The policy [`bands_covered`](../profiles/policies.md#instrument-coverage) uses the entry to check that the instrument's accuracy is known at the part's conditions. This reading passes, although the rail may be too high. It works the other way too: a good rail can read as too high and fail.

A [guardband](guardbands.md) moves the limit inward. With `guardband_pct: 50`, each end moves by 16.5 mV, about the error of this meter:

```text
v_rail = 3.33 V fails limit 3.2835 ≤ v_rail ≤ 3.3165 V
```

Fewer bad boards pass then, and more good ones fail. A more accurate meter reduces both.

## Measurement location

A reading is the value at the meter's terminals. With 1 A through 40 mΩ of wires and contacts, 40 mV are lost on the way, so a rail of 3.300 V at the pin can read 3.260 V.

TesterKit doesn't correct for wires. If the test takes the reading at a [connection](../fixtures/use-connections.md) of a fixture file, the pin and the connection are saved with it.

## Calibration

[Calibration](../stations/calibration.md) compares an instrument with a better reference on one day. TesterKit tracks the due date. If a real instrument's calibration is past due or not recorded, the run warns. With the [policy](../profiles/policies.md#instrument-calibration) `instruments_in_calibration`, it doesn't start.

The date doesn't change how a reading is judged. A meter with an accuracy of 0.5 % still has it when it is in calibration, and calibration doesn't cover the wires and contacts of your bench.

## Station agreement

Two benches have different meters, wires and contacts, so the same board can pass on one and fail on the other. TesterKit judges each reading by itself and doesn't compare benches for you.

To see the difference, measure the same boards on both. The [Measurements screen](../operator-ui/measurements.md) can group the readings by station. It names a station by the computer's hostname.

## Related pages

- [Guardbands](guardbands.md): calculate a margin.
- [Capabilities](../stations/capabilities.md): describe an instrument's ranges and accuracy.
- [Policies](../profiles/policies.md): what a phase can require of every run.
