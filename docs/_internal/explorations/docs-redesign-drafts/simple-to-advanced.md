<!-- Follows examples/01 to 07; all run on main 10486c90, 2026-12-25. Links are for the new page tree. -->

# Simple to advanced

A TesterKit project can be a few pytest tests and nothing else. As it grows, settings such as limits and instrument addresses can move from the code into files.

This page follows one check, the output of a board that turns 5 V into 3.3 V, through example projects `01` to `07`. Each project adds one thing, and each section gives the reason for it. All of them run without hardware.

Everything after the first section is optional.

## Plain pytest

```python
# examples/01-vanilla/tests/test_rail.py
def test_rail_within_spec(psu, dmm):
    psu.set_voltage(5.0)
    psu.enable_output()
    v = dmm.measure_dc_voltage()
    assert 3.2 <= v <= 3.4
```

This is an ordinary pytest test. `psu` is the power supply and `dmm` is the multimeter. Both are [pytest fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html): functions that prepare something a test needs. When a test has an argument named `dmm`, pytest runs the fixture with that name and passes in what it returns.

They are defined in `conftest.py`, the file where pytest looks for [fixtures shared between test files](https://docs.pytest.org/en/stable/reference/fixtures.html#conftest-py-sharing-fixtures-across-multiple-files):

```python
# examples/01-vanilla/conftest.py
@pytest.fixture(scope="session")
def dmm(mock_instruments):
    if mock_instruments:
        return Mock(DMM, measure_dc_voltage=3.31, measure_dc_current=0.042)
    return DMM(resource="TCPIP::192.168.1.102::INSTR")
```

`scope="session"` means that pytest runs it once and every test gets the same `dmm`. `DMM` is the driver: a Python class whose methods talk to the instrument. TesterKit doesn't provide drivers. The class in this example's `drivers` folder is an outline that you replace with a real driver.

`mock_instruments` is a fixture from TesterKit that is true when the run uses simulated instruments, as the examples do. The test then gets a stand-in for the driver that always reads 3.31 V. Otherwise it gets a `DMM` with the instrument's address.

TesterKit is a pytest plugin. It records the run, the serial number of the unit under test and whether each test passed.

**What's missing:** the reading. `assert` gives pass or fail, so the run has no measurements:

```text
Measurements: 0 (0 failed)
0. test_rail_within_spec: passed
```

## Saved measurements

`verify` replaces `assert`. It is a fixture that TesterKit provides, so you don't define it in `conftest.py`:

```python
# examples/03-inline-limits/tests/test_rail.py
@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "unit": "V"})
def test_rail_within_spec(verify, psu, dmm):
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage())
```

`v_rail` is the name you give the measurement. The line above the test is a [pytest marker](https://docs.pytest.org/en/stable/how-to/mark.html), a label with settings for that test. This one sets the limit for `v_rail`. `verify` finds the limit by name, compares the reading with it, and fails the test if the reading is outside.

**Why:** the value, its unit and its limit are saved with the result, for a pass as well as a failure. You can then compare readings between units and over time.

```text
v_rail: 3.31 V [passed]  limit 3.2 to 3.4
```

**What's missing:** the limit is in the test. Changing it means editing Python, and a second product with a different limit can't use the same test.

## Sequence

A [sequence](sequences.md) is a file that lists the steps of a run and the settings of each one:

```yaml
# examples/04-sequence/sequences/rail.yaml
steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
```

`test` names the file and the function to run. `limits` holds the same limit that was in the marker, and the marker is removed from the test.

**Why:** limits, input values and the order of the tests can be read and changed in one file, and the test can be used in other sequences with other limits. A sequence can also hold steps that aren't tests, such as a question for the operator, or a cleanup that always runs.

**What's missing:** where 3.2 and 3.4 come from. They were calculated from the product's specification, and nothing connects them to it.

## Part

A [part](../configuration/parts.md) file holds the product's specification. Each specified value is a **characteristic** with a name, here `rail_3v3`:

```yaml
# examples/05-part-spec/parts/buck_3v3.yaml (under characteristics:)
  rail_3v3:
    function: dc_voltage
    direction: output
    unit: V
    pin: TP_VOUT
    bands:
      - value: 3.3
```

It says that the board's output is a DC voltage of 3.3 V, measured at the test point `TP_VOUT`. The sequence refers to the characteristic by name and allows 2 % either side:

```yaml
# examples/05-part-spec/sequences/rail.yaml (under a step)
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
```

**Why:** TesterKit calculates the limits. If the specified voltage changes, one edit in the part file changes the limits of every step that refers to it. Each measurement is also saved with the name of the characteristic it checks.

```text
v_rail: 3.31 V [passed]  limit 3.234 to 3.366
```

**What's missing:** the instruments are still set up by your own code in `conftest.py`. Every instrument needs its own fixture, with an address and a simulated version. Nothing in that code stops two runs from using the same meter at once, and the results don't say which meter was used.

## Station

A [station](../configuration/stations.md) file describes a bench and its instruments:

```yaml
# examples/06-station-instruments/stations/bench_01.yaml (under instruments:)
  dmm:
    type: dmm
    driver: drivers.DMM
    resource_name: TCPIP::192.168.1.102::INSTR
    mock_config:
      measure_dc_voltage: 3.31
```

`driver` is the same `DMM` class as before, `resource_name` is the instrument's address, and `mock_config` holds its simulated readings.

**Why:** TesterKit now manages the instruments, and the example has no `conftest.py`:

- **It creates the fixtures.** Each name under `instruments` becomes a pytest fixture, so a test still asks for `dmm` and gets it.
- **It connects and disconnects them.** The instruments that the selected tests ask for are connected before the first step. An instrument that reports a different model than the files say stops the run at that point.
- **It reserves them.** A test reserves the instruments it asks for before it starts and releases them when it has finished. If another test position or another run on the same PC is using one, the test waits.
- **It simulates them.** One option replaces every instrument with its simulated version.
- **It records them.** Each run is saved with its station and instruments, including serial numbers and calibration dates when they're known.

A second bench is a second file, and the tests stay the same.

This example also adds a [test fixture](../configuration/fixtures.md) file. This is the other meaning of the word: the hardware that connects the board to the bench. The file says which pin of the board is wired to which instrument. The results then name the pin that was measured.

**What's missing:** there is one set of limits. Characterization needs more input voltages and no limit on the rail. Production needs tighter limits.

## Profile

A [profile](profiles.md) changes a sequence's settings for one situation:

```yaml
# examples/07-profiles/profiles/production.yaml
sequence: rail
test_phase: production
steps:
  within_spec:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 1}
```

`sequence` names the sequence to run, and `within_spec` is one of its steps. Only the tolerance of that step's limit is different.

**Why:** each profile holds only what differs, so there is one sequence to maintain. The example's profiles give the same step these limits:

| Profile | Tolerance | Limits |
|---|---|---|
| `development` | ± 5 % | 3.135 V to 3.465 V |
| `production` | ± 1 % | 3.267 V to 3.333 V |
| `characterization` | none | none, the value is recorded |

**What's missing:** the tighter limits alone don't make it a production result. The run could still use simulated instruments.

## Phase

The profile above also names a [phase](phases.md), the stage of testing the product is in. A phase has [policies](policies.md), which every run in it must meet. The example runs on simulated instruments, so `production` doesn't start:

```text
ERROR: phase 'production': the run does not start:
  - mock instruments are on
```

**Why:** every result saved as `production` was made under the same conditions, with real instruments and a known serial number, for example.

## A different order

The examples add one thing at a time in this order, but your project can differ. A station works without a sequence, and a sequence works without a part file. A project with a few tests and its limits in the code is complete as it is.

## Related pages

- [Examples](https://github.com/pragmatest-dev/testerkit/tree/main/examples): the projects on this page, with the changes between them.
- [Choose your starting point](../../get-started/choose-your-starting-point.md): what `testerkit init` creates.
