# Params and sweeps in the sequence editor

In the [sequence editor](sequence-editor.md), **Params** gives a step one value for each argument, and **Sweep** runs the step once for each of several values.

## Params

For a test or an action, there is one line for each argument, in the order of the code; for a call step, one for each [param](../sequences/parameters.md) that the called file declares. Fixtures and station roles are not listed, except an argument that the step sets with `roles:`.

A grey `default …` is what holds without a value, **needed** marks an argument that nothing gives a value, and **↺ default** takes the value out of the file, as emptying the field does. **sweep ›** beside an argument sweeps it, and a swept argument says **swept ›**. An argument that the default profile gives says **set by profile** and its name.

| You type | The test gets |
|---|---|
| `12`, `-3.5`, `1e3` | a number |
| `007`, `0123` | the text: a number with a leading zero is a code |
| `true`, `false` | true or false |
| `[1, 2]` | the list, as one value |
| `ttyUSB0` | the text |
| `"12"`, `"vin"` | the text between the quotes |
| `vin`, when the sequence has a param `vin` | the value of that param (the file gets `{param: vin}`) |
| `answer of ask_threshold`, when an earlier step is that prompt | what it was answered (the file gets `{output: ask_threshold}`) |

`1, 2` is refused: write `[1, 2]`. So is `{…}`: put quotes around it to send it as text. A value of another type than the default holds **Save**. While a field has the focus, it lists the sequence's params and the answers of earlier prompts.

On the **Whole sequence** line, **Params** lists the sequence's own params, each with the steps that use it. **+ Add a param** takes a name and offers the arguments of the steps. **Remove** is refused while anything uses the param.

## Sweep

**Sweep** lists the loops from the outermost and slowest down to the fastest: **for each** starts a loop, and **with** names a parameter that changes together with it. Each loop shows a drawing of its values in run order and their number. The line above gives the step's vectors.

| To | Do |
|---|---|
| Sweep a parameter | Press its name under **Sweep** or **Add a loop**. A fixed value of the step is removed from the file, and the note says which |
| Change two together | Pick one and, at **changes**, press **with** and the other. Their lists need the same number of values |
| Give one its own loop | Press **separately** |
| Change the order | **Move this loop out** and **Move this loop in** |
| Stop sweeping | The button with the bin beside the name |

The values of the picked name are given in one of four ways:

| Way | Fields |
|---|---|
| **List** | values with commas between them, numbers or text; a row or column from a spreadsheet can be pasted |
| **Linear** | **Start**, **Stop**, and **Step** or **Count** |
| **Log** | **Start**, **Stop**, **Count** |
| **Repeat** | **Value**, **Times** |

The values that come out are drawn and written under the fields; a long list shows the first 30. There is no upper limit on the number of values. An empty list, names that change together with lists of different length, a step that doesn't land on the stop, and a name that the test doesn't have hold **Save**, with the message of [`testerkit validate`](../configuration/validation.md).

A step that states no `sweeps:` shows the loops of its test code. A change writes the step's own `sweeps:`, which replace them. Stopping every loop of such a step writes `sweeps: []`. Loops made with `pytest.mark.parametrize` are not changed here.

On the **Whole sequence** line, **Sweep** loops over the sequence's params: every step runs again for each value. A param that isn't declared yet is declared with the first value. A param that no step uses is pointed out.

## Sweeps of a profile

On a [profile's tab](profile-editor.md), a step's **Sweep** tab changes the loops for that profile. The profile's file gets the whole `sweeps:` list of the step, which replaces the sequence's. Where the profile changes the loops, the line above them shows the sequence's number of vectors, or its loops, struck through, and **↺** takes the change back.

A sweep added for a name that the profile gives a value removes the value. Stopping every loop writes `sweeps: []`: the step runs once in this profile.

## Related pages

- [Sweeps](../tests/sweeps.md): what a sweep is.
- [Parameters](../sequences/parameters.md): values for a whole sequence.
- [Sequence editor](sequence-editor.md): steps and properties.
