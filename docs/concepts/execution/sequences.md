# Sequences

A hardware test run is an ordered list of checks. TesterKit has one idea for that list at every size: the **sequence**. A sequence is a list of steps; a step is one thing the run does and records. This page explains what a step is, where its configuration comes from, and how the code forms (a test class, a bare `pytest` run) relate to the YAML form.

For the recipe, see [How-to → Sequences](../../how-to/execution/sequences.md).

## A step is one of three things

| Step kind | What it does | Where it is written |
|---|---|---|
| **test** | Runs one pytest test function and records its measurements | A `steps:` entry with `test:` in a sequence file |
| **sequence** | Groups steps; a looped sequence records one vector per pass | A `steps:` entry with `sequence:` that calls another sequence file, the sequence file itself when it has `sweeps:`, or a test class |
| **prompt** | Asks the operator something and records the answer | A `steps:` entry with `prompt:` in a sequence file |

A step has exactly one of `test:`, `prompt:` and `sequence:`. The run data records a step's kind as `step_type` (`test`, `prompt` or `sequence`), so a step recorded from a YAML sequence and one recorded from a bare pytest class read the same way. See [Step hierarchy](step-hierarchy.md).

A step is an **instance**: the same test can appear twice in a sequence, once per rail, each with its own limits and params. Each instance records as its own step.

## The test stays plain pytest

The test function knows what to do: set the supply, read the meter, call `verify`. It does not know which limits apply or which values to sweep. Those belong to the step:

```python
def test_rail(verify, psu, dmm, vin: float = 5.0):
    psu.set_voltage(vin)
    verify("v_rail", dmm.measure_dc_voltage())
```

```yaml
# sequences/temp_points.yaml
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}
  - name: rail_b
    test: tests/test_rail.py::test_rail
    limits: {v_rail: {low: 4.9, high: 5.1, unit: V}}
    params: {vin: 5.0}
```

Separating the two means an operator can tighten a limit in a reviewable one-file diff, and one test serves many products.

## Where a step's configuration comes from

Four layers, lowest first. A later layer wins.

1. **The test's own code.** Inline markers such as `@pytest.mark.testerkit_limits(...)` on the function, its class or its module, and `@pytest.mark.parametrize` values. A step that names a class method (`tests/test_rail.py::TestRails::test_rail`) gets the class's fixtures and markers too.
2. **The sequence's defaults.** `limits`, `mocks`, `retry`, `prompts`, `auto_answers` and `marks` at the top of the file apply to every step. (`characteristics`, `connections`, `params` and `roles` are step keys.)
3. **The step.** The keys written on the step itself.
4. **The profile.** The `steps:` entry of the active [profile](../../how-to/execution/profiles.md) for the step. It combines with the layers below by the same rules, and its `limits: {name: null}` removes a limit the layers below set.

How a layer combines with the one below depends on the field:

| Field | A later layer... |
|---|---|
| `limits`, `prompts`, `params`, `auto_answers` | **merges by name.** A name it repeats replaces the entry whole; a new name adds; `name: null` removes. |
| `sweeps`, `mocks`, `retry`, `marks`, `characteristics`, `connections`, `roles` | **replaces the whole value.** Stating the field anywhere above the test's own marker discards that marker's value. (`@pytest.mark.parametrize` values are the exception: they stand unless the step states the same names under `sweeps:` or `params:`.) |

A field neither the sequence nor the step states is left to the test's own marker. So a bare test with inline markers keeps working inside a sequence until a step takes the field over.

Two things are not defaults for the steps:

- The sequence's `params:` are its **interface**: the names and default values it exposes. A step receives one only by writing `{param: name}`, as a value in its own `params:` or `sweeps:`, or as a limit's `low`, `high`, `nominal` or `characteristic:` (a band's too).
- The sequence's `sweeps:` loop the whole sequence. Every step runs once per row, in file order, then the next row. Every looped name is also a declared param: the param's value is the default, the loop supplies the values.

A sequence may carry a `description:`, and so may each step. `testerkit sequence show <id>` prints them.

A name may be in both a step's `params:` and its `sweeps:`. The sweep overrides the param: the step's vectors record the swept values.

```yaml
# sequences/temp_points.yaml
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    params: {vin: 5}
    sweeps:
      - vin: [3, 7]        # the step runs at vin = 3 and vin = 7
```

A profile's `steps:` entries apply to the steps they name, and, for a run with no sequence, to the tests they name. See [Profiles](../../how-to/execution/profiles.md).

## How steps depend on each other

A sequence runs its steps in file order, and by default each runs whatever happened before. Two keys on a step change that:

- `requires:` names the steps that must have passed (or ran with no verdict: `PASSED` or `DONE`) in this run. A step whose requirement failed, errored, was skipped or never ran is skipped, before its fixtures set up. Selecting one step with `-k`, `-m` or a path also runs what it requires; a required call runs whole.
- `on_fail: stop`, on a step or at the top of the file, ends the run after that step fails, once its retries are used up; a swept step stops at its first failing vector, and its remaining vectors are recorded with no outcome. The steps that had not started are recorded with no outcome ("Never Ran"). The default is `continue`. An operator Stop at a prompt ends the run whatever `on_fail` says. A call step's `on_fail` is covered [below](#a-call-step-sets-only-what-the-callee-declares).

## A call step sets only what the callee declares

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

A **call step** (`sequence: <id>`) runs another sequence file as a group, so one sub-sequence serves every sequence that calls it. The callee's `params:`, `sweeps:` and `roles:` are its interface, and a call step is the only way a caller reaches it. A call step carries `name`, `description`, `requires`, `params`, `sweeps`, `roles` and `on_fail`. Naming a param the callee does not declare is a load error that lists the ones it does. `limits`, `retry`, `prompts`, `mocks`, `characteristics`, `connections`, `marks` and `auto_answers` on a call step are load errors too (`a call step cannot set limits:`): the callee sets its own. To vary one of them per call, the callee declares a param and uses it as `{param: vmax}` in a limit's `low`, `high`, `nominal` or `characteristic:`, and each call passes a value.

The callee's own top-level values sit between the test's code and the callee's steps; the caller's top-level values do not flow in. A call's `params:` are recorded as inputs on the call's group row, and a call is recorded as that group row with the inner steps nested under it as `<call>/<step>`.

**`on_fail` on a call** acts on the call's result, like any step's. Inside the call, only the callee's own steps (and its top-level `on_fail:`) decide: a `stop` ends the call, which returns `FAILED`. The call step then decides what the caller does with it:

| Call step | A call that ended `FAILED` or `ERRORED`... |
|---|---|
| `continue` (the default) | leaves the calling sequence running. |
| `stop` | ends the calling sequence, which returns `FAILED` to its own caller; set `stop` at every level to end the run. |

The calling sequence's top-level `on_fail:` sets the default of its own steps, call steps included, and does not reach into the callee.

**Roles.** A role is a station instrument name (`dmm`). A step's `roles: {dmm: meter_b}` points every request for `dmm` in that step at the station's `meter_b`. That covers a test argument, `instrument("dmm")` and the function-scoped fixtures the test uses. A fixture that outlives one test (session, package, module or class scope) and requests a re-pointed role is a load error: it is set up once and cannot follow one step. A sequence's `roles: [..]` declares the roles it works with. Each must be a role of the station, and a step's or call's targets must be among the declared ones, or the load fails and lists the valid names. A call's `roles: {<callee role>: <caller role>}` moves the callee's instrument by name; the callee's steps keep asking for `dmm`. How-to: [Roles](../../how-to/execution/sequences.md#roles).

**A test path selects into calls.** `pytest --sequence buck tests/test_rail.py::test_at_temp` runs the call that holds a matching step, narrowed to that step, with the call's `params:` and `sweeps:`, and everything the step or the call `requires:`. The call's other steps are recorded as skipped. Selection is per step: a call is skipped only when none of its steps match. A path or `-k` that matches no step selects zero items: pytest exits with code 5 and no run is recorded. How-to: [Run part of a sequence](../../how-to/execution/sequences.md#run-part-of-a-sequence).

A **prompt step** asks the operator; a later test step takes the answer as a param with `{output: <prompt step>}`, which also makes it require that step. With `--auto-confirm` the operator is not asked: each prompt uses a stand-in answer you wrote down in the file (`auto_answer:` on a prompt step; `auto_answers:` on a test step, or at the top of the file as a default for every step). A judged prompt is compared with its `limit:` like a real answer. How-to: [Flow control](../../how-to/execution/sequences.md#flow-control), [Operator prompts](../../how-to/execution/operator-prompts.md).

## What a run records

A step runs under the same outcome rules as any pytest test. See [Outcomes](outcomes.md).

- A step's resolved `params:` and its sweep values are its vector inputs.
- A looped sequence records one step for the sequence, with one vector per pass and the loop values as the vector's inputs.
- Every run records the id of the sequence it ran (`sequence_id`); a bare run has none.
- A step that `-k`, `-m` or a test path left out, or whose `requires:` was not met, is recorded as **skipped**, so a narrowed run still shows the whole sequence. The record's message gives the reason (`not selected (narrowed by ...)` for a narrowed-away step; the requirement and how it ended for an unmet `requires:`). See [Outcomes](outcomes.md#the-message-on-a-record).
- A prompt step records `step_type` `prompt`, its message, as written in the file, as `step_target`, and the operator's answer as an output; with a `limit:` it passes or fails, without one it is DONE. A call records `step_type` `sequence` with the called sequence's id as `step_target`. A swept test step's step row and its vector rows carry the same `step_target`, without the `[variant]` id.
- Steps that `on_fail: stop` kept from starting have no outcome and show as "Never Ran".

## Classes are sequences written in code

A pytest test class is the same idea written in Python: a named, ordered group of tests that run together and roll their outcome up to the class. A class with `testerkit_sweeps` is a sequence with `sweeps:`: the whole class loops, one pass per row.

| In code | In YAML |
|---|---|
| A test class | A sequence file |
| A method of the class | A `steps:` entry |
| `@pytest.mark.testerkit_sweeps` on the class | `sweeps:` at the top of the file |
| `@pytest.mark.testerkit_limits` on a method | `limits:` on a step |

Use a class when the group of checks is part of the test's design and moves with the code. Use a sequence file when an operator or a second product needs to edit, reorder or reuse the list without a code change.

## A bare run is still a run

With no sequence selected, `pytest` collects tests the way pytest always does. The inline markers drive limits and sweeps, and the run data has the same shape; it only has no `sequence_id`. A project starts here and adds a sequence when it needs the config out of Python. The session header prints one line saying the run has no sequence and which ones exist.

## See also

- [How-to → Sequences](../../how-to/execution/sequences.md) — write, run and narrow a sequence
- [Step hierarchy](step-hierarchy.md) — the run, step, vector and measurement levels the steps become
- [Reference → Markers](../../reference/pytest/markers.md) — the code form of every step field
