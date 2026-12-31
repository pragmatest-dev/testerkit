# 4. A sequence

You move the limits, the input voltages and the order of the tests to a YAML file. You need the project from [lesson 3](limits-and-sweeps.md). The instruments are still [mocks](../../stations/mocks.md).

## Starting point

The limits are above each test, in Python. A test can have only one set of them there, and the order of the tests is their order in the file.

## Sequence file

A [sequence](../../sequences/sequences.md) lists the tests to run. Create the folder `sequences` and this file:

```yaml
# sequences/power_board.yaml
description: Power board checks
steps:
  - name: input_current
    test: tests/test_board.py::test_input_current
    limits:
      i_in: {high: 0.1, unit: A}
  - name: rail
    test: tests/test_board.py::test_rail
    sweeps:
      - {vin: [4.5, 5.0, 5.5]}
    limits:
      rail_3v3: {low: 3.2, high: 3.4, unit: V}
```

Each entry under `steps` is a [step](../../sequences/steps.md), and they run in this order. `name` is what the results call it. `test` is the file and the function. `limits` and `sweeps` have the same form as the markers.

Then remove the markers from the tests:

```python
# tests/test_board.py
import time


def test_input_current(supply, verify):
    supply.set_voltage(5.0)
    supply.enable_output()
    time.sleep(0.5)  # until the board has settled
    verify("i_in", supply.measure_current())


def test_rail(supply, dmm, verify, vin):
    supply.set_voltage(vin)
    supply.enable_output()
    time.sleep(0.5)  # until the rail has settled
    verify("rail_3v3", dmm.measure_dc_voltage())
```

The test says how to measure. The sequence says at which voltages, and what is good. Several sequences can therefore use the same test with their own settings.

## Default sequence

`pytest --sequence power_board` runs it. To leave out the option, name the sequence in `testerkit.yaml`:

```yaml
# testerkit.yaml
name: "first_board"
data_dir: "data"
mock_instruments: true
default_sequence: power_board
```

The first three settings are from the Quickstart. If you set `mock_instruments` to `false` for a real meter, set it back to `true` here.

## Run

```bash
pytest -v
```

```text
sequences/power_board.yaml::input_current PASSED                         [ 25%]
sequences/power_board.yaml::rail[vin=4.5] PASSED                         [ 50%]
sequences/power_board.yaml::rail[vin=5.0] PASSED                         [ 75%]
sequences/power_board.yaml::rail[vin=5.5] PASSED                         [100%]
```

The list now shows the steps of the sequence. `-k` still selects by name: `pytest -v -k input_current` runs one step.

Change `low` to 3.32 in the sequence and run again. The three `rail` readings fail, and no Python was edited:

```text
E       testerkit.execution.verify.LimitFailure: rail_3v3 = 3.31 V fails limit 3.32 ≤ rail_3v3 ≤ 3.4 V
```

Change it back to 3.2.

A misspelled setting stops the run before the first test. With `limit:` in place of `limits:`, the message near the end of the output, with its path shortened, starts:

```text
sequences/power_board.yaml: steps.rail.limit: Extra inputs are not permitted
  Fix: did you mean 'limits'? remove `limit:` (or fix its spelling); a test step takes: `name`, ...
```

`testerkit validate` checks the files without a run.

**The tests now need the sequence.** With `pytest --no-sequence`, `test_rail` stops with `fixture 'vin' not found`, because nothing gives it a voltage.

## Missing piece

3.2 V and 3.4 V come from the specification of the board, but the file doesn't say so. If the specification changes, you have to find every sequence with these numbers. The [next lesson](part.md) writes the specification down once.

## Related pages

- [Write a sequence](../../sequences/write-a-sequence.md): the task on its own, with more settings.
- [Run selection](../../runs/run-selection.md): how a run chooses its sequence and other files.
- [`04-sequence`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence): a similar project to download.
