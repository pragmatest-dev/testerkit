# When a unit fails

A board fails on the line. Is it the board or the bench? Do you test it again, repair it or scrap it, and which result counts in the end? This page is for whoever decides.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, 2026-12-23. The outputs are from the same runs on an earlier version, in the order `show` prints them now. The repair prompt was not run again.

## Read the failure first

```bash
testerkit show 97c9eb0a-5875
```

```text
  UUT Serial: PB-0040
  Outcome: failed

Measurements:
  output_voltage: 3.1 V [failed]  limit 3.2 to 3.4  at vin=4.5
  output_voltage: 3.1 V [failed]  limit 3.2 to 3.4  at vin=5
  output_voltage: 3.1 V [failed]  limit 3.2 to 3.4  at vin=5.5
  input_current: 0.11 A [passed]  limit 0.05 to 0.2
```

| You see | Most likely |
|---|---|
| **failed**, just outside the limit | A weak unit, or a limit that is too tight |
| **failed**, far off or 0 | A bad contact, a missing supply or a dead unit |
| **errored** | The test or the bench broke. It says nothing about the unit |
| Every unit fails the same way since this morning | The bench |

## Find out if it's the bench

Test a unit you know is good on the same bench. If that fails too, stop the line and look at the bench. If it passes, seat the failed unit again and test it once more. Test the good unit every morning too: a meter can go wrong [while its calibration is still valid](../fundamentals/how-far-to-trust-a-result.md#what-calibration-tells-you).

TesterKit has no special support for a known good unit yet. Give it a serial number of its own, such as `GOLD-1`, so that you can tell its runs from the others.

## Test it again

Use **the same serial number**. That is [what ties the runs together](../fundamentals/what-makes-results-comparable.md#the-same-unit):

```bash
pytest --uut-serial PB-0040
testerkit runs
```

```text
cefb6fb0-6522  2026-12-23T03:10:14-0700   PB-0040   power_board   bench_1   passed
97c9eb0a-5875  2026-12-23T03:10:12-0700   PB-0040   power_board   bench_1   failed
```

Both runs stay. The new one doesn't replace the old, and no command marks a run as wrong.

This is a retest, [not a retry](../fundamentals/what-makes-results-comparable.md#retry-retest-and-sweep), which repeats one step inside a run.

## Which result counts

TesterKit reports both numbers and doesn't choose for you:

```bash
testerkit metrics summary --test-phase all
testerkit metrics retest --test-phase all
```

- **First-pass yield (FPY)** uses each unit's first run. PB-0040 counts as a failure.
- **Final yield** uses its last run. PB-0040 counts as a pass.

A unit that only has errored or stopped runs may have no verdict yet. It isn't in either number, but is shown beside them: see [which runs count](../analyze-results/yield-and-metrics.md#first-pass-and-final-yield).

First-pass yield tells you how healthy the line is. The last run says whether this unit passed this sequence, and it may ship when it has [passed every one it needs](../fundamentals/what-makes-results-comparable.md#one-passed-sequence-isnt-a-passed-unit). Decide in advance how many retests are allowed. [Repeating until it passes](../fundamentals/how-far-to-trust-a-result.md#repeating-until-it-passes) sooner or later ships a bad unit.

## Record a repair

There is no repair record: nowhere to say "replaced U3". Until there is, ask for it when the unit comes back, with an [input prompt](../build-tests/operator-prompts.md) at the start of a retest sequence:

```yaml
# sequences/retest.yaml (first step)
steps:
  - name: repair_done
    prompt: {message: "What was repaired?", prompt_type: text}
```

The answer is saved with the run. You find it in **Results**: open the run and choose **Steps**, column Outputs. `testerkit show` leaves it out. For a real repair history, keep it in the system that tracks your units, and store the run id there.

## Good to know

- **A retest under another serial number is a new unit** to TesterKit. Yield then looks better than it is.
- **TesterKit doesn't stop you** from testing a scrapped unit, or from retesting twenty times.
- **Scrap isn't an outcome.** Record it where you track units.
- **The same test fails and passes on one unit without a repair?** Look at the test. See [Find flaky tests](../analyze-results/find-flaky-tests.md).

OPEN: should TesterKit have a repair record, or a limit on retests? The plan says no repair record today.

WAITS: the metrics rules (Y229). An errored or stopped run will count only if something had already failed. Today it counts against yield, and units with no verdict aren't shown. What a retest is doesn't change (Y83).
