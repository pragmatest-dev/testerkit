# Control the flow

You'll change one sequence in small edits: its order, a dependency, a stop after a failure and a time limit. You need a [project](../configuration/projects.md) with TesterKit installed. No hardware is needed, because two small classes stand in for the instruments.

## Order

In an empty project, create these files. The first has the classes that stand in for a multimeter and a supply. The rail is too low on purpose:

```python
# conftest.py
import pytest

RAIL_V = 3.05  # the simulated 3.3 V rail, below its limit


class SimulatedMeter:
    def measure_dc_voltage(self, channel):
        return RAIL_V if channel == 1 else 5.02


class SimulatedSupply:
    def set_voltage(self, volts):
        self.volts = volts

    def set_current_limit(self, amps):
        pass

    def enable_output(self):
        pass

    def disable_output(self):
        pass

    def measure_current(self):
        return round(0.6 / self.volts, 3)  # a board that takes 0.6 W


@pytest.fixture(scope="session")
def dmm():
    return SimulatedMeter()


@pytest.fixture(scope="session")
def psu():
    return SimulatedSupply()
```

```python
# tests/test_power_board.py
def test_rail(dmm, verify, channel):
    verify("v_rail", dmm.measure_dc_voltage(channel))


def test_input_current(psu, verify):
    verify("i_in", psu.measure_current())
```

```python
# tests/bench.py
import time


def power_on(psu, vin):
    psu.set_voltage(vin)
    psu.set_current_limit(0.5)
    psu.enable_output()
    time.sleep(0.5)  # wait until the rail has settled


def power_off(psu):
    psu.disable_output()


def burn_in(seconds):
    time.sleep(seconds)
```

```yaml
# sequences/warm_board.yaml
setup:
  - name: power_on
    action: tests/bench.py::power_on
    params: {vin: 12.0}

steps:
  - name: rail
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
  - name: burn_in
    action: tests/bench.py::burn_in
    params: {seconds: 2}
  - name: rail_warm
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
  - name: input_current
    test: tests/test_power_board.py::test_input_current
    limits:
      i_in: {low: 0.03, high: 0.06, unit: A}

cleanup:
  - name: power_off
    action: tests/bench.py::power_off
```

`dmm` and `psu` are [pytest fixtures](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are). **If they return the drivers of real instruments, `power_on` powers the board.** `verify` is a fixture from TesterKit that saves a reading and judges it.

Steps run from top to bottom. To get the quick check before the long one, move `input_current` above `burn_in`, then run the sequence:

```bash
pytest --sequence warm_board -v
```

```text
sequences/warm_board.yaml::power_on PASSED
sequences/warm_board.yaml::rail FAILED
sequences/warm_board.yaml::input_current PASSED
sequences/warm_board.yaml::burn_in PASSED
sequences/warm_board.yaml::rail_warm FAILED
sequences/warm_board.yaml::power_off PASSED
```

Outputs on this page are shortened. The rail failed, and the burn-in ran anyway: by default, a sequence goes on after a failure.

## Requirement

Let `burn_in` run only after a good rail, and `rail_warm` only after the burn-in:

```yaml
# sequences/warm_board.yaml (under steps:)
  - name: burn_in
    action: tests/bench.py::burn_in
    params: {seconds: 2}
    requires: [rail]
  - name: rail_warm
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    requires: [burn_in]
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
```

Run again with `-rs`, which prints why a step was skipped:

```bash
pytest --sequence warm_board -v -rs
```

```text
sequences/warm_board.yaml::power_on PASSED
sequences/warm_board.yaml::rail FAILED
sequences/warm_board.yaml::input_current PASSED
sequences/warm_board.yaml::burn_in SKIPPED
sequences/warm_board.yaml::rail_warm SKIPPED
sequences/warm_board.yaml::power_off PASSED

step 'burn_in' requires 'rail', which failed
step 'rail_warm' requires 'burn_in', which was skipped
```

`input_current` still runs. [Dependencies](dependencies.md) has the rules.

## Stop on failure

To run none of the other tests after a bad rail, stop there:

```yaml
# sequences/warm_board.yaml (under steps:)
  - name: rail
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    on_fail: stop
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
```

```text
sequences/warm_board.yaml::power_on PASSED
sequences/warm_board.yaml::rail FAILED
sequences/warm_board.yaml::input_current SKIPPED
sequences/warm_board.yaml::burn_in SKIPPED
sequences/warm_board.yaml::rail_warm SKIPPED
sequences/warm_board.yaml::power_off PASSED
!!!!!!!!!!!!!!!! step 'rail' failed and its `on_fail` is `stop` !!!!!!!!!!!!!!!!
```

`power_off` still runs, because it is under `cleanup`. After an error, a sequence stops without this setting. [Failures and errors](failures-and-errors.md) explains both.

## Time limit

Now let the meter hang. In `conftest.py`, add `import time` at the top and a wait at the start of `measure_dc_voltage`:

```python
# conftest.py (excerpt)
class SimulatedMeter:
    def measure_dc_voltage(self, channel):
        time.sleep(60)  # no reply
        return RAIL_V if channel == 1 else 5.02
```

Give `rail` five seconds:

```yaml
# sequences/warm_board.yaml (under steps:)
  - name: rail
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    on_fail: stop
    timeout_seconds: 5
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
```

On Linux and macOS, the step is interrupted after five seconds. On Windows, it ends only when `time.sleep` returns, after a minute, and is still `errored`. [Timeouts](timeouts.md) says which time counts.

## Result check

pytest shows `rail` as `FAILED` again, but this time it is an error. The saved results tell the two apart. Copy the run's ID from the first line of the list:

```bash
testerkit runs
testerkit show <run_id>
```

```text
  Outcome: errored

Step Results:
   0. power_on [setup]: done
   1. rail [steps]: errored
      step 'rail' ran past its limit of 5 s (`timeout_seconds`)
   2. input_current [steps]: never_ran
      not started: run stopped after `rail` errored (on_error: stop)
   3. burn_in [steps]: never_ran
      not started: run stopped after `rail` errored (on_error: stop)
   4. rail_warm [steps]: never_ran
      not started: run stopped after `rail` errored (on_error: stop)
   5. power_off [cleanup]: done
```

Remove the wait and set `RAIL_V` to `3.31`. All steps now run, and the run is `passed`.

## Related pages

- [Skips](skips.md): leave a step out, with a reason.
- [Setup and cleanup](setup-and-cleanup.md): switch supplies on and off around the steps.
- [Profiles](../profiles/profiles.md): change these settings for one situation.
