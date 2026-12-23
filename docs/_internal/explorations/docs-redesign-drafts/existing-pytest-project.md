# Add TesterKit to an existing pytest project

You have hardware tests in pytest and want their results kept, with serial numbers and readings. You can add TesterKit without rewriting them. Then you change the tests one by one, where it helps.

> **Draft note, remove before publishing.** Run on 0.7.2 (main `87c5dabd`), 2026-12-23, on a small project with its own fixtures.

## Install it and change nothing

```bash
pip install testerkit
```

Add one file next to your `pytest.ini` or `pyproject.toml`:

```yaml
# testerkit.yaml
name: board_tests
data_dir: results
```

Add `results/` to `.gitignore`. Then run your tests as before, with the unit's serial number:

```bash
pytest -v --uut-serial PB-0001
```

```text
testerkit: results → results
Running without a sequence.
tests/test_board.py::test_rail PASSED                                    [ 33%]
tests/test_board.py::test_firmware PASSED                                [ 66%]
tests/test_board.py::test_crc PASSED                                     [100%]
3 passed in 0.08s
```

Same tests, same fixtures, same result. What is new is that the run is saved. `testerkit runs` lists it:

```text
3fd13abb-8ff0  2026-12-23T03:09:08-0700   PB-0001   board_tests   passed
```

## What you don't have yet

Here is a failing unit. pytest knows that a comparison was false, and that is all TesterKit can save:

```text
tests/test_board.py:4: in test_rail
    assert 3.2 < volts < 3.4
E   assert 3.2 < 2.0

  Outcome: failed
  Measurements: 0 (0 failed)
```

There is no voltage in the results, so no trend and no chart later.

## Record the readings

Change the `assert` on a reading to `verify`. It takes a name, the value and the limit:

```python
# tests/test_board.py
def test_rail(meter, verify):
    verify("v_rail", meter.read_volts(), limit={"low": 3.2, "high": 3.4, "unit": "V"})


def test_firmware(board, observe):
    version = board.version()
    observe("firmware", version)
    assert version.startswith("2.")


def test_crc():
    assert sum(b"123456789") % 256 == 0xDD
```

`verify` and `observe` are pytest [fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html), like your `meter`: put the name in the brackets and pytest passes it in. `observe` only writes a value down. `test_crc` measures nothing, so it stays as it is.

```text
E   v_rail = 2.0 V fails limit 3.2 ≤ v_rail ≤ 3.4 V

  Outcome: failed
  Measurements: 1 (1 failed)

Measurements:
  v_rail: 2 V [failed]  limit 3.2 to 3.4
```

Start with the readings you would want to see in a chart. The rest can wait.

## Then, if you want them

| Next step | It gives you |
|---|---|
| [A station file](../set-up-the-bench/stations.md) | The bench's instruments in one place, and their serial numbers and calibration on each run |
| [A sequence](../build-tests/sequences.md) | A fixed order, limits outside the code, and cleanup after a failure |
| [Sweeps](../build-tests/sweeps.md) | One saved result per set of conditions |

When you add a station, remove the instrument fixtures with the same names from `conftest.py`.

## Good to know

- **A fixture of yours with the same name wins.** If your `conftest.py` already has a `verify`, `prompt` or `measure`, your tests use yours, and TesterKit records nothing from it. Rename yours.
- **An option with the same name stops pytest.** If you added `--station` or `--operator` yourself, you get `argparse.ArgumentError: argument --station: conflicting option string`. Rename yours, or drop it: TesterKit's does the same.
- **Without `--uut-serial`** the run is saved with no serial number, so you can't find the unit later.
- **Every pytest run is saved,** quick tries too. To leave TesterKit out once: `pytest -p no:testerkit`. That works only while your tests don't use its fixtures.
- **Other projects with the same Python** get TesterKit too. Give each project its own environment.

New to parts of pytest? See [The pytest you need](the-pytest-you-need.md).

WAITS: Y226. The same name in both places will be an error before anything connects. Today your test uses the one in `conftest.py`, but the run saves the station's.

WAITS: phases. Today a run without a serial number is saved under `UUT001`.
