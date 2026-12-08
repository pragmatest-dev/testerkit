# Sequences

A **sequence** is a YAML file that lists the tests a run executes, in order, with the limits, params, sweeps, mocks and retries each one uses. The tests stay plain pytest functions; the file says which ones run and with what. Operators and reviewers change limits and sweeps in the YAML without touching Python.

Each entry in the list is a **step**. The same test can be a step more than once, each time with its own configuration.

For how the layers fit together, read [Concepts → Sequences](../../concepts/execution/sequences.md).

## Write a sequence

A sequence is `sequences/<id>.yaml`. The file name is the id; do not write an `id:` key.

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
# tests/test_rail.py — no TesterKit decorators; the sequence carries the config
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

A step has a `name` and exactly one of `test`, `prompt` or `sequence`, which say what it does:

| Key | Meaning |
|---|---|
| `name` | The step's name: letters, digits and underscores, starting with a letter or underscore. Unique within the sequence. It is the step's name in the run data and in `-k`. |
| `test` | A test step. The test it runs: `path/to/file.py::function` or `path/to/file.py::TestClass::method` for a test file in your project, or `package.module::function` for a test in an installed package. |
| `prompt` | A prompt step: it asks the operator. It also takes `level: run` (the answer lands on the run record) and `auto_answer:` (the stand-in for CI). See [Operator prompts](operator-prompts.md#ask-in-a-sequence-prompt-steps). |
| `sequence` | A call step: it runs another sequence file as a group. See [Call another sequence](#call-another-sequence). |

A step with none of `test`, `prompt` and `sequence`, or with more than one, is a load error that names the step.

Two steps can name the same `test:` under different `name:` values, for example one per rail of a board. Each records as its own step.

The rest of a test step's keys are optional and use the same vocabulary as the [pytest markers](../../reference/pytest/markers.md): `limits`, `sweeps`, `mocks`, `retry`, `prompts`, `characteristics`, `connections`. The step adds `params`, `roles`, `description`, `requires`, `on_fail`, `auto_answers` and `skip`; `marks` is the [escape hatch](../../reference/configuration.md#escape-hatches) for plugin marks. A call step takes a smaller set of keys; see [Call another sequence](#call-another-sequence). A mistyped key is a load error that names it.

A sequence can carry a `description:` at the top of the file, shown by `testerkit sequence show`. It is not recorded in run data.

`requires` and `on_fail` are described under [Flow control](#flow-control), and `auto_answers` under [Answer prompts in CI](operator-prompts.md#answer-prompts-in-ci).

`testerkit validate sequences/buck.yaml` checks the file, imports each step's test to confirm it resolves and has an argument for each of the step's `params:`, and prints a preview line for every step that loops:

```text
sequences/buck.yaml OK
  rail_holds_across_input: vin(3) = [3.3, 5.0, 5.5]
  rail_holds_across_input: 3 vectors = vin(3)

1 passed, 0 failed
```

A step's preview has one line per loop level, outermost first (the sequence's own `sweeps:`, then the step's). Keys that step together share a level and show in parentheses, `(vin, load)(4)`. A level written as a generator shows the definition, then the values it expands to, with a long list shortened to its first three and last two values. The last line is the total, the levels joined by `×`:

```text
  rail: vin(31) = {linear: {start: 3.0, stop: 6.0, step: 0.1}} = [3.0, 3.1, 3.2, ..., 5.9, 6.0]
  rail: load(2) = [0.1, 0.5]
  rail: 62 vectors = vin(31) × load(2)
```

It checks prompt steps and call steps too: a prompt step's message placeholders and stand-in, and a call's `params:` and `sweeps:` against the called sequence. A swept prompt step or call step gets a preview line like any other. It also reports a `requires:` that names no step, and a `roles:` target that is not a role of the station a run would use. That station is the one `pytest` would choose ([how one station is chosen](../../concepts/configuration/stations.md#how-one-station-is-chosen)). When nothing chooses one, every station a run could select is checked. When the project has a `default_profile`, its `roles:` mapping is applied first, as a run applies it. It does not check a `sweeps:` key or a fixture against the test's arguments, or whether the test uses a re-pointed role; `pytest` reports those as load errors before any step runs. `testerkit validate` with no path also reports a `default_sequence` in `testerkit.yaml` that names no sequence file.

## Run it

```bash
pytest --sequence buck                    # run sequences/buck.yaml
pytest                                    # runs default_sequence, when testerkit.yaml sets one
pytest --no-sequence                      # ignore default_sequence for this run
```

Set `default_sequence` in `testerkit.yaml` to make a sequence the project's default:

```yaml
# testerkit.yaml (under default_sequence:)
default_sequence: buck
```

The session header names the sequence and why it was chosen:

```text
sequence:  buck   (default_sequence)
```

`default_sequence` applies only when you give no test paths on the command line. With no `--sequence` and no default, the run is a bare pytest run and the header prints one line listing the available sequences. A single sequence file alone is never picked for you.

`--sequence` takes an id, not a path. An id that matches no file is a startup error that lists the available ids. `--sequence` with `--no-sequence` is a usage error.

A sequence runs its steps in order in one process, so a run with pytest-xdist workers (`-n 2`) is a usage error. Run with `-n 0`, or run without a sequence.

The [operator UI](../../reference/operator-ui/launch.md), the HTTP API and MCP start a sequence the same way:

- The launch form has an optional Sequence picker and an optional Test Path. With neither, the project's `default_sequence` runs.
- `POST /api/runs` takes an optional `sequence` field and an optional `test_path`.
- `testerkit_run(station_definition=..., uut_serial_number=..., project=..., sequence="buck")` starts a run of `sequences/buck.yaml` and returns `{run_id, status}` at once. Its `test_path` input is optional: omit it to run `default_sequence` (or the named sequence), or pass a test path to narrow the run.

### Run part of a sequence

Test paths, `-k` and `-m` narrow a sequence to the steps they match. They filter the sequence; they never add tests it does not list.

```bash
pytest --sequence buck -k idle            # only steps whose name or test class name matches "idle"
pytest --sequence buck tests/test_rail.py # only steps whose test is in that file
```

The header adds what narrowed the run (`sequence:  buck   (--sequence, narrowed by -k idle)`). The steps that did not match are recorded as **skipped**, so the run still shows the whole sequence. pytest reports them as deselected; the run records each as `skipped` with the reason (`not selected (narrowed by -k idle)`) as the step's `step_message`.

A test path or `-k` also selects into [called sequences](#call-another-sequence): the call that holds a matching step runs, narrowed to that step, with the call's `params:`, `sweeps:` and `requires:`. The called steps that do not match are recorded as skipped. A test path that does not exist is a startup error (`file or directory not found`); a path or `-k` that exists but names no step of the sequence deselects every step: pytest exits with code 5 and records no run.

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

`name: null` removes an inherited limit. A `verify` on a name whose limit `name: null` removed is recorded and not judged, and the step ends `DONE`. A `verify` on a measurement nobody gave a limit is decided by the run's phase, see [`verify` with no limit](limits.md#verify-with-no-limit--the-phase-decides). A test that only records the value uses `measure`, as `test_record_rail` does. Every limit form in [Test limits](limits.md) works here, including `characteristic:` limits read from the part.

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

`prompts:` merges the same way.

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
- The values are recorded as the step's vector inputs.
- A name can be in both a step's `params:` and its `sweeps:`: the step runs at the sweep's values and records them as its vector inputs.

`@pytest.mark.testerkit_params(vin=3.3)` on the test gives the same constants from code, including an argument that has no default; a step's `params:` win over it.

Before any step runs, every argument of every step's test must have a value, a default or a fixture. One that has none is a load error naming the file, the step and the argument.

### Sequence params

`params:` at the top of the file declares the sequence's **interface**: the names, with their defaults, that the sequence exposes. A step uses one with `{param: name}`:

```yaml
# sequences/buck.yaml
params:
  vin_max: 5.5

steps:
  - name: rail_high_line
    test: tests/test_rail.py::test_rail
    params: {vin: {param: vin_max}}
```

A sequence param is not handed to every test by name; only a step that writes `{param: name}` receives it. A `{param: name}` for a name the sequence does not declare is a load error that lists the declared names. A declared param no step uses is a warning. `testerkit sequence list` shows each sequence as its interface, for example `buck(vin_max=5.5)`.

## Sweeps

A step's `sweeps:` is a list of layers, the same shape as `@pytest.mark.testerkit_sweeps`. The step runs once per vector.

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

A `@pytest.mark.parametrize` on the step's test is honoured: its values become the step's sweep layers, so the step runs once per value.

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

A step that states the name under `sweeps:` or `params:` replaces the test's values for it. A `pytest.param` with an id or marks, `ids=` and `indirect=` cannot be honoured in a step: each is a load error that says to put the values under the step's `sweeps:` instead.

### Generators

Instead of a list, a sweep dimension can be a generator with named arguments:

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

A `linear` step that does not land on `stop` is a load error that suggests a step or count that does. The generators are `linear`, `logarithmic` and `repeat`. Any other name in that position (`linspace`, `arange`, `logspace`, `geomspace`, `range`) or a range string such as `"3:5"` is a load error that names the matching generator form.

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

A loop key must be declared under `params:`. A loop value reaches a test only through `{param: name}`. The loop appears in the run data as a sequence-level step with one vector per row, and each step records the row's values as inputs.

## Roles

A test that asks for the `psu` fixture gets the station's `psu` instrument. `roles:` points a name the test uses at a different instrument role of the station:

```yaml
# sequences/buck.yaml (under steps:)
  - name: aux_rail
    test: tests/test_rail.py::test_rail
    roles: {psu: psu_aux}                   # this step's `psu` is the station's `psu_aux`
```

The target must be a role of the active station; one that is not is a load error listing the station's roles. The test must use the name, as an argument or as a string such as `instrument("psu")`.

The re-point covers every request for the role in that step: the test's arguments, `instrument("psu")`, and function-scoped fixtures that take `psu`. A fixture with a scope wider than function (session, package, module, class) that takes a re-pointed role is a load error that names the fixture, because it is built once for the whole run.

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

A step that states `sweeps`, `mocks`, `retry`, `characteristics` or `connections` uses its own value and ignores the test's own marker for that field. A step that does not state the field leaves the test's marker in force. At the top of the file, `mocks`, `retry`, `marks` and `on_fail` act as defaults for the steps, and `limits`, `prompts` and `auto_answers` merge by name as described above (`sweeps` there loop the whole sequence; `characteristics` and `connections` are step keys only).

## Flow control

By default every step runs, in file order, whatever the steps before it did. `skip:`, `requires:` and `on_fail:` change that.

### `skip:` leaves a step out

```yaml
# sequences/buck.yaml
steps:
  - name: load_step
    test: tests/test_rail.py::test_load_step
    skip: "no electronic load on this bench yet"
```

`skip: true` or `skip: "<reason>"` leaves the step out of every run of the sequence. pytest reports it as skipped, no fixture of its own sets up, and the run records it as SKIPPED with `skipped by sequence buck: no electronic load on this bench yet` as its `step_message`. A profile can run it again with `skip: false`. A step that another step `requires:` is skipped when it is: the requiring step is recorded as SKIPPED with `requires '<step>', which was skipped`, and `testerkit validate` lists those steps. Call steps and prompt steps take `skip:` too; a skipped call skips every step in it, even one that states `skip: false`.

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

`requires:` lists step names from the same sequence. A step runs only when each step it requires passed in this run (its outcome is PASSED or DONE after retries). When one did not pass, the step is **skipped**, with a reason that names the requirement (`step 'idle_current' requires 'rail_within_spec', which failed`). A requirement that errored, was skipped or did not run also skips the step, so a chain of steps stops at its first failure. The skipped step is recorded as SKIPPED, and no fixture of its own sets up, so an autouse fixture that powers the UUT does not run for it. `pytest -rs` shows the reason, and the run stores it as the step's `step_message`.

- A name that is not a step, a step further down the file, and a cycle are each a load error that names the step.
- Selecting a step with `-k`, `-m`, a node id or a test path also runs everything it requires, transitively, in file order. `pytest --sequence buck -k idle_current` runs `connect_uut` and `rail_within_spec` first. A required call step runs whole, with every step inside it.
- `requires:` counts the passes of this run only; it never reads an earlier run.
- A step inside a [called sequence](#call-another-sequence) can require only the steps of that sequence. To wait for a whole call, require the call step's name: the call must pass in every one of its steps.

### `on_fail:` stops the run at the first failure that matters

`on_fail: continue` is the default. `on_fail: stop` ends the sequence when the step fails or errors. Set it on a step, or at the top of the file for every step; a step's own value wins.

```yaml
# sequences/buck.yaml
on_fail: continue                       # the default; shown for clarity

steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    on_fail: stop                       # nothing after this step starts if it fails
```

`stop` acts after the step's retries are used up. It behaves like `pytest -x`: the failing step stops at its first failing vector (a swept step's remaining vectors do not run), its teardown runs, and the steps that had not started are recorded as not started, so the run still shows the whole sequence. They show as "Never Ran" in the operator UI. A call step with its own `sweeps:` and `on_fail: stop` stops at the first row whose call fails; its remaining rows are recorded as not started. pytest exits with a failure and the run's outcome is FAILED or ERRORED. A skipped or expected-failure step does not stop the run.

It applies to every kind of step, including prompt steps and call steps. When a step inside a call fails, the stop ends the run unless the call step says `on_fail: continue`; see [Call another sequence](#call-another-sequence). An operator Stop, cancel or timeout at a prompt ends the run whatever `on_fail` says, and a step with `retry:` is not retried after it.

### Answer prompts without an operator

`--auto-confirm` runs prompt steps and prompts a test asks for without a person. A confirm is pressed Continue and every other prompt uses a stand-in answer that you write in the file: `auto_answer:` on a prompt step, `auto_answers:` on a test step. `auto_answers:` at the top of the file is a default for every step, prompt steps included (the key is the prompt step's name). With the switch on, a prompt step other than a confirm that has no stand-in is a load error before any step runs. See [Answer prompts in CI](operator-prompts.md#answer-prompts-in-ci).

```bash
pytest --sequence flow --auto-confirm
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

`rail_checks` runs every step of `sequences/rail.yaml`, in the callee's order. In the run data the call is a group: its row has `step_type` `sequence` and the callee's id as `step_target`, and each inner step's `step_path` is `rail_checks/<step name>`.

The call step can pass values in and loop the callee:

```yaml
# sequences/buck.yaml (under steps:)
  - name: rail_checks
    sequence: rail
    params: {vin_max: 5.0}              # a param the callee declares
    sweeps:
      - {temp: [25, 85]}                # the callee runs once per row
    on_fail: continue                   # carry on when this call fails (`stop` ends this sequence)
    roles: {meter: dmm_b}               # the callee's `meter` is this sequence's `dmm_b`
```

- `params:` and `sweeps:` keys must be params the callee declares under its own `params:`; any other name is a load error that lists the callee's.
- A call step carries only `name`, `description`, `on_fail`, `requires`, `skip`, `params`, `sweeps` and `roles`. The callee sets its own limits, retries, prompts, mocks and the rest. `limits`, `retry`, `prompts`, `mocks`, `characteristics`, `connections`, `marks` and `auto_answers` on a call step are a load error: ``a call step cannot set `limits:` ``, with the fix to set it in the called sequence or pass a value through its `params:`.
- The call's `params:` are recorded as inputs on the call's group row.
- Order, lowest first: the test's own code, the callee's top-level defaults, the step inside the callee. The caller's own top-level `limits`, `mocks` and so on do not flow into the callee, and a caller cannot address a step inside the callee. To vary a callee's limits per call, declare params in the callee and use them as [`{param: name}` in its limits](#limits).
- `roles:` on a call maps the callee's role names to the caller's: `roles: {meter: dmm_b}` makes every `meter` in the callee the caller's `dmm_b`. When the callee declares `roles:`, the call can map only those names; when the caller declares `roles:`, each target must be one of them. Either mismatch is a load error that lists the valid names.
- Step names need to be unique only within one sequence file. `requires:` inside the callee names the callee's own steps.
- A callee can have its own `sweeps:` and can call a further sequence. A sequence that calls itself, directly or through others, is a load error that names the chain (`a -> b -> a`).
- Each level decides from its own steps' results. A step inside the callee takes its `on_fail` from, in order: its own `on_fail:`, the profile's top-level `on_fail:`, the callee's top-level `on_fail:`, then `continue`. A `stop` inside the callee ends the callee (every remaining row of its `sweeps:` too), which then reads `FAILED`. The call step is a step whose result is the callee's result, and its own `on_fail:` (`continue` or `stop`, like any step) says what the caller does with a failed call: `stop` ends the caller, `continue` carries on. The call step takes its default like the caller's other steps: the profile's top-level `on_fail:`, then the calling sequence's top-level `on_fail:`, then `continue`.
- The calling sequence's top-level `on_fail:` applies to its own steps, call steps included, and never reaches inside the callee. To stop the whole run when a nested call fails, set `on_fail: stop` on the call step at every level; each failed call then stops the sequence that contains it, up to the run. `propagate` is not a value: `on_fail: propagate` is a load error that names `continue` and `stop`.

### Hand a prompt's answer to a step

A test step takes an earlier prompt step's answer as a param with `{output: step_name}`, as a whole value of its `params:`; it implies `requires:` on that step, so the step is skipped when the prompt did not answer. See [Hand an answer to a test](operator-prompts.md#hand-an-answer-to-a-test).

## Fixtures

A step whose `test:` is a file path sees the fixtures defined in that test file, in its test class when the step names a class method, and in the `conftest.py` files from the project root down to the file's folder. A step whose `test:` is `package.module::function` sees the module's own fixtures, the project's root `conftest.py` and plugins.

## Inspect sequences

```bash
testerkit sequence list                   # every sequence with its interface, e.g. buck(vin_max=5.5)
testerkit sequence show buck              # the sequence as written
testerkit validate sequences/buck.yaml    # check the file; prints the vector preview
```

A sequence with no params lists as `name()`. `description:` on a step is shown by `sequence show`. The MCP tools list, get and save sequences like any other definition (`sequence` type).

## Errors you can expect

A mistake in the sequence file, or in how it meets the tests, is a load error that names the file, the field and the fix; no step runs. The common ones:

| Mistake | Message points to |
|---|---|
| `id:`, `aliases:`, `runner:`, `gate:`, `confirm:` or `expect:` | the key to write instead: `name:`, `roles:`, `marks:`, a `prompt:` step, or a prompt's `limit:` |
| A sweep generator other than `linear`, `logarithmic` or `repeat`, or a range string | the generator form to write |
| A step with none or more than one of `test:`, `prompt:`, `sequence:` | the step's name |
| `requires:` naming no step, a later step, or forming a cycle | the step and the steps you can name |
| `marks: [{skip: ...}]` | the `skip:` key |
| A `sequence:` that names no file, or sequences that call each other | the sequences beside it; the call chain |
| A test argument with no value, default or fixture | the file, step and argument |
| A `test:` that does not resolve | the accepted `path.py::function` and `package.module::function` forms |
| `{param: x}` with no declared `x` | the declared names |
| A prompt `limit:` that cannot judge the answer (a `low` or `high` on a text, choice or confirm prompt) | the prompt's type and the limit it takes |
| `{output: x}` anywhere but a whole value of a test step's `params:` | where `{output:}` works |
| A stand-in (`auto_answer`, `auto_answers`) that names no prompt, is not a number for a number prompt, or is not one of the `choices` | the step and the accepted values |
| A `params:` or sweep name the test has no argument for | the test's arguments |
| `limits:`, `retry:`, `prompts:`, `mocks:`, `characteristics:`, `connections:`, `marks:` or `auto_answers:` on a call step | ``a call step cannot set `<key>:` ``; set it in the called sequence |
| A call's `roles:` naming a role the callee does not declare, or a target the caller does not declare | the declared roles |
| A `roles:` target that is not a role of the active station | the station's roles |
| A fixture wider than function scope that takes a re-pointed role | the fixture to make function-scoped |
| `{param: x}` in a limit field other than `low`, `high`, `nominal` and `characteristic` | where `{param:}` works in a limit |
| Two steps with one `name:` | give each a different `name:` |

## Where next

- [Concepts → Sequences](../../concepts/execution/sequences.md) — how a step's configuration is layered
- [Operator prompts](operator-prompts.md) — prompt steps, stand-in answers for CI
- [Test limits](limits.md) — every limit form a step's `limits:` accepts
- [Test vectors and sweeps](vector-expansion.md) — layers, pairing and the `vectors` fixture
- [Reference → Configuration](../../reference/configuration.md) — the sequence file's keys
