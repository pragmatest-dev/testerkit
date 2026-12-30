# Sequences

The Sequences screen lists the project's sequences, so you can see which there are and what each one takes, and open one to change it. Open it at `/sequences`.

![The Sequences table with bench_check and rail, each with its interface, number of steps and description](../_assets/operator-ui/sequences.png)

## Contents

Each row is one file in `sequences/`:

- **Name:** the file name, which is also the name you run it by
- **Interface:** the name with its [parameters](../sequences/parameters.md) in brackets. `rail()` takes none.
- **Steps:** the number of steps
- **Description:** from the file

A file that doesn't load has the status [**Error**](tour.md#file-status).

## Actions

Click a row to open the sequence in the [sequence editor](sequence-editor.md), or **New** to make one. To print the file in a terminal:

```bash
testerkit sequence show rail
```

**Versions** in the sequence editor lists every [version](versions.md) of the file.

To see the limits of each step and where each is set, open a profile that runs the sequence on the [Profiles](profiles.md) screen.

To run a sequence, choose it under **Sequence** on the [Launch](launch.md) screen.

## Empty state

"No sequences configured." asks you to press **New** or to add a file in `sequences/`.

## Related pages

- [Sequences](../sequences/sequences.md): what a sequence is.
- [Setting precedence](../configuration/setting-precedence.md): which one wins when several set the same value.
- `testerkit sequence list` prints the interfaces.
