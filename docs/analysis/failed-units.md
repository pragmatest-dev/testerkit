# Failed units

At the end you know which reading failed a unit, what the evidence says and which result counts after a retest. You need the serial number of the unit, or its run from [Find a run](find-a-run.md).

The example is board SN004, which fails its 3.3 V rail, `v_rail`, and passes a retest. The readings were made without real instruments.

## Failed reading

Print the failed run with the start of its ID:

```bash
testerkit show cdad5e3e
```

```text
  Outcome: failed
  ...
Measurements:
  v_rail: 3.17 V [failed]  limit 3.2 to 3.4
  ripple: 38 mV [passed]  limit <= 50
  i_idle: 12 mA [passed]  limit <= 15
```

`v_rail` is 0.03 V under its low limit. The other readings passed. If the outcome is `errored`, no reading decided it: [the reason](../runs/outcomes.md) is printed under the step.

If the limit surprises you, [trace it](../limits/trace-a-limit.md) to the file it came from.

## Evidence

Compare the reading with other boards:

```bash
testerkit history cdad5e3e
```

```text
output_voltage v_rail at no conditions: 3.17 V [failed]
9 other units measured at these conditions and read 3.295 to 3.321 V; 0 failed. This unit has 1 other reading here.
```

Some lines are left out. The rest is a table of the readings, explained in [Diagnosis](diagnosis.md). No other board failed here, so this is about the one board or how it was contacted. If many boards read low, look at the bench or the lot.

Then check what was saved with the run:

- the [run page](../operator-ui/run-page.md), for waveforms and files
- [Traceability](../data/traceability.md), for the instruments and their calibration
- the [run configuration](../data/run-configuration.md), for the files and options used

## Unit history

List all runs of the board. The part number is needed because another product can have the same serial number:

```bash
testerkit runs --uut-serial-number SN004 --uut-part-number PB-100
```

```text
Run ID         Started                    UUT Serial  Project      Station  Outcome  Phase
b1c67c11-0074  2026-12-25T23:27:12-0700   SN004       power-board  bench_1  passed   production
cdad5e3e-9d00  2026-12-25T23:26:44-0700   SN004       power-board  bench_1  failed   production
```

The columns are narrowed. `power-board` is the name of the project; the retest below uses its sequence `power_board`. The run page has the other runs of the board under **UUT History**, and the [UUTs screen](../operator-ui/uuts.md) counts its passed and failed runs.

## Retest

The newer run above is the retest. To make one, start the test again with the same part number, serial number and [phase](../profiles/phases.md):

```bash
pytest --sequence power_board --test-phase production --uut-part-number PB-100 --uut-serial-number SN004
```

With real instruments, this powers the board. Clear the fault first.

In the retest, `v_rail` read 3.301 V, within the range of the other boards. A reading that moves this much on one board can point to its contact with the fixture, so check that before you trust the pass.

**TesterKit has no record for a repair.** To save what was done, make it a [required input](../runs/required-inputs.md), a value that is asked for when a run starts.

## Final result

**The retest is a new run, and the failed one stays saved.** [Metrics](metrics.md) use both:

- [First-pass yield](yield.md) counts SN004 as not passed.
- Final yield counts SN004 as passed, because one of its runs passed.
- The [retest rate](retest-rate.md) counts it as retested.

Run the test to its end: a run that you stop is [not an attempt](yield.md#definition).

## Related pages

- [Comparable results](comparable-results.md): when two readings of a board can be compared.
- [Trace a unit](../data/trace-a-unit.md): everything saved about one unit.
