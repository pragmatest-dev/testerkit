# Tests

The Tests screen lists the project's test files and shows their code. Open it at `/tests`.

![The folder tests with test_rail.py, which has 4 tests in 1 class and one marker](../_assets/operator-ui/tests.png)

## Contents

The list has every `test_*.py` file under `tests/`, by folder. A row has the number of tests and classes, the markers used and, when there are any, the runs.

`testerkit_characteristics` is the marker that links a test to the part's [characteristics](../parts/characteristics.md).

A file's own page lists its tests with their markers, runs and last run, above the **Code**.

**Runs counts only tests that ran without a sequence.** A sequence saves its steps under the step names, so their runs aren't counted for the file. They are in the table **Observed in history (no matching source)**, for example as `within_spec` instead of `test_rail_within_spec`. That table also has tests that were renamed or deleted since they ran.

## Actions

- Click a file to open its page.
- Click **Launch Test** on that page to open the [Launch](launch.md) screen. It doesn't fill in the file, and **Test Path** there offers only folders. To run one file, use `pytest` with its path. Nothing runs until you start it.

What a run then does also depends on the sequence and the [profile](../profiles/profiles.md).

## Empty state

"No test files found." asks you to add `test_*.py` files under `tests/`.

## Related pages

- [Tests](../tests/tests.md): what a test is.
- [Sequences](sequences.md): the sequences that run these tests.
- [Run selection](../runs/run-selection.md): how a run decides which tests to run.
