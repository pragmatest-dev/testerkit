# Steps

A step is one entry in a [sequence](sequences.md), such as "check the 3.3 V rail". It has a name and one thing to run, and it can state settings for it, such as limits.

The settings are on the step because the test is reusable. The same test twice in a sequence is two steps, each with its own settings and its own result.

## Step

These two steps, from the [power board sequence](sequences.md#setup-steps-cleanup), run one test:

```yaml
# sequences/power_board.yaml (under steps:)
  - name: rail_3v3
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
  - name: rail_5v
    description: 5 V rail, for the USB port
    test: tests/test_power_board.py::test_rail
    params: {channel: 2}
    limits:
      v_rail: {low: 4.9, high: 5.1, unit: V}
```

```python
# tests/test_power_board.py (excerpt)
def test_rail(dmm, verify, channel):
    verify("v_rail", dmm.measure_dc_voltage(channel))
```

- `dmm` is a [pytest fixture](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are) from the project's `conftest.py`. It returns the driver of a multimeter that is wired to one rail on each channel.
- `verify` is a fixture from TesterKit. It saves the reading as `v_rail` and compares it with the step's limit of that name.
- `channel` gets its value from the step's `params`.

With stand-ins for the instruments, the saved run shows for these steps:

```text
Step Results:
   2. rail_3v3 [main]: passed (1 measurements)
   3. rail_5v [main]: passed (1 measurements)

Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at channel=1
  v_rail: 5.02 V [passed]  limit 4.9 to 5.1  at channel=2
```

`[main]` is the list the step is in: results call the `steps` list `main`. The numbers start at 2 because two setup steps come first.

## Step name

You write the name. [`requires`](dependencies.md), [profiles](../profiles/profiles.md) and the results refer to the step by it. If you rename a step, change `requires` and the profiles too.

A name has letters, digits and underscores, and doesn't start with a digit. It is unique in the whole file, across `setup`, `steps` and `cleanup`. Otherwise the run doesn't start (messages here have a shortened path):

```text
sequences/power_board.yaml: steps: step name 'power_off' is used twice
  Fix: give each step a different `name:` (the names of `setup:`, `steps:` and `cleanup:` share one set)
```

YAML reads `on`, `off`, `yes` and `no` as true or false. Put such a name in quotes, or choose another.

## Step types

A step has exactly one of the [keys](sequences.md#step-types) `test`, [`action`](actions.md), [`prompt`](../tests/prompts.md) and [`sequence`](called-sequences.md).

## Test target

The target is what `test` names: a file, seen from the project folder, then `::` and the function. An `action` names its function in the same way.

| Target | Runs |
|---|---|
| `tests/test_rail.py::test_ripple` | a function |
| `tests/test_rail.py::TestIdle::test_idle_current` | a method of a test class |

An importable Python module works in place of the file, as in `board_tests.rail::test_ripple`. If the module is only in the project folder, `testerkit validate` doesn't find it, although the run does.

If the target doesn't exist, the run stops before the first step:

```text
sequences/power_board.yaml: steps.rail_3v3.test: step 'rail_3v3' runs 'tests/test_power_board.py::test_rial', which does not resolve (tests/test_power_board.py has no function 'test_rial')
  Fix: use `path/to/file.py::function` or `package.module::function`
```

**Name a method, not only its class.** A step with `TestIdle` alone is refused before the first step, and `testerkit validate` reports it too. A step can't name a method of a class inside another class: move the inner class to the top of the file.

```text
sequences/power_board.yaml: steps.idle.test: step 'idle' runs 'tests/test_power_board.py::TestIdle', which does not resolve (tests/test_power_board.py::TestIdle is a class, not a test)
  Fix: name one test of the class, as in `tests/test_power_board.py::TestIdle::test_idle_current`
```

**A method of a [`unittest.TestCase`](https://docs.python.org/3/library/unittest.html) class runs as pytest runs it,** with `setUp`, `tearDown`, `setUpClass`, `tearDownClass` and `addCleanup`. `skipTest` and `@unittest.skip` are saved as `skipped`, and a failure that `@unittest.expectedFailure` expects as `passed`. A method marked this way that succeeds is saved as `errored`, as without a sequence.

If a `subTest` fails or raises an error and the method then calls `skipTest`, the step keeps the failure or error. Its [retry settings](../tests/retries.md) still apply.

**`setUpClass` and `tearDownClass` run around each group of neighboring steps of the class.** With a step of something else between two methods of a class, `tearDownClass` runs before that step and `setUpClass` again after it. So a supply that `setUpClass` switches on is off during the step in between.

Such a method gets no [pytest fixtures](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are) as arguments. An argument gets its value from the step's `params` or `sweeps`, or has a default, and any other is refused before the first step. The mocks that [`mock.patch`](https://docs.python.org/3/library/unittest.mock.html#unittest.mock.patch) passes need none. A method with another decorator is not refused, since the decorator may pass the argument. If it doesn't, the step ends `errored`. To use a fixture such as `verify`, give it to the class with an [autouse fixture](https://docs.pytest.org/en/stable/how-to/unittest.html#using-autouse-fixtures-and-accessing-other-fixtures):

```python
# tests/test_supply.py
import unittest

import pytest


class TestSupply(unittest.TestCase):
    @pytest.fixture(autouse=True)
    def take_fixtures(self, verify):
        self.verify = verify

    def test_rail(self):
        self.verify("v_rail", 3.3, {"low": 3.2, "high": 3.4, "unit": "V"})
```

In an [`IsolatedAsyncioTestCase`](https://docs.python.org/3/library/unittest.html#unittest.IsolatedAsyncioTestCase), `verify` and `measure` taken this way work in a method that a sequence step runs. They don't work in a run without a sequence: they say that no TesterKit run is active.

## Step settings

| Settings | For | Step types |
|---|---|---|
| `params`, `sweeps` | values for arguments, once or [repeated](../tests/sweeps.md) | all |
| `requires`, `skip` | whether the step runs | all |
| `on_fail`, `on_error` | whether the run goes on afterwards | all |
| `description` | a note for the reader of the file | all |
| `limits` | the range of a reading | `test` |
| `retry` | another try | `test`, `action` |
| `timeout_seconds` | a [time limit](timeouts.md) | `test`, `action`, `sequence` |
| `roles` | another instrument for a [role](../stations/roles.md), the name a test uses for an instrument | `test`, `action`, `sequence` |

A `test` or `action` step can state more. The [sequence file reference](../reference/sequence-file.md) lists them all. Settings can also come from the top of the sequence or a profile. [Setting precedence](../configuration/setting-precedence.md) says which one applies.

`description` is shown with the configuration, as in `testerkit sequence show power_board`, and never with results, because it may have changed since the run.

## Step path

The step path is the step's place in the run. For a step of the sequence you run, it is the name. For a step inside a called sequence, the name of the calling step comes first: `warm/rail_3v3`.

So a sequence can call another one twice, and each step still has its own path:

```yaml
# sequences/temps.yaml
steps:
  - name: cold
    sequence: power_board
  - name: warm_up
    prompt: "Set the chamber to 60 °C. Press Continue when it is reached."
  - name: warm
    sequence: power_board
```

`testerkit show` prints the paths with `-v`, here for one step of each call:

```text
   3. cold/rail_3v3 [main]: passed (1 measurements)
  10. warm/rail_3v3 [main]: passed (1 measurements)
```

A name can't contain `/`, because the path uses it.

## Related pages

- [Actions](actions.md): steps that do something without judging.
- [Dependencies](dependencies.md): steps that need an earlier one.
- [Step records](../data/step-records.md): what is saved for a step.
- [Sequence file](../reference/sequence-file.md): every key.
