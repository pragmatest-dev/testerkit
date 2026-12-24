# Find and read a run

Every run is saved, also the ones that failed or stopped halfway. This page shows how to find one and what to look at first.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Find it

Start the operator UI with `testerkit serve` and open **Results**. The newest run is at the top. Click a row to open it.

In a terminal, in your project folder:

```bash
testerkit runs --limit 4
```

```text
Run ID         Started                    UUT Serial      Project              Station              Outcome    Phase
-------------------------------------------------------------------------------------------------------------------------------
aa6fac91-1275  2026-12-23T18:04:56-0700   X5              power_board          bench_1              terminated development
b810580a-12a4  2026-12-23T18:04:53-0700   X4              power_board          bench_1              passed     development
5dba36de-6fc7  2026-12-23T18:04:50-0700   X3              power_board          bench_1              errored    development
65249e0b-2ede  2026-12-23T18:04:47-0700   X2              power_board          bench_1              failed     development
```

The run ID here is the first 12 characters of a longer one, with their dash. To show or export a run, any start of its ID is enough if only one run has it, such as `testerkit show aa6f`. If several runs start that way, you get an error that names two of them. File names hold only the first 8 characters.

| You want | Do this |
|---|---|
| Runs from the last day | `testerkit runs --since 1d` |
| More than the last 20 | `testerkit runs --limit 200` |
| Everything about one unit | Open any of its runs, then the **UUT History** tab. It looks through the last 100 runs |
| How often each unit ran | The **UUTs** screen |

Neither the Results screen nor `testerkit runs` can search for a serial number. For an older unit, ask from Python:

```python
from testerkit.queries import RunsQuery

for run in RunsQuery().list_recent(serial="PB-03"):
    print(run.started_at, run.outcome, run.run_id[:13])
```

```text
2026-12-23 02:57:23.633826-07:00 passed ca655e49-3aee
2026-12-23 02:57:22.331179-07:00 failed 79effab9-be6c
```

## Read it

```bash
testerkit show 0e88b66b-ad7f
```

```text
Test Run: 0e88b66b-ad7f-4119-8eb2-486191e48c94
  UUT Serial: PB-07
  Station:
  Outcome: failed
  Phase: development
  Started: 2026-12-23T02:57:32-0700
  Ended:   2026-12-23T02:57:32-0700
  Steps: 2
  Measurements: 2 (1 failed)

Step Results:
   0. test_rail: passed (1 measurements)
   1. test_ripple: failed (1 measurements)

Measurements:
  v_rail: 3.29 V [passed]  limit 3.2 to 3.4
  ripple: 61 mV [failed]  limit <= 50
```

Read it from the top down:

1. **The outcome.** `failed` is about the unit. `errored` is about the bench or the test. [Outcomes](../fundamentals/outcomes.md) says what to do for each.
2. **The first step that didn't pass.** Later ones are often a result of it.
3. **The reading and its limit.** Ripple was 61 mV, 11 over.

A step that errored has its reason on the next line, such as `TimeoutError: no reply from the DMM`. The run's page shows the same, and more:

| Tab | Use it to see |
|---|---|
| **Overview** | How many steps and readings passed and failed |
| **Steps** | Each step in order, with the reason in **Message**. Every [retry](../build-tests/retries.md) has a row of its own |
| **Measurements** | Each reading with its limits, and any attached file |
| **UUT History** | Other runs of the same unit |

If a step errored, go to the **Steps** tab. **Message** holds the error, such as `TimeoutError: no reply from the DMM`. If a step failed and no reading did, an `assert` failed, and the message says which.

## Runs that didn't finish

| What you see | What it means |
|---|---|
| `RUNNING` | It's still going, or its program was killed. A killed run turns into `aborted`, usually within a minute. [After a power cut](../fundamentals/where-your-data-goes.md#when-something-goes-wrong) it can take 15 minutes or more |
| `terminated` | Someone stopped it. [Stop a run safely](../run-and-operate/stop-a-run-safely.md) says what to check on the bench |
| `aborted` | The program was killed before cleanup finished. Check the bench before you touch it |
| A start with a reason and no steps | It was refused before anything was powered. Each reason names its fix. See [Phases](../fundamentals/phases.md#when-a-run-doesnt-start) |
| `never_ran` beside a step | The run ended before that step's turn. The unit was **not** tested for it |

A run you expected isn't there at all? Work down the list in [The run is missing](../run-and-operate/when-something-goes-wrong.md#the-run-is-missing).

## Good to know

- **A run can pass with steps left out.** `skipped` and `never_ran` don't change the outcome. Read the step list before you ship.
- **The Overview's "Passed" isn't a verdict.** It counts every step that didn't fail, so errored and skipped steps are in it.
- **Did the cleanup work?** If the sequence has `setup` or `cleanup`, the **Steps** tab has a **Section** column, and `testerkit show` writes `[cleanup]` behind the step's name. Look there after a failure or a stop.
- **Readings of a sweep** show the input they were taken at, such as `at load=2`.
- **Station is two different things.** `testerkit runs` shows the name of the station file. The Results screen shows the computer's hostname.

To compare this run with a good one, see [Compare two runs](compare-runs.md). To give it to someone else, see [Export results](export-results.md).

WAITS: a refused start in **Results** (Y229; how it is kept is undecided). Today such a start leaves nothing: its reasons are only in the output of the launch.

WAITS: issue 20. The Overview counts errored and skipped steps as passed.

WAITS: finding RES-9. A test skipped with `skipif` is listed as `never_ran`, and its reason is lost.

WAITS: finding RES-12. When a serial number can be searched for, the Python example goes.
