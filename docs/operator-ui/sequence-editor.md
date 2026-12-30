# Sequence editor

The sequence editor changes a [sequence file](../sequences/sequences.md) and shows what each [profile](#profiles) makes of it. Open it at `/sequences/<sequence>/edit`, with a click on a row of the [Sequences](sequences.md) screen, or with **New**, which makes a sequence with no steps. [Editing files](editing.md) covers saving, undo and renaming. Renaming the file is refused while a profile, a call step of another sequence or `default_sequence` names it.

## List of steps

The steps are under **Setup**, **Steps** (**Main** when there is a setup or a cleanup step) and **Cleanup**. A heading folds its steps away. Each step has a line for each name it measures, with low, high and unit, [typed in place](sequence-editor-limits.md), and shows what else it is set to, with its number of vectors. A [vector](../tests/sweeps.md#vector) is one set of conditions of a sweep.

A step with an argument that nothing gives a value says **needs a value**, and **Save** works. The first line is the whole sequence. When it loops, it says how often every step runs, such as **repeats × 3**. On a phone, a step with several measurements says how many there are.

Picking a step opens it in the panel:

| Picked | Tabs |
|---|---|
| Test | **Params**, **Sweep**, **Limits**, [**History**](sequence-editor-limits.md#past-readings), **Properties**, **YAML** |
| Action, call step, whole sequence | **Params**, **Sweep**, **Properties**, **YAML** |
| Prompt | **Prompt**, **Sweep**, **Properties**, **YAML** |

A test or action with no argument to sweep has no **Sweep**. [Params and sweeps](sequence-editor-values.md) has the tabs that give values.

## Adding steps

A sequence with no step shows **Add the first step**. **+ Add** on a heading, or the **Add to the sequence** column on a wide window, lists what this project can run:

| Group | What is listed |
|---|---|
| Tests | `test_*` functions, and `test_*` methods of `Test*` classes, in `tests/**/test_*.py` |
| Actions | Other functions of those files that take a fixture or a station role, and those a sequence already runs as an `action:`. The search also finds the rest, except names that start with `_` |
| Sequences | The sequence files of the same folder that load and don't call this one |
| Operator | A prompt |

The grey text is the first line of the docstring (of `description:` for a sequence), and **used** marks what the sequence already runs. The new step is named after what it runs, with `_2`, `_3` when the name is taken. It goes after the picked step of that list, else at the list's end. A new step's name starts with `prompt`. A prompt starts as a confirm with no text, which holds **Save** until you write it.

## Ordering, renaming and removing

- **Move** a step by the dots at the start of its row, or with the arrows at the top of the panel, inside its list or into another. A move is refused, with the reason, when it puts a step before one it needs or takes an answer from, or puts into cleanup a step that needs another or can stop the run.
- **Rename** a step by typing over its name at the top of the panel.
- **Another test** is picked in the list at the top of **Params**. Settings that the new test can't take are dropped, and the note names them.
- **Delete** with the button at the top of the panel. It is refused while another step takes its answer with `{output:}`.
- **Tick** several steps to **Duplicate**, **Skip**, **Delete** or set **Retry** on all of them.

A rename, a delete and another test follow through to every place that names the step, as one change that **Undo** takes back: `requires:`, `{output:}`, the sequence's `auto_answers:`, and the `steps:` of each profile that runs the sequence, itself or through a call. The line under the list names each profile that changed, and every comment it lost.

## Prompt

The first field is the text the operator is asked. A `{name}` in it is filled from the step's params and sweeps. Then you pick the kind of answer:

| Kind | What else you set |
|---|---|
| **Confirm** | nothing |
| **Choose** | **Choices**, typed with commas between them; **Judge it?** and the **Right answer**, one of the choices |
| **Number** | **Unit**; **Judge it?** and **Low**, **High** or both |
| **Text** | nothing: the answer is recorded |

Changing the kind drops what the new kind can't have; the note names it. A choice such as `off`, `yes` or `007` stays text. A limit that these fields can't hold, such as a nominal with a tolerance, a `characteristic:` or `NE`, shows **Judged by the limit in the file.** and is edited in the file, as are `auto_answer:` and the timeout.

A prompt with no text, a choice prompt with no choices, and a judged prompt with no right answer or no limit hold **Save**. So does a `low` above `high`, and an `auto_answer:` that no longer fits the prompt.

## Properties

| Picked | What you set |
|---|---|
| A step | Needs (earlier steps only), on fail, on error, retry, timeout (per vector, or per pass on a step that calls a sequence; left empty there, the field shows the called file's and names it), connections, skip reason, description. A step offers only what its kind takes. |
| Whole sequence | Name, description, on fail, on error and retry for every step that doesn't set its own, the [timeout of the whole sequence](../sequences/timeouts.md#sequence-limit), instrument roles, and the roles reserved for the whole sequence. |

Choosing **default** takes the setting out of the file and names the value then in force. Connections come from the project's fixtures, and roles from its stations. Where a marker of the test gives a step a delay or condition of retry, a number chosen under **Retry** keeps them (unless [the page can't read the marker](#a-marker-the-page-cant-read)), and removing every connection writes `connections: []` over the marker's. What the file states and the panel has no field for is listed under **Also in the file**. A text under **Skip reason** skips the step and records the text.

## A marker the page can't read

The page reads a test's markers without running the test, so it reads only values written in the marker. A marker can get its value elsewhere, such as from a constant, a function, a base class or another file. A `flaky` marker is also not read. **Retry**, **Connections**, **Sweep** and a limit then say **in the test**, and the panel names the file and line.

A value you set there is saved like any other. A retry chosen over a marker the page can't read replaces the whole marker: its delay and condition are not kept, and the panel says so. **no** under **Retry**, **No connections** and **No sweep** are saved too. A run of a sequence uses no `parametrize` of a module or class, so the page shows none.

## Vectors and notes

The counts and notes are those of [`testerkit validate`](../configuration/validation.md) over your unsaved changes. A count is greyed while it is worked out. A swept step is counted once a problem in the file is corrected, and a step whose code can't be read in full says **not counted**. A warning is a note on its step and doesn't stop **Save**; a problem does.

## Profiles

A [profile](../profiles/profiles.md) is a second file that changes a sequence for one situation, such as `production`. When a profile names the sequence with `sequence:`, a row of tabs appears above the list: **Sequence**, then one tab for each such profile, with the number of its changes. **default** marks the `default_profile` of `testerkit.yaml`. When that profile doesn't exist or doesn't load, a line at the bottom of the page says so. The address holds the open profile (`?profile=production`), and changing tabs keeps the picked step. **Compare**, at the right end of the row, [shows every profile side by side](profile-editor.md#compare-the-profiles). **Versions**, at the right end with or without profiles, opens the list of [every version of the sequence](versions.md).

The **Sequence** tab shows the values of the sequence file, and is where you change them. Where the default profile changes a step, the step's row and panel say so, such as **Own limit: production ›** or **Own sweep: production ›**. A run with no `--test-profile` uses the profile's value. Selecting the line opens the profile's tab.

A profile's tab shows each step as a run of that profile has it, with your unsaved changes to the sequence:

- A changed step has a bar at its left and a bold name. A changed value is shown with the old one struck through.
- **What production changes**, on a wide window, lists every change. A change that leaves the value as it is says **same as the sequence**, and is not counted. A change that does nothing says why, such as **no effect: the sequence sweeps it**. A change to a step of a [called sequence](../sequences/sequences.md) is listed here, because that step has no row.
- A skipped step is struck through, and so is a step that is skipped because it needs a skipped one.
- **Whole run** takes the place of the first line, and shows what the profile sets for the whole run.
- Past readings are judged by the limit of the open tab.

The list shows values only. You change the profile in the panel: see [Profile editor](profile-editor.md).

A profile that doesn't load keeps its tab and shows the problem. While the sequence has a problem, a count of vectors says **not counted: the sequence has a problem**. On a window too narrow for that list, the line under the list says how many changes the profile has, and selecting it lists them.

## Related pages

- [Profile editor](profile-editor.md): change a profile.
- [Limits in the sequence editor](sequence-editor-limits.md): limits and past readings.
- [Profiles](../profiles/profiles.md): the profile file.
- [Write a sequence](../sequences/write-a-sequence.md): the file and how to check it.
- [Editing files](editing.md): saving, undo and unsaved changes.
