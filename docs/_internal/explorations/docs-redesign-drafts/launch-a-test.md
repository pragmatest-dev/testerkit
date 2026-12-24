# Launch a test

This page is for the person at the bench: start a run, answer its questions, and go on to the next unit. You need the operator UI open; see the [tour](operator-ui-tour.md).

> **Draft note, remove before publishing.** Checked on main `4cdfcd39`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Start a run

Choose **Launch Test**, fill in the form and press **Start Test**.

| Field | What to put there |
|---|---|
| Part | What you are testing, if the project describes parts |
| UUT Serial Number | The unit's serial number. A barcode scanner that types like a keyboard works |
| Run as | **The profile's phase** for a real unit. **Rehearsal** checks everything that a real run checks, and **Development** is for working on the tests. [Neither counts](../fundamentals/phases.md#try-a-production-run-without-it-counting) |
| Sequence | What to run |
| Test Path | Usually empty. For engineers: run only [some of the tests](run-tests.md#run-only-some-steps) |
| Station | This bench. With only one, it is chosen already |
| Profile | The kind of run, if your project uses [profiles](../build-tests/profiles.md) |
| Mock Hardware | Off. When on, nothing real is measured |
| Operator | Who you are |

Your project can ask for more, such as a work order. Those fields come from `required_inputs`; see [Production runs](production-runs.md#ask-for-more-than-a-serial-number). They say "(optional)", but a production run asks for each one you leave empty. Where a number is wanted, type only the number: with `warm` for a temperature, the run doesn't start.

> **Look at the serial number before you press Start.** The form lets you leave it empty. In `development` the run then starts without one, and nobody can tell later which unit it was. In any other phase the run asks you for it.

## While it runs

The run's own page opens. It shows the current step, such as `seat_board (1/4)`, and a question when the run needs you:

```text
Put the board in the fixture and close the lid.
                                [Cancel] [Confirm]
```

**Confirm** goes on. **Cancel** ends the whole run, after its cleanup steps. If you closed the page by mistake, choose the run under **Active Tests**; it went on without you. More on this page in [Watch a run live](watch-a-run-live.md).

At the end it says **PASSED**, **FAILED** or another [outcome](../fundamentals/outcomes.md). **View Full Results** shows the readings.

## Test the next unit

Go back to **Launch Test** and fill in the form with the next serial number. There is no "next unit" button yet.

If your operators test hundreds of units a day, a [page of your own](build-your-own-operator-page.md) can keep everything but the serial number.

## When it doesn't start

You may see **ended before a run started**, with a message from pytest such as `pytest exit 4 (usage error)`. The names or settings don't fit together, or the unit's [phase](../fundamentals/phases.md#when-a-run-doesnt-start) has a rule that isn't met. The **Output** tab has the full message. In a terminal you get it from the same launch:

```bash
pytest --station bench_1 --sequence power_board --uut-serial PB-0001
```

An operator should call the engineer here. Trying again gives the same answer.

## Good to know

- **There is no Stop button.** Cancel a prompt, or see [Stop a run safely](stop-a-run-safely.md). If somebody can get hurt, use the bench's emergency stop, not a screen.
- **Closing the browser doesn't stop the run.** Closing the program that runs `testerkit serve` can kill it with outputs still on.
- **The Tests and Sequences screens show what can be run.** Look there if you don't know the name.
- **The operator's name isn't checked.** Left empty, it is the name of the PC account.

WAITS: a refused start in **Results** (Y229; how it is kept is undecided). Today such a start leaves nothing: its reasons are only in the **Output** tab of the launch.

OPEN: The launch form has a **Run as** choice between the real run, a rehearsal and `development`. Does it stay? (docs-morning.md, Phases)

WAITS: Y238 (decided, not built). The page then says: **Stop** ends a run after its cleanup, and **End now** ends a cleanup that hangs. You can close the page; the run goes on. If `testerkit serve` ends, its runs stop as after Ctrl-C: terminated, with cleanup. "There is no Stop button" and the warning about closing `testerkit serve` go.
