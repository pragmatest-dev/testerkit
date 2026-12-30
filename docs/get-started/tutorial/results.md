# 9. Results

You find a failed board, compare its readings with the others, and work out the yield. You need some production runs from [lesson 8](real-instruments.md).

## Starting point

This page has five production runs, of four boards. PB-0002 failed at first and passed when it was tested again. For your own, repeat the production command with the serial number of each board. They were made with simulated instruments that answer over the network, so your values differ.

Without a bench, the [`11-querying-data`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/11-querying-data) example makes its own runs.

## One run

List the production runs:

```bash
testerkit runs --test-phase production
```

```text
Run ID         Started                    UUT Serial      Project              Station              Outcome    Phase
-------------------------------------------------------------------------------------------------------------------------------
96f20edd-be6a  2026-12-26T01:02:07-0700   PB-0004         first_board          Bench 01             passed     production
4f6f5172-fe4a  2026-12-26T01:02:03-0700   PB-0003         first_board          Bench 01             passed     production
f30f482a-619d  2026-12-26T01:01:59-0700   PB-0002         first_board          Bench 01             passed     production
101303f7-de8d  2026-12-26T01:01:55-0700   PB-0002         first_board          Bench 01             failed     production
55fd9f41-9c5a  2026-12-26T01:01:49-0700   PB-0001         first_board          Bench 01             passed     production
```

UUT is the unit under test, here the board. Show the failed run with the start of its ID:

```bash
testerkit show 101303f7
```

```text
Step Results:
   0. input_current: passed (1 measurements)
   1. rail: failed (3 measurements)

Measurements:
  i_in: 0.0521 A [passed]  limit <= 0.1
  rail_3v3: 3.221 V [failed]  limit 3.234 to 3.366  at vin=4.5
  rail_3v3: 3.222 V [failed]  limit 3.234 to 3.366  at vin=5
  rail_3v3: 3.223 V [failed]  limit 3.234 to 3.366  at vin=5.5
```

The rail was 11 to 13 mV below its limit at every input voltage, and the input current was normal. To see all runs of one board, use `testerkit runs --uut-serial-number PB-0002`.

The same runs are in the browser. Start the operator UI in the project folder, open `http://localhost:8000` and choose **Results**:

```bash
testerkit serve
```

Ctrl-C stops it.

## Measurement history

One failed reading says more beside the others. This command groups the readings of one measurement by input voltage and outcome. Use the date of your first run:

```bash
testerkit input-set-cells --step-path rail --measurement-name rail_3v3 --characteristic rail_3v3 --uut-pin VOUT --test-phase production --since 2026-12-26
```

The first column, `input_set_code`, is a code for the input voltage. `testerkit input-sets`, with the same options up to `--uut-pin`, prints the voltage for each code. These are the two rows for 4.5 V, without that column and some others:

```text
measurement_outcome  n  mean   vmin   vmax   limit_low  limit_high
-------------------  -  -----  -----  -----  ---------  ----------
failed               1  3.221  3.221  3.221  3.234      3.366
passed               4  3.31   3.291  3.323  3.234      3.366
```

`n` is the number of readings. The failed one is 70 mV below the lowest that passed. [Explore measurements](../../analysis/explore-measurements.md) shows the same as charts.

## Yield

```bash
testerkit metrics yield
```

Without some columns:

```text
Period       Part             Runs  Pass  Fail    FPY  Final
2026-12-26   PB-100              5     4     1  75.0% 100.0%
```

- **FPY** is first-pass yield, the share of boards that passed the first time. Three of four did.
- **Final** is the share that passed in the end. All four did.

The runs from the earlier lessons aren't counted. They are saved as `development`, which is left out as soon as the data has measurements from another phase.

## Next steps

You now have a project that runs on real instruments and saves what production needs. From here:

- [Find a run](../../analysis/find-a-run.md): search, and read a run step by step.
- [Yield](../../analysis/yield.md): how the numbers are worked out.
- [Operator UI](../../operator-ui/tour.md): the screens for the people who run the tests.
- [Go live](../../deployment/go-live.md): what to check before the first real units.
