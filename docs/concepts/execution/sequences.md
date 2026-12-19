# Sequences

A hardware test run is an ordered list of checks. TesterKit has one idea for that list at every size: the **sequence**. A sequence is a list of steps; a step is one thing the run does and records. This page explains what a step is, where its configuration comes from, and how the code forms (a test class, a bare `pytest` run) relate to the YAML form.

For the recipe, see [How-to → Sequences](../../how-to/execution/sequences.md).

A sequence's id is its file name under `sequences/` (`sequences/buck.yaml` is `buck`). `pytest --sequence buck` runs it, and `default_sequence` in `testerkit.yaml` picks the one a plain `pytest` runs. See [How-to → Run it](../../how-to/execution/sequences.md#run-it). A step's `name:` must be unique within its sequence file, across `setup:`, `steps:` and `cleanup:`: `requires:`, `{output: <prompt step>}`, `-k` matching and the `<call>/<step>` record path all refer to a step by name.

## A step is one of four things

| Step kind | What it does | Where it is written |
|---|---|---|
| **test** | Runs one pytest test function and records its measurements | A `steps:` entry with `test:` in a sequence file |
| **action** | Runs one pytest function that does something and is not meant to judge; otherwise a test step | A step with `action:` in `setup:`, `steps:` or `cleanup:` |
| **sequence** | Groups steps; a looped sequence records one vector per pass | A `steps:` entry with `sequence:` that calls another sequence file, the sequence file itself when it has `sweeps:`, or a test class |
| **prompt** | Asks the operator something and records the answer | A `steps:` entry with `prompt:` in a sequence file |

A step has exactly one of `test:`, `action:`, `prompt:` and `sequence:`. The run data records a step's kind as `step_type` (`test`, `action`, `prompt` or `sequence`), so a step recorded from a YAML sequence and one recorded from a bare pytest class read the same way. See [Step hierarchy](step-hierarchy.md).

A step is an **instance**: the same test can appear twice in a sequence, once per rail, each with its own limits and params. Each instance records as its own step.

## The test stays plain pytest

The test function knows what to do: set the supply, read the meter, call [`verify`](../../reference/pytest/fixtures.md#verify--function) (the fixture that records a named measurement and checks it against the step's limits). It does not know which limits apply or which values to sweep. Those belong to the step:

```python
def test_rail(verify, psu, dmm, vin: float = 5.0):
    psu.set_voltage(vin)
    verify("v_rail", dmm.measure_dc_voltage())
```

```yaml
# sequences/rails.yaml
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}
  - name: rail_b
    test: tests/test_rail.py::test_rail
    limits: {v_rail: {low: 4.9, high: 5.1, unit: V}}
    params: {vin: 5.0}
```

Separating the two means an operator can tighten a limit in a reviewable one-file diff, and one test serves many part numbers.

## Where a step's configuration comes from

Four layers, lowest first. A later layer wins.

1. **The test's own code.** Inline [markers](../../reference/pytest/markers.md) such as [`@pytest.mark.testerkit_limits(...)`](../../reference/pytest/markers.md#testerkit_limits) on the function, its class or its module, and `@pytest.mark.parametrize` values. A step that names a class method (`tests/test_rail.py::TestRails::test_rail`) gets the class's fixtures and markers too.
2. **The sequence's defaults.** `limits`, `mocks`, `retry`, `prompts`, `auto_answers` and `marks` at the top of the file apply to every step. (`characteristics`, `connections`, `params` and `roles` are step keys.) [Reference → Sequence configuration](../../reference/configuration.md#sequence--sequencesidyaml) lists every key.
3. **The step.** The keys written on the step itself.
4. **The profile.** The `steps:` entry of the active [profile](../../how-to/execution/profiles.md) for the step. It combines with the layers below by the same rules, and its `limits: {name: null}` removes a limit the layers below set.

How a layer combines with the one below depends on the field:

| Field | A later layer... |
|---|---|
| `limits`, `prompts`, `params`, `auto_answers` | **merges by name.** A name it repeats replaces the entry whole; a new name adds; `name: null` removes. |
| `sweeps`, `mocks`, `retry`, `marks`, `characteristics`, `connections`, `roles` | **replaces the whole value.** Stating the field anywhere above the test's own marker discards that marker's value. (`@pytest.mark.parametrize` values are the exception: they stand unless the step states the same names under `sweeps:` or `params:`.) |

A field neither the sequence nor the step states is left to the test's own marker. So a bare test with inline markers keeps working inside a sequence until a step takes the field over.

Two things are not defaults for the steps:

- The sequence's `params:` are the values a caller can set: the names and default values it exposes. A step receives one only by writing `{param: name}`, as a value in its own `params:` or `sweeps:`, or as a limit's `low`, `high`, `nominal` or `characteristic:` (a band's too).
- The sequence's `sweeps:` loop the whole sequence. Every step runs once per row, in file order, then the next row. Every looped name is also a declared param: the param's value is the default, the loop supplies the values.

A sequence may carry a `description:`, and so may each step. [`testerkit sequence show <id>`](../../reference/cli.md#testerkit-sequence-show) prints them.

A name may be in both a step's `params:` and its `sweeps:`. The sweep overrides the param: the step's vectors record the swept values.

```yaml
# sequences/rail_sweep.yaml
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    params: {vin: 5}
    sweeps:
      - vin: [3, 7]        # the step runs at vin = 3 and vin = 7
```

A profile's `steps:` entries apply to the steps they name, and, for a run with no sequence, to the tests they name. See [Profiles](../../how-to/execution/profiles.md).

## How steps depend on each other

A sequence runs its steps in file order, in one process (so a run with pytest-xdist workers is a usage error), and by default each step runs whatever happened before. Four keys on a step change that:

- `skip:` (`true` or a reason) leaves the step out of every run of the sequence. The run records it as skipped, with the reason and the file that set it. A profile can set `skip: false` to run it again. Call steps and prompt steps take `skip:` too, and a skipped call skips every step in it.
- `requires:` names the earlier steps that must have passed (or ran with no verdict: `PASSED` or `DONE`) in this run. TesterKit skips a step whose requirement failed, errored, was skipped or never ran, before the step's fixtures set up. Requiring a call step means every step of the call must pass. Selecting one step with `-k`, `-m` or a path also runs what it requires; a required call runs whole (see [A test path selects into calls](#a-test-path-selects-into-calls)).
- `on_fail: stop`, on a step or at the top of the file, ends the run after that step fails (a missed limit or a failed `assert`), once its retries are used up. A swept step stops at its first failing vector, and the run records its remaining vectors with no outcome. It records the steps that had not started with no outcome too ("Never Ran"; see [Outcomes](outcomes.md#work-that-did-not-run)). The default is `continue`.
- `on_error: stop` does the same when the step errors: an exception other than a failed `assert`, an empty reading, or a [time limit](../../how-to/execution/sequences.md#timeout_seconds-ends-a-step-that-runs-too-long) passed. The default is `stop`, because a step that could not reach a verdict leaves the rest of the run on an unknown footing; `on_error: continue` carries on. Existing sequences stop on an error from the version that added it. See [Outcomes](outcomes.md#how-on_fail-and-on_error-change-outcomes).

An operator Stop at a prompt ends the run whatever these say. A call step's settings are covered [below](#a-call-step-sets-only-what-the-callee-declares).

## Setup, steps and cleanup

A sequence file has three lists of steps: `setup:`, `steps:` and `cleanup:`, run in that order. They hold the same kinds of step. What differs is what a failure does to the others:

- A failed setup step means the sequence is not in the state its steps assume, so the rest of `setup:` and all of `steps:` are skipped. The same holds when a setup step errors, whatever its `on_error` says.
- A cleanup step restores a state, so it never waits for anything. **Every cleanup step is attempted**, whatever the steps before it did, whether or not the setup step that matches it ran, and in every way a run can end: normally, after a failure, after `on_fail: stop` or `-x`, and after an operator stop or Ctrl-C. Only a second stop skips what is left, and the run is then ABORTED because the rig may not be in a known state. `on_fail: stop` and `requires:` on a cleanup step are refused when the file loads, because each would make it conditional.
- Nothing ties a cleanup step to a setup step. A step that must run only together with its undo belongs in a sequence of its own, called from the caller's `setup:`: the callee's cleanup runs whenever the callee started, and the caller's own `cleanup:` runs after it.

A stop inside a called sequence runs that sequence's cleanup, then the caller's. A swept sequence runs `setup:` and `cleanup:` on every pass.

`setup:` and `cleanup:` are for what the whole sequence needs, recorded as steps with their own outcomes. A `pytest` fixture is for what one test, class or session needs, and stays valid in a sequence. How-to: [Set up and clean up in a test](../../how-to/execution/writing-tests.md#set-up-and-clean-up), [Set up and clean up in a sequence](../../how-to/execution/sequences.md#set-up-and-clean-up).

## Roles

A role is a station instrument name (`dmm`; see [Stations](../configuration/stations.md)). A step's `roles: {dmm: meter_b}` points every request for `dmm` in that step at the station's `meter_b`. That covers a test argument, [`instrument("dmm")`](../../reference/pytest/fixtures.md#instrument--function) and the function-scoped fixtures the test uses. A fixture that outlives one test (an instrument fixture set up once for the whole session, package, module or class) and requests a re-pointed role is a load error: pytest sets it up once, so it cannot follow one step. A sequence's `roles: [..]` declares the roles it works with. Each must be a role of the station, and when a sequence declares `roles:`, a step's or call's targets must be among them, or the load fails and lists the valid names. How-to: [Roles](../../how-to/execution/sequences.md#roles).

## A call step sets only what the callee declares

A **call step** (`sequence: <id>`) runs another sequence file as a group, so one sub-sequence serves every sequence that calls it. The sub-sequence (the callee) declares the `params:`, `sweeps:` and `roles:` a calling sequence can set, and a call step is the only way the caller reaches it.

```yaml
# sequences/temp_points.yaml — the callee
description: One rail at a set chamber temperature
roles: [dmm]
params:
  temp: 25
  vmax: 3.4
limits:
  v_rail: {low: 3.2, high: {param: vmax}, unit: V}
steps:
  - name: rail
    test: tests/test_rail.py::test_at_temp
    params: {temp: {param: temp}}
```

```yaml
# sequences/buck.yaml — the caller
description: Buck converter rail at three chamber temperatures
roles: [dmm, meter_b]
steps:
  - name: cold
    sequence: temp_points
    description: Cold corner, read on the second meter
    params: {temp: -20, vmax: 3.45}
    roles: {dmm: meter_b}
  - name: warm_and_hot
    sequence: temp_points
    sweeps:
      - temp: [25, 85]
    requires: [cold]
    on_fail: continue
```

A call step carries `name`, `description`, `skip`, `requires`, `params`, `sweeps`, `roles`, `on_fail` and `on_error`. Naming a param the callee does not declare is a load error that lists the ones it does. `limits`, `retry`, `prompts`, `mocks`, `characteristics`, `connections`, `marks` and `auto_answers` on a call step are load errors too (`a call step cannot set limits:`): the callee sets its own. To vary a limit per call, the callee declares a param and uses it as `{param: vmax}` in a limit's `low`, `high`, `nominal` or `characteristic:`, and each call passes a value. A call's `roles: {<callee role>: <caller role>}` moves the callee's instrument by name; the callee's steps keep asking for `dmm`.

The callee's own top-level values sit between the test's code and the callee's steps; the caller's top-level values do not flow in. The run records a call as a group step (`step_type` `sequence`) with the inner steps nested under it as `<call>/<step>`, and it records the call's `params:` as inputs on that step.

**`on_fail` and `on_error` on a call** act on the call's result, like any step's. Inside the call, the callee's own steps decide, by their own settings, the callee's top-level values and the active profile's: a `stop` ends the call, which returns `FAILED` (or `ERRORED`). The call step then decides what the caller does with it: a `FAILED` call follows `on_fail`, an `ERRORED` call follows `on_error`. A call whose steps both failed and errored follows both: it stops its caller if either says `stop`.

| Call step | A call that ended `FAILED` or `ERRORED`... |
|---|---|
| `continue` | leaves the calling sequence running. This is the default for `on_fail`; `on_error: continue` on a call step contains an error inside the call. |
| `stop` | ends the calling sequence, which returns `FAILED` (or `ERRORED`) to its own caller; set `stop` at every level to end the run. This is the default for `on_error`. |

The calling sequence's top-level `on_fail:` and `on_error:` (or the active profile's) set the default of its own steps, call steps included, and do not reach into the callee's own. `timeout_seconds` is not a call step key: it would read as a limit on the whole called sequence, so set it on the steps inside the callee or at its top.

### A test path selects into calls

`pytest --sequence buck tests/test_rail.py::test_at_temp` runs the call that holds a matching step, narrowed to that step, with the call's `params:` and `sweeps:`, and everything the step or the call `requires:`. The run records the call's other steps as skipped. Selection is per step: a call is skipped only when none of its steps match. A path or `-k` that matches no step selects zero items: pytest exits with code 5 and the run records nothing. How-to: [Run part of a sequence](../../how-to/execution/sequences.md#run-part-of-a-sequence).

## Prompt steps

A **prompt step** asks the operator; a later test step takes the answer as a param with `{output: <prompt step>}`, which also makes it require that step. With `--auto-confirm` TesterKit does not ask the operator: each prompt uses a stand-in answer written in the file (`auto_answer:` on a prompt step; `auto_answers:` on a test step, or at the top of the file as a default for every step). TesterKit compares a judged prompt's answer with its `limit:` like a real answer. How-to: [Flow control](../../how-to/execution/sequences.md#flow-control), [Operator prompts](../../how-to/execution/operator-prompts.md).

## What a run records

A step runs under the same outcome rules as any pytest test. See [Outcomes](outcomes.md).

- A step's resolved `params:` and its sweep values are its vector inputs.
- A looped sequence records one step for the sequence, with one [vector](step-hierarchy.md#vector--one-condition-point) per pass and the loop values as the vector's inputs.
- Every run records the id of the sequence it ran (`sequence_id`); a bare run has none. The run row's inputs hold the sequence's own params that apply to the whole run; a param the sequence loops over is recorded per pass on the vector rows instead.
- A step that `-k`, `-m` or a test path left out, or whose `requires:` was not met, is recorded as **skipped**, so a narrowed run still shows the whole sequence. The record's message gives the reason (`not selected (narrowed by ...)` for a narrowed-away step; the requirement and how it ended for an unmet `requires:`). See [Outcomes](outcomes.md#the-message-on-a-record).
- A prompt step records `step_type` `prompt`, its message, as written in the file, as `step_target` (the record's label for what the step ran), and the operator's answer as an output; with a `limit:` it passes or fails, without one it is DONE. A call records `step_type` `sequence` with the called sequence's id as `step_target`. A swept test step's step row and its vector rows carry the same `step_target`, without the per-vector `[variant]` suffix pytest adds to the test name.
- An action records `step_type` `action` and is otherwise recorded exactly as a test step is.
- Steps that `on_fail: stop` kept from starting have no outcome and show as "Never Ran".

## Classes are sequences written in code

A pytest test class is the same idea written in Python: a named, ordered group of tests that run together and roll their outcome up to the class. A class with `testerkit_sweeps` is a sequence with `sweeps:`: the whole class loops, one pass per row.

| In code | In YAML |
|---|---|
| A test class | A sequence file |
| A method of the class | A `steps:` entry |
| [`@pytest.mark.testerkit_sweeps`](../../reference/pytest/markers.md#testerkit_sweeps) on the class | `sweeps:` at the top of the file |
| `@pytest.mark.testerkit_limits` on a method | `limits:` on a step |

Use a class when the group of checks is part of the test's design and moves with the code. Use a sequence file when an operator or a second part needs to edit, reorder or reuse the list without a code change.

## A bare run is still a run

With no sequence selected, `pytest` collects tests the way pytest always does. The inline markers drive limits and sweeps, and the run data has the same shape; it only has no `sequence_id`. A project starts here and adds a sequence when it needs the config out of Python. The session header prints one line saying the run has no sequence and which ones exist.

## See also

- [How-to → Sequences](../../how-to/execution/sequences.md) — write, run and narrow a sequence
- [Step hierarchy](step-hierarchy.md) — the run, step, vector and measurement levels the steps become
- [Reference → Markers](../../reference/pytest/markers.md) — the code form of every step field
- [Reference → Sequence configuration](../../reference/configuration.md#sequence--sequencesidyaml) — every key a sequence file takes
- [Outcomes](outcomes.md) — skipped, "Never Ran" and how `on_fail:` changes outcomes
- [Stations](../configuration/stations.md) — the roles a step points at
- [Operator prompts](../../how-to/execution/operator-prompts.md) — prompt steps and stand-in answers
