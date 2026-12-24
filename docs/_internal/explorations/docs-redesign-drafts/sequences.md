# Sequences

A sequence is a file that lists the tests in a run, in order, with the limits and settings for each.

Without one, pytest runs whatever tests it finds, and changing a limit means editing Python. With one, the people who own the limits can read and change them, and the same tests can serve several products.

You don't need a sequence on day one. Add it when the order matters, or when someone who doesn't write Python has to change a number.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Write a sequence

The tests say how to measure:

```python
# tests/test_board.py
def test_output(psu, dmm, verify, vin=5.0):
    psu.set_voltage(vin)
    verify("v_rail", dmm.measure_dc_voltage())


def test_idle_current(psu, verify):
    verify("i_idle", psu.measure_current())
```

The sequence says what to run and what's good enough:

```yaml
# sequences/board_check.yaml
description: Quick check after assembly

limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
  i_idle: {high: 0.1, unit: A}

steps:
  - name: idle_current
    test: tests/test_board.py::test_idle_current

  - name: output
    test: tests/test_board.py::test_output

  - name: output_low_line
    test: tests/test_board.py::test_output
    params: {vin: 4.5}
    limits:
      v_rail: {low: 3.1, high: 3.4, unit: V}
```

- **Steps run from top to bottom.** A [step](../fundamentals/runs-steps-vectors-measurements.md) is one named use of a test, not the test itself. `output` and `output_low_line` use the same test, and the results keep them apart by `name`.
- **`limits` at the top apply to every step.** A step can replace one, as `output_low_line` does.
- **`params` fills in the test's arguments.** That's how one test serves two steps.

The file name is the sequence's name, so this one is `board_check`.

### How a limit finds its reading

By name. `verify("v_rail", …)` in the test looks for `v_rail`, first in the step, then at the top of the file, and uses the first one it finds. The nearest one wins, because it was written with the most knowledge of what's being tested:

| Step | Limit in the step | Limit at the top | `v_rail` is judged by |
|---|---|---|---|
| `output` | none | 3.2 to 3.4 V | 3.2 to 3.4 V |
| `output_low_line` | 3.1 to 3.4 V | 3.2 to 3.4 V | 3.1 to 3.4 V |

Two things can let a bad board through. A limit replaces the weaker one whole, so with only `v_rail: {low: 3.1}` in the step there's no upper limit left. And a limit written inside `verify` beats every file, so leave limits out of the test. See [Where a setting comes from](../fundamentals/where-a-setting-comes-from.md#combined-or-replaced).

If no limit has that name, `verify` has nothing to judge by. In `development` the reading is saved as [done](../fundamentals/outcomes.md), with a warning. In any other [phase](../fundamentals/phases.md) the step is errored. To record a reading in one step without judging it, write `v_rail: null` there. It's saved as done.

## Check it before you run it

A mistake in a file shouldn't cost you a trip to the bench. `testerkit validate` finds most mistakes without connecting to anything:

```bash
testerkit validate sequences/board_check.yaml
```

Write `limit` where you meant `limits`, and it tells you:

```text
sequences/board_check.yaml FAIL
steps.2.limit: Extra inputs are not permitted
  Fix: remove `limit:` (or fix its spelling); a test step takes: `name`, `test`, `limits`, …
```

It can't tell that you misspelled the name of a reading. Write `v_rial` for `v_rail` in the last step and the file is OK, no limit in the step has the right name, and the one at the top is used without a word. After changing a limit, look at the one that was applied. `testerkit show <run_id>` prints it beside each reading:

```text
Measurements:
  i_idle: 0.04 A [passed]  limit <= 0.1
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
  v_rail: 3.31 V [passed]  limit 3.1 to 3.4  at vin=4.5
```

In VS Code with the YAML extension, a project made by `testerkit init` also completes the keys and underlines a wrong one as you type. Run `testerkit schema refresh` after an upgrade to bring that up to date.

## Run it

```bash
pytest -v --sequence board_check
```

```text
sequence:  board_check   (--sequence)
sequences/board_check.yaml::idle_current PASSED
sequences/board_check.yaml::output PASSED
sequences/board_check.yaml::output_low_line PASSED
3 passed
```

To run it whenever you type `pytest`, name it in `testerkit.yaml`:

```yaml
# testerkit.yaml
name: "power_board"
data_dir: "data"
default_sequence: board_check
```

`pytest --no-sequence` runs plain pytest for once: the tests in `tests/`, not the list in the file. The limits in the sequence don't apply then, so a `verify` with no limit of its own judges nothing.

### Run one step

While you chase a problem you rarely want the whole list. These are pytest's [ways to choose tests](https://docs.pytest.org/en/stable/how-to/usage.html#specifying-which-tests-to-run). With a sequence they pick from its steps, and keep its limits and settings:

| You type | What runs |
|---|---|
| `pytest sequences/board_check.yaml::output_low_line` | That step. You can copy the name from pytest's output |
| `pytest --sequence board_check -k output` | Steps with `output` in their name. Here, two |
| `pytest --sequence board_check tests/test_board.py::test_output` | Every step that runs this test. Here, the same two |

Setup, cleanup and any step it `requires` still run, because the one you picked can't work without them. The other steps are saved as skipped, and the run can still say passed. So this is for `development`: in a phase that counts, a run with steps left out [doesn't start](../fundamentals/phases.md#the-rules-you-can-change).

[`-k`](https://docs.pytest.org/en/stable/example/markers.html#using-k-expr-to-select-tests-by-keyword) looks at the step's name here, not the test's: `-k test_output` finds nothing.

## Turn things on and off

The supply has to be on before the first step and off after the last one, even if something breaks in between. Put that in `setup` and `cleanup`, next to `steps`. This sequence is called `powered`:

```yaml
# sequences/powered.yaml
setup:
  - name: power_on
    action: tests/bench.py::power_on

steps:
  - name: output
    test: tests/test_board.py::test_output
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}

cleanup:
  - name: power_off
    action: tests/bench.py::power_off
```

An `action` runs a function that does something and judges nothing, so its outcome is [done](../fundamentals/outcomes.md):

```python
# tests/bench.py
def power_on(psu):
    psu.set_voltage(5.0)
    psu.enable_output()


def power_off(psu):
    psu.disable_output()
```

If the supply doesn't answer, no test runs, and cleanup still does:

```text
sequences/powered.yaml::power_on FAILED
sequences/powered.yaml::output SKIPPED
sequences/powered.yaml::power_off PASSED
SKIPPED [1] … step 'output' not run: setup step 'power_on' errored
1 failed, 1 passed, 1 skipped
```

- **If a setup step fails or breaks, the steps are skipped.** They count on it.
- **Cleanup runs after a failure, an error or Ctrl-C.** If a cleanup step breaks, the others still run and the run doesn't count as passed. Check that the bench is safe before you touch it.
- **Cleanup must work from any state.** If the first setup step breaks, the others never run, and every cleanup step still does. So `power_off` has to work on a supply that was never switched on.
- **An action shouldn't judge.** If it has to check something, such as a closed lid, raise an error: `raise RuntimeError("lid is open")`. The run then says errored. A false `assert` would make it **failed**, and someone would repair a good board. TesterKit prints a warning when an action judges.

## What a step can set

| Key | Use it to | See |
|---|---|---|
| `limits` | Set pass and fail for the step | [Limits](limits.md) |
| `params` | Give the test fixed values | [Reuse a sequence](reuse-a-sequence.md) |
| `sweeps` | Repeat it over a range of conditions | [Sweeps](sweeps.md) |
| `retry` | Give it another try | [Retries](retries.md) |
| `requires`, `on_fail`, `on_error`, `skip` | Decide what runs after a failure or an error | [Order, dependencies and stopping](order-dependencies-and-stopping.md) |
| `timeout_seconds` | End a step that takes too long | [Order, dependencies and stopping](order-dependencies-and-stopping.md#end-a-step-that-hangs) |
| `prompt` | Ask the operator, in place of running a test | [Operator prompts](operator-prompts.md) |

`limits` and `params` are matched by name: the ones you write replace the ones with the same name, and the others stay. `sweeps`, `retry` and `mocks` have no names to match, so what you write in the step replaces everything the test had.

## One sequence or several?

Make one for each time the unit is tested: `board_check` after assembly, `final` before it ships, `debug` for the repair bench. They can share tests, as steps point at a test and don't own it. A unit then has to [pass every one it needs](../fundamentals/what-makes-results-comparable.md#one-passed-sequence-isnt-a-passed-unit). If two of them differ only in a few limits or settings, keep one sequence and use [profiles](profiles.md).

## Good to know

- **A sequence only runs what it lists.** A new test in `tests/` doesn't run until you add a step for it.
- **A test's name in the results is the step's name.** If you rename a step, [its history starts again](../fundamentals/what-makes-results-comparable.md#the-same-measurement).
- **A reading can't be handed to a later step.** Only [the answer to a prompt](operator-prompts.md#use-the-answer-in-a-later-step) can. Measure it again, or take both readings in one test.
- **Two steps can't have the same name.** Results, `requires` and `-k` all find a step by its name. `setup`, `steps` and `cleanup` share one set of names.
- **Every argument needs a value** from `params`, `sweeps`, a [pytest fixture](https://docs.pytest.org/en/stable/how-to/fixtures.html#requesting-fixtures) such as `dmm`, or a default. If one is missing, the run stops before the first step. `testerkit validate` doesn't catch this one.
- **Put quotes around `"on"`, `"off"`, `"yes"` and `"no"`** if you use one as a step name. YAML reads them as true and false.
- **One sequence runs in one process.** Its steps depend on their order, so `pytest -n 2` is refused. If your project always uses `-n`, add `-n 0` or `--no-sequence`.
