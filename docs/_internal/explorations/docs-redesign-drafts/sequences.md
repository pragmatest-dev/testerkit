# Sequences

A sequence is a file that lists the tests in a run, in order, with the limits and settings for each.

Without one, pytest runs whatever tests it finds, and changing a limit means editing Python. With one, the people who own the limits can read and change them, and the same tests can serve several products.

You don't need a sequence on day one. Add it when the order matters, or when someone who doesn't write Python has to change a number.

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

- **Steps run from top to bottom.** The `name` is what you'll see in the results.
- **`limits` at the top apply to every step.** A step can replace one, as `output_low_line` does. A limit written inside `verify(…)` beats them both, so leave limits out of the test.
- **`params` fills in the test's arguments.** That's how one test serves two steps.

The file name is the sequence's name, so this one is `board_check`.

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

It can't tell that you misspelled the name of a reading. If you write `v_rial` for `v_rail`, that limit is never used and nothing warns you. After changing a limit, check the one that was applied with `testerkit export <run_id> -f csv`.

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

`pytest --no-sequence` runs plain pytest for once. The limits in the sequence don't apply then, so a `verify` with no limit of its own is [errored](outcomes.md).

### Run one step

While you chase a problem you rarely want the whole list. Name the step with `-k`:

```bash
pytest --sequence board_check -k output_low_line
```

Setup, cleanup and any step it `requires` still run. The other steps are saved as skipped, but the run can still say passed. Don't release a unit on it.

## Turn things on and off

The supply has to be on before the first step and off after the last one, even if something breaks in between. Put that in `setup` and `cleanup`, next to `steps`:

```yaml
setup:
  - name: power_on
    action: tests/bench.py::power_on

cleanup:
  - name: power_off
    action: tests/bench.py::power_off
```

An `action` runs a function that does something and judges nothing, so its outcome is [done](outcomes.md):

```python
# tests/bench.py
def power_on(psu):
    psu.set_voltage(5.0)
    psu.enable_output()


def power_off(psu):
    psu.disable_output()
```

- **If a setup step breaks, no test runs.** Cleanup still does.
- **Cleanup runs after a failure, an error or Ctrl-C.** If a cleanup step breaks, the others still run and the run doesn't count as passed. Check that the bench is safe before you touch it.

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

A step's `sweeps` or `retry` replaces the one in the test.

## Good to know

- **A sequence only runs what it lists.** A new test in `tests/` doesn't run until you add a step for it.
- **A test's name in the results is the step's name.** If you rename a step, its history starts again.
- **Every argument needs a value** from `params`, `sweeps`, a fixture such as `dmm`, or a default. If one is missing, the run stops before the first step. `testerkit validate` doesn't catch this one.
- **Put quotes around `"on"`, `"off"`, `"yes"` and `"no"`** if you use one as a step name. YAML reads them as true and false.
- **One sequence runs in one process.** `pytest -n 2` is refused.
