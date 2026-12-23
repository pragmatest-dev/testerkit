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

Only the instruments your tests ask for are connected, and before the first test. If one doesn't answer, no test runs. The reason is on your screen, and later in **Results**:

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

A pass covers only [what the tests measured](how-far-to-trust-a-result.md#a-pass-covers-only-what-was-tested). To keep the unit from going further after a failure, see [Order, dependencies and stopping](../build-tests/order-dependencies-and-stopping.md).

## 4. The run gets one outcome

The worst thing that happened decides. One failed reading makes the test failed, and one failed test makes the run failed. A test that broke, for example because a driver raised an error, is **errored** instead: it says nothing about the unit. [Outcomes](outcomes.md) explains each one.

## 5. You look it up

```bash
testerkit runs          # the latest runs
testerkit show 3eb59a91-b687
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
| The limit each reading was judged against | Was this unit tested before or after we [changed the limit](what-makes-results-comparable.md#a-new-limit-doesnt-rejudge-old-results)? |
| The conditions of each reading, such as `vin` | At which input did it fail? |
| Station, operator, start and end | Which bench was it? |
| The git commit of the project | Which version of the test was it? |
| The [phase](phases.md) | Does this result count? |

## When a mistake is found

The earlier a mistake is found, the less it costs, so TesterKit checks in this order:

| When | What it finds | For example |
|---|---|---|
| `testerkit validate` reads the files | Mistakes in the YAML | `limit:` where you meant `limits:` |
| Launch, before anything connects | The same, and things that don't fit together | A station that doesn't exist, a test argument with no value |
| Connecting, before the first step | The wrong bench | No answer at the address, or another instrument than the file says |
| While a step runs | Mistakes inside the test's code, and a meter that stops replying | A misspelled reading name, a driver method that doesn't exist |

**TesterKit doesn't read the lines inside your test before it runs them.** If the test says `verify("v_rial", …)` and the limit is for `v_rail`, only the running step can show that this reading has no limit. The same goes for an instrument you look up by name inside the test. Take it as an argument, and it's connected and checked before the first step.

So after a change, run every step once with [mock instruments](../build-tests/mock-instruments.md). That finds most of these mistakes at your desk, not an hour into a run.

## Good to know

- **`assert` saves no value.** It can fail a test, but the reading is not in the results. Use `verify` for anything you'd want to look up.
- **A name is permanent.** Results are found by the test's and the reading's name. See [Runs, steps, vectors and measurements](runs-steps-vectors-measurements.md#a-name-is-an-identity).
- **Without `--uut-serial`,** the run has no serial number. Give the real one if you want to [find the unit again](what-makes-results-comparable.md#the-same-unit).
- **A commit ending in `-dirty`** means there were changes not yet committed, so the commit alone doesn't describe the test.

## Open

- WAITS: phases (Y223, Y229). Today a run without a serial number is saved under `UUT001`, and a start that was refused leaves nothing.

## Next

[Runs, steps, vectors and measurements](runs-steps-vectors-measurements.md) explains the parts of a result. [Where your data goes](where-your-data-goes.md) says which files it ends up in.
