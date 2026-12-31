# Run page

The run page shows everything one run recorded. Open it with a click on a run in [Results](results.md), or, while the run goes on and waits for no answer, in the list of running tests at the top right.

![The page of a failed run on the Measurements tab, with each value, its limits and its outcome](../_assets/operator-ui/run-page.png)

## Contents

The top has the outcome, part number, serial number, station, hostname, project and times. While the run goes on, it says **Live** and the page updates. A run with [warnings](../data/events.md#warnings) of TesterKit also has their number there, such as **2 warnings**. A click opens them on the **Events** tab.

| Tab | Content |
|---|---|
| **Overview** | Counts of measurements, and of steps by [outcome](../runs/outcomes.md). A retried step counts once, by its last attempt. The pass rate of steps counts only those that passed or failed. |
| **Steps** | Every [step](../data/step-records.md), also those that did not start, with its message, inputs and outputs. |
| **Measurements** | Each value with its limits. A step with a [sweep](../tests/sweeps.md) has one row for each vector; its inputs are on the **Steps** tab. **Saved** counts the files and captures of the same step. |
| **Configuration** | The settings files the run used. See [Configuration tab](#configuration-tab). |
| **Files** | Pictures, logs and data the steps saved. |
| **Channels** | The signals of the run, and the captures of each step. A capture is one saved reading of a signal, such as a [waveform](../tests/waveforms.md). |
| **Events** | What happened, in order. **Show** narrows the list to the warnings. |
| **Execution Timeline** | When each unit's steps ran. Only for several units. |
| **UUT History** | The newest 100 other runs with the same serial number and part number. A run without a part number lists those without one. Each run has its phase, with a rehearsal marked. The tab says when there are more. |

## Configuration tab

The tab shows the [run configuration](../data/run-configuration.md) that a `pytest` run saved. It has one line for each definition the run used, then **Test code**.

| Line says | Meaning |
|---|---|
| **Saved settings** | The settings of the file as the run saved it. |
| **Given at launch** | The launch passed the settings, without a file. |

A click on a line shows its details beside the list, or over it on a phone: the saved settings that are not defaults. **All versions of** opens the [versions](versions.md) of that file. A password or token under `params`, `mock_config`, `connections` or `auto_answers`, and the user and password of an address, are shown hidden. The tab does not say whether a file was committed, and does not list the options or environment variables of the launch.

**Test code** says **May have changed** when the project had uncommitted changes, because the run doesn't save them.

A run that saved no configuration, or whose configuration [pruning](../data/manage-data.md#pruning) has removed, says so on the tab. A run that is still going shows its configuration as soon as it is saved. If loading fails, **Try again** loads it once more.

## Actions

- **Saved** opens the files or captures of that step.
- A card in **Overview** opens its tab.
- A run in **UUT History** opens its page.

## Narrow windows

In a window narrower than 1024 pixels, the **Steps** tab leaves out the vector, the number of measurements, the inputs and the outputs. On a phone it also leaves out the step's number and its message. Widen the window to see them.

On a phone, the **Measurements** tab is a list with one line for each value: its outcome, its name, the value's place between its limits, and the value. Tap a line for the limits, the step and what the step saved. A step's name stands above its measurements when their names alone don't say which step they are from.

## Filters

- **Sites**, for a launch that tested [several units](../fixtures/sites.md), shows one unit, some or all of them in every tab. The page opens on the run you clicked.
- **Show**, on the Steps tab: **All**, **Ran** or **Didn't run**.
- **Show**, on the Events tab: **All** or **Warnings**.
- **Files from** and **Captures from** narrow to one step.

The address keeps the tab and these choices.

## Commands

`testerkit steps` lists the steps of a run. For a failed one, `testerkit history` compares each failed reading with the other units (lines left out):

```text
$ testerkit history bfb5ca01-22d7
no_load_voltage v_rail at no conditions: 3.47220779 V [failed]
1 other unit measured at these conditions and read 3.29841132 to 3.29841132 V; 0 failed.
```

## Empty state

An empty tab says why, such as "This run recorded no channels." A wrong address gives "Run not found." While the [runs index is built](../data/manage-data.md#index-rebuild), a run that isn't read yet gives "The runs index is still being built." with the files read and the total, and the page loads again when the index is built.

## Related pages

- [Find a run](../analysis/find-a-run.md): get to the right run.
- [Command line](../reference/cli.md): `testerkit show` prints a run or writes a report.
