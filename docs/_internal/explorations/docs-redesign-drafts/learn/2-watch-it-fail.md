# 2. Watch it fail

Before you trust a test to catch a bad board, see it catch one. In this step we break the bench in three ways. The first two teach the words, and the third is the one to be careful with:

- **failed:** we got a reading, and it's outside the limit. Look at the board.
- **errored:** we never got a usable reading, so nobody knows if the board is good. Look at the bench.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Give it a bad board

Open `tests/conftest.py` and find the function called `dmm`. pytest calls it a [**fixture**](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are): a function that makes something a test asks for. The name is the link. pytest sees `dmm` in the brackets of the test, finds the fixture called `dmm` and passes in what it returns. [`conftest.py`](https://docs.pytest.org/en/stable/reference/fixtures.html#conftest-py-sharing-fixtures-across-multiple-files) is the file where pytest looks for fixtures that all your tests share.

Change the reading of `dmm` from 3.3 V to 3.05 V:

```python
    inst.measure_dc_voltage.return_value = 3.05
```

```bash
pytest -v --uut-serial PB-0002
```

pytest prints a lot of code when a test fails. Look for the line that starts with `E`:

```text
E   testerkit.execution.verify.LimitFailure: output_voltage = 3.05 V fails limit 3.135 ≤ output_voltage ≤ 3.465 V
1 failed, 1 passed in 0.21s
```

It has all we need: the name, the value and the limit it missed.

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
1 failed, 1 passed in 0.22s
```

pytest counts both of these as "failed". In a moment we'll see that the saved runs tell them apart.

## Get an empty answer

Some drivers don't raise an error when the meter says nothing. They return nothing. Replace the line once more:

```python
    inst.measure_dc_voltage.return_value = None
```

```bash
pytest -v --uut-serial PB-0004
```

```text
tests/test_power_board.py::test_output_voltage PASSED                    [ 50%]
tests/test_power_board.py::test_input_current PASSED                     [100%]
2 passed in 0.13s
```

pytest says passed, and the board was never measured. pytest only notices a test that stops, and an empty reading doesn't stop it. The saved run knows better.

## Compare the saved runs

```bash
testerkit runs
```

```text
Run ID         Started                    UUT Serial   Outcome
93b64797-0f0d  2026-12-23T17:27:34-0700   PB-0004      errored
127086c0-77d9  2026-12-23T17:27:31-0700   PB-0003      errored
4f618928-ecc6  2026-12-23T17:27:28-0700   PB-0002      failed
c7680e6b-46b6  2026-12-23T17:27:24-0700   PB-0001      passed
```

| Board | What the run says | What to do |
|---|---|---|
| `PB-0002` | **failed** | Repair it |
| `PB-0003`, `PB-0004` | **errored** | Fix the bench and test again. The board may be fine |

This is why we look at the saved run, and not only at what pytest prints. [Outcomes](../fundamentals/outcomes.md) has the other words a run can end with.

If one test fails and another one errors, the run says errored: some of its answers are missing. The failure isn't lost, because the failed test is still in the list that `testerkit show` prints.

In all three runs `test_input_current` still ran. pytest carries on after a problem, so one run shows you everything it can. In step 5 we'll change that for errors.

## Put it back

Set the line back to a good reading:

```python
    inst.measure_dc_voltage.return_value = 3.3
```

## Next

These fixed values can't react to anything we do. Next we'll [swap in a driver](3-swap-in-your-driver.md).
