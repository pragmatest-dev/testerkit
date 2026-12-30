# Live run

The Live Run screen shows what a run is doing now, and is where you answer its questions. It opens when you press **Start Test**, and from the list of running tests at the top right when the run waits for an answer or is just starting. Any other run in that list opens its [run page](run-page.md), which shows the readings as they come in.

![The table of a launch with two sites, left and right, both running, each with its serial number, current step and the question it waits for](../_assets/operator-ui/live.png)

## Contents

**Launch:** shows the status, then the outcome, with a progress bar. A run that stopped early leaves the bar where it ended and says how far it got, such as **6 of 10 steps**. With several units, read each unit's own result in its row.

The table has a row for each unit, with its **Status**, **Step** and the question it is **Waiting for**. `led (2/4)` means that `led` is the current step and two of four steps are done. A launch that tests [several units](../fixtures/sites.md) also has a **Site** column, so one page follows them all.

Below are the tabs:

- **Events**: what happened, with the time since the start.
- **Channels**: the latest value of each [signal](../data/channels.md).
- **Streams**: files that are still being written.
- **Output**: what pytest printed. For a run started in a terminal, the output stays there.

## Actions

- A question opens by itself. **Answer** in the row opens it again. **Stop run** in the question stops the run, with several units only that unit's run. It asks once before it does.
- With no question open, no button stops the run. See [Stop a run](../runs/stop-a-run.md#stopped-server).
- **Results** opens the unit's [run page](run-page.md). **View Full Results →** appears at the end, with several units one link for each site.
- In **Events**, a click on a kind, such as **Channel**, hides or shows it.
- When a run has [warnings](../data/events.md#warnings) of TesterKit, their number stands above the tabs, such as **2 warnings**. A click opens them on the run page.

Leaving the page doesn't stop the run.

## Filters

With several units, **Site** narrows the Events, Channels and Streams tabs. The address keeps it.

## Empty state

- "No site has started its run yet." The launch is still starting.
- "The launch ended before any site's run started." The top of the page gives the reason, and **Output** has the full text.

## Related pages

- [Answer a prompt](../runs/answer-a-prompt.md): answer from the terminal or another place.
- [Stop a run](../runs/stop-a-run.md): end a run early.
- [Events](../data/events.md): what the events mean.
