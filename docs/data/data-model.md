# Data model

A saved run is a tree with these levels:

- A **run** is the results of testing one unit under test (UUT) once.
- A **step** is one named part of a run, such as a test.
- A **vector** is one set of conditions a step ran under, such as an input voltage of 5.0 V.
- A **measurement** is one named reading, such as a rail voltage of 3.31 V.

A run contains steps. A step contains measurements, directly or inside vectors, and can contain other steps. Two readings are [comparable](../analysis/comparable-results.md) only when they were taken under the same conditions, and the tree keeps the conditions with each reading. A finished run is saved as [one file](../reference/run-file.md).

## Example run

The [`04-sequence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence) checks the 3.3 V supply rail of a board. Its [sequence](../sequences/sequences.md), a YAML file that lists the steps to run, starts like this:

```yaml
# sequences/rail.yaml
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}

steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec

  - name: rail_holds_across_input
    test: tests/test_rail.py::test_rail_holds_across_input
    sweeps:
      - {vin: [3.3, 5.0, 5.5]}
```

`test` names a file and a function in it. The second step has a [sweep](../tests/sweeps.md), a list of values to repeat a test with. It runs this test once for each `vin`, the input voltage:

```python
# tests/test_rail.py (excerpt)
def test_rail_holds_across_input(verify, psu, dmm, vin: float) -> None:
    psu.set_voltage(vin)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage())
```

`verify`, `psu` and `dmm` are [pytest fixtures](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are), functions that prepare something a test needs. `psu` and `dmm` give the test the power supply and the multimeter, both [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. The example defines them in [`conftest.py`](https://docs.pytest.org/en/stable/reference/fixtures.html#conftest-py-sharing-fixtures-across-multiple-files), the file where pytest looks for shared fixtures. `verify` comes from TesterKit: it saves the reading as `v_rail` and checks it against the limit of that name in the sequence.

This tree is drawn from the saved run of the unit with serial number SN001. The other steps of the sequence and the times are left out:

```text
Run: unit SN001, sequence rail, passed
├── Step: rail_within_spec, passed
│   └── Measurement: v_rail = 3.31 V, limit 3.2 to 3.4 V, passed
└── Step: rail_holds_across_input, passed
    ├── Vector: vin = 3.3, passed
    │   └── Measurement: v_rail = 3.31 V, limit 3.2 to 3.4 V, passed
    ├── Vector: vin = 5.0, passed
    │   └── Measurement: v_rail = 3.31 V, limit 3.2 to 3.4 V, passed
    └── Vector: vin = 5.5, passed
        └── Measurement: v_rail = 3.31 V, limit 3.2 to 3.4 V, passed
```

The readings are all the same because the mock multimeter always reads 3.31 V.

`passed` is an outcome, the verdict on each level. [Outcomes](../runs/outcomes.md) describes how a failed measurement affects the levels above it.

## Run

A [run](../runs/runs.md) holds what is true for the whole test of the unit: its serial number, the start and end time, the operator, the station (the test bench) and, for a project in git, the commit of the test code. Testing the unit again makes a new run. Several units tested at the same time get one run each.

## Step

A [step](../sequences/steps.md) of a sequence is a test, an action such as switching on a supply, a prompt to the operator, or a call of another sequence. Its name is the `name` in the sequence. Without a sequence, steps are named after the test functions, and a test class is a step that contains its tests.

The example's second sequence, `flow`, has a step `bench_temp` that asks the operator for the bench temperature, and a step `rail_checks` that [calls](../sequences/called-sequences.md) the sequence `rail`. The steps of `rail` are saved inside `rail_checks`. This tree shows some of the steps, without their vectors and measurements:

```text
Run: unit SN002, sequence flow, passed
├── Step: bench_temp, passed
└── Step: rail_checks, passed
    ├── Step: rail_within_spec, passed
    └── Step: rail_holds_across_input, passed
```

Each attempt of a [retried](../tests/retries.md) step is saved as a step of its own. A step that did not run [is saved too](step-records.md).

## Vector

A step has a vector for each set of values its sweep gives. A step can also give its test fixed values, such as `params: {vin: 5.0}`. Without a sweep, they are saved as a single vector. `rail_within_spec` has neither, so it has no vectors.

A call of another sequence can be swept too. The called steps then stand inside the vectors of the call: with a sweep over two temperatures, each called step is saved twice, once inside each vector.

## Measurement

A [measurement](../tests/measurements.md) has a name, a time and an outcome. Its value is empty if there was no reading. It can have a unit such as V and a limit. It belongs to the vector that was running when it was taken, or to the step if there was none. The conditions, such as `vin = 5.0`, are saved on the vector.

## Inputs and outputs

An [input](../tests/inputs-and-outputs.md) is a condition of the test, such as `vin`. An output is a value recorded besides the measurements, such as the operator's answer in `bench_temp`. Both are saved on the vector that was running, or on the step if there was none. The run has inputs and outputs of its own, for example the [parameters](../sequences/parameters.md) of its sequence, named values that the sequence declares for its steps to use.

For a waveform or a file, the output holds a link to the stored data.

## Instruments

With a [station file](../stations/stations.md), which describes the bench in YAML, a run lists the station's instruments. Each entry has a [role](../stations/roles.md), the name your tests use for the instrument, such as `dmm`, and the serial number and calibration dates when they are known. A step or vector can also list the instruments [reserved](../stations/reservation.md) for its test. A measurement can name the role of the instrument that took it.

## Related pages

- [Step records](step-records.md): what is saved about each step.
- [Comparable results](../analysis/comparable-results.md): what makes two readings the same measurement.
- [Run file](../reference/run-file.md): every field of a saved run.
