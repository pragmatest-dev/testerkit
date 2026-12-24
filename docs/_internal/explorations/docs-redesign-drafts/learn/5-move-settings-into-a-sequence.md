# 5. Move the settings into a sequence

The voltages and limits are settings, and people who don't write Python need to read and change them. In this step we move them into a [**sequence**](../build-tests/sequences.md): a file that lists the steps of a run and the settings for each one.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Write the sequence

```yaml
# sequences/power_board.yaml
limits:
  output_voltage: {low: 3.135, high: 3.465, unit: V}

steps:
  - name: output_voltage
    test: tests/test_power_board.py::test_output_voltage
    sweeps:
      - vin: [4.5, 5.0, 5.5]
  - name: input_current
    test: tests/test_power_board.py::test_input_current
```

- **steps** run from top to bottom. Each one points at a test, as file name, `::` and function name, [the way pytest writes it](https://docs.pytest.org/en/stable/how-to/usage.html#specifying-which-tests-to-run). The step's own `name` is yours to choose, and it's what the results show.
- **sweeps** holds the values that were in the marker, now without 4.0 V.
- **limits** are matched by the name inside `verify`. `verify("output_voltage", …)` finds `output_voltage` here. Our step, test and reading share a name, but only the one inside `verify` counts.

## Take the settings out of the test

Don't leave the old limit in the test. A limit written inside `verify` beats every file, so changing the sequence would do nothing, with no message to tell you. [Where a setting comes from](../fundamentals/where-a-setting-comes-from.md#combined-or-replaced) has the rule.

What's left says how to measure, and nothing about how much is enough. [Which file a number belongs in](../fundamentals/where-a-limit-comes-from.md#which-file-a-number-belongs-in) has the idea behind that:

```python
# tests/test_power_board.py
def test_output_voltage(vin, psu, dmm, verify):
    psu.set_voltage(vin)
    psu.enable_output()
    verify("output_voltage", dmm.measure_dc_voltage())


def test_input_current(psu, measure):
    psu.set_voltage(5.0)
    psu.enable_output()
    measure("input_current", psu.measure_current(), unit="A")
```

Make this the sequence that runs when you don't name one:

```yaml
# testerkit.yaml
name: "power_board"
data_dir: "data"
default_sequence: power_board
```

## Check it, then run it

`testerkit validate` finds mistakes in your files without running a test:

```bash
testerkit validate
```

```text
sequences/power_board.yaml OK
  output_voltage: vin(3) = [4.5, 5.0, 5.5]
  output_voltage: 3 vectors = vin(3)
testerkit.yaml OK

2 passed, 0 failed
```

```bash
pytest -v --uut-serial PB-0001
```

```text
sequence:  power_board   (default_sequence)
sequences/power_board.yaml::output_voltage[vin=4.5] PASSED               [ 25%]
sequences/power_board.yaml::output_voltage[vin=5.0] PASSED               [ 50%]
sequences/power_board.yaml::output_voltage[vin=5.5] PASSED               [ 75%]
sequences/power_board.yaml::input_current PASSED                         [100%]
4 passed in 0.18s
```

The steps now have the names from the sequence. Try it: change `high` to 3.3 in the sequence and run again. All three vectors fail, and you didn't touch any Python. Then change it back.

Now misspell the name on purpose. Write `verify("vout", …)` in the test and run:

```text
ConfigWarning: verify('vout', ...) has no limit, so it was recorded without judging. give it a limit (pass limit=, or set one in the sequence, a profile or a part characteristic), or write `vout: null` under limits to record it without judging
4 passed, 1 warning in 0.17s
```

The sequence has no limit called `vout`, so there's nothing to judge by. The readings are saved as done, and only the warning tells you. That's allowed because this run doesn't count yet. In step 8 we make runs that do, and there the same mistake is an error. Change it back.

> **The test needs its sequence now.** It takes `vin` as an argument, and only the sequence supplies it. `pytest tests/test_power_board.py` still works, because the default sequence comes along. With `pytest --no-sequence` pytest is on its own, looks for a fixture called `vin` and stops with `fixture 'vin' not found`.

> **A sequence stops when something breaks.** In step 2 the second test still ran after the meter died. In a sequence it wouldn't. A missed limit is news about the board, so the run carries on and tells you the rest. An error means the bench needs attention, and the readings after it can't be trusted. [Order, dependencies and stopping](../build-tests/order-dependencies-and-stopping.md) shows how to change that.

## Next

We typed 3.135 and 3.465 by hand. Next we'll [describe the part](6-describe-the-part.md) and let the limits come from its spec.

WAITS: a fix. Today, in an installed TesterKit, a step that only records readings without judging them is saved as passed, not done, and so is a run of nothing but such steps. With the misspelled name, the step and the run say passed.
