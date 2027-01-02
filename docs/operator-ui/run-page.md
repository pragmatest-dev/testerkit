# Run page

The run page shows everything one run recorded. It opens when you press **Start Test**, with a click on a run in [Results](results.md), from the list of running tests at the top right, from the bell's **Go →**, and from the address a launch prints.

![The page of a failed run on the Measurements tab, with each value, its limits and its outcome](../_assets/operator-ui/run-page.png)

## Contents

The top has the outcome, part number, serial number, station, hostname, project and times. While the run goes on, it says **Live** and the page updates, as [While the run goes on](#while-the-run-goes-on) describes. A run with [warnings](../data/events.md#warnings) of TesterKit also has their number there, such as **2 warnings**. A click opens them on the **Events** tab.

**Mock instruments** names the [mocks](../stations/mocks.md#which-instruments-were-mocks) the run used. With several sites shown together, each site's are after its name.

| Tab | Content |
|---|---|
| **Overview** | Counts of measurements, and of steps by [outcome](../runs/outcomes.md). A retried step counts once, by its last attempt. The pass rate of steps counts only those that passed or failed. |
| **Steps** | Every [step](../data/step-records.md), also those that did not start, with its message, inputs and outputs. |
| **Measurements** | Each value with its limits. A step with a [sweep](../tests/sweeps.md) has one row for each vector. **Inputs** shows what a reading was taken with, see [Inputs of a reading](#inputs-of-a-reading). **Saved** counts the files and captures of the same step. |
| **Configuration** | The settings files the run used, compared with git. See [Configuration tab](#configuration-tab). |
| **Files** | Pictures, logs and data the steps saved. Below them, each file the run writes with `testerkit.files.stream`, also one that no step saved: its name, format, status, size, time it was opened and a link. Until the file is closed, its size says **still being written** and it has no link. A file whose session ended while it was being written says **NOT CLOSED**, with no size and no link. Below these are the [pictures of the prompts](../tests/prompts.md#pictures). |
| **Channels** | The signals of the run, and the captures of each step. A capture is one saved reading of a signal, such as a [waveform](../tests/waveforms.md). |
| **Events** | What happened, in order. **Show** narrows the list to the warnings, and a click on a kind, such as **Channel**, hides or shows it. |
| **Output** | What pytest printed, for a run that was started with this server. |
| **Execution Timeline** | When each unit's steps ran. Only for several units. |
| **UUT History** | The newest 100 other runs with the same serial number and part number. A run without a part number lists those without one. Each run has its phase, with a rehearsal marked. The tab says when there are more. |

## Inputs of a reading

The **Measurements** tab has an **Inputs** column when a reading of the run has [inputs](../tests/sweeps.md). It shows a retry first, such as `step retry 1` or `vector retry 1`, then the inputs that differ between the readings of a step, each with its unit when one was saved. Hover over the cell to read all of them, and on a phone tap the line.

On the **Steps** tab, **Vectors** counts the vectors of a step that has them. The row of one vector names it after the step, such as **test_rail, vector 3**.

## While the run goes on

The page opens on **Measurements**, and on **Overview** once the run has ended.

- Beside **Live** stands the step the run is at, such as **line_regulation, step 7 of 10**. A bar on the lower edge of the top shows how many steps are done.
- The step in progress is the grey row of **Measurements**, marked **running…**, or **waiting** when it waits for an answer.
- A question opens by itself. If you close it, an amber line keeps it, and **Answer** opens it again. **Stop run** in the question stops the run, with several units only that unit's run. It asks once before it does.
- With several units, each site shows its current step, and turns amber while it waits.
- **Channels** shows each signal's latest value, read once a second.
- **Output** shows what pytest prints. For a run started in a terminal, the output stays there.

With no question open, no button stops the run. See [Stop a run](../runs/stop-a-run.md#stopped-server).

Leaving the page doesn't stop the run.

## Configuration tab

The tab shows the [run configuration](../data/run-configuration.md) that a `pytest` run saved. It has one line for each definition the run used, the changed ones first, then **Test code**.

| Line says | Meaning |
|---|---|
| **As committed** | The file was the one in git. |
| **Not committed** | The settings differed from git. The line shows the first setting that differs, with the value in the commit and the value in the run. |
| **Not committed, same settings** | The file differed, but no setting did, such as after a change of a comment. |
| **Saved settings** | Whether the file was committed is [not known](../data/run-configuration.md#committed-or-not), so the line has only what the run saved. |
| **Given at launch** | The launch passed the settings, without a file. |

A click on a line shows its details beside the list, or over it on a phone: the last commit that changed the file, and every setting that differs, by instrument, step or other entry. Without a commit to compare with, it lists the saved settings that are not defaults. **All versions of** opens the [versions](versions.md) of that file.

- **cleared** is a `null` in the file that takes a setting away. Any other written `null` shows as **null**.
- For a file that wasn't committed, the details name the TesterKit release that ran the test when it isn't the one serving the page, because releases have different settings.
- A password or token under `params`, `mock_config`, `connections` or `auto_answers`, and the user and password of an address, are shown hidden, so a change of one can't be seen, and the details say so.

**Test code** says **May have changed** when the project had uncommitted changes, because the run doesn't save them.

The files are compared in the git repository of the folder that `testerkit serve` was started in. A symlinked file is followed inside that repository. In a shallow clone, a last commit that the history doesn't reach is left out. When TesterKit can't read something, the line or its details say what: for example **Commit not found here**, or **This version cannot be read by this release**.

A run that saved no configuration, or whose `run_config.yaml` is no longer in the files store, says so on the tab. A run that is still going shows its configuration as soon as it is saved. If loading fails, **Try again** loads it once more.

## Actions

- **Saved** opens the files or captures of that step.
- A card in **Overview** opens its tab.
- A run in **UUT History** opens its page.

## Narrow windows

In a window narrower than 1024 pixels, the **Steps** tab leaves out the number of vectors, the number of measurements, the inputs and the outputs. On a phone it also leaves out the step's number and its message. Widen the window to see them.

On a phone, the **Measurements** tab is a list with one line for each value: its outcome, its name, the value's place between its limits, and the value. A line also names the inputs that differ. Tap a line for the limits, the step, all inputs and what the step saved. A step's name stands above its measurements when their names alone don't say which step they are from.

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

An empty tab says why, such as "This run recorded no channels." A wrong address gives "Run not found." Before the first run of a launch starts, the page says "No site has started its run yet.", with the questions and the output of the launch, and changes to the run when it starts. A launch that ends without a run says "The launch ended before any site's run started." and why. While the [runs index is built](../data/manage-data.md#index-rebuild), a run that isn't read yet gives "The runs index is still being built." with the files read and the total, and the page loads again when the index is built.

## Related pages

- [Find a run](../analysis/find-a-run.md): get to the right run.
- [Answer a prompt](../runs/answer-a-prompt.md): answer from the terminal or another place.
- [Stop a run](../runs/stop-a-run.md): end a run early.
- [Command line](../reference/cli.md): `testerkit show` prints a run or writes a report.
