# Production runs

A production run is one you can defend later: which unit, which instruments, which version of the tests, and nothing left out.

This page is for whoever sets up the line. It lists what to prepare, and shows what the operator sees. A production run is a run in a phase with rules. [Phases](../fundamentals/phases.md) explains the rules and the reason for each.

> **Draft note, remove before publishing.** Checked on main `4cdfcd39`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Before the first unit

| Do this | Because |
|---|---|
| Declare `production` in `testerkit.yaml` | A phase nobody declared stops the run |
| Make a [profile](../build-tests/profiles.md) with `test_phase: production` | Nobody has to remember the phase |
| Remove `mock: true` and `mocks:` | A run with a mock doesn't start |
| Give each instrument a [calibration date](../set-up-the-bench/serial-numbers-and-calibration.md) | Needed if you turn on `instruments_in_calibration` |
| Commit everything | Uncommitted tests don't start |
| Run it once with `--rehearse` | It finds what you forgot, and doesn't count |

```yaml
# testerkit.yaml
name: "power_board"
default_sequence: power_board

phases:
  production:
    instruments_in_calibration: true

required_inputs:
  operator_id:
    message: "Scan your badge"
    prompt_type: text
  uut_lot_number:
    message: "Scan the lot label"
    prompt_type: text
```

```yaml
# profiles/line.yaml
description: Production line
sequence: power_board
test_phase: production
```

## Test a unit

```bash
pytest -v --test-profile line
```

```text
testerkit: phase 'production'
...
[Prompt] Scan your badge
Enter value: jdoe

[Prompt] Scan the lot label
Enter value: LOT-42

[Prompt] Serial number of the unit under test
Enter value: PB-0005

sequences/power_board.yaml::rail PASSED                                  [ 50%]
sequences/power_board.yaml::input_current PASSED                         [100%]

testerkit: phase 'production'
2 passed
```

A barcode scanner that types like a keyboard works at these questions. The serial number is asked for only when nothing else supplies it. If the unit's own driver reports one, that is used, and a different number typed as well stops the run. With [several units at once](../build-tests/several-units.md), you are asked once for each site.

A question also offers the last answers given to it. In the operator UI you can pick one; in the terminal they are shown and you still type or scan. Past serial numbers are never offered, because the last unit's number is the wrong one for this unit.

## Ask for more than a serial number

`required_inputs`, above, lists what must be known before the first step. Production asks for each one; `development` never does, but it saves an answer you give with a flag.

- `operator_id` and `uut_lot_number` are saved in the run's own operator and lot fields. Without `operator_id`, the run records who is logged in to the PC, which on a shared bench is not the operator.
- Any other name is yours, such as the room temperature. The answer is saved with the run, and with its unit if you give one:

```yaml
# testerkit.yaml, under required_inputs
  room_temp:
    message: "Read the thermometer on the bench"
    prompt_type: number
    unit: "°C"
```

A number question takes only a number:

```text
[Prompt] Read the thermometer on the bench
Enter a number: nan
Not a number, try again.
Enter a number: 23.4
```

To read the answers back, use `testerkit export <run_id> -f csv`. The room temperature is in the column `run_input_room_temp`. A run that is killed loses these answers. The room temperature belongs to the whole run, so it [doesn't keep readings apart](../fundamentals/what-makes-results-comparable.md#the-same-conditions).

## Run without anybody at the bench

Give the answers up front, or the run waits for somebody:

```bash
pytest -v --test-profile line --uut-serial PB-0002 --operator-id jdoe --uut-lot-number LOT-42
```

Each required input has its own flag, and an environment variable such as `TESTERKIT_UUT_LOT_NUMBER`. The serial number has `TESTERKIT_UUT_SERIAL`. Where `CI` is set, as on most build servers, a missing answer is an error at once:

```text
requirement 'required_inputs_recorded' (built in): required input 'uut_lot_number' was not supplied
  (CI is set, so nothing would answer its prompt)
  Fix: pass --uut-lot-number=<value>, set TESTERKIT_UUT_LOT_NUMBER, or run interactively
```

Nobody can correct a wrong value there, so one that isn't a number stops the launch before the run starts:

```text
ERROR: required_inputs.room_temp: asks for a number, and --room-temp gives 'warm'
  Fix: give a number, such as --room-temp=23.4
```

A sequence with [operator prompts](../build-tests/operator-prompts.md) can't run unattended as production, because auto-confirm is refused.

## When it doesn't start

Somebody edited a test on the bench PC and didn't commit it:

```text
ERROR: phase 'production': the run does not start:
  - requirement 'files_committed' (built in): the test files are not committed:
    tests/test_power_board.py is changed. Fix: commit them, or set `files_committed: false`
    under phases.production in testerkit.yaml
```

Nothing was measured, so there is no doubtful result to discuss later. The start is listed in **Results** with this reason. Fix the cause. Turning a rule off to get the line moving turns it off for every unit after this one.

An overdue meter also stops the run, after connecting and before the first step. [Serial numbers and calibration](../set-up-the-bench/serial-numbers-and-calibration.md) shows that message.

To see what a run has, use `testerkit runs` and `testerkit show`, or open it on the **Results** screen. See [Find and read a run](../analyze-results/find-and-read-a-run.md).

## Good to know

- **[The previous stage isn't checked](../fundamentals/what-makes-results-comparable.md#one-passed-sequence-isnt-a-passed-unit).** TesterKit doesn't know that a unit must pass bring-up before final test. If your process needs that, check it in the system that routes units, and [send your results there](../connect-other-tools/logs-and-external-storage.md).
- **A serial number's format isn't checked.** A scan of the wrong label is accepted as it is.
- **Leaving steps out stops the run.** `pytest -k` or a test path that skips a step is refused. To leave a step out for good, write `skip:` in the profile and commit it.
- **A failed unit is a normal result.** The run is saved as production and counts in yield. See [When a unit fails](when-a-unit-fails.md). Test the unit again as production too, not as a rehearsal, or the record of the second try won't count.
- **An errored run gives no verdict.** Units without one are [shown beside the yield](../analyze-results/yield-and-metrics.md#first-pass-and-final-yield), so watch that number too.
- **Commit the calibration dates too.** `testerkit asset cal` changes a file, and an uncommitted change stops the next run.

OPEN: The launch form has a **Run as** choice between the real run, a rehearsal and `development`. Does it stay? (docs-morning.md, Phases)

Every key is in the [configuration reference](../reference/configuration.md).

WAITS: metrics rules (Y229). Today an errored run counts against yield, and the number of units with no verdict isn't shown.

WAITS: a refused start in **Results** (Y229; how it is kept is undecided). Today such a start leaves nothing: its reasons are only in the output of the launch.

WAITS: issue 148. Today `testerkit show`, the run's page and `GET /api/runs/{id}` don't show the answers to your own questions, so the page sends the reader to an export.
