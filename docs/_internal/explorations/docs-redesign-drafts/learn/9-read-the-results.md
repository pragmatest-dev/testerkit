# 9. Read the results

One run tells you about one board. A day of runs tells you about your line. In this step we test a small batch and look at it as a whole.

> **Draft note, remove before publishing.** Outputs come from an unfinished build of the phases design (`build/docs-check-phases`, `8f47be99`, run 2026-12-23), trimmed to the lines that matter. WAITS: phases. This page must not go out before that build is in main.

## Test a batch

Run four boards. The third one is bad: `BOARD_OUTPUT` tells our simulated board to put out 3.05 V.

```bash
pytest --test-profile line --uut-serial PB-0101
pytest --test-profile line --uut-serial PB-0102
BOARD_OUTPUT=3.05 pytest --test-profile line --uut-serial PB-0103
pytest --test-profile line --uut-serial PB-0104
```

In Windows PowerShell, set it with `$env:BOARD_OUTPUT = "3.05"` before the third run, and clear it afterwards with `Remove-Item Env:BOARD_OUTPUT`.

## Look at the line

```bash
testerkit metrics summary --test-phase production
```

```text
Period       Part             Station           Runs  Pass  Fail    FPY  Final    RTY     DPMO     DPPM  Avg(s)
------------------------------------------------------------------------------------------------------------------------
2026-12-23   power_board      bench-pc-01         5     4     1  80.0%  80.0%  80.0%   150000   200000     0.0
```

- **FPY** is first-pass yield: the share of boards that passed the first time. There are five boards, because `PB-0001` from the last step counts too. Its rehearsal and all our earlier runs don't: they were `development`.
- **Final** is the share that passed in the end, after any retest. We haven't tested a board twice, so it's the same.

[Yield and metrics](../analyze-results/yield-and-metrics.md) explains the other columns, and what to check before you report a number.

The Station column shows the computer's name, not `bench_1`.

To see the same numbers in a browser, run `testerkit serve`, open `http://localhost:8000` and choose **Metrics**.

## Find out what failed

```bash
testerkit metrics pareto --group-by step --test-phase production
```

```text
#    Step (step_path)                          Failed   Total    Rate
----------------------------------------------------------------------
1    output_voltage                                 1       5   20.0%
```

This list puts the step that fails most at the top. On a real line, that's where you'd start. The step that fails [isn't always the cause](../analyze-results/yield-and-metrics.md#where-failures-and-time-go), so look at a failed board next.

## Look at the board

```bash
testerkit runs --limit 4
```

```text
Run ID         Started                    UUT Serial   Outcome
562e55c5-8837  2026-12-23T03:26:51-0700   PB-0104      passed
f1d99583-0de5  2026-12-23T03:26:50-0700   PB-0103      failed
fdfea8a5-d68d  2026-12-23T03:26:48-0700   PB-0102      passed
469b06cb-bf1e  2026-12-23T03:26:47-0700   PB-0101      passed
```

Open `PB-0103` with the ID from your own list, or click it on the **Results** screen:

```bash
testerkit show f1d99583-0de5
```

```text
Measurements:
  output_voltage: 3.05 V [failed]  limit 3.135 to 3.465  at vin=5.5
  output_voltage: 3.05 V [failed]  limit 3.135 to 3.465  at vin=5
  output_voltage: 3.05 V [failed]  limit 3.135 to 3.465  at vin=4.5
  input_current: 0.12 A [passed]  limit 0.06 to 0.18
```

The output is 3.05 V at every input voltage, and the current is normal. So the regulator is the first suspect.

Once it's repaired, test it again with the same command and the same serial number. That's a [retest](../fundamentals/what-makes-results-comparable.md#retry-retest-and-sweep). Final yield then goes to 100%, and first-pass yield stays at 80%: the board did fail the first time.

## Where to go from here

You've taken a board from one reading to a production line. These pages pick up from here:

| You want to | Go to |
|---|---|
| Find an old run, or read one closely | [Find and read a run](../analyze-results/find-and-read-a-run.md) |
| Handle a meter that now and then misses a reply | [Retries](../build-tests/retries.md) |
| Know what a pass is worth | [How far to trust a result](../fundamentals/how-far-to-trust-a-result.md) |
| Find tests you can't trust | [Find flaky tests](../analyze-results/find-flaky-tests.md) |
| See what changed between a good board and a bad one | [Compare two runs](../analyze-results/compare-runs.md) |
| Ask the operator to do something | [Operator prompts](../build-tests/operator-prompts.md) |
| Test several boards at once | [Test several units at once](../build-tests/several-units.md) |
