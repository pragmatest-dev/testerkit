# Parameters

A parameter is a named value that a [sequence](sequences.md) gives to its steps, such as a supply voltage of 5 V. `params` on a step sets the arguments of its test, and `params` at the top of the file declares values for the whole sequence.

With the value in the file, one test can run with different values, and a change doesn't touch the code. A value that never changes can stay in the test.

## Step values

This sequence switches a supply on at 5 V and measures one rail:

```yaml
# sequences/rail_check.yaml
setup:
  - name: power_on
    action: tests/bench.py::power_on
    params:
      vin: 5.0

steps:
  - name: rail_3v3
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}

cleanup:
  - name: power_off
    action: tests/bench.py::power_off
```

```python
# tests/bench.py (excerpt)
import time


def power_on(psu, vin):
    psu.set_voltage(vin)
    psu.set_current_limit(0.5)
    psu.enable_output()
    time.sleep(0.5)  # wait until the rail has settled


def power_off(psu):
    psu.disable_output()
```

- `psu` is a [pytest fixture](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are) from the project's `conftest.py`. It returns the driver of the supply.
- `vin` is an ordinary argument, in volts. The [action](actions.md) `power_on` gets 5.0 from its step.
- `test_rail` is a test in your project. Its argument `channel` is the multimeter channel to measure.

**On a real bench, this powers the board at `vin`.** Set it, and the current limit in `power_on`, to what your board needs.

Each name under `params` is an argument of the function that the step runs. A step sets only its own arguments: `rail_3v3` knows nothing of `vin`.

An entry with the name of a fixture replaces the fixture for that step.

## Sequence parameters

`params` at the top declares names for the whole sequence, each with a default value:

```yaml
# sequences/rail_check.yaml
params:
  supply: 5.0

setup:
  - name: power_on
    action: tests/bench.py::power_on
    params:
      vin: {param: supply}

steps:
  - name: rail_3v3
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}

cleanup:
  - name: power_off
    action: tests/bench.py::power_off
```

The value is now in one place, and it can be set from outside:

- a [call](called-sequences.md) from another sequence passes `supply`
- a [profile](../profiles/write-a-profile.md) replaces the default
- `sweeps` at the top [repeats the whole sequence](../tests/sweeps.md#sweep-levels) for each value, `setup` and `cleanup` included, so the supply is switched off after each one

A caller can give values only to the names declared here.

## References

`{param: supply}` stands for the value of `supply`. **A declared parameter reaches a step only through a reference,** even if an argument has the same name. The same name in two tests can mean two things, so TesterKit doesn't connect them.

References work in:

- `params` of a step
- `sweeps`, for one value or a whole list
- `limits`, for `low`, `high` and `nominal`, and for `characteristic`, which names an entry in the [part](../parts/characteristics.md)'s specification
- `auto_answers` at the top of the sequence and `auto_answer` of a prompt step, the [auto answers](../tests/automatic-answers.md)

If a step has a name in both `params` and `sweeps`, the sweep applies.

A parameter that no step uses gives a warning: ``param `spare` is declared but no step uses it``.

## Missing values

An argument without a value uses the default in the function, such as `vin=5.0`. If it has none and isn't a fixture, the run stops before the first step (the paths are shortened, and `steps.power_on` can be a step of any list):

```text
sequences/rail_check.yaml: steps.power_on.params.vin: step 'power_on': argument `vin` of `tests/bench.py::power_on` is not a fixture and gets no value
  Fix: give it one under the step's `params:` (arguments: psu, vin), or give it a default in the test
```

A misspelled name is refused too, on both sides:

```text
sequences/rail_check.yaml: steps.power_on.params.vim: `tests/bench.py::power_on` has no argument `vim`
  Fix: use one of its arguments: psu, vin

sequences/rail_check.yaml: steps.power_on: `{param: suply}` is not a declared param of this sequence
  Fix: declare `suply` under the sequence's `params:`; declared: supply
```

This also applies to a narrowed run: it stops only if a [step that is going to run](step-selection.md#required-steps) has such an argument. `testerkit validate` shows it as a warning.

## Values from the caller

A parameter declared without a value means that the value has to be given, so no run uses a voltage that nobody chose:

```yaml
# sequences/rail_check.yaml
params:
  supply:

steps:
  - name: power_on
    action: tests/bench.py::power_on
    params:
      vin: {param: supply}
```

The value can come from a [call](called-sequences.md), with `params` or `sweeps`, from a [profile](../profiles/write-a-profile.md) for the sequence that the run starts, or from `sweeps` at the top of the file. `supply: null` is the same as `supply:` with nothing after it: neither one is a value. On a call, such an empty value doesn't give the called sequence's default.

If nothing gives the value, and a step that is going to run refers to it, the run stops before the first step and before an instrument is connected (the path is shortened):

```text
sequences/rail_check.yaml: params.supply: `supply` has no value; step `power_on` needs it
  Fix: give it a value here, or pass it from the sequence that calls this one
```

For a call that leaves the value out, the message names the caller's file and the call's step.

`pytest --collect-only`, which an editor uses to list tests, runs no step, so it lists them all and warns. A step whose sweep takes its values from the parameter is listed without vectors.

Steps that are going to run include `setup`, `cleanup` and the steps that a selected step requires. A run that leaves out every step that needs the value goes on, such as `pytest --sequence rail_check -k <name>`. A limit at the top of the file that refers to the parameter applies to every test and action step, so the run stops for each of them, and the message says that the limit applies to the step. An [auto answer](../tests/automatic-answers.md) that refers to the parameter counts only when auto answers are on. A sweep at the top, or on a call, that takes its values from the parameter makes every step inside it need it.

`testerkit validate` passes the file, with a note:

```text
note: params.supply: `supply` has no value, so step `power_on` can't run until it has one; give it a value here, or pass it from the sequence that calls this one
```

## Recorded inputs

The values under a step's `params` are saved as [inputs](../tests/inputs-and-outputs.md) of that step, the conditions its readings were taken under. `testerkit show` prints them after `at`, here with a stand-in for the multimeter:

```text
Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at channel=1
```

`vin` is saved with `power_on`, not with this reading. To have the voltage beside the reading, give the test an argument for it, or record it with [`context.configure`](../tests/inputs-and-outputs.md) in the test. `context` is a TesterKit fixture.

A step can state a value for a name that the sequence's `sweeps` at the top also sweeps, as a setup step that always measures at `temp: 0` does. Its test gets that value, and that value is saved, not the one of the sweep.

A default from the function itself is not saved. What a call passes is saved with the call.

## Related pages

- [Sweeps](../tests/sweeps.md): several values for one argument.
- [Called sequences](called-sequences.md): what a call can set.
- [Setting precedence](../configuration/setting-precedence.md): which value applies when several files set one.
