# Quickstart

See a test pass, see one fail, and find both results. It takes about five minutes on any computer. You don't need an instrument: the meter and the supply here are simulated.

Already know TesterKit is for you, and want to learn it properly? Do this page first anyway, then [Learn](../learn/1-measure-a-rail.md), which builds one project up to production.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter. WAITS: the next release. PyPI's 0.7.2 is older than main: it doesn't print the limit in `testerkit show` and saves a run without a serial number under `UUT001`. Installing, making the project and the first run took the computer 14 seconds with uv, with nothing downloaded beforehand. The pip lines weren't timed, and nobody has timed a new reader.

## Install it and make a project

If you did [Install](install.md) and already have `my_project`, go into that folder and start at [Write a test](#write-a-test). Otherwise you need Python 3.11 or newer. In an empty folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install testerkit
testerkit init my_project --tier bringup
cd my_project
```

On Windows, the first two lines are different: see [Install](install.md). If Ubuntu or Debian says `ensurepip is not available`, run `sudo apt install python3-venv` and start again.

## Write a test

Replace everything in `tests/test_example.py` with this:

```python
# tests/test_example.py
import pytest


@pytest.fixture
def powered(psu):
    try:
        psu.set_voltage(5.0)
        psu.enable_output()
        yield
    finally:
        psu.disable_output()


def test_rail(powered, dmm, verify):
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

- **`test_rail`** takes one reading. `verify` gives it a name, compares it with the limit, and saves all of it.
- **`powered`** switches the supply on before the test. The `finally` part switches it off afterwards, also when the test fails.
- **`psu` and `dmm`** are the supply and the meter. They're made in `tests/conftest.py`, and for now they return fixed values.

## Run it

Give your board a serial number, so you can find its result:

```bash
pytest -v --uut-serial PB-0001
```

```text
tests/test_example.py::test_rail PASSED                                  [100%]
1 passed in 0.19s
```

UUT stands for "unit under test": the board you're testing. If you leave the number out, the run is saved without one.

## Test a bad board

In `tests/conftest.py`, let the meter read too low. Change 3.3 to 3.05 in this line:

```python
    inst.measure_dc_voltage.return_value = 3.05
```

```bash
pytest -v --uut-serial PB-0002
```

pytest prints a lot of code when a test fails. Look for the line that starts with `E`:

```text
E   testerkit.execution.verify.LimitFailure: v_rail = 3.05 V fails limit 3.2 ≤ v_rail ≤ 3.4 V
1 failed in 0.24s
```

The supply was switched off this time too.

## Look at what was saved

```bash
testerkit runs
```

```text
Run ID         Started                    UUT Serial   Project      Outcome   Phase
115c4039-bbaf  2026-12-23T17:56:03-0700   PB-0002      my_project   failed    development
142eb753-6086  2026-12-23T17:56:01-0700   PB-0001      my_project   passed    development
```

Open one with its ID from your own list:

```bash
testerkit show 115c4039-bbaf
```

```text
  UUT Serial: PB-0002
  Outcome: failed

Measurements:
  v_rail: 3.05 V [failed]  limit 3.2 to 3.4
```

To see the same in a browser, start the **operator UI**, TesterKit's own web pages. Open `http://localhost:8000` and choose **Results**. Ctrl-C in the terminal stops it:

```bash
testerkit serve
```

The last column is the [phase](../fundamentals/phases.md). `development` means that you were trying something out.

The results are files in the project's `data` folder. [Where your data goes](../fundamentals/where-your-data-goes.md) says how to keep them somewhere else.

## Next

- **Learn it step by step:** [Measure a rail and judge it](../learn/1-measure-a-rail.md) starts a project that grows to a production line.
- **Start from working code:** the [examples](https://github.com/pragmatest-dev/testerkit/tree/main/examples) go from `01-vanilla` to `12-parallel-sites`, and each one runs without hardware.
- **Use your own instruments:** see [Instrument drivers](../set-up-the-bench/instrument-drivers.md).
