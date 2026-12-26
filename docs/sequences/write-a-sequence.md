# Write a sequence

At the end, you have a [sequence](sequences.md) that a plain `pytest` runs, and you know how to check its file. You need a project with at least one [test](../tests/write-a-test.md).

The files are from the [`04-sequence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence). Its instruments are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values: its `testerkit.yaml` has `mock_instruments: true`, and its `conftest.py` then returns mocks.

**Its tests are for mock instruments.** They switch the supply on without a current limit or a wait for the rail to settle, and never off. For a real bench, move the switching into [actions](actions.md) under `setup` and `cleanup`, and check that your board allows every value of `vin`.

## Sequence file

Create a YAML file in the `sequences/` folder. This is part of the one in the example. Its name, without `.yaml`, is the name of the sequence:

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

  - name: idle_current
    test: tests/test_rail.py::TestIdle::test_idle_current
    limits:
      i_idle: {low: 0.0, high: 0.1, unit: A}
```

- Each [step](steps.md) has a name and the test it runs. The first two tests judge the rail as `v_rail`. `TestIdle` is a test class whose method judges the idle current as `i_idle`.
- `limits` at the top applies to every step. A step's own `limits` add to it.
- `sweeps` runs the test once for each value of its argument `vin`.

## Sequence run

```bash
pytest --sequence rail -v
```

```text
sequence:  rail   (--sequence)

sequences/rail.yaml::rail_within_spec PASSED
sequences/rail.yaml::rail_holds_across_input[vin=3.3] PASSED
sequences/rail.yaml::rail_holds_across_input[vin=5.0] PASSED
sequences/rail.yaml::rail_holds_across_input[vin=5.5] PASSED
sequences/rail.yaml::idle_current PASSED
```

This output is shortened. The `sequence:` line names the sequence and, in brackets, what chose it. The example's file has more steps than shown here.

## Default sequence

To run the sequence with a plain `pytest`, name it in `testerkit.yaml`:

```yaml
# testerkit.yaml
name: 04-sequence-example
default_sequence: rail
```

The line is now `sequence:  rail   (default_sequence)`. `--sequence` or the `sequence` of a [profile](../profiles/write-a-profile.md) replaces `default_sequence`. If both are given and differ, the run doesn't start. `--no-sequence` runs the tests without the default. [Run selection](../runs/run-selection.md) has the other ways to choose, and [Step selection](step-selection.md) runs part of a sequence.

## Validation

Check the file without a run:

```bash
testerkit validate sequences/rail.yaml
```

```text
sequences/rail.yaml OK
  rail_holds_across_input: vin(3) = [3.3, 5.0, 5.5]
  rail_holds_across_input: 3 vectors = vin(3)

1 passed, 0 failed
```

For a step that repeats, it lists the values and the number of vectors. It also finds a misspelled key or a test that doesn't exist. [Validation](../configuration/validation.md) explains the messages.

**A file that is OK can still stop the run.** The command doesn't report a test argument that has no value and isn't a [pytest fixture](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are). The run does, before the first step:

```text
sequences/rail.yaml: steps.rail_holds_across_input.params.vin: step 'rail_holds_across_input': argument `vin` of `tests/test_rail.py::test_rail_holds_across_input` is not a fixture and gets no value
```

## Inspection

`testerkit sequence list` prints the names of the project's sequences. `testerkit sequence show` prints one as TesterKit reads it, without your comments:

```bash
testerkit sequence show rail
```

```text
sequence: rail
limits:
  v_rail: {low: 3.2, high: 3.4, unit: "V"}
steps:
- name: "rail_within_spec"
  test: "tests/test_rail.py::test_rail_within_spec"
```

The output continues with the other steps.

## Related pages

- [Steps](steps.md): what a step can state.
- [Setup and cleanup](setup-and-cleanup.md): leave the bench safe.
- [Validation](../configuration/validation.md): what the check covers.
