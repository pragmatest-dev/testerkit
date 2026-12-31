# Step records

TesterKit saves a record of each step of a [sequence](../sequences/sequences.md), the YAML file that lists the steps of a run. The record says what the step was, when it ran and how it ended. A step that did not run has a record too, so the results show what was left out of the test.

This page uses `flow`, a sequence of the [`04-sequence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence). It tells the operator to connect the unit, asks for the bench temperature, runs a test, and then its step `rail_checks` [calls](../sequences/called-sequences.md) a second sequence, `rail`, which checks a 3.3 V supply rail.

## Step record

These fields of the record identify a step. The values belong to `rail_holds_across_input`, a step of `rail` that repeats a test at several input voltages:

| Field | Value | Meaning |
|---|---|---|
| `step_name` | `rail_holds_across_input` | the `name` of the step in its sequence |
| `step_path` | `rail_checks/rail_holds_across_input` | the names of the calls around the step, then its own name |
| `step_type` | `test` | `test`, `action` (code that is not meant to judge, such as switching on a supply), `prompt` (a message to the operator, who confirms or answers it) or `sequence` (a call, or a test class: `step_target` tells the two apart, and holds the name of the called sequence or of the class) |
| `step_target` | `tests/test_rail.py::test_rail_holds_across_input` | what the step runs: the file and function, the name of the called sequence, or the text of the prompt |
| `step_section` | `main` | the list of its sequence the step is in: `setup`, `main` (the `steps` list) or `cleanup` |

The same test can be used in several steps. They share a `step_target`, and the `step_path` tells them apart.

Without a sequence, two files can each hold a test with one name, such as `test_voltage`. They are two steps: each has its own outcome, vectors, attempts and measurements. They have the same `step_name` and `step_path`, and `step_target` names the file. A list that shows both adds the file, as in `test_voltage (tests/test_a.py)`. So do the failures by step, the history of a reading and the rolled yield: each file's test counts by itself. A test moved to another file starts a new history. A step of a sequence is known by its own name, whatever test it runs.

In your own queries and tables, group by `step_target` as well as `step_path` to keep such tests apart.

In a run without a sequence, `step_name` is the name of the test function and `step_section` is empty. A test in a class has the class in its path, such as `TestIdle/test_idle_current`. A class that ran has a record of its own. A class inside a class has both in the path, such as `TestRail/TestIdle/test_idle_current`, and its outcome counts in the outcome of the class around it.

The record also has the start and end time, the [outcome](../runs/outcomes.md), which is the verdict on the step, and [what the step measured and recorded](data-model.md). You can read the records [from Python](../analysis/query-from-python.md).

## Planned steps

Before the first step starts, TesterKit saves the plan of the run: the steps of the sequence, including those of the sequences it calls. When the run ends, each planned step that did not run gets a record from the plan, with the same identifying fields as a step that ran.

Without a sequence, the plan holds the tests that pytest [found in your test files](https://docs.pytest.org/en/stable/explanation/goodpractices.html#conventions-for-python-test-discovery).

## Unrun steps

A step that did not run is saved in one of two ways: with the outcome `skipped`, or with no outcome, which the screens show as Not Started. While the run is going, the run page shows no status for a step still to come.

A step is `skipped` when you [run only part of a sequence](../sequences/step-selection.md), when it has a [`skip`](../sequences/skips.md) setting, or when a step it [requires](../sequences/dependencies.md) failed, errored or did not run. A test can also skip itself after it has started.

A step with no outcome did not run, for example because the run or the call ended before its turn. In this run of `flow`, `intermittent_glitch`, a step of `rail`, simulates an instrument that does not answer. Its `retry` setting was removed for this run, so the step errored: it could not give a verdict. The setting [`on_error`](../sequences/failures-and-errors.md) is `stop` by default, which ended the call and then the run.

This is part of the Steps tab on the [run page](../operator-ui/run-page.md), the screen that shows one run. `rail_checks` is the call, and the rows below it are the steps of `rail`:

| Step | Outcome | Message |
|---|---|---|
| rail_checks | Errored | `` call stopped after `rail_checks/intermittent_glitch` errored (on_error: stop) `` |
| rail_checks/rail_within_spec | Passed | |
| rail_checks/rail_holds_across_input | Passed | |
| rail_checks/intermittent_glitch | Errored | `OSError: simulated VISA timeout` |
| rail_checks/idle_current | Not Started | `` call stopped after `rail_checks/intermittent_glitch` errored (on_error: stop) `` |
| rail_checks/no_load_voltage | Not Started | `` call stopped after `rail_checks/intermittent_glitch` errored (on_error: stop) `` |

A step with a [sweep](../tests/sweeps.md) repeats its test for a list of values, and each set of values is a [vector](data-model.md#vector). If the run ends after `rail_holds_across_input` has tested 3.3 V, the vectors for 5.0 V and 5.5 V are saved too, with no outcome and with the reason. If the run ends before the step starts, all its vectors are saved that way.

## Message

`step_message` is the reason a step ended as it did. It is empty for most steps that pass.

| What happened | Message |
|---|---|
| an error in the test | the type and text of the error, such as `OSError: simulated VISA timeout` |
| a failed `assert` in the test | the text of the `assert` |
| the test skipped itself with `pytest.skip` | the text given to it |
| the run was limited to other steps of the sequence | the choice you made, such as `not selected (narrowed by -k no_load)` |
| the step has a `skip` setting | where it is set, and the reason written there |
| a required step failed, errored or did not run | the name of that step and its outcome |
| the run or the call ended first | `not started:` and why it ended. Under a step that is Not Started, `testerkit show`, the run page and the reports leave out `not started:` |

When a call is skipped because the run was limited to other steps, or because a step it requires failed, errored or did not run, the message is on the steps inside the call.

A step that fails only because a reading is outside its limit has no message, because the [measurement](../tests/measurements.md) holds the reading and the limit.

A vector has a message of its own, `vector_message`. An error in the test at one set of values is saved there.

## Attempts

A [retry](../tests/retries.md) runs a step again after an attempt that did not succeed. Each attempt has its own record, so a step that needed a second attempt can be found afterwards. `step_retry` counts the attempts from 0. With its `retry` setting in place, `intermittent_glitch` errors once and then passes. These are the saved values:

| `step_path` | `step_retry` | Outcome | `step_message` |
|---|---|---|---|
| `rail_checks/intermittent_glitch` | 0 | errored | `OSError: simulated VISA timeout` |
| `rail_checks/intermittent_glitch` | 1 | passed | |

For a step with a sweep, the record of a later attempt holds only the vectors that ran in it. `vector_retry` says how often the same vector had run before.

## Related pages

- [Steps](../sequences/steps.md): the kinds of step and how to name them.
- [Run file](../reference/run-file.md): every field of a saved run.
