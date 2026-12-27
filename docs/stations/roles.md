# Roles

A role is the name a test uses for an instrument on the bench, such as `dmm` for a multimeter. The [station file](stations.md#station-file) defines it and says which instrument it is.

A test that names a model or an address has to change when the instrument is replaced or the test moves to another bench. A test that asks for `dmm` stays as it is, and only the bench's files change.

## Role names

A role is a key under `instruments` in the station file. This bench has two multimeters:

```yaml
# stations/bench_02.yaml
instruments:
  dmm_out:
    type: dmm
    driver: drivers.DMM
    resource_name: TCPIP::192.168.1.104::INSTR
    mock_config:
      measure_dc_voltage: 3.31
  dmm_in:
    type: dmm
    driver: drivers.DMM
    resource_name: TCPIP::192.168.1.105::INSTR
    mock_config:
      measure_dc_voltage: 5.02
```

You choose the names. `type` is the kind of [instrument](instruments.md), `driver` the Python class that talks to it and `resource_name` its [address](addresses.md). `mock_config` holds readings for a run with [mocks](mocks.md), objects that take the place of the drivers, as with `pytest --mock-instruments`. Without that option, a run connects to the addresses, so replace them with your own.

A test takes a role as an argument. The limit comes from the sequence below:

```python
# tests/test_rail.py
def test_rail(verify, dmm):
    verify("v_rail", dmm.measure_dc_voltage())
```

- **Use a name that Python allows**, with letters, digits and underscores. `my-dmm` can't be an argument.
- **Define an instrument in one place.** If a `conftest.py` file, a test file or a test class defines a fixture with the same name as an instrument of the station, the run doesn't start, because the test would use one instrument and the results would name the other. A wrapper takes its own name, such as `def my_dmm(dmm):`. For a stand-in, use [mocks](mocks.md). [`testerkit validate`](../configuration/validation.md) reports it too. Without a station, a test file can define its own `dmm`.

This test asks for `dmm`, and `bench_02` has no role of that name. pytest reports `fixture 'dmm' not found`, unless the role is translated.

## Role translation

Roles are matched by name. When the names differ, `roles` in a step or a profile translates them, so neither the test nor the station has to change. In a sequence, `roles` only lists the names it needs.

The names can differ in two places. A [step](../sequences/steps.md), one entry in a sequence, translates the test's names. A [profile](../profiles/profiles.md), the settings for running a sequence in one situation, translates the sequence's names into the station's. Only the profile may know both, so a sequence can stay free of one bench's names.

### Profile translation

The sequence lists the roles it needs under `roles`:

```yaml
# sequences/rail.yaml
roles: [dmm]
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
```

The list is checked against the station when pytest reads the sequence. On `bench_02`, no test runs:

```text
sequences/rail.yaml: roles: `dmm` is not a role of station 'bench_02'
  Fix: add `dmm` to the station's instruments, or remove it from the sequence's `roles:` (the station has: dmm_in, dmm_out)
```

The profile for this bench gives the sequence's name first and the station's second:

```yaml
# profiles/bench_02_rail.yaml
sequence: rail
stations: [bench_02]
roles: {dmm: dmm_out}
```

With `--test-profile bench_02_rail`, the test's `dmm` is the instrument `dmm_out`. A profile can translate only names in the sequence's `roles` list.

### Step translation

A step's `roles` gives the test's name first. This sequence runs one test on both multimeters:

```yaml
# sequences/both.yaml
steps:
  - name: output
    test: tests/test_rail.py::test_voltage
    roles: {dmm: dmm_out}
  - name: input
    test: tests/test_rail.py::test_voltage
    roles: {dmm: dmm_in}
```

`test_voltage` is a second test in the same file, which records `dmm.measure_dc_voltage()` as `v_dc`.

This sequence has no `roles` list, so its steps name the station's roles directly. With a list, a step can name only roles in it, and the profile translates those. A test's `dmm` can become the sequence's `meter` and then the station's `dmm_out`.

A profile can also change the `roles` of one step, under `steps`: an entry replaces the step's entry of the same name, the others stay, and `name: null` removes one. The same rule applies: with a list, it names the sequence's roles.

## Roles in results

A run saves the station's name for the instrument. After the run with the profile, `dmm_out` is in the results, not `dmm`. Each role of the station is saved with its address and driver, whether it was a mock, and whether the run connected it. The report from `testerkit show <run id> -f json` lists them under `instruments`.

## Related pages

- [Instruments](instruments.md): what a role's entry says about an instrument.
- [Steps](../sequences/steps.md): the other settings of a step.
- [Profiles](../profiles/profiles.md): settings for running a sequence in one situation.
- [Traceability](../data/traceability.md): from a reading back to its instrument.
