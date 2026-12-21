# Sequences

A **sequence** is a YAML file that lists the tests a run executes, in order, with the limits, params, sweeps, mocks and retries each one uses. The tests stay plain pytest functions; the file says which ones run and with what. Operators and reviewers change limits and sweeps in the YAML without touching Python.

Each entry in the list is a **step**. The same test can be a step more than once, each time with its own configuration.

For how the layers fit together, read [Concepts → Sequences](../../concepts/execution/sequences.md). Put values that belong to the test itself in its markers, the order and per-product limits in a sequence, and per-scenario overrides of one sequence in a [profile](profiles.md).

The examples assume a project with a [station](../configuration/configuring-stations.md) that has `psu` and `dmm` instrument roles; without one, a test that asks for those fixtures is a load error. [Mock mode](../configuration/mock-mode.md) runs them without hardware.

## Write a sequence

A sequence is `sequences/<id>.yaml`, in the `sequences/` folder at the project root beside `testerkit.yaml`. The file name is the id; do not write an `id:` key. A file in a subfolder of `sequences/` works the same, and the id stays the file name; two files with the same name are a load error. A path in `test:` is relative to the project root, wherever you run `pytest` from.

```yaml
# sequences/buck.yaml
limits:                                   # every step inherits these
  v_rail: {low: 3.2, high: 3.4, unit: V}

steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec

  - name: rail_holds_across_input
    test: tests/test_rail.py::test_rail_holds_across_input
    sweeps:
      - {vin: [3.3, 5.0, 5.5]}

  - name: idle_current
    test: tests/test_rail.py::test_idle_current
    limits:
      i_idle: {low: 0.0, high: 0.1, unit: A}
```

```python
# tests/test_rail.py — no TesterKit markers; the sequence carries the config
def test_rail_within_spec(verify, psu, dmm):
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage())


def test_rail_holds_across_input(verify, psu, dmm, vin: float):
    psu.set_voltage(vin)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage())


def test_idle_current(verify, psu):
    verify("i_idle", psu.measure_current())
```

A step has a `name` and exactly one of `test`, `action`, `prompt` or `sequence`, which say what it does:

| Key | Meaning |
|---|---|
| `name` | The step's name: letters, digits and underscores, starting with a letter or underscore. Unique within the sequence. It is the step's name in the run data and in `-k`. |
| `test` | A test step. The test it runs: `path/to/file.py::function` or `path/to/file.py::TestClass::method` for a test file in your project, or `package.module::function` for a test in an installed package. |
| `action` | An action step: it takes a function the way `test:` does but is not meant to judge. See [`action:`](#action-is-a-step-that-does-not-judge). |
| `prompt` | A prompt step: it asks the operator. It also takes `level: run` (the answer lands on the run record) and `auto_answer:` (the stand-in for CI). See [Operator prompts](operator-prompts.md#ask-in-a-sequence-prompt-steps). |
| `sequence` | A call step: it runs another sequence file as a group. See [Call another sequence](#call-another-sequence). |

A step with none of `test`, `action`, `prompt` and `sequence`, or with more than one, is a load error that names the step.

Two steps can name the same `test:` under different `name:` values, for example one per rail of a board. Each records as its own step.

The rest of a test step's keys are optional and use the same vocabulary as the [pytest markers](../../reference/pytest/markers.md): `limits` ([Limits](#limits)), `sweeps` ([Sweeps](#sweeps)), `mocks` and `retry` ([Mocks and retries](#mocks-and-retries)), `prompts`, and `characteristics` and `connections` (the part characteristics a step reads and the instrument-to-UUT connections it routes). The step adds `params` ([Params](#params)), `roles` ([Roles](#roles)), `description`, `requires`, `on_fail`, `on_error`, `timeout_seconds`, `auto_answers` and `skip` ([Flow control](#flow-control)); `marks` passes extra pytest marks from other plugins to the step ([escape hatches](../../reference/configuration.md#other-pytest-marks)). A call step takes a smaller set of keys; see [Call another sequence](#call-another-sequence). A mistyped key is a load error that names it.

A sequence can carry a `description:` at the top of the file, shown by `testerkit sequence show`. It is not recorded in run data.

`auto_answers` is described under [Answer prompts in CI](operator-prompts.md#answer-prompts-in-ci).

`testerkit validate sequences/buck.yaml` checks the file, imports each step's test to confirm it resolves and has an argument for each of the step's `params:`, and prints a preview line for every step that loops ([`testerkit validate`](../../reference/cli.md#testerkit-validate)):

```text
sequences/buck.yaml OK
  rail_holds_across_input: vin(3) = [3.3, 5.0, 5.5]
  rail_holds_across_input: 3 vectors = vin(3)

1 passed, 0 failed
```

Run it after each edit. [Inspect sequences](#inspect-sequences) lists everything it checks.

## Run it

```bash
pytest --sequence buck                    # run sequences/buck.yaml
```

To make a sequence the project's default, set `default_sequence` in `testerkit.yaml` ([Reference → Configuration](../../reference/configuration.md#selecting-a-sequence)):

```yaml
# testerkit.yaml (under default_sequence:)
default_sequence: buck
```

```bash
pytest                                    # runs default_sequence
pytest --no-sequence                      # ignore default_sequence for this run
```

The session header names the sequence and why it was chosen:

```text
sequence:  buck   (default_sequence)
```

`default_sequence` applies only when you give no test paths on the command line. With no `--sequence` and no default, the run is a bare pytest run and the header prints one line listing the available sequences. TesterKit never picks a lone sequence file for you.

`--sequence` takes an id, not a path. An id that matches no file is a startup error that lists the available ids. `--sequence` with `--no-sequence` is a usage error.

To confirm the run recorded each step under its `name:`, use `testerkit runs` and `testerkit show <run_id>`.

A sequence runs its steps in order in one process, so a run with pytest-xdist workers (`-n 2`) is a usage error. Run with `-n 0`, or run without a sequence.

The [operator UI](../../reference/operator-ui/launch.md), the HTTP API and MCP start a sequence the same way:

- The launch form has an optional Sequence picker and an optional Test Path. With neither, the project's `default_sequence` runs.
- [`POST /api/runs`](../../reference/runtime/api.md#runs) takes an optional `sequence` field and an optional `test_path`.
- [`testerkit_run`](../overview/mcp-integration.md#testerkit_run)(station_definition=..., uut_serial_number=..., project=..., sequence="buck")` starts a run of `sequences/buck.yaml` and returns `{run_id, status}` at once. Its `test_path` input is optional: omit it to run `default_sequence` (or the named sequence), or pass a test path to narrow the run.

### Run part of a sequence

Test paths, `-k` and `-m` narrow a sequence to the steps they match. They filter the sequence; they never add tests it does not list.

```bash
pytest --sequence buck -k idle            # only steps whose name, test class name or test file name matches "idle"
pytest --sequence buck tests/test_rail.py # only steps whose test is in that file
```

The header adds what narrowed the run (`sequence:  buck   (--sequence, narrowed by -k idle)`). pytest reports the steps that did not match as deselected; the run still shows the whole sequence and records each as `skipped`, with the reason (`not selected (narrowed by -k idle)`) as the step's `step_message` ([run data columns](../../reference/data/parquet-schema.md)).

A test path or `-k` also selects into [called sequences](#call-another-sequence): the call that holds a matching step runs, narrowed to that step, with the call's `params:`, `sweeps:` and `requires:`. The run records the called steps that do not match as skipped. A test path that does not exist is a startup error (`file or directory not found`); a path or `-k` that exists but names no step of the sequence deselects every step: pytest exits with code 5 and records no run.

## Limits

`limits:` at the top of the file are the sequence's defaults. A step's `limits:` add to them; a name the step repeats replaces the inherited entry whole.

```yaml
# sequences/buck.yaml
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}

steps:
  - name: tight_rail
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      v_rail: {low: 3.28, high: 3.32, unit: V}   # replaces the sequence's v_rail for this step
  - name: recorded_only
    test: tests/test_rail.py::test_record_rail
    limits:
      v_rail: null                               # removes the inherited limit for this step
```

```python
def test_record_rail(measure, dmm):
    measure("v_rail", dmm.measure_dc_voltage())  # recorded, not judged
```

`name: null` removes an inherited limit. A [`verify`](../../reference/pytest/fixtures.md#verify--function) on a name whose limit `name: null` removed is recorded and not judged, and the step ends `DONE` (clean run, no verdict; see [Outcomes](../../concepts/execution/outcomes.md#done--clean-run-no-verdict)). A `verify` on a measurement nobody gave a limit is decided by the run's phase, see [`verify` with no limit](limits.md#verify-with-no-limit--the-phase-decides). A test that only records the value uses [`measure`](../../reference/pytest/fixtures.md#measure--function), as `test_record_rail` does. Every limit form in [Test limits](limits.md) works here, including `characteristic:` limits read from the part.

A limit's `low`, `high`, `nominal` and `characteristic:` can be a `{param: name}` that reads a [sequence param](#sequence-params). A `{param: ...}` anywhere else under `limits:` is a load error.

```yaml
# sequences/buck.yaml
params:
  vmin: 3.0
  vmax: 3.4
  channel: rail_3v3

limits:
  v_rail: {low: {param: vmin}, high: {param: vmax}, unit: V}
  v_aux: {characteristic: {param: channel}, tolerance_pct: 2}
```

A value that is not a number where a bound needs one is a load error that names the limit.

A step's `prompts:` (the limits and stand-ins for prompts a test asks for) merges by name the same way; see [Operator prompts](operator-prompts.md).

## Params

A test argument that is not a fixture takes its value from the step's `params:`:

```python
def test_rail(verify, psu, dmm, vin: float = 5.0, load: float = 0.0, temp: float = 25.0):
    ...
```

```yaml
# sequences/buck.yaml (under steps:)
  - name: rail_light_load
    test: tests/test_rail.py::test_rail
    params: {vin: 3.3, load: 0.1}
```

- A name the test has no argument for is a load error listing the arguments it does have.
- If the test gives the argument a default, the value must be the same kind (number, string, boolean); a mismatch is a load error naming both.
- The run records the values as the step's inputs.
- A name can be in both a step's `params:` and its `sweeps:` ([Sweeps](#sweeps)): the step runs at the sweep's values and records them as its inputs.

[`@pytest.mark.testerkit_params(vin=3.3)`](../../reference/pytest/markers.md#testerkit_params) on the test gives the same constants from code, including an argument that has no default; a step's `params:` win over it.

Before any step runs, every argument of every step's test must have a value, a default or a fixture. One that has none is a load error naming the file, the step and the argument.

### Sequence params

`params:` at the top of the file declares the sequence's inputs: the names, with their defaults, that a step, a calling sequence or a [profile](profiles.md) can set. A step uses one with `{param: name}`:

```yaml
# sequences/buck.yaml
params:
  vin_max: 5.5

steps:
  - name: rail_high_line
    test: tests/test_rail.py::test_rail
    params: {vin: {param: vin_max}}
```

A sequence param is not handed to every test by name; only a step that writes `{param: name}` receives it. A `{param: name}` for a name the sequence does not declare is a load error that lists the declared names. A declared param no step uses is a warning. [`testerkit sequence list`](../../reference/cli.md#testerkit-sequence-list) shows each sequence with its params and defaults, for example `buck(vin_max=5.5)`.

## Sweeps

A step's `sweeps:` is a list of layers, the same shape as [`@pytest.mark.testerkit_sweeps`](../../reference/pytest/markers.md#testerkit_sweeps). The step runs once per vector.

```yaml
# sequences/buck.yaml
    sweeps:
      - {temp: [25, 85]}                      # outer layer
      - {vin: [3.3, 5.0, 5.5]}                # inner layer
```

- Keys in one layer step together and must be the same length.
- Separate layers multiply; the first layer is the outermost loop.
- A key in two layers of one step is a load error.
- Every sweep key must be an argument of the test, unless the test takes the [`vectors` fixture](vector-expansion.md); then one test run walks all the vectors. A key the test does not take is a load error.

See [Test vectors and sweeps](vector-expansion.md) for the full semantics.

### Parametrized tests

A `@pytest.mark.parametrize` on the step's test applies: its values become the step's sweep layers, so the step runs once per value.

```python
class TestRails:
    @pytest.mark.parametrize("vin", [3.3, 5.0])
    def test_rail(self, verify, dmm, vin): ...
```

```yaml
# sequences/buck.yaml (under steps:)
  - name: rail                          # runs at vin 3.3 and 5.0, from the test's parametrize
    test: tests/test_rail.py::TestRails::test_rail
  - name: rail_wide                     # the step states vin, so its list replaces the test's
    test: tests/test_rail.py::TestRails::test_rail
    sweeps:
      - {vin: [3.0, 3.3, 5.0, 5.5]}
```

A step that states any of a parametrize's names under `sweeps:` or `params:` replaces that whole parametrize, including its other names. A `pytest.param` with an id or marks, `ids=` and `indirect=` do not work in a step: each is a load error that says to put the values under the step's `sweeps:` instead.

### Generators

Instead of a list, a sweep dimension can be a sweep generator with named arguments:

```yaml
# sequences/buck.yaml
    sweeps:
      - {vin: {linear: {start: 3.0, stop: 5.0, step: 0.5}}}      # 3.0, 3.5, ... 5.0
      - {load: {linear: {start: 0, stop: 1, count: 5}}}          # 0, 0.25, ... 1
      - {freq: {logarithmic: {start: 10, stop: 10000, count: 4}}}  # 10, 100, 1000, 10000
      - {cycle: {repeat: {value: 1, count: 3}}}                  # 1, 1, 1
```

| Generator | Arguments | Result |
|---|---|---|
| `linear` | `start`, `stop`, and one of `step` or `count` | Evenly spaced; both ends included; goes down when `stop` is below `start` |
| `logarithmic` | `start`, `stop`, `count` | Log-spaced real values (not exponents); both greater than 0; both ends included |
| `repeat` | `value`, `count` | `value` repeated `count` times |

A `linear` step that does not land on `stop` is a load error that suggests a step or count that does. The generators are `linear`, `logarithmic` and `repeat`. The old names `linspace`, `arange`, `logspace`, `geomspace` and `range`, and a range string such as `"3:5"`, are a load error that names the matching generator form. Any other name is a load error that lists the three.

An argument can be a `{param: name}`, and a whole sweep dimension can be one: `{vin: {param: vin_list}}`.

### Looping the whole sequence

`sweeps:` at the top of the file loops the **whole sequence**: every step runs once per row, in file order, then the next row.

```yaml
# sequences/buck.yaml
params:
  temp: 25                                  # the loop key must be declared

sweeps:
  - {temp: [25, 85]}

steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    params: {temp: {param: temp}}           # the loop value reaches a test only this way
```

A loop key must be declared under `params:`. A loop value reaches a test only through `{param: name}`. The loop appears in the run data as a sequence-level step ([step hierarchy](../../concepts/execution/step-hierarchy.md)) with one vector per row, and each step records the row's values as inputs.

## Roles

A test that asks for the `psu` fixture gets the station's `psu` instrument ([per-role fixtures](../../reference/pytest/fixtures.md#per-role-auto-fixtures); roles are defined in the [station](../configuration/configuring-stations.md)). `roles:` points a name the test uses at a different instrument role of the station:

```yaml
# sequences/buck.yaml (under steps:)
  - name: aux_rail
    test: tests/test_rail.py::test_rail
    roles: {psu: psu_aux}                   # this step's `psu` is the station's `psu_aux`
```

The target must be a role of the active station; one that is not is a load error listing the station's roles. The test, or a fixture it uses, must take the name as an argument or pass it to [`instrument("psu")`](../../reference/pytest/fixtures.md#instrument--function).

The re-point covers every request for the role in that step: the test's arguments, `instrument("psu")`, and function-scoped fixtures that take `psu`. A fixture that opens once for the whole run (scope wider than function: session, package, module or class), such as a session-scoped power-up fixture, cannot take a re-pointed role; that is a load error that names the fixture.

A sequence can declare the roles it works with:

```yaml
# sequences/buck.yaml
roles: [psu, dmm, psu_aux]

steps:
  - name: aux_rail
    test: tests/test_rail.py::test_rail
    roles: {psu: psu_aux}
```

With `roles:` at the top, every declared role must be a role of the active station, and a step's `roles:` targets must be among the declared roles; either mismatch is a load error that lists the valid names.

## Mocks and retries

`mocks:` and `retry:` take the same shapes as the markers; see [Mock mode](../configuration/mock-mode.md) and [`testerkit_retry`](../../reference/pytest/markers.md#testerkit_retry).

```yaml
# sequences/buck.yaml (under steps:)
  - name: ovp_path
    test: tests/test_rail.py::test_ovp_path
    mocks:
      - {target: dmm.measure_dc_voltage, return_value: 4.5}
  - name: intermittent_glitch
    test: tests/test_rail.py::test_intermittent_glitch
    retry: {max_retries: 2, delay: 0.05}
```

A step that states `sweeps`, `mocks`, `retry`, `characteristics` or `connections` uses its own value and ignores the test's own marker for that field. A step that does not state the field leaves the test's marker in force. At the top of the file, `mocks`, `retry`, `marks`, `on_fail`, `on_error` and `timeout_seconds` ([Flow control](#on_fail-and-on_error-stop-the-run)) act as defaults for the steps, and `limits`, `prompts` and `auto_answers` ([Answer prompts without an operator](#answer-prompts-without-an-operator)) merge by name as described in [Limits](#limits) (`sweeps` there loop the whole sequence; `characteristics` and `connections` are step keys only).

## Flow control

By default every step runs, in file order, whatever the steps before it did. `skip:`, `requires:`, `on_fail:` and `on_error:` change that, and `timeout_seconds:` ends a step that runs too long.

### `skip:` leaves a step out

```yaml
# sequences/buck.yaml
steps:
  - name: load_step
    test: tests/test_rail.py::test_load_step
    skip: "no electronic load on this bench yet"
```

`skip: true` or `skip: "<reason>"` leaves the step out of every run of the sequence. pytest reports it as skipped, no fixture of its own sets up, and the run records it as SKIPPED with `skipped by sequence buck: no electronic load on this bench yet` as its `step_message`. A [profile](profiles.md#step-overrides) can run it again with `skip: false`. A step that another step [`requires:`](#requires-skips-a-step-whose-prerequisite-did-not-pass) is skipped when it is: the run records the requiring step as SKIPPED with `requires '<step>', which was skipped`, and `testerkit validate` lists those steps. Call steps and prompt steps take `skip:` too; a skipped call skips every step in it, even one that states `skip: false`.

### `requires:` skips a step whose prerequisite did not pass

```yaml
# sequences/buck.yaml
steps:
  - name: connect_uut
    prompt: "Connect the UUT to the bench, then press Continue."
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    requires: [connect_uut]
  - name: idle_current
    test: tests/test_rail.py::TestIdle::test_idle_current
    requires: [rail_within_spec]
```

`requires:` lists step names from the same sequence. A step runs only when each step it requires passed in this run (its [outcome](../../concepts/execution/outcomes.md) is PASSED or DONE after retries). When one did not pass, the step is **skipped**, with a reason that names the requirement (`step 'idle_current' requires 'rail_within_spec', which failed`). A requirement that errored, was skipped or did not run also skips the step, so a chain of steps stops at its first failure. The run records the skipped step as SKIPPED, and no fixture of its own sets up, so an autouse fixture that powers the UUT does not run for it. `pytest -rs` shows the reason, and the run stores it as the step's `step_message`.

- A name that is not a step, a step further down the file, and a cycle are each a load error that names the step.
- Selecting a step with `-k`, `-m`, a node id or a test path also runs everything it requires, and everything those steps require, in file order. `pytest --sequence buck -k idle_current` runs `connect_uut` and `rail_within_spec` first. A required call step runs whole, with every step inside it.
- `requires:` counts the passes of this run only; it never reads an earlier run.
- A step inside a [called sequence](#call-another-sequence) can require only the steps of that sequence. To wait for a whole call, require the call step's name: the call must pass in every one of its steps.

### `on_fail:` and `on_error:` stop the run

A step ends in one of two bad ways, and each has its own setting:

| Setting | Acts when the step | Default |
|---|---|---|
| `on_fail` | **failed**: a measurement missed its limit, or the test raised `AssertionError` (a plain `assert`) | `continue` |
| `on_error` | **errored**: no verdict was possible. The test raised any other exception, a fixture raised, a reading came back empty (`verify("vout", None, limit=...)`), or the step ran out of [time](#timeout_seconds-ends-a-step-that-runs-too-long) | `stop` |

`continue` carries on with the next step. `stop` ends the sequence.

> **Existing sequences now stop on an error.** Before `on_error` existed, a step that errored never stopped the run unless it said `on_fail: stop`, and an empty reading never stopped it at all. Now every step stops the run when it errors. To keep the old behaviour, write `on_error: continue` at the top of the file (or in the profile).

Set either on a step, at the top of the file for every step, or at the top of a [profile](profiles.md); a step's own value wins.

```yaml
# sequences/buck.yaml
on_fail: continue                       # the default; shown for clarity
on_error: stop                          # the default; shown for clarity

steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    on_fail: stop                       # nothing after this step starts if it fails
  - name: soak
    test: tests/test_rail.py::test_soak
    on_error: continue                  # a crash here does not end the run
```

`stop` acts after the step's retries are used up. It behaves like `pytest -x`: the step stops at its first vector that calls for a stop (a swept step's remaining vectors do not run), its teardown runs, and the run records the steps that had not started as not started, so it still shows the whole sequence. They show as "Never Ran" in the operator UI ([Work that did not run](../../concepts/execution/outcomes.md#work-that-did-not-run)). A call step with its own `sweeps:` ([Call another sequence](#call-another-sequence)) that says `stop` stops at the first row whose call fails or errors; the run records its remaining rows as not started. pytest exits with a failure and the run's outcome is FAILED or ERRORED. The run's message names the setting: ``run stopped after `rail_within_spec` failed (on_fail: stop)`` or ``run stopped after `soak` errored (on_error: stop)``. A skipped step does not stop the run, and neither does an expected failure (an `xfail` mark or `pytest.xfail()`, including one whose fixture raises); in `setup:` it skips nothing either. An `xfail` that pytest itself counts as a failure (a `raises=` that does not match, a strict one that passed) is a failure here too.

Both apply to every kind of step, including prompt steps and call steps. Each key answers for what it covers: a step that both failed and errored (a missed limit, then a teardown that breaks) stops the run if either `on_fail` or `on_error` says `stop`. What is recorded for the step does not change. A call step is a step: it failed if the final attempts of the steps it ran, cleanup included, hold a failure that was not expected, and it errored if they hold an error. It stops its caller if the key for either says `stop`: a failed call uses `on_fail`, an errored call uses `on_error`, and a call that did both uses both. A failure that a retry cured, and an expected failure (`xfail`), do not count. When a step inside a call stops, the stop ends the call, and the call step's own settings decide what the calling sequence does; see [Call another sequence](#call-another-sequence). An operator Stop, cancel or timeout at a prompt ends the run whatever these say, and a step with `retry:` is not retried after it.

Plain `pytest` without a sequence is unchanged: a failed or errored test never stops the session unless you pass `-x`.

### `timeout_seconds:` ends a step that runs too long

```yaml
# sequences/buck.yaml
timeout_seconds: 120                    # the default for every test and action step

steps:
  - name: soak
    test: tests/test_rail.py::test_soak
    timeout_seconds: 3600               # this step may run an hour
  - name: ripple
    test: tests/test_rail.py::test_ripple
    on_error: continue                  # carry on when it times out
```

`timeout_seconds` is a positive number of seconds. Set it on a `test:` or `action:` step, at the top of the file or of a [profile](profiles.md), or in a profile's `steps:` entry. With none set, a step has no limit. A step's own value wins, then the profile's top level, then the sequence's. A call step and a prompt step refuse it: a call would read as a limit on the whole called sequence, so set it on the steps inside the called sequence or at its top, and a prompt has its own `timeout_seconds` inside `prompt:`. `timeout:` and `marks: [{timeout: ...}]` are load errors that name `timeout_seconds`.

Running out of time is an **error**: the step is ERRORED with a message naming the step and the limit (``step 'soak' ran past its limit of 3600 s (`timeout_seconds`)``), and `on_error` decides whether the run goes on. A cleanup step can time out, and the next cleanup step still runs.

The clock covers the body of one attempt at one sweep value:

- It starts when the test body starts. Reserving the step's instruments, fixture setup and fixture teardown are outside it.
- Each retry and each value of a sweep starts it again.
- It stops while a prompt waits for a person and resumes with the time it had left.
- A test is interrupted once. Its own `finally:` blocks and `with` exits then run to their end, with no second limit, so a ramp-down in a `finally:` is never cut short. Cleanup that must have a limit belongs in a `cleanup:` step with its own `timeout_seconds`. A test that catches the timeout and carries on runs until it ends and still ends ERRORED with the timeout message.
- An operator Stop or Ctrl-C ends the step as it always does, on every platform, and the clock never replaces it. While `cleanup:` runs, a Stop does not interrupt the cleanup step, so the step keeps its own limit.

TesterKit enforces the limit itself, with no plugin to install. On Linux and macOS in the main thread it interrupts the test wherever it is, including inside `time.sleep()` or a blocking read. Elsewhere (Windows, or pytest running in a thread) it raises the exception in the test's thread, which takes effect the next time that thread runs Python code. In both cases a call stuck inside a vendor library that never returns to Python stops only when it returns, and a test that sets its own `SIGALRM` timer replaces TesterKit's.

A driver that you wrote and that the clock interrupts between sending a command and reading its reply may hand that reply to the *next* call. If your driver keeps one connection open, read or reset it in the driver's `close`/`reset` path, or give the step a limit with room to spare.

### Answer prompts without an operator

`--auto-confirm` runs prompt steps and prompts a test asks for without a person. It presses Continue on a confirm, and every other prompt uses a stand-in answer that you write in the file: `auto_answer:` on a prompt step, `auto_answers:` on a test step. `auto_answers:` at the top of the file is a default for every step, prompt steps included (the key is the prompt step's name). With the switch on, a prompt step other than a confirm that has no stand-in is a load error before any step runs. See [Answer prompts in CI](operator-prompts.md#answer-prompts-in-ci).

```bash
pytest --sequence buck --auto-confirm
```

## Call another sequence

A step with `sequence: <id>` runs another sequence file from the same `sequences/` folder as one group. Use it when the same list of steps belongs in several places, or an operator should edit one sub-sequence for every product that calls it.

```yaml
# sequences/flow.yaml
steps:
  - name: connect_uut
    prompt: "Connect the UUT to the bench, then press Continue."
  - name: rail_checks
    sequence: rail
    requires: [connect_uut]
```

`rail_checks` runs every step of `sequences/rail.yaml`, in the called sequence's order. In the run data the call is a group ([step hierarchy](../../concepts/execution/step-hierarchy.md)): its row has `step_type` `sequence` and the called sequence's id as `step_target`, and each inner step's `step_path` is `rail_checks/<step name>`.

The call step can pass values in and loop the called sequence:

```yaml
# sequences/buck.yaml (under steps:)
  - name: rail_checks
    sequence: rail
    params: {vin_max: 5.0}              # a param the called sequence declares
    sweeps:
      - {temp: [25, 85]}                # the called sequence runs once per row
    on_fail: continue                   # carry on when this call fails (`stop` ends this sequence)
    on_error: continue                  # carry on when this call errors (the default, `stop`, ends it)
    roles: {meter: dmm_b}               # the called sequence's `meter` is this sequence's `dmm_b`
```

- `params:` and `sweeps:` keys must be params the called sequence declares under its own `params:`; any other name is a load error that lists the called sequence's.
- A call step carries only `name`, `description`, `on_fail`, `on_error`, `requires`, `skip`, `params`, `sweeps` and `roles`. The called sequence sets its own limits, retries, prompts, mocks and the rest. `limits`, `retry`, `prompts`, `mocks`, `characteristics`, `connections`, `marks` and `auto_answers` on a call step are a load error: ``a call step cannot set `limits:` ``, with the fix to set it in the called sequence or pass a value through its `params:`.
- The run records the call's `params:` as inputs on the call's group row.
- Order, lowest first: the test's own code, the called sequence's top-level defaults, the step inside the called sequence. The calling sequence's own top-level `limits`, `mocks` and so on do not flow into the called sequence, and a calling sequence cannot address a step inside the called sequence. To vary the called sequence's limits per call, declare params in the called sequence and use them as [`{param: name}` in its limits](#limits).
- `roles:` on a call maps the called sequence's role names to the calling sequence's: `roles: {meter: dmm_b}` makes every `meter` in the called sequence the calling sequence's `dmm_b`. When the called sequence declares `roles:`, the call can map only those names; when the calling sequence declares `roles:`, each target must be one of them. Either mismatch is a load error that lists the valid names.
- Step names need to be unique only within one sequence file. `requires:` inside the called sequence names the called sequence's own steps.
- A called sequence can have its own `sweeps:` and can call a further sequence. A sequence that calls itself, directly or through others, is a load error that names the chain (`a -> b -> a`).
- Each level decides from its own steps' results. A step inside the called sequence takes its `on_fail` and its `on_error` from, in order: its own value, the [profile](profiles.md)'s top-level value, the called sequence's top-level value, then the default (`continue` for `on_fail`, `stop` for `on_error`). A `stop` inside the called sequence ends the called sequence (every remaining row of its `sweeps:` too), which then reads `FAILED` (`ERRORED` if the stopping step errored). The call step is a step whose result is the called sequence's result, and it follows that result: a failed call uses its `on_fail:`, an errored call its `on_error:`, and a call whose steps both failed and errored uses both. `stop` ends the calling sequence, `continue` carries on, so `on_error: continue` on a call step contains an error inside it. The call step takes its defaults like the calling sequence's other steps: the [profile](profiles.md)'s top-level value, then the calling sequence's top-level value, then the default.
- The calling sequence's top-level `on_fail:` and `on_error:` apply to its own steps, call steps included, and never reach inside the called sequence. Because `on_error` defaults to `stop` at every level, an error inside nested calls ends the run level by level. To stop the whole run when a nested call fails, set `on_fail: stop` on the call step at every level; each failed call then stops the sequence that contains it, up to the run. `propagate` is not a value: `on_fail: propagate` is a load error that names `continue` and `stop`.

### Hand a prompt's answer to a step

A test step takes an earlier prompt step's answer as a param with `{output: step_name}`, as a whole value of its `params:`; it implies `requires:` on that step, so the step is skipped when the prompt did not answer. See [Hand an answer to a test](operator-prompts.md#hand-an-answer-to-a-test).

## Set up and clean up

A sequence has three lists of steps: `setup:` runs first, `steps:` next, `cleanup:` last. Each holds steps of any kind (`test:`, `action:`, `sequence:`, `prompt:`), and a step name is unique across the three.

```yaml
# sequences/buck.yaml
setup:
  - {name: power_on, action: tests/test_bench.py::power_on}

steps:
  - {name: rail, test: tests/test_rail.py::test_rail}

cleanup:
  - {name: power_off, action: tests/test_bench.py::power_off}
```

Setup and cleanup steps are recorded like any step, with an outcome, and count in the run's outcome. One rule covers `cleanup:`: **every cleanup step is attempted, whatever the others did and whether or not its setup step ran.**

- **A failed setup step** skips the setup steps after it and every step in `steps:`. They are recorded as SKIPPED with the reason, and `cleanup:` still runs. A setup step that **errors** does the same, whatever its `on_error` says: the steps after it are skipped and `cleanup:` runs. A step inside a sequence called from `setup:` decides by its own `on_fail` and `on_error`, as in any call; if it fails or errors, the caller's `steps:` are skipped all the same.
- **A failing cleanup step** does not stop the next one. Its outcome counts: a cleanup step that breaks makes the run ERRORED.
- **Every way a run stops** runs `cleanup:` first: `on_fail: stop`, `on_error: stop`, `pytest -x` and `--maxfail`, an operator Stop at a prompt, Ctrl-C and SIGTERM. The steps in `steps:` that had not started are recorded as not started. The run's outcome is TERMINATED after an operator stop or signal, and the steps' own outcomes otherwise.
- **A second stop** (the same Ctrl-C or SIGTERM again) skips the cleanup steps that are left, and the run is ABORTED. A first stop that comes while `cleanup:` is already running lets it finish. A Ctrl-C followed by a SIGTERM is one stop, because a terminal Ctrl-C reaches a multi-site run as both.
- **A stop at a prompt in `cleanup:`** ends that prompt; the next cleanup step runs.
- **A stop before the first step starts** (for instance while the instruments connect) runs no cleanup: nothing has been set up.
- **Every instrument the run uses, cleanup included, is connected before the first step and stays connected until `cleanup:` ends**, so a cleanup step can switch an output off after a failure.

A cleanup step has no key that ties it to a setup step: it runs even when the setup step that matches it never ran. To run steps only together, put the pair in a sequence of its own and call it ([Call another sequence](#call-another-sequence)).

Some things are refused when the file loads, before any step runs:

- `on_fail: stop` or `on_error: stop` on a cleanup step. Every cleanup step runs, so one cannot stop the others.
- `requires:` on a cleanup step, and `{output: ...}` in its `params:` (it implies `requires:`).
- Two steps with one name anywhere in the three lists.

A step in `steps:` may `requires:` a setup step. It cannot require a cleanup step, which comes later.

### Setup and cleanup in calls, sweeps and narrowed runs

- **A called sequence** has its own `setup:` and `cleanup:`. A stop inside it runs its cleanup, then the caller's. A called sequence that never started runs none.
- **A swept sequence** runs `setup:` and `cleanup:` on every pass of its `sweeps:`; a call with `sweeps:` runs the callee's on every row.
- **Running part of a sequence** (`-k`, a node id or a test path) still runs the setup and cleanup steps of the sequences around the steps it selects.
- **A profile's `steps:`** overrides a setup or cleanup step by its name, like any step. An entry for a cleanup step cannot say `on_fail: stop`, `on_error: stop` or `requires:`.
- **An [inline sequence](#run-a-sequence-that-is-not-saved)** may have both lists. The refusals for `marks:` and for Python text in `callable:` cover them too.

`pytest` fixtures keep working in a sequence. Use a fixture for what one test or class needs ([Set up and clean up in a test](writing-tests.md#set-up-and-clean-up)); use `setup:` and `cleanup:` for what the whole sequence needs and the run should record.

### `action:` is a step that does not judge

```yaml
# sequences/buck.yaml
setup:
  - {name: power_on, action: tests/test_bench.py::power_on, params: {volts: 5.0}}
```

`action:` takes a function the way `test:` does. It is for code that does something (powers the UUT, closes a relay, waits for a temperature) and is not meant to judge. It is allowed in `setup:`, `steps:` and `cleanup:`.

An action runs exactly like a test step and takes the same keys, except `limits:`. Retries, sweeps, mocks, roles, `skip:` and a profile's `steps:` entries work the same. It inherits the sequence's `limits:`. Its row has `step_type` `action`. Its outcome is DONE when nothing was judged, as for any step.

If the code judges anyway (it takes `verify`, or a plain `assert` runs), the verdict counts: the step is PASSED or FAILED, and a warning says to use `test:`. When the function takes `verify`, the warning comes at `testerkit validate` and at the start of the run; otherwise it comes when the code judges. Each step warns once. `limits:` on an action is a load error that says to use `test:`.

## Run a sequence that is not saved

`POST /api/runs` and the MCP `testerkit_run` tool take an `inline_sequence`: the body of a sequence file without an id, validated against the sequence schema and run in place of a saved sequence. It cannot be combined with `sequence` or `no_sequence`, or with a profile that names a `sequence:`. Nothing is written to `sequences/`; the run records the body as an `inline` section of its config manifest and runs as `sequence_id` `inline`. The project needs no station, part or fixture files. A call step is refused (a call resolves its sequence beside the calling file, and an inline sequence has none): write the called steps into the inline body. `marks:` (at the top level or on any step) is refused with a 422: marks are not accepted in inline bodies for now, so use a sequence file. A `callable:` limit may name a function (`my_limits.vout`); Python text in it is refused with a 422, because a launch can name code that is already on the machine but cannot contain code. A `mocks:` entry in the body is allowed, and the run is stamped `development` when a production-class phase was requested (reason `inline mocks` in the manifest's phase reasons). See [MCP integration](../overview/mcp-integration.md#testerkit_run).

## Fixtures

A step whose `test:` is a file path sees the fixtures defined in that test file, in its test class when the step names a class method, and in the `conftest.py` files from the project root down to the file's folder. A step whose `test:` is `package.module::function` sees the module's own fixtures, the project's root `conftest.py` and plugins.

## Inspect sequences

```bash
testerkit sequence list                   # every sequence with its params, e.g. buck(vin_max=5.5)
testerkit sequence show buck              # the sequence as written
testerkit validate sequences/buck.yaml    # check the file; prints the vector preview
```

A sequence with no params lists as `name()`. `sequence show` prints a step's `description:`. The [MCP tools](../overview/mcp-integration.md) list, get and save sequences like any other definition (`sequence` type). The commands are in the [CLI reference](../../reference/cli.md#testerkit-sequence-group).

### What `testerkit validate` checks

A step's preview has one line per loop level, outermost first (the sequence's own `sweeps:`, then the step's). Keys that step together share a level and show in parentheses, `(vin, load)(4)`. A level written as a sweep generator shows the definition, then the values it expands to, with a long list shortened to its first three and last two values. The last line is the total, the levels joined by `×`:

```text
  rail: vin(31) = {linear: {start: 3.0, stop: 6.0, step: 0.1}} = [3.0, 3.1, 3.2, ..., 5.9, 6.0]
  rail: load(2) = [0.1, 0.5]
  rail: 62 vectors = vin(31) × load(2)
```

`testerkit validate` checks prompt steps and call steps too: a prompt step's message placeholders and stand-in, and a call's `params:` and `sweeps:` against the called sequence. A swept prompt step or call step gets a preview line like any other. It also reports a `requires:` that names no step, and a `roles:` target that is not a role of the station a run would use. That station is the one `pytest` would choose ([how one station is chosen](../../concepts/configuration/stations.md#how-one-station-is-chosen)); when nothing chooses one, it checks every station a run could select. When the project has a `default_profile`, `validate` applies that [profile](profiles.md)'s `roles:` mapping first, as a run does. It does not check a `sweeps:` key or a fixture against the test's arguments, or whether the test uses a re-pointed role; `pytest` reports those as load errors before any step runs. `testerkit validate` with no path also reports a `default_sequence` in `testerkit.yaml` that names no sequence file.

## Errors you can expect

A mistake in the sequence file, or in how it meets the tests, is a load error that names the file, the field and the fix; no step runs. The common ones:

| Mistake | Message points to |
|---|---|
| `aliases:`, `runner:`, `gate:`, `confirm:` or `expect:` on a step, or `id:` on a step | the key to write instead: `name:`, `roles:`, `marks:`, a `prompt:` step, or a prompt's `limit:` |
| `id:` at the top of the file | delete the line; the file name is the id |
| A step with none or more than one of `test:`, `action:`, `prompt:`, `sequence:` | the step's name |
| `limits:` on an `action:` step | use `test:` for a step with limits |
| `on_fail: stop`, `on_error: stop`, `requires:` or `{output: ...}` on a cleanup step | every cleanup step runs: remove the key |
| Two steps with one `name:`, also across `setup:`, `steps:` and `cleanup:` | give each a different `name:` |
| A `test:` that does not resolve | the accepted `path.py::function` and `package.module::function` forms |
| `marks: [{skip: ...}]` | the `skip:` key |
| `{param: x}` with no declared `x` | the declared names |
| `{param: x}` in a limit field other than `low`, `high`, `nominal` and `characteristic` | where `{param:}` works in a limit |
| A prompt `limit:` that cannot judge the answer (any limit on a confirm prompt, or a text or choice prompt's limit without a text `nominal`) | the prompt's type and the limit it takes |
| A test argument with no value, default or fixture | the file, step and argument |
| A `params:` or sweep name the test has no argument for | the test's arguments |
| A sweep generator other than `linear`, `logarithmic` or `repeat`, or a range string | the generator form to write (or the three generators) |
| A `roles:` target that is not a role of the active station | the station's roles |
| A fixture wider than function scope that takes a re-pointed role | the fixture to make function-scoped |
| `requires:` naming no step | the step and the steps you can name |
| `requires:` naming a later step, or forming a cycle | the move to make, or the cycle (`a -> b -> a`) |
| `{output: x}` anywhere but a whole value of a test step's `params:` | where `{output:}` works |
| A stand-in (`auto_answer`, `auto_answers`) that names no prompt, is not a number for a number prompt, or is not one of the `choices` | the step and the accepted values |
| A `sequence:` that names no file, or sequences that call each other | the sequences beside it; the call chain |
| `limits:`, `retry:`, `prompts:`, `mocks:`, `characteristics:`, `connections:`, `marks:` or `auto_answers:` on a call step | ``a call step cannot set `<key>:` ``; set it in the called sequence |
| A call's `roles:` naming a role the called sequence does not declare, or a target the calling sequence does not declare | the declared roles |

## Where next

- [Concepts → Sequences](../../concepts/execution/sequences.md) — how a step's configuration is layered
- [Profiles](profiles.md) — change a sequence for one scenario: params, roles and step overrides
- [Operator prompts](operator-prompts.md) — prompt steps, stand-in answers for CI
- [Test limits](limits.md) — every limit form a step's `limits:` accepts
- [Test vectors and sweeps](vector-expansion.md) — layers, pairing and the `vectors` fixture
- [Reference → Configuration](../../reference/configuration.md#sequence--sequencesidyaml) — the sequence file's keys
- [Reference → CLI](../../reference/cli.md#testerkit-sequence-group) — `sequence list`, `sequence show` and `validate`
