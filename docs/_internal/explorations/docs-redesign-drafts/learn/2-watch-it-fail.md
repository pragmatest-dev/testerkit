# 2. Watch it fail

Before you trust a test to catch a bad board, see it catch one. In this step we break the bench in two ways, because TesterKit tells them apart:

- **failed:** we got a reading, and it's outside the limit. Look at the board.
- **errored:** we never got a reading. Look at the bench.

## Give it a bad board

Open `tests/conftest.py` and find the function called `dmm`. pytest calls it a **fixture**: it makes the `dmm` that your tests ask for. Change its reading from 3.3 V to 3.05 V:

```python
    inst.measure_dc_voltage.return_value = 3.05
```

```bash
pytest -v --uut-serial PB-0002
```

pytest prints a lot of code when a test fails. Look for the line that starts with `E`:

```text
E   testerkit.execution.verify.LimitFailure: output_voltage = 3.05 V fails limit 3.135 ≤ output_voltage ≤ 3.465 V
1 failed, 1 passed in 0.07s
```

It has all we need: the measurement, the reading and the limit it missed.

## Unplug the meter

Now replace that line, so the meter doesn't answer:

```python
    inst.measure_dc_voltage.side_effect = TimeoutError("no reply from the DMM")
```

```bash
pytest -v --uut-serial PB-0003
```

```text
E   TimeoutError: no reply from the DMM
1 failed, 1 passed in 0.10s
```

pytest calls both of these "failed". TesterKit doesn't:

```bash
testerkit runs
```

```text
Run ID     Started            UUT Serial   Outcome
f1f46c77   2026-12-22 01:50   PB-0003      errored
d5e155d8   2026-12-22 01:50   PB-0002      failed
5859953c   2026-12-22 01:50   PB-0001      passed
```

`PB-0002` **failed**, so it goes to repair. `PB-0003` **errored**, so nobody knows yet whether the board is good. Fix the bench and test it again.

In both runs `test_input_current` still ran. One bad reading doesn't stop the rest, so you get the whole picture from one run.

## Put it back

Set the line back to a good reading:

```python
    inst.measure_dc_voltage.return_value = 3.3
```

## Next

These fixed values can't react to anything we do. Next we'll [swap in a driver](3-swap-in-your-driver.md).
