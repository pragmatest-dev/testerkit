# Watch a run live

See which step a run is on, what the instruments read, and whether it waits for you. This helps when a test takes hours, or when you debug a step while the bench is running.

> **Draft note, remove before publishing.** Checked on 0.7.2 (main `87c5dabd`), 2026-12-23. The status request and the page of a refused launch were tried again on main `e48fa091`.

## Open the page

Start a run from [Launch Test](launch-a-test.md) and its page opens by itself. For a run that is already going, choose it under **Active Tests** in the sidebar.

| Part of the page | What it tells you |
|---|---|
| The label at the top | Whether the run is going, and at the end its outcome |
| Current step | Name and position, such as `seat_board (1/4)` |
| Sites | One row per unit: serial number, status, step, and **Answer** if it waits for a prompt |
| **Events** | What happened, in order: steps, readings, instruments |
| **Channels** | The values the instruments return |
| **Streams** | Values your test sends while it measures. See [Live streams](../build-tests/live-streams.md) |
| **Output** | What pytest prints. Look here when a step breaks |

When the run ends, **View Full Results** opens the saved run.

## From a terminal

```bash
testerkit dialogs list
```

This lists the questions that runs are waiting on, for all runs. It is the quickest way to find out why a run seems stuck.

A program can ask too, while `testerkit serve` is running:

```bash
curl http://localhost:8000/api/runs/<run_id>/status
```

```text
{"status": "ended", "outcome": "passed", "progress_pct": 100, "current_step": "power_off", …}
```

## Good to know

- **A run that's still going has no result yet.** All steps so far can be good and the last one can fail. Wait for the outcome before you take the unit away. Yield counts finished runs only.
- **Watching changes nothing.** Open the page on as many screens as you like, or close it.
- **An answer from any screen counts.** The first one wins, so agree who answers.
- **A driver method shows up only if its name tells TesterKit what it does,** such as `measure_dc_voltage`. See [the names that are recorded](../set-up-the-bench/instrument-drivers.md#name-the-methods-so-they-are-recorded).
- **You can't stop the run here,** except by cancelling a prompt. See [Stop a run safely](stop-a-run-safely.md).
