# Profile editor

A [profile](../profiles/profiles.md) changes a [sequence](../sequences/sequences.md) for one situation, such as `production`. You change it in the [sequence editor](sequence-editor.md), on the profile's own tab. Only what differs from the sequence is written to `profiles/<name>.yaml`; everything else follows the sequence.

## Make a profile

Open a sequence and press **+ Profile**, after the tabs. The new profile is named `new_profile`, names the sequence and has the phase `development`. Give it a name in **Name**, under **Whole run**. Nothing is written until you press **Save**. **New** on the [Profiles](profiles.md) screen does the same after you choose the sequence.

To start from a profile you have, open its tab and press **Duplicate** under **Whole run**.

On the [Profiles](profiles.md) screen, **Edit** on a profile's page opens its tab. A profile that names no sequence has no editor.

## Change a step

Select a step. The panel has:

- **Params:** the value each argument gets in this profile. Type a value, or a param of the sequence.
- **Prompt**, on a prompt step: its text, kind of answer, choices and what is right. A profile states the whole prompt.
- **Properties:** needs, on fail, on error, retry, timeout, connections, skip reason and description, as far as the kind of step takes them. An empty timeout on a step that calls a sequence shows the called file's and names it. When you change **Retry**, the step's delay and condition come along, except from a marker that [the page can't read](sequence-editor.md#a-marker-the-page-cant-read).
- **Limits:** the step's [limits](sequence-editor-limits.md#limits-of-a-profile), with the same fields and forms as on the **Sequence** tab. They can also be typed and pasted in the list.
- **Sweep:** the step's [loops](sequence-editor-values.md#sweeps-of-a-profile), with the same controls as on the **Sequence** tab.

A step that the sequence skips has **Run it in this profile**. You can't add, move, rename, replace or delete a step on a profile's tab.

A field shows what a run does where the profile states nothing, also where the test's code gives it: a `testerkit_retry` marker reads **2 (test code)** under **Retry**. A marker that [the page can't read](sequence-editor.md#a-marker-the-page-cant-read) reads **in the test**. A value is written whenever the run would otherwise do something else, so **no** under **Retry** is written over the marker's retry.

A value that a run would refuse is not taken, and the line under the list shows the run's message.

## Change the whole run

Select **Whole run**, the first line. **Profile** has:

| Field | What it does |
|---|---|
| **Phase** | The [test phase](../reference/project-file.md) of the run. It offers `development`, the phases under `phases:` in `testerkit.yaml` and the phases found in the runs. **chosen at the run** leaves it to the command line. |
| **Description** | What the profile is for. |
| **Timeout for the whole sequence, s** | The [time limit of the whole sequence](../sequences/timeouts.md#sequence-limit), in place of the sequence's. |
| **Stations** | The stations the profile runs on. With none, any station. |
| **Fixture** | The fixture of the run. |
| **Mock instruments** | Whether the run uses mocks. |
| **Auto answers** | Whether prompts are answered without an operator. |
| **On fail**, **On error** | For each step that states none of its own. |

Where the profile's phase does not run with mock instruments or auto answers, a line says so. You can still save.

**Params** has the sequence's own params. A profile can't change the sweeps of the whole sequence, so **Sweep** only shows them.

## Compare the profiles

**Compare**, at the right end of the tabs, puts every profile of the sequence side by side. It is shown for a sequence that has a profile.

The first line is the whole run, then one line for each step. There is a column for the sequence and one for each profile. A blue cell says what that profile changes, **·** means it follows the sequence, and a step that no profile changes is grey. With more than six profiles, a blue cell has **●** in place of the words. On a narrow screen that starts with the fourth profile, the sequence has no column, and the columns of the profiles scroll sideways beside the step names. A profile whose file doesn't load says **does not load**.

Select a step. The panel has what each place gives it:

- **Limits:** for each measurement, what the sequence has and each profile that states its own, with the past readings against each.
- **Sweep:** the number of vectors and the values of each swept name, for the sequence and each profile that differs.
- **Properties:** each other setting that a profile states. For the whole run the tab is **Profile**, with each profile's phase and fixture.

A line under a limit or a loop names the profiles that a change of the sequence's value also reaches. Select a line of the panel to open the step on that profile's tab, or on the **Sequence** tab. **Edit** opens the step on the **Sequence** tab. Nothing is changed on **Compare** itself; what you have changed and not saved is in it.

## Take a change back

Beside the name of a field that the profile states, **↺** takes that value out of the file. The sequence's value stands struck through beside it. The same arrow is on each line of **What production changes**, the list of changes. **↺ All**, in a step's title, takes back everything the profile states about the step. **↺ All** in the heading of the list takes back every change to the sequence's steps and settings; the profile keeps its name, phase, description, stations, fixture, mock instruments and auto answers. Typing the sequence's value takes a change out too.

**Also in the file** lists what the profile states and the panel has no field for, such as `mocks`, `marks` or `roles`, each with its arrow. Write new ones in the profile's file.

## Rename and delete

Type another name in **Name** to rename. **Delete profile** deletes the file at the next **Save**. Both are refused while `default_profile` in `testerkit.yaml` names the profile. Results you already have keep the old name.

## Related pages

- [Sequence editor](sequence-editor.md): the sequence and the tabs.
- [Write a profile](../profiles/write-a-profile.md): the file, and everything a profile can state.
- [Editing files](editing.md): saving, undo and unsaved changes.
