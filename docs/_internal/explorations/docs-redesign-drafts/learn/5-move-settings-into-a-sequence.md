# 5. Move the settings into a sequence

The voltages and limits are settings, and people who don't write Python need to read and change them. In this step we move them into a **sequence**: a file that lists the steps of a run and the settings for each one.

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

- **steps** run from top to bottom. Each one points at a test.
- **sweeps** holds the values that were in the marker, now without 4.0 V.
- **limits** are matched by name: `verify("output_voltage", …)` finds `output_voltage` here.

## Take the settings out of the test

What's left says how to measure, and nothing about how much is enough:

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
4 passed in 0.07s
```

The steps now have the names from the sequence. Try it: change `high` to 3.3 in the sequence and run again. The step fails, and you didn't touch any Python. Then change it back.

> **The test needs its sequence now.** It takes `vin` as an argument, and only the sequence supplies it. If you point pytest straight at the test file, `test_output_voltage` ends in `fixture 'vin' not found`.

> **A sequence stops when something breaks.** A missed limit doesn't stop the steps after it, but an error does, such as a meter that doesn't answer. The bench needs attention before the next reading means anything.

## Next

We typed 3.135 and 3.465 by hand. Next we'll [describe the part](6-describe-the-part.md) and let the limits come from its spec.
