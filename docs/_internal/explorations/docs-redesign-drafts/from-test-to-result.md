# From test to result

This page follows one run from the command you type to the result you look up later. Read it if you want to know what TesterKit does around your test, or where in that chain a run stopped.

> **Draft note, remove before publishing.** Checked against main `87c5dabd` (TesterKit 0.7.2), run 2026-12-23. Outputs are trimmed to the lines that matter. The checks at the start change with the phases work: see [Phases](phases.md).

## The test

You write a pytest test. It asks for what it needs by name, and pytest hands it over. pytest calls these [fixtures](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are).

```python
# tests/test_board.py
import pytest


@pytest.mark.testerkit_sweeps([{"vin": [4.5, 5.0, 5.5]}])
def test_rail(vin, psu, dmm, verify):
    psu.set_voltage(vin)
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})


def test_input_current(psu, verify):
    psu.set_voltage(5.0)
    verify("i_in", psu.measure_current(), limit={"high": 0.25, "unit": "A"})
```

`psu` and `dmm` are instruments from your [station file](../set-up-the-bench/stations.md). `verify` is TesterKit's: it records a reading and judges it against a limit.

```bash
pytest -v --uut-serial PB-0001
```

## 1. TesterKit decides what to use

It finds the station, the part, and the [sequence and profile](where-a-setting-comes-from.md) if you use them. The first lines of output say what it chose and why:

```text
station:  bench_1   (the only station definition)
part:  power_board   (the only part definition)
Running without a sequence.
```

A mistake here stops the run before anything is connected:

```text
ERROR: --station: --station 'nope' matches no station definition (found: bench_1)
  Fix: name an existing station definition, or add stations/nope.yaml
```

## 2. The instruments connect

Only the instruments your tests ask for are connected, and before the first test. If one doesn't answer, no test runs and no result is saved:

```text
stations/bench_1.yaml: instruments.dmm: instrument at TCPIP::192.168.1.100::INSTR could not connect
  Fix: check the address, the cabling and that the instrument is on, or run with --mock-instruments
no tests ran
```

## 3. The tests run

Each reading is judged and saved as it's taken. If one is outside its limit, that test stops there and the run goes on with the next one. pytest shows it as you'd expect:

```text
tests/test_board.py::test_rail[4.5] FAILED
tests/test_board.py::test_rail[5.0] PASSED
tests/test_board.py::test_rail[5.5] PASSED
tests/test_board.py::test_input_current PASSED

LimitFailure: v_rail = 3.12 V fails limit 3.2 ≤ v_rail ≤ 3.4 V
1 failed, 3 passed
```

To keep the unit from going further after a failure, see [Order, dependencies and stopping](../build-tests/order-dependencies-and-stopping.md).

## 4. The run gets one outcome

The worst thing that happened decides. One failed reading makes the test failed, and one failed test makes the run failed. A test that broke, for example because a driver raised an error, is **errored** instead: it says nothing about the unit. [Outcomes](outcomes.md) explains each one.

## 5. You look it up

```bash
testerkit runs          # the latest runs
testerkit show 3eb59a91
```

```text
  UUT Serial: PB-0001
  Station: bench_1
  Outcome: failed

Step Results:
   0. test_rail: failed (3 measurements)
   1. test_input_current: passed (1 measurements)

Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5.5
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5
  v_rail: 3.12 V [failed]  limit 3.2 to 3.4  at vin=4.5
  i_in: 0.18 A [passed]  limit <= 0.25
```

`testerkit serve` shows the same in the browser.

You didn't write any code to save this. With each run TesterKit also saves:

| Saved | So you can answer |
|---|---|
| The limit each reading was judged against | Was this unit tested before or after we changed the limit? |
| The conditions of each reading, such as `vin` | At which input did it fail? |
| Station, operator, start and end | Which bench was it? |
| The git commit of the project | Which version of the test was it? |
| The [phase](phases.md) | Does this result count? |

## Good to know

- **`assert` saves no value.** It can fail a test, but the reading is not in the results. Use `verify` for anything you'd want to look up.
- **A name is permanent.** Results are found by the test's and the reading's name. See [Runs, steps, vectors and measurements](runs-steps-vectors-measurements.md#a-name-is-an-identity).
- **Without `--uut-serial`,** the run is saved under `UUT001`. Give the real serial number if you want to find the unit again.
- **A commit ending in `-dirty`** means there were changes not yet committed, so the commit alone doesn't describe the test.

## Open

- OPEN: The adopted phases design saves an empty serial number instead of `UUT001`, and saves a start that was refused. Update the `UUT001` line, and "no result is saved" in part 2, when that build is in main.

## Next

[Where your data goes](where-your-data-goes.md) says which files this ends up in.
