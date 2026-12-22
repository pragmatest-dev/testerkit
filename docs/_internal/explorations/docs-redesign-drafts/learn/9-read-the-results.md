# 9. Read the results

One run tells you about one board. A day of runs tells you about your line. In this step we test a small batch and look at it as a whole.

## Test a batch

Run four boards. The third one is bad: `BOARD_OUTPUT` tells our simulated board to put out 3.05 V.

```bash
pytest --test-phase=production --uut-serial PB-0101
pytest --test-phase=production --uut-serial PB-0102
BOARD_OUTPUT=3.05 pytest --test-phase=production --uut-serial PB-0103
pytest --test-phase=production --uut-serial PB-0104
```

In Windows PowerShell, set it with `$env:BOARD_OUTPUT = "3.05"` before the third run, and clear it afterwards with `Remove-Item Env:BOARD_OUTPUT`.

## Look at the line

Open the operator UI and go to **Metrics**:

```bash
testerkit serve
```

The same numbers are on the command line:

```bash
testerkit metrics summary --test-phase production
```

```text
Period       Part             Station           Runs  Pass  Fail    FPY  Final    RTY     DPMO     DPPM  Avg(s)
------------------------------------------------------------------------------------------------------------------------
2026-12-22   power_board      bench-pc-01         5     4     1  80.0%  80.0%  80.0%   150000   200000     0.0
```

**FPY** is first-pass yield: the share of boards that passed the first time. We have five here, because `PB-0001` from the last step counts too, and four of them passed. **Final** is the share that passed in the end, after any retest. [Yield and metrics](../analyze-results/yield-and-metrics.md) explains the other columns.

The Station column here shows the computer's name, not `bench_1`.

## Find out what failed

```bash
testerkit metrics pareto --group-by step --test-phase production
```

```text
#    Step (step_path)                          Failed   Total    Rate
----------------------------------------------------------------------
1    output_voltage                                 1       5   20.0%
```

The failures are all in one step, `output_voltage`. On a real line, this is where you'd start.

## Look at the board

```bash
testerkit runs --limit 4
```

```text
Run ID     Started            UUT Serial   Outcome
53ede37a   2026-12-22 01:50   PB-0104      passed
364505de   2026-12-22 01:50   PB-0103      failed
4f7871f3   2026-12-22 01:50   PB-0102      passed
fc289ceb   2026-12-22 01:50   PB-0101      passed
```

Open `PB-0103` with `testerkit show`, or click it on the **Results** page. The output reads 3.05 V at every input voltage while the current is normal, so the regulator is the first suspect.

## Where to go from here

You've taken a board from one reading to a production line. These pages pick up from here:

| You want to | Go to |
|---|---|
| Handle a reading that sometimes needs a second try | [Retries](../build-tests/retries.md) |
| Find tests you can't trust | [Find flaky tests](../analyze-results/find-flaky-tests.md) |
| See what changed between a good board and a bad one | [Compare two runs](../analyze-results/compare-two-runs.md) |
| Ask the operator to do something | [Operator prompts](../build-tests/operator-prompts.md) |
| Test several boards at once | [Test several units at once](../build-tests/test-several-units-at-once.md) |
