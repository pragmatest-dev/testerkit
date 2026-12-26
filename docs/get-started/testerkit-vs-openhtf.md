# TesterKit vs OpenHTF

[OpenHTF](https://github.com/google/openhtf#readme) is an open-source Python library for hardware tests: a test is one Python program made of phases. TesterKit is a plugin for [pytest](https://docs.pytest.org/en/stable/), Python's testing library: tests are Python functions, and their order, limits and instruments can be in YAML files.

This page translates your OpenHTF words, names what has no equivalent, and gives an order for moving. TesterKit has no ready-made adapter for OpenHTF.

## Vocabulary

| OpenHTF | TesterKit |
|---|---|
| [Test](https://github.com/google/openhtf#test) | [Sequence](../sequences/sequences.md), a YAML file that lists steps |
| [Phase](https://github.com/google/openhtf#phase) | [Step](../sequences/steps.md), which runs a [test function](../tests/tests.md) |
| [Measurement](https://github.com/google/openhtf#measurement) with a validator | [Measurement](../tests/measurements.md) with a [limit](../limits/limits.md) |
| [Plug](https://github.com/google/openhtf#plug) | [Instrument](../stations/instruments.md) with its [driver](../stations/drivers.md) |
| [DUT](https://github.com/google/openhtf#dut-device-under-test) | UUT, the unit under test |
| [Attachment](https://github.com/google/openhtf#attachment) | [Attached file](../tests/attach-a-file.md) |
| [`PhaseGroup`](https://github.com/google/openhtf/blob/master/docs/event_sequence.md#phasegroups) | [`setup` and `cleanup`](../sequences/setup-and-cleanup.md) |
| [`PhaseResult.REPEAT`](https://github.com/google/openhtf/blob/master/examples/repeat.py) | [Retry](../tests/retries.md) |
| [User input plug](https://github.com/google/openhtf/blob/master/openhtf/plugs/user_input.py) | [Prompt](../tests/prompts.md) |

Two words mean something else here:

- **Phase:** the [stage of testing](../profiles/phases.md) the product is in, such as validation or production.
- **Station:** the [bench with its instruments](../stations/stations.md). In OpenHTF, tests with the same name [are of the same station](https://github.com/google/openhtf#station).

## Equivalents

- **Failed reading.** In OpenHTF, the phase goes on after a value outside its range. `verify` saves the reading and stops the test function at that line. The next step still runs, [unless you say otherwise](../sequences/failures-and-errors.md).
- **Exception.** It ends an [OpenHTF test](https://github.com/google/openhtf/blob/master/docs/event_sequence.md#test-error-short-circuiting) early, and teardown phases run. A sequence also goes to its `cleanup` steps by default.
- **Results.** OpenHTF hands the test record to output callbacks. TesterKit saves every [run](../runs/runs.md) by itself.
- **Plugs as drivers.** TesterKit creates a driver with the instrument's address as its only argument, and calls `disconnect()` at the end, or `close()` if there is no `disconnect()`, not `tearDown()`. A plug without arguments needs a small class on top:

```python
# drivers/meter.py (excerpt)
class DMM(MeterPlug):
    def __init__(self, resource):
        super().__init__()

    def disconnect(self):
        self.tearDown()
```

`MeterPlug` is your plug. This class ignores `resource`, the address in the station file, so the plug connects to the address in its own code.

## Missing equivalents

- **A test as one program.** An OpenHTF test is a script that also holds the order of its phases. `pytest` starts TesterKit tests, and a list of steps with setup and cleanup is a YAML file. Limits can stay in the code.
- **Branches, checkpoints and subtests.** OpenHTF can [choose the next phases by a result](https://github.com/google/openhtf/blob/master/docs/event_sequence.md). A sequence has [`requires`](../sequences/dependencies.md) and [skips](../sequences/skips.md). In place of nested phase groups, use a [called sequence](../sequences/called-sequences.md).
- **Bundled plugs.** OpenHTF [comes with some](https://github.com/google/openhtf/blob/master/openhtf/plugs/README.md). TesterKit has no drivers.
- **Text measurements.** An OpenHTF measurement can be [a number or a string](https://github.com/google/openhtf/blob/master/openhtf/core/measurements.py). `verify` takes numbers. Check a text with `assert`, and save it with [`observe`](../tests/inputs-and-outputs.md).

Both have a screen in the browser: OpenHTF's [shows its stations and tests](https://github.com/google/openhtf#station), and TesterKit's is the [operator UI](../operator-ui/tour.md).

Choose OpenHTF when you want the whole test in one Python program, when its phases branch on results, or when existing plugs already cover your hardware.

## Migration order

First, send the results of your OpenHTF tests to TesterKit. An output callback does it, with the [results client](../integrations/results-client.md):

```python
# scripts/htf_board.py
import openhtf as htf
from openhtf.plugs import BasePlug, plug
from openhtf.util.validators import InRange

from testerkit import TesterKitClient


class MeterPlug(BasePlug):
    def measure_dc_voltage(self):
        return 3.31  # simulated


@htf.measures(htf.Measurement("v_rail").in_range(3.2, 3.4).with_units("V"))
@plug(dmm=MeterPlug)
def rail_3v3(test, dmm):
    test.measurements.v_rail = dmm.measure_dc_voltage()


def save_to_testerkit(record):
    run = TesterKitClient().start_run(
        uut_serial=record.dut_id,
        station_definition="openhtf_bench",
        test_phase="production",
    )
    for phase in record.phases:
        if phase.outcome.name == "SKIP":  # repeated or skipped: OpenHTF ignores it
            continue
        failed = phase.outcome.name == "FAIL"
        if not phase.measurements and not failed:
            continue
        with run.step(phase.name) as step:
            for name, m in phase.measurements.items():
                if not m.measured_value.is_value_set:
                    continue
                limits = {}
                for validator in m.validators:
                    if isinstance(validator, InRange):
                        limits = {"low": validator.minimum, "high": validator.maximum}
                unit = m.units.suffix if m.units else None
                step.measure(name, m.measured_value.value, unit=unit, **limits)
            if failed:
                step.fail("OpenHTF: the phase failed")
    if record.outcome.name in ("PASS", "FAIL"):
        if record.outcome.name == "FAIL" and not any(
            p.outcome.name == "FAIL" for p in record.phases
        ):
            with run.step("openhtf_outcome") as step:
                step.fail("OpenHTF: the test failed")
        run.finish()
    else:
        run.abort(f"OpenHTF outcome: {record.outcome.name}")


test = htf.Test(rail_3v3)
test.add_output_callbacks(save_to_testerkit)
test.execute(test_start=lambda: "SN001")
```

The plug is a stand-in class, so the script reaches no instrument. Install OpenHTF and TesterKit in the same Python environment, [set up the phase `production`](../profiles/set-up-a-phase.md), and start the script in the folder of your TesterKit project. `testerkit runs` lists the run with its ID, and `testerkit show <run id>` prints, among other lines:

```text
  UUT Serial: SN001
  Station: openhtf_bench
  Outcome: passed

Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
```

The callback sends numbers and their `in_range` limits. A reading with another validator is saved without a limit, and attachments and logs are left out. After an error or a stop, the run is saved as `aborted`. The run gets the time of the callback, not of the test. A test that passes without a measurement stays `RUNNING` in the list.

**If the callback itself raises an error, no run is saved,** and OpenHTF shows the error only when you start the script with `-v`. A text such as `"abc"` or a measurement with dimensions causes this. A text such as `"1.2"` is saved as a number. Check that the first units appear in `testerkit runs`.

Then move the tests:

1. **Make your plugs usable as drivers,** and name them in a [station file](../stations/set-up-a-station.md).
2. **Turn the phases of one short test into test functions.** Replace each measurement with `verify`. Keep the names, because results are [compared by them](../analysis/comparable-results.md).
3. **List them in a [sequence](../sequences/write-a-sequence.md),** with their limits.
4. **Test the same units with both,** and [compare the readings](../analysis/compare-runs.md) as well as the outcomes.

## Related pages

- [Measurements](../tests/measurements.md): `verify`, `measure` and what is saved.
- [Results client](../integrations/results-client.md): what a sent result can hold.
- [Bring a driver](../stations/bring-a-driver.md): use a class you already have.
